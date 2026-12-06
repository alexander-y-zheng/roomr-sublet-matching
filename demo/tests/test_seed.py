"""Seed tests (step 6): the background population, the cast, every scenario preset (section 15.4)
and the reset command.

Each preset is loaded twice in a fresh database: the two loads must give identical tables (the
`reset_generation` setting differs by design), the second (warm) load must take under
SCENARIO_LOAD_MAX_SECONDS, and one check per preset follows its section 16 line.
"""

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlmodel import SQLModel, select

from core import clock, config, events, matching, queries, services
from core import db as db_module
from core.events import EventKind
from core.models import (
    Agreement,
    Approval,
    ApprovalDecision,
    ApproverKind,
    Event,
    Landlord,
    Listing,
    ListingSource,
    ListingStatus,
    Match,
    MatchStatus,
    Message,
    Payment,
    Role,
    SettingKey,
    StaffItem,
    StaffItemStatus,
    Swipe,
    User,
    VerificationStatus,
    suggested_persona_key,
)
from seed import cast, population, scenarios

DEMO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def seeded(db, generated, monkeypatch):
    """A fresh database whose seed reads the generated data (skips without the frozen snapshot)."""
    data_dir, _ = generated
    monkeypatch.setattr(config, "ML_DATA_DIR", data_dir)
    return data_dir


def ok(result: services.Result) -> services.Result:
    assert result.ok, (result.message, result.next_step, result.data)
    return result


def _dump() -> dict[str, list[tuple]]:
    with db_module.session_scope() as s:
        conn = s.connection()
        out = {}
        for table in SQLModel.metadata.sorted_tables:
            rows = [tuple(r) for r in conn.execute(text(f'SELECT * FROM "{table.name}" ORDER BY rowid'))]
            if table.name == "setting":
                rows = [r for r in rows if r[0] != SettingKey.RESET_GENERATION.value]
            out[table.name] = rows
    return out


def _one(model, *where):
    with db_module.session_scope() as s:
        return s.exec(select(model).where(*where)).one()


def _all(model, *where):
    with db_module.session_scope() as s:
        return list(s.exec(select(model).where(*where)))


def _setting(key: str) -> str | None:
    with db_module.session_scope() as s:
        return db_module.get_setting(s, key)


def _suggested(role: Role) -> str | None:
    return _setting(suggested_persona_key(role))


def _events(kind: str) -> list[Event]:
    return _all(Event, Event.kind == kind)


def _deck_ids(user_id: int) -> list[int]:
    return [c.listing_id for c in matching.subletter_deck(user_id).cards]


def _pending_approvals(match_id: int, kind: ApproverKind) -> list[Approval]:
    return _all(Approval, Approval.match_id == match_id, Approval.approver_kind == kind.value,
                Approval.decision == ApprovalDecision.PENDING.value)


# --- One check per preset (section 16) -----------------------------------------------------------


def _check_live(b: scenarios.Build) -> None:
    """L1's starting point: four openers pending under Northline; no audience profile yet."""
    openers = [_one(Listing, Listing.id == b.listings[o.key]) for o in cast.OPENERS]
    assert {l.status for l in openers} == {ListingStatus.PENDING_LANDLORD}
    assert {l.landlord_id for l in openers} == {b.landlords["northline"]}
    assert len({l.neighborhood for l in openers}) == 4 and len({l.rent for l in openers}) == 4
    assert any(l.listing_text == "Lease requires owner consent; not confirmed" for l in openers)
    assert _setting(SettingKey.AUDIENCE_USER_ID) is None and not _all(User, User.is_audience == True)  # noqa: E712
    assert _suggested(Role.SUBLETTER) == config.SUGGEST_NEW_AUDIENCE
    assert _suggested(Role.LANDLORD) == str(b.users["northline"])


