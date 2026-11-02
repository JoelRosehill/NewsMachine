"""The reader's layer of a report, written once the research is done.

The research stages produce the material: story dossiers, checked claims, regional perspectives. This step turns
it into what the page shows: a headline and short summary, the researched text of each story, a one-line gist for
every item further down (regional views, fault lines, consensus, blindspots) with the few worth the reader's time
picked out, and what to watch next. A second pass proofreads it against the evidence.

It replaces the long written report, which retold the same research a second time.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import select

from newsmachine.core.config import Settings
from newsmachine.core.db import Database
from newsmachine.core.models import Evidence, Report, ReportTranslation, Run, Topic
from newsmachine.research import prompts
from newsmachine.research.agent import DeepSeekAgent
from newsmachine.research.schemas import Digest, DigestReview, StoryDossier
from newsmachine.sources.countries import REGIONS, country
from newsmachine.sources.registry import Registry

log = logging.getLogger("newsmachine.research")

CITATION = re.compile(r"\bE(\d+)\b")
CITE_GROUP = re.compile(r"(\s?)[(\[]\s*E\d+(?:\s*[,;]\s*E\d+)*\s*[)\]]")
NUMBERED = re.compile(r"\s*(?=\b\d\)\s)")  # same split as splitNumbered() in the web app
SUMMARY_WORDS = 80


def split_numbered(text: str | None) -> list[str]:
    return [t.strip() for t in NUMBERED.split(text or "") if t.strip()]


def section_items(views: dict) -> list[tuple[str, str, str]]:
    """(id, kind, text) for every item below the stories; the web app derives the same ids."""
    items = [(f"R:{r['region']}", f"How {REGIONS.get(r['region'], r['region'])} media frame it", r["summary"])
             for r in views.get("regions") or [] if r.get("summary")]
    items += [(f"F{i}", "Where the narratives clash", text)
              for i, text in enumerate(split_numbered(views.get("fault_lines")), start=1)]
    if views.get("consensus"):
        items.append(("C", "What nearly everyone agrees on", views["consensus"]))
    items += [(f"B{i}", "Blindspot", b["description"])
              for i, b in enumerate(views.get("blindspots") or [], start=1) if b.get("description")]
    return items


def evidence_rows(db: Database, run_id: int) -> dict[int, Evidence]:
    with db.session() as session:
        return {e.id: e for e in session.scalars(select(Evidence).where(Evidence.run_id == run_id))}


def evidence_table(evidence: dict[int, Evidence], registry: Registry, dossiers: list[StoryDossier]) -> str:
    used = sorted({n.evidence_id for d in dossiers for n in d.sources}
                  | {i for d in dossiers for f in d.facts for i in f.evidence_ids})
    rows = []
    for i in used:
        ev = evidence.get(i)
        if ev is None:
            continue
        outlet = registry.get(ev.outlet_id) if ev.outlet_id else None
        who = (f"{outlet.name} | {outlet.country} | {outlet.ownership} | reliability {outlet.reliability}"
               if outlet else f"{ev.domain} | {ev.country or '??'} | unregistered")
        rows.append(f"E{ev.id} | {who} | {ev.title}")
    return "\n".join(rows)


def previous_context(db: Database, topic_id: int, before: int | None = None) -> str:
    """The last report on this topic, briefly, so the briefing can say what shifted since."""
    with db.session() as session:
        query = select(Report).where(Report.topic_id == topic_id).order_by(Report.id.desc()).limit(1)
        if before is not None:
            query = query.where(Report.id < before)
        report = session.scalar(query)
        if report is None:
            return "none (this is the first report on the topic)"
        data = report.data or {}
        notes = (data.get("digest") or {}).get("notes")
        if notes:
            lines = [f"{n['id']}: {n['headline']}" for n in notes]
        else:
            lines = [f"{i}: {text[:300]}" for i, _kind, text in section_items(data.get("perspectives") or {})]
        return f"{report.created_at:%Y-%m-%d}: {report.title}\n" + "\n".join(lines)


def _strip_unknown(text: str, valid: set[int]) -> str:
    """Drop citations to evidence that doesn't exist (and brackets left empty)."""
    def group(m: re.Match) -> str:
        kept = [f"E{i}" for i in CITATION.findall(m.group(0)) if int(i) in valid]
        return f"{m.group(1)}({', '.join(kept)})" if kept else ""
    text = CITE_GROUP.sub(group, text)
    return CITATION.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", text)


