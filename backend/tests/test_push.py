import asyncio
import time
from datetime import datetime, timedelta, timezone

from newsmachine.core.db import Database
from newsmachine.core.models import (
    Delivery,
    Device,
    GuestAccess,
    Notification,
    PushSubscription,
    Report,
    Run,
    Topic,
)
from newsmachine.notify.notifier import Notifier, queue_for_run, queue_test
from newsmachine.notify.push import application_server_key, load_vapid
from newsmachine.research.runner import RunExecutor

from .conftest import FakeSender

SUB = {"endpoint": "https://web.push.apple.com/QGx1", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}
# Ahead of the real clock, which queue_for_run() uses for "now".
NOW = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=1)


def wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_pwa_files_are_public(client):
    res = client.get("/manifest.webmanifest")
    assert res.status_code == 200 and res.headers["content-type"].startswith("application/manifest+json")
    assert res.json()["display"] == "standalone"
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "showNotification" in sw.text and sw.headers["cache-control"] == "no-cache"
    assert client.get("/icons/apple-touch-icon.png").content.startswith(b"\x89PNG")
    assert client.get("/api/push/key").status_code == 401  # everything else stays locked


def test_subscribe_list_and_unsubscribe(authed):
    key = authed.get("/api/push/key").json()["public_key"]
    assert len(key) == 87  # 65-byte uncompressed P-256 point, base64url without padding

    sub = authed.post("/api/push/subscriptions", json=SUB).json()
    assert sub["current_device"] is True
    again = authed.post("/api/push/subscriptions", json={**SUB, "keys": {**SUB["keys"], "auth": "b" * 22}}).json()
    assert again["id"] == sub["id"]  # same endpoint updates the row
    assert len(authed.get("/api/push/subscriptions").json()) == 1

    bad = authed.post("/api/push/subscriptions", json={**SUB, "endpoint": "http://evil.example/x"})
    assert bad.status_code == 422

    assert authed.delete(f"/api/push/subscriptions/{sub['id']}").status_code == 204
    assert authed.get("/api/push/subscriptions").json() == []


def test_test_notification_is_delivered_and_logged(authed):
    assert authed.post("/api/push/test").status_code == 409  # nobody to send to yet
    authed.post("/api/push/subscriptions", json=SUB)
    assert authed.post("/api/push/test").status_code == 202

    sender = authed.app.state.notifier.sender
    assert wait_for(lambda: sender.sent), "notifier did not send"
    target, payload, urgency = sender.sent[0]
    assert target.endpoint == SUB["endpoint"] and target.subject.startswith(("https://", "mailto:"))
    assert payload["title"] == "NewsMachine" and payload["url"] == "/" and urgency == "high"

    assert wait_for(lambda: authed.get("/api/notifications").json()[0]["deliveries"][0]["status"] == "sent")


def test_revoking_a_device_removes_its_subscriptions(authed):
    authed.post("/api/push/subscriptions", json=SUB)
    device_id = authed.get("/api/devices").json()[0]["id"]
    authed.delete(f"/api/devices/{device_id}")
    with authed.app.state.db.session() as session:
        assert session.query(PushSubscription).count() == 0


def test_pairing_code_is_shown_to_unlocked_devices(authed, settings):
    from .conftest import read_code

    assert authed.get("/api/auth/code").json()["code"] == read_code(settings)


# --- notifier without the web app -------------------------------------------------------------

def setup_db(settings, *, slot_at=None, status="succeeded"):
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        device = Device(label="iPhone", token_hash="x" * 64)
        topic = Topic(name="Korean Peninsula", instructions="x", cadence="daily", send_time="08:00",
                      timezone="Europe/Riga")
        session.add_all([device, topic])
        session.flush()
        session.add(PushSubscription(device_id=device.id, origin="https://news.example.sslip.io", **{
            "endpoint": SUB["endpoint"], "p256dh": SUB["keys"]["p256dh"], "auth": SUB["keys"]["auth"]}))
        run = Run(topic_id=topic.id, trigger="schedule", status=status, slot_at=slot_at, error="boom")
        session.add(run)
        session.flush()
        if status == "succeeded":
            session.add(Report(run_id=run.id, topic_id=topic.id, title="T", tldr="Pyongyang fired " * 40,
                               markdown="", data={}))
        session.commit()
        session.refresh(run)
        queue_for_run(session, run)
        session.commit()
    return db


def make_notifier(db, sender, clock):
    return Notifier(db, sender, public_url="", clock=lambda: clock[0])


def test_scheduled_report_waits_for_send_time(settings):
    slot = NOW + timedelta(minutes=20)
    db = setup_db(settings, slot_at=slot)
    sender, clock = FakeSender(), [NOW]
    notifier = make_notifier(db, sender, clock)
    with db.session() as session:
        n = session.query(Notification).one()
        assert n.kind == "report" and n.deliver_at == slot and n.url.startswith("/reports/")
        assert n.body == "Today's report is ready."

    asyncio.run(notifier.tick())
    assert sender.sent == []  # finished early: held until the send time
    clock[0] = slot
    asyncio.run(notifier.tick())
    [(target, payload, urgency)] = sender.sent
    assert payload["title"] == "Korean Peninsula" and urgency == "normal"
    assert target.subject == "https://news.example.sslip.io"


def test_failed_run_notifies_immediately(settings):
    db = setup_db(settings, status="failed")
    with db.session() as session:
        n = session.query(Notification).one()
        assert n.kind == "failure" and "boom" in n.body


