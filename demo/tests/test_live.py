"""Live-demo tests (section 16.1).

Step 1 checks the inputs the live audience form is built from: the work areas and the fixed
choices in config. Step 3 adds the eligibility half of the coverage guarantee (TC-LIVE-01,
decision F). The contrast-gap half and the contrast pair (TC-LIVE-02) arrive with matching in
step 5.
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
