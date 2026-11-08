"""Fixed public links to one story or a whole briefing: the JSON a client reads and the clipping page a reader gets."""

from __future__ import annotations

import html
import re
import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select

from newsmachine.api.deps import SessionDep, SettingsDep
from newsmachine.core.models import Evidence, Perspective, Report, ReportTranslation, ShareLink, Topic
from newsmachine.research.translate import translated_data

router = APIRouter(tags=["share"])

CITATIONS = re.compile(r"\s*\((?:E\d+)(?:\s*,\s*E\d+)*\)")
CLAIM_LABELS = {
    "confirmed": "Confirmed", "single_source": "Single source", "state_media_only": "State media only",
    "contested": "Contested", "unverified": "Unverified",
}
CLAIM_LABELS_LV = {
    "confirmed": "Apstiprināts", "single_source": "Viens avots", "state_media_only": "Tikai valsts mediji",
    "contested": "Apstrīdēts", "unverified": "Nepārbaudīts",
}
CLAIM_CLASSES = {
    "confirmed": "confirmed", "single_source": "single", "state_media_only": "state",
    "contested": "contested", "unverified": "unverified",
}
STORY_LABELS = {"new": "New", "update": "Update", "covered": "Covered"}
STORY_LABELS_LV = {"new": "Jauns", "update": "Papildināts", "covered": "Jau zināms"}
COPY = {
    "en": {"claims": "Checked claims", "takes": "How the papers tell it", "stories": "The stories",
           "changed": "What changed", "via": "Via", "footer": "A clipping from a private briefing"},
    "lv": {"claims": "Pārbaudītie apgalvojumi", "takes": "Kā to stāsta laikraksti", "stories": "Stāsti",
           "changed": "Kas mainījās", "via": "Avots", "footer": "Izgriezums no privāta pārskata"},
}
LANG = Query("en", pattern="^(en|lv)$", description="Clipping language: Latvian when a translation exists")


class ShareIn(BaseModel):
    story_key: str | None = None


class ShareCreatedOut(BaseModel):
    url: str
    token: str


class ClaimSourceOut(BaseModel):
    outlet: str
    title: str
    url: str


class ClaimOut(BaseModel):
    statement: str
    status: str
    sources: list[ClaimSourceOut]


class TakeOut(BaseModel):
    outlet_name: str
    country: str | None
    ownership: str | None
    headline: str
    summary: str
    stance: str
    url: str
    domain: str


class SharedStoryOut(BaseModel):
    key: str
    title: str
    status: str
    summary: str
    text: str
    what_changed: str | None
    claims: list[ClaimOut]
    takes: list[TakeOut]


class StoryLineOut(BaseModel):
    title: str
    status: str


class ShareOut(BaseModel):
    token: str
    kind: Literal["story", "summary"]
    report_id: int
    topic_name: str
    title: str
    tldr: str
    created_at: datetime
    story: SharedStoryOut | None
    stories: list[StoryLineOut]


def _story_key(value: str | None) -> str:
    """NULL and "" both mean the whole briefing summary."""
    return (value or "").strip()[:200]


def _int_ids(values) -> list[int]:
    ids: list[int] = []
    for value in values or []:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def _evidence(session, report: Report, claims: list[dict]) -> dict[int, Evidence]:
    ids = {i for claim in claims for i in _int_ids(claim.get("evidence_ids"))}
    if not ids:
        return {}
    rows = session.scalars(select(Evidence).where(Evidence.run_id == report.run_id, Evidence.id.in_(ids))).all()
    return {row.id: row for row in rows}


def _outlet_names(data: dict) -> dict[int, str]:
    """Evidence ids to outlet names, from the report's own source list."""
    names: dict[int, str] = {}
    for source in data.get("sources") or []:
        ids = _int_ids([source.get("evidence_id")])
        if ids and source.get("outlet"):
            names[ids[0]] = source["outlet"]
    return names


def _claim_out(claim: dict, evidence: dict[int, Evidence], outlets: dict[int, str]) -> ClaimOut:
    sources = []
    for evidence_id in _int_ids(claim.get("evidence_ids")):
        row = evidence.get(evidence_id)
        if row is None:
            continue
        sources.append(ClaimSourceOut(
            outlet=outlets.get(evidence_id) or row.outlet_id or row.domain,
            title=row.title, url=row.final_url or row.url,
        ))
    return ClaimOut(statement=claim.get("statement") or "", status=claim.get("status") or "unverified",
                    sources=sources)


