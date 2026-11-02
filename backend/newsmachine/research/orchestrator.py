"""The research workflow: a fixed sequence of stages, each a DeepSeek agent with its own tools and output.

    brief → recall → discover → cluster → deep read (per story) → verify → perspectives → write → QA

There is no deadline: stages run until their coverage targets are met (with loop safety caps), and the report is
delivered when it is done. Every stage is traced to `run_events` for the run inspector.

Each finished stage (and each story's deep read) is checkpointed, so a run interrupted by a restart picks up where
it stopped instead of paying for the whole research again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass

import httpx
from mcp import Client
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from newsmachine.core.config import Settings
from newsmachine.core.db import Database
from newsmachine.core.models import (
    Article, Evidence, Perspective, Report, Run, RunCheckpoint, RunEvent, Story, utcnow,
)
from newsmachine.fetch.http import Fetcher
from newsmachine.mcp_server.server import build_server
from newsmachine.mcp_server.toolkit import ResearchToolkit, ToolContext
from newsmachine.research import prompts
from newsmachine.research.agent import DeepSeekAgent
from newsmachine.research.pipeline import RunContext
from newsmachine.research.schemas import (
    ClaimsResult,
    ClusterResult,
    DiscoverySummary,
    PerspectivesResult,
    QaResult,
    ReportDraft,
    ResearchBrief,
    StoryCluster,
    StoryDossier,
)
from newsmachine.sources.countries import CAPITALS, REGIONS, country
from newsmachine.sources.registry import Registry

log = logging.getLogger("newsmachine.research")

DISCOVERY_TOOLS = {"news_search", "gdelt_search", "read_feeds", "web_search", "list_outlets", "coverage_status",
                   "find_candidates", "outlet_profile"}
READ_TOOLS = {"fetch_article", "get_evidence", "news_search", "gdelt_search", "read_feeds", "web_search",
              "find_candidates", "outlet_profile", "list_outlets"}
VERIFY_TOOLS = {"get_evidence", "fetch_article", "news_search", "gdelt_search", "web_search", "outlet_profile"}
CITATION = re.compile(r"\[E(\d+)\]")
MAX_CANDIDATES_IN_PROMPT = 1500
DEEP_READ_CONCURRENCY = 3


@dataclass
class ResearchServices:
    settings: Settings
    db: Database
    registry: Registry
    fetcher: Fetcher


@dataclass(frozen=True)
class Window:
    timespan: str  # GDELT timespan for discovery
    feed_hours: int
    memory_days: int
    label: str


WINDOWS = {
    "daily": Window("1d", 36, 7, "24 hours"),
    "weekly": Window("7d", 24 * 8, 21, "7 days"),
}


class ResearchPipeline:
    """Callable used by the RunExecutor: `await pipeline(ctx)`."""

    def __init__(self, services: ResearchServices):
        self.s = services

    async def __call__(self, ctx: RunContext) -> None:
        if not self.s.settings.deepseek_api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is not set in .env")
        run = _RunState(self.s, ctx)
        await run.execute()


class _RunState:
    def __init__(self, services: ResearchServices, ctx: RunContext):
        self.s = services
        self.settings = services.settings
        self.ctx = ctx
        self.window = WINDOWS.get(ctx.topic.cadence, WINDOWS["daily"])
        self.stage = "start"
        self.agent = DeepSeekAgent(self.settings, self._emit)
        self.checkpoints: dict[str, dict] = {}

    # ── tracing ─────────────────────────────────────────────────────────────

    async def _emit(self, kind: str, title: str, payload: dict | None = None) -> None:
        def write() -> None:
            with self.s.db.session() as session:
                session.add(RunEvent(run_id=self.ctx.run_id, stage=self.stage, kind=kind,
                                     title=title[:300], payload=payload))
                session.commit()

        await run_in_threadpool(write)

    async def _enter(self, stage: str, title: str) -> None:
        self.stage = stage
        await self.ctx.set_stage(stage)
        await self._emit("stage", title)
        log.info("run %s: %s", self.ctx.run_id, title)
        await self._save_usage()

    async def _save_usage(self) -> None:
        u = self.agent.usage

        def write() -> None:
            with self.s.db.session() as session:
                run = session.get(Run, self.ctx.run_id)
                if run is not None:
                    run.tokens_in, run.tokens_cached = u.prompt, u.cached
                    run.tokens_out, run.cost_usd = u.completion, round(u.cost, 4)
                    session.commit()

        await run_in_threadpool(write)

    # ── checkpoints ─────────────────────────────────────────────────────────

    def _load_state(self) -> bool:
        """Load checkpoints and the spend so far from earlier attempts. Returns True if the report already exists."""
        with self.s.db.session() as session:
            run = session.get(Run, self.ctx.run_id)
            if run is not None:
                u = self.agent.usage
                u.prompt, u.cached, u.completion, u.cost = run.tokens_in, run.tokens_cached, run.tokens_out, run.cost_usd
            self.checkpoints = {c.key: c.data for c in session.scalars(
                select(RunCheckpoint).where(RunCheckpoint.run_id == self.ctx.run_id))}
            return session.scalar(select(Report.id).where(Report.run_id == self.ctx.run_id)) is not None

    def _resumed[M: BaseModel](self, key: str, model: type[M]) -> M | None:
        data = self.checkpoints.get(key)
        if data is None:
            return None
        try:
            return model.model_validate(data)
        except ValidationError:  # written by an older version; redo the stage
            return None

    async def _checkpoint(self, key: str, value: BaseModel | dict) -> None:
        data = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
        self.checkpoints[key] = data

        def write() -> None:
            with self.s.db.session() as session:
                row = session.scalar(select(RunCheckpoint).where(RunCheckpoint.run_id == self.ctx.run_id,
                                                                 RunCheckpoint.key == key))
                if row is None:
                    session.add(RunCheckpoint(run_id=self.ctx.run_id, key=key, data=data))
                else:
                    row.data = data
                session.commit()

        await run_in_threadpool(write)
        await self._save_usage()

    # ── main flow ───────────────────────────────────────────────────────────

    async def execute(self) -> None:
        topic = self.ctx.topic
        if await run_in_threadpool(self._load_state):
            await self._emit("info", "The report was already saved by an earlier attempt")
            return
        if self.checkpoints:
            done = sorted(self.checkpoints)
            await self._emit("info", f"Resuming an interrupted run: {len(done)} finished steps kept", {"kept": done})
        async with httpx.AsyncClient(headers={"User-Agent": "NewsMachine/0.2"}) as http:
            self.toolkit = ResearchToolkit(self.settings, self.s.db, self.s.registry, self.s.fetcher, http,
                                           ToolContext(self.ctx.run_id, topic.id))
            async with Client(build_server(self.toolkit)) as mcp:
                self.mcp = mcp
                brief = await self.brief()
                memory = await self.recall()
                await self.discover(brief)
                clusters = await self.cluster(brief, memory)
                selected = sorted((c for c in clusters.stories if c.status != "covered"),
                                  key=lambda c: -c.importance)[: self.settings.max_stories]
                covered = [c for c in clusters.stories if c.status == "covered"]
                if not selected:
                    await self.save_quiet_report(brief, covered)
                    return
                dossiers = await self.deep_read_all(brief, selected)
                claims = await self.verify(dossiers)
                views = await self.perspectives(dossiers)
                draft = await self.write(brief, selected, covered, dossiers, claims, views)
                draft = await self.qa(draft, selected, covered, dossiers)
                await self.save_report(brief, selected, covered, dossiers, claims, views, draft)
        await self._save_usage()

    # ── stages ──────────────────────────────────────────────────────────────

    async def brief(self) -> ResearchBrief:
        await self._enter("brief", "Planning the research")
        if (saved := self._resumed("brief", ResearchBrief)) is not None:
            return saved
        topic = self.ctx.topic
        known = {o.id for o in self.s.registry.outlets}

        async def validate(b: ResearchBrief, _rejections: int) -> str | None:
            bad = [o for o in b.outlets if o not in known]
            bad_cc = [c.code for c in b.countries if country(c.code) is None]
            if bad or bad_cc:
                return (f"Unknown outlet ids {bad} / country codes {bad_cc}. "
                        "Use list_outlets for valid ids and ISO alpha-2 codes.")
            return None

        brief = await self.agent.run_stage(
            system=prompts.BRIEF.format(cadence=topic.cadence, window=self.window.label,
                                        target_countries=self.settings.target_countries),
            user=f"Topic: {topic.name}\n\nWhat the user wants researched:\n{topic.instructions}",
            schema=ResearchBrief, mcp=self.mcp, allowed_tools={"list_outlets", "memory_search"},
            validate=validate, max_rounds=10,
        )
        await self._emit("info", f"Brief: {len(brief.countries)} countries, {len(brief.queries)} queries, "
                                 f"{len(brief.outlets)} outlets", brief.model_dump())
        await self._checkpoint("brief", brief)
        return brief

    async def recall(self) -> str:
        await self._enter("recall", "Checking what was already reported")
        memory = await self.toolkit.memory_search(days=self.window.memory_days)
        await self._emit("info", "Memory loaded", {"memory": memory[:4000]})
        return memory

    async def discover(self, brief: ResearchBrief) -> None:
        await self._enter("discover", "Searching the world's press")
        if "discover" in self.checkpoints:  # the articles it found are already stored for this run
            return
        # 1. System fan-out: every brief query on GDELT, every chosen outlet's feed, top queries on the web.
        brief_countries = {c.code.upper() for c in brief.countries}
        outlet_ids = list(dict.fromkeys(
            brief.outlets + [o.id for o in self.s.registry.outlets
                             if o.country in brief_countries and (o.feeds or o.listing)]))
        await self._emit("info", f"Reading {len(outlet_ids)} outlet feeds", {"outlets": outlet_ids})
        feeds_task = asyncio.create_task(self.toolkit.read_feeds(
            outlet_ids, brief.keywords, since_hours=self.window.feed_hours, max_items_per_outlet=25))
        for q in brief.queries[:40]:
            await self._emit("tool", f"news_search({q.terms!r}, market={q.country})")
            await self.toolkit.news_search(q.terms, q.country, 50)
        for q in brief.queries[:40]:
            await self._emit("tool", f"gdelt_search({q.terms!r}, country={q.country}, language={q.language})")
            result = await self.toolkit.gdelt_search(q.terms, q.country, q.language, self.window.timespan, 100)
            if "rate-limiting this server" in result:
                await self._emit("warning", "GDELT is throttling; continuing with other sources")
                break
        for q in brief.queries[:8]:
            await self.toolkit.web_search(q.terms.replace("(", "").replace(")", "")[:128], 15)
        await feeds_task
        cov = await run_in_threadpool(self.toolkit.coverage)
        await self._emit("info", f"Fan-out found {cov['candidates']} articles from {cov['outlets']} outlets "
                                 f"in {len(cov['countries'])} countries", cov)

        # 2. Agent widens the net until coverage targets are met.
        async def validate(_summary: DiscoverySummary, rejections: int) -> str | None:
            c = await run_in_threadpool(self.toolkit.coverage)
            short = []
            if len(c["countries"]) < self.settings.target_countries:
                short.append(f"{len(c['countries'])}/{self.settings.target_countries} countries")
            if c["outlets"] < self.settings.target_outlets:
                short.append(f"{c['outlets']}/{self.settings.target_outlets} outlets")
            if short and rejections < 2:
                return "coverage is below target (" + ", ".join(short) + "). Keep searching other countries/languages."
            return None

        await self.agent.run_stage(
            system=prompts.DISCOVER.format(target_countries=self.settings.target_countries,
                                           target_outlets=self.settings.target_outlets),
            user=(f"Topic focus:\n{brief.focus}\n\nCountries planned: "
                  + ", ".join(f"{c.code} ({c.why})" for c in brief.countries)
                  + f"\n\nSearch window: last {self.window.label} (use timespan '{self.window.timespan}').\n\n"
                  + await self.toolkit.coverage_status()),
            schema=DiscoverySummary, mcp=self.mcp, allowed_tools=DISCOVERY_TOOLS, validate=validate,
        )
        await self._checkpoint("discover", await run_in_threadpool(self.toolkit.coverage))

    async def cluster(self, brief: ResearchBrief, memory: str) -> ClusterResult:
        await self._enter("cluster", "Grouping articles into stories")
        if (saved := self._resumed("cluster", ClusterResult)) is not None:
            return saved

        def load() -> tuple[list[str], set[int]]:
            with self.s.db.session() as session:
                arts = list(session.scalars(
                    select(Article).where(Article.run_id == self.ctx.run_id)
                    .order_by(Article.published_at.desc()).limit(MAX_CANDIDATES_IN_PROMPT)))
                return [self.toolkit._article_line(a) for a in arts], {a.id for a in arts}

        lines, valid_ids = await run_in_threadpool(load)

        async def validate(result: ClusterResult, rejections: int) -> str | None:
            unknown = sorted({i for s in result.stories for i in s.article_ids} - valid_ids)
            if unknown and rejections < 2:
                return f"These article ids do not exist: {unknown[:30]}. Use only ids from the list."
            for story in result.stories:
                story.article_ids = [i for i in story.article_ids if i in valid_ids] or story.article_ids[:1]
            return None

        result = await self.agent.run_stage(
            system=prompts.CLUSTER,
            user=(f"Topic focus:\n{brief.focus}\n\nKey questions:\n- " + "\n- ".join(brief.key_questions)
                  + f"\n\nMEMORY (previous reports):\n{memory}\n\nCANDIDATE ARTICLES ({len(lines)}):\n"
                  + "\n".join(lines)),
            schema=ClusterResult, mcp=self.mcp, allowed_tools={"memory_search", "find_candidates"},
            validate=validate, max_rounds=10,
        )
        counts = {s: sum(1 for c in result.stories if c.status == s) for s in ("new", "update", "covered")}
        await self._emit("info", f"{len(result.stories)} stories: {counts['new']} new, {counts['update']} updates, "
                                 f"{counts['covered']} already covered", result.model_dump())
        await self._checkpoint("cluster", result)
        return result

    async def deep_read_all(self, brief: ResearchBrief, stories: list[StoryCluster]) -> list[StoryDossier]:
        await self._enter("deep_read", f"Reading sources for {len(stories)} stories")
        semaphore = asyncio.Semaphore(DEEP_READ_CONCURRENCY)

        async def one(story: StoryCluster) -> StoryDossier | None:
            async with semaphore:
                try:
                    return await self.deep_read(brief, story)
                except Exception as exc:  # one story failing shouldn't sink the report
                    log.exception("deep read failed for %s", story.key)
                    await self._emit("warning", f"Deep read failed for '{story.title}': {exc}")
                    return None

        dossiers = [d for d in await asyncio.gather(*(one(s) for s in stories)) if d]
        if not dossiers:
            raise RuntimeError("no story could be researched")
        return dossiers

    def _evidence_ids(self) -> dict[int, Evidence]:
        with self.s.db.session() as session:
            return {e.id: e for e in session.scalars(select(Evidence).where(Evidence.run_id == self.ctx.run_id))}

    async def deep_read(self, brief: ResearchBrief, story: StoryCluster) -> StoryDossier:
        if (saved := self._resumed(f"dossier:{story.key}", StoryDossier)) is not None:
            return saved

        def load() -> list[str]:
            with self.s.db.session() as session:
                arts = session.scalars(select(Article).where(Article.id.in_(story.article_ids))).all()
                return [self.toolkit._article_line(a) for a in arts]

        lines = await run_in_threadpool(load)
        target = self.settings.sources_per_story

        async def validate(d: StoryDossier, rejections: int) -> str | None:
            evidence = await run_in_threadpool(self._evidence_ids)
            ids = {n.evidence_id for n in d.sources} | {i for f in d.facts for i in f.evidence_ids}
            unknown = sorted(ids - set(evidence))
            if unknown:
                return f"Evidence ids {unknown} were never fetched in this run. Cite only E<n> you read."
            outlets = {evidence[n.evidence_id].outlet_id or evidence[n.evidence_id].domain for n in d.sources}
            countries = {evidence[n.evidence_id].country for n in d.sources if evidence[n.evidence_id].country}
            if (len(outlets) < target or len(countries) < 4) and rejections < 2:
                return (f"only {len(outlets)} outlets from {len(countries)} countries (target {target} outlets, 4+ countries). "
                        "Find and read the missing perspectives.")
            d.story_key = story.key
            return None

        dossier = await self.agent.run_stage(
            system=prompts.DEEP_READ.format(sources_per_story=target),
            user=(f"Story: {story.title}\nStatus: {story.status}"
                  + (f" — what changed: {story.what_changed}" if story.what_changed else "")
                  + f"\nSummary so far: {story.summary}\n\nTopic focus: {brief.focus}\n\n"
                  + "Candidate articles for this story:\n" + "\n".join(lines)
                  + "\n\nCountries whose perspective matters for this topic: "
                  + ", ".join(f"{c.code}" for c in brief.countries)),
            schema=StoryDossier, mcp=self.mcp, allowed_tools=READ_TOOLS, validate=validate,
        )
        await self._emit("info", f"Read {len(dossier.sources)} sources for '{story.title}'", dossier.model_dump())
        await self._checkpoint(f"dossier:{story.key}", dossier)
        return dossier

    def _evidence_table(self, dossiers: list[StoryDossier]) -> str:
        evidence = self._evidence_ids()
        used = sorted({n.evidence_id for d in dossiers for n in d.sources}
                      | {i for d in dossiers for f in d.facts for i in f.evidence_ids})
        rows = []
        for i in used:
            ev = evidence.get(i)
            if ev is None:
                continue
            outlet = self.s.registry.get(ev.outlet_id) if ev.outlet_id else None
            who = (f"{outlet.name} | {outlet.country} | {outlet.ownership} | reliability {outlet.reliability}"
                   if outlet else f"{ev.domain} | {ev.country or '??'} | unregistered")
            rows.append(f"E{ev.id} | {who} | {ev.title}")
        return "\n".join(rows)

    async def verify(self, dossiers: list[StoryDossier]) -> ClaimsResult:
        await self._enter("verify", "Cross-checking claims")
        if (saved := self._resumed("claims", ClaimsResult)) is not None:
            return saved
        table = await run_in_threadpool(self._evidence_table, dossiers)
        result = await self.agent.run_stage(
            system=prompts.VERIFY,
            user=f"EVIDENCE:\n{table}\n\nSTORY DOSSIERS:\n{_dump(dossiers)}",
            schema=ClaimsResult, mcp=self.mcp, allowed_tools=VERIFY_TOOLS, max_rounds=30,
        )
        await self._emit("info", f"{len(result.claims)} claims checked", result.model_dump())
        await self._checkpoint("claims", result)
        return result

    async def perspectives(self, dossiers: list[StoryDossier]) -> PerspectivesResult:
        await self._enter("perspectives", "Comparing how regions frame it")
        if (saved := self._resumed("perspectives", PerspectivesResult)) is not None:
            return saved
        table = await run_in_threadpool(self._evidence_table, dossiers)
        result = await self.agent.run_stage(
            system=prompts.PERSPECTIVES,
            user=(f"Region keys: {', '.join(REGIONS)}\n\nEVIDENCE:\n{table}\n\nSTORY DOSSIERS:\n{_dump(dossiers)}"),
            schema=PerspectivesResult, mcp=self.mcp, allowed_tools={"get_evidence"}, max_rounds=10,
        )
        await self._emit("info", "Regional perspectives done", result.model_dump())
        await self._checkpoint("perspectives", result)
        return result

    async def write(self, brief, selected, covered, dossiers, claims, views) -> ReportDraft:
        await self._enter("write", "Writing the report")
        if (saved := self._resumed("draft", ReportDraft)) is not None:
            return saved
        table = await run_in_threadpool(self._evidence_table, dossiers)
        stories = [{"key": s.key, "title": s.title, "status": s.status, "what_changed": s.what_changed,
                    "importance": s.importance} for s in selected]
        draft = await self.agent.run_stage(
            system=prompts.WRITE.format(cadence=self.ctx.topic.cadence),
            user=(f"Topic: {self.ctx.topic.name}\nFocus: {brief.focus}\nKey questions:\n- "
                  + "\n- ".join(brief.key_questions)
                  + f"\n\nSTORIES (in order):\n{json.dumps(stories, ensure_ascii=False)}"
                  + ("\n\nAlready covered earlier, do NOT report as news: " + "; ".join(c.title for c in covered)
                     if covered else "")
                  + f"\n\nVALID EVIDENCE:\n{table}\n\nDOSSIERS:\n{_dump(dossiers)}"
                  + f"\n\nCLAIMS:\n{claims.model_dump_json()}\n\nPERSPECTIVES:\n{views.model_dump_json()}"),
            schema=ReportDraft, max_rounds=3,
        )
        await self._checkpoint("draft", draft)
        return draft

    async def qa(self, draft: ReportDraft, selected, covered, dossiers) -> ReportDraft:
        await self._enter("qa", "Quality check")
        if (saved := self._resumed("final", ReportDraft)) is not None:
            return saved
        evidence = await run_in_threadpool(self._evidence_ids)
        invalid = sorted({int(i) for i in CITATION.findall(draft.markdown)} - set(evidence))
        table = await run_in_threadpool(self._evidence_table, dossiers)
        result = await self.agent.run_stage(
            system=prompts.QA,
            user=(f"DRAFT:\n# {draft.title}\nTL;DR: {draft.tldr}\n\n{draft.markdown}\n\n"
                  f"Citations that do not exist (must be removed or replaced): {invalid or 'none'}\n"
                  f"Stories already covered before: {[c.title for c in covered] or 'none'}\n\n"
                  f"VALID EVIDENCE:\n{table}\n\nDOSSIERS:\n{_dump(dossiers)}"),
            schema=QaResult, mcp=self.mcp, allowed_tools={"get_evidence"}, max_rounds=10,
        )
        await self._emit("info", "QA passed" if result.ok else f"QA fixed {len(result.issues)} issues",
                         {"issues": result.issues})
        final = result.revised if (not result.ok and result.revised) else draft
        # Whatever the model did, never ship a citation to evidence that doesn't exist.
        final.markdown = CITATION.sub(lambda m: m.group(0) if int(m.group(1)) in evidence else "", final.markdown)
        await self._checkpoint("final", final)
        return final

    # ── persistence ─────────────────────────────────────────────────────────

    async def save_quiet_report(self, brief: ResearchBrief, covered: list[StoryCluster]) -> None:
        await self._enter("write", "No new developments")
        draft = ReportDraft(
            title=f"{self.ctx.topic.name}: no significant new developments",
            tldr="Nothing materially new since the last report. Stories still running: "
                 + ("; ".join(c.title for c in covered[:5]) or "none") + ".",
            markdown="The research found no new developments beyond what was already reported.\n\n"
                     + "".join(f"- **{c.title}** — {c.summary}\n" for c in covered),
        )
        await self.save_report(brief, [], covered, [], ClaimsResult(claims=[]),
                               PerspectivesResult(regions=[], consensus="", fault_lines=""), draft)

    async def save_report(self, brief, selected, covered, dossiers, claims, views, draft: ReportDraft) -> None:
        await self._enter("save", "Saving the report")
        coverage = await run_in_threadpool(self.toolkit.coverage)

        # The title is shown separately; drop a leading H1 the model may have repeated.
        draft.markdown = re.sub(r"\A\s*# [^\n]*\n+", "", draft.markdown)

        def write() -> int:
            evidence = self._evidence_ids()
            cited = list(dict.fromkeys(int(i) for i in CITATION.findall(draft.markdown) if int(i) in evidence))
            number = {eid: n for n, eid in enumerate(cited, start=1)}
            sources = []
            for eid in cited:
                ev = evidence[eid]
                outlet = self.s.registry.get(ev.outlet_id) if ev.outlet_id else None
                sources.append({
                    "n": number[eid], "evidence_id": eid, "url": ev.final_url, "title": ev.title,
                    "outlet": outlet.name if outlet else ev.domain, "outlet_id": ev.outlet_id,
                    "country": ev.country, "ownership": outlet.ownership if outlet else None,
                    "reliability": outlet.reliability if outlet else None, "route": ev.route,
                })
            markdown = CITATION.sub(
                lambda m: f"[[{number[int(m.group(1))]}]]({evidence[int(m.group(1))].final_url})", draft.markdown)
            if sources:
                markdown += "\n\n## Sources\n" + "\n".join(
                    f"{s['n']}. **{s['outlet']}**"
                    + (f" ({country(s['country']).name if country(s['country']) else s['country']}"
                       f"{', ' + s['ownership'] if s['ownership'] else ''})" if s["country"] else "")
                    + f" — [{s['title']}]({s['url']})" for s in sources)

            with self.s.db.session() as session:
                report = Report(
                    run_id=self.ctx.run_id, topic_id=self.ctx.topic.id, title=draft.title[:300],
                    tldr=draft.tldr, markdown=markdown,
                    data={
                        "brief": brief.model_dump(),
                        "stories": [s.model_dump() for s in selected],
                        "covered": [{"title": c.title, "matched_story_id": c.matched_story_id} for c in covered],
                        "dossiers": [d.model_dump() for d in dossiers],
                        "claims": [c.model_dump() for c in claims.claims],
                        "perspectives": views.model_dump(),
                        "sources": sources,
                        "coverage": coverage,
                    },
                )
                session.add(report)
                session.flush()
                titles = {s.key: s.title for s in selected}
                for d in dossiers:
                    for note in d.sources:
                        ev = evidence.get(note.evidence_id)
                        if ev is None:
                            continue
                        outlet = self.s.registry.get(ev.outlet_id) if ev.outlet_id else None
                        c = country(outlet.country if outlet else (ev.country or note.outlet_country))
                        lat, lng = (outlet.lat, outlet.lng) if outlet else CAPITALS.get(c.code if c else "", (None, None))
                        session.add(Perspective(
                            report_id=report.id, story=titles.get(d.story_key, d.story_key)[:300],
                            outlet_id=ev.outlet_id,
                            outlet_name=(outlet.name if outlet else (note.outlet_name or ev.domain))[:200],
                            domain=ev.domain, country=c.code if c else None, region=c.region if c else None,
                            lat=lat, lng=lng, ownership=outlet.ownership if outlet else note.outlet_ownership,
                            reliability=outlet.reliability if outlet else None,
                            language=ev.language, url=ev.final_url, headline=ev.title,
                            summary=note.summary, stance=note.stance[:300],
                        ))
                now = utcnow()
                for s in selected:
                    existing = session.get(Story, s.matched_story_id) if s.matched_story_id else None
                    if existing is not None and existing.topic_id == self.ctx.topic.id:
                        existing.summary = s.summary
                        existing.title = s.title[:300]
                        existing.last_reported_at = now
                        existing.last_report_id = report.id
                        existing.report_count += 1
                        existing.history = [*existing.history, {"report_id": report.id, "date": now.isoformat(),
                                                                "status": s.status, "what_changed": s.what_changed}]
                    else:
                        session.add(Story(topic_id=self.ctx.topic.id, title=s.title[:300], summary=s.summary,
                                          first_seen_at=now, last_reported_at=now, last_report_id=report.id,
                                          history=[{"report_id": report.id, "date": now.isoformat(),
                                                    "status": s.status}]))
                session.commit()
                return report.id

        report_id = await run_in_threadpool(write)
        await self._emit("info", f"Report R{report_id} saved", {"report_id": report_id})


def _dump(dossiers: list[StoryDossier]) -> str:
    return json.dumps([d.model_dump() for d in dossiers], ensure_ascii=False)
