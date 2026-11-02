"""Daily housekeeping: a consistent backup of the database, and pruning raw research material that reports no
longer need (candidate headlines and the full text of read articles) after a retention period."""

from __future__ import annotations

import asyncio
import logging
import signal
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from starlette.concurrency import run_in_threadpool

from newsmachine.core.config import Settings
from newsmachine.core.db import Database
from newsmachine.core.models import Article, Evidence, Run, RunCheckpoint, utcnow

log = logging.getLogger("newsmachine.maintenance")

CHECK_EVERY = 3600  # seconds
RESTART_FLAG = "restart-requested"


@dataclass
class MaintenanceResult:
    backup: Path | None
    removed_backups: list[Path]
    pruned_articles: int
    pruned_evidence: int


def backup_database(settings: Settings, now: datetime | None = None) -> tuple[Path, list[Path]]:
    """Write today's backup (SQLite online backup: safe while the app is running) and keep the newest N."""
    now = now or datetime.now()
    folder = settings.data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"newsmachine-{now:%Y-%m-%d}.db"
    source = sqlite3.connect(settings.data_dir / "newsmachine.db")
    try:
        tmp = target.with_suffix(".db.part")
        dest = sqlite3.connect(tmp)
        try:
            source.backup(dest)
        finally:
            dest.close()
        tmp.replace(target)
    finally:
        source.close()
    backups = sorted(folder.glob("newsmachine-*.db"), reverse=True)
    removed = backups[settings.backup_keep:]
    for old in removed:
        old.unlink(missing_ok=True)
    return target, removed


def prune_raw_material(db: Database, retain_days: int, now: datetime | None = None) -> tuple[int, int]:
    """Drop candidate articles and read-article text of finished runs older than the retention period.

    Reports, their citations (URLs), perspectives and story memory are kept for good."""
    cutoff = (now or utcnow()) - timedelta(days=retain_days)
    with db.session() as session:
        old_runs = select(Run.id).where(Run.finished_at.is_not(None), Run.finished_at < cutoff)
        articles = session.execute(delete(Article).where(Article.run_id.in_(old_runs))).rowcount
        evidence = session.execute(update(Evidence).where(Evidence.run_id.in_(old_runs), Evidence.text != "")
                                   .values(text="")).rowcount
        session.execute(delete(RunCheckpoint).where(RunCheckpoint.run_id.in_(old_runs)))
        session.commit()
    return articles or 0, evidence or 0


def run_maintenance(settings: Settings, db: Database, now: datetime | None = None) -> MaintenanceResult:
    backup, removed = backup_database(settings, now)
    articles, evidence = prune_raw_material(db, settings.retain_raw_days)
    log.info("backup written to %s (%d old removed); pruned %d candidate articles and %d article texts",
             backup.name, len(removed), articles, evidence)
    return MaintenanceResult(backup, removed, articles, evidence)


class Maintenance:
    """Runs housekeeping once a day, the first time the hourly check finds no backup for today."""

    def __init__(self, settings: Settings, db: Database):
        self.settings = settings
        self.db = db
        self._task: asyncio.Task | None = None

    def due(self, now: datetime | None = None) -> bool:
        now = now or datetime.now()
        return not (self.settings.data_dir / "backups" / f"newsmachine-{now:%Y-%m-%d}.db").exists()

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="maintenance")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        await asyncio.sleep(60)  # let startup (and any resumed run) settle first
        while True:
            if self.due():
                try:
                    await run_in_threadpool(run_maintenance, self.settings, self.db)
                except Exception:
                    log.exception("maintenance failed")
            await asyncio.sleep(CHECK_EVERY)


def _interrupt() -> None:
    # Same as Ctrl+C: uvicorn shuts down gracefully (the lifespan stops Tor and the workers).
    signal.raise_signal(signal.SIGINT)


class RestartWatcher:
    """Shuts the server down when data/restart-requested appears and no run is active; the supervisor then starts
    a fresh one with the current code.

    This is how `scripts/service.ps1 restart` works from a normal window: Windows doesn't let it stop processes
    of the startup task's own logon session."""

    def __init__(self, settings: Settings, db: Database, interval: float = 5,
                 on_restart: Callable[[], None] = _interrupt):
        self.flag = settings.data_dir / RESTART_FLAG
        self.db = db
        self.interval = interval
        self.on_restart = on_restart
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="restart-watcher")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def _run_active(self) -> bool:
        with self.db.session() as session:
            return bool(session.scalar(select(func.count()).select_from(Run)
                                       .where(Run.status.in_(("queued", "running")))))

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            if self.flag.exists() and not await run_in_threadpool(self._run_active):
                self.flag.unlink(missing_ok=True)
                log.info("restart requested; shutting down for the supervisor to start a fresh server")
                self.on_restart()
                return