def _takes(session, report: Report, story_title: str, segments: dict[str, str] | None = None) -> list[TakeOut]:
    rows = session.scalars(
        select(Perspective).where(Perspective.report_id == report.id, Perspective.story == story_title)
        .order_by(Perspective.id)
    ).all()
    segments = segments or {}
    return [
        TakeOut(outlet_name=p.outlet_name, country=p.country, ownership=p.ownership, headline=p.headline,
                summary=segments.get(f"p.{p.id}.summary", p.summary),
                stance=segments.get(f"p.{p.id}.stance", p.stance), url=p.url, domain=p.domain)
        for p in rows
    ]


def _segments(session, report: Report, lang: str) -> dict[str, str]:
    """The report's stored translation for a public clipping, once complete; English otherwise."""
    if lang == "en":
        return {}
    row = session.scalar(select(ReportTranslation).where(
        ReportTranslation.report_id == report.id, ReportTranslation.language == lang))
    return (row.segments or {}) if row is not None and row.status == "done" else {}


def _payload(session, link: ShareLink, report: Report, topic_name: str, lang: str = "en") -> ShareOut:
    segments = _segments(session, report, lang)
    data = translated_data(report.data or {}, segments) if segments else report.data or {}
    title = segments.get("title", report.title)
    tldr = segments.get("tldr", report.tldr)
    stories = [s for s in data.get("stories") or [] if isinstance(s, dict)]
    if not link.story_key:
        return ShareOut(
            token=link.token, kind="summary", report_id=report.id, topic_name=topic_name,
            title=title, tldr=tldr, created_at=report.created_at, story=None,
            stories=[StoryLineOut(title=s.get("title") or "", status=s.get("status") or "") for s in stories],
        )
    story = next((s for s in stories if s.get("key") == link.story_key), None)
    if story is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Story not found.")
    claims = [c for c in data.get("claims") or [] if isinstance(c, dict) and c.get("story_key") == link.story_key]
    evidence, outlets = _evidence(session, report, claims), _outlet_names(data)
    # Perspectives point at the story by its English title; the clipping may show the translated one.
    original = next((s for s in (report.data or {}).get("stories") or []
                     if isinstance(s, dict) and s.get("key") == link.story_key), {})
    takes = _takes(session, report, original.get("title") or "", segments)
    return ShareOut(
        token=link.token, kind="story", report_id=report.id, topic_name=topic_name,
        title=title, tldr=tldr, created_at=report.created_at,
        story=SharedStoryOut(
            key=link.story_key, title=story.get("title") or "", status=story.get("status") or "new",
            summary=story.get("summary") or "", text=story.get("text") or "",
            what_changed=story.get("what_changed"),
            claims=[_claim_out(c, evidence, outlets) for c in claims],
            takes=takes,
        ),
        stories=[],
    )


def _resolve(session, token: str) -> tuple[ShareLink, Report, Topic | None] | None:
    link = session.scalar(select(ShareLink).where(ShareLink.token == token))
    if link is None:
        return None
    report = session.get(Report, link.report_id)
    if report is None:
        return None
    return link, report, session.get(Topic, report.topic_id)


