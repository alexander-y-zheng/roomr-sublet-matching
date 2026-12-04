"""Live-demo tests (section 16.1).

Step 1 checks the inputs the live audience form is built from: the work areas and the fixed
choices in config. Step 3 adds the eligibility half of the coverage guarantee (TC-LIVE-01,
decision F). Step 5 adds the full coverage test (both halves, through the app's scoring), the
contrast pair (TC-LIVE-02) and the deck learning from swipes (L5).
"""

import csv
import math
import re
from datetime import date

import pandas as pd

from core import config
from core.eligibility import EligibilityListing, EligibilityRequest, check_eligibility

# Section 6.2.
EXPECTED_WORK_AREAS = {
    "Kendall Square", "Longwood Medical Area", "Seaport", "Back Bay",
    "Downtown/Financial District", "Fenway", "Harvard Square", "Davis Square",
    "Northeastern campus", "Waltham",
}
DOWNTOWN_CROSSING = (42.35588, -71.059978)  # data/reference/mbta_stations.csv
BOSTON_AREA_MILES = 15  # the scraped data's in_boston_area radius (section 6.1)


def _miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(h))


def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_work_areas_match_section_6_2():
    rows = _read_csv(config.WORK_AREAS_CSV)
    assert list(rows[0]) == ["key", "name", "lat", "lon"]
    assert {r["name"] for r in rows} == EXPECTED_WORK_AREAS
    keys = [r["key"] for r in rows]
    assert len(set(keys)) == len(keys) == len(EXPECTED_WORK_AREAS)
    assert all(re.fullmatch(r"[a-z][a-z_]*", k) for k in keys)


def test_work_areas_are_in_the_boston_area():
    for row in _read_csv(config.WORK_AREAS_CSV):
        point = (float(row["lat"]), float(row["lon"]))
        assert _miles(point, DOWNTOWN_CROSSING) <= BOSTON_AREA_MILES, row["name"]


def test_northeastern_work_area_matches_the_campus_reference():
    campus = next(r for r in _read_csv(config.CAMPUSES_CSV) if r["campus_key"] == "northeastern")
    area = next(r for r in _read_csv(config.WORK_AREAS_CSV) if r["key"] == "northeastern")
    assert _miles((float(area["lat"]), float(area["lon"])),
                  (float(campus["lat"]), float(campus["lon"]))) < 0.1


def test_live_form_offers_only_fixed_values():
    """L3: the live form only offers allowed values (section 7)."""
    assert [(p.start, p.end) for p in config.CO_OP_PERIODS] == [
        (date(2027, 1, 4), date(2027, 6, 26)),
        (date(2027, 5, 10), date(2027, 8, 20)),
        (date(2027, 7, 6), date(2027, 12, 18)),
    ]
    budgets = list(range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP))
    assert (budgets[0], budgets[-1], len(budgets)) == (1000, 2200, 25)
    assert len(set(config.AUDIENCE_NAMES)) == len(config.AUDIENCE_NAMES) == 8
    assert config.AUDIENCE_DEFAULT_EMAIL.endswith(config.SCHOOL_EMAIL_SUFFIX)
    assert config.LIVE_FORM_OFFERS_STEP_FREE is False  # decision B
    for question, answer in config.DEFAULT_SUBLETTER_ANSWERS.items():
        assert answer in config.SUBLETTER_QUESTIONS[question]
    assert set(config.DEFAULT_SUBLETTER_ANSWERS) == set(config.SUBLETTER_QUESTIONS)


