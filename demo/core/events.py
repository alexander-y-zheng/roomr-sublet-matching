"""The event log (R-LOG-01): every state change writes one row, stamped with demo time.

Dashboard metrics are computed only from these rows (section 14.5). Call `log_event` inside the
same session as the change it records, so both commit together or neither does.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlmodel import Session, SQLModel, select

from core import clock
from core.models import Event


class EventKind(StrEnum):
    """Event kinds in use. Later build steps add the kinds for their state transitions."""

    CLOCK_SET = "clock_set"
    CLOCK_ADVANCED = "clock_advanced"


def _jsonable(value: Any) -> Any:
    """Make a payload storable as JSON (dates become ISO strings)."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return value


def log_event(
    session: Session,
    kind: str,
    *,
    actor_id: int | None = None,
    ref_table: str | None = None,
    ref_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> Event:
    """Record one state change at the current demo time (R-LOG-01) and return the row."""
    if not str(kind).strip():
        raise ValueError("An event needs a kind.")
    if ref_table is not None and ref_table not in SQLModel.metadata.tables:
        raise ValueError(f"Unknown table for an event reference: {ref_table!r}.")
    if ref_id is not None and ref_table is None:
        raise ValueError("An event that references a row must name its table.")
    event = Event(
        at=clock.now(session),
        actor_id=actor_id,
        kind=str(kind),
        ref_table=ref_table,
        ref_id=ref_id,
        payload=_jsonable(payload or {}),
    )
    session.add(event)
    session.flush()
    return event


def list_events(
    session: Session,
    *,
    kind: str | None = None,
    since: datetime | None = None,
    ref_table: str | None = None,
    ref_id: int | None = None,
) -> list[Event]:
    """Events in demo-time order, optionally filtered (the dashboard reads only these)."""
    statement = select(Event)
    if kind is not None:
        statement = statement.where(Event.kind == str(kind))
    if since is not None:
        statement = statement.where(Event.at >= since)
    if ref_table is not None:
        statement = statement.where(Event.ref_table == ref_table)
    if ref_id is not None:
        statement = statement.where(Event.ref_id == ref_id)
    return list(session.exec(statement.order_by(Event.at, Event.id)))
