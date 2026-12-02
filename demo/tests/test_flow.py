"""Flow tests.

Step 1 covers the infrastructure every flow relies on: the database (create, reset, WAL,
constraints that guard the state machines in section 7), the demo clock and the event log.
Flow tests for the state transitions themselves (TC-FLOW-01, RT-*) arrive in step 5.
"""

import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import func, select

from core import clock, config, events
from core.events import EventKind
from core.models import (
    Approval,
    Event,
    Landlord,
    Listing,
    Match,
    ModelMode,
    ProfileAnswer,
    Role,
    Setting,
    SettingKey,
    Swipe,
    User,
)

# Section 8, one entry per table.
EXPECTED_TABLES = {
    "user", "landlord", "listing", "household", "request", "profile_answer", "swipe", "match",
    "approval", "agreement", "payment", "message", "staff_item", "outcome", "event", "setting",
}


def _user(session, name="Maya", role=Role.SUBLESSOR):
    user = User(role=role, display_name=name, email=f"{name.lower()}.demo@northeastern.edu")
    session.add(user)
    session.flush()
    return user


def _listing(session, sublessor, **overrides):
    fields = dict(
        sublessor_id=sublessor.id,
        neighborhood="Mission Hill",
        rent=1150,
        start_date=date(2027, 1, 2),
        end_date=date(2027, 6, 30),
    )
    fields.update(overrides)
    listing = Listing(**fields)
    session.add(listing)
    session.flush()
    return listing


def _count(session, model):
    return session.exec(select(func.count()).select_from(model)).one()


# --- Database ---------------------------------------------------------------------------------


def test_db_init_creates_all_tables(db):
    assert set(inspect(db.get_engine()).get_table_names()) == EXPECTED_TABLES


def test_db_uses_test_file_with_wal_and_foreign_keys(db):
    assert db.db_path() != config.DB_PATH  # tests never touch demo/demo.db
    with db.get_engine().connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_db_init_is_idempotent_and_keeps_settings(db):
    with db.session_scope() as session:
        db.set_setting(session, SettingKey.MODEL_MODE, ModelMode.RULES)
    db.init_db()
    with db.session_scope() as session:
        assert db.get_setting(session, SettingKey.MODEL_MODE) == "rules"
        assert _count(session, Setting) == len(db.default_settings())


def test_db_reset_clears_rows_and_restores_settings(db):
    with db.session_scope() as session:
        maya = _user(session)
        _listing(session, maya)
        session.add(Event(at=config.DEMO_START, kind="test", actor_id=maya.id))
        db.set_setting(session, SettingKey.MODEL_MODE, ModelMode.RULES)
        db.set_setting(session, SettingKey.SCENARIO, "MAIN")

    db.reset_db()

    with db.session_scope() as session:
        for model in (User, Listing, Event):
            assert _count(session, model) == 0
        assert db.get_setting(session, SettingKey.MODEL_MODE) == config.DEFAULT_MODEL_MODE
        assert db.get_setting(session, SettingKey.DEMO_NOW) == config.DEMO_START.isoformat()
        assert db.get_setting(session, SettingKey.SCENARIO) is None
        assert _user(session).id == 1  # ids restart, so presets get the same ids every load


def test_db_reset_can_recreate_schema(db):
    db.reset_db(recreate_schema=True)
    assert set(inspect(db.get_engine()).get_table_names()) == EXPECTED_TABLES
    with db.session_scope() as session:
        assert _count(session, Setting) == len(db.default_settings())


def test_reserved_table_names_round_trip(db):
    """`user` and `match` are SQL keywords; the schema must still read and write them."""
    with db.session_scope() as session:
        maya = _user(session)
        leo = _user(session, "Leo", Role.SUBLETTER)
        listing = _listing(session, maya)
        session.add(Match(listing_id=listing.id, sublessor_id=maya.id, subletter_id=leo.id,
                          created_at=config.DEMO_START, updated_at=config.DEMO_START))
    with db.session_scope() as session:
        match = session.exec(select(Match)).one()
        assert (match.status, match.subletter_id) == ("matched", leo.id)


# --- Constraints that guard the state machines (section 7) ------------------------------------


def test_foreign_keys_are_enforced(db):
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            session.add(Landlord(user_id=999, company="Nobody Rentals"))


def test_unknown_listing_status_is_rejected(db):
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            _listing(session, _user(session), status="almost_live")


