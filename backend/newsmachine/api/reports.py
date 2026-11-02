from __future__ import annotations

from datetime import datetime

import markdown as md
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from newsmachine.api.deps import SessionDep
from newsmachine.core.models import Perspective, Report, RunEvent, Topic, utcnow

router = APIRouter(prefix="/api", tags=["reports"])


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


class ReportOut(ReportSummary):
    markdown: str
    html: str
    data: dict
    perspectives: list[PerspectiveOut]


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


def _summary(report: Report, topic_name: str) -> dict:
    data = report.data or {}
    return dict(
        id=report.id, run_id=report.run_id, topic_id=report.topic_id, topic_name=topic_name,
        title=report.title, tldr=report.tldr, created_at=report.created_at, read_at=report.read_at,
        pinned=report.pinned, story_count=len(data.get("stories", [])),
        source_count=len(data.get("sources", [])),
        country_count=len(data.get("coverage", {}).get("countries", {})),
    )


def _get(session, report_id: int) -> Report:
    report = session.get(Report, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    return report


@router.get("/reports", response_model=list[ReportSummary])
def list_reports(session: SessionDep, topic_id: int | None = None, pinned: bool | None = None,
                 limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)) -> list[ReportSummary]:
    query = (select(Report, Topic.name).join(Topic, Topic.id == Report.topic_id)
             .order_by(Report.created_at.desc()).limit(limit).offset(offset))
    if topic_id is not None:
        query = query.where(Report.topic_id == topic_id)
    if pinned is not None:
        query = query.where(Report.pinned.is_(pinned))
    return [ReportSummary(**_summary(r, name)) for r, name in session.execute(query)]


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: int, session: SessionDep) -> ReportOut:
    report = _get(session, report_id)
    topic = session.get(Topic, report.topic_id)
    perspectives = session.scalars(select(Perspective).where(Perspective.report_id == report.id)).all()
    return ReportOut(
        **_summary(report, topic.name if topic else ""), markdown=report.markdown,
        html=render_markdown(report.markdown), data=report.data or {},
        perspectives=[PerspectiveOut.model_validate(p, from_attributes=True) for p in perspectives],
    )


@router.patch("/reports/{report_id}", response_model=ReportSummary)
def update_report(report_id: int, body: ReportPatch, session: SessionDep) -> ReportSummary:
    report = _get(session, report_id)
    if body.pinned is not None:
        report.pinned = body.pinned
    if body.read is not None:
        report.read_at = utcnow() if body.read else None
    session.commit()
    topic = session.get(Topic, report.topic_id)
    return ReportSummary(**_summary(report, topic.name if topic else ""))


@router.delete("/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(report_id: int, session: SessionDep) -> None:
    session.delete(_get(session, report_id))
    session.commit()


@router.get("/runs/{run_id}/events", response_model=list[EventOut])
def run_events(run_id: int, session: SessionDep, after: int = 0) -> list[EventOut]:
    events = session.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > after)
                             .order_by(RunEvent.id)).all()
    return [EventOut.model_validate(e, from_attributes=True) for e in events]
