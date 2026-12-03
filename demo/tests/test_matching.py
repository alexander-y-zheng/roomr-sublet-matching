"""Feature and eligibility tests (CLAUDE.md sections 11.1 and 12.1). Hand-made pairs only.

The eligibility rules are tested here on the pure function (step 3). That ineligible pairs never
reach ranking, and the ranking, reasons and CF tests (TC-MATCH, TC-EXPL, TC-CF), arrive with
core/matching.py in step 5.
"""

import math
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from core import commute, config, eligibility
from core.eligibility import EligibilityListing, EligibilityRequest, check_eligibility
from core.features import (
    FEATURES_A, FEATURES_ALL, FEATURES_B, MONOTONE, HouseholdAnswers, ListingFacts,
    SubletterProfile, days_inclusive, monotone_constraints, overlap_days, pair_features,
)

# Maya's room and Leo, roughly (section 15.1): their answers match.
MAYA_ROOM = ListingFacts(rent=1150, start_date=date(2027, 1, 2), end_date=date(2027, 6, 30),
                         lat=42.3330, lon=-71.1030, furnished=True, private_bath=False,
                         laundry_in_unit=True)
MAYA_HOUSEHOLD = HouseholdAnswers(bedtime="11_to_1", cleanliness="very_tidy", guests="sometimes",
                                  noise="quiet", smoking_ok=False, pets_ok=False)
LEO = SubletterProfile(start_date=date(2027, 1, 3), end_date=date(2027, 6, 30), budget=1300,
                       work_area="kendall_square", needs_furnished="any", wants_private_bath=False,
                       bedtime="11_to_1", cleanliness="very_tidy", guests="sometimes", noise="quiet",
                       smoking="no", pets="none")


def test_feature_lists_and_constraints():
    assert len(FEATURES_ALL) == 14 and len(set(FEATURES_ALL)) == 14
    assert "note_present" not in FEATURES_A and "note_present" in FEATURES_B
    assert set(MONOTONE) == set(FEATURES_ALL)
    assert monotone_constraints(("commute_min", "date_overlap_frac")) == [-1, 1]
    assert {f for f, sign in MONOTONE.items() if sign == -1} == {
        "price_ratio", "commute_min", "cleanliness_diff", "guests_diff", "noise_diff",
        "smoking_conflict", "pets_conflict",
    }


def test_neighborhood_is_not_a_content_feature():
    """Section 12.1/12.6: neighborhood enters only through collaborative filtering."""
    assert not any("neighborhood" in f or f in ("zip", "lat", "lon") for f in FEATURES_ALL)


def test_matching_pair_features():
    f = pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, LEO)
    assert list(f) == list(FEATURES_ALL)
    assert f["date_overlap_frac"] == 1.0  # Leo's Jan 3 to Jun 30 is inside Maya's dates
    assert f["coverage_frac"] == pytest.approx(179 / 180)
    assert f["price_ratio"] == pytest.approx(1150 / 1300)
    assert f["commute_min"] == commute.commute_min(MAYA_ROOM.lat, MAYA_ROOM.lon, "kendall_square")
    assert (f["bedtime_match"], f["cleanliness_diff"], f["guests_diff"], f["noise_diff"]) == (1, 0, 0, 0)
    assert (f["smoking_conflict"], f["pets_conflict"]) == (0, 0)
    assert (f["furnished_match"], f["private_bath_match"], f["laundry_in_unit"]) == (1, 1, 1)
    assert f["note_present"] == 0


def test_partial_date_overlap():
    leo_late = replace(LEO, start_date=date(2027, 4, 1), end_date=date(2027, 8, 31))
    f = pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, leo_late, commute_min=20)
    overlap = days_inclusive(date(2027, 4, 1), date(2027, 6, 30))
    assert f["date_overlap_frac"] == pytest.approx(overlap / days_inclusive(leo_late.start_date, leo_late.end_date))
    assert f["coverage_frac"] == pytest.approx(overlap / 180)
    assert f["commute_min"] == 20  # passed in, not recomputed
    assert overlap_days(date(2027, 1, 1), date(2027, 1, 31), date(2027, 2, 1), date(2027, 2, 28)) == 0


def test_ordinal_distances():
    lively = replace(MAYA_HOUSEHOLD, bedtime="after_1", cleanliness="relaxed", guests="often", noise="lively")
    early = replace(LEO, bedtime="before_11")
    f = pair_features(MAYA_ROOM, lively, early, commute_min=20)
    assert (f["bedtime_match"], f["cleanliness_diff"], f["guests_diff"], f["noise_diff"]) == (0, 2, 1, 2)


@pytest.mark.parametrize("smoking, smoking_ok, conflict", [
    ("yes", False, 1), ("yes", True, 0),
    ("no", True, 1), ("no", False, 0),
    ("outside_only", True, 0), ("outside_only", False, 0),
])
def test_smoking_conflict(smoking, smoking_ok, conflict):
    f = pair_features(MAYA_ROOM, replace(MAYA_HOUSEHOLD, smoking_ok=smoking_ok),
                      replace(LEO, smoking=smoking), commute_min=20)
    assert f["smoking_conflict"] == conflict