def test_every_listing_is_synthetic(db):
    """R-DATA-02, team decision 2026-12-02: real room facts, fictional offer, so synthetic=True."""
    with db.session_scope() as session:
        assert _listing(session, _user(session), source="scraped").synthetic is True
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            _listing(session, _user(session, name="Riley"), synthetic=False)
    assert config.SYNTHETIC_REAL_FACTS_BADGE.startswith(config.SYNTHETIC_BADGE)


def test_profile_answers_must_be_fixed_choices(db):
    with db.session_scope() as session:
        leo = _user(session, "Leo", Role.SUBLETTER)
        session.add(ProfileAnswer(user_id=leo.id, question="bedtime", answer="11_to_1"))
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            session.add(ProfileAnswer(user_id=leo.id, question="noise", answer="very_loud"))
            session.flush()


def test_swipe_happens_once_and_notes_ride_on_likes(db):
    with db.session_scope() as session:
        maya = _user(session)
        leo = _user(session, "Leo", Role.SUBLETTER)
        listing = _listing(session, maya)
        swipe = dict(from_user_id=leo.id, to_user_id=maya.id, listing_id=listing.id,
                     created_at=config.DEMO_START)
        session.add(Swipe(liked=True, note="Quiet, tidy, on co-op at a biotech.", **swipe))
    with pytest.raises(IntegrityError):  # already swiped
        with db.session_scope() as session:
            session.add(Swipe(liked=False, **swipe))
    with pytest.raises(IntegrityError):  # a pass can't carry a note
        with db.session_scope() as session:
            jordan = _user(session, "Jordan", Role.SUBLETTER)
            session.add(Swipe(**{**swipe, "from_user_id": jordan.id}, liked=False, note="hi"))


def test_cancelled_match_must_carry_a_reason(db):
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            maya = _user(session)
            leo = _user(session, "Leo", Role.SUBLETTER)
            listing = _listing(session, maya)
            session.add(Match(listing_id=listing.id, sublessor_id=maya.id, subletter_id=leo.id,
                              status="cancelled", created_at=config.DEMO_START,
                              updated_at=config.DEMO_START))


@pytest.mark.parametrize("target", ["neither", "both"])
def test_approval_targets_exactly_one_match_or_listing(db, target):
    with pytest.raises(IntegrityError):
        with db.session_scope() as session:
            maya = _user(session)
            leo = _user(session, "Leo", Role.SUBLETTER)
            listing = _listing(session, maya)
            match = Match(listing_id=listing.id, sublessor_id=maya.id, subletter_id=leo.id,
                          created_at=config.DEMO_START, updated_at=config.DEMO_START)
            session.add(match)
            session.flush()
            ids = {"listing_id": listing.id, "match_id": match.id} if target == "both" else {}
            session.add(Approval(approver_kind="landlord", approver_name="Northline Properties",
                                 requested_at=config.DEMO_START, **ids))


def test_every_model_mode_has_a_label():
    """R-ML-01: each ranking mode has the label shown on the deck."""
    assert set(config.MODEL_MODE_LABELS) == {mode.value for mode in ModelMode}


# --- Demo clock (section 8) -------------------------------------------------------------------


def test_clock_starts_at_demo_start(db):
    assert clock.now() == config.DEMO_START == datetime(2026, 12, 8, 9, 0)


def test_clock_advance_moves_time_and_logs_event(db):
    """R-LOG-01: moving the clock is a state change, so it writes an event."""
    new_time = clock.advance(hours=config.LANDLORD_TIMEOUT_HOURS)

    assert new_time == config.DEMO_START + timedelta(hours=72)
    assert clock.now() == new_time
    with db.session_scope() as session:
        (event,) = events.list_events(session)
    assert event.kind == EventKind.CLOCK_ADVANCED
    assert event.at == new_time
    assert event.payload == {"from": config.DEMO_START.isoformat(), "to": new_time.isoformat()}


def test_clock_is_shared_between_windows(db):
    """Windows are separate sessions; a jump made in one is seen by all (section 14.1)."""
    with db.session_scope() as admin_window:
        clock.advance(days=1, session=admin_window)
    with db.session_scope() as subletter_window:
        assert clock.now(subletter_window) == config.DEMO_START + timedelta(days=1)


