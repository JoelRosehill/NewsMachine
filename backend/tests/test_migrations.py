"""Migrations must never lose data: rebuilding a table (SQLite's way of altering it) used to cascade-delete every
run and report hanging off it."""

import sqlite3

from newsmachine.core.db import Database


def test_migrating_keeps_reports_and_copies_the_database_first(tmp_path):
    path = tmp_path / "newsmachine.db"
    db = Database(f"sqlite:///{path.as_posix()}")
    db.migrate("0007")  # the schema just before the migration that wiped the reports
    con = sqlite3.connect(path)
    con.executescript("""
        INSERT INTO topics (id, name, instructions, cadence, send_time, timezone, active, created_at, updated_at,
                            schedule_changed_at) VALUES (1, 'T', 'x', 'daily', '08:00', 'UTC', 1, '2026-11-03 00:00:00',
                            '2026-11-03 00:00:00', '2026-11-03 00:00:00');
        INSERT INTO runs (id, topic_id, trigger, status, attempts, created_at, tokens_in, tokens_cached, tokens_out,
                          cost_usd) VALUES (1, 1, 'manual', 'succeeded', 1, '2026-11-03 00:00:00', 0, 0, 0, 0);
        INSERT INTO reports (id, run_id, topic_id, title, tldr, markdown, data, created_at, pinned)
                     VALUES (1, 1, 1, 'Kept', 't', 'm', '{}', '2026-11-03 00:00:00', 0);
    """)
    con.commit()
    con.close()

    db.migrate()

    con = sqlite3.connect(path)
    assert con.execute("select title from reports").fetchall() == [("Kept",)]
    assert con.execute("select count(*) from runs").fetchone() == (1,)
    assert con.execute("select shared from topics").fetchone() == (0,)
    assert con.execute("pragma foreign_keys").fetchone() == (0,)  # a fresh connection: the default, untouched
    copies = list((tmp_path / "backups").glob("newsmachine-before-*.db"))
    assert len(copies) == 1
    assert sqlite3.connect(copies[0]).execute("select count(*) from reports").fetchone() == (1,)
    db.migrate()  # nothing to do: no second copy
    assert len(list((tmp_path / "backups").glob("newsmachine-before-*.db"))) == 1