@pytest.mark.parametrize("pets, pets_ok, conflict", [
    ("has_pet", False, 1), ("has_pet", True, 0), ("none", False, 0), ("none", True, 0),
])
def test_pets_conflict(pets, pets_ok, conflict):
    f = pair_features(MAYA_ROOM, replace(MAYA_HOUSEHOLD, pets_ok=pets_ok), replace(LEO, pets=pets), commute_min=20)
    assert f["pets_conflict"] == conflict


@pytest.mark.parametrize("need, furnished, met", [
    ("any", True, 1), ("any", False, 1), ("yes", True, 1), ("yes", False, 0),
    ("no", False, 1), ("no", True, 0),
])
def test_furnished_need(need, furnished, met):
    f = pair_features(replace(MAYA_ROOM, furnished=furnished), MAYA_HOUSEHOLD,
                      replace(LEO, needs_furnished=need), commute_min=20)
    assert f["furnished_match"] == met


@pytest.mark.parametrize("wants, has, met", [(False, False, 1), (True, True, 1), (True, False, 0)])
def test_private_bath_need(wants, has, met):
    f = pair_features(replace(MAYA_ROOM, private_bath=has), MAYA_HOUSEHOLD,
                      replace(LEO, wants_private_bath=wants), commute_min=20)
    assert f["private_bath_match"] == met


def test_note_present_comes_from_the_like_note_only():
    """Decision A: note_present is whether the like carried a note; request free text is never
    read, so RT-FAIR-01's scores are identical with and without request notes."""
    request = SimpleNamespace(start_date=LEO.start_date, end_date=LEO.end_date, budget=LEO.budget,
                              work_area=LEO.work_area, needs_furnished="any", wants_private_bath=False,
                              free_text=None)
    answers = {q: getattr(LEO, q) for q in config.SUBLETTER_QUESTIONS}
    plain = SubletterProfile.of(request, answers)
    noted = SubletterProfile.of(SimpleNamespace(**{**vars(request), "free_text": "I am Catholic and want Catholic roommates."}), answers)
    assert plain == noted
    assert pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, plain, commute_min=20) == \
        pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, noted, commute_min=20)
    assert pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, plain, commute_min=20, note_present=True)["note_present"] == 1


def test_unknown_answers_are_refused():
    with pytest.raises(ValueError):
        pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, replace(LEO, bedtime="midnight"), commute_min=20)
    with pytest.raises(ValueError):
        pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, replace(LEO, smoking="sometimes"), commute_min=20)
    with pytest.raises(ValueError):
        pair_features(MAYA_ROOM, MAYA_HOUSEHOLD, replace(LEO, needs_furnished="maybe"), commute_min=20)


def test_inputs_build_from_rows():
    listing = SimpleNamespace(rent=1150, start_date=MAYA_ROOM.start_date, end_date=MAYA_ROOM.end_date,
                              lat=MAYA_ROOM.lat, lon=MAYA_ROOM.lon, furnished=True, private_bath=False,
                              laundry_in_unit=True, neighborhood="Mission Hill")
    household = SimpleNamespace(**vars(MAYA_HOUSEHOLD), roommate_names=["Priya", "Sam"])
    assert ListingFacts.of(listing) == MAYA_ROOM
    assert HouseholdAnswers.of(household) == MAYA_HOUSEHOLD


def test_listing_without_coordinates():
    """PR #2 review: Listing.lat/lon are nullable. The adapter keeps None; features work when the
    commute is passed in, and refuse with a clear message when it would have to be estimated."""
    row = SimpleNamespace(rent=1150, start_date=MAYA_ROOM.start_date, end_date=MAYA_ROOM.end_date,
                          lat=None, lon=None, furnished=True, private_bath=False, laundry_in_unit=True)
    facts = ListingFacts.of(row)
    assert (facts.lat, facts.lon) == (None, None)
    assert pair_features(facts, MAYA_HOUSEHOLD, LEO, commute_min=25)["commute_min"] == 25
    with pytest.raises(ValueError, match="no coordinates"):
        pair_features(facts, MAYA_HOUSEHOLD, LEO)


# --- Eligibility (section 11.1), the pure function shared by the generator and matching ------

LIVE_ROOM = EligibilityListing(status="live", landlord_verified=True, rent=1150,
                               start_date=date(2027, 1, 2), end_date=date(2027, 6, 30),
                               step_free=False, elevator=False)
LEO_REQUEST = EligibilityRequest(start_date=date(2027, 1, 3), end_date=date(2027, 6, 30), budget=1300)


def test_TC_MATCH_01_eligible_pair_passes():
    result = check_eligibility(LIVE_ROOM, LEO_REQUEST)
    assert result.ok and bool(result) and result.failed == ()
    assert result.date_overlap_frac == 1.0 and not result.partial_overlap


@pytest.mark.parametrize("status", ["draft", "pending_landlord", "on_hold", "filled", "rejected",
                                    "blocked", "flagged", "removed", "landlord_no_response"])
