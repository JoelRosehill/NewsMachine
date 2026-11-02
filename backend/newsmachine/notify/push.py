"""Web Push transport: VAPID keys and sending one encrypted message to one browser endpoint."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Protocol

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from sqlalchemy.orm import Session

from newsmachine.core.models import AppState

VAPID_STATE_KEY = "vapid_private_pem"
TTL_SECONDS = 24 * 3600  # push services keep undelivered messages this long (phone offline, etc.)


@dataclass
class PushTarget:
    endpoint: str
    p256dh: str
    auth: str
    subject: str  # VAPID contact: https://<site> or mailto:


@dataclass
class PushResult:
    status_code: int | None  # None when the push service couldn't be reached
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.status_code is not None and 200 <= self.status_code < 300

    @property
    def expired(self) -> bool:
        # The browser unsubscribed or the app was removed; the endpoint will never work again.
        return self.status_code in (404, 410)

    @property
    def retryable(self) -> bool:
        return self.status_code is None or self.status_code == 429 or self.status_code >= 500


class Sender(Protocol):
    def __call__(self, target: PushTarget, payload: dict, urgency: str) -> PushResult: ...


def load_vapid(session: Session) -> Vapid02:
    """The server's VAPID key pair, generated once and kept in the database."""
    state = session.get(AppState, VAPID_STATE_KEY)
    if state is None:
        vapid = Vapid02()
        vapid.generate_keys()
        state = AppState(key=VAPID_STATE_KEY, value=vapid.private_pem().decode())
        session.add(state)
        session.commit()
    return Vapid02.from_pem(state.value.encode())


def application_server_key(vapid: Vapid02) -> str:
    """Public key in the form PushManager.subscribe() expects (base64url, uncompressed P-256 point)."""
    raw = vapid.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class WebPushSender:
    def __init__(self, vapid: Vapid02):
        self.vapid = vapid

    def __call__(self, target: PushTarget, payload: dict, urgency: str) -> PushResult:
        from pywebpush import WebPushException, webpush

        try:
            response = webpush(
                {"endpoint": target.endpoint, "keys": {"p256dh": target.p256dh, "auth": target.auth}},
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=self.vapid,
                vapid_claims={"sub": target.subject},  # fresh dict: webpush() adds aud/exp to it
                ttl=TTL_SECONDS,
                timeout=20,
                headers={"Urgency": urgency},
            )
        except WebPushException as exc:
            response = exc.response
            if response is None:
                return PushResult(None, str(exc)[:500])
            return PushResult(response.status_code, (response.text or str(exc)).strip()[:500])
        except Exception as exc:  # network errors from requests
            return PushResult(None, f"{type(exc).__name__}: {exc}"[:500])
        return PushResult(response.status_code)