def _check_live_backup(b: scenarios.Build) -> None:
    """L14: the state after L7: L1 done, Quinn with 8 swipes, the contrast pair picked (gap >= 0.30)."""
    statuses = [_one(Listing, Listing.id == b.listings[o.key]).status for o in cast.OPENERS]
    assert statuses == [ListingStatus.LIVE] * 3 + [ListingStatus.REJECTED]
    quinn = _one(User, User.id == b.users["quinn"])
    assert quinn.is_audience and quinn.display_name == "Quinn" and _setting(SettingKey.AUDIENCE_USER_ID) == str(quinn.id)
    swipes = _all(Swipe, Swipe.from_user_id == quinn.id)
    assert len(swipes) == len(cast.LIVE_BACKUP_SWIPES) == 8
    assert [s.liked for s in swipes] == [c == "L" for c in cast.LIVE_BACKUP_SWIPES]
    picked = _events(EventKind.CONTRAST_PAIR_PICKED)[-1].payload
    assert picked["a_score"] - picked["b_score"] >= config.CONTRAST_MIN_GAP and picked["warning"] is None
    a = _one(Listing, Listing.id == int(_setting(SettingKey.CONTRAST_A_LISTING)))
    assert a.id == picked["a_listing_id"] and str(a.id) != _setting(SettingKey.CONTRAST_B_LISTING)
    assert _suggested(Role.SUBLESSOR) == str(a.sublessor_id)
    assert _suggested(Role.LANDLORD) == str(_one(Landlord, Landlord.id == a.landlord_id).user_id)
    assert _suggested(Role.SUBLETTER) == str(quinn.id)
    assert a.id not in {s.listing_id for s in swipes if not s.liked}  # A can still match (L10)
    assert a.source == ListingSource.SCRAPED  # a real room within 0.05 of the top room (decision B2)
    deck = matching.subletter_deck(quinn.id)
    assert deck.n_swipes == 8 and deck.cf_weight > 0
    assert any("Because you liked the room in" in c.reasons_text for c in deck.cards)  # L5


def _check_main(b: scenarios.Build) -> None:
    """M1's start: Maya and Leo not signed up; their forms are prefilled."""
    assert not _all(User, User.persona_key.in_(["maya", "leo"]))
    assert _suggested(Role.SUBLESSOR) == "signup:maya" and _suggested(Role.SUBLETTER) == "signup:leo"
    assert {"maya", "leo"} <= set(cast.DEMO_VALUES.signup)


def _check_after_match(b: scenarios.Build) -> None:
    match = _one(Match, Match.id == b.matches["leo:maya_room"])
    assert match.status == MatchStatus.MATCHED
    assert [m.text for m in _all(Message, Message.match_id == match.id)] == [t for _, t in cast.AFTER_MATCH_CHAT]
    assert _one(Swipe, Swipe.from_user_id == b.users["leo"]).note == cast.LEO.note


def _check_f1(b: scenarios.Build) -> None:
    """F1: Alex's email fails with "2 tries left"; locked on the third failure."""
    assert not _all(User, User.persona_key == "alex") and _suggested(Role.SUBLETTER) == "signup:alex"
    form = cast.DEMO_VALUES.signup["alex"]
    uid = ok(services.sign_up(Role.SUBLETTER, form["name"], form["email"], persona_key="alex")).data["user_id"]
    assert "2 tries left" in services.verify_school_email(uid).next_step
    services.verify_school_email(uid)
    assert not services.verify_school_email(uid).ok
    assert _one(User, User.id == uid).verification_status == VerificationStatus.LOCKED


def _check_f2(b: scenarios.Build) -> None:
    """F2: the landlord rejects with a reason; Maya sees it; the room is in no deck."""
    listing_id = b.listings["maya_room"]
    assert _one(Listing, Listing.id == listing_id).status == ListingStatus.PENDING_LANDLORD
    ok(services.landlord_decide_listing(b.approvals["maya_room"], b.users["northline"], approve=False,
                                        reason="Lease doesn't allow subletting"))
    assert _one(Listing, Listing.id == listing_id).status == ListingStatus.REJECTED
    assert any(e.payload.get("notify") and b.users["maya"] in e.payload["notify"]
               for e in _events(EventKind.LISTING_REJECTED))
    leo = scenarios.Build(users=b.users).subletter("leo")
    assert listing_id not in _deck_ids(leo)


def _check_f3(b: scenarios.Build) -> None:
    """F3: +72 h -> reminder at 48 h, then cancelled at 72 h; the room is live again."""
    match_id = b.matches["leo:maya_room"]
    assert _one(Match, Match.id == match_id).status == MatchStatus.LANDLORD_PENDING
    approval = _pending_approvals(match_id, ApproverKind.LANDLORD)[0]
    assert approval.requested_at == clock.now() == config.DEMO_START
    assert _one(Landlord, Landlord.id == b.landlords["northline"]).demo_response == "none"
    ok(services.advance_clock(hours=72))
    reminder = _events(EventKind.LANDLORD_REMINDER_SENT)
    assert [e.at for e in reminder] == [config.DEMO_START + timedelta(hours=config.LANDLORD_REMINDER_HOURS)]
    match = _one(Match, Match.id == match_id)
    assert match.status == MatchStatus.CANCELLED and match.cancel_reason == "landlord_timeout"
    assert _one(Listing, Listing.id == b.listings["maya_room"]).status == ListingStatus.LIVE