def test_TC_LIVE_01_coverage_eligibility(generated):
    """Section 16.3, eligibility half (step 3 checkpoint, decision F): every CO_OP_PERIOD x budget
    step has at least MIN_ELIGIBLE eligible live rooms, after removing the rooms section 15.2
    shows as not live. Work area does not affect eligibility. The live form has no step-free need
    (decision B), so the request has none."""
    out, _ = generated
    pool = pd.read_csv(out / "listings.csv", dtype={"zip": str}, parse_dates=["start_date", "end_date"])
    assert (pool["demo_status"] != "live").sum() == config.N_BACKGROUND_NOT_LIVE
    live = [
        EligibilityListing(status="live", landlord_verified=True, rent=int(r.rent),
                           start_date=r.start_date.date(), end_date=r.end_date.date(),
                           step_free=bool(r.step_free), elevator=bool(r.elevator))
        for r in pool[pool["demo_status"] == "live"].itertuples()
    ]
    counts = {}
    for period in config.CO_OP_PERIODS:
        for budget in range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP):
            request = EligibilityRequest(period.start, period.end, budget, needs_step_free=False)
            counts[(period.key, budget)] = sum(check_eligibility(l, request).ok for l in live)
    assert len(counts) == len(config.CO_OP_PERIODS) * 25
    short = {cell: n for cell, n in counts.items() if n < config.MIN_ELIGIBLE}
    assert short == {}, f"cells under MIN_ELIGIBLE: {short}"


# --- Step 5: the live demo through the app's scoring code (sections 11.4, 11.6, 16.1, 16.3) ---

import statistics  # noqa: E402
import time  # noqa: E402
from collections import defaultdict  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from core import matching, services  # noqa: E402
from core.features import HouseholdAnswers, ListingFacts, SubletterProfile  # noqa: E402
from core.models import ModelMode  # noqa: E402


def _coverage_cells():
    """Section 16.3: every period x budget step x work area with the default answers and the
    live form's default needs, then COVERAGE_RANDOM_HABIT_COMBOS random answer sets, each with
    its own random period, budget step, work area and live-form needs (step 5 decision 8)."""
    budgets = list(range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP))
    areas = sorted(matching.commute_module.work_areas())
    cells = []
    for period in config.CO_OP_PERIODS:
        for budget in budgets:
            for area in areas:
                cells.append(((period.key, budget, area, "default"),
                              SubletterProfile(period.start, period.end, budget, area, "any", False,
                                               **config.DEFAULT_SUBLETTER_ANSWERS)))
    rng = np.random.default_rng(config.SEED)
    for i in range(config.COVERAGE_RANDOM_HABIT_COMBOS):
        period = config.CO_OP_PERIODS[int(rng.integers(len(config.CO_OP_PERIODS)))]
        budget, area = int(rng.choice(budgets)), str(rng.choice(areas))
        answers = {q: str(rng.choice(choices)) for q, choices in config.SUBLETTER_QUESTIONS.items()}
        furnished, bath = str(rng.choice(config.NEEDS_FURNISHED)), bool(rng.integers(2))
        cells.append(((period.key, budget, area, f"random {i}"),
                      SubletterProfile(period.start, period.end, budget, area, furnished, bath, **answers)))
    return cells


_COVERAGE: dict = {}


def _coverage(generated) -> dict:
    """Score every section 16.3 cell once (shared by the two TC_LIVE_01 tests): returns each cell's
    profile, eligible-room count and contrast gap (best minus worst match)."""
    if _COVERAGE:
        return _COVERAGE
    out, _ = generated
    pool = pd.read_csv(out / "listings.csv", dtype={"zip": str}, keep_default_na=False)
    live = [r for r in pool.to_dict("records") if r["demo_status"] == "live"]
    rooms = []
    for r in live:
        facts = ListingFacts.from_record(r)
        rooms.append((EligibilityListing(status="live", landlord_verified=True, rent=facts.rent,
                                         start_date=facts.start_date, end_date=facts.end_date,
                                         step_free=str(r["step_free"]) == "True", elevator=str(r["elevator"]) == "True"),
                      facts, HouseholdAnswers.from_record(r)))
    models = matching.get_models()
    mode = matching.effective_mode(ModelMode.HYBRID, models)
    assert mode == ModelMode.HYBRID  # the live demo ranks with the hybrid model

    cells = _coverage_cells()
    assert len(cells) == len(config.CO_OP_PERIODS) * 25 * 10 + config.COVERAGE_RANDOM_HABIT_COMBOS
    rows, owner = [], []
    for i, (_, profile) in enumerate(cells):
        request = EligibilityRequest(profile.start_date, profile.end_date, profile.budget, needs_step_free=False)
        for el, facts, household in rooms:
            if check_eligibility(el, request).ok:
                rows.append(matching.PairInput(profile, facts, household,
                                               matching.commute_for(facts.lat, facts.lon, profile.work_area)))
                owner.append(i)
    scores = matching.score_rows(rows, models, mode)  # no CF state: w = 0
    assert scores and all(s.mode == ModelMode.HYBRID and s.w == 0 for s in scores)
    by_cell = defaultdict(list)
    for i, s in zip(owner, scores):
        by_cell[i].append(s.match)

    for i, (label, profile) in enumerate(cells):
        m = by_cell[i]
        _COVERAGE[label] = (profile, len(m), (max(m) - min(m)) if m else 0.0)
    return _COVERAGE


