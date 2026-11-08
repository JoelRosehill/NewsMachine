from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from newsmachine.api.deps import SessionDep
from newsmachine.core.models import Notification, PushSubscription
from newsmachine.notify.notifier import queue_test

router = APIRouter(prefix="/api", tags=["notifications"])


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscriptionIn(BaseModel):
    """The JSON of a browser PushSubscription."""

    endpoint: str = Field(max_length=2000)
    keys: SubscriptionKeys

    @field_validator("endpoint")
    @classmethod
    def https_endpoint(cls, value: str) -> str:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.netloc:
            raise ValueError("endpoint must be an https URL")
        return value


class SubscriptionOut(BaseModel):
    id: int
    device_id: int
    device_label: str
    endpoint: str
    created_at: datetime
    last_success_at: datetime | None
    last_error: str | None
    current_device: bool


class DeliveryOut(BaseModel):
    device_label: str
    status: str
    attempts: int
    status_code: int | None
    error: str | None
    sent_at: datetime | None


class NotificationOut(BaseModel):
    id: int
    kind: str
    title: str
    body: str
    url: str
    deliver_at: datetime
    dispatched_at: datetime | None
    deliveries: list[DeliveryOut]


def _origin(request: Request) -> str:
    return f"{request.url.scheme}://{request.url.netloc}"


def _out(sub: PushSubscription, request: Request) -> SubscriptionOut:
    return SubscriptionOut(id=sub.id, device_id=sub.device_id, device_label=sub.device.label, endpoint=sub.endpoint,
                           created_at=sub.created_at, last_success_at=sub.last_success_at,
                           last_error=sub.last_error, current_device=sub.device_id == request.state.device_id)


@router.get("/push/key")
def public_key(request: Request) -> dict:
    return {"public_key": request.app.state.vapid_public_key}


@router.get("/push/subscriptions", response_model=list[SubscriptionOut])
def list_subscriptions(request: Request, session: SessionDep) -> list[SubscriptionOut]:
    subs = session.scalars(select(PushSubscription).order_by(PushSubscription.created_at.desc())).all()
    return [_out(s, request) for s in subs]


@router.post("/push/subscriptions", response_model=SubscriptionOut)
def subscribe(body: SubscriptionIn, request: Request, session: SessionDep) -> SubscriptionOut:
    sub = session.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=body.endpoint)
        session.add(sub)
    # Re-subscribing (new keys, or the endpoint moved to this device) just updates the row.
    sub.device_id = request.state.device_id
    sub.p256dh, sub.auth = body.keys.p256dh, body.keys.auth
    sub.origin = _origin(request)
    sub.last_error = None
    session.commit()
    session.refresh(sub)
    return _out(sub, request)


@router.delete("/push/subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(subscription_id: int, session: SessionDep) -> None:
    sub = session.get(PushSubscription, subscription_id)
    if sub is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription not found.")
    session.delete(sub)
    session.commit()


@router.post("/push/test", status_code=status.HTTP_202_ACCEPTED)
def send_test(request: Request, session: SessionDep) -> dict:
    if session.scalar(select(PushSubscription.id)
                      .where(PushSubscription.device_id == request.state.device_id).limit(1)) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This device doesn't have notifications turned on.")
    notification = queue_test(session, request.state.device_id)
    session.commit()
    request.app.state.notifier.wake_threadsafe()
    return {"id": notification.id}


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(session: SessionDep, limit: int = 30) -> list[NotificationOut]:
    rows = session.scalars(
        select(Notification).options(selectinload(Notification.deliveries))
        .order_by(Notification.deliver_at.desc(), Notification.id.desc()).limit(min(max(limit, 1), 200))
    ).all()
    return [
        NotificationOut(
            id=n.id, kind=n.kind, title=n.title, body=n.body, url=n.url, deliver_at=n.deliver_at,
            dispatched_at=n.dispatched_at,
            deliveries=[DeliveryOut(device_label=d.device_label, status=d.status, attempts=d.attempts,
                                    status_code=d.status_code, error=d.error, sent_at=d.sent_at)
                        for d in n.deliveries],
        )
        for n in rows
    ]
