"""One-time access codes, device sessions and brute-force protection."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from newsmachine.core.models import AppState, Device, utcnow

# No 0/O, 1/I/L: the code is read off a text file and typed on a phone.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 4
CODE_STATE_KEY = "access_code"
GUEST_STATE_KEY = "guest_link"

SESSION_COOKIE = "nm_session"
SESSION_MAX_AGE = 400 * 24 * 3600  # browsers cap cookie lifetime at 400 days
LAST_SEEN_RESOLUTION = timedelta(minutes=5)


def generate_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(raw: str) -> str:
    return "".join(raw.split()).upper()


def _write_code_file(path: Path, code: str) -> None:
    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M (UTC%z)")
    path.write_text(
        f"{code}\n"
        "\n"
        "NewsMachine one-time access code.\n"
        "Open the app in your browser and enter the code above. It unlocks one device\n"
        "and then expires; a fresh code for the next device replaces it in this file.\n"
        f"Generated {stamp}.\n",
        encoding="utf-8",
    )


def ensure_access_code(session: Session, code_file: Path) -> str:
    """Return the current code, creating one if needed, and make sure the file shows it."""
    state = session.get(AppState, CODE_STATE_KEY)
    if state is None:
        state = AppState(key=CODE_STATE_KEY, value=generate_code())
        session.add(state)
        session.commit()
    if not code_file.exists() or code_file.read_text(encoding="utf-8").split("\n", 1)[0] != state.value:
        _write_code_file(code_file, state.value)
    return state.value


def consume_access_code(session: Session, code_file: Path, submitted: str) -> bool:
    """Check a submitted code; on success burn it and publish a new one."""
    state = session.get(AppState, CODE_STATE_KEY)
    if state is None:
        return False
    if not hmac.compare_digest(normalize_code(submitted).encode(), state.value.encode()):
        return False
    state.value = generate_code()
    session.commit()
    _write_code_file(code_file, state.value)
    return True


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def guest_link_token(session: Session, renew: bool = False) -> str:
    """The token in the guest link. It never expires and lets in any number of guests; renewing it stops the old
    link from letting anyone new in (guests already in stay until removed)."""
    state = session.get(AppState, GUEST_STATE_KEY)
    if state is None:
        state = AppState(key=GUEST_STATE_KEY, value=secrets.token_urlsafe(18))
        session.add(state)
        session.commit()
    elif renew:
        state.value = secrets.token_urlsafe(18)
        session.commit()
    return state.value


def check_guest_link(session: Session, token: str) -> bool:
    state = session.get(AppState, GUEST_STATE_KEY)
    return state is not None and hmac.compare_digest(token.encode(), state.value.encode())


def create_device(session: Session, label: str, ip: str | None, role: str = "owner") -> str:
    """Register a device and return its raw session token (only ever sent in the cookie)."""
    token = secrets.token_urlsafe(32)
    session.add(Device(label=label[:200] or "Unknown device", token_hash=hash_token(token), last_ip=ip, role=role))
    session.commit()
    return token


def authenticate_device(session: Session, token: str | None, ip: str | None) -> Device | None:
    if not token:
        return None
    device = session.scalar(
        select(Device).where(Device.token_hash == hash_token(token), Device.revoked_at.is_(None))
    )
    if device is None:
        return None
    now = utcnow()
    if now - device.last_seen_at > LAST_SEEN_RESOLUTION or device.last_ip != ip:
        device.last_seen_at = now
        device.last_ip = ip
        session.commit()
    return device


def describe_user_agent(user_agent: str) -> str:
    """A short human label like 'Safari on iPhone' for the devices list."""
    ua = user_agent or ""
    platform = next(
        (name for key, name in (
            ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
            ("Windows", "Windows"), ("Mac OS X", "Mac"), ("Linux", "Linux"),
        ) if key in ua),
        "unknown system",
    )
    browser = next(
        (name for key, name in (
            ("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("CriOS/", "Chrome"),
            ("Chrome/", "Chrome"), ("Safari/", "Safari"),
        ) if key in ua),
        "Browser",
    )
    return f"{browser} on {platform}"


class UnlockRateLimiter:
    """Sliding-window limits on failed unlock attempts: per IP, and globally.

    31^4 ≈ 920k codes; with the global cap an attacker spread over many IPs still
    needs years on average to guess one.
    """

    def __init__(self, per_ip: int = 5, per_ip_window: float = 15 * 60,
                 global_max: int = 30, global_window: float = 60 * 60):
        self.per_ip = per_ip
        self.per_ip_window = per_ip_window
        self.global_max = global_max
        self.global_window = global_window
        self._by_ip: dict[str, deque[float]] = {}
        self._global: deque[float] = deque()
        self._lock = threading.Lock()

    @staticmethod
    def _trim(events: deque[float], window: float, now: float) -> None:
        while events and now - events[0] > window:
            events.popleft()

    def retry_after(self, ip: str) -> int:
        """Seconds until this IP may try again; 0 if allowed now."""
        now = time.monotonic()
        with self._lock:
            waits = [0.0]
            self._trim(self._global, self.global_window, now)
            if len(self._global) >= self.global_max:
                waits.append(self.global_window - (now - self._global[0]))
            events = self._by_ip.get(ip)
            if events is not None:
                self._trim(events, self.per_ip_window, now)
                if len(events) >= self.per_ip:
                    waits.append(self.per_ip_window - (now - events[0]))
            return int(max(waits)) + (1 if max(waits) > 0 else 0)

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._global.append(now)
            self._by_ip.setdefault(ip, deque()).append(now)

    def reset(self, ip: str) -> None:
        with self._lock:
            self._by_ip.pop(ip, None)