def test_retries_then_drops_expired_subscription(settings):
    db = setup_db(settings, slot_at=NOW)
    sender, clock = FakeSender(status=503), [NOW]
    notifier = make_notifier(db, sender, clock)

    asyncio.run(notifier.tick())
    with db.session() as session:
        d = session.query(Delivery).one()
        assert d.status == "pending" and d.attempts == 1 and d.next_attempt_at == NOW + timedelta(minutes=1)

    asyncio.run(notifier.tick())
    assert len(sender.sent) == 1  # not before the backoff

    clock[0] = NOW + timedelta(minutes=1)
    sender.status = 410
    asyncio.run(notifier.tick())
    with db.session() as session:
        assert session.query(Delivery).one().status == "expired"
        assert session.query(PushSubscription).count() == 0


def test_rejected_push_fails_without_retry(settings):
    db = setup_db(settings, slot_at=NOW)
    sender = FakeSender(status=403)  # e.g. Apple's BadJwtToken
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    with db.session() as session:
        d = session.query(Delivery).one()
        assert d.status == "failed" and d.status_code == 403
        assert session.query(PushSubscription).one().last_error == "HTTP 403"


def test_runner_queues_notification_when_a_run_fails(settings):
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        topic = Topic(name="T", instructions="x", cadence="daily", send_time="08:00", timezone="UTC")
        session.add(topic)
        session.flush()
        run = Run(topic_id=topic.id, trigger="manual")
        session.add(run)
        session.commit()
        run_id = run.id

    async def broken(ctx):
        raise RuntimeError("DeepSeek is down")

    woken = []
    executor = RunExecutor(db, 1, 3, broken, on_notification=lambda: woken.append(True))

    async def go():
        executor.start()
        await executor.run_to_completion(run_id)
        await executor.shutdown()

    asyncio.run(go())
    with db.session() as session:
        n = session.query(Notification).one()
        assert n.kind == "failure" and "DeepSeek is down" in n.body and n.run_id == run_id
    assert woken


def test_vapid_key_is_generated_once(settings):
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        first = application_server_key(load_vapid(session))
    with db.session() as session:
        assert application_server_key(load_vapid(session)) == first


# --- who a notification reaches ---------------------------------------------------------------

OWNER_ENDPOINT = "https://web.push.apple.com/owner"
GUEST_ENDPOINT = "https://web.push.apple.com/guest"


def setup_fanout(settings, *, shared=True, notify=True, kind="report"):
    """An owner and a guest subscription, a guest access row, and the run's notification queued."""
    db = Database.from_settings(settings)
    db.migrate()
    with db.session() as session:
        owner = Device(label="Owner", token_hash="o" * 64, role="owner")
        guest = Device(label="Guest", token_hash="g" * 64, role="guest")
        topic = Topic(name="Korean Peninsula", instructions="x", cadence="manual", send_time="08:00",
                      timezone="UTC", shared=shared)
        session.add_all([owner, guest, topic])
        session.flush()
        session.add(GuestAccess(device_id=guest.id, topic_id=topic.id, notify=notify))
        for device, endpoint, key in ((owner, OWNER_ENDPOINT, "B"), (guest, GUEST_ENDPOINT, "C")):
            session.add(PushSubscription(device_id=device.id, endpoint=endpoint, p256dh=key * 87,
                                         auth="a" * 22, origin="https://news.example"))
        run = Run(topic_id=topic.id, trigger="manual", status="succeeded" if kind == "report" else "failed",
                  error="boom")
        session.add(run)
        session.flush()
        if kind == "report":
            session.add(Report(run_id=run.id, topic_id=topic.id, title="T", tldr="x", markdown="", data={}))
        session.commit()
        session.refresh(run)
        queue_for_run(session, run)
        session.commit()
        return db, owner.id, guest.id


def endpoints_sent(sender) -> set[str]:
    return {target.endpoint for target, _, _ in sender.sent}


def test_report_notification_reaches_guests_following_the_topic(settings):
    db, _, _ = setup_fanout(settings)
    sender = FakeSender()
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    assert endpoints_sent(sender) == {OWNER_ENDPOINT, GUEST_ENDPOINT}


def test_report_notification_skips_guests_who_did_not_opt_in(settings):
    db, _, _ = setup_fanout(settings, notify=False)
    sender = FakeSender()
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    assert endpoints_sent(sender) == {OWNER_ENDPOINT}


def test_unshared_topic_never_notifies_guests(settings):
    db, _, _ = setup_fanout(settings, shared=False, notify=True)
    sender = FakeSender()
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    assert endpoints_sent(sender) == {OWNER_ENDPOINT}


def test_failure_notifications_go_to_owners_only(settings):
    db, _, _ = setup_fanout(settings, kind="failed")
    sender = FakeSender()
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    assert endpoints_sent(sender) == {OWNER_ENDPOINT}


def test_test_notification_goes_only_to_the_requesting_device(settings):
    db, _, guest_id = setup_fanout(settings)
    with db.session() as session:
        session.query(Delivery).delete()
        session.query(Notification).delete()
        notification = queue_test(session, guest_id)
        session.commit()
        assert notification.device_id == guest_id

    sender = FakeSender()
    asyncio.run(make_notifier(db, sender, [NOW]).tick())
    assert endpoints_sent(sender) == {GUEST_ENDPOINT}
