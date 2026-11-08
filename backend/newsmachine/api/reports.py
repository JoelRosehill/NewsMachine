from __future__ import annotations

from datetime import datetime, timedelta

import markdown as md
from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from newsmachine.api.deps import SessionDep, SettingsDep, is_guest
from newsmachine.api.topics import guest_can_read, guest_topic_ids
from newsmachine.core.models import Perspective, Report, ReportTranslation, Run, RunEvent, Story, Topic, utcnow
from newsmachine.research.quality import check_report
from newsmachine.research.digest import render_markdown as render_report
from newsmachine.research.translate import story_titles, translated_data, translated_markdown

router = APIRouter(prefix="/api", tags=["reports"])

Lang = Query("en", pattern="^(en|lv)$", description="Show report text in this language (translated on first request)")


class ReportSummary(BaseModel):
    id: int
    run_id: int
    topic_id: int
    topic_name: str
    title: str
    tldr: str
    created_at: datetime
    read_at: datetime | None
    pinned: bool
    story_count: int
    source_count: int
    country_count: int


class PerspectiveOut(BaseModel):
    id: int
    story: str
    outlet_id: str | None
    outlet_name: str
    domain: str
    country: str | None
    region: str | None
    lat: float | None
    lng: float | None
    ownership: str | None
    reliability: str | None
    language: str | None
    url: str
    headline: str
    summary: str
    stance: str


class TranslationOut(BaseModel):
    language: str
    status: str  # pending | running | done | failed
    done: int
    total: int
    error: str | None


class ReportOut(ReportSummary):
    markdown: str
    html: str
    data: dict
    perspectives: list[PerspectiveOut]
    quality: dict
    translation: TranslationOut | None = None


class CostsOut(BaseModel):
    last_24h: float
    last_7d: float
    last_30d: float
    runs_30d: int
    average_per_report_30d: float | None


class ReportPatch(BaseModel):
    pinned: bool | None = None
    read: bool | None = None


class EventOut(BaseModel):
    id: int
    stage: str
    kind: str
    title: str
    payload: dict | None
    created_at: datetime


def render_markdown(text: str) -> str:
    # Neutralise raw HTML from the model; markdown syntax itself never needs "<".
    return md.markdown(text.replace("<", "&lt;"), extensions=["extra", "sane_lists"])


def _summary(report: Report, topic_name: str, segments: dict | None = None) -> dict:
    data = report.data or {}
    segments = segments or {}
    return dict(
        id=report.id, run_id=report.run_id, topic_id=report.topic_id, topic_name=topic_name,
        title=segments.get("title", report.title), tldr=segments.get("tldr", report.tldr),
        created_at=report.created_at, read_at=report.read_at,
        pinned=report.pinned, story_count=len(data.get("stories", [])),
        source_count=len(data.get("sources", [])),
        country_count=len(data.get("coverage", {}).get("countries", {})),
    )


