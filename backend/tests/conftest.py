from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from newsmachine.app import create_app
from newsmachine.core.config import Settings


async def instant_pipeline(ctx) -> None:
    await ctx.set_stage("test")
    await asyncio.sleep(0.05)


def make_settings(root: Path, **overrides) -> Settings:
    return Settings(root=root, NM_TIMEZONE="Europe/Riga", DEEPSEEK_API_KEY="", **overrides)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings):
    app = create_app(settings, pipeline=instant_pipeline, start_scheduler=False)
    with TestClient(app) as c:
        yield c


def read_code(settings: Settings) -> str:
    return settings.access_code_file.read_text(encoding="utf-8").split("\n", 1)[0]


@pytest.fixture
def authed(client: TestClient, settings: Settings) -> TestClient:
    res = client.post("/api/auth/unlock", json={"code": read_code(settings)})
    assert res.status_code == 204
    return client
