from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from newsmachine.core.config import Settings
from newsmachine.core.scheduler import Scheduler
from newsmachine.research.runner import RunExecutor


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.db.session() as session:
        yield session


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_scheduler(request: Request) -> Scheduler:
    return request.app.state.scheduler


def get_executor(request: Request) -> RunExecutor:
    return request.app.state.executor


def client_ip(request: Request) -> str:
    # uvicorn rewrites request.client from X-Forwarded-For only for trusted proxies (see cli.serve).
    return request.client.host if request.client else "unknown"


def is_guest(request: Request) -> bool:
    return getattr(request.state, "role", None) == "guest"


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
SchedulerDep = Annotated[Scheduler, Depends(get_scheduler)]
ExecutorDep = Annotated[RunExecutor, Depends(get_executor)]