def _get(session, report_id: int, request: Request | None = None) -> Report:
    report = session.get(Report, report_id)
    if report is None or (request is not None and is_guest(request)
                          and not guest_can_read(session, request.state.device_id, report.topic_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return report


def _translations(session, report_ids: list[int], lang: str) -> dict[int, dict]:
    """Stored segments per report (finished or partial) for list views; never starts new work."""
    if lang == "en" or not report_ids:
        return {}
    rows = session.scalars(select(ReportTranslation).where(ReportTranslation.report_id.in_(report_ids),
                                                           ReportTranslation.language == lang))
    return {r.report_id: r.segments or {} for r in rows}


class StoryOut(BaseModel):
    id: int
    title: str
    summary: str
    first_seen_at: datetime
    last_reported_at: datetime
    last_report_id: int | None
    report_count: int
    history: list


@router.get("/reports", response_model=list[ReportSummary])
def list_reports(request: Request, session: SessionDep, topic_id: int | None = None, pinned: bool | None = None,
                 unread: bool | None = None, q: str | None = Query(None, max_length=200),
                 since: datetime | None = None, until: datetime | None = None,
                 limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 lang: str = Lang) -> list[ReportSummary]:
    query = (select(Report, Topic.name).join(Topic, Topic.id == Report.topic_id)
             .order_by(Report.created_at.desc()).limit(limit).offset(offset))
    if is_guest(request):
        query = query.where(Topic.shared.is_(True), Topic.id.in_(guest_topic_ids(request.state.device_id)))
    if topic_id is not None:
        query = query.where(Report.topic_id == topic_id)
    if pinned is not None:
        query = query.where(Report.pinned.is_(pinned))
    if unread is not None:
        query = query.where(Report.read_at.is_(None) if unread else Report.read_at.is_not(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Report.title.ilike(like), Report.tldr.ilike(like), Report.markdown.ilike(like)))
    if since is not None:
        query = query.where(Report.created_at >= since)
    if until is not None:
        query = query.where(Report.created_at < until)
    rows = session.execute(query).all()
    translated = _translations(session, [r.id for r, _ in rows], lang)
    return [ReportSummary(**_summary(r, name, translated.get(r.id))) for r, name in rows]


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: int, request: Request, session: SessionDep, settings: SettingsDep,
               lang: str = Lang) -> ReportOut:
    report = _get(session, report_id, request)
    topic = session.get(Topic, report.topic_id)
    perspectives = session.scalars(select(Perspective).where(Perspective.report_id == report.id)).all()
    takes = [PerspectiveOut.model_validate(p, from_attributes=True) for p in perspectives]
    data, markdown, segments, translation = report.data or {}, report.markdown, {}, None
    if lang != "en":
        row = request.app.state.translator.ensure(session, report.id, lang)
        if row is not None:
            # Lay whatever is translated so far over the English: the page fills in as the work goes on.
            segments = row.segments or {}
            data, markdown = translated_data(data, segments), translated_markdown(markdown, segments)
            titles = story_titles(report.data or {}, segments)
            for take in takes:
                take.summary = segments.get(f"p.{take.id}.summary", take.summary)
                take.stance = segments.get(f"p.{take.id}.stance", take.stance)
                take.story = titles.get(take.story, take.story)
            translation = TranslationOut(language=lang, status=row.status, done=row.done_segments,
                                         total=row.total_segments, error=row.error)
    generated = data.get("markdown_generated")  # nothing more to read than the page shows
    return ReportOut(
        **_summary(report, topic.name if topic else "", segments), markdown="" if generated else markdown,
        html="" if generated else render_markdown(markdown), data=data, perspectives=takes,
        quality=check_report(report, list(perspectives), settings, lang), translation=translation,
    )


@router.get("/costs", response_model=CostsOut)
def costs(session: SessionDep) -> CostsOut:
    """DeepSeek spend, from each run's token accounting (all attempts included) plus report translations."""
    now = utcnow()

    def spent(days: float) -> float:
        since = now - timedelta(days=days)
        research = session.scalar(select(func.coalesce(func.sum(Run.cost_usd), 0.0)).where(Run.created_at >= since))
        translation = session.scalar(select(func.coalesce(func.sum(ReportTranslation.cost_usd), 0.0))
                                     .where(ReportTranslation.created_at >= since))
        return round(float(research or 0) + float(translation or 0), 2)

    month = now - timedelta(days=30)
    runs = session.scalar(select(func.count(Run.id)).where(Run.created_at >= month)) or 0
    reports = session.scalar(select(func.count(Report.id)).join(Run, Run.id == Report.run_id)
                             .where(Run.created_at >= month)) or 0
    month_cost = spent(30)
    return CostsOut(last_24h=spent(1), last_7d=spent(7), last_30d=month_cost, runs_30d=runs,
                    average_per_report_30d=round(month_cost / reports, 2) if reports else None)


@router.patch("/reports/{report_id}", response_model=ReportSummary)
def update_report(report_id: int, body: ReportPatch, session: SessionDep, lang: str = Lang) -> ReportSummary:
    report = _get(session, report_id)
    if body.pinned is not None:
        report.pinned = body.pinned
    if body.read is not None:
        report.read_at = utcnow() if body.read else None
    session.commit()
    topic = session.get(Topic, report.topic_id)
    return ReportSummary(**_summary(report, topic.name if topic else "",
                                    _translations(session, [report.id], lang).get(report.id)))


@router.get("/reports/{report_id}/markdown", response_class=PlainTextResponse)
def export_markdown(report_id: int, request: Request, session: SessionDep,
                    lang: str = Lang) -> PlainTextResponse:
    report = _get(session, report_id, request)
    topic = session.get(Topic, report.topic_id)
    segments = _translations(session, [report.id], lang).get(report.id, {})
    if (report.data or {}).get("markdown_generated"):
        body = render_report(translated_data(report.data, segments), lang if segments else "en")
    else:
        body = translated_markdown(report.markdown, segments)
    text = (f"# {segments.get('title', report.title)}\n\n"
            f"*{topic.name if topic else ''} · {report.created_at:%Y-%m-%d %H:%M} UTC*\n\n"
            f"> {segments.get('tldr', report.tldr)}\n\n{body}\n")
    suffix = f"-{lang}" if segments else ""
    filename = f"newsmachine-report-{report.id}-{report.created_at:%Y%m%d}{suffix}.md"
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/topics/{topic_id}/stories", response_model=list[StoryOut], tags=["reports"])
def topic_stories(topic_id: int, request: Request, session: SessionDep, limit: int = Query(100, ge=1, le=500),
                  lang: str = Lang) -> list[StoryOut]:
    if is_guest(request) and not guest_can_read(session, request.state.device_id, topic_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    stories = session.scalars(select(Story).where(Story.topic_id == topic_id)
                              .order_by(Story.last_reported_at.desc()).limit(limit)).all()
    out = [StoryOut.model_validate(s, from_attributes=True) for s in stories]
    # A followed story reads in the language of the report that last carried it, matched by title.
    report_ids = sorted({s.last_report_id for s in stories if s.last_report_id})
    translated = _translations(session, report_ids, lang)
    reports = {r.id: r for r in session.scalars(select(Report).where(Report.id.in_(translated)))} if translated else {}
    for story, row in zip(stories, out):
        segments = translated.get(story.last_report_id or 0)
        report = reports.get(story.last_report_id or 0)
        if not segments or report is None:
            continue
        for i, s in enumerate((report.data or {}).get("stories", [])):
            if isinstance(s, dict) and s.get("title") == story.title:
                row.title = segments.get(f"data.stories.{i}.title", row.title)
                row.summary = segments.get(f"data.stories.{i}.summary", row.summary)
                break
    return out


@router.delete("/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(report_id: int, session: SessionDep) -> None:
    session.delete(_get(session, report_id))
    session.commit()


@router.get("/runs/{run_id}/events", response_model=list[EventOut])
def run_events(run_id: int, session: SessionDep, after: int = 0) -> list[EventOut]:
    events = session.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > after)
                             .order_by(RunEvent.id)).all()
    return [EventOut.model_validate(e, from_attributes=True) for e in events]
