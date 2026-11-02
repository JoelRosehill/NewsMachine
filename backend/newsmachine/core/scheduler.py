"""Turns topic schedules into runs.

The topics table is the single source of truth: every tick the scheduler asks "which topic has a
slot whose research window is open and no run yet?" and creates that run. There are no stored jobs
to keep in sync, edits apply immediately, and missed slots are caught up after downtime.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from newsmachine.core.db import Database
from newsmachine.core.models import RUN_ACTIVE_STATUSES, Run, Topic, utcnow
from newsmachine.core.schedule import ScheduleSpec, due_slot
from newsmachine.research.runner import HEARTBEAT_INTERVAL, RunExecutor

log = logging.getLogger("newsmachine.scheduler")


class Scheduler:
    def __init__(self, db: Database, executor: RunExecutor, *, lead: timedelta, catchup: timedelta,
                 tick_seconds: float, clock: Callable[[], datetime] = utcnow):
        self.db = db
        self.executor = executor
        self.lead = lead
        self.catchup = catchup
        self.tick_seconds = tick_seconds
        self.clock = clock
        self._task: asyncio.Task | None = None
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        self._task = asyncio.create_task(self._run_forever(), name="scheduler")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def wake(self) -> None:
        """Ask for an immediate tick (thread-safe; called after topic edits)."""
        if self._loop is not None and self._wake is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    async def tick(self) -> list[int]:
        now = self.clock()
        run_ids = await run_in_threadpool(self.requeue_abandoned, now, self.executor.active_run_ids)
        run_ids += await run_in_threadpool(self.create_due_runs, now)
        for run_id in run_ids:
            self.executor.dispatch(run_id)
        return run_ids

    async def _run_forever(self) -> None:
        assert self._wake is not None
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler tick failed")
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.tick_seconds)
            except TimeoutError:
                pass
            self._wake.clear()

    def create_due_runs(self, now: datetime) -> list[int]:
        created: list[int] = []
        with self.db.session() as session:
            topics = session.scalars(select(Topic).where(Topic.active.is_(True))).all()
            for topic in topics:
                slot = due_slot(ScheduleSpec.of(topic), now, self.lead, self.catchup,
                                not_before=topic.schedule_changed_at)
                if slot is None:
                    continue
                exists = session.scalar(
                    select(Run.id).where(Run.topic_id == topic.id, Run.slot_at == slot)
                )
                if exists is not None:
                    continue
                # "catchup" = we missed the moment the window opened (server was down), not just
                # a topic created or edited inside an already-open window.
                window_opened = max(slot - self.lead, topic.schedule_changed_at)
                late = now - window_opened > timedelta(seconds=2 * self.tick_seconds + 60)
                run = Run(topic_id=topic.id, slot_at=slot, trigger="catchup" if late else "schedule")
                session.add(run)
                try:
                    session.commit()
                except IntegrityError:
                    session.rollback()
                    continue
                log.info("queued run %s for topic %s (slot %s)", run.id, topic.id, slot.isoformat())
                created.append(run.id)
        return created

    def requeue_abandoned(self, now: datetime, own: set[int]) -> list[int]:
        """Re-queue active runs whose worker stopped sending heartbeats (crashed or restarted).

        Runs owned by a live process, this one or another (e.g. `newsmachine run` in a terminal), are left alone.
        """
        stale_before = now - timedelta(seconds=4 * HEARTBEAT_INTERVAL)
        with self.db.session() as session:
            query = select(Run).where(
                Run.status.in_(RUN_ACTIVE_STATUSES),
                (Run.heartbeat_at.is_(None)) | (Run.heartbeat_at < stale_before),
            )
            if own:
                query = query.where(Run.id.not_in(own))
            runs = session.scalars(query).all()
            for run in runs:
                run.status = "queued"
                run.stage = None
            session.commit()
            if runs:
                log.info("re-queued %d abandoned run(s): %s", len(runs), [r.id for r in runs])
            return [run.id for run in runs]