async def write_digest(agent: DeepSeekAgent, *, cadence: str, topic: str, focus: str, key_questions: list[str],
                       stories: list[dict], covered: list[str], dossiers: list[StoryDossier], claims: list[dict],
                       views: dict, table: str, valid: set[int], previous: str) -> Digest:
    items = section_items(views)
    story_keys = [s["key"] for s in stories]
    note_ids = [i for i, _k, _t in items]

    async def validate(d: Digest, rejections: int) -> str | None:
        problems = []
        if missing := [k for k in story_keys if k not in {s.key for s in d.stories}]:
            problems.append(f"no text for stories {missing}")
        if missing := [i for i in note_ids if i not in {n.id for n in d.notes}]:
            problems.append(f"no note for section items {missing}")
        if unknown := sorted({int(i) for s in d.stories for i in CITATION.findall(s.text)} - valid):
            problems.append(f"evidence numbers {unknown} do not exist; cite only the valid evidence")
        if (words := len(d.tldr.split())) > SUMMARY_WORDS:
            problems.append(f"the tldr has {words} words; at most {SUMMARY_WORDS}")
        return "; ".join(problems) if problems and rejections < 2 else None

    digest = await agent.run_stage(
        system=prompts.DIGEST.format(cadence=cadence),
        user=(f"Topic: {topic}\nFocus: {focus}\nKey questions:\n- " + "\n- ".join(key_questions)
              + f"\n\nSTORIES (most important first):\n{json.dumps(stories, ensure_ascii=False)}"
              + ("\n\nAlready covered earlier, do NOT report as news: " + "; ".join(covered) if covered else "")
              + f"\n\nVALID EVIDENCE:\n{table}\n\nDOSSIERS:\n{_dump(dossiers)}"
              + f"\n\nCLAIMS:\n{json.dumps(claims, ensure_ascii=False)}"
              + "\n\nSECTIONS:\n" + "\n\n".join(f"[{i}] {kind}\n{text}" for i, kind, text in items)
              + f"\n\nPREVIOUS REPORT:\n{previous}"),
        schema=Digest, validate=validate, max_rounds=3,
    )
    digest.stories = [s for s in digest.stories if s.key in story_keys]
    digest.notes = [n for n in digest.notes if n.id in note_ids]
    return digest


async def review_digest(agent: DeepSeekAgent, digest: Digest, *, covered: list[str], dossiers: list[StoryDossier],
                        claims: list[dict], table: str, valid: set[int]) -> tuple[Digest, DigestReview]:
    stories = "\n\n".join(f"[{s.key}]\n{s.text}" for s in digest.stories)
    review = await agent.run_stage(
        system=prompts.REVIEW,
        user=(f"SUMMARY:\n{digest.tldr}\n\nSTORY TEXTS:\n{stories}\n\nWATCH:\n- " + "\n- ".join(digest.watch)
              + f"\n\nAlready covered before: {'; '.join(covered) or 'none'}"
              + f"\n\nVALID EVIDENCE:\n{table}\n\nDOSSIERS:\n{_dump(dossiers)}"
              + f"\n\nCLAIMS:\n{json.dumps(claims, ensure_ascii=False)}"),
        schema=DigestReview, max_rounds=3,
    )
    final = digest.model_copy(deep=True)
    if not review.ok:
        fixed = {s.key: s.text for s in review.stories}
        for s in final.stories:
            s.text = fixed.get(s.key, s.text)
        if review.tldr and len(review.tldr.split()) <= SUMMARY_WORDS:
            final.tldr = review.tldr
        if review.watch:
            final.watch = review.watch[:4]
    # Whatever the model did, never show a citation to evidence that doesn't exist.
    for s in final.stories:
        s.text = _strip_unknown(s.text, valid)
    final.watch = [_strip_unknown(w, valid) for w in final.watch]
    return final, review


def apply_digest(data: dict, digest: Digest) -> None:
    texts = {s.key: s.text for s in digest.stories}
    for story in data.get("stories") or []:
        if story.get("key") in texts:
            story["text"] = texts[story["key"]]
    data["digest"] = {"notes": [n.model_dump() for n in digest.notes], "watch": digest.watch}


