from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from newsmachine.core.config import Settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"

log = logging.getLogger("newsmachine.db")


class Database:
    def __init__(self, url: str):
        self.url = url
        self.engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
        event.listen(self.engine, "connect", _sqlite_pragmas)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> Database:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        return cls(settings.database_url)

    def session(self) -> Session:
        return self.sessions()

    def migrate(self, revision: str = "head") -> None:
        """Bring the schema up to date, safely.

        SQLite can't alter most columns in place, so a migration rebuilds the table: copy, drop, rename. With
        foreign keys on, dropping the old table cascades: every run, report and source hanging off it is deleted
        (that is how 0008 wiped the reports). So migrations run with foreign keys off, are checked afterwards, and
        the database is copied aside first."""
        cfg = Config()
        cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
        cfg.set_main_option("sqlalchemy.url", self.url)
        with self.engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
            target = ScriptDirectory.from_config(cfg).get_current_head() if revision == "head" else revision
            if current == target:
                return
            if current is not None and inspect(connection).has_table("reports"):
                saved = self._copy_aside(f"before-{target}")
                log.info("database copied to %s before migrating %s -> %s", saved, current, target)
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")  # no-op inside a transaction: set it first
            try:
                cfg.attributes["connection"] = connection
                command.upgrade(cfg, revision)
                connection.commit()
                broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise RuntimeError(f"migration left {len(broken)} broken references, e.g. {broken[:3]}")
            finally:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    def _copy_aside(self, label: str) -> Path | None:
        """A full copy of the database file next to the daily backups (SQLite online backup)."""
        path = Path(self.engine.url.database or "")
        if not path.exists():
            return None
        folder = path.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{path.stem}-{label}-{datetime.now():%Y%m%d-%H%M%S}.db"
        source, dest = sqlite3.connect(path), sqlite3.connect(target)
        try:
            source.backup(dest)
        finally:
            dest.close()
            source.close()
        return target

    def iter_session(self) -> Iterator[Session]:
        with self.session() as session:
            yield session


def _sqlite_pragmas(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()