def _check_f4(b: scenarios.Build) -> None:
    """F4: both flag reasons in the staff queue, in no deck; Confirm fraud removes it."""
    listing = _one(Listing, Listing.id == b.listings["riley_studio"])
    assert listing.status == ListingStatus.FLAGGED and len(listing.flag_reasons) == 2
    assert "below the median" in listing.flag_reasons[0] and "Zelle" in listing.flag_reasons[1]
    item = _one(StaffItem, StaffItem.ref_id == listing.id)
    assert item.status == StaffItemStatus.OPEN and item.reasons == listing.flag_reasons
    assert listing.id not in _deck_ids(b.users["leo"])
    ok(services.confirm_fraud(item.id, b.users["staff"]))
    assert _one(Listing, Listing.id == listing.id).status == ListingStatus.REMOVED


def _check_f5(b: scenarios.Build) -> None:
    """F5: Riley's message asking for Zelle is flagged; Leo sees the warning; a staff item opens."""
    match_id = b.matches["leo:riley_room"]
    assert _one(Listing, Listing.id == b.listings["riley_room"]).status == ListingStatus.LIVE
    sent = ok(services.send_message(match_id, b.users["riley"], cast.F5_SCAM_MESSAGE))
    assert sent.data["flagged"]
    flagged = _events(EventKind.MESSAGE_FLAGGED)[-1].payload
    assert flagged["notify"] == [b.users["leo"]] and flagged["message"] == config.OFF_PLATFORM_WARNING
    assert _one(StaffItem, StaffItem.ref_id == sent.data["message_id"], StaffItem.kind == "message_flag")


def _check_f6(b: scenarios.Build) -> None:
    """F6: "Can't go live: landlord account not verified", and the landlord account says why: its
    seeded deed names another owner than the property records (R-TRUST-04, S2)."""
    listing = _one(Listing, Listing.id == b.listings["chris_room"])
    assert listing.status == ListingStatus.BLOCKED and listing.landlord_id == b.landlords["quick_keys"]
    assert _events(EventKind.LISTING_BLOCKED)[-1].payload["message"] == "Can't go live: landlord account not verified."
    assert queries.listings_of(b.users["chris"])[0].headline == "Can't go live: landlord account not verified."
    account = queries.landlord_account(b.users["quick_keys"])
    assert not account.verified and account.document.status == "fail"
    assert account.reason == ("The document names Quick Keys Holdings LLC, but city records list Larkmoor Realty "
                              "Trust LLC as the owner of parcel RP-02134-022.")
    assert account.next_step == "Upload a management agreement signed by Larkmoor Realty Trust LLC, or contact support."


def _check_f7(b: scenarios.Build) -> None:
    """F7: a roommate rejects -> match cancelled; Leo is back in his deck; the room is live."""
    match_id = b.matches["leo:maya_room"]
    pending = _pending_approvals(match_id, ApproverKind.ROOMMATE)
    assert _one(Match, Match.id == match_id).status == MatchStatus.PROPOSED and len(pending) == 2
    ok(services.roommate_decide(pending[0].id, approve=False))
    match = _one(Match, Match.id == match_id)
    assert match.status == MatchStatus.CANCELLED and match.cancel_reason == "roommate_rejected"
    assert _one(Listing, Listing.id == b.listings["maya_room"]).status == ListingStatus.LIVE
    assert _deck_ids(b.users["leo"])


