from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import delete, func, select

from newsmachine.api.auth import revoke_access
from newsmachine.api.deps import ExecutorDep, SchedulerDep, SessionDep, SettingsDep, is_guest
from newsmachine.api.runs import RunOut
from newsmachine.core.models import RUN_ACTIVE_STATUSES, Device, GuestAccess, Run, Topic, utcnow
from newsmachine.core.schedule import ScheduleSpec, next_send

router = APIRouter(prefix="/api/topics", tags=["topics"])
guest_router = APIRouter(prefix="/api/guests", tags=["guests"])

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


class GuestLinkOut(BaseModel):
    url: str
    guests: int
    shared: bool


class GuestTopicOut(BaseModel):
    id: int
    name: str
    notify: bool


class NotifyIn(BaseModel):
    notify: bool


def guest_can_read(session, device_id: int | None, topic_id: int) -> bool:
    """A guest may read a shared topic only while the owner has let that device into it."""
    if device_id is None:
        return False
    topic = session.get(Topic, topic_id)
    if topic is None or not topic.shared:
        return False
    return session.scalar(select(GuestAccess.id).where(
        GuestAccess.device_id == device_id, GuestAccess.topic_id == topic_id)) is not None


def guest_topic_ids(device_id: int):
    """Subquery for the topics one guest device may read."""
    return select(GuestAccess.topic_id).where(GuestAccess.device_id == device_id)


def _guest_link_out(session, topic: Topic) -> GuestLinkOut:
    guests = session.scalar(
        select(func.count(func.distinct(GuestAccess.device_id)))
        .join(Device, Device.id == GuestAccess.device_id)
        .where(GuestAccess.topic_id == topic.id, Device.role == "guest", Device.revoked_at.is_(None))
    )
    url = f"/guest/{topic.guest_token}" if topic.guest_token and topic.shared else ""
    return GuestLinkOut(url=url, guests=guests or 0, shared=topic.shared)


def _drop_topic_access(session, topic_id: int) -> None:
    """Forget who was let in to this topic and revoke the guests left with no topic at all."""
    device_ids = set(session.scalars(select(GuestAccess.device_id).where(GuestAccess.topic_id == topic_id)).all())
    session.execute(delete(GuestAccess).where(GuestAccess.topic_id == topic_id))
    session.commit()
    for device_id in device_ids:
        device = session.get(Device, device_id)
        if device is None or device.revoked_at is not None:
            continue
        if session.scalar(select(GuestAccess.id).where(GuestAccess.device_id == device_id)) is None:
            revoke_access(session, device)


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
        query = query.where(Topic.shared.is_(True), Topic.id.in_(guest_topic_ids(request.state.device_id)))
    return [_to_out(session, t, lead, guest) for t in session.scalars(query).all()]


@router.post("", response_model=TopicOut, status_code=status.HTTP_201_CREATED)
def create_topic(body: TopicFields, session: SessionDep, settings: SettingsDep,
                 scheduler: SchedulerDep) -> TopicOut:
    data = body.model_dump()
    data["timezone"] = data["timezone"] or settings.default_timezone
    topic = Topic(**data)
    if topic.shared:
        topic.guest_token = secrets.token_urlsafe(18)
    session.add(topic)
    session.commit()
    scheduler.wake()
    return _to_out(session, topic, timedelta(minutes=settings.lead_minutes))


@router.get("/{topic_id}", response_model=TopicOut)
def get_topic(topic_id: int, request: Request, session: SessionDep, settings: SettingsDep) -> TopicOut:
    guest = is_guest(request)
    topic = _get(session, topic_id)
    if guest and not guest_can_read(session, request.state.device_id, topic_id):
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
    if topic.shared and topic.guest_token is None:
        topic.guest_token = secrets.token_urlsafe(18)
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


@router.get("/{topic_id}/guest-link", response_model=GuestLinkOut)
def get_guest_link(topic_id: int, session: SessionDep) -> GuestLinkOut:
    """The topic's own guest link. Anyone who opens it gets read access to this one shared topic.

    A topic that isn't shown to guests has no working link yet: one is minted when the owner shares it."""
    topic = _get(session, topic_id)
    if topic.shared and topic.guest_token is None:
        topic.guest_token = secrets.token_urlsafe(18)
        session.commit()
    return _guest_link_out(session, topic)


@router.post("/{topic_id}/guest-link", response_model=GuestLinkOut)
def rotate_guest_link(topic_id: int, session: SessionDep) -> GuestLinkOut:
    """A new link for this topic. The old one stops working, and the guests it let in lose their access."""
    topic = _get(session, topic_id)
    topic.guest_token = secrets.token_urlsafe(18)
    session.commit()
    _drop_topic_access(session, topic.id)
    return _guest_link_out(session, topic)


@router.delete("/{topic_id}/guests", status_code=status.HTTP_204_NO_CONTENT)
def remove_guests(topic_id: int, session: SessionDep) -> None:
    """Remove everyone's access to this topic, revoking any guest left with no topic at all."""
    topic = _get(session, topic_id)
    _drop_topic_access(session, topic.id)


@guest_router.get("/topics", response_model=list[GuestTopicOut])
def guest_topics(request: Request, session: SessionDep) -> list[GuestTopicOut]:
    """The shared topics this guest was let into, and whether each one sends it notifications."""
    rows = session.execute(
        select(Topic, GuestAccess.notify)
        .join(GuestAccess, GuestAccess.topic_id == Topic.id)
        .where(GuestAccess.device_id == request.state.device_id, Topic.shared.is_(True))
        .order_by(Topic.created_at)
    ).all()
    return [GuestTopicOut(id=topic.id, name=topic.name, notify=bool(notify)) for topic, notify in rows]


@guest_router.put("/topics/{topic_id}/notify", status_code=status.HTTP_204_NO_CONTENT)
def set_guest_notify(topic_id: int, body: NotifyIn, request: Request, session: SessionDep) -> None:
    access = session.scalar(select(GuestAccess).where(
        GuestAccess.device_id == request.state.device_id, GuestAccess.topic_id == topic_id))
    topic = session.get(Topic, topic_id)
    if access is None or topic is None or not topic.shared:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    access.notify = body.notify
    session.commit()
