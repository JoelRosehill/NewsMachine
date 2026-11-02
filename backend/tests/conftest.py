from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from newsmachine.app import create_app
from newsmachine.core.config import Settings


class FakeSender:
    """Stands in for the Web Push transport; replies with `status` and records what was sent."""

    def __init__(self, status: int = 201):
        self.status = status
        self.sent: list[tuple] = []

    def __call__(self, target, payload, urgency):
        from newsmachine.notify.push import PushResult

        self.sent.append((target, payload, urgency))
        return PushResult(self.status, None if self.status < 300 else f"HTTP {self.status}")


async def instant_pipeline(ctx) -> None:
    await ctx.set_stage("test")
    await asyncio.sleep(0.05)


def make_settings(root: Path, **overrides) -> Settings:
    return Settings(root=root, NM_TIMEZONE="Europe/Riga", DEEPSEEK_API_KEY="", NM_LOG_TO_FILE=False, **overrides)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings):
    app = create_app(settings, pipeline=instant_pipeline, push_sender=FakeSender(), start_scheduler=False)
    with TestClient(app) as c:
        yield c


def read_code(settings: Settings) -> str:
    return settings.access_code_file.read_text(encoding="utf-8").split("\n", 1)[0]


@pytest.fixture
def authed(client: TestClient, settings: Settings) -> TestClient:
    res = client.post("/api/auth/unlock", json={"code": read_code(settings)})
    assert res.status_code == 204
    return client
