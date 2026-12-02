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