def cited_ids(data: dict) -> list[int]:
    """Every evidence number the page cites, in reading order."""
    texts: list[str] = []
    for s in data.get("stories") or []:
        texts.append(s.get("text") or "")
    for c in data.get("claims") or []:
        texts.append(" ".join(f"E{i}" for i in c.get("evidence_ids") or []))
    views = data.get("perspectives") or {}
    texts += [r.get("summary") or "" for r in views.get("regions") or []]
    texts += [views.get("fault_lines") or "", views.get("consensus") or ""]
    texts += [b.get("description") or "" for b in views.get("blindspots") or []]
    texts += (data.get("digest") or {}).get("watch") or []
    return list(dict.fromkeys(int(i) for t in texts for i in CITATION.findall(t)))


def build_sources(ids: list[int], evidence: dict[int, Evidence], registry: Registry) -> list[dict]:
    sources = []
    for eid in ids:
        ev = evidence.get(eid)
        if ev is None:
            continue
        outlet = registry.get(ev.outlet_id) if ev.outlet_id else None
        sources.append({
            "n": len(sources) + 1, "evidence_id": eid, "url": ev.final_url, "title": ev.title,
            "outlet": outlet.name if outlet else ev.domain, "outlet_id": ev.outlet_id,
            "country": ev.country, "ownership": outlet.ownership if outlet else None,
            "reliability": outlet.reliability if outlet else None, "route": ev.route,
        })
    return sources


# ── Markdown export ────────────────────────────────────────────────────────

HEADINGS = {
    "en": {"stories": "The stories", "new": "NEW", "update": "UPDATE", "changed": "What changed",
           "regions": "How the world sees it", "clash": "Where the narratives clash",
           "consensus": "What nearly everyone agrees on", "blindspots": "Blindspots", "watch": "What to watch",
           "sources": "Sources"},
    "lv": {"stories": "Stāsti", "new": "JAUNS", "update": "PAPILDINĀJUMS", "changed": "Kas mainījies",
           "regions": "Kā to redz pasaule", "clash": "Kur naratīvi saduras",
           "consensus": "Par ko gandrīz visi ir vienisprātis", "blindspots": "Aklās zonas",
           "watch": "Kam sekot", "sources": "Avoti"},
}
REGIONS_LV = {
    "north_america": "Ziemeļamerika", "latin_america": "Latīņamerika", "western_europe": "Rietumeiropa",
    "eastern_europe": "Austrumeiropa", "russia_central_asia": "Krievija un Centrālāzija", "middle_east": "Tuvie Austrumi",
    "africa": "Āfrika", "south_asia": "Dienvidāzija", "east_asia": "Austrumāzija", "southeast_asia": "Dienvidaustrumāzija",
    "oceania": "Okeānija",
}


def render_markdown(data: dict, language: str = "en") -> str:
    """The report body as Markdown, put together from its parts (for the export and for search)."""
    h = HEADINGS.get(language, HEADINGS["en"])
    by_id = {s["evidence_id"]: s for s in data.get("sources") or []}

    def links(ids: list[str]) -> str:
        return ", ".join(f"[{s['n']}]({s['url']})" for i in ids if (s := by_id.get(int(i))))

    def cite(text: str) -> str:
        """"(E3, E9)" becomes numbered links to the sources."""
        text = CITE_GROUP.sub(lambda m: (m.group(1) + found) if (found := links(CITATION.findall(m.group(0)))) else "",
                              text or "")
        return CITATION.sub(lambda m: links([m.group(1)]), text)

    def region(key: str) -> str:
        return (REGIONS_LV if language == "lv" else REGIONS).get(key, key)

    out = [f"## {h['stories']}"]
    for s in data.get("stories") or []:
        out.append(f"### {s['title']}")
        out.append(f"**{h['new'] if s.get('status') == 'new' else h['update']}** {cite(s.get('text') or s.get('summary'))}")
        if s.get("status") == "update" and s.get("what_changed"):
            out.append(f"*{h['changed']}:* {s['what_changed']}")
    views = data.get("perspectives") or {}
    if views.get("regions"):
        out.append(f"## {h['regions']}")
        out += [f"**{region(r['region'])}.** {cite(r['summary'])}" for r in views["regions"]]
    if views.get("fault_lines"):
        out.append(f"## {h['clash']}")
        out += [cite(x) for x in split_numbered(views["fault_lines"])]
    if views.get("consensus"):
        out += [f"## {h['consensus']}", cite(views["consensus"])]
    if views.get("blindspots"):
        out.append(f"## {h['blindspots']}")
        out.append("\n".join(f"- {cite(b['description'])}" for b in views["blindspots"]))
    watch = (data.get("digest") or {}).get("watch") or []
    if watch:
        out += [f"## {h['watch']}", "\n".join(f"- {cite(w)}" for w in watch)]
    sources = data.get("sources") or []
    if sources:
        out.append(f"## {h['sources']}")
        out.append("\n".join(
            f"{s['n']}. **{s['outlet']}**"
            + (f" ({country(s['country']).name if country(s['country']) else s['country']}"
               f"{', ' + s['ownership'] if s['ownership'] else ''})" if s["country"] else "")
            + f" — [{s['title']}]({s['url']})" for s in sources))
    return "\n\n".join(out) + "\n"