def _check_f8(b: scenarios.Build) -> None:
    """F8 (step 6 decision 1): Jordan's proposal is refused ("This room is on hold"); Northline's
    approval of Leo for his second room is refused ("This subletter already has an active sublet")."""
    assert _one(Listing, Listing.id == b.listings["maya_room"]).status == ListingStatus.ON_HOLD
    assert _one(Match, Match.id == b.matches["leo:maya_room"]).status == MatchStatus.LANDLORD_APPROVED
    assert _one(Match, Match.id == b.matches["jordan:maya_room"]).status == MatchStatus.MATCHED
    second = b.matches["leo:noor_room"]
    assert _one(Match, Match.id == second).status == MatchStatus.LANDLORD_PENDING
    [leo_item] = [i for i in queries.landlord_queue(b.users["northline"]) if i.match_id == second]
    assert [s.key for s in leo_item.subletter_trust.steps] == ["student"] and leo_item.subletter_trust.passed
    refused = services.propose_sublet(b.matches["jordan:maya_room"], b.users["maya"])
    assert not refused.ok and refused.message.startswith("This room is on hold")
    refused = services.landlord_decide_match(scenarios.landlord_approval_id(second), b.users["northline"], approve=True)
    assert not refused.ok and refused.message == "This subletter already has an active sublet."
    assert refused.next_step == services.SUBLETTER_BUSY_LANDLORD[1]  # the landlord's own next step (S7)
    assert _one(Match, Match.id == second).status == MatchStatus.LANDLORD_PENDING
    assert not _all(Agreement, Agreement.match_id == second)


def _check_f9(b: scenarios.Build) -> None:
    """F9: Maya passes on Jordan -> no match, no chat, Jordan sees nothing."""
    assert _one(Swipe, Swipe.from_user_id == b.users["jordan"]).liked
    before = {e.id for e in _all(Event)}
    ok(services.swipe_subletter(b.users["maya"], b.listings["maya_room"], b.users["jordan"], liked=False))
    assert not _all(Match) and not _all(Message)
    new = [e for e in _all(Event) if e.id not in before]
    assert not any(b.users["jordan"] in (e.payload.get("notify") or []) for e in new)


def _check_f10(b: scenarios.Build) -> None:
    """F10: Taylor sees "No rooms match yet"; the admin's Add listing room fits her."""
    deck = matching.subletter_deck(b.users["taylor"])
    assert deck.cards == () and deck.empty_message == "No rooms match yet."
    room = scenarios.Build(users=b.users, landlords=b.landlords).live("add_listing_room")
    assert _deck_ids(b.users["taylor"]) == [room]


def _check_f11(b: scenarios.Build) -> None:
    """F11: switched to rules, the deck re-ranks under the rules label and still works."""
    assert _deck_ids(b.users["leo"])[0] == b.listings["maya_room"]
    ok(services.set_model_mode("rules"))
    deck = matching.subletter_deck(b.users["leo"])
    assert deck.cards and deck.mode_label == "Ranked by: rules (model unavailable)"


def _check_f12(b: scenarios.Build) -> None:
    """F12 (web/CLAUDE.md 3.1): Beacon Row's deed fails on the owner name, its management agreement
    passes, the blocked listing moves to its queue, and Approve puts it live in Leo's deck."""
    hana_room, beacon = b.listings["hana_room"], b.users["beacon_row"]
    assert _one(Listing, Listing.id == hana_room).status == ListingStatus.BLOCKED
    account = queries.landlord_account(beacon)
    assert not account.verified and account.document is None and account.blocked_listings == 1
    attempts = cast.DEMO_VALUES.ownership["beacon_row"]
    failed = services.submit_ownership_document(beacon, **attempts[0])
    assert not failed.ok and failed.data["check"] == "fail"
    assert failed.message == ("The document names Beacon Row Realty, but city records list Elmwood Court Holdings "
                              "LLC as the owner of parcel RP-02130-031.")
    assert _one(Listing, Listing.id == hana_room).status == ListingStatus.BLOCKED
    passed = ok(services.submit_ownership_document(beacon, **attempts[1]))
    assert passed.data["moved_listings"] == 1
    account = queries.landlord_account(beacon)
    assert account.verified and account.verified_via == "management_agreement"
    assert account.badge == "Ownership verified · management agreement + city record (simulated)"
    assert _one(Listing, Listing.id == hana_room).status == ListingStatus.PENDING_LANDLORD
    [item] = queries.landlord_queue(beacon)
    assert item.kind == "listing" and item.tenant_confirmation == "Approving confirms Hana is your current tenant."
    assert item.subletter_trust is None
    ok(services.landlord_decide_listing(item.approval_id, beacon, approve=True))
    assert _one(Listing, Listing.id == hana_room).tenant_confirmed_at == config.DEMO_START
    assert hana_room in _deck_ids(b.users["leo"])