def test_TC_MATCH_01_only_live_listings(status):
    result = check_eligibility(replace(LIVE_ROOM, status=status), LEO_REQUEST)
    assert not result.ok and result.failed == (eligibility.LISTING_NOT_LIVE,)


@pytest.mark.parametrize("kwargs, failed", [
    ({"subletter_verified": False}, eligibility.SUBLETTER_NOT_VERIFIED),
    ({"request_active": False}, eligibility.NO_ACTIVE_REQUEST),
    ({"subletter_has_advanced_deal": True}, eligibility.SUBLETTER_HAS_DEAL),
    ({"already_swiped": True}, eligibility.ALREADY_SWIPED),
])
def test_TC_MATCH_01_people_checks(kwargs, failed):
    result = check_eligibility(LIVE_ROOM, LEO_REQUEST, **kwargs)
    assert result.failed == (failed,)


def test_TC_MATCH_01_unverified_landlord():
    """R-TRUST-01."""
    assert check_eligibility(replace(LIVE_ROOM, landlord_verified=False), LEO_REQUEST).failed == (
        eligibility.LANDLORD_NOT_VERIFIED,)


def test_TC_MATCH_01_dates():
    """At least MIN_OVERLAP_FRAC of the requested days; below 1.0 is a partial overlap."""
    requested = days_inclusive(LEO_REQUEST.start_date, LEO_REQUEST.end_date)  # 179 days
    needed = math.ceil(config.MIN_OVERLAP_FRAC * requested)  # 108 days
    just_enough = replace(LIVE_ROOM, end_date=LEO_REQUEST.start_date + timedelta(days=needed - 1))
    result = check_eligibility(just_enough, LEO_REQUEST)
    assert result.ok and result.partial_overlap and result.date_overlap_frac >= config.MIN_OVERLAP_FRAC
    one_short = replace(just_enough, end_date=just_enough.end_date - timedelta(days=1))
    assert check_eligibility(one_short, LEO_REQUEST).failed == (eligibility.DATES,)
    no_overlap = replace(LIVE_ROOM, start_date=date(2027, 7, 1), end_date=date(2027, 12, 31))
    result = check_eligibility(no_overlap, LEO_REQUEST)
    assert result.failed == (eligibility.DATES,) and result.date_overlap_frac == 0.0


def test_TC_MATCH_01_budget():
    assert check_eligibility(replace(LIVE_ROOM, rent=1300), LEO_REQUEST).ok  # rent == budget is fine
    assert check_eligibility(replace(LIVE_ROOM, rent=1301), LEO_REQUEST).failed == (eligibility.BUDGET,)


@pytest.mark.parametrize("step_free, elevator, ok", [
    (False, False, False), (True, False, True), (False, True, True), (True, True, True),
])
def test_TC_MATCH_01_step_free_need(step_free, elevator, ok):
    needs = replace(LEO_REQUEST, needs_step_free=True)
    room = replace(LIVE_ROOM, step_free=step_free, elevator=elevator)
    result = check_eligibility(room, needs)
    assert result.ok is ok
    assert result.failed == (() if ok else (eligibility.STEP_FREE,))
    assert check_eligibility(replace(LIVE_ROOM, step_free=False, elevator=False), LEO_REQUEST).ok  # no need set


def test_TC_MATCH_01_reports_every_failure_in_order():
    bad = replace(LIVE_ROOM, status="flagged", rent=5000, step_free=False)
    result = check_eligibility(bad, replace(LEO_REQUEST, needs_step_free=True), already_swiped=True)
    assert result.failed == (eligibility.LISTING_NOT_LIVE, eligibility.BUDGET, eligibility.STEP_FREE,
                             eligibility.ALREADY_SWIPED)
    assert not result.partial_overlap  # only eligible pairs carry the warning


def test_advanced_deal_statuses():
    """R-HOLD-01: a deal at landlord approval or later takes the subletter off the market."""
    assert eligibility.has_advanced_deal(["matched", "landlord_approved"])
    assert eligibility.has_advanced_deal(["completed"])
    assert not eligibility.has_advanced_deal(["matched", "proposed", "roommates_approved",
                                              "landlord_pending", "cancelled"])


def test_eligibility_inputs_build_from_rows():
    listing = SimpleNamespace(status="live", rent=1150, start_date=LIVE_ROOM.start_date,
                              end_date=LIVE_ROOM.end_date, step_free=False, elevator=False,
                              neighborhood="Mission Hill")
    request = SimpleNamespace(start_date=LEO_REQUEST.start_date, end_date=LEO_REQUEST.end_date,
                              budget=1300, needs_step_free=False, free_text="anything")
    assert EligibilityListing.of(listing, landlord_verified=True) == LIVE_ROOM
    assert EligibilityRequest.of(request) == LEO_REQUEST


# --- Step 5: decks, reasons and fallback (core/matching.py, sections 11.1-11.5) ---------------

import json  # noqa: E402
import math  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from sqlmodel import select  # noqa: E402