def _report(cells: dict, name: str) -> tuple[dict, dict]:
    short = {label: n for label, (_, n, _) in cells.items() if n < config.MIN_ELIGIBLE}
    small = {label: round(g, 3) for label, (_, _, g) in cells.items() if g < config.CONTRAST_MIN_GAP}
    gaps = [g for _, _, g in cells.values()]
    print(f"coverage ({name}): {len(cells)} cells, eligible rooms min {min(n for _, n, _ in cells.values())}, "
          f"gap min {min(gaps):.3f} / median {statistics.median(gaps):.3f}, {len(small)} under the gap")
    return short, small


def test_TC_LIVE_01_coverage(generated):
    """Section 16.3 through matching.score_rows (the scoring the decks use) with no swipe history,
    as a fresh live profile has. This test: every cell (grid and random habits) has at least
    MIN_ELIGIBLE eligible live rooms, and every period x budget step x work area cell with the
    default answers has a contrast pair (best minus worst match) of at least CONTRAST_MIN_GAP."""
    cells = _coverage(generated)
    assert len(cells) == len(config.CO_OP_PERIODS) * 25 * 10 + config.COVERAGE_RANDOM_HABIT_COMBOS
    short, _ = _report(cells, "all")
    assert short == {}, f"cells under MIN_ELIGIBLE: {short}"
    grid = {label: v for label, v in cells.items() if label[3] == "default"}
    _, small = _report(grid, "default answers")
    assert small == {}, f"{len(small)} default-answer cells with a contrast gap under CONTRAST_MIN_GAP: {small}"


# Known residual, accepted 2026-12-03 (best demo: options (a) + (iii), then (i); re-picked after
# Part 0 A priced every room to pass R-FLAG-01): after the smoking-and-pets households and the 18
# synthetic gap top-ups, these random habit cells (budgets of $1,000-1,150, two of them Waltham)
# have a contrast gap under CONTRAST_MIN_GAP; the picker returns its widest pair with a warning.
# Each is a strict xfail, so it is noticed if it starts passing, and every other cell is an
# ordinary assertion, so a new failing cell fails the suite.
ACCEPTED_GAP_CELLS = {
    ("spring_2027", 1000, "waltham", "random 192"),
    ("summer_2027", 1000, "northeastern", "random 99"),
    ("summer_2027", 1150, "waltham", "random 78"),
}
_RANDOM_LABELS = [label for label, _ in _coverage_cells() if label[3] != "default"]


@pytest.mark.parametrize("label", [
    pytest.param(label, id=label[3].replace(" ", "_"),
                 marks=[pytest.mark.xfail(strict=True, reason="accepted residual cell (ACCEPTED_GAP_CELLS)")]
                 if label in ACCEPTED_GAP_CELLS else [])
    for label in _RANDOM_LABELS
])
def test_TC_LIVE_01_coverage_random_habits(generated, label):
    """Section 16.3, contrast-gap half, one test per random habit combination (step 5 decision 8)."""
    assert len(_RANDOM_LABELS) == config.COVERAGE_RANDOM_HABIT_COMBOS
    profile, _, gap = _coverage(generated)[label]
    assert gap >= config.CONTRAST_MIN_GAP, (
        f"{label}: gap {gap:.3f} under CONTRAST_MIN_GAP (smoking {profile.smoking}, pets {profile.pets})")


