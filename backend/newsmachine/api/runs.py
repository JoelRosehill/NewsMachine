from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from newsmachine.api.deps import SessionDep
from newsmachine.core.models import Run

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

    @classmethod
    def of(cls, run: Run) -> RunOut:
        return cls.model_validate(run, from_attributes=True)


@router.get("", response_model=list[RunOut])
def list_runs(session: SessionDep, topic_id: int | None = None,
              limit: int = Query(50, ge=1, le=500)) -> list[RunOut]:
    query = select(Run).order_by(Run.created_at.desc()).limit(limit)
    if topic_id is not None:
        query = query.where(Run.topic_id == topic_id)
    return [RunOut.of(r) for r in session.scalars(query)]


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: int, session: SessionDep) -> RunOut:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found.")
    return RunOut.of(run)