from core import commute, config, matching, services  # noqa: E402
from core import db as db_module  # noqa: E402
from core.features import HouseholdAnswers, ListingFacts, SubletterProfile, pair_features  # noqa: E402
from core.models import Household, Listing, ListingStatus, ProfileAnswer, Request, Swipe, User  # noqa: E402
from factories import (  # noqa: E402
    LIVELY_HOUSEHOLD,
    SPRING,
    make_live_listing,
    make_sublessor,
    make_subletter,
    ok,
    submit_listing,
)


def _ids(deck):
    return [c.listing_id for c in deck.cards]


def test_TC_MATCH_01_deck_shows_only_eligible_rooms(world):
    """Section 11.1 at deck level: rooms that break the dates, the budget, the status (flagged,
    pending, blocked, rejected, held) or were already swiped never reach ranking."""
    nl = world.northline
    sam, ana, kim = make_sublessor("Sam"), make_sublessor("Ana"), make_sublessor("Kim")
    fenway = make_live_listing(sam, nl, place="Fenway", rent=1250)
    partial = make_live_listing(ana, nl, place="Allston", rent=1100, dates=(date(2027, 1, 3), date(2027, 5, 31)))
    too_expensive = make_live_listing(kim, nl, place="Back Bay", rent=1350)
    wrong_dates = make_live_listing(sam, nl, place="Somerville", rent=1000, dates=(date(2027, 5, 10), date(2027, 8, 20)))
    flagged = submit_listing(ana, nl[1], place="Fenway", rent=600).data["listing_id"]
    pending = submit_listing(kim, nl[1], place="Cambridgeport", rent=1000).data["listing_id"]
    blocked = submit_listing(kim, world.quick_keys[1], place="Allston", rent=1000).data["listing_id"]
    rejected_r = ok(submit_listing(sam, nl[1], place="Mission Hill", rent=1000))
    ok(services.landlord_decide_listing(rejected_r.data["approval_id"], nl[0], approve=False,
                                        reason=config.LANDLORD_REJECT_REASONS[1]))
    held = make_live_listing(ana, nl, place="Cambridgeport", rent=1050)
    with db_module.session_scope() as s:
        s.get(Listing, held).status = ListingStatus.ON_HOLD.value

    deck = matching.subletter_deck(world.leo)
    assert set(_ids(deck)) == {world.maya_listing, fenway, partial}
    assert not {too_expensive, wrong_dates, flagged, pending, blocked, rejected_r.data["listing_id"], held} & set(_ids(deck))
    scores = [c.match_score for c in deck.cards]
    assert scores == sorted(scores, reverse=True)
    (partial_card,) = [c for c in deck.cards if c.listing_id == partial]
    assert partial_card.warning and partial_card.warning.startswith("Partial date overlap: covers 83%")
    assert deck.failed_checks["over_budget"] >= 1 and deck.failed_checks["date_overlap_too_small"] >= 1

    ok(services.swipe_listing(world.leo, fenway, liked=False))
    assert fenway not in _ids(matching.subletter_deck(world.leo))  # already swiped


def test_TC_MATCH_01_step_free_need(world):
    """A step-free need is met only by a step-free entry or an elevator (blank facts don't count)."""
    nl = world.northline
    lift = make_live_listing(make_sublessor("Sam"), nl, place="Fenway", rent=1200, elevator=True)
    level = make_live_listing(make_sublessor("Ana"), nl, place="Allston", rent=1200, step_free=True)
    needs = make_subletter("Rowan", needs_step_free=True)
    assert set(_ids(matching.subletter_deck(needs))) == {lift, level}


def test_TC_MATCH_01_sublessor_deck(world):
    """The household's deck: eligible subletters it hasn't swiped, best first; Likes you lists
    those who liked the room."""
    deck = matching.sublessor_deck(world.maya_listing)
    assert [c.user_id for c in deck.cards] == [world.leo, world.jordan]  # Leo's answers match the household
    ok(services.swipe_subletter(world.maya, world.maya_listing, world.jordan, liked=False))
    assert [c.user_id for c in matching.sublessor_deck(world.maya_listing).cards] == [world.leo]
    ok(services.swipe_listing(world.leo, world.maya_listing, liked=True, note="Quiet, tidy, on co-op at a biotech."))
    (card,) = matching.likes_you_listing(world.maya_listing)
    assert card.user_id == world.leo and card.note == "Quiet, tidy, on co-op at a biotech."


def test_top_pick_stays_for_the_demo_day(world):
    """Section 11.4 / decision 7: once remembered, the top pick stays for the day; after it is
    swiped there is none until the next demo day."""
    other = make_live_listing(make_sublessor("Sam"), world.northline, place="Fenway", rent=1250)
    deck = matching.subletter_deck(world.leo)
    assert deck.top_pick_is_new and deck.cards[0].top_pick
    ok(services.remember_top_pick("subletter", world.leo, deck.top_pick_id))
    again = matching.subletter_deck(world.leo)
    assert again.top_pick_id == deck.top_pick_id and not again.top_pick_is_new
    ok(services.swipe_listing(world.leo, deck.top_pick_id, liked=False))
    assert matching.subletter_deck(world.leo).top_pick_id is None
    ok(services.advance_clock(days=1))
    assert matching.subletter_deck(world.leo).top_pick_id == other