def _audience(period_key="spring_2027", budget=1600, work_area="kendall_square", answers=None, name="Quinn"):
    from factories import ok

    return ok(services.create_audience_profile(
        name, config.AUDIENCE_DEFAULT_EMAIL, period_key=period_key, budget=budget, work_area=work_area,
        answers=answers or dict(config.DEFAULT_SUBLETTER_ANSWERS))).data["user_id"]


def test_TC_LIVE_02_contrast_pair(pool):
    """Section 11.6: two listings eligible from the household side, A above B, the gap rule
    respected, A not a room the audience passed; saving it points the sublessor and landlord windows
    at A's people, and both spotlights show the same scores the pair was picked on (L7-L9)."""
    from core import db
    from core.models import Role, SettingKey, suggested_persona_key
    from factories import ok

    uid = _audience()
    deck = matching.subletter_deck(uid)
    ok(services.swipe_listing(uid, deck.cards[0].listing_id, liked=False))  # the best room, passed
    ok(services.swipe_listing(uid, deck.cards[1].listing_id, liked=True))
    pair = matching.pick_contrast_pair(uid)
    assert pair is not None and pair.a_listing_id != deck.cards[0].listing_id
    assert pair.a_score > pair.b_score
    assert (pair.gap >= config.CONTRAST_MIN_GAP) == (pair.warning is None)
    for lid in (pair.a_listing_id, pair.b_listing_id):
        with db.session_scope() as s:
            assert matching.eligibility_for(uid, lid, matching.HOUSEHOLD, session=s).ok

    saved = ok(services.save_contrast_pair(uid))
    assert saved.data["pair"] == pair
    with db.session_scope() as s:
        assert db.get_setting(s, SettingKey.CONTRAST_A_LISTING) == str(pair.a_listing_id)
        assert db.get_setting(s, SettingKey.CONTRAST_B_LISTING) == str(pair.b_listing_id)
        assert db.get_setting(s, suggested_persona_key(Role.SUBLESSOR)) == str(pair.a_sublessor_id)
        assert db.get_setting(s, suggested_persona_key(Role.LANDLORD)) == str(pool["landlord_user_id"])

    spot_a, spot_b = matching.spotlight(pair.a_listing_id), matching.spotlight(pair.b_listing_id)
    assert spot_a.eligible and spot_b.eligible
    assert spot_a.card.match_score == pytest.approx(pair.a_score)  # the same number in both windows
    assert spot_b.card.match_score == pytest.approx(pair.b_score)
    assert spot_a.message == f"Ranked #{spot_a.rank} of {spot_a.of} for this room"
    print(f"contrast: {pair.summary}; A rank {spot_a.rank}/{spot_a.of}, B rank {spot_b.rank}/{spot_b.of}")


def test_TC_LIVE_02_b_ranks_the_profile_low(pool):
    """Pre-step-7 Part 0 B (L9): among rooms that give a gap of at least CONTRAST_MIN_GAP, B is the
    lowest-scoring one whose household list has the profile in its bottom half; with none, B is the
    lowest-scoring room (section 11.6). The pair's rank is what B's spotlight shows. One fresh
    profile per co-op period."""
    for k, period in enumerate(config.CO_OP_PERIODS):
        uid = _audience(period_key=period.key, budget=1300, name=config.AUDIENCE_NAMES[k])
        cards = matching.subletter_deck(uid).cards  # no swipes yet: the picker's rooms, best first
        pair = matching.pick_contrast_pair(uid)
        a = next(c for c in cards if c.listing_id == pair.a_listing_id)
        if a.listing_id != cards[0].listing_id:  # decision B2: a real room close to a synthetic top room
            real = config.SYNTHETIC_REAL_FACTS_BADGE
            assert cards[0].badge != real and a.badge == real
            assert cards[0].match_score - a.match_score <= config.CONTRAST_REAL_A_WITHIN
            assert all(c.badge != real for c in cards if c.match_score > a.match_score)
        spot = matching.spotlight(pair.b_listing_id)
        assert (spot.rank, spot.of) == (pair.b_rank, pair.b_of)
        lower = [c for c in cards if c.match_score < pair.b_score]
        if matching.in_bottom_half(pair.b_rank, pair.b_of):
            assert pair.gap >= config.CONTRAST_MIN_GAP
            for c in lower:  # no lower-scoring room has the profile in its bottom half
                s = matching.spotlight(c.listing_id)
                assert not matching.in_bottom_half(s.rank, s.of), (period.key, c.listing_id)
        else:
            assert lower == [] and pair.b_listing_id == cards[-1].listing_id
        print(f"{period.key}: {pair.summary}; B rank {pair.b_rank}/{pair.b_of}")