@pytest.mark.parametrize("move", [{"hours": -1}, {}, {"days": 1, "hours": -24}])
def test_clock_only_moves_forward(db, move):
    with pytest.raises(ValueError, match="only moves forward"):
        clock.advance(**move)
    assert clock.now() == config.DEMO_START
    with db.session_scope() as session:
        assert events.list_events(session) == []


def test_clock_set_now_and_reset_jump_and_log(db):
    move_in = datetime(2027, 1, 3, 10, 0)
    assert clock.set_now(move_in) == clock.now() == move_in
    assert clock.reset() == clock.now() == config.DEMO_START
    with db.session_scope() as session:
        kinds = [e.kind for e in events.list_events(session)]
    assert kinds == [EventKind.CLOCK_SET, EventKind.CLOCK_SET]


def test_clock_rejects_timezone_aware_times(db):
    with pytest.raises(ValueError, match="naive"):
        clock.set_now(datetime(2027, 1, 3, 10, 0, tzinfo=timezone.utc))


def test_clock_change_rolls_back_with_its_transaction(db):
    with pytest.raises(RuntimeError):
        with db.session_scope() as session:
            clock.advance(days=1, session=session)
            raise RuntimeError("the action failed after moving the clock")
    assert clock.now() == config.DEMO_START
    with db.session_scope() as session:
        assert events.list_events(session) == []


# --- Event log (R-LOG-01) ---------------------------------------------------------------------


def test_log_event_uses_demo_clock_and_stores_json(db):
    clock.advance(days=1)
    with db.session_scope() as session:
        maya = _user(session)
        event = events.log_event(session, "listing_submitted", actor_id=maya.id,
                                 ref_table="listing", ref_id=7,
                                 payload={"start": date(2027, 1, 2), "reasons": ("a", "b")})
    with db.session_scope() as session:
        stored = session.get(Event, event.id)
    assert stored.at == config.DEMO_START + timedelta(days=1)
    assert stored.payload == {"start": "2027-01-02", "reasons": ["a", "b"]}
    assert (stored.ref_table, stored.ref_id, stored.actor_id) == ("listing", 7, maya.id)


def test_log_event_commits_only_with_its_change(db):
    with pytest.raises(RuntimeError):
        with db.session_scope() as session:
            _user(session)
            events.log_event(session, "user_signed_up")
            raise RuntimeError("the sign-up failed")
    with db.session_scope() as session:
        assert _count(session, User) == 0
        assert events.list_events(session) == []


@pytest.mark.parametrize(
    "kwargs, message",
    [({"kind": " "}, "needs a kind"),
     ({"kind": "x", "ref_table": "listings"}, "Unknown table"),
     ({"kind": "x", "ref_id": 3}, "name its table")],
)
def test_log_event_rejects_bad_references(db, kwargs, message):
    with db.session_scope() as session:
        with pytest.raises(ValueError, match=message):
            events.log_event(session, **kwargs)


def test_list_events_filters_by_kind_time_and_reference(db):
    with db.session_scope() as session:
        events.log_event(session, "listing_submitted", ref_table="listing", ref_id=1)
        clock.advance(hours=48, session=session)
        events.log_event(session, "landlord_reminded", ref_table="listing", ref_id=1)
        events.log_event(session, "landlord_reminded", ref_table="listing", ref_id=2)
    later = config.DEMO_START + timedelta(hours=48)
    with db.session_scope() as session:
        assert len(events.list_events(session, kind="landlord_reminded")) == 2
        assert [e.ref_id for e in events.list_events(session, since=later, kind="landlord_reminded",
                                                     ref_table="listing", ref_id=2)] == [2]
        assert len(events.list_events(session, since=later)) == 3  # 2 reminders + the clock move


# --- Section 8: only clock.py may read the computer's clock -----------------------------------

WALL_CLOCK_CALL = re.compile(r"\b(?:datetime|date)\s*\.\s*(?:now|utcnow|today)\s*\(|\btime\s*\.\s*time\s*\(")


def test_no_wall_clock_reads_outside_clock():
    skip_dirs = {".venv", "__pycache__", ".pytest_cache", "data_frozen"}
    offenders = []
    for root, dirs, files in os.walk(config.DEMO_DIR):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for name in files:
            path = Path(root) / name
            if path.suffix != ".py" or path == config.DEMO_DIR / "core" / "clock.py":
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if WALL_CLOCK_CALL.search(line):
                    offenders.append(f"{path.relative_to(config.DEMO_DIR)}:{number}")
    assert offenders == []
