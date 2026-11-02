from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from newsmachine.api.deps import SessionDep, SettingsDep, client_ip
from newsmachine.core.models import Device, PushSubscription, utcnow
from newsmachine.core.security import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    consume_access_code,
    create_device,
    describe_user_agent,
    ensure_access_code,
)

router = APIRouter(prefix="/api", tags=["auth"])


class UnlockIn(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class DeviceOut(BaseModel):
    id: int
    label: str
    created_at: datetime
    last_seen_at: datetime
    last_ip: str | None
    current: bool


def _secure(request: Request, mode: str) -> bool:
    return mode == "true" or (mode == "auto" and request.url.scheme == "https")


@router.post("/auth/unlock", status_code=status.HTTP_204_NO_CONTENT)
def unlock(body: UnlockIn, request: Request, response: Response, session: SessionDep,
           settings: SettingsDep) -> None:
    limiter = request.app.state.unlock_limiter
    ip = client_ip(request)
    wait = limiter.retry_after(ip)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.",
                            headers={"Retry-After": str(wait)})
    if not consume_access_code(session, settings.access_code_file, body.code):
        limiter.record_failure(ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code isn't valid.")
    limiter.reset(ip)
    token = create_device(session, describe_user_agent(request.headers.get("user-agent", "")), ip)
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_MAX_AGE, httponly=True,
                        samesite="lax", secure=_secure(request, settings.secure_cookies), path="/")


@router.get("/auth/status")
def auth_status(request: Request) -> dict:
    return {"authenticated": getattr(request.state, "device_id", None) is not None}


def _revoke(session, device: Device) -> None:
    device.revoked_at = utcnow()
    session.execute(delete(PushSubscription).where(PushSubscription.device_id == device.id))
    session.commit()


@router.get("/auth/code")
def current_code(session: SessionDep, settings: SettingsDep) -> dict:
    """The one-time code for adding another device (e.g. the iPhone home-screen app, which has its own cookies)."""
    return {"code": ensure_access_code(session, settings.access_code_file)}


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, session: SessionDep) -> None:
    device = session.get(Device, request.state.device_id)
    if device is not None:
        _revoke(session, device)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/devices", response_model=list[DeviceOut])
def list_devices(request: Request, session: SessionDep) -> list[DeviceOut]:
    devices = session.scalars(
        select(Device).where(Device.revoked_at.is_(None)).order_by(Device.last_seen_at.desc())
    ).all()
    return [
        DeviceOut(id=d.id, label=d.label, created_at=d.created_at, last_seen_at=d.last_seen_at,
                  last_ip=d.last_ip, current=d.id == request.state.device_id)
        for d in devices
    ]


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_device(device_id: int, session: SessionDep) -> None:
    device = session.get(Device, device_id)
    if device is None or device.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    _revoke(session, device)
