"""Queues notifications for finished runs and delivers them to every subscribed device, with retries."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from newsmachine.core.db import Database
from newsmachine.core.models import Delivery, Notification, PushSubscription, Run, utcnow
from newsmachine.notify.push import PushResult, PushTarget, Sender

log = logging.getLogger("newsmachine.notify")

RETRY_DELAYS = [timedelta(minutes=m) for m in (1, 5, 15, 60)]  # then give up
MAX_BODY = 230  # iOS shows about four lines on the lock screen


def _clip(text: str, limit: int = MAX_BODY) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def queue_for_run(session: Session, run: Run) -> Notification | None:
    """Create the notification for a run that just finished (succeeded, or failed for good).

    Scheduled reports are held until the topic's send time; anything else goes out right away.
    The caller commits.
    """
    now = utcnow()
    topic = run.topic
    if run.status == "succeeded" and run.report is not None:
        report = run.report
        notification = Notification(
            kind="report", topic_id=topic.id, run_id=run.id, report_id=report.id,
            title=topic.name[:200],
            body="This week's report is ready." if topic.cadence == "weekly" else "Today's report is ready.",
            url=f"/reports/{report.id}",
            deliver_at=max(now, run.slot_at) if run.slot_at else now,
        )
    elif run.status == "failed":
        notification = Notification(
            kind="failure", topic_id=topic.id, run_id=run.id,
            title=f"{topic.name}: research failed"[:200],
            body=_clip(run.error or "The run stopped with an error."), url="/", deliver_at=now,
        )
    else:
        return None
    session.add(notification)
    return notification


def queue_test(session: Session) -> Notification:
    notification = Notification(kind="test", title="NewsMachine",
                                body="Notifications work on this device.", url="/", deliver_at=utcnow())
    session.add(notification)
    return notification


def subject_for(origin: str, public_url: str) -> str:
    # Apple rejects VAPID tokens whose contact isn't an https: or mailto: URL.
    for candidate in (origin, public_url):
        if candidate.startswith("https://"):
            return candidate
    return "mailto:newsmachine@localhost"


class Notifier:
    def __init__(self, db: Database, sender: Sender | None, public_url: str = "", tick_seconds: float = 15,
                 clock=utcnow):
        self.db = db
        self.sender = sender
        self.public_url = public_url
        self.tick_seconds = tick_seconds
        self.clock = clock
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="push")

    async def start(self) -> None:
        await run_in_threadpool(self._recover)
        self._task = asyncio.create_task(self._loop(), name="notifier")

    def _recover(self) -> None:
        """Deliveries claimed by a process that stopped mid-send get another go."""
        with self.db.session() as session:
            session.execute(update(Delivery).where(Delivery.status == "pending", Delivery.next_attempt_at.is_(None))
                            .values(next_attempt_at=self.clock()))
            session.commit()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def wake_threadsafe(self) -> None:
        """Deliver now instead of at the next tick (called from sync API handlers and the runner)."""
        if self._task is not None:
            self._task.get_loop().call_soon_threadsafe(self._wake.set)

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("notifier tick failed")
            try:
                await asyncio.wait_for(self._wake.wait(), self.tick_seconds)
            except TimeoutError:
                pass
            self._wake.clear()

    async def tick(self) -> None:
        now = self.clock()
        await run_in_threadpool(self.dispatch_due, now)
        jobs = await run_in_threadpool(self._claim_pending, now)
        if not jobs:
            return
        loop = asyncio.get_running_loop()
        results = await asyncio.gather(*(
            loop.run_in_executor(self._pool, self.sender, target, payload, urgency)
            for _, target, payload, urgency in jobs
        ))
        await run_in_threadpool(self._record, [(job[0], result) for job, result in zip(jobs, results)])

    def dispatch_due(self, now: datetime) -> list[int]:
        """Fan out notifications whose time has come into one delivery per subscription."""
        with self.db.session() as session:
            due = session.scalars(select(Notification).where(
                Notification.dispatched_at.is_(None), Notification.deliver_at <= now)).all()
            if not due:
                return []
            subscriptions = session.scalars(select(PushSubscription)).all()
            for notification in due:
                notification.dispatched_at = now
                for sub in subscriptions:
                    session.add(Delivery(notification_id=notification.id, subscription_id=sub.id,
                                         device_label=sub.device.label, status="pending", next_attempt_at=now))
                log.info("notification %s (%s) to %s device(s)", notification.id, notification.kind,
                         len(subscriptions))
            session.commit()
            return [n.id for n in due]

    def _claim_pending(self, now: datetime) -> list[tuple[int, PushTarget, dict, str]]:
        with self.db.session() as session:
            rows = session.execute(
                select(Delivery, Notification, PushSubscription)
                .join(Notification, Delivery.notification_id == Notification.id)
                .join(PushSubscription, Delivery.subscription_id == PushSubscription.id, isouter=True)
                .where(Delivery.status == "pending", Delivery.next_attempt_at <= now)
                .order_by(Delivery.id).limit(64)
            ).all()
            jobs = []
            for delivery, notification, sub in rows:
                if sub is None:  # subscription removed since dispatch
                    delivery.status, delivery.error = "expired", "Notifications were turned off on this device."
                    continue
                delivery.attempts += 1
                delivery.next_attempt_at = None  # not picked up again unless _record reschedules it
                payload = {"title": notification.title, "body": notification.body, "url": notification.url,
                           "tag": f"{notification.kind}-{notification.report_id or notification.id}",
                           "id": notification.id}
                urgency = "normal" if notification.kind == "report" else "high"
                jobs.append((delivery.id, PushTarget(sub.endpoint, sub.p256dh, sub.auth,
                                                     subject_for(sub.origin, self.public_url)), payload, urgency))
            session.commit()
            return jobs

    def _record(self, results: list[tuple[int, PushResult]]) -> None:
        now = self.clock()
        with self.db.session() as session:
            for delivery_id, result in results:
                delivery = session.get(Delivery, delivery_id)
                if delivery is None:
                    continue
                sub = session.get(PushSubscription, delivery.subscription_id) if delivery.subscription_id else None
                delivery.status_code = result.status_code
                delivery.error = result.error
                if result.ok:
                    delivery.status, delivery.sent_at = "sent", now
                    if sub:
                        sub.last_success_at, sub.last_error = now, None
                    continue
                if sub:
                    sub.last_error = result.error or f"HTTP {result.status_code}"
                if result.expired:
                    delivery.status = "expired"
                    if sub:
                        log.info("push subscription %s expired; removing it", sub.id)
                        session.delete(sub)
                elif result.retryable and delivery.attempts <= len(RETRY_DELAYS):
                    delivery.next_attempt_at = now + RETRY_DELAYS[delivery.attempts - 1]
                else:
                    delivery.status = "failed"
                    log.warning("push delivery %s failed: %s %s", delivery_id, result.status_code, result.error)
            session.commit()
