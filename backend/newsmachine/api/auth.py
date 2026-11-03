from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from newsmachine.api.deps import SessionDep, SettingsDep, client_ip
from newsmachine.core.models import Device, PairingToken, PushSubscription, utcnow
from newsmachine.core.security import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    check_guest_link,
    consume_access_code,
    create_device,
    describe_user_agent,
    ensure_access_code,
    guest_link_token,
    hash_token,
)

router = APIRouter(prefix="/api", tags=["auth"])
pair_router = APIRouter(tags=["auth"])

PAIRING_LIFETIME = timedelta(minutes=30)
PAIRING_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


class UnlockIn(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class DeviceOut(BaseModel):
    id: int
    label: str
    created_at: datetime
    last_seen_at: datetime
    last_ip: str | None
    current: bool
    language: str
    role: str


class LanguageIn(BaseModel):
    language: Literal["en", "lv"]


class GuestLinkOut(BaseModel):
    url: str
    guests: int


class PairingOut(BaseModel):
    token: str
    url: str
    expires_at: datetime


def _secure(request: Request, mode: str) -> bool:
    return mode == "true" or (mode == "auto" and request.url.scheme == "https")


def _set_session_cookie(response: Response, request: Request, token: str, mode: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_MAX_AGE, httponly=True,
                        samesite="lax", secure=_secure(request, mode), path="/")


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
    _set_session_cookie(response, request, token, settings.secure_cookies)


@router.get("/auth/status")
def auth_status(request: Request, session: SessionDep) -> dict:
    device_id = getattr(request.state, "device_id", None)
    device = session.get(Device, device_id) if device_id is not None else None
    return {"authenticated": device is not None, "language": device.language if device else None,
            "role": device.role if device else None}


@router.put("/devices/current/language", status_code=status.HTTP_204_NO_CONTENT)
def set_language(body: LanguageIn, request: Request, session: SessionDep) -> None:
    """This device's language: the app's text, the reports (translated on demand) and its notifications."""
    device = session.get(Device, request.state.device_id)
    device.language = body.language
    session.commit()


@router.post("/auth/pair", response_model=PairingOut)
def create_pairing(request: Request, session: SessionDep) -> PairingOut:
    """A one-time link that signs in another copy of the app without a code.

    The iPhone home-screen app keeps its own cookies, apart from Safari's; the setup guide puts this link in the
    app's start address, so the first launch signs it in."""
    now = utcnow()
    session.execute(delete(PairingToken).where(PairingToken.expires_at < now - timedelta(days=1)))
    token = secrets.token_urlsafe(24)
    expires = now + PAIRING_LIFETIME
    session.add(PairingToken(token_hash=hash_token(token), device_id=request.state.device_id, expires_at=expires))
    session.commit()
    return PairingOut(token=token, url=f"/pair/{token}", expires_at=expires)


@pair_router.get("/pair/{token}", include_in_schema=False)
def redeem_pairing(token: str, request: Request, session: SessionDep, settings: SettingsDep) -> RedirectResponse:
    if getattr(request.state, "device_id", None) is not None:
        return RedirectResponse("/", status_code=303)  # the app relaunching from its start address
    pairing = session.scalar(select(PairingToken).where(PairingToken.token_hash == hash_token(token))) \
        if PAIRING_TOKEN.match(token) else None
    now = utcnow()
    if pairing is None or pairing.used_at is not None or pairing.expires_at < now:
        return RedirectResponse("/unlock?link=expired", status_code=303)
    pairing.used_at = now
    parent = session.get(Device, pairing.device_id) if pairing.device_id else None
    agent = describe_user_agent(request.headers.get("user-agent", ""))
    label = agent.replace("Safari on", "Home-screen app on") if "iPhone" in agent or "iPad" in agent else agent
    raw = create_device(session, label, client_ip(request))
    if parent is not None:
        device = session.scalar(select(Device).where(Device.token_hash == hash_token(raw)))
        device.language = parent.language
    session.commit()
    response = RedirectResponse("/?welcome=1", status_code=303)
    _set_session_cookie(response, request, raw, settings.secure_cookies)
    return response


def _guest_link(session, renew: bool = False) -> GuestLinkOut:
    guests = session.scalar(select(func.count(Device.id)).where(Device.role == "guest", Device.revoked_at.is_(None)))
    return GuestLinkOut(url=f"/guest/{guest_link_token(session, renew)}", guests=guests or 0)


@router.get("/guests/link", response_model=GuestLinkOut)
def get_guest_link(session: SessionDep) -> GuestLinkOut:
    """The link that lets anyone in as a guest: no code, no expiry, any number of people. Guests read the topics
    marked as shared and nothing else."""
    return _guest_link(session)


@router.post("/guests/link", response_model=GuestLinkOut)
def renew_guest_link(session: SessionDep) -> GuestLinkOut:
    """A new link; the old one stops letting anyone in. Guests already in stay until removed."""
    return _guest_link(session, renew=True)


@router.delete("/guests", status_code=status.HTTP_204_NO_CONTENT)
def remove_guests(session: SessionDep) -> None:
    for device in session.scalars(select(Device).where(Device.role == "guest", Device.revoked_at.is_(None))).all():
        _revoke(session, device)


@pair_router.get("/guest/{token}", include_in_schema=False)
def join_as_guest(token: str, request: Request, session: SessionDep, settings: SettingsDep) -> RedirectResponse:
    if getattr(request.state, "device_id", None) is not None:
        return RedirectResponse("/", status_code=303)  # already in (an owner stays an owner)
    limiter = request.app.state.unlock_limiter
    ip = client_ip(request)
    if limiter.retry_after(ip) or not PAIRING_TOKEN.match(token) or not check_guest_link(session, token):
        limiter.record_failure(ip)
        return RedirectResponse("/unlock?link=guest", status_code=303)
    agent = describe_user_agent(request.headers.get("user-agent", ""))
    raw = create_device(session, f"Guest: {agent}", ip, role="guest")
    response = RedirectResponse("/", status_code=303)
    _set_session_cookie(response, request, raw, settings.secure_cookies)
    return response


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
                  last_ip=d.last_ip, current=d.id == request.state.device_id, language=d.language, role=d.role)
        for d in devices
    ]


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_device(device_id: int, session: SessionDep) -> None:
    device = session.get(Device, device_id)
    if device is None or device.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found.")
    _revoke(session, device)