CHECKS = {
    "LIVE": _check_live, "LIVE_BACKUP": _check_live_backup, "MAIN": _check_main, "AFTER_MATCH": _check_after_match,
    "F1_STUDENT_FAIL": _check_f1, "F2_LANDLORD_REJECTS_LISTING": _check_f2, "F3_LANDLORD_TIMEOUT": _check_f3,
    "F4_SCAM_LISTING": _check_f4, "F5_SCAM_MESSAGE": _check_f5, "F6_UNVERIFIED_LANDLORD": _check_f6,
    "F7_ROOMMATE_REJECTS": _check_f7, "F8_DOUBLE_BOOKING": _check_f8, "F9_ONE_SIDED": _check_f9,
    "F10_NO_MATCHES": _check_f10, "F11_MODEL_OFF": _check_f11, "F12_LANDLORD_OWNERSHIP": _check_f12,
}


def test_every_preset_has_a_check():
    assert set(CHECKS) == set(scenarios.PRESETS)


@pytest.mark.parametrize("name", list(scenarios.PRESETS))
def test_scenarios_load(seeded, name):
    """Section 15.4: every preset loads through services, twice with identical tables, the second
    load under SCENARIO_LOAD_MAX_SECONDS, with its scenario name, suggested personas and events."""
    first = scenarios.load_scenario(name)
    tables = _dump()
    second = scenarios.load_scenario(name)
    assert _dump() == tables  # deterministic: the same ids and rows on every load
    assert second.seconds < config.SCENARIO_LOAD_MAX_SECONDS, f"{name} took {second.seconds:.2f}s"
    assert first.suggested == second.suggested
    assert _setting(SettingKey.SCENARIO) == name
    for role, value in second.suggested.items():
        assert _suggested(Role(role)) == value
    assert clock.now() == config.DEMO_START  # every step at the fixed demo-clock time
    assert len(_events(EventKind.POPULATION_LOADED)) == 1
    assert _events(EventKind.SCENARIO_LOADED)[-1].payload["scenario"] == name
    assert not _events(EventKind.ACTION_REFUSED)  # every preset step was allowed
    CHECKS[name](second.build)


# --- TC-MATCH-02 and M1 --------------------------------------------------------------------------


def _main_cast_through_forms() -> tuple[int, int, int, int]:
    """MAIN's first steps with the Fill demo values: Maya lists, Northline approves, Leo and Jordan
    sign up. Returns (maya, maya's listing, leo, jordan)."""
    values = cast.DEMO_VALUES
    northline_user = int(_suggested(Role.LANDLORD))
    northline = _one(Landlord, Landlord.user_id == northline_user)
    maya = ok(services.sign_up(Role.SUBLESSOR, **_signup_args("maya"))).data["user_id"]
    ok(services.verify_school_email(maya))
    submitted = ok(services.create_listing(maya, northline.id, **values.listing["maya"]))
    ok(services.landlord_decide_listing(submitted.data["approval_id"], northline_user, approve=True))
    people = []
    for key in ("leo", "jordan"):
        uid = ok(services.sign_up(Role.SUBLETTER, **_signup_args(key))).data["user_id"]
        ok(services.verify_school_email(uid))
        ok(services.save_answers(uid, values.answers[key]))
        ok(services.create_request(uid, **values.request[key]))
        people.append(uid)
    return maya, submitted.data["listing_id"], *people


def _signup_args(key: str) -> dict:
    form = cast.DEMO_VALUES.signup[key]
    return {"display_name": form["name"], "email": form["email"], "persona_key": key}


def test_TC_MATCH_02_seed_ranking(seeded):
    """In MAIN, Maya's room is Leo's top pick, and Leo tops Maya's Likes you (above Jordan)."""
    scenarios.load_scenario("MAIN")
    maya, room, leo, jordan = _main_cast_through_forms()
    deck = matching.subletter_deck(leo)
    assert deck.cards[0].listing_id == room and deck.top_pick_id == room
    assert room in _deck_ids(jordan)
    ok(services.swipe_listing(jordan, room, liked=True))
    ok(services.swipe_listing(leo, room, liked=True, note=cast.DEMO_VALUES.like_note["leo"]))
    likes = matching.likes_you_listing(room)
    assert [c.user_id for c in likes][:2] == [leo, jordan]
    assert likes[0].match_score > likes[1].match_score


