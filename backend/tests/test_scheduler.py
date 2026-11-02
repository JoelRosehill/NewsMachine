import asyncio
from datetime import datetime, timedelta, timezone

from newsmachine.core.db import Database
from newsmachine.core.models import Run, Topic
from newsmachine.core.scheduler import Scheduler
from newsmachine.research.runner import RunExecutor

from .conftest import instant_pipeline

NOW = datetime(2026, 11, 2, 6, 30, 20, tzinfo=timezone.utc)  # 08:30:20 in Riga, just after research opens


def setup(settings, **topic_fields):
    db = Database.from_settings(settings)
    db.migrate()
    executor = RunExecutor(db, max_concurrent=2, max_attempts=3, pipeline=instant_pipeline)
    scheduler = Scheduler(db, executor, lead=timedelta(minutes=30), catchup=timedelta(hours=6),
                          tick_seconds=15, clock=lambda: NOW)
    with db.session() as session:
        topic = Topic(name="T", instructions="x", cadence="daily", send_time="09:00",
                      timezone="Europe/Riga", schedule_changed_at=NOW - timedelta(days=1), **topic_fields)
        session.add(topic)
        session.commit()
    return db, executor, scheduler


def test_creates_due_run_once(settings):
    db, _, scheduler = setup(settings)
    first = scheduler.create_due_runs(NOW)
    assert len(first) == 1
    assert scheduler.create_due_runs(NOW + timedelta(minutes=5)) == []
    with db.session() as session:
        run = session.get(Run, first[0])
        assert run.trigger == "schedule"
        assert run.slot_at == datetime(2026, 11, 2, 7, 0, tzinfo=timezone.utc)


def test_topic_created_inside_open_window_is_not_catchup(settings):
    db, _, scheduler = setup(settings)
    with db.session() as session:
        topic = session.get(Topic, 1)
        topic.schedule_changed_at = NOW + timedelta(minutes=10)
        session.commit()
    [run_id] = scheduler.create_due_runs(NOW + timedelta(minutes=10, seconds=5))
    with db.session() as session:
        assert session.get(Run, run_id).trigger == "schedule"


def test_paused_topics_are_skipped(settings):
    _, _, scheduler = setup(settings, active=False)
    assert scheduler.create_due_runs(NOW) == []


def test_catchup_after_downtime_is_labelled(settings):
    db, _, scheduler = setup(settings)
    [run_id] = scheduler.create_due_runs(NOW + timedelta(hours=3))
    with db.session() as session:
        assert session.get(Run, run_id).trigger == "catchup"


def test_interrupted_runs_are_requeued_and_finish(settings):
    db, executor, scheduler = setup(settings)
    [run_id] = scheduler.create_due_runs(NOW)
    with db.session() as session:
        run = session.get(Run, run_id)
        run.status, run.attempts = "running", 1
        session.commit()

    async def scenario():
        executor.start()
        await scheduler.start()
        await asyncio.sleep(0.3)
        await scheduler.stop()
        await executor.shutdown()

    asyncio.run(scenario())
    with db.session() as session:
        run = session.get(Run, run_id)
        assert run.status == "succeeded" and run.attempts == 2


def test_runs_with_a_live_heartbeat_elsewhere_are_left_alone(settings):
    db, _, scheduler = setup(settings)
    [run_id] = scheduler.create_due_runs(NOW)
    with db.session() as session:
        run = session.get(Run, run_id)
        run.status, run.worker, run.heartbeat_at = "running", "other-host:123", NOW - timedelta(seconds=30)
        session.commit()
    assert scheduler.requeue_abandoned(NOW, own=set()) == []
    # Once the other worker goes quiet for long enough, the run is taken over.
    assert scheduler.requeue_abandoned(NOW + timedelta(minutes=5), own=set()) == [run_id]