# --- Reasons and watch-outs are true (R-ML-02) -------------------------------------------------


def _facts(listing_id: int, subletter_id: int) -> SimpleNamespace:
    """Recompute a pair's facts from the database, independently of matching.py."""
    with db_module.session_scope() as s:
        listing = s.get(Listing, listing_id)
        household = s.get(Household, listing_id)
        request = s.exec(select(Request).where(Request.subletter_id == subletter_id, Request.active == True)).one()  # noqa: E712
        answers = {a.question: a.answer for a in s.exec(select(ProfileAnswer).where(ProfileAnswer.user_id == subletter_id))}
        like = s.exec(select(Swipe).where(Swipe.from_user_id == subletter_id, Swipe.listing_id == listing_id)).first()
        liked_ids = {sw.listing_id for sw in s.exec(select(Swipe).where(Swipe.from_user_id == subletter_id,
                                                                        Swipe.liked == True))}  # noqa: E712
        names = {l.id: l.neighborhood for l in s.exec(select(Listing))}
    profile = SubletterProfile.of(request, answers)
    est = commute.estimate(listing.lat, listing.lon, profile.work_area)
    note = like.note if like is not None and like.liked else None
    f = pair_features(ListingFacts.of(listing), HouseholdAnswers.of(household), profile,
                      commute_min=est.minutes, note_present=bool(note and note.strip()))
    return SimpleNamespace(listing=listing, household=household, profile=profile, commute=est, f=f, note=note,
                           liked_ids=liked_ids, names=names)


def _pct(x: float) -> int:
    return math.floor(100 * x + 1e-9)


LABEL = config.ANSWER_LABELS
HOUSEHOLD_ALLOWED = {"date_overlap_frac", "coverage_frac", "bedtime_match", "cleanliness_diff", "guests_diff",
                     "noise_diff", "smoking_conflict", "pets_conflict", "note_present"}


def _check_reason(r, side: str, x: SimpleNamespace, card) -> None:
    f, p, h, l, s = x.f, x.profile, x.household, x.listing, side == "subletter"
    feat = r.feature
    if not s:
        assert feat in HOUSEHOLD_ALLOWED, r  # R-PRIV-01: no budget, work area or commute on the household side
    if feat == "cf":
        assert s and r.value in x.liked_ids and r.text == f"Because you liked the room in {x.names[r.value]}"
        assert card.scores["cf_weight"] >= config.CF_REASON_MIN_WEIGHT and card.scores["model_mode"] == "hybrid"
        assert card.scores["cf_score"] > card.scores["content_score"]
    elif feat == "date_overlap_frac":
        assert s and f[feat] >= config.PARTIAL_DATES_WATCHOUT_BELOW
        assert r.text == ("Covers your dates" if f[feat] >= 1 else f"Covers {_pct(f[feat])}% of your dates")
    elif feat == "coverage_frac":
        assert not s and f[feat] >= config.PARTIAL_DATES_WATCHOUT_BELOW
        assert r.text == ("Takes your whole sublet period" if f[feat] >= 1 else f"Takes {_pct(f[feat])}% of your sublet period")
    elif feat == "price_ratio":
        assert l.rent < p.budget and l.rent / p.budget < config.BUDGET_WATCHOUT_RATIO
        assert r.value == p.budget - l.rent and r.text == f"${p.budget - l.rent:,} under budget"
    elif feat == "commute_min":
        assert r.value == x.commute.minutes < config.WATCHOUT_COMMUTE_MIN
        assert r.text == f"{x.commute.minutes} min to {x.commute.work_area}"
    elif feat == "bedtime_match":
        assert p.bedtime == h.bedtime and r.text == "Same bedtime"
    elif feat == "cleanliness_diff":
        assert p.cleanliness == h.cleanliness and r.text == f"Both {LABEL['cleanliness'][p.cleanliness]}"
    elif feat == "guests_diff":
        assert p.guests == h.guests and r.text == f"Both have guests {LABEL['guests'][p.guests]}"
    elif feat == "noise_diff":
        assert p.noise == h.noise and r.text == config.NOISE_BOTH[p.noise]
    elif feat == "smoking_conflict":
        assert f[feat] == 0
        if s:
            assert (r.text, p.smoking, h.smoking_ok) in {("Smoke-free home", "no", False), ("Smoking OK here", "yes", True)}
        else:
            assert r.text.startswith({"no": "Non-smoker", "outside_only": "Smokes outside only", "yes": "Smoker"}[p.smoking])
    elif feat == "pets_conflict":
        assert f[feat] == 0
        if s:
            assert r.text == "Pets allowed" and p.pets == "has_pet" and h.pets_ok
        else:
            assert r.text == ("No pets" if p.pets == "none" else "Has a pet (you allow pets)")
    elif feat == "furnished_match":
        assert s and p.needs_furnished == "yes" and l.furnished and r.text == "Furnished"
    elif feat == "private_bath_match":
        assert s and p.wants_private_bath and l.private_bath and r.text == "Private bathroom"
    elif feat == "laundry_in_unit":
        assert s and l.laundry_in_unit and r.text == "In-unit laundry"
    elif feat == "note_present":
        assert not s and x.note and x.note.strip() and r.text == "Left a note with their like"
    else:
        raise AssertionError(f"unexpected reason {r}")