def test_in_bottom_half():
    assert [r for r in range(1, 15) if matching.in_bottom_half(r, 14)] == list(range(8, 15))
    assert [r for r in range(1, 16) if matching.in_bottom_half(r, 15)] == list(range(9, 16))
    assert not matching.in_bottom_half(1, 1) and matching.in_bottom_half(2, 2)


def test_TC_LIVE_02_without_a_gap_warns(world):
    """If no pair reaches CONTRAST_MIN_GAP, the picker still returns the widest pair, with a warning."""
    from factories import make_live_listing, make_sublessor

    make_live_listing(make_sublessor("Sam"), world.northline, place="Fenway", rent=1150)
    pair = matching.pick_contrast_pair(world.leo)
    assert pair is not None and pair.gap < config.CONTRAST_MIN_GAP and pair.warning


def test_L5_deck_learns_from_swipes(pool):
    """L5: a fresh audience profile swipes 8 times (5 likes, 3 passes, top card each time). After
    each swipe the counter rises by one, the CF weight bar grows, the remaining cards are re-scored
    and re-ordered, and by swipe 8 at least one card says "Because you liked the room in ...".
    Checked for one profile per co-op period. Also times each re-score after a swipe."""
    timings = []
    for k, period in enumerate(config.CO_OP_PERIODS):
        uid = _audience(period_key=period.key, budget=1600, name=config.AUDIENCE_NAMES[k])
        deck = matching.subletter_deck(uid)
        assert deck.mode_label == "Ranked by: hybrid model" and deck.n_swipes == 0 and deck.cf_weight == 0
        reorders, cf_by = 0, None
        for i in range(8):
            liked = i not in (1, 4, 6)
            top, rest = deck.cards[0], deck.cards[1:]
            assert services.swipe_listing(uid, top.listing_id, liked=liked).ok
            start = time.perf_counter()
            new = matching.subletter_deck(uid)
            timings.append(1000 * (time.perf_counter() - start))
            assert new.n_swipes == i + 1 and new.cf_weight > deck.cf_weight
            assert new.cf_weight == pytest.approx((i + 1) / (i + 1 + config.CF_K))
            assert {c.listing_id for c in new.cards} == {c.listing_id for c in rest}
            old_scores = {c.listing_id: c.match_score for c in rest}
            assert any(abs(c.match_score - old_scores[c.listing_id]) > 1e-9 for c in new.cards)  # re-scored
            reorders += [c.listing_id for c in new.cards] != [c.listing_id for c in rest]
            if cf_by is None and any(r.feature == "cf" for c in new.cards for r in c.reasons):
                cf_by = i + 1
            deck = new
        assert reorders >= 6, (period.key, reorders)  # the order moves after (almost) every swipe
        assert cf_by is not None and cf_by <= 8, period.key
        print(f"L5 {period.key}: re-ordered after {reorders}/8 swipes; first CF reason at swipe {cf_by}")
    print(f"re-score after a swipe: median {statistics.median(timings):.0f} ms, max {max(timings):.0f} ms "
          f"(target {config.RESCORE_TARGET_MS} ms)")
    assert statistics.median(timings) < config.RESCORE_TARGET_MS