@router.post("/api/reports/{report_id}/share", response_model=ShareCreatedOut)
def create_share(report_id: int, session: SessionDep, body: ShareIn | None = None) -> ShareCreatedOut:
    """The fixed link for a story (or the whole summary): asking again returns the same link."""
    report = session.get(Report, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    story_key = _story_key(body.story_key if body is not None else None)
    if story_key and not any(isinstance(s, dict) and s.get("key") == story_key
                             for s in (report.data or {}).get("stories") or []):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Story not found.")
    link = session.scalar(select(ShareLink).where(
        ShareLink.report_id == report.id, ShareLink.story_key == story_key))
    if link is None:
        link = ShareLink(report_id=report.id, story_key=story_key, token=secrets.token_urlsafe(18))
        session.add(link)
        session.commit()
    return ShareCreatedOut(url=f"/share/{link.token}", token=link.token)


@router.get("/api/share/{token}", response_model=ShareOut)
def read_share(token: str, session: SessionDep, lang: str = LANG) -> ShareOut:
    resolved = _resolve(session, token)
    if resolved is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Share link not found.")
    link, report, topic = resolved
    return _payload(session, link, report, topic.name if topic else "", lang)


# ── The clipping page ───────────────────────────────────────────────────────

def _plain(text: str | None) -> str:
    return CITATIONS.sub("", text or "").strip()


def _clip(text: str | None, limit: int = 200) -> str:
    text = " ".join(_plain(text).split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _paragraphs(text: str | None) -> str:
    blocks = [html.escape(block).replace("\n", "<br>") for block in _plain(text).split("\n\n") if block.strip()]
    return "".join(f"<p>{block}</p>" for block in blocks)


def _canonical(request: Request, settings, token: str) -> str:
    base = settings.public_url.rstrip("/") if settings.public_url else str(request.base_url).rstrip("/")
    return f"{base}/share/{token}"


def _claims_html(claims: list[ClaimOut], lang: str) -> str:
    if not claims:
        return ""
    labels = CLAIM_LABELS_LV if lang == "lv" else CLAIM_LABELS
    items = []
    for claim in claims:
        cls = CLAIM_CLASSES.get(claim.status, "unverified")
        label = labels.get(claim.status, claim.status)
        source_links = ", ".join(
            f'<a href="{html.escape(source.url, quote=True)}">{html.escape(source.outlet)}</a>'
            for source in claim.sources
        )
        sources = f'<p class="via">{COPY[lang]["via"]} {source_links}</p>' if source_links else ""
        items.append(
            f'<li><p><span class="statusword st-{cls}">{html.escape(label)}</span> '
            f'{html.escape(claim.statement)}</p>{sources}</li>'
        )
    return (f'<section class="section"><h2>{html.escape(COPY[lang]["claims"])}</h2>'
            f'<ul class="claims">{"".join(items)}</ul></section>')


def _takes_html(takes: list[TakeOut], lang: str) -> str:
    if not takes:
        return ""
    clippings = []
    for take in takes:
        dateline = " · ".join(value for value in (take.country, take.ownership) if value)
        dateline = f'<span class="dateline">{html.escape(dateline)}</span>' if dateline else ""
        clippings.append(
            '<article class="take">'
            f'<header><span class="masthead">{html.escape(take.outlet_name)}</span>{dateline}</header>'
            f'<h3>{html.escape(take.headline)}</h3>'
            f'<p>{html.escape(take.summary)}</p>'
            f'<p class="stance">“{html.escape(take.stance)}”</p>'
            f'<p class="via"><a href="{html.escape(take.url, quote=True)}">{html.escape(take.domain)}</a></p>'
            '</article>'
        )
    return (f'<section class="section"><h2>{html.escape(COPY[lang]["takes"])}</h2>'
            f'{"".join(clippings)}</section>')


def _page(request: Request, settings, payload: ShareOut, lang: str) -> str:
    title = payload.story.title if payload.story else payload.title
    if payload.story is not None:
        description = _clip(payload.story.summary or payload.story.text)
    else:
        description = _clip(payload.tldr)
    canonical = _canonical(request, settings, payload.token)
    topic = html.escape(payload.topic_name)
    labels = COPY[lang]
    story_labels = STORY_LABELS_LV if lang == "lv" else STORY_LABELS
    date = payload.created_at.strftime("%d.%m.%Y" if lang == "lv" else "%d %B %Y")

    if payload.story is not None:
        story = payload.story
        status = story.status if story.status in STORY_LABELS else "new"
        changed = (f'<p class="changed"><span class="label">{html.escape(labels["changed"])}</span>'
                   f'{html.escape(story.what_changed)}</p>'
                   if status == "update" and story.what_changed else "")
        body = (
            f'<p class="kicker">{topic} · {date}</p>'
            f'<h1>{html.escape(story.title)}</h1>'
            f'<p class="statusline"><span class="statusword st-{status}">'
            f'{html.escape(story_labels.get(status, status))}</span></p>'
            f'{_paragraphs(story.text) or _paragraphs(story.summary)}'
            f'{changed}'
            f'{_claims_html(story.claims, lang)}'
            f'{_takes_html(story.takes, lang)}'
        )
    else:
        items = "".join(
            f'<li><span class="statusword st-{html.escape((s.status or "new") if s.status in STORY_LABELS else "new")}">'
            f'{html.escape(story_labels.get(s.status, s.status))}</span> {html.escape(s.title)}</li>'
            for s in payload.stories
        )
        body = (
            f'<p class="kicker">{topic} · {date}</p>'
            f'<h1>{html.escape(payload.title)}</h1>'
            f'<p class="lead">{html.escape(payload.tldr)}</p>'
            f'<section class="section"><h2>{html.escape(labels["stories"])}</h2>'
            f'<ol class="stories">{items}</ol></section>'
        )

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — NewsMachine</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<link rel="canonical" href="{html.escape(canonical, quote=True)}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="NewsMachine">
<meta property="og:title" content="{html.escape(title, quote=True)}">
<meta property="og:description" content="{html.escape(description, quote=True)}">
<meta property="og:url" content="{html.escape(canonical, quote=True)}">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="{html.escape(title, quote=True)}">
<meta name="twitter:description" content="{html.escape(description, quote=True)}">
<style>
:root {{
  --red:#d2231b; --red-ink:#c1201a; --on-red:#fff; --paper:#fdfdfb; --paper-2:#f3f3ef; --ink:#141414; --ink-2:#3f3f3d;
  --ink-3:#66665f; --rule:#141414; --rule-soft:#dedcd5;
  --st-confirmed:#2c7a4b; --st-contested:#9a5a00; --st-single:#5b5e66; --st-state:#c1201a; --st-unverified:#66665f;
  --caslon:"Libre Caslon Text","Iowan Old Style",Georgia,serif;
  --franklin:"Libre Franklin",-apple-system,"Segoe UI",sans-serif;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --red:#c9221a; --red-ink:#ff6a5e; --paper:#121211; --paper-2:#1b1b19; --ink:#edebe6; --ink-2:#cdcbc4; --ink-3:#a19f97;
    --rule:#edebe6; --rule-soft:#2e2d2a;
    --st-confirmed:#63b783; --st-contested:#e0a243; --st-single:#a8abb3; --st-state:#ff6a5e; --st-unverified:#a19f97;
  }}
}}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--paper); color:var(--ink); font-family:var(--caslon); font-size:1.0625rem;
  line-height:1.55; -webkit-font-smoothing:antialiased; }}