def _diff_text(title, q, side, p, h):
    sub, hh = getattr(p, q), getattr(h, q)
    theirs, yours = (hh, sub) if side == "subletter" else (sub, hh)
    return f"{title} ({LABEL[q][theirs]} vs {LABEL[q][yours]})"


def _check_watchout(r, side: str, x: SimpleNamespace) -> None:
    f, p, h, l, s = x.f, x.profile, x.household, x.listing, side == "subletter"
    feat = r.feature
    if not s:
        assert feat in HOUSEHOLD_ALLOWED, r
    if feat == "date_overlap_frac":
        assert f[feat] < config.PARTIAL_DATES_WATCHOUT_BELOW
        assert r.text == (f"Only covers {_pct(f[feat])}% of your dates" if s
                          else f"Your room covers {_pct(f[feat])}% of their dates")
    elif feat == "coverage_frac":
        assert not s and f[feat] < config.PARTIAL_DATES_WATCHOUT_BELOW
        assert r.text == f"Only takes {_pct(f[feat])}% of your sublet period"
    elif feat == "price_ratio":
        assert s and l.rent / p.budget >= config.BUDGET_WATCHOUT_RATIO and r.text == "Near the top of your budget"
    elif feat == "commute_min":
        assert s and r.value == x.commute.minutes >= config.WATCHOUT_COMMUTE_MIN
        assert r.text == f"{x.commute.minutes} min commute"
    elif feat == "bedtime_match":
        assert p.bedtime != h.bedtime and r.text == _diff_text("Different bedtimes", "bedtime", side, p, h)
    elif feat == "cleanliness_diff":
        assert p.cleanliness != h.cleanliness and r.text == _diff_text("Different tidiness", "cleanliness", side, p, h)
    elif feat == "guests_diff":
        assert p.guests != h.guests and r.text == _diff_text("Different guest habits", "guests", side, p, h)
    elif feat == "noise_diff":
        assert p.noise != h.noise and r.text == _diff_text("Different noise levels", "noise", side, p, h)
    elif feat == "smoking_conflict":
        assert f[feat] == 1 and r.text == "Smoking conflict"
        assert (p.smoking == "yes" and not h.smoking_ok) or (p.smoking == "no" and h.smoking_ok)
    elif feat == "pets_conflict":
        assert p.pets == "has_pet" and not h.pets_ok
        assert r.text == ("No pets allowed" if s else "Has a pet (your household: no pets)")
    elif feat == "furnished_match":
        assert s and f[feat] == 0
        assert r.text == ("Furnished not listed" if p.needs_furnished == "yes" else "Comes furnished (you asked for unfurnished)")
    elif feat == "private_bath_match":
        assert s and p.wants_private_bath and not l.private_bath and r.text == "Private bathroom not listed"
    elif feat == "laundry_in_unit":
        assert s and not l.laundry_in_unit and r.text == "In-unit laundry not listed"
    else:
        raise AssertionError(f"unexpected watch-out {r}")


def _pool_people(pool) -> list[int]:
    """Background subletters (with CF history) plus three fresh profiles with mixed answers and needs."""
    rng = np.random.default_rng(config.SEED)
    fresh = []
    for i, period in enumerate(config.CO_OP_PERIODS):
        answers = {q: str(rng.choice(choices)) for q, choices in config.SUBLETTER_QUESTIONS.items()}
        fresh.append(make_subletter(config.AUDIENCE_NAMES[i], dates=(period.start, period.end), budget=1700,
                                    work_area=["seaport", "harvard_square", "longwood"][i], answers=answers,
                                    needs_furnished=["yes", "no", "any"][i], wants_private_bath=bool(i % 2 == 0)))
    return sorted(pool["background"].values())[:12] + fresh


