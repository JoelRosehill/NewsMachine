"""Executes runs in the background with bounded concurrency and durable status tracking."""

from __future__ import annotations

import asyncio
import logging
import traceback

from starlette.concurrency import run_in_threadpool

from newsmachine.core.db import Database
from newsmachine.core.models import Run, utcnow
from newsmachine.research.pipeline import Pipeline, RunContext, TopicSnapshot, run_pipeline

log = logging.getLogger("newsmachine.runner")


class RunExecutor:
    def __init__(self, db: Database, max_concurrent: int, max_attempts: int,
                 pipeline: Pipeline = run_pipeline):
        self.db = db
        self.max_attempts = max_attempts
        self.pipeline = pipeline
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._tasks: dict[int, asyncio.Task] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()

    @property
    def active_run_ids(self) -> set[int]:
        return set(self._tasks)

    def dispatch(self, run_id: int) -> None:
        if run_id in self._tasks:
            return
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

    async def shutdown(self) -> None:
        # Cancelled runs stay "running" in the DB; the scheduler re-queues them on next start.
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
                await run_in_threadpool(self._finish, run_id, "succeeded", None)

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
                session.commit()
                return None
            run.status = "running"
            run.attempts += 1
            run.started_at = utcnow()
            run.error = None
            topic = run.topic
            session.commit()
            return TopicSnapshot(topic.id, topic.name, topic.instructions, topic.cadence)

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
            session.commit()
