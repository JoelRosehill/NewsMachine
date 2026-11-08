"""Queues notifications for finished runs and delivers them to every subscribed device, with retries."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from newsmachine.core.db import Database
from newsmachine.core.models import (
    Delivery,
    GuestAccess,
    Notification,
    PushSubscription,
    ReportTranslation,
    Run,
    Topic,
    utcnow,
)
from newsmachine.notify.push import PushResult, PushTarget, Sender

log = logging.getLogger("newsmachine.notify")

RETRY_DELAYS = [timedelta(minutes=m) for m in (1, 5, 15, 60)]  # then give up
MAX_BODY = 230  # iOS shows about four lines on the lock screen
# A report notification waits this long at most for the translation a subscribed device reads in.
TRANSLATION_WAIT = timedelta(minutes=20)

# Notification texts in the other languages a device can be set to (titles are topic names, kept as written).
TEXTS = {
    "lv": {
        "Today's report is ready.": "Šodienas pārskats ir gatavs.",
        "This week's report is ready.": "Šīs nedēļas pārskats ir gatavs.",
        "Your report is ready.": "Jūsu pārskats ir gatavs.",
        "Notifications work on this device.": "Paziņojumi šajā ierīcē darbojas.",
        "The run stopped with an error.": "Izpēte apstājās kļūdas dēļ.",
        ": research failed": ": izpēte neizdevās",
    },
}


def localize(notification: Notification, language: str) -> tuple[str, str]:
    texts = TEXTS.get(language)
    title, body = notification.title, notification.body
    if not texts:
        return title, body
    if notification.kind == "failure" and title.endswith(": research failed"):
        title = title.removesuffix(": research failed") + texts[": research failed"]
    return title, texts.get(body, body)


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
            body={"weekly": "This week's report is ready.", "manual": "Your report is ready."}.get(
                topic.cadence, "Today's report is ready."),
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


def queue_test(session: Session, device_id: int) -> Notification:
    """A test notification for one device: it goes to that device's subscriptions only."""
    notification = Notification(kind="test", device_id=device_id, title="NewsMachine",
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

    def _targets(self, session: Session, notification: Notification,
                 subscriptions: list[PushSubscription]) -> list[PushSubscription]:
        """Who gets this notification: one device for a test, owners always, guests only for topics they follow."""
        if notification.device_id is not None:
            return [sub for sub in subscriptions if sub.device_id == notification.device_id]
        owners = [sub for sub in subscriptions
                  if sub.device.role == "owner" and sub.device.revoked_at is None]
        if notification.kind != "report" or notification.topic_id is None:
            return owners  # failure notifications never go to guests
        guest_ids = set(session.scalars(
            select(GuestAccess.device_id)
            .join(Topic, Topic.id == GuestAccess.topic_id)
            .where(GuestAccess.topic_id == notification.topic_id,
                   GuestAccess.notify.is_(True), Topic.shared.is_(True))
        ).all())
        guests = [sub for sub in subscriptions
                  if sub.device_id in guest_ids and sub.device.role == "guest" and sub.device.revoked_at is None]
        return owners + guests

    def dispatch_due(self, now: datetime) -> list[int]:
        """Fan out notifications whose time has come into one delivery per subscription."""
        with self.db.session() as session:
            due = session.scalars(select(Notification).where(
                Notification.dispatched_at.is_(None), Notification.deliver_at <= now)).all()
            if not due:
                return []
            subscriptions = session.scalars(
                select(PushSubscription).options(selectinload(PushSubscription.device))).all()
            for notification in list(due):
                targets = self._targets(session, notification, subscriptions)
                languages = {sub.device.language for sub in targets} - {"en"}
                if notification.kind == "report" and languages and now - notification.deliver_at < TRANSLATION_WAIT:
                    translating = session.scalar(select(ReportTranslation.id).where(
                        ReportTranslation.report_id == notification.report_id,
                        ReportTranslation.language.in_(languages),
                        ReportTranslation.status.in_(("pending", "running"))))
                    if translating is not None:  # held until the translation is done, so the tap opens it ready
                        due.remove(notification)
                        continue
                notification.dispatched_at = now
                for sub in targets:
                    session.add(Delivery(notification_id=notification.id, subscription_id=sub.id,
                                         device_label=sub.device.label, status="pending", next_attempt_at=now))
                log.info("notification %s (%s) to %s device(s)", notification.id, notification.kind, len(targets))
            session.commit()
            return [n.id for n in due if n.dispatched_at is not None]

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
                title, body = localize(notification, sub.device.language)
                payload = {"title": title, "body": body, "url": notification.url,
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
