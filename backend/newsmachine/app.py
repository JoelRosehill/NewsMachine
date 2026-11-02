from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from newsmachine import __version__
from newsmachine.api import auth, reports, runs, topics
from newsmachine.api.deps import client_ip
from newsmachine.core.config import Settings, get_settings
from newsmachine.core.db import Database
from newsmachine.core.scheduler import Scheduler
from newsmachine.core.security import (
    SESSION_COOKIE,
    UnlockRateLimiter,
    authenticate_device,
    ensure_access_code,
)
from newsmachine.fetch.http import Fetcher
from newsmachine.fetch.tor import TorManager
from newsmachine.research.orchestrator import ResearchPipeline, ResearchServices
from newsmachine.research.pipeline import Pipeline
from newsmachine.sources.registry import get_registry
from newsmachine.research.runner import RunExecutor

log = logging.getLogger("newsmachine")
WEB_DIR = Path(__file__).resolve().parent / "web"

# Reachable without a device session. Everything else needs one.
PUBLIC_PATHS = {"/unlock", "/api/auth/unlock", "/api/auth/status", "/api/health", "/favicon.svg"}
PUBLIC_PREFIXES = ("/assets/",)


def _configure_logging() -> None:
    # uvicorn only configures its own loggers (and runs the app in a subprocess with --reload).
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False


def build_services(settings: Settings, db: Database) -> tuple[ResearchServices, TorManager]:
    registry = get_registry()
    tor = TorManager(settings.tor_path, settings.data_dir / "tor", settings.tor_base_port)
    return ResearchServices(settings, db, registry, Fetcher(registry, tor)), tor


def create_app(settings: Settings | None = None, *, pipeline: Pipeline | None = None,
               start_scheduler: bool = True) -> FastAPI:
    _configure_logging()
    settings = settings or get_settings()
    db = Database.from_settings(settings)
    services, tor = build_services(settings, db)
    pipeline = pipeline or ResearchPipeline(services)
    executor = RunExecutor(db, settings.max_concurrent_runs, settings.max_run_attempts, pipeline)
    scheduler = Scheduler(
        db, executor,
        lead=timedelta(minutes=settings.lead_minutes),
        catchup=timedelta(hours=settings.catchup_hours),
        tick_seconds=settings.scheduler_tick_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.migrate()
        with db.session() as session:
            ensure_access_code(session, settings.access_code_file)
        log.info("access code is in %s", settings.access_code_file)
        executor.start()
        if start_scheduler:
            await scheduler.start()
        yield
        await scheduler.stop()
        await executor.shutdown()
        await services.fetcher.aclose()
        tor.stop()

    app = FastAPI(title="NewsMachine", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.settings = settings
    app.state.db = db
    app.state.executor = executor
    app.state.scheduler = scheduler
    app.state.services = services
    app.state.tor = tor
    app.state.unlock_limiter = UnlockRateLimiter()

    @app.middleware("http")
    async def device_gate(request: Request, call_next):
        token = request.cookies.get(SESSION_COOKIE)
        device_id = None
        if token:
            def lookup() -> int | None:
                with db.session() as session:
                    device = authenticate_device(session, token, client_ip(request))
                    return device.id if device else None

            device_id = await run_in_threadpool(lookup)
        request.state.device_id = device_id

        path = request.url.path
        if device_id is None and path not in PUBLIC_PATHS and not path.startswith(PUBLIC_PREFIXES):
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Locked. Enter the access code first."}, status_code=401)
            return RedirectResponse("/unlock", status_code=303)
        if device_id is not None and path == "/unlock":
            return RedirectResponse("/", status_code=303)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    app.include_router(auth.router)
    app.include_router(topics.router)
    app.include_router(runs.router)
    app.include_router(reports.router)

    @app.get("/api/health", tags=["meta"])
    def health() -> dict:
        return {"ok": True}

    @app.get("/api/meta", tags=["meta"])
    def meta() -> dict:
        return {
            "version": __version__,
            "default_timezone": settings.default_timezone,
            "lead_minutes": settings.lead_minutes,
            "deepseek_configured": bool(settings.deepseek_api_key),
            "deepseek_model": settings.deepseek_model,
            "tor_installed": tor.available,
            "tor": tor.status(),
        }

    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")

    @app.get("/unlock", include_in_schema=False)
    def unlock_page() -> FileResponse:
        return FileResponse(WEB_DIR / "unlock.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(WEB_DIR / "favicon.svg")

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/reports/{report_id}", include_in_schema=False)
    def report_page(report_id: int) -> FileResponse:
        return FileResponse(WEB_DIR / "report.html")

    return app
