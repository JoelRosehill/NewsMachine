"""Executes runs in the background with bounded concurrency and durable status tracking."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import traceback
from collections.abc import Awaitable, Callable

from sqlalchemy import update
from starlette.concurrency import run_in_threadpool

from newsmachine.core.db import Database
from newsmachine.core.models import RUN_ACTIVE_STATUSES, Run, utcnow
from newsmachine.notify.notifier import queue_for_run
from newsmachine.research.pipeline import Pipeline, RunContext, TopicSnapshot

log = logging.getLogger("newsmachine.runner")

HEARTBEAT_INTERVAL = 30  # seconds; the scheduler treats runs silent for 4x this long as abandoned
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


class RunExecutor:
    def __init__(self, db: Database, max_concurrent: int, max_attempts: int, pipeline: Pipeline,
                 on_notification: Callable[[], None] | None = None,
                 on_success: Callable[[int], Awaitable[None]] | None = None):
        self.db = db
        self.max_attempts = max_attempts
        self.pipeline = pipeline
        # Called (from a worker thread) after a finished run queued a notification.
        self.on_notification = on_notification
        # Awaited with the run id when a run has succeeded, just before it is marked so (starts translations).
        self.on_success = on_success
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._tasks: dict[int, asyncio.Task] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._heartbeat: asyncio.Task | None = None

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._heartbeat = asyncio.create_task(self._heartbeat_forever(), name="run-heartbeat")

    @property
    def active_run_ids(self) -> set[int]:
        return set(self._tasks)

    def dispatch(self, run_id: int) -> None:
        if run_id in self._tasks:
            return
        self._touch([run_id])  # claim ownership before another process can think it's abandoned
        task = asyncio.create_task(self._execute(run_id), name=f"run-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(run_id, None))

    def dispatch_threadsafe(self, run_id: int) -> None:
        """dispatch() for callers outside the event loop thread (sync API handlers)."""
        assert self._loop is not None, "RunExecutor.start() was not called"
        self._loop.call_soon_threadsafe(self.dispatch, run_id)

    def cancel_threadsafe(self, run_id: int) -> None:
        def cancel() -> None:
            task = self._tasks.get(run_id)
            if task is not None:
                task.cancel()

        assert self._loop is not None, "RunExecutor.start() was not called"
        self._loop.call_soon_threadsafe(cancel)

    async def run_to_completion(self, run_id: int) -> None:
        """Execute a queued run in the foreground (CLI). Requires start()."""
        self.dispatch(run_id)
        await asyncio.gather(self._tasks[run_id], return_exceptions=True)

    async def shutdown(self) -> None:
        # Cancelled runs stay "running" in the DB; once their heartbeat goes stale the scheduler re-queues them.
        if self._heartbeat is not None:
            self._heartbeat.cancel()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute(self, run_id: int) -> None:
        async with self._semaphore:
            topic = await run_in_threadpool(self._claim, run_id)
            if topic is None:
                return
            log.info("run %s started (topic %s: %s)", run_id, topic.id, topic.name)
            ctx = RunContext(run_id=run_id, topic=topic, set_stage=lambda s: self._set_stage(run_id, s))
            try:
                await self.pipeline(ctx)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("run %s failed", run_id)
                detail = "".join(traceback.format_exception_only(exc)).strip()
                await run_in_threadpool(self._finish, run_id, "failed", detail)
            else:
                log.info("run %s succeeded", run_id)
                # Before the notification is queued, so it sees the translations it should wait for.
                if self.on_success is not None:
                    try:
                        await self.on_success(run_id)
                    except Exception:  # extras after a run must never touch its result
                        log.exception("after-run work for run %s failed", run_id)
                await run_in_threadpool(self._finish, run_id, "succeeded", None)

    async def _heartbeat_forever(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            if self._tasks:
                try:
                    await run_in_threadpool(self._touch, list(self._tasks))
                except Exception:
                    log.exception("heartbeat failed")

    def _touch(self, run_ids: list[int]) -> None:
        with self.db.session() as session:
            session.execute(update(Run).where(Run.id.in_(run_ids), Run.status.in_(RUN_ACTIVE_STATUSES))
                            .values(worker=WORKER_ID, heartbeat_at=utcnow()))
            session.commit()

    def _claim(self, run_id: int) -> TopicSnapshot | None:
        """Move a queued run to running. Returns None if it shouldn't run."""
        with self.db.session() as session:
            run = session.get(Run, run_id)
            if run is None or run.status != "queued":
                return None
            if run.attempts >= self.max_attempts:
                run.status = "failed"
                run.error = f"Gave up after {run.attempts} interrupted attempts."
                run.finished_at = utcnow()
                self._queue_notification(session, run)
                session.commit()
                self._notified()
                return None
            run.status = "running"
            run.attempts += 1
            run.started_at = utcnow()
            run.error = None
            topic = run.topic
            session.commit()
            # A manual topic researches like a daily one: the latest day's news.
            cadence = "daily" if topic.cadence == "manual" else topic.cadence
            return TopicSnapshot(topic.id, topic.name, topic.instructions, cadence)

    async def _set_stage(self, run_id: int, stage: str) -> None:
        def write() -> None:
            with self.db.session() as session:
                run = session.get(Run, run_id)
                if run is not None:
                    run.stage = stage
                    session.commit()

        await run_in_threadpool(write)

    def _finish(self, run_id: int, status: str, error: str | None) -> None:
        with self.db.session() as session:
            run = session.get(Run, run_id)
            if run is None:
                return
            run.status = status
            run.error = error
            run.finished_at = utcnow()
            self._queue_notification(session, run)
            session.commit()
        self._notified()

    @staticmethod
    def _queue_notification(session, run: Run) -> None:
        try:
            with session.begin_nested():
                queue_for_run(session, run)
        except Exception:  # a broken notification must never lose the run's result
            log.exception("could not queue a notification for run %s", run.id)

    def _notified(self) -> None:
        if self.on_notification is not None:
            self.on_notification()
