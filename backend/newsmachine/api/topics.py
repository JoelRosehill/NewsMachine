from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, select

from newsmachine.api.deps import ExecutorDep, SchedulerDep, SessionDep, SettingsDep, is_guest
from newsmachine.api.runs import RunOut
from newsmachine.core.models import RUN_ACTIVE_STATUSES, Run, Topic, utcnow
from newsmachine.core.schedule import ScheduleSpec, next_send

router = APIRouter(prefix="/api/topics", tags=["topics"])

SCHEDULE_FIELDS = ("cadence", "weekday", "send_time", "timezone", "active")
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


def _check_timezone(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"Unknown timezone '{value}'") from None
    return value


class TopicFields(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    instructions: str = Field(min_length=1, max_length=8000)
    cadence: Literal["daily", "weekly", "manual"] = "daily"
    weekday: int | None = Field(None, ge=0, le=6)
    send_time: str = Field(pattern=HHMM)
    timezone: str | None = None
    active: bool = True
    shared: bool = False

    _tz = field_validator("timezone")(_check_timezone)

    @field_validator("name", "instructions")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def _weekly_needs_weekday(self) -> TopicFields:
        if self.cadence == "weekly" and self.weekday is None:
            raise ValueError("weekday is required for weekly topics")
        if self.cadence in ("daily", "manual"):
            self.weekday = None
        return self


class TopicPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    instructions: str | None = Field(None, min_length=1, max_length=8000)
    cadence: Literal["daily", "weekly", "manual"] | None = None
    weekday: int | None = Field(None, ge=0, le=6)
    send_time: str | None = Field(None, pattern=HHMM)
    timezone: str | None = None
    active: bool | None = None
    shared: bool | None = None

    _tz = field_validator("timezone")(_check_timezone)


class TopicOut(BaseModel):
    id: int
    name: str
    instructions: str
    cadence: str
    weekday: int | None
    send_time: str
    timezone: str
    active: bool
    shared: bool
    created_at: datetime
    updated_at: datetime
    next_send_at: datetime | None
    next_research_at: datetime | None
    last_run: RunOut | None
    run_count: int


def _to_out(session, topic: Topic, lead: timedelta, guest: bool = False) -> TopicOut:
    last = session.scalars(
        select(Run).where(Run.topic_id == topic.id).order_by(Run.created_at.desc()).limit(1)
    ).first()
    count = session.scalar(select(func.count()).select_from(Run).where(Run.topic_id == topic.id))
    send = next_send(ScheduleSpec.of(topic), utcnow()) if topic.active else None
    return TopicOut(
        id=topic.id, name=topic.name, instructions=topic.instructions, cadence=topic.cadence,
        weekday=topic.weekday, send_time=topic.send_time, timezone=topic.timezone,
        active=topic.active, shared=topic.shared, created_at=topic.created_at, updated_at=topic.updated_at,
        next_send_at=send, next_research_at=send - lead if send else None,
        last_run=RunOut.of(last) if last else None, run_count=count or 0,
    ).model_copy(update={"instructions": ""} if guest else {})  # guests aren't shown how a topic is briefed


def _get(session, topic_id: int) -> Topic:
    topic = session.get(Topic, topic_id)
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    return topic


@router.get("", response_model=list[TopicOut])
def list_topics(request: Request, session: SessionDep, settings: SettingsDep) -> list[TopicOut]:
    lead = timedelta(minutes=settings.lead_minutes)
    guest = is_guest(request)
    query = select(Topic).order_by(Topic.created_at)
    if guest:
        query = query.where(Topic.shared.is_(True))
    return [_to_out(session, t, lead, guest) for t in session.scalars(query).all()]


@router.post("", response_model=TopicOut, status_code=status.HTTP_201_CREATED)
def create_topic(body: TopicFields, session: SessionDep, settings: SettingsDep,
                 scheduler: SchedulerDep) -> TopicOut:
    data = body.model_dump()
    data["timezone"] = data["timezone"] or settings.default_timezone
    topic = Topic(**data)
    session.add(topic)
    session.commit()
    scheduler.wake()
    return _to_out(session, topic, timedelta(minutes=settings.lead_minutes))


@router.get("/{topic_id}", response_model=TopicOut)
def get_topic(topic_id: int, request: Request, session: SessionDep, settings: SettingsDep) -> TopicOut:
    guest = is_guest(request)
    topic = _get(session, topic_id)
    if guest and not topic.shared:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    return _to_out(session, topic, timedelta(minutes=settings.lead_minutes), guest)


@router.patch("/{topic_id}", response_model=TopicOut)
def update_topic(topic_id: int, body: TopicPatch, session: SessionDep, settings: SettingsDep,
                 scheduler: SchedulerDep) -> TopicOut:
    topic = _get(session, topic_id)
    changes = body.model_dump(exclude_unset=True)
    for key in ("name", "instructions", "cadence", "send_time", "timezone", "active", "shared"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be null.")

    current = {k: getattr(topic, k) for k in TopicFields.model_fields}
    try:
        merged = TopicFields.model_validate({**current, **changes})
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False)) from None

    schedule_changed = any(getattr(topic, k) != getattr(merged, k) for k in SCHEDULE_FIELDS)
    for key, value in merged.model_dump().items():
        setattr(topic, key, value)
    if schedule_changed:
        topic.schedule_changed_at = utcnow()
    session.commit()
    scheduler.wake()
    return _to_out(session, topic, timedelta(minutes=settings.lead_minutes))


@router.delete("/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(topic_id: int, session: SessionDep, executor: ExecutorDep) -> None:
    topic = _get(session, topic_id)
    active = session.scalars(
        select(Run.id).where(Run.topic_id == topic.id, Run.status.in_(RUN_ACTIVE_STATUSES))
    ).all()
    session.delete(topic)
    session.commit()
    for run_id in active:
        executor.cancel_threadsafe(run_id)


@router.post("/{topic_id}/run", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
def run_now(topic_id: int, session: SessionDep, executor: ExecutorDep) -> RunOut:
    topic = _get(session, topic_id)
    active = session.scalar(
        select(Run.id).where(Run.topic_id == topic.id, Run.status.in_(RUN_ACTIVE_STATUSES))
    )
    if active is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This topic is already being researched.")
    run = Run(topic_id=topic.id, slot_at=None, trigger="manual")
    session.add(run)
    session.commit()
    executor.dispatch_threadsafe(run.id)
    return RunOut.of(run)
