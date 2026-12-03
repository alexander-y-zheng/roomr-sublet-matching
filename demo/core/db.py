"""SQLite engine, sessions, schema setup and reset (CLAUDE.md sections 5, 8 and 14.1).

All shared state lives in one SQLite file in WAL mode, so the four demo windows (separate
Streamlit sessions) can read while another writes. `st.session_state` holds form drafts only.
The settings helpers here are low level and write no events: callers that change demo state
(the clock, services) log the event themselves (R-LOG-01).
"""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, event
from sqlmodel import Session, SQLModel, create_engine

from core import config
from core import models  # noqa: F401  (importing registers every table on SQLModel.metadata)
from core.models import Setting, SettingKey

_engine: Engine | None = None
_engine_path: Path | None = None


def db_path() -> Path:
    """The database file: `DEMO_DB_PATH` if set (tests), else `demo/demo.db`."""
    override = os.environ.get(config.DB_PATH_ENV)
    return Path(override) if override else config.DB_PATH


def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """WAL lets windows read during a write; foreign keys are off in SQLite unless asked for."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute(f"PRAGMA busy_timeout={config.SQLITE_BUSY_TIMEOUT_MS}")
    cursor.close()


def get_engine() -> Engine:
    """The shared engine for the current database file, created on first use."""
    global _engine, _engine_path
    path = db_path()
    if _engine is None or _engine_path != path:
        dispose_engine()
        path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False}
        )
        event.listen(engine, "connect", _set_sqlite_pragmas)
        _engine, _engine_path = engine, path
    return _engine


def dispose_engine() -> None:
    """Close every pooled connection (tests call this so Windows can release the file)."""
    global _engine, _engine_path
    if _engine is not None:
        _engine.dispose()
    _engine, _engine_path = None, None


@contextmanager
def session_scope(*, write: bool = False) -> Iterator[Session]:
    """A session that commits on success and rolls back on any error.

    Objects stay readable after the commit (`expire_on_commit=False`), which views need.
    `write=True` takes SQLite's write lock first (`BEGIN IMMEDIATE`), so a service's checks and
    its changes run as one serial step: two windows acting at once can't both pass a guard such
    as R-HOLD-01 and both commit. The other waits up to `SQLITE_BUSY_TIMEOUT_MS`, then reads the
    first one's result. Readers are never blocked (WAL).
    """
    with Session(get_engine(), expire_on_commit=False) as session:
        try:
            if write:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


def default_settings() -> dict[str, str]:
    """Settings every fresh database starts with (section 8)."""
    return {
        SettingKey.DEMO_NOW.value: config.DEMO_START.isoformat(),
        SettingKey.MODEL_MODE.value: config.DEFAULT_MODEL_MODE,
        SettingKey.FORCE_FAIL_STUDENT_CHECK.value: "false",
    }


def init_db() -> None:
    """Create missing tables and missing default settings. Safe on every app start."""
    SQLModel.metadata.create_all(get_engine())
    with session_scope() as session:
        for key, value in default_settings().items():
            if session.get(Setting, key) is None:
                session.add(Setting(key=key, value=value))


def reset_db(*, recreate_schema: bool = False) -> None:
    """Empty every table and restore the default settings (scenario loads, section 15.4).

    Rows are deleted rather than tables dropped, so windows that are already open keep a valid
    schema. Pass `recreate_schema=True` after changing models.py. Ids restart at 1 because
    SQLite reuses rowids in an empty table, so every preset gets the same ids on each load.
    """
    engine = get_engine()
    if recreate_schema:
        SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with session_scope(write=True) as session:
        connection = session.connection()
        for table in reversed(SQLModel.metadata.sorted_tables):  # children before parents
            connection.execute(table.delete())
    init_db()
    with session_scope(write=True) as session:
        # Ids restart after a reset, so caches keyed on row counts and ids (matching's CF state)
        # also key on this, which changes on every reset, from any process.
        set_setting(session, SettingKey.RESET_GENERATION, uuid.uuid4().hex)


def get_setting(session: Session, key: str, default: str | None = None) -> str | None:
    """Read one shared setting (no event)."""
    row = session.get(Setting, str(key))
    return row.value if row is not None else default


def set_setting(session: Session, key: str, value: str) -> None:
    """Write one shared setting (no event: the caller logs the state change)."""
    row = session.get(Setting, str(key))
    if row is None:
        session.add(Setting(key=str(key), value=value))
    else:
        row.value = value
        session.add(row)
