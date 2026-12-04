"""SQLite engine, sessions, schema setup and reset (CLAUDE.md sections 5, 8 and 14.1).

All shared state lives in one SQLite file in WAL mode, so the four demo windows (separate
Streamlit sessions) can read while another writes. `st.session_state` holds form drafts only.
The settings helpers here are low level and write no events: callers that change demo state
(the clock, services) log the event themselves (R-LOG-01).
"""

import hashlib
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, event, inspect, text
from sqlalchemy.schema import CreateTable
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


def schema_fingerprint() -> int:
    """A hash of the schema models.py defines (tables, columns, CHECK constraints), small enough
    for SQLite's `PRAGMA user_version` (a signed 32-bit integer)."""
    engine = get_engine()
    ddl = "\n".join(str(CreateTable(t).compile(engine)).strip() for t in SQLModel.metadata.sorted_tables)
    return int(hashlib.sha256(ddl.encode("utf-8")).hexdigest()[:7], 16)


def stored_schema_fingerprint() -> int:
    """The fingerprint the database file was stamped with (0 when never stamped)."""
    with get_engine().connect() as connection:
        return int(connection.execute(text("PRAGMA user_version")).scalar() or 0)


def schema_is_current() -> bool:
    """True when the file's tables were built from the current models.py (for example, after the
    `note_flag` staff item kind was added, an older file is not current)."""
    return stored_schema_fingerprint() == schema_fingerprint()


def _stamp_schema() -> None:
    with get_engine().begin() as connection:
        connection.execute(text(f"PRAGMA user_version = {schema_fingerprint()}"))


def init_db() -> None:
    """Create missing tables and missing default settings. Safe on every app start. A new file
    is stamped with the schema fingerprint; an older file is left for reset_db to rebuild."""
    engine = get_engine()
    fresh = not inspect(engine).get_table_names()
    SQLModel.metadata.create_all(engine)
    if fresh:
        _stamp_schema()
    with session_scope() as session:
        missing = [k for k in default_settings() if session.get(Setting, k) is None]
    if missing:  # only a new file: reset_db restores the defaults in its own transaction
        with session_scope(write=True) as session:
            _add_missing_defaults(session)


def _add_missing_defaults(session: Session) -> None:
    for key, value in default_settings().items():
        if session.get(Setting, key) is None:
            session.add(Setting(key=key, value=value))


def reset_db(*, recreate_schema: bool = False) -> bool:
    """Empty every table and restore the default settings (scenario loads, section 15.4).
    Returns True when the schema was rebuilt.

    Rows are deleted rather than tables dropped, so windows that are already open keep a valid
    schema. The tables are dropped and rebuilt only when asked (`recreate_schema=True`) or when
    the file was built from an older models.py (its fingerprint differs, `schema_is_current`).
    Ids restart at 1 because SQLite reuses rowids in an empty table, so every preset gets the
    same ids on each load.
    """
    engine = get_engine()
    recreate = recreate_schema or not schema_is_current()
    if recreate:
        SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    _stamp_schema()
    # One transaction: an open window never sees the tables empty without their default settings
    # (its own init_db would then race this one to insert them, step 8).
    with session_scope(write=True) as session:
        connection = session.connection()
        for table in reversed(SQLModel.metadata.sorted_tables):  # children before parents
            connection.execute(table.delete())
        _add_missing_defaults(session)
        # Ids restart after a reset, so caches keyed on row counts and ids (matching's CF state)
        # also key on this, which changes on every reset, from any process.
        set_setting(session, SettingKey.RESET_GENERATION, uuid.uuid4().hex)
    return recreate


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
