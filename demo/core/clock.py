"""The demo clock (CLAUDE.md section 8): the only module that decides what time it is.

Demo time is a shared setting, so every window sees the same clock, and Demo Control can jump
ahead (+1 day, +72 hours, move-in, move-out) to show reminders and timeouts (R-TRUST-03). The
computer's clock is never read: the demo starts at DEMO_START and moves only when told to.
Each change writes an event (R-LOG-01).

Every function takes an optional session. Pass the caller's session to keep the change in the
caller's transaction; leave it out to read or write in a session of its own.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TypeVar

from sqlmodel import Session

from core import config, db
from core.models import SettingKey

T = TypeVar("T")


def _in_session(session: Session | None, work: Callable[[Session], T]) -> T:
    if session is not None:
        return work(session)
    with db.session_scope() as own_session:
        return work(own_session)


def now(session: Session | None = None) -> datetime:
    """The current demo time (naive Boston local time)."""

    def read(s: Session) -> datetime:
        raw = db.get_setting(s, SettingKey.DEMO_NOW)
        return datetime.fromisoformat(raw) if raw else config.DEMO_START

    return _in_session(session, read)


def _move_to(s: Session, when: datetime, kind: str, actor_id: int | None) -> datetime:
    from core import events  # imported here because events.py imports this module

    before = now(s)
    db.set_setting(s, SettingKey.DEMO_NOW, when.isoformat())
    events.log_event(s, kind, actor_id=actor_id, payload={"from": before, "to": when})
    return when


def set_now(
    when: datetime, *, session: Session | None = None, actor_id: int | None = None
) -> datetime:
    """Jump the clock to `when` (for example move-in day) and log `clock_set`."""
    if when.tzinfo is not None:
        raise ValueError("Demo time is naive Boston local time; pass a datetime without a timezone.")
    from core.events import EventKind

    return _in_session(session, lambda s: _move_to(s, when, EventKind.CLOCK_SET, actor_id))


def advance(
    *,
    days: float = 0,
    hours: float = 0,
    session: Session | None = None,
    actor_id: int | None = None,
) -> datetime:
    """Move the clock forward by `days` and `hours`, log `clock_advanced`, return the new time."""
    delta = timedelta(days=days, hours=hours)
    if delta <= timedelta(0):
        raise ValueError("The demo clock only moves forward. Use set_now() or reset() to go back.")
    from core.events import EventKind

    return _in_session(
        session, lambda s: _move_to(s, now(s) + delta, EventKind.CLOCK_ADVANCED, actor_id)
    )


def reset(*, session: Session | None = None, actor_id: int | None = None) -> datetime:
    """Put the clock back to DEMO_START (logged as `clock_set`)."""
    return set_now(config.DEMO_START, session=session, actor_id=actor_id)