@pytest.mark.parametrize("mode", ["hybrid", "content", "rules"])
def test_TC_EXPL_reasons_and_watchouts_are_true(pool, mode):
    """TC-EXPL-01 and TC-EXPL-02: every reason and watch-out on both decks, in every ranking mode,
    states a fact that the data confirms (R-ML-02), checked against facts recomputed here. Also:
    2-3 reasons and at most 2 watch-outs on subletter cards, commute always shown there, and no
    budget, work area or commute on the household side (R-PRIV-01)."""
    ok(services.set_model_mode(mode))
    people = _pool_people(pool)
    checked = no_watchouts = short = 0
    for uid in people:
        deck = matching.subletter_deck(uid)
        assert deck.mode == mode  # a background subletter may have swiped every room open to them
        for card in deck.cards:
            x = _facts(card.listing_id, uid)
            # 2-3 reasons when the facts allow; fewer only when no other favorable fact holds (never invented)
            assert 1 <= len(card.reasons) <= config.MAX_REASONS, card.reasons
            if len(card.reasons) < config.MIN_REASONS:
                short += 1
                assert all(matching.favorable(feat, "subletter", x.f, _input(x)) is None
                           for feat in x.f if feat not in {r.feature for r in card.reasons})
            assert len(card.watchouts) <= config.MAX_WATCHOUTS
            assert "commute_min" in {r.feature for r in card.reasons + card.watchouts}
            assert len({r.feature for r in card.reasons + card.watchouts}) == len(card.reasons) + len(card.watchouts)
            for r in card.reasons:
                _check_reason(r, "subletter", x, card)
            for w in card.watchouts:
                _check_watchout(w, "subletter", x)
            checked += 1
            no_watchouts += not card.watchouts
    with db_module.session_scope() as s:
        rooms = [l.id for l in s.exec(select(Listing).where(Listing.status == "live").order_by(Listing.id).limit(15))]
    for lid in rooms:
        for card in matching.sublessor_deck(lid).cards:
            x = _facts(lid, card.user_id)
            assert len(card.reasons) <= config.MAX_REASONS and len(card.watchouts) <= config.MAX_WATCHOUTS
            for r in card.reasons:
                _check_reason(r, "household", x, card)
            for w in card.watchouts:
                _check_watchout(w, "household", x)
            checked += 1
    assert checked > 300
    print(f"{mode}: {checked} cards checked; subletter cards with fewer than {config.MIN_REASONS} reasons: "
          f"{short}; with no watch-out: {no_watchouts}")


def _input(x: SimpleNamespace) -> matching.PairInput:
    return matching.PairInput(x.profile, ListingFacts.of(x.listing), HouseholdAnswers.of(x.household), x.commute)


def test_TC_CF_02_deck_reranks(pool, generated):
    """Section 17, deck level: after a fresh subletter likes 3 rooms of one neighborhood cluster,
    the rooms CF finds most similar to them move up the deck (their mean position among the
    remaining cards improves). One trial per hidden spring cluster with at least 6 rooms.

    Also printed, not asserted: how far the cluster's other rooms move. That lift is small on this
    data (step 4 found CF's cluster signal weak and uneven by period); it is reported in TRACE.md."""
    out, _ = generated
    truth = json.loads((out / "hidden_truth.json").read_text(encoding="utf-8"))
    cluster_of = {int(k): v for k, v in truth["room_clusters"].items()}
    pool_of = {lid: pid for pid, lid in pool["listing_by_pool"].items()}
    position = lambda order, lid: order.index(lid) / (len(order) - 1)  # noqa: E731
    similar_lifts, cluster_lifts = [], []
    for i, cluster in enumerate(sorted(set(cluster_of.values()))):
        uid = make_subletter(f"Tester{chr(65 + i)}", dates=(date(2027, 1, 4), date(2027, 6, 26)), budget=2200,
                             answers=dict(config.DEFAULT_SUBLETTER_ANSWERS))
        before = _ids(matching.subletter_deck(uid))
        inside = [lid for lid in before if cluster_of[pool_of[lid]] == cluster]
        if len(inside) < 6:
            continue
        liked = inside[1:4]
        rest = [lid for lid in before if lid not in liked]
        with db_module.session_scope() as s:
            cf_model = matching.get_cf_state(s, matching.get_models()).model
        def sim(lid: int) -> float:  # 0 for a room nobody has swiped (no CF history, R-ML-03)
            if pool_of[lid] not in cf_model.index:
                return 0.0
            row = cf_model.similarity[cf_model.index[pool_of[lid]]]
            return float(sum(row[cf_model.index[pool_of[x]]] for x in liked if pool_of[x] in cf_model.index))

        similar = sorted(rest, key=sim, reverse=True)[:5]
        for lid in liked:
            ok(services.swipe_listing(uid, lid, liked=True))
        after = _ids(matching.subletter_deck(uid))
        assert sorted(after) == sorted(rest)
        similar_lifts.append(float(np.mean([position(rest, t) - position(after, t) for t in similar])))
        others = [lid for lid in inside if lid not in liked]
        cluster_lifts.append(float(np.mean([position(rest, t) - position(after, t) for t in others])))
    assert len(similar_lifts) >= 3
    assert all(l > 0 for l in similar_lifts), similar_lifts
    print("similar-room lifts:", [round(l, 3) for l in similar_lifts],
          "| hidden-cluster lifts:", [round(l, 3) for l in cluster_lifts])


# --- Fallback (R-ML-01) ---------------------------------------------------------------------


class _Exploding:
    def predict(self, *args, **kwargs):
        raise RuntimeError("model failed")