def test_M1_main_end_to_end(seeded):
    """M1 from MAIN through services to `completed`, with the dashboard's events in the log."""
    scenarios.load_scenario("MAIN")
    maya, room, leo, _ = _main_cast_through_forms()
    northline_user = int(_suggested(Role.LANDLORD))
    assert matching.subletter_deck(leo).top_pick_id == room
    ok(services.swipe_listing(leo, room, liked=True, note=cast.DEMO_VALUES.like_note["leo"]))
    match_id = ok(services.swipe_subletter(maya, room, leo, liked=True)).data["match_id"]
    ok(services.send_message(match_id, leo, cast.DEMO_VALUES.chat["leo"]))
    ok(services.send_message(match_id, maya, cast.DEMO_VALUES.chat["maya"]))
    ok(services.propose_sublet(match_id, maya))
    for approval in _pending_approvals(match_id, ApproverKind.ROOMMATE):
        ok(services.roommate_decide(approval.id, approve=True))
    ok(services.landlord_decide_match(scenarios.landlord_approval_id(match_id), northline_user, approve=True))
    ok(services.sign_agreement(match_id, maya))
    ok(services.sign_agreement(match_id, leo))
    ok(services.pay(match_id, leo))
    agreement = _one(Agreement, Agreement.match_id == match_id)
    ok(services.set_clock(datetime.combine(agreement.start_date, config.DEMO_START.time())))
    ok(services.confirm_move_in(match_id, leo))
    ok(services.set_clock(datetime.combine(agreement.end_date, config.DEMO_START.time())))
    ok(services.room_checked(match_id, maya))
    ok(services.record_outcome(match_id, leo, worked_out=True))
    ok(services.record_outcome(match_id, maya, worked_out=True))
    assert _one(Match, Match.id == match_id).status == MatchStatus.COMPLETED
    assert {p.kind: p.status for p in _all(Payment, Payment.match_id == match_id)} == {
        "first_month": "released_to_sublessor", "deposit": "returned_to_subletter", "fee": "charged"}
    # The dashboard (section 14.5) counts only events: the funnel and "filled before move-out".
    kinds = {e.kind for e in _all(Event)}
    assert {
        "user_signed_up", "verification_passed", "listing_approved", "swipe_liked", "match_created",
        "sublet_proposed", "roommates_approved", "landlord_approved_subletter", "agreement_signed",
        "payment_held", "moved_in", "listing_filled", "deposit_returned", "match_completed", "outcome_recorded",
    } <= kinds
    assert "action_refused" not in kinds


def test_S6_status_card_follows_the_deal(seeded):
    """A room in a deal (on hold, then filled): the status card's headline and next step follow the
    deal's stage, so it never asks the sublessor for a step already done (R-UX-01, web S6 review)."""
    from core import queries

    def card() -> tuple[str, str]:
        view = queries.listing_view(room)
        return view.headline, view.next_step

    scenarios.load_scenario("MAIN")
    maya, room, leo, jordan = _main_cast_through_forms()
    northline_user = int(_suggested(Role.LANDLORD))
    ok(services.swipe_listing(leo, room, liked=True))
    match_id = ok(services.swipe_subletter(maya, room, leo, liked=True)).data["match_id"]
    # A newer match on the same room that is still waiting never speaks for the deal holding it.
    ok(services.swipe_listing(jordan, room, liked=True))
    ok(services.swipe_subletter(maya, room, jordan, liked=True))
    ok(services.propose_sublet(match_id, maya))
    for approval in _pending_approvals(match_id, ApproverKind.ROOMMATE):
        ok(services.roommate_decide(approval.id, approve=True))
    ok(services.landlord_decide_match(scenarios.landlord_approval_id(match_id), northline_user, approve=True))
    assert card() == ("On hold for Leo, approved by your landlord.", "Sign the agreement in Matches.")
    ok(services.sign_agreement(match_id, maya))
    assert card() == ("On hold for Leo. You signed the agreement.", "Waiting for Leo to sign.")
    ok(services.sign_agreement(match_id, leo))
    assert card()[1] == "Waiting for Leo to pay the first month and deposit (simulated)."
    ok(services.pay(match_id, leo))
    assert card()[1] == "Waiting for Leo to confirm move-in."
    agreement = _one(Agreement, Agreement.match_id == match_id)
    ok(services.set_clock(datetime.combine(agreement.start_date, config.DEMO_START.time())))
    ok(services.confirm_move_in(match_id, leo))
    assert card() == ("Filled: Leo has moved in.", "Check the room at move-out in Matches.")
    ok(services.set_clock(datetime.combine(agreement.end_date, config.DEMO_START.time())))
    ok(services.room_checked(match_id, maya))
    assert card() == ("Sublet completed: the deposit went back to Leo.", "")


