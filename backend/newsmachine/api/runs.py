from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select

from newsmachine.api.deps import SessionDep
from newsmachine.core.models import Run, RunEvent

router = APIRouter(prefix="/api/runs", tags=["runs"])


class RunOut(BaseModel):
    id: int
    topic_id: int
    slot_at: datetime | None
    trigger: str
    status: str
    stage: str | None
    attempts: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    heartbeat_at: datetime | None
    tokens_in: int
    tokens_cached: int
    tokens_out: int
    cost_usd: float
    topic_name: str
    report_id: int | None

    @classmethod
    def of(cls, run: Run) -> RunOut:
        return cls.model_validate({
            **{k: getattr(run, k) for k in cls.model_fields if hasattr(run, k) and k not in ("topic_name", "report_id")},
            "topic_name": run.topic.name if run.topic else "",
            "report_id": run.report.id if run.report else None,
        })


class StageStat(BaseModel):
    stage: str
    started_at: datetime
    events: int
    tool_calls: int


class RunDetail(RunOut):
    stages: list[StageStat]


@router.get("", response_model=list[RunOut])
def list_runs(session: SessionDep, topic_id: int | None = None,
              limit: int = Query(50, ge=1, le=500)) -> list[RunOut]:
    query = select(Run).order_by(Run.created_at.desc()).limit(limit)
    if topic_id is not None:
        query = query.where(Run.topic_id == topic_id)
    return [RunOut.of(r) for r in session.scalars(query)]


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: int, session: SessionDep) -> RunDetail:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found.")
    rows = session.execute(
        select(RunEvent.stage, func.min(RunEvent.created_at), func.count(RunEvent.id),
               func.sum(func.iif(RunEvent.kind == "tool", 1, 0)))
        # Only the latest attempt: an interrupted run starts over and logs every stage again.
        .where(RunEvent.run_id == run_id, RunEvent.created_at >= (run.started_at or run.created_at))
        .group_by(RunEvent.stage).order_by(func.min(RunEvent.id))
    ).all()
    stages = [StageStat(stage=s, started_at=t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t,
                        events=n, tool_calls=tools or 0) for s, t, n, tools in rows]
    return RunDetail(**RunOut.of(run).model_dump(), stages=stages)
