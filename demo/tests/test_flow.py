"""Flow tests.

Step 1 covers the infrastructure every flow relies on: the database (create, reset, WAL,
constraints that guard the state machines in section 7), the demo clock and the event log.
Step 5 adds the state transitions through core/services.py (TC-FLOW-01, RT-TRUST, RT-ROOM,
RT-HOLD, RT-MATCH), on hand-made worlds from tests/factories.py.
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
    "ownership_document",  # R-TRUST-04 (S2)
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
        assert _count(session, Setting) == len(db.default_settings()) + 1  # + the reset generation
        assert db.get_setting(session, SettingKey.RESET_GENERATION)


def test_db_reset_changes_the_reset_generation(db):
    """Ids restart after a reset, so caches keyed on counts and ids (matching's CF state) also
    key on the reset generation, which must change on every reset (PR #5 review)."""
    seen = set()
    for _ in range(3):
        db.reset_db()
        with db.session_scope() as session:
            seen.add(db.get_setting(session, SettingKey.RESET_GENERATION))
    assert len(seen) == 3 and None not in seen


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


# --- Step 5: state transitions through core/services.py (sections 7, 9, 10) ------------------

from core import matching, services  # noqa: E402
from core.models import (  # noqa: E402
    Agreement,
    ApprovalDecision,
    ApproverKind,
    ListingStatus,
    MatchStatus,
    Message,
    Payment,
    Request,
    StaffItem,
    VerificationStatus,
)
from factories import (  # noqa: E402
    JORDAN_ANSWERS,
    LIVELY_HOUSEHOLD,
    make_live_listing,
    make_sublessor,
    make_subletter,
    ok,
    submit_listing,
)


def _events(kind=None, ref_table=None, ref_id=None):
    with db_session() as s:
        return events.list_events(s, kind=kind, ref_table=ref_table, ref_id=ref_id)


def db_session():
    from core import db as db_module

    return db_module.session_scope()


def _get(model, key):
    with db_session() as s:
        return s.get(model, key)


def _in_any_deck(listing_id: int, *subletters: int) -> bool:
    return any(listing_id in [c.listing_id for c in matching.subletter_deck(u).cards] for u in subletters)


def _matched(world, subletter=None, listing=None) -> int:
    """Mutual like between a subletter and a listing; returns the match id."""
    subletter = subletter or world.leo
    listing = listing or world.maya_listing
    with db_session() as s:
        sublessor = s.get(Listing, listing).sublessor_id
    ok(services.swipe_subletter(sublessor, listing, subletter, liked=True))
    r = ok(services.swipe_listing(subletter, listing, liked=True))
    assert r.data["matched"]
    return r.data["match_id"]


def _approvals(match_id, kind):
    with db_session() as s:
        return list(s.exec(select(Approval).where(Approval.match_id == match_id, Approval.approver_kind == kind.value)))


def _to_landlord(world, match_id) -> int:
    """Propose and have both roommates approve; returns the landlord approval id."""
    ok(services.propose_sublet(match_id, world.maya))
    for a in _approvals(match_id, ApproverKind.ROOMMATE):
        ok(services.roommate_decide(a.id, approve=True))
    (landlord_approval,) = _approvals(match_id, ApproverKind.LANDLORD)
    return landlord_approval.id


def test_TC_FLOW_01_happy_path(world):
    """MAIN flow (M1) end to end through services: landlord approval -> deck -> mutual like ->
    chat -> roommates -> landlord approves Leo -> sign -> pay -> move-in -> move-out -> outcomes."""
    deck = matching.subletter_deck(world.leo)
    assert deck.cards[0].listing_id == world.maya_listing and deck.top_pick_id == world.maya_listing
    match_id = _matched(world)
    ok(services.send_message(match_id, world.leo, "Hi! Is the room still free in January?"))
    ok(services.send_message(match_id, world.maya, "Yes, it is."))
    approval = _to_landlord(world, match_id)
    assert _get(Match, match_id).status == MatchStatus.LANDLORD_PENDING
    ok(services.landlord_decide_match(approval, world.northline[0], approve=True))
    assert _get(Listing, world.maya_listing).status == ListingStatus.ON_HOLD
    agreement = _get(Agreement, match_id)
    assert agreement.rent == 1150 and agreement.deposit == 1150 * config.DEPOSIT_MONTHS
    assert agreement.fee == config.FEE_USD and "(fictional)" in agreement.address
    ok(services.sign_agreement(match_id, world.maya))
    ok(services.sign_agreement(match_id, world.leo))
    ok(services.pay(match_id, world.leo))
    with db_session() as s:
        held = {p.kind: p.status for p in s.exec(select(Payment).where(Payment.match_id == match_id))}
    assert held == {"first_month": "held", "deposit": "held"}
    ok(services.set_clock(datetime(2027, 1, 3, 9, 0)))
    ok(services.confirm_move_in(match_id, world.leo))
    assert _get(Listing, world.maya_listing).status == ListingStatus.FILLED
    ok(services.set_clock(datetime(2027, 6, 30, 12, 0)))
    ok(services.room_checked(match_id, world.maya))
    ok(services.record_outcome(match_id, world.leo, worked_out=True))
    ok(services.record_outcome(match_id, world.maya, worked_out=True))
    assert _get(Match, match_id).status == MatchStatus.COMPLETED
    with db_session() as s:
        final = {p.kind: p.status for p in s.exec(select(Payment).where(Payment.match_id == match_id))}
    assert final == {"first_month": "released_to_sublessor", "deposit": "returned_to_subletter", "fee": "charged"}

    kinds = [e.kind for e in _events()]
    expected = [
        "listing_created", "listing_submitted", "listing_approved", "swipe_liked", "swipe_liked", "match_created",
        "message_sent", "message_sent", "sublet_proposed", "roommate_approved", "roommate_approved",
        "roommates_approved", "landlord_approval_requested", "landlord_approved_subletter", "listing_on_hold",
        "agreement_created", "agreement_signed_by", "agreement_signed_by", "agreement_signed", "payment_held",
        "moved_in", "payment_released", "fee_charged", "listing_filled", "room_checked", "deposit_returned",
        "match_completed", "outcome_recorded", "outcome_recorded",
    ]
    it = iter(kinds)
    assert all(k in it for k in expected), kinds  # in this order (other events may sit between)
    assert "action_refused" not in kinds


def test_RT_TRUST_01_student_check_services(db):
    """R-TRUST-02 through services: a non-school email fails with "2 tries left", the third failure
    locks the account, and a locked account can't swipe or verify. Spec RT-TRUST-01."""
    uid = ok(services.sign_up("subletter", "Alex", "alex@example.com")).data["user_id"]
    first = services.verify_school_email(uid)
    assert not first.ok and "2 tries left" in first.next_step and first.data["simulated"]
    assert _get(User, uid).verification_status == VerificationStatus.FAILED
    assert "1 try left" in services.verify_school_email(uid, "alex@gmail.com").next_step
    third = services.verify_school_email(uid, "alex@example.org")
    assert not third.ok and "locked" in third.message
    assert _get(User, uid).verification_status == VerificationStatus.LOCKED and _get(User, uid).verify_tries == 3
    again = services.verify_school_email(uid, "alex.demo@bu.edu")
    assert not again.ok and again.next_step  # still locked, with a next step (R-UX-01)
    assert [e.kind for e in _events(ref_table="user", ref_id=uid)][-2:] == ["verification_failed", "account_locked"]

    passing = ok(services.sign_up("subletter", "Robin", "robin@example.com")).data["user_id"]
    assert not services.verify_school_email(passing).ok
    assert services.verify_school_email(passing, "robin.demo@bu.edu").ok  # L2: retry with the school email


def test_force_fail_switch_fails_a_school_email(db):
    ok(services.set_force_fail(True))
    uid = ok(services.sign_up("subletter", "Casey", "casey.demo@bu.edu")).data["user_id"]
    assert not services.verify_school_email(uid).ok
    ok(services.set_force_fail(False))
    assert services.verify_school_email(uid).ok


def test_unverified_people_cannot_list_or_swipe(world):
    """R-TRUST-02: listing, swiping and liking need a verified school email."""
    sam = ok(services.sign_up("sublessor", "Sam", "sam@example.com")).data["user_id"]
    r = submit_listing(sam, world.northline[1])
    assert not r.ok and r.next_step
    taylor = make_subletter("Taylor", verify=False)
    r = services.swipe_listing(taylor, world.maya_listing, liked=True)
    assert not r.ok and ".edu" in r.next_step
    assert matching.subletter_deck(taylor).empty_message.startswith("Verify your school email")


def test_RT_TRUST_02_unverified_landlord(world):
    """R-TRUST-01: a listing under an unverified landlord is blocked with a reason (F6)."""
    chris = make_sublessor("Chris", "chris.demo@bc.edu")
    r = submit_listing(chris, world.quick_keys[1], place="Allston", rent=1100)
    assert not r.ok and r.message == "Can't go live: landlord account not verified." and r.next_step
    assert _get(Listing, r.data["listing_id"]).status == ListingStatus.BLOCKED
    assert not _in_any_deck(r.data["listing_id"], world.leo, world.jordan)
    with db_session() as s:
        (note,) = events.notifications_for(s, chris)
    assert "not verified" in events.notification_text(note, chris)


def test_RT_TRUST_03_landlord_reject(world):
    """A rejected listing (with its reason) is in no deck, and the sublessor sees why (F2, L1)."""
    sam = make_sublessor("Sam")
    r = ok(submit_listing(sam, world.northline[1], place="Fenway", rent=1200))
    reason = config.LANDLORD_REJECT_REASONS[0]
    assert not services.landlord_decide_listing(r.data["approval_id"], world.northline[0], approve=False).ok  # needs a reason
    ok(services.landlord_decide_listing(r.data["approval_id"], world.northline[0], approve=False, reason=reason))
    assert _get(Listing, r.data["listing_id"]).status == ListingStatus.REJECTED
    assert not _in_any_deck(r.data["listing_id"], world.leo, world.jordan)
    with db_session() as s:
        texts = [events.notification_text(e, sam) for e in events.notifications_for(s, sam)]
    assert any(reason in t for t in texts)


def test_listing_approval_needs_the_right_verified_landlord(world):
    r = ok(submit_listing(make_sublessor("Sam"), world.northline[1], place="Fenway"))
    assert not services.landlord_decide_listing(r.data["approval_id"], world.quick_keys[0], approve=True).ok
    assert _get(Listing, r.data["listing_id"]).status == ListingStatus.PENDING_LANDLORD


def test_RT_TRUST_04_timeout(world):
    """R-TRUST-03 on the demo clock (F3): one +72 h jump logs the reminder at +48 h and the expiry
    at +72 h; the match is cancelled (landlord_timeout), the room reopens, both sides are told."""
    match_id = _matched(world)
    approval_id = _to_landlord(world, match_id)
    requested = _get(Approval, approval_id).requested_at
    pending_listing = ok(submit_listing(make_sublessor("Sam"), world.northline[1], place="Fenway")).data["listing_id"]

    ok(services.advance_clock(hours=47))
    assert _get(Approval, approval_id).reminded_at is None
    ok(services.advance_clock(hours=25))  # 72 h after the request
    (reminder,) = [e for e in _events("landlord_reminder_sent") if e.ref_id == approval_id]
    assert reminder.at == requested + timedelta(hours=config.LANDLORD_REMINDER_HOURS)
    assert _get(Approval, approval_id).decision == ApprovalDecision.EXPIRED
    match = _get(Match, match_id)
    assert match.status == MatchStatus.CANCELLED and match.cancel_reason == "landlord_timeout"
    (cancelled,) = _events("match_cancelled", ref_table="match", ref_id=match_id)
    assert cancelled.at == requested + timedelta(hours=config.LANDLORD_TIMEOUT_HOURS)
    assert _get(Listing, world.maya_listing).status == ListingStatus.LIVE
    assert "available again" in events.notification_text(cancelled, world.leo)
    assert "72 hours" in events.notification_text(cancelled, world.maya)
    assert _in_any_deck(world.maya_listing, world.jordan)  # live for others again

    # The same timings apply to listing approval: landlord_no_response, then Resend.
    assert _get(Listing, pending_listing).status == ListingStatus.LANDLORD_NO_RESPONSE
    sam = _get(Listing, pending_listing).sublessor_id
    resent = ok(services.resend_listing_approval(pending_listing, sam))
    assert _get(Listing, pending_listing).status == ListingStatus.PENDING_LANDLORD and resent.data["approval_id"]
    assert services.process_due().data == {"reminded": 0, "expired": 0}  # idempotent


def test_RT_ROOM_01_roommate_reject(world):
    """R-ROOM-01 (F7): one roommate's rejection cancels the match; the room stays live for others
    and Leo can keep swiping."""
    match_id = _matched(world)
    ok(services.propose_sublet(match_id, world.maya))
    first, second = _approvals(match_id, ApproverKind.ROOMMATE)
    ok(services.roommate_decide(first.id, approve=True))
    ok(services.roommate_decide(second.id, approve=False, reason="Schedules don't fit"))
    match = _get(Match, match_id)
    assert match.status == MatchStatus.CANCELLED and match.cancel_reason == "roommate_rejected"
    assert _approvals(match_id, ApproverKind.LANDLORD) == []  # never reached the landlord
    assert _get(Listing, world.maya_listing).status == ListingStatus.LIVE
    assert _in_any_deck(world.maya_listing, world.jordan)
    assert matching.subletter_deck(world.leo).empty_message in (None, "No rooms match yet.")
    assert not services.send_message(match_id, world.leo, "Hello?").ok  # chat closed


def test_RT_HOLD_01_double_booking(world):
    """R-HOLD-01 (F8): proposing on a held room is refused ("This room is on hold"), and Leo can't
    sign a second sublet ("You already have an active sublet")."""
    jordan_match = _matched(world, subletter=world.jordan)
    leo_match = _matched(world)
    sam = make_sublessor("Sam")  # Leo's second match, made before Maya's deal is approved
    second_listing = make_live_listing(sam, world.northline, place="Fenway", rent=1200, household=LIVELY_HOUSEHOLD)
    second = _matched(world, listing=second_listing)
    ok(services.landlord_decide_match(_to_landlord(world, leo_match), world.northline[0], approve=True))
    assert _get(Listing, world.maya_listing).status == ListingStatus.ON_HOLD
    refused = services.propose_sublet(jordan_match, world.maya)
    assert not refused.ok and refused.message == "This room is on hold for another subletter." and refused.next_step
    ok(services.sign_agreement(leo_match, world.leo))

    # The signing guard is defense in depth: no service reaches a second agreement, because landlord
    # approval already refuses a busy subletter (step 6 decision 1), so the deal is staged here.
    with db_session() as s:
        match = s.get(Match, second)
        match.status = MatchStatus.LANDLORD_APPROVED.value
        s.add(Agreement(match_id=second, rent=1200, deposit=1200, fee=config.FEE_USD, start_date=date(2027, 1, 3),
                        end_date=date(2027, 6, 30), address=services.fictional_address(second, "Fenway", "02215")))
    refused = services.sign_agreement(second, world.leo)
    assert not refused.ok and refused.message == "You already have an active sublet." and refused.next_step
    assert _get(Agreement, second).signed_by_subletter_at is None
    assert [e for e in _events("action_refused") if e.payload["action"] == "sign_agreement"]


def test_landlord_cannot_approve_a_busy_subletter(world):
    """R-HOLD-01 at landlord approval: a subletter with a deal at landlord approval or later can't
    get a second one approved."""
    leo_match = _matched(world)
    ok(services.landlord_decide_match(_to_landlord(world, leo_match), world.northline[0], approve=True))
    assert matching.subletter_deck(world.leo).cards == ()  # off the market (section 11.1)
    sam = make_sublessor("Sam")
    other = make_live_listing(sam, world.northline, place="Fenway", rent=1200)
    with db_session() as s:  # a match that predates Leo's approval
        now = clock.now(s)
        m = Match(listing_id=other, sublessor_id=sam, subletter_id=world.leo, status=MatchStatus.LANDLORD_PENDING.value,
                  created_at=now, updated_at=now)
        s.add(m)
        s.flush()
        a = Approval(match_id=m.id, approver_kind="landlord", approver_name="Northline Properties", requested_at=now)
        s.add(a)
        s.flush()
        approval_id = a.id
    r = services.landlord_decide_match(approval_id, world.northline[0], approve=True)
    assert not r.ok and r.message == "This subletter already has an active sublet."


def test_RT_MATCH_01_one_sided(world):
    """R-MATCH-01 (F9): a one-sided like makes no match and no chat; a pass is never shown to the liker."""
    r = ok(services.swipe_listing(world.jordan, world.maya_listing, liked=True))
    assert r.data["matched"] is False and r.message == "Liked."
    assert [c.user_id for c in matching.likes_you_listing(world.maya_listing)] == [world.jordan]
    ok(services.swipe_subletter(world.maya, world.maya_listing, world.jordan, liked=False))
    with db_session() as s:
        assert s.exec(select(Match)).all() == []
        assert events.notifications_for(s, world.jordan) == []  # Jordan sees nothing
    assert matching.likes_you_listing(world.maya_listing) == []
    assert matching.likes_you_subletter(world.jordan) == []
    # The household liked Leo first: Leo sees it in Likes you; no match until Leo likes back.
    ok(services.swipe_subletter(world.maya, world.maya_listing, world.leo, liked=True))
    assert [c.listing_id for c in matching.likes_you_subletter(world.leo)] == [world.maya_listing]
    with db_session() as s:
        assert s.exec(select(Match)).all() == []
    r = ok(services.swipe_listing(world.leo, world.maya_listing, liked=True))
    assert r.data["matched"] and r.message == "It's a match!"
    with db_session() as s:
        notes = events.notifications_for(s, world.maya)
    assert any(events.notification_text(e, world.maya) == "It's a match! Chat is open." for e in notes)


def test_swipe_refusals_explain_themselves(world):
    """R-UX-01: a second swipe, a note on a pass and a note over 140 characters are refused with a
    next step; an ineligible room is refused with the reason."""
    ok(services.swipe_listing(world.leo, world.maya_listing, liked=False, pass_reason="too_far"))
    for r in (services.swipe_listing(world.leo, world.maya_listing, liked=True),
              services.swipe_listing(world.jordan, world.maya_listing, liked=False, note="hi"),
              services.swipe_listing(world.jordan, world.maya_listing, liked=True, note="x" * 141),
              services.swipe_listing(world.jordan, world.maya_listing, liked=True, target_detail="Pool")):
        assert not r.ok and r.message and r.next_step
    expensive = make_live_listing(make_sublessor("Sam"), world.northline, place="Back Bay", rent=1900)
    r = services.swipe_listing(world.leo, expensive, liked=True)
    assert not r.ok and r.message == "This room is over the budget."


def test_withdraw_releases_a_held_room(world):
    match_id = _matched(world)
    ok(services.landlord_decide_match(_to_landlord(world, match_id), world.northline[0], approve=True))
    ok(services.withdraw(match_id, world.leo))
    assert _get(Listing, world.maya_listing).status == ListingStatus.LIVE
    assert _get(Match, match_id).cancel_reason == "withdrawn"


def test_simulate_landlord_follows_demo_response(world):
    """Section 10 / step 5 decision 5: demo_response is applied only through simulate_landlord."""
    from core.models import LandlordResponse
    from factories import make_landlord

    silent = make_landlord("Sol", "Silent Rentals", response=LandlordResponse.NONE)
    r = ok(submit_listing(make_sublessor("Sam"), silent[1], place="Fenway"))
    pending = services.simulate_landlord(r.data["approval_id"])
    assert not pending.ok and "Waiting" in pending.message
    assert _get(Listing, r.data["listing_id"]).status == ListingStatus.PENDING_LANDLORD
    r2 = ok(submit_listing(make_sublessor("Ana"), world.northline[1], place="Allston"))
    ok(services.simulate_landlord(r2.data["approval_id"]))
    assert _get(Listing, r2.data["listing_id"]).status == ListingStatus.LIVE


def test_every_state_change_writes_an_event(world):
    """R-LOG-01: every match and listing in the happy path has events for each of its statuses."""
    match_id = _matched(world)
    ok(services.landlord_decide_match(_to_landlord(world, match_id), world.northline[0], approve=True))
    kinds = {e.kind for e in _events(ref_table="match", ref_id=match_id)}
    assert {"match_created", "sublet_proposed", "roommates_approved", "landlord_approval_requested",
            "landlord_approved_subletter", "agreement_created"} <= kinds
    assert {e.kind for e in _events(ref_table="listing", ref_id=world.maya_listing)} >= {
        "listing_created", "listing_submitted", "listing_approved", "listing_on_hold"}


def test_audience_profile_accepts_only_form_values(db):
    """L3 / section 14.3: the service refuses anything the live form doesn't offer, including a
    step-free need (decision B), and stores the profile with is_audience=True and synthetic=True."""
    good = dict(period_key="summer_2027", budget=1450, work_area="seaport", answers=JORDAN_ANSWERS)
    for bad in (dict(good, budget=1475), dict(good, budget=2250), dict(good, period_key="winter"),
                dict(good, work_area="paris"), dict(good, answers={**JORDAN_ANSWERS, "noise": "loud"}),
                dict(good, needs_furnished="maybe")):
        assert not services.create_audience_profile("Avery", "audience.demo@bu.edu", **bad).ok
    assert not services.create_audience_profile("Bob", "audience.demo@bu.edu", **good).ok  # not on the name list
    r = services.create_audience_profile("Avery", "avery@example.com", **good)
    assert not r.ok and "2 tries left" in r.next_step  # L2: profile kept, check failed
    assert ok(services.verify_school_email(r.data["user_id"], config.AUDIENCE_DEFAULT_EMAIL))
    user = _get(User, r.data["user_id"])
    assert user.is_audience and user.synthetic and user.school == "Boston University"
    with db_session() as s:
        assert db_module_get(s, "audience_user_id") == str(user.id)
        (request,) = s.exec(select(Request).where(Request.subletter_id == user.id)).all()
    assert (request.start_date, request.end_date) == (date(2027, 5, 10), date(2027, 8, 20))
    assert request.needs_step_free is False


def db_module_get(session, key):
    from core import db as db_module

    return db_module.get_setting(session, key)


def test_message_flag_warns_the_recipient(world):
    """Section 13.2: a flagged message is still delivered, with the warning, and opens a staff item."""
    match_id = _matched(world)
    r = ok(services.send_message(match_id, world.maya, "Zelle me the deposit to hold it"))
    assert r.data["flagged"]
    msg = _get(Message, r.data["message_id"])
    assert msg.flagged and "outside the platform" in msg.flag_reason
    with db_session() as s:
        warnings = [e for e in events.notifications_for(s, world.leo)
                    if events.notification_text(e, world.leo) == config.OFF_PLATFORM_WARNING]
        items = s.exec(select(StaffItem).where(StaffItem.kind == "message_flag")).all()
    assert warnings and [i.ref_id for i in items] == [msg.id]


# --- PR #5 review fixes ------------------------------------------------------------------------


def _paid(world) -> int:
    """Leo and Maya at `paid`: first month and deposit held."""
    match_id = _matched(world)
    ok(services.landlord_decide_match(_to_landlord(world, match_id), world.northline[0], approve=True))
    ok(services.sign_agreement(match_id, world.maya))
    ok(services.sign_agreement(match_id, world.leo))
    ok(services.pay(match_id, world.leo))
    return match_id


def test_cancelling_a_paid_deal_returns_the_held_money(world):
    """R-PAY-01: confirming fraud on a paid deal's chat message cancels it and returns the first
    month and deposit to the subletter, with an event and a notice (nothing is stranded)."""
    from core.models import StaffItem

    match_id = _paid(world)
    flagged = ok(services.send_message(match_id, world.maya, "Actually, Zelle me the deposit instead"))
    with db_session() as s:
        item = s.exec(select(StaffItem).where(StaffItem.ref_id == flagged.data["message_id"])).one()
    ok(services.confirm_fraud(item.id))
    assert _get(Match, match_id).status == MatchStatus.CANCELLED
    with db_session() as s:
        payments = {p.kind: p.status for p in s.exec(select(Payment).where(Payment.match_id == match_id))}
        notices = [events.notification_text(e, world.leo) for e in events.notifications_for(s, world.leo)]
    assert payments == {"first_month": "returned_to_subletter", "deposit": "returned_to_subletter"}
    (refund,) = _events(EventKind.PAYMENTS_REFUNDED)
    assert refund.payload["amount"] == 1150 + 1150 * config.DEPOSIT_MONTHS
    assert any("returned to you" in n for n in notices)
    # Maya (the sublessor) sent it, so the listing is removed, never back to live (Part 0 B).
    assert _get(Listing, world.maya_listing).status == ListingStatus.REMOVED


def test_a_flagged_sublessor_note_cancels_only_that_pair(world):
    """R-FLAG-01: Maya's flagged like note to Jordan, confirmed as fraud, cancels her match with
    Jordan only, not her match with Leo on the same listing."""
    from core.models import StaffItem

    leo_match = _matched(world)
    ok(services.swipe_listing(world.jordan, world.maya_listing, liked=True))
    flagged = ok(services.swipe_subletter(world.maya, world.maya_listing, world.jordan, liked=True,
                                          note="Venmo me the deposit to hold it"))
    jordan_match = flagged.data["match_id"]
    with db_session() as s:
        item = s.exec(select(StaffItem).where(StaffItem.kind == "note_flag")).one()
    cancelled = ok(services.confirm_fraud(item.id)).data["cancelled_matches"]
    assert cancelled == [jordan_match]
    assert _get(Match, jordan_match).status == MatchStatus.CANCELLED
    assert _get(Match, leo_match).status == MatchStatus.MATCHED


def test_landlord_approval_refuses_dates_the_subletter_no_longer_wants(world):
    """A subletter who changes their request to dates this room doesn't cover is refused at
    landlord approval before anything changes, instead of signing for the old dates."""
    match_id = _matched(world)
    approval = _to_landlord(world, match_id)
    fall = config.CO_OP_PERIODS[2]
    ok(services.create_request(world.leo, start_date=fall.start, end_date=fall.end, budget=1300,
                               work_area="kendall_square"))
    refused = services.landlord_decide_match(approval, world.northline[0], approve=True)
    assert not refused.ok and "no longer fit" in refused.message and refused.next_step
    assert _get(Match, match_id).status == MatchStatus.LANDLORD_PENDING
    assert _get(Approval, approval).decision == "pending"
    assert _get(Listing, world.maya_listing).status == ListingStatus.LIVE
    assert _get(Agreement, match_id) is None


def test_second_signing_is_refused_while_the_first_deal_is_unsigned(world):
    """R-HOLD-01 (F8): once Leo's first deal is landlord-approved, he can't sign a second one, even
    before signing the first."""
    leo_match = _matched(world)
    sam = make_sublessor("Sam")
    second_listing = make_live_listing(sam, world.northline, place="Fenway", rent=1200, household=LIVELY_HOUSEHOLD)
    second = _matched(world, listing=second_listing)
    ok(services.landlord_decide_match(_to_landlord(world, leo_match), world.northline[0], approve=True))
    with db_session() as s:  # the second deal at signing: unreachable through services (step 6 decision 1)
        match = s.get(Match, second)
        match.status = MatchStatus.LANDLORD_APPROVED.value
        s.add(Agreement(match_id=second, rent=1200, deposit=1200, fee=config.FEE_USD, start_date=date(2027, 1, 3),
                        end_date=date(2027, 6, 30), address=services.fictional_address(second, "Fenway", "02215")))
    assert _get(Agreement, leo_match).signed_by_subletter_at is None
    refused = services.sign_agreement(second, world.leo)
    assert not refused.ok and refused.message == "You already have an active sublet."


def test_a_refusal_for_an_unknown_persona_is_still_returned(world):
    """R-UX-01: a stale persona id gets the explanation, not a foreign-key error; the refusal is
    logged without an actor."""
    match_id = _matched(world)
    for result in (services.send_message(match_id, 999_999, "hello"), services.sign_agreement(match_id, 999_999)):
        assert not result.ok and result.message and result.next_step
    refused = [e for e in _events("action_refused") if e.payload.get("unknown_actor_id") == 999_999]
    assert len(refused) == 2 and all(e.actor_id is None for e in refused)


def test_write_sessions_run_one_at_a_time(db):
    """Services take SQLite's write lock first (session_scope(write=True)), so two windows can't
    both pass a guard and both commit: the second waits for the first, then sees its result."""
    import threading
    import time as _time

    order = []
    first_holds = threading.Event()

    def first():
        with db.session_scope(write=True) as s:
            first_holds.set()
            _time.sleep(0.3)
            db.set_setting(s, SettingKey.SCENARIO, "first")
            order.append("first committed")

    def second():
        first_holds.wait()
        with db.session_scope(write=True) as s:
            order.append(f"second sees {db.get_setting(s, SettingKey.SCENARIO)}")

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert order == ["first committed", "second sees first"]


@pytest.mark.parametrize("room_type, beds, roommates, expected", [
    ("private_room", 3, 2, "Private room in a 3-bedroom apartment in Fenway. 2 roommates staying."),
    ("shared_room", None, 1, "Shared room in a shared apartment in Fenway. 1 roommate staying."),
    ("entire_unit", 2, 0, "Entire 2-bedroom apartment in Fenway."),
    ("entire_unit", None, 0, "Entire apartment in Fenway."),
])
def test_generated_description_follows_the_room_type(room_type, beds, roommates, expected):
    """R-ML-02 / R-DATA-01: the template description never claims a different room type."""
    assert services.describe_listing("Fenway", beds, roommates, [], room_type) == expected


# --- Part 0 B and C (step 5 follow-up) -----------------------------------------------------------


def test_fraud_on_a_sublessor_message_removes_the_listing(world):
    """Part 0 B / R-FLAG-01: confirming fraud on a flagged chat message the sublessor sent removes
    the listing (events logged), cancels every open match on it with `fraud` and returns held money.
    It is in no deck afterwards, and Jordan's match on the same room is cancelled too."""
    from core.models import StaffItem

    match_id = _paid(world)
    with db_session() as s:
        now = clock.now(s)
        other = Match(listing_id=world.maya_listing, sublessor_id=world.maya, subletter_id=world.jordan,
                      status=MatchStatus.MATCHED.value, created_at=now, updated_at=now)
        s.add(other)
        s.flush()
        other_id = other.id
    sent = ok(services.send_message(match_id, world.maya, "Send the deposit by Zelle and I'll refund the platform one"))
    with db_session() as s:
        item = s.exec(select(StaffItem).where(StaffItem.ref_id == sent.data["message_id"])).one()
    cancelled = ok(services.confirm_fraud(item.id)).data["cancelled_matches"]
    assert sorted(cancelled) == sorted([match_id, other_id])
    assert _get(Listing, world.maya_listing).status == ListingStatus.REMOVED
    assert {_get(Match, m).cancel_reason for m in cancelled} == {"fraud"}
    assert [e.ref_id for e in _events(EventKind.LISTING_REMOVED)] == [world.maya_listing]
    assert len(_events(EventKind.PAYMENTS_REFUNDED)) == 1
    assert not _events(EventKind.LISTING_RELEASED)  # never back to live
    assert not _in_any_deck(world.maya_listing, world.leo, world.jordan)


def test_fraud_on_a_subletter_message_cancels_only_that_match(world):
    """Part 0 B: a flagged message from the subletter cancels only that match; the listing stays live."""
    from core.models import StaffItem

    match_id = _matched(world)
    sent = ok(services.send_message(match_id, world.leo, "Can I just Venmo you the deposit?"))
    with db_session() as s:
        item = s.exec(select(StaffItem).where(StaffItem.ref_id == sent.data["message_id"])).one()
    assert ok(services.confirm_fraud(item.id)).data["cancelled_matches"] == [match_id]
    assert _get(Listing, world.maya_listing).status == ListingStatus.LIVE
    assert not _events(EventKind.LISTING_REMOVED)
    assert _in_any_deck(world.maya_listing, world.jordan)


def test_paying_twice_is_refused_as_already_paid(world):
    """Part 0 C: pay() on a paid deal says it is already paid (no next step) and adds no payment."""
    match_id = _paid(world)
    refused = services.pay(match_id, world.leo)
    assert not refused.ok
    assert refused.message == "Already paid: the first month and deposit are held until move-in."
    assert refused.next_step == ""
    with db_session() as s:
        assert len(list(s.exec(select(Payment).where(Payment.match_id == match_id)))) == 2



def test_a_cast_persona_signs_up_once(db):
    """A double click on Sign up (React S1 review round 2): the second sign-up of the same persona
    is refused with a next step and logged; users without a persona key are unaffected."""
    first = services.sign_up("subletter", "Leo", "leo.demo@drexel.edu", persona_key="leo")
    assert first.ok
    again = services.sign_up("subletter", "Leo", "leo.demo@drexel.edu", persona_key="leo")
    assert not again.ok and again.message == "Leo has already signed up." and again.next_step
    assert services.sign_up("subletter", "Sam", "sam@bu.edu").ok
    assert services.sign_up("subletter", "Sam", "sam@bu.edu").ok
