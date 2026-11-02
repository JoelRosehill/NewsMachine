import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone

from newsmachine.core.db import Database
from newsmachine.core.maintenance import Maintenance, RestartWatcher, backup_database, prune_raw_material
from newsmachine.core.models import Article, Evidence, Report, Run, RunCheckpoint, Topic

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)


def seed(db, finished_days_ago):
    with db.session() as session:
        topic = Topic(name="T", instructions="x", cadence="daily", send_time="08:00", timezone="UTC")
        session.add(topic)
        session.flush()
        run = Run(topic_id=topic.id, trigger="manual", status="succeeded",
                  finished_at=NOW - timedelta(days=finished_days_ago))
        session.add(run)
        session.flush()
        session.add_all([
            Article(run_id=run.id, url="https://a.example/1", title="t", domain="a.example", origin="search"),
            Evidence(run_id=run.id, url="https://a.example/1", final_url="https://a.example/1", title="t",
                     domain="a.example", route="direct", text="full article text"),
            RunCheckpoint(run_id=run.id, key="brief", data={}),
            Report(run_id=run.id, topic_id=topic.id, title="R", tldr="t", markdown="m", data={}),
        ])
        session.commit()
        return run.id


def test_backup_is_a_consistent_copy_and_old_ones_rotate(settings):
    settings = settings.model_copy(update={"backup_keep": 2})
    db = Database.from_settings(settings)
    db.migrate()
    seed(db, 1)
    for day in (1, 2, 3):
        path, removed = backup_database(settings, datetime(2026, 11, day))
    assert path.name == "newsmachine-2026-11-03.db"
    assert [p.name for p in removed] == ["newsmachine-2026-11-01.db"]
    assert sorted(p.name for p in (settings.data_dir / "backups").glob("*.db")) == [
        "newsmachine-2026-11-02.db", "newsmachine-2026-11-03.db"]
    copy = sqlite3.connect(path)
    assert copy.execute("select count(*) from reports").fetchone()[0] == 1
    copy.close()
    assert not Maintenance(settings, db).due(datetime(2026, 11, 3))
    assert Maintenance(settings, db).due(datetime(2026, 11, 4))


def test_prune_keeps_reports_but_drops_old_raw_material(settings):
    db = Database.from_settings(settings)
    db.migrate()
    old, recent = seed(db, 45), seed(db, 3)
    articles, evidence = prune_raw_material(db, retain_days=30, now=NOW)
    assert (articles, evidence) == (1, 1)
    with db.session() as session:
        assert session.query(Article).filter_by(run_id=old).count() == 0
        assert session.query(Article).filter_by(run_id=recent).count() == 1
        assert session.query(Evidence).filter_by(run_id=old).one().text == ""
        assert session.query(Evidence).filter_by(run_id=recent).one().text == "full article text"
        assert session.query(RunCheckpoint).filter_by(run_id=old).count() == 0
        assert session.query(Report).count() == 2


def test_restart_flag_waits_for_the_running_run(settings):
    db = Database.from_settings(settings)
    db.migrate()
    run_id = seed(db, 0)
    with db.session() as session:
        session.get(Run, run_id).status = "running"
        session.commit()
    restarts = []
    watcher = RestartWatcher(settings, db, interval=0.02, on_restart=lambda: restarts.append(1))
    watcher.flag.write_text("now")

    async def go():
        await watcher.start()
        await asyncio.sleep(0.15)
        assert restarts == [] and watcher.flag.exists()  # never cut a run short
        with db.session() as session:
            session.get(Run, run_id).status = "succeeded"
            session.commit()
        await asyncio.sleep(0.15)
        await watcher.stop()

    asyncio.run(go())
    assert restarts == [1]
    assert not watcher.flag.exists()