# --- Population ----------------------------------------------------------------------------------


def test_population_loads_the_pool_with_price_checks(seeded):
    """Section 15.2: every pool room (with its household and sublessor) and the background
    subletters; every room price-checked with its reference stored; one population_loaded event."""
    ids = population.load_population(data_dir=seeded)
    assert ids.counts["listings"] == len(ids.listing_by_pool) == ids.counts["price_checked"]
    assert ids.counts["background_subletters"] == config.N_BACKGROUND_SUBLETTERS
    rooms = _all(Listing)
    assert all(r.price_reference and r.synthetic and not r.flag_reasons for r in rooms)
    assert sum(r.status == ListingStatus.LIVE for r in rooms) == ids.counts["live_listings"]
    assert {u.verification_status for u in _all(User, User.role != Role.LANDLORD.value)} == {VerificationStatus.VERIFIED}
    assert _events(EventKind.POPULATION_LOADED)[0].payload == ids.counts
    # R-TRUST-05 (S2): every pool room starts with its lease on file, ending on the first Aug 31 on or
    # after its sublet, and its tenant confirmed exactly when its landlord has approved it.
    approved = {ListingStatus.LIVE, ListingStatus.ON_HOLD, ListingStatus.FILLED}
    assert all(r.lease_on_file and r.lease_end == cast.lease_end_for(r.end_date) >= r.end_date for r in rooms)
    assert all((r.tenant_confirmed_at == config.DEMO_START) == (r.status in approved) for r in rooms)
    assert any(r.status not in approved for r in rooms)  # the pending pool rooms wait for the landlord
    assert not _events(EventKind.LISTING_APPROVED)  # the starting state: no event


def test_population_refuses_a_room_that_fails_the_price_check(seeded, monkeypatch):
    """R-FLAG-01 (Part 0 A): a flagged pool room stops the load instead of going live."""
    monkeypatch.setattr(population, "_price_references", lambda key: ({}, {"7": "Price is 70% below the median."}))
    with pytest.raises(population.PopulationError, match="price check"):
        population.load_population(data_dir=seeded)
    assert not _all(Listing)


def test_deck_order_follows_the_deck_and_the_cf_state_stays_exact(seeded):
    """LIVE_BACKUP's speed-up (section 15.4): DeckOrder.top() is the deck's top card after every
    swipe, and the CF state the app updates swipe by swipe equals one built from scratch."""
    import numpy as np

    scenarios.load_scenario("LIVE")
    uid = ok(services.create_audience_profile(**cast.QUINN)).data["user_id"]
    order = matching.deck_order(uid)
    models = matching.get_models()
    for i in range(6):
        top = order.top()
        assert top == matching.subletter_deck(uid).cards[0].listing_id
        ok(services.swipe_listing(uid, top, liked=i % 3 != 2))
        with db_module.session_scope() as s:
            state = matching.get_cf_state(s, models)  # updated with the new swipe only
            fresh = matching.build_cf_state(list(models.training_swipes) + matching._db_subletter_swipes(s))
        order_idx = [state.model.index[k] for k in fresh.model.listing_ids]
        assert np.array_equal(state.model.similarity[np.ix_(order_idx, order_idx)], fresh.model.similarity)
        assert state.liked == fresh.liked and state.passed == fresh.passed


def test_cf_counts_a_background_swipe_once(seeded):
    """Background swipes are in the training swipes too; CF keys both by generated user and pool
    room, so they are one cell, not two (section 12.4)."""
    ids = population.load_population(data_dir=seeded)
    models = matching.get_models()
    training = matching.build_cf_state(models.training_swipes)
    with db_module.session_scope() as s:
        combined = matching.get_cf_state(s, models)
    gen_id = sorted(ids.background)[0]
    assert training.n_swipes(gen_id) > 0 and combined.n_swipes(gen_id) == training.n_swipes(gen_id)
    total = lambda st: sum(st.n_swipes(u) for u in st.liked.keys() | st.passed.keys())  # noqa: E731
    assert total(combined) == total(training)


