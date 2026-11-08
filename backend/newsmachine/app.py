from __future__ import annotations

import json
import logging
import logging.handlers
import re
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from newsmachine import __version__
from newsmachine.api import auth, push, reports, runs, share, topics
from newsmachine.api.deps import client_ip
from newsmachine.core.config import Settings, get_settings
from newsmachine.core.db import Database
from newsmachine.core.maintenance import Maintenance, RestartWatcher, backup_database
from newsmachine.core.scheduler import Scheduler
from newsmachine.core.security import (
    SESSION_COOKIE,
    UnlockRateLimiter,
    authenticate_device,
    ensure_access_code,
)
from newsmachine.fetch.http import Fetcher
from newsmachine.fetch.tor import TorManager
from newsmachine.notify.notifier import Notifier
from newsmachine.notify.push import Sender, WebPushSender, application_server_key, load_vapid
from newsmachine.research.orchestrator import ResearchPipeline, ResearchServices
from newsmachine.research.pipeline import STAGES, Pipeline
from newsmachine.research.runner import RunExecutor
from newsmachine.research.translate import Complete, ReportTranslator
from newsmachine.sources.registry import get_registry

log = logging.getLogger("newsmachine")
WEB_DIR = Path(__file__).resolve().parent / "web"
APP_DIR = WEB_DIR / "app"  # the built frontend (frontend/ -> npm run build)
NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>NewsMachine</title>
<p style="font:16px system-ui;margin:3rem">The web app hasn't been built yet. Run <code>scripts\\setup.ps1</code>
(or <code>npm run build</code> in <code>frontend</code>) and reload.</p>"""

# Reachable without a device session. Everything else needs one.
# The manifest is fetched without cookies, so it and the icons it names must be public.
PUBLIC_PATHS = {"/unlock", "/api/auth/unlock", "/api/auth/status", "/api/health", "/favicon.svg",
                "/manifest.webmanifest", "/sw.js"}
PUBLIC_PREFIXES = ("/assets/", "/icons/", "/pair/", "/guest/", "/share/", "/api/share/")

# The only API calls a guest device may make; everything else is refused. Which topics and reports they see is
# narrowed further in the handlers (topics the owner let them into, and only while shared).
GUEST_API = [(method, re.compile(pattern)) for method, pattern in (
    ("GET", r"/api/(health|meta|auth/status)"),
    ("GET", r"/api/topics(/\d+(/stories)?)?"),
    ("GET", r"/api/reports(/\d+(/markdown)?)?"),
    ("PUT", r"/api/devices/current/language"),
    ("POST", r"/api/auth/logout"),
    ("POST", r"/api/auth/pair"),  # the home-screen app's sign-in link: it can only create another guest
    # Guest push notifications, and the topics each guest may follow.
    ("GET", r"/api/push/key"),
    ("GET", r"/api/push/subscriptions"),
    ("POST", r"/api/push/subscriptions"),
    ("DELETE", r"/api/push/subscriptions/\d+"),
    ("POST", r"/api/push/test"),
    ("GET", r"/api/guests/topics"),
    ("PUT", r"/api/guests/topics/\d+/notify"),
)]


def guest_may(method: str, path: str) -> bool:
    return any(method == m and pattern.fullmatch(path) for m, pattern in GUEST_API)


LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _configure_logging(log_dir: Path | None = None) -> None:
    # uvicorn only configures its own loggers (and runs the app in a subprocess with --reload).
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
    if log_dir is not None and not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in log.handlers):
        # Run as a background task there is no console, so the file is the record: 5 x 5 MB, oldest dropped.
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / "newsmachine.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        for name in ("newsmachine", "uvicorn.error"):
            logging.getLogger(name).addHandler(file_handler)


def build_services(settings: Settings, db: Database) -> tuple[ResearchServices, TorManager]:
    registry = get_registry()
    tor = TorManager(settings.tor_path, settings.data_dir / "tor", settings.tor_base_port)
    return ResearchServices(settings, db, registry, Fetcher(registry, tor)), tor


def create_app(settings: Settings | None = None, *, pipeline: Pipeline | None = None,
               push_sender: Sender | None = None, start_scheduler: bool = True,
               translate_with: Complete | None = None) -> FastAPI:
    settings = settings or get_settings()
    _configure_logging(settings.data_dir / "logs" if settings.log_to_file else None)
    db = Database.from_settings(settings)
    services, tor = build_services(settings, db)
    pipeline = pipeline or ResearchPipeline(services)
    notifier = Notifier(db, push_sender, public_url=settings.public_url,
                        tick_seconds=settings.scheduler_tick_seconds)
    translator = ReportTranslator(settings, db, translate_with)

    async def after_run(run_id: int) -> None:
        await translator.after_run(run_id)
        # Today's backup is refreshed after every report, so a new report is never only in the live file.
        try:
            await run_in_threadpool(backup_database, settings)
        except Exception:
            log.exception("backup after run %s failed", run_id)

    executor = RunExecutor(db, settings.max_concurrent_runs, settings.max_run_attempts, pipeline,
                           on_notification=notifier.wake_threadsafe, on_success=after_run)
    scheduler = Scheduler(
        db, executor,
        lead=timedelta(minutes=settings.lead_minutes),
        catchup=timedelta(hours=settings.catchup_hours),
        tick_seconds=settings.scheduler_tick_seconds,
    )

    maintenance = Maintenance(settings, db)
    restart_watcher = RestartWatcher(settings, db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.migrate()
        with db.session() as session:
            ensure_access_code(session, settings.access_code_file)
            vapid = load_vapid(session)
        log.info("access code is in %s", settings.access_code_file)
        app.state.vapid_public_key = application_server_key(vapid)
        if notifier.sender is None:
            notifier.sender = WebPushSender(vapid)
        await notifier.start()
        await translator.start()
        executor.start()
        if start_scheduler:
            await scheduler.start()
            await maintenance.start()
            await restart_watcher.start()
        yield
        await restart_watcher.stop()
        await maintenance.stop()
        await scheduler.stop()
        await executor.shutdown()
        await translator.stop()
        await notifier.stop()
        await services.fetcher.aclose()
        tor.stop()

    app = FastAPI(title="NewsMachine", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.settings = settings
    app.state.db = db
    app.state.executor = executor
    app.state.scheduler = scheduler
    app.state.notifier = notifier
    app.state.services = services
    app.state.tor = tor
    app.state.translator = translator
    app.state.unlock_limiter = UnlockRateLimiter()

    @app.middleware("http")
    async def device_gate(request: Request, call_next):
        token = request.cookies.get(SESSION_COOKIE)
        device_id, role = None, None
        if token:
            def lookup() -> tuple[int | None, str | None]:
                with db.session() as session:
                    device = authenticate_device(session, token, client_ip(request))
                    return (device.id, device.role) if device else (None, None)

            device_id, role = await run_in_threadpool(lookup)
        request.state.device_id = device_id
        request.state.role = role

        path = request.url.path
        pair = request.query_params.get("pair")
        if device_id is None and pair and auth.PAIRING_TOKEN.match(pair) and not path.startswith("/api/"):
            # iOS may start the home-screen app at the page it was added from; that page carries the link.
            return RedirectResponse(f"/pair/{pair}", status_code=303)
        if device_id is None and path not in PUBLIC_PATHS and not path.startswith(PUBLIC_PREFIXES):
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Locked. Enter the access code first."}, status_code=401)
            return RedirectResponse("/unlock", status_code=303)
        if device_id is not None and path == "/unlock":
            return RedirectResponse("/", status_code=303)
        if role == "guest" and path.startswith("/api/") and not guest_may(request.method, path):
            return JSONResponse({"detail": "Guests can only read shared reports."}, status_code=403)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    app.include_router(auth.router)
    app.include_router(auth.pair_router)
    app.include_router(topics.router)
    app.include_router(topics.guest_router)
    app.include_router(runs.router)
    app.include_router(reports.router)
    app.include_router(push.router)
    app.include_router(share.router)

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
            "public_url": settings.public_url,
            "stages": [{"id": key, "label": label} for key, label in STAGES],
            "depth": {"countries": settings.target_countries, "outlets": settings.target_outlets,
                      "stories": settings.max_stories, "sources_per_story": settings.sources_per_story},
        }

    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")
    app.mount("/icons", StaticFiles(directory=WEB_DIR / "icons"), name="icons")

    @app.get("/manifest.webmanifest", include_in_schema=False, response_model=None)
    def manifest(pair: str | None = None) -> FileResponse | JSONResponse:
        if pair is None or not auth.PAIRING_TOKEN.match(pair):
            return FileResponse(WEB_DIR / "manifest.webmanifest", media_type="application/manifest+json")
        # The setup guide on iPhone points here: the home-screen app then starts by redeeming the link and is
        # signed in on first launch (it doesn't share Safari's cookies).
        data = json.loads((WEB_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
        data["start_url"] = f"/pair/{pair}"
        return JSONResponse(data, media_type="application/manifest+json", headers={"Cache-Control": "no-store"})

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        # Served from the root so its scope covers the whole app; never cached so updates land promptly.
        return FileResponse(WEB_DIR / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/unlock", include_in_schema=False)
    def unlock_page() -> FileResponse:
        return FileResponse(WEB_DIR / "unlock.html")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(WEB_DIR / "favicon.svg")

    app.mount("/static", StaticFiles(directory=APP_DIR / "static", check_dir=False), name="static")

    # Every other page is a route of the single-page app; it decides what to show.
    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def spa(path: str, pair: str | None = None) -> FileResponse | HTMLResponse:
        if path.startswith(("api/", "static/", "assets/", "icons/")):
            raise HTTPException(404)
        index = APP_DIR / "index.html"
        if not index.exists():
            return HTMLResponse(NOT_BUILT, status_code=503)
        if pair and auth.PAIRING_TOKEN.match(pair):
            # The setup guide on iPhone: the manifest tag carries the sign-in link from the first load, for
            # iOS versions that read the manifest then rather than when Add to Home Screen is tapped.
            html = index.read_text(encoding="utf-8").replace(
                'href="/manifest.webmanifest"', f'href="/manifest.webmanifest?pair={pair}"', 1)
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