def _dump(dossiers: list[StoryDossier]) -> str:
    return json.dumps([d.model_dump() for d in dossiers], ensure_ascii=False)


# ── Backfill ───────────────────────────────────────────────────────────────

async def redo_digest(settings: Settings, db: Database, registry: Registry, report_id: int) -> str:
    """Write the briefing layer for a report made before it existed. Its headline, summary and written report stay;
    the story texts, section notes and watch list are added, and its translations pick up the new passages."""
    with db.session() as session:
        report = session.get(Report, report_id)
        if report is None:
            raise SystemExit(f"No report {report_id}.")
        topic = session.get(Topic, report.topic_id)
        data: dict[str, Any] = json.loads(json.dumps(report.data or {}))
        run_id, topic_id, title, tldr = report.run_id, report.topic_id, report.title, report.tldr
        cadence, topic_name = (topic.cadence, topic.name) if topic else ("daily", "")
    if not data.get("stories"):
        return f"report {report_id} has no stories; nothing to do"

    async def quiet(*_args, **_kwargs) -> None:
        return None

    agent = DeepSeekAgent(settings, quiet)
    dossiers = [StoryDossier.model_validate(d) for d in data.get("dossiers") or []]
    evidence = evidence_rows(db, run_id)
    table = evidence_table(evidence, registry, dossiers)
    stories = [{k: s.get(k) for k in ("key", "title", "status", "what_changed", "importance", "summary")}
               for s in data["stories"]]
    brief = data.get("brief") or {}
    covered = [c["title"] for c in data.get("covered") or []]
    claims = data.get("claims") or []
    digest = await write_digest(
        agent, cadence=cadence, topic=topic_name, focus=brief.get("focus", ""),
        key_questions=brief.get("key_questions", []), stories=stories, covered=covered, dossiers=dossiers,
        claims=claims, views=data.get("perspectives") or {}, table=table, valid=set(evidence),
        previous=previous_context(db, topic_id, before=report_id))
    digest, review = await review_digest(agent, digest, covered=covered, dossiers=dossiers, claims=claims,
                                         table=table, valid=set(evidence))
    digest.title, digest.tldr = title, tldr  # already sent out; keep them
    apply_digest(data, digest)
    data["sources"] = build_sources(cited_ids(data), evidence, registry)

    with db.session() as session:
        report = session.get(Report, report_id)
        report.data = data
        run = session.get(Run, run_id)
        if run is not None:  # counts toward the research cost
            run.cost_usd = round(run.cost_usd + agent.usage.cost, 4)
        for row in session.scalars(select(ReportTranslation).where(ReportTranslation.report_id == report_id)):
            row.status = "pending"  # only the new passages are sent; the rest is kept
        session.commit()
    picked = sum(n.worth_reading for n in digest.notes)
    return (f"report {report_id}: {len(digest.stories)} story texts, {len(digest.notes)} notes ({picked} worth reading), "
            f"{len(digest.watch)} to watch; review {'passed' if review.ok else f'fixed {len(review.issues)} issues'}; "
            f"${agent.usage.cost:.3f}")