def test_cast_listings_pass_the_price_check_except_rileys_studio(seeded):
    """Section 15.1 / step 6: Riley's studio is flagged for price and off-platform payment; every
    other cast listing passes the price check."""
    from core import pricing, rules

    for facts in cast.LISTINGS:
        lat, lon = services._zip_centroids()[facts.zip_code]
        ref = pricing.price_reference(facts.room_type, facts.neighborhood, facts.zip_code, lat, lon)
        flags = [f.code for f in rules.listing_red_flags(facts.rent, facts.listing_text, ref)]
        assert flags == (["PRICE_LOW", "OFF_PLATFORM"] if facts.key == "riley_studio" else []), facts.key


# --- Reset command and schema --------------------------------------------------------------------


def test_reset_rebuilds_an_old_schema(db):
    """A file built from an older models.py (no fingerprint, an outdated CHECK constraint) is
    rebuilt by reset_db; a current one is not."""
    with db.get_engine().begin() as conn:
        conn.execute(text("DROP TABLE staff_item"))
        conn.execute(text("CREATE TABLE staff_item (id INTEGER PRIMARY KEY, kind VARCHAR NOT NULL "
                          "CHECK (kind IN ('listing_flag', 'message_flag')), ref_id INTEGER, reasons JSON, status VARCHAR)"))
        conn.execute(text("PRAGMA user_version = 0"))
    assert not db.schema_is_current()
    assert db.reset_db() is True and db.schema_is_current()
    with db.session_scope() as s:
        s.add(StaffItem(kind="note_flag", ref_id=1, reasons=["Zelle"]))  # the newer kind is allowed again
    assert db.reset_db() is False


def test_reset_command_loads_a_scenario(seeded, tmp_path):
    """`python -m seed.reset --scenario LIVE` builds the file and prints what loaded. The command
    reads demo/ml/data (it can't see the test's generated folder), so it needs that generated."""
    if not (Path(DEMO_DIR) / "ml" / "data" / "listings.csv").exists():
        pytest.skip("demo/ml/data not generated (python -m ml.generate_training_data)")
    env = {**os.environ, config.DB_PATH_ENV: str(tmp_path / "cli.db")}
    done = subprocess.run([sys.executable, "-m", "seed.reset", "--scenario", "LIVE"], cwd=DEMO_DIR, env=env,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert "Loaded LIVE" in done.stdout and "suggested personas: subletter -> new_audience" in done.stdout
    bad = subprocess.run([sys.executable, "-m", "seed.reset", "--scenario", "NOPE"], cwd=DEMO_DIR, env=env,
                         capture_output=True, text=True, timeout=120)
    assert bad.returncode == 1 and "Unknown scenario" in bad.stderr


def test_F10_waitlist_alert(seeded):
    """F10 (section 14.3): Taylor joins the waitlist; when Elena's room goes live, Taylor gets one
    alert (an event with `notify`), and joining twice changes nothing."""
    b = scenarios.load_scenario("F10_NO_MATCHES").build
    taylor = b.users["taylor"]
    joined = ok(services.join_waitlist(taylor))
    assert joined.message == "You're on the waitlist."
    assert ok(services.join_waitlist(taylor)).message == "You're already on the waitlist."
    room = scenarios.Build(users=b.users, landlords=b.landlords).live("add_listing_room")
    with db_module.session_scope() as s:
        alerts = [e for e in events.notifications_for(s, taylor) if e.kind == EventKind.WAITLIST_ALERT.value]
        joins = events.list_events(s, kind=EventKind.WAITLIST_JOINED)
    assert len(joins) == 1
    assert len(alerts) == 1 and alerts[0].ref_id == room
    assert "West Medford" in alerts[0].payload["message"]


def test_waitlist_needs_a_verified_subletter_with_a_request(seeded):
    """R-UX-01: a refusal says what to do next."""
    scenarios.load_scenario("F1_STUDENT_FAIL")
    alex = ok(services.sign_up(Role.SUBLETTER, "Alex", cast.ALEX.email, persona_key="alex")).data["user_id"]
    refused = services.join_waitlist(alex)
    assert not refused.ok and refused.next_step


def test_one_scenario_load_at_a_time():
    """Two loads at once would merge two populations (React S1 review round 1): while one runs,
    another is refused with a next step, and nothing is written."""
    assert services._LOAD_LOCK.acquire(blocking=False)
    try:
        assert services.scenario_loading()
        refused = services.load_scenario("LIVE")
        assert not refused.ok and refused.message == "A scenario is loading right now." and refused.next_step
    finally:
        services._LOAD_LOCK.release()
    assert not services.scenario_loading()
