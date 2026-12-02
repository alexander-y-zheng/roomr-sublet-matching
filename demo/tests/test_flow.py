"""Flow tests.

Step 1 covers the infrastructure every flow relies on: the database (create, reset, WAL,
constraints that guard the state machines in section 7), the demo clock and the event log.
Flow tests for the state transitions themselves (TC-FLOW-01, RT-*) arrive in step 5.
"""

from datetime import date

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import func, select

from core import config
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