a {{ color:inherit; text-decoration-color:var(--red); text-underline-offset:2px; }}
.folio {{ background:var(--red); color:var(--on-red); display:flex; justify-content:space-between; gap:1rem;
  padding:.7rem 1.125rem; font-family:var(--franklin); font-size:.75rem; font-weight:800;
  letter-spacing:.14em; text-transform:uppercase; }}
.page {{ max-width:40rem; margin:0 auto; padding:2.4rem 1.125rem 3rem; border-bottom:1px solid var(--rule-soft); }}
.kicker {{ margin:0 0 .6rem; font-family:var(--franklin); font-size:.6875rem; font-weight:700;
  letter-spacing:.12em; text-transform:uppercase; color:var(--ink-3); }}
h1 {{ margin:0 0 1rem; font-family:var(--caslon); font-size:1.875rem; font-weight:700; line-height:1.12;
  letter-spacing:-.012em; }}
h2 {{ margin:2.4rem 0 .9rem; padding-top:.6rem; border-top:2px solid var(--rule); font-family:var(--franklin);
  font-size:.75rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; }}
h3 {{ margin:.4rem 0 .4rem; font-family:var(--caslon); font-size:1.125rem; line-height:1.25; }}
p {{ margin:0 0 .9rem; }}
.lead {{ font-size:1.1875rem; line-height:1.55; }}
.statusline {{ margin:0 0 1.4rem; }}
.statusword {{ display:inline-block; margin-right:.4rem; font-family:var(--franklin); font-size:.6875rem;
  font-weight:800; letter-spacing:.12em; text-transform:uppercase; }}
