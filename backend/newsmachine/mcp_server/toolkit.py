"""The research tools behind the MCP server.

Every tool persists what it finds (candidate articles, fetched evidence) against the current run,
so reports can cite exact sources and the run inspector can show how a report was made.
Outputs are compact plain text with stable ids: A<n> = discovered article, E<n> = read evidence.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from newsmachine.core.config import Settings
from newsmachine.core.db import Database
from newsmachine.core.models import Article, Evidence, Report, Story, utcnow
from newsmachine.fetch.extract import extract_article, is_feed, parse_feed, scan_links
from newsmachine.fetch.http import FetchError, Fetcher
from newsmachine.sources import gdelt
from newsmachine.sources.countries import REGIONS, country, country_from_domain
from newsmachine.sources.newssearch import NewsSearchError, news_search
from newsmachine.sources.registry import Outlet, Registry, host_of
from newsmachine.sources.websearch import WebSearchError, web_search

log = logging.getLogger("newsmachine.tools")

EVIDENCE_PAGE = 12_000


@dataclass
class ToolContext:
    run_id: int
    topic_id: int


def _domain_country(url: str) -> str | None:
    c = country_from_domain(host_of(url))
    return c.code if c else None


class ResearchToolkit:
    def __init__(self, settings: Settings, db: Database, registry: Registry, fetcher: Fetcher,
                 http: httpx.AsyncClient, ctx: ToolContext):
        self.settings = settings
        self.db = db
        self.registry = registry
        self.fetcher = fetcher
        self.http = http
        self.ctx = ctx
        self._feed_semaphore = asyncio.Semaphore(8)
        self._fetch_semaphore = asyncio.Semaphore(6)

    # ── helpers ────────────────────────────────────────────────────────────

    def _outlet_label(self, outlet: Outlet | None, domain: str, country_code: str | None) -> str:
        if outlet:
            return f"{outlet.name} ({outlet.country}, {outlet.ownership}, reliability {outlet.reliability})"
        return f"{domain} ({country_code or '??'}, unregistered)"

    def _save_articles(self, rows: list[dict]) -> list[Article]:
        """Insert candidates, skipping URLs already seen in this run. Returns the stored rows."""
        stored: list[Article] = []
        with self.db.session() as session:
            for row in rows:
                if not row.get("url") or not row.get("title"):
                    continue
                existing = session.scalar(
                    select(Article).where(Article.run_id == self.ctx.run_id, Article.url == row["url"])
                )
                if existing:
                    stored.append(existing)
                    continue
                outlet = self.registry.get(row.get("outlet_id") or "") or self.registry.for_url(row["url"])
                article = Article(
                    run_id=self.ctx.run_id, url=row["url"], title=row["title"][:500],
                    domain=host_of(row["url"]), outlet_id=outlet.id if outlet else None,
                    country=(outlet.country if outlet else row.get("country") or _domain_country(row["url"])),
                    language=row.get("language") or (outlet.lang if outlet else None),
                    published_at=row.get("published_at"), origin=row["origin"],
                    snippet=(row.get("snippet") or "")[:500],
                )
                session.add(article)
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    continue
                stored.append(article)
        return stored

    def _article_line(self, a: Article) -> str:
        outlet = self.registry.get(a.outlet_id) if a.outlet_id else None
        date = a.published_at.strftime("%Y-%m-%d %H:%M") if a.published_at else "date ?"
        line = f"A{a.id} | {date} | {self._outlet_label(outlet, a.domain, a.country)} | {a.title}"
        return line + (f" — {a.snippet[:160]}" if a.snippet else "")

    # ── tools ──────────────────────────────────────────────────────────────

    async def list_outlets(self, countries: list[str] | None = None, regions: list[str] | None = None,
                           ownership: list[str] | None = None) -> str:
        outlets = self.registry.filter(countries=countries, regions=regions, ownership=ownership)
        if not outlets:
            return "No registered outlets match. Regions: " + ", ".join(REGIONS)
        lines = [
            f"{o.id} | {o.name} | {o.country} {o.country_name} | {o.lang} | {o.ownership} | "
            f"reliability {o.reliability}{' | wire' if o.wire else ''}{' | via Tor' if o.route != 'auto' else ''}"
            f"{'' if (o.feeds or o.listing) else ' | no feed (use gdelt_search/web_search with its domain)'}"
            for o in outlets
        ]
        return f"{len(outlets)} outlets:\n" + "\n".join(lines)

    async def outlet_profile(self, url_or_domain: str) -> str:
        outlet = self.registry.for_url(url_or_domain)
        if outlet:
            return str(outlet.profile())
        return (f"{host_of(url_or_domain)} is not in the registry. Judge it from your own knowledge "
                "(ownership, editorial line, track record) and say so when you rely on it.")

    async def gdelt_search(self, query: str, country: str | None = None, language: str | None = None,
                           timespan: str = "1d", max_records: int = 75) -> str:
        try:
            found = await gdelt.search(self.http, query, country_code=country, language=language,
                                       timespan=timespan, max_records=max_records)
        except gdelt.GdeltError as exc:
            return f"GDELT error: {exc}. Rephrase (use longer phrases, quotes, OR in parentheses)."
        rows = [{"url": a.url, "title": a.title, "country": a.country, "language": a.language,
                 "published_at": a.seen_at, "origin": "gdelt"} for a in found]
        stored = await run_in_threadpool(self._save_articles, rows)
        if not stored:
            return "No articles found. Try broader terms, another language, or a longer timespan."
        return f"{len(stored)} articles:\n" + "\n".join(self._article_line(a) for a in stored)

    async def news_search(self, query: str, market: str | None = None, count: int = 50) -> str:
        try:
            found = await news_search(self.http, query, market, count)
        except NewsSearchError as exc:
            return f"News search error: {exc}"
        rows = [{"url": r.url, "title": r.title, "published_at": r.published,
                 "snippet": (f"[{r.source}] " if r.source else "") + r.summary, "origin": "news"}
                for r in found]
        stored = await run_in_threadpool(self._save_articles, rows)
        if not stored:
            return "No news results. Try other wording, the local language, or another market."
        return f"{len(stored)} articles:\n" + "\n".join(self._article_line(a) for a in stored)

    async def web_search(self, query: str, count: int = 10) -> str:
        try:
            results = await web_search(self.http, self.settings.deepseek_base_url,
                                       self.settings.deepseek_api_key, query, count)
        except WebSearchError as exc:
            return f"Web search error: {exc}"
        rows = []
        for r in results:
            published = None
            if r.date:
                try:
                    published = datetime.fromisoformat(r.date.replace("Z", "+00:00"))
                except ValueError:
                    pass
            rows.append({"url": r.url, "title": r.title, "published_at": published,
                         "snippet": r.summary, "origin": "search"})
        stored = await run_in_threadpool(self._save_articles, rows)
        if not stored:
            return "No results."
        return f"{len(stored)} results:\n" + "\n".join(self._article_line(a) for a in stored)

    async def _outlet_items(self, outlet: Outlet) -> tuple[Outlet, list, str | None]:
        items, errors = [], []
        async with self._feed_semaphore:
            for url in (*outlet.feeds, *outlet.listing):
                try:
                    result = await self.fetcher.get(url, route=outlet.route)
                except FetchError as exc:
                    errors.append(f"{url}: {'; '.join(exc.attempts)}")
                    continue
                if is_feed(result.content, result.content_type):
                    items.extend(parse_feed(result.content))
                else:
                    items.extend(scan_links(result.text, result.final_url))
        return outlet, items, ("; ".join(errors) if errors and not items else None)

    async def read_feeds(self, outlet_ids: list[str], keywords: list[str] | None = None,
                         since_hours: int = 48, max_items_per_outlet: int = 15) -> str:
        outlets = [o for o in (self.registry.get(i) for i in outlet_ids) if o]
        unknown = [i for i in outlet_ids if not self.registry.get(i)]
        with_feeds = [o for o in outlets if o.feeds or o.listing]
        results = await asyncio.gather(*(self._outlet_items(o) for o in with_feeds))
        cutoff = utcnow() - timedelta(hours=since_hours)
        terms = [k.lower() for k in (keywords or []) if k.strip()]
        sections, rows_by_outlet = [], {}
        for outlet, items, error in results:
            if error:
                sections.append(f"## {outlet.name}: unreachable ({error[:200]})")
                continue
            matched = []
            for item in items:
                if item.published and item.published < cutoff:
                    continue
                hay = f"{item.title} {item.summary}".lower()
                if terms and not any(t in hay for t in terms):
                    continue
                matched.append(item)
            rows_by_outlet[outlet.id] = [
                {"url": i.url, "title": i.title, "published_at": i.published, "snippet": i.summary,
                 "origin": "feed" if outlet.feeds else "listing", "outlet_id": outlet.id}
                for i in matched[:max_items_per_outlet]
            ]
        for outlet_id, rows in rows_by_outlet.items():
            outlet = self.registry.get(outlet_id)
            stored = await run_in_threadpool(self._save_articles, rows)
            header = f"## {outlet.name} ({outlet.country}, {outlet.ownership})"
            sections.append(header + (": no matching items" if not stored else "\n" +
                                      "\n".join(self._article_line(a) for a in stored)))
        notes = []
        if unknown:
            notes.append("Unknown outlet ids: " + ", ".join(unknown))
        if len(with_feeds) < len(outlets):
            notes.append("No feed for: " + ", ".join(o.id for o in outlets if not (o.feeds or o.listing))
                         + " (search them with gdelt_search or web_search using site:<domain>)")
        return "\n".join(sections + notes) or "Nothing found."

    def _find_evidence(self, url: str) -> Evidence | None:
        with self.db.session() as session:
            return session.scalar(select(Evidence).where(
                Evidence.run_id == self.ctx.run_id, or_(Evidence.url == url, Evidence.final_url == url)))

    def _resolve_article_url(self, ref: str) -> str:
        ref = ref.strip()
        if ref[:1] in "Aa" and ref[1:].isdigit():
            with self.db.session() as session:
                article = session.get(Article, int(ref[1:]))
                if article is None or article.run_id != self.ctx.run_id:
                    raise ValueError(f"no article {ref} in this run")
                return article.url
        return ref

    def _evidence_view(self, ev: Evidence, offset: int = 0) -> str:
        outlet = self.registry.get(ev.outlet_id) if ev.outlet_id else None
        chunk = ev.text[offset: offset + EVIDENCE_PAGE]
        more = len(ev.text) - (offset + len(chunk))
        header = (f"E{ev.id} | {self._outlet_label(outlet, ev.domain, ev.country)} | "
                  f"published {ev.published or '?'} | via {ev.route}\nTitle: {ev.title}\nURL: {ev.final_url}\n")
        tail = f"\n[… {more} more characters: get_evidence(E{ev.id}, offset={offset + len(chunk)})]" if more > 0 else ""
        return header + "\n" + chunk + tail

    async def fetch_article(self, url_or_article_id: str, route: str = "auto") -> str:
        try:
            url = await run_in_threadpool(self._resolve_article_url, url_or_article_id)
        except ValueError as exc:
            return str(exc)
        cached = await run_in_threadpool(self._find_evidence, url)
        if cached:
            return "(already read)\n" + self._evidence_view(cached)
        async with self._fetch_semaphore:
            try:
                result = await self.fetcher.get(url, route=route)
            except FetchError as exc:
                return f"Could not fetch {url}: {'; '.join(exc.attempts)}. Try route='tor' or another source."
        article = await asyncio.to_thread(extract_article, result.text, result.final_url)
        if article is None:
            return f"Fetched {url} but found no article text (paywall, video page or index page)."

        def save() -> Evidence:
            outlet = self.registry.for_url(result.final_url) or self.registry.for_url(url)
            with self.db.session() as session:
                candidate = session.scalar(select(Article).where(
                    Article.run_id == self.ctx.run_id, Article.url == url))
                ev = Evidence(
                    run_id=self.ctx.run_id, url=url, final_url=result.final_url,
                    title=(article.title or (candidate.title if candidate else url))[:500],
                    domain=host_of(result.final_url), outlet_id=outlet.id if outlet else None,
                    country=outlet.country if outlet else ((candidate.country if candidate else None)
                                                           or _domain_country(result.final_url)),
                    language=article.language or (outlet.lang if outlet else None),
                    route=result.route, published=article.published, text=article.text,
                )
                session.add(ev)
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    return session.scalar(select(Evidence).where(
                        Evidence.run_id == self.ctx.run_id, Evidence.url == url))
                return ev

        ev = await run_in_threadpool(save)
        return self._evidence_view(ev)

    async def get_evidence(self, evidence_id: str, offset: int = 0) -> str:
        ref = evidence_id.strip().lstrip("Ee")
        if not ref.isdigit():
            return "evidence_id looks like E12"

        def load() -> Evidence | None:
            with self.db.session() as session:
                ev = session.get(Evidence, int(ref))
                return ev if ev and ev.run_id == self.ctx.run_id else None

        ev = await run_in_threadpool(load)
        return self._evidence_view(ev, max(0, offset)) if ev else f"No evidence E{ref} in this run."

    async def find_candidates(self, keywords: list[str] | None = None, countries: list[str] | None = None,
                              limit: int = 60) -> str:
        def query() -> list[Article]:
            with self.db.session() as session:
                q = select(Article).where(Article.run_id == self.ctx.run_id)
                if countries:
                    q = q.where(Article.country.in_([c.upper() for c in countries]))
                if keywords:
                    q = q.where(or_(*[Article.title.ilike(f"%{k}%") for k in keywords if k.strip()]))
                return list(session.scalars(q.order_by(Article.published_at.desc()).limit(min(limit, 300))))

        rows = await run_in_threadpool(query)
        return "\n".join(self._article_line(a) for a in rows) if rows else "No matching candidates yet."

    async def memory_search(self, days: int = 14, query: str | None = None) -> str:
        def load():
            since = utcnow() - timedelta(days=days)
            with self.db.session() as session:
                q = select(Story).where(Story.topic_id == self.ctx.topic_id, Story.last_reported_at >= since)
                if query:
                    q = q.where(or_(Story.title.ilike(f"%{query}%"), Story.summary.ilike(f"%{query}%")))
                stories = list(session.scalars(q.order_by(Story.last_reported_at.desc()).limit(100)))
                reports = list(session.scalars(
                    select(Report).where(Report.topic_id == self.ctx.topic_id, Report.created_at >= since)
                    .order_by(Report.created_at.desc()).limit(20)))
                return stories, reports

        stories, reports = await run_in_threadpool(load)
        if not stories and not reports:
            return f"Nothing reported on this topic in the last {days} days."
        lines = [f"Stories already reported (last {days} days):"]
        for s in stories:
            lines.append(f"S{s.id} | last reported {s.last_reported_at:%Y-%m-%d} ({s.report_count}x) | "
                         f"{s.title} — {s.summary[:400]}")
        lines.append("Recent reports:")
        lines.extend(f"R{r.id} | {r.created_at:%Y-%m-%d} | {r.title} — {r.tldr[:300]}" for r in reports)
        return "\n".join(lines)

    def coverage(self) -> dict:
        with self.db.session() as session:
            arts = session.execute(
                select(Article.country, Article.outlet_id, Article.domain).where(Article.run_id == self.ctx.run_id)
            ).all()
            evidence = session.scalar(select(func.count()).select_from(Evidence)
                                      .where(Evidence.run_id == self.ctx.run_id))
        countries = Counter(c for c, _, _ in arts if c)
        outlets = {o or d for _, o, d in arts}
        ownership = Counter(self.registry.get(o).ownership for _, o, _ in arts if o and self.registry.get(o))
        regions = Counter(country(c).region for c in countries if country(c))
        return {"candidates": len(arts), "evidence": evidence or 0, "countries": dict(countries),
                "outlets": len(outlets), "ownership": dict(ownership), "regions": dict(regions)}

    async def coverage_status(self) -> str:
        cov = await run_in_threadpool(self.coverage)
        missing_regions = [name for key, name in REGIONS.items() if key not in cov["regions"]]
        return (f"Candidates: {cov['candidates']} from {cov['outlets']} outlets in {len(cov['countries'])} countries.\n"
                f"By country: {cov['countries']}\nOwnership mix (registered outlets): {cov['ownership']}\n"
                f"Regions with no coverage yet: {', '.join(missing_regions) or 'none'}\n"
                f"Articles read so far: {cov['evidence']}\n"
                f"Targets: ≥{self.settings.target_countries} countries, ≥{self.settings.target_outlets} outlets.")