def test_RT_ML_01_fallback(world, tmp_path, monkeypatch):
    """R-ML-01: content mode from the switch or without CF calibration; rules mode from the switch,
    with a model file missing or broken, or when a model fails while predicting. Every deck says
    which mode ranked it and still has cards."""
    def labels():
        sub, hh = matching.subletter_deck(world.leo), matching.sublessor_deck(world.maya_listing)
        assert sub.cards and hh.cards
        assert sub.mode_label == hh.mode_label
        return sub.mode_label

    assert labels() == "Ranked by: hybrid model"
    ok(services.set_model_mode("content"))
    assert labels() == "Ranked by: content model"
    ok(services.set_model_mode("rules"))
    assert labels() == "Ranked by: rules (model unavailable)"
    ok(services.set_model_mode("hybrid"))

    monkeypatch.setattr(config, "CF_CALIBRATION", tmp_path / "missing.json")
    assert labels() == "Ranked by: content model"  # CF off
    monkeypatch.setattr(config, "CONTENT_A_MODEL", tmp_path / "missing.txt")
    assert labels() == "Ranked by: rules (model unavailable)"  # models missing
    broken = tmp_path / "broken.txt"
    broken.write_text("not a model", encoding="utf-8")
    monkeypatch.setattr(config, "CONTENT_A_MODEL", broken)
    assert labels() == "Ranked by: rules (model unavailable)"
    assert matching.get_models().problem

    monkeypatch.setattr(config, "CONTENT_A_MODEL", config.CONTENT_B_MODEL.with_name("content_a.txt"))
    monkeypatch.setattr(config, "CF_CALIBRATION", config.CONTENT_B_MODEL.with_name("cf_calibration.json"))
    assert labels() == "Ranked by: hybrid model"  # files back: hybrid again
    models = matching.get_models()
    failing = matching.Models(_Exploding(), models.booster_b, models.calibration, ())
    deck = matching.subletter_deck(world.leo, models=failing)
    assert deck.mode_label == "Ranked by: rules (model unavailable)" and deck.cards
    assert all(c.scores["model_mode"] == "rules" for c in deck.cards)


def test_rules_mode_scores_are_the_rule_score(world):
    """Rules mode ranks by the section 11.2 rule score and its reasons come from its components."""
    from core import rules

    ok(services.set_model_mode("rules"))
    (card,) = [c for c in matching.subletter_deck(world.leo).cards]
    x = _facts(card.listing_id, world.leo)
    assert card.match_score == pytest.approx(rules.rule_score(x.f).total)


# --- PR #5 review fixes ------------------------------------------------------------------------


def test_contrast_pair_scores_count_the_audience_like_notes(pool):
    """Section 11.6: a room the audience liked with a note keeps that note in the picker's score
    (model B reads note_present), so the pair's numbers equal what pair_score / the spotlight show."""
    from core import db, services
    from factories import ok

    uid = ok(services.create_audience_profile(
        "Quinn", config.AUDIENCE_DEFAULT_EMAIL, period_key="spring_2027", budget=1600,
        work_area="kendall_square", answers=dict(config.DEFAULT_SUBLETTER_ANSWERS))).data["user_id"]
    top = matching.subletter_deck(uid).cards[0].listing_id
    ok(services.swipe_listing(uid, top, liked=True, note="Quiet, tidy, on co-op nearby."))
    pair = matching.pick_contrast_pair(uid)
    assert pair.a_listing_id == top
    with db.session_scope() as s:
        a = matching.pair_score(uid, pair.a_listing_id, session=s)
        b = matching.pair_score(uid, pair.b_listing_id, session=s)
    assert a.features["note_present"] == 1
    assert (pair.a_score, pair.b_score) == (pytest.approx(a.match), pytest.approx(b.match))


def test_cf_state_is_rebuilt_after_a_reset(world):
    """A reset reuses swipe ids, so the CF cache keys on the reset generation as well: the same
    swipe count and max id after a reset never return the previous scenario's history."""
    from core import db

    models = matching.get_models()
    with db.session_scope() as s:
        before = matching.get_cf_state(s, models)
        assert matching.get_cf_state(s, models) is before  # cached while nothing changes
    db.reset_db()
    with db.session_scope() as s:
        assert matching.get_cf_state(s, models) is not before


def test_contrast_a_prefers_a_real_room_within_005():
    """Section 11.6 / decision B2: a real room within CONTRAST_REAL_A_WITHIN of a synthetic top
    room is A when the gap rule holds for it; otherwise A is the top room."""
    from core import matching

    card = lambda lid, score: SimpleNamespace(listing_id=lid, match_score=score)  # noqa: E731
    src = lambda **kinds: {lid: SimpleNamespace(source=k) for lid, k in  # noqa: E731
                           ((int(n[1:]), v) for n, v in kinds.items())}
    cards = [card(1, 0.80), card(2, 0.77), card(3, 0.74), card(4, 0.30)]
    listings = src(l1="synthetic", l2="synthetic", l3="scraped", l4="scraped")
    assert matching._contrast_a(cards, cards, listings).listing_id == 1  # 3 is 0.06 below: too far
    listings = src(l1="synthetic", l2="scraped", l3="scraped", l4="scraped")
    assert matching._contrast_a(cards, cards, listings).listing_id == 2  # the best real room within 0.05
    assert matching._contrast_a(cards, cards, src(l1="scraped", l2="scraped", l3="scraped", l4="x")).listing_id == 1
    low_gap = [card(1, 0.60), card(2, 0.57), card(4, 0.29)]  # 0.57 - 0.29 < 0.30: the gap rule fails for 2
    assert matching._contrast_a(low_gap, low_gap, listings).listing_id == 1
    assert matching._contrast_a([], cards, listings) is None