.st-new {{ color:var(--red-ink); }} .st-update {{ color:var(--st-contested); }} .st-covered {{ color:var(--ink-3); }}
.st-confirmed {{ color:var(--st-confirmed); }} .st-single {{ color:var(--st-single); }}
.st-state {{ color:var(--st-state); }} .st-contested {{ color:var(--st-contested); }}
.st-unverified {{ color:var(--st-unverified); }}
.changed {{ background:var(--paper-2); padding:.9rem 1.125rem; border-left:3px solid var(--ink); }}
.changed .label, .label {{ display:block; margin-bottom:.3rem; font-family:var(--franklin); font-size:.6875rem;
  font-weight:800; letter-spacing:.12em; text-transform:uppercase; color:var(--ink-3); }}
.claims {{ list-style:none; margin:0; padding:0; }}
.claims li {{ padding:1rem 0; border-top:1px solid var(--rule-soft); }}
.claims li:first-child {{ border-top:0; padding-top:0; }}
.via {{ margin:.4rem 0 0; font-family:var(--franklin); font-size:.8125rem; color:var(--ink-3); }}
.take {{ margin:0 0 1.4rem; padding:0 0 1.4rem; border-bottom:1px solid var(--rule-soft); }}
.take header {{ display:flex; flex-wrap:wrap; justify-content:space-between; gap:.4rem 1rem;
  padding-bottom:.3rem; border-bottom:1px solid var(--rule); }}
.masthead {{ font-family:var(--caslon); font-size:.9375rem; font-weight:700; letter-spacing:.05em;
  text-transform:uppercase; }}
.dateline {{ font-family:var(--franklin); font-size:.6875rem; font-weight:600; letter-spacing:.1em;
  text-transform:uppercase; color:var(--ink-3); }}
.stance {{ font-style:italic; color:var(--ink-2); }}
.stories {{ margin:0; padding-left:1.4rem; }}
.stories li {{ margin:.6rem 0; }}
footer {{ max-width:40rem; margin:0 auto; padding:1.4rem 1.125rem 3rem; font-family:var(--franklin);
  font-size:.75rem; font-weight:600; letter-spacing:.08em; text-transform:uppercase; color:var(--ink-3); }}
footer .dot {{ color:var(--red); }}
</style>
</head>
<body>
<header class="folio"><span>NewsMachine</span><span>{topic}</span></header>
<main class="page">
{body}
</main>
<footer>NewsMachine <span class="dot">■</span> {topic} <span class="dot">■</span> {html.escape(labels["footer"])}</footer>
</body>
</html>"""


def _not_found_page() -> str:
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Clipping not found — NewsMachine</title>
<style>
:root { --red:#d2231b; --paper:#fdfdfb; --ink:#141414; --ink-3:#66665f;
  --caslon:"Libre Caslon Text","Iowan Old Style",Georgia,serif; --franklin:"Libre Franklin",-apple-system,"Segoe UI",sans-serif; }
@media (prefers-color-scheme: dark) { :root { --red:#c9221a; --paper:#121211; --ink:#edebe6; --ink-3:#a19f97; } }
body { margin:0; background:var(--paper); color:var(--ink); font-family:var(--caslon); }
.folio { background:var(--red); color:#fff; padding:.7rem 1.125rem; font-family:var(--franklin);
  font-size:.75rem; font-weight:800; letter-spacing:.14em; text-transform:uppercase; }
main { max-width:40rem; margin:0 auto; padding:3rem 1.125rem; }
h1 { font-size:1.875rem; line-height:1.12; }
p { color:var(--ink-3); }
</style>
</head>
<body>
<header class="folio">NewsMachine</header>
<main>
<h1>This clipping isn't here.</h1>
<p>The link may be wrong, or the story it pointed to has been removed.</p>
</main>
</body>
</html>"""


@router.get("/share/{token}", response_class=HTMLResponse, include_in_schema=False)
def share_page(token: str, request: Request, session: SessionDep, settings: SettingsDep,
               lang: str | None = Query(None, pattern="^(en|lv)$")) -> HTMLResponse:
    resolved = _resolve(session, token)
    if resolved is None:
        return HTMLResponse(_not_found_page(), status_code=404)
    link, report, topic = resolved
    language = lang or ("lv" if request.headers.get("accept-language", "").lower().startswith("lv") else "en")
    try:
        payload = _payload(session, link, report, topic.name if topic else "", language)
    except HTTPException:
        return HTMLResponse(_not_found_page(), status_code=404)
    return HTMLResponse(_page(request, settings, payload, language),
                        headers={"Vary": "Accept-Language", "Cache-Control": "no-cache"})
