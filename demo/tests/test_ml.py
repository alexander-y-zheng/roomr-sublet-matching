"""Training-data generator tests (CLAUDE.md section 12.2, step 3) and model tests (sections
12.3-12.5, step 4).

Every test that needs data uses one generator run (the `generated` fixture in conftest.py) and
one training run (`trained`), and skips when the frozen snapshot is absent. The CF mechanism
tests use hand-made swipes and always run.
"""

import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from core import config, rules, snapshot
from test_privacy import is_protected

CSV_NAMES = ("listings.csv", "users.csv", "swipes.csv", "outcomes.csv")
GENERATOR = Path("ml") / "generate_training_data.py"
# Words that would mean a hidden preference leaked into a CSV column (section 12.2 step 8).
HIDDEN_WORDS = ("persona", "tolerance", "cliff", "pickiness", "taste", "cluster", "favourite",
                "disliked", "hard_no", "avoider", "utility", "offset")


def _read(out: Path, name: str) -> pd.DataFrame:
    """Read a generated CSV as text, so the checks see exactly what was written."""
    return pd.read_csv(out / name, dtype=str, keep_default_na=False)


def _python_files() -> list[Path]:
    skip = {".venv", "venv", "__pycache__", ".pytest_cache"}
    return [p for p in config.DEMO_DIR.rglob("*.py") if not skip & set(p.relative_to(config.DEMO_DIR).parts)]


def test_only_the_generator_imports_generator_config():
    """Section 12.2 step 8: the models must recover the hidden preferences without seeing them.
    Checked on the import statements of every .py file under demo/, tests included."""
    importers = set()
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
            if any(n.split(".")[-1] == "generator_config" for n in names):
                importers.add(path.relative_to(config.DEMO_DIR))
    assert sorted(importers) == [GENERATOR]


def test_generator_is_byte_identical(generated, tmp_path):
    """Two runs with the fixed seed write the same bytes (CSVs and data card)."""
    from ml import generate_training_data as gen

    first, _ = generated
    gen.generate(tmp_path, tmp_path / "DATA_CARD.md")
    for name in (*CSV_NAMES, "hidden_truth.json", "DATA_CARD.md"):
        assert (first / name).read_bytes() == (tmp_path / name).read_bytes(), name


def test_committed_data_card_matches_the_generator(generated):
    """ml/DATA_CARD.md is generated: the committed copy must be what the generator writes now."""
    out, _ = generated
    committed = config.DEMO_DIR / "ml" / "DATA_CARD.md"
    assert committed.read_bytes() == (out / "DATA_CARD.md").read_bytes(), \
        "ml/DATA_CARD.md is stale: rerun python -m ml.generate_training_data"


def test_RT_FAIR_01_generated_columns(generated):
    """No protected attribute, scraped identifier or hidden preference in any generated column."""
    out, _ = generated
    for name in CSV_NAMES:
        columns = list(_read(out, name).columns)
        assert [c for c in columns if is_protected(c)] == [], name
        assert set(columns).isdisjoint(config.DROP_ON_LOAD), name
        assert set(columns).isdisjoint(config.NEVER_SHOW_COLUMNS), name
        assert [c for c in columns if any(w in c.lower() for w in HIDDEN_WORDS)] == [], name


def test_everything_is_synthetic(generated):
    """R-DATA-02: every generated row carries synthetic=True."""
    out, _ = generated
    for name in CSV_NAMES:
        assert (_read(out, name)["synthetic"] == "True").all(), name


def test_generated_text_is_templates_only(generated):
    """R-DATA-01 and R-FLAG-01: descriptions and notes come from templates, never scraped text;
    no like note asks for off-platform payment; notes stay within the like-note limit and appear
    only on subletter likes."""
    out, _ = generated
    pool = _read(out, "listings.csv")
    swipes = _read(out, "swipes.csv")
    for text in pool["generated_description"]:
        assert text.startswith("Private room in a ") and "http" not in text and "@" not in text
    with_note = swipes[swipes["note"] != ""]
    assert len(with_note) > 0
    assert with_note["note"].map(len).max() <= config.LIKE_NOTE_MAX_CHARS
    assert [n for n in with_note["note"] if rules.off_platform_matches(n)] == []
    assert (with_note["liked"] == "True").all() and (with_note["side"] == "subletter").all()


def test_first_names_only(generated):
    out, _ = generated
    users = _read(out, "users.csv")
    assert not users["display_name"].str.contains(r"\s").any()
    for names in _read(out, "listings.csv")["roommate_names"]:
        roommates = json.loads(names)
        assert 1 <= len(roommates) <= 3 and all(" " not in n for n in roommates)


def test_unit_size_and_roommates_follow_beds(generated):
    """A scraped private room's `beds` is usually the room on offer (data dictionary: "Craigslist:
    unit BR"), so the description names the unit size and uses beds - 1 roommates only when
    beds >= 2; otherwise it says "shared apartment" with 1 or 2 roommates (R-ML-02)."""
    out, _ = generated
    pool = _read(out, "listings.csv")
    shared_counts = set()
    for row in pool.to_dict("records"):
        text, n = row["generated_description"], len(json.loads(row["roommate_names"]))
        beds = int(row["beds"]) if row["beds"] != "" else None
        assert f"{n} roommate{'s' if n != 1 else ''} staying." in text
        if beds is not None and beds >= 2:
            assert text.startswith(f"Private room in a {beds}-bedroom apartment in ")
            assert n == min(3, beds - 1)
        else:
            assert text.startswith("Private room in a shared apartment in ")
            assert "-bedroom" not in text and n in (1, 2)
            shared_counts.add(n)
    assert shared_counts == {1, 2}


def test_hidden_truth_file(generated):
    """Team decision (2026-12-02): the generator writes ml/data/hidden_truth.json for step 4's
    printed comparison. It covers every pool room and every subletter, and no CSV carries it."""
    out, report = generated
    truth = json.loads((out / "hidden_truth.json").read_text(encoding="utf-8"))
    assert truth["synthetic"] is True
    assert set(truth["room_clusters"]) == {str(p) for p in report.pool["pool_id"]}
    users = _read(out, "users.csv")
    assert set(truth["subletters"]) == set(users.loc[users["role"] == "subletter", "user_id"])
    one = next(iter(truth["subletters"].values()))
    assert {"persona", "tolerance", "cliff", "favourite", "disliked", "taste"} <= set(one)
    assert {"PERSONAS", "CLUSTERS", "LIVELY_BEDTIME_MULTIPLIER", "PRICE_CLIFF_DROP"} <= set(truth["constants"])
    assert {p["persona"] for p in truth["subletters"].values()} == set(truth["constants"]["PERSONAS"])


def test_pool_meets_section_12_2_targets(generated):
    """200 real rooms; 65-70 per period, each with at least 12 at <= $1,000 and 15 in $1,000-1,400;
    both sources; no neighborhood over 15%. Since Part 0 A leaves out candidates priced under 60%
    of their median, the real rooms can miss only the <= $1,000 minimum (section 12.2: "meet as many
    as possible and report which"), and the whole pool, synthetic top-ups included, still meets it.
    The synthetic rooms come on top of the 200 (test_synthetic_rooms_are_live_full_period_and_priced)."""
    out, report = generated
    pool = _read(out, "listings.csv")
    pool["rent"] = pool["rent"].astype(int)
    everything = pool
    pool = pool[pool["source"] == "scraped"]
    low_target = f"rooms at <= ${config.POOL_LOW_PRICE_MAX:,}"
    assert all(t.endswith(low_target) for t in report.failed_targets), report.failed_targets
    for period in config.CO_OP_PERIODS:
        rooms = everything[everything["period"] == period.key]
        assert (rooms["rent"] <= config.POOL_LOW_PRICE_MAX).sum() >= config.POOL_MIN_LOW_PRICE_ROOMS, period.key
    assert len(pool) == config.POOL_SIZE == pool["pool_id"].nunique()
    lo, hi = config.POOL_ROOMS_PER_PERIOD
    mid_lo, mid_hi = config.POOL_MID_PRICE_RANGE
    for period in config.CO_OP_PERIODS:
        rooms = pool[pool["period"] == period.key]
        assert lo <= len(rooms) <= hi, period.key
        mid = (rooms["rent"] > mid_lo) & (rooms["rent"] <= mid_hi)
        assert mid.sum() >= config.POOL_MIN_MID_PRICE_ROOMS, period.key
    assert {"craigslist", "portal"} <= set(pool["origin"])
    assert pool["neighborhood"].value_counts().max() <= config.POOL_MAX_NEIGHBORHOOD_SHARE * config.POOL_SIZE
    assert (pool["rent"] <= config.BUDGET_MAX).all() and (pool["room_type"] == "private_room").all()


def test_pool_dates_follow_section_12_2(generated):
    """Real dates are kept only when they fit (dates_adjusted False); open-ended rooms end at the
    period end; every other room is flagged adjusted; every room covers MIN_OVERLAP_FRAC of its
    period."""
    out, _ = generated
    pool = _read(out, "listings.csv")
    pool = pool[pool["source"] == "scraped"]  # synthetic rooms: test_gap_top_ups_are_synthetic_full_period
    real = snapshot.load_usable().set_index("listing_id")
    periods = {p.key: p for p in config.CO_OP_PERIODS}
    for row in pool.itertuples():
        start, end = pd.Timestamp(row.start_date).date(), pd.Timestamp(row.end_date).date()
        period = periods[row.period]
        overlap = (min(end, period.end) - max(start, period.start)).days + 1
        assert overlap / ((period.end - period.start).days + 1) >= config.MIN_OVERLAP_FRAC, row.pool_id
        src = real.loc[row.source_listing_id]
        if row.date_fit == "fixed":
            assert row.dates_adjusted == "False"
            assert (start, end) == (src["available_from"], src["available_to"])
        else:
            assert row.dates_adjusted == "True", row.pool_id
        if row.date_fit == "open_ended":
            assert end == period.end and src["available_to"] is None
            assert 0 <= (period.start - start).days <= max(config.REAL_START_MAX_LEAD_DAYS, config.REDATE_JITTER_DAYS)


def test_pool_rooms_are_real_scraped_rooms(generated):
    """Section 12.2: every room except the synthetic top-ups (eligibility and gap) is a real
    scraped room, its facts from the snapshot row."""
    out, report = generated
    pool = _read(out, "listings.csv")
    assert (pool["source"] == "scraped").sum() == config.POOL_SIZE
    assert (pool["source"] == "synthetic").sum() == report.top_ups + sum(report.gap_top_ups.values())
    real = snapshot.load_usable().set_index("listing_id")
    for row in pool[pool["source"] == "scraped"].itertuples():
        src = real.loc[row.source_listing_id]
        assert int(row.rent) == round(src["price_low"]) and row.zip == src["zip"]
        assert row.neighborhood == src["neighborhood"]
        assert row.step_free == str(bool(src["wheelchair_accessible"]))
        assert row.furnished == str(bool(src["furnished"]))


def test_synthetic_rooms_are_live_full_period_and_priced(generated):
    """Section 12.2 / 16.3: every synthetic top-up (eligibility and gap) is synthetic, live, at or
    below POOL_LOW_PRICE_MAX (the band both kinds fill here), covers its whole period with its own
    dates, carries no scraped id, its place is a real candidate's, and its rent passes R-FLAG-01
    there (Part 0 A2: at least 60% of the place's median)."""
    from core import pricing, rules

    out, report = generated
    pool = _read(out, "listings.csv")
    synth = pool[pool["source"] == "synthetic"]
    assert report.gap_top_ups and len(synth) == report.top_ups + sum(report.gap_top_ups.values())
    for period, n in report.gap_top_ups.items():
        assert (synth["period"] == period).sum() >= n
    comps = pricing.load_comparables()
    periods = {p.key: p for p in config.CO_OP_PERIODS}
    places = set(map(tuple, snapshot.load_usable()[["zip", "neighborhood"]].to_numpy()))
    for row in synth.itertuples():
        period = periods[row.period]
        assert row.synthetic == "True" and row.origin == "synthetic" and row.demo_status == "live"
        assert row.source_listing_id == "" and row.dates_adjusted == "False"
        assert int(row.rent) <= config.POOL_LOW_PRICE_MAX
        assert (pd.Timestamp(row.start_date).date(), pd.Timestamp(row.end_date).date()) == (period.start, period.end)
        assert (row.zip, row.neighborhood) in places
        ref = pricing.price_reference("private_room", row.neighborhood, row.zip, float(row.lat), float(row.lon), comps=comps)
        assert rules.price_low_flag(int(row.rent), ref) is None, (row.pool_id, row.rent, ref.median)


@pytest.mark.skipif(not snapshot.snapshot_available(), reason="frozen snapshot not present (not in git)")
def test_every_pool_room_passes_the_price_check(generated):
    """Part 0 A (reverses decision 3a): every room in the demo pool passes R-FLAG-01's price check,
    with the reference the app computes for it (section 13.1, never its own comparable); the
    candidates priced under 60% of their median were left out and counted."""
    from core import pricing, rules

    out, report = generated
    pool = _read(out, "listings.csv")
    comps = pricing.load_comparables()
    flagged = []
    for row in pool.itertuples():
        ref = pricing.price_reference("private_room", row.neighborhood, row.zip, float(row.lat), float(row.lon),
                                      exclude_listing_id=row.source_listing_id or None, comps=comps)
        if rules.price_low_flag(int(row.rent), ref) is not None:
            flagged.append((row.pool_id, row.source, row.rent, ref.median))
    assert flagged == []
    assert report.counts["price_flagged"] > 0 and report.price_flagged == {}
    assert report.counts["candidates"] == report.counts["after_whole_unit_prices"] - report.counts["price_flagged"]


@pytest.mark.skipif(not snapshot.snapshot_available(), reason="frozen snapshot not present (not in git)")
def test_top_cards_for_live_form_profiles_pass_the_price_check(generated):
    """Part 0 A: over 40 random live-form profiles (fixed seed), the #1 card (hybrid, no swipe
    history, as a fresh profile sees it) is never priced under 60% of its median. Also prints how
    many #1 cards are synthetic."""
    import numpy as np

    from core import commute, matching, pricing, rules
    from core.eligibility import EligibilityListing, EligibilityRequest, check_eligibility
    from core.features import HouseholdAnswers, ListingFacts, SubletterProfile
    from core.models import ModelMode

    out, _ = generated
    live = [r for r in _read(out, "listings.csv").to_dict("records") if r["demo_status"] == "live"]
    facts = [ListingFacts.from_record(r) for r in live]
    models = matching.get_models()
    comps = pricing.load_comparables()
    rng = np.random.default_rng(config.SEED)
    budgets = list(range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP))
    areas = sorted(commute.work_areas())
    synthetic = flagged = 0
    for _ in range(40):
        period = config.CO_OP_PERIODS[int(rng.integers(len(config.CO_OP_PERIODS)))]
        answers = {q: str(rng.choice(c)) for q, c in config.SUBLETTER_QUESTIONS.items()}
        profile = SubletterProfile(period.start, period.end, int(rng.choice(budgets)), str(rng.choice(areas)),
                                   str(rng.choice(config.NEEDS_FURNISHED)), bool(rng.integers(2)), **answers)
        request = EligibilityRequest(profile.start_date, profile.end_date, profile.budget, needs_step_free=False)
        pairs = [(r, f) for r, f in zip(live, facts) if check_eligibility(
            EligibilityListing("live", True, f.rent, f.start_date, f.end_date, False, False), request).ok]
        scores = matching.score_rows([matching.PairInput(profile, f, HouseholdAnswers.from_record(r),
                                                         matching.commute_for(f.lat, f.lon, profile.work_area))
                                      for r, f in pairs], models, ModelMode.HYBRID)
        (best, _), _ = max(zip(pairs, scores), key=lambda t: t[1].match)
        ref = pricing.price_reference("private_room", best["neighborhood"], best["zip"], float(best["lat"]),
                                      float(best["lon"]), exclude_listing_id=best["source_listing_id"] or None,
                                      comps=comps)
        synthetic += best["source"] == "synthetic"
        flagged += rules.price_low_flag(int(best["rent"]), ref) is not None
    print(f"40 live-form profiles: #1 card synthetic {synthetic}, priced under 60% of its median {flagged}")
    assert flagged == 0


def test_every_pool_room_has_a_cluster(generated):
    """Section 12.2 step 4: each room gets a taste cluster by name, ZIP majority or nearest centre."""
    _, report = generated
    assert set(report.room_clusters) == set(report.pool["pool_id"])
    assert {how for _, how in report.room_clusters.values()} <= {"name", "zip", "nearest"}
    assert len({c for c, _ in report.room_clusters.values()}) == 4


def test_swipes_are_eligible_and_consistent(generated):
    """Subletters see at most 30 rooms, each once, in seq 1..n; households review every subletter
    who liked their room; the outcomes are exactly the mutual likes."""
    out, _ = generated
    swipes = _read(out, "swipes.csv")
    swipes["liked"] = swipes["liked"] == "True"
    sub = swipes[swipes["side"] == "subletter"]
    hh = swipes[swipes["side"] == "household"]
    assert sub.groupby("from_user_id").size().max() <= config.MAX_CARDS_PER_SUBLETTER
    assert not sub.duplicated(["from_user_id", "listing_id"]).any()
    assert not hh.duplicated(["to_user_id", "listing_id"]).any()
    for _, group in sub.groupby("from_user_id"):
        assert sorted(group["seq"].astype(int)) == list(range(1, len(group) + 1))
    likes = set(map(tuple, sub.loc[sub["liked"], ["from_user_id", "listing_id"]].to_numpy()))
    reviewed = set(map(tuple, hh[["to_user_id", "listing_id"]].to_numpy()))
    assert likes <= reviewed
    mutual = likes & set(map(tuple, hh.loc[hh["liked"], ["to_user_id", "listing_id"]].to_numpy()))
    outcomes = _read(out, "outcomes.csv")
    assert set(zip(outcomes["subletter_id"], outcomes["listing_id"])) == mutual


def test_subletters_only_see_eligible_rooms(generated):
    """Every subletter swipe passes core.eligibility.check_eligibility (section 11.1)."""
    from core.eligibility import EligibilityListing, EligibilityRequest, check_eligibility

    out, _ = generated
    pool = _read(out, "listings.csv").set_index("pool_id")
    users = _read(out, "users.csv").set_index("user_id")
    sub = _read(out, "swipes.csv").query("side == 'subletter'")
    day = lambda s: pd.Timestamp(s).date()  # noqa: E731
    for from_id, listing_id in zip(sub["from_user_id"], sub["listing_id"]):
        r, u = pool.loc[listing_id], users.loc[from_id]
        listing = EligibilityListing("live", True, int(r["rent"]), day(r["start_date"]), day(r["end_date"]),
                                     r["step_free"] == "True", r["elevator"] == "True")
        request = EligibilityRequest(day(u["start_date"]), day(u["end_date"]), int(u["budget"]),
                                     u["needs_step_free"] == "True")
        assert check_eligibility(listing, request).ok, (from_id, listing_id)


def test_like_rates_leave_both_classes(generated):
    """The models need both likes and passes: rates between 10% and 70% (step 3 brief)."""
    from ml import generate_training_data as gen

    _, report = generated
    s = gen.summary(report)
    assert 0.10 <= s["subletter_like_rate"] <= 0.70
    assert 0.10 <= s["household_like_rate"] <= 0.70
    assert 8000 <= s["subletter_swipes"] <= 9000  # "about 9,000"


@pytest.mark.parametrize("name", CSV_NAMES)
def test_csvs_written(generated, name):
    out, _ = generated
    assert len(_read(out, name)) > 0


# --- Synthetic top-up fallback (section 12.2), on hand-made fixtures --------------------------
# The real snapshot needs no top-ups, so these fixtures force coverage deficits to exercise it.
# They do not need the snapshot.

SPRING, SUMMER, FALL = (p.key for p in config.CO_OP_PERIODS)


def _pool_row(pool_id: int, period_key: str, rent: int, status: str = "live") -> dict:
    """A pool room with the columns build_pool writes, on its period's exact dates."""
    p = next(p for p in config.CO_OP_PERIODS if p.key == period_key)
    return {
        "pool_id": pool_id, "source": "scraped", "origin": "portal",
        "source_listing_id": f"portal:{pool_id}", "period": period_key, "date_fit": "fixed",
        "dates_adjusted": False, "neighborhood": "Mission Hill", "neighborhood_filled": False,
        "zip": "02120", "lat": 42.33, "lon": -71.10, "room_type": "private_room", "beds": 3,
        "baths": 1.0, "rent": rent, "start_date": p.start, "end_date": p.end, "furnished": True,
        "laundry_in_unit": False, "private_bath": False, "step_free": False, "elevator": False,
        "parking": False, "air_conditioning": False, "nearest_mbta_station": "Brigham Circle",
        "nearest_mbta_walk_min_est": 6, "_pref_no_smoking": True, "_pref_quiet": pd.NA,
        "_pref_clean": pd.NA, "_pref_no_parties": pd.NA, "_pets_text": None, "demo_status": status,
    }


def _candidates(prices: list[int]) -> pd.DataFrame:
    """Scraped candidates with the columns top_up draws facts from."""
    return pd.DataFrame([{
        "listing_id": f"craigslist:{i}", "price_low": float(price), "neighborhood": f"Area {i}",
        "neighborhood_filled": i % 2 == 0, "zip": f"0213{i}", "lat": 42.35 + i / 100,
        "lon": -71.10, "furnished": i % 2 == 1, "laundry_in_unit": True, "private_bath": False,
        "wheelchair_accessible": False, "elevator": i == 0, "parking": False,
        "air_conditioning": True, "nearest_mbta_station": "Park Street",
        "nearest_mbta_walk_min_est": 5.0, "beds": 2.0, "baths": float("nan"),
    } for i, price in enumerate(prices)])


def _no_reference(row, exclude_listing_id=None):
    """A place with no price reference: never flagged (unit tests run without the snapshot)."""
    return None


def _median_reference(medians: dict[str, float]):
    """A stub price reference: each candidate place's median by neighborhood."""
    from core.pricing import PriceReference

    def reference(row, exclude_listing_id=None):
        return PriceReference(median=int(medians[row["neighborhood"]]), n=12, level="neighborhood",
                              area=row["neighborhood"], room_type="private_room", small_sample=False)
    return reference


def test_load_candidates_leaves_out_scam_priced_rooms():
    """Part 0 A1: a candidate priced under 60% of its comparable median is left out and counted;
    the room itself is excluded from its own comparables."""
    from ml import generate_training_data as gen

    rows = _candidates([500, 900, 1200]).assign(
        is_active=True, room_type="private_room", possible_duplicate_of=None, price_basis="per_room")
    seen = []

    def reference(row, exclude_listing_id=None):
        seen.append(exclude_listing_id)
        return _median_reference({"Area 0": 1000, "Area 1": 1400, "Area 2": 1500})(row)

    cands, counts = gen.load_candidates(rows, reference)
    assert list(cands["price_low"]) == [900, 1200]  # $500 vs. $1,000 median is under 60%
    assert counts["price_flagged"] == 1 and counts["candidates"] == 2
    assert seen == list(rows["listing_id"])


def test_priced_synthetic_rent_passes_the_price_check_inside_the_band():
    """Part 0 A2: a synthetic top-up's rent is at least 60% of its place's median, rounded up to
    $25, and inside the band it fills; a place whose floor is above the band is never used."""
    from core import rules
    from ml import generate_training_data as gen

    cands = _candidates([600, 700, 950, 1300])
    medians = {"Area 0": 1600, "Area 1": 1555, "Area 2": 1200, "Area 3": 2600}  # Area 3 floor $1,575 > band
    reference = _median_reference(medians)
    import numpy as np

    rng = np.random.default_rng(1)
    used = set()
    for _ in range(200):
        template, rent = gen.priced_synthetic(rng, cands, reference, 0, config.POOL_LOW_PRICE_MAX)
        used.add(template["neighborhood"])
        assert 0 < rent <= config.POOL_LOW_PRICE_MAX
        assert rules.price_low_flag(rent, reference(template)) is None
        assert rent >= gen.rent_floor(reference(template)) and gen.rent_floor(reference(template)) % 25 == 0
    assert "Area 3" not in used and {"Area 0", "Area 1", "Area 2"} <= used
    assert gen.rent_floor(reference({"neighborhood": "Area 1"})) == 950  # 0.6 x 1,555 = 933 -> 950
    with pytest.raises(RuntimeError):
        gen.priced_synthetic(rng, cands.iloc[[3]], reference, 0, config.POOL_LOW_PRICE_MAX)


def _deficit_pool() -> pd.DataFrame:
    """Spring fully covered; summer 3 rooms short at every budget; fall has no room under $1,500
    (8 short below it); non-live rooms must not count toward coverage."""
    m = config.MIN_ELIGIBLE
    rows = [(SPRING, config.BUDGET_MIN, "live")] * m
    rows += [(SUMMER, config.BUDGET_MIN, "live")] * (m - 3)
    rows += [(FALL, 1500, "live")] * m
    rows += [(SUMMER, config.BUDGET_MIN, "filled"), (FALL, config.BUDGET_MIN, "pending_landlord")]
    return pd.DataFrame([_pool_row(i, p, rent, s) for i, (p, rent, s) in enumerate(rows, start=1)])


def _min_rooms_needed(pool: pd.DataFrame) -> int:
    """Lower bound on top-ups: a room serves one period (periods overlap by less than
    MIN_OVERLAP_FRAC) and at best every budget step in it, so each period needs at least its
    largest deficit."""
    from ml import generate_training_data as gen

    counts = gen.coverage_counts(pool)
    return sum(max(0, config.MIN_ELIGIBLE - min(n for (p, _), n in counts.items() if p == key))
               for key in gen.PERIOD_KEYS)


@pytest.mark.parametrize("prices", [[900, 1200, 1800], [1800, 2100]],
                         ids=["cheap-candidates", "no-candidate-under-the-budget"])
def test_top_up_restores_every_coverage_cell_with_fewest_rooms(prices):
    """Section 12.2: with coverage deficits, top-ups make every period x budget cell reach
    MIN_ELIGIBLE, adding exactly the fewest rooms that can do it."""
    from ml import generate_training_data as gen

    pool = _deficit_pool()
    assert _min_rooms_needed(pool) == 3 + config.MIN_ELIGIBLE  # the fixture really is short
    out, added = gen.top_up(pool, _candidates(prices), _no_reference)
    assert added == _min_rooms_needed(pool) == len(out) - len(pool)
    assert min(gen.coverage_counts(out).values()) >= config.MIN_ELIGIBLE


def test_top_up_preserves_the_real_rooms():
    """Top-ups are appended: every original row is kept unchanged (no real room is removed or
    edited to make room), and the input frame is not modified."""
    from ml import generate_training_data as gen

    pool = _deficit_pool()
    before = pool.copy(deep=True)
    out, added = gen.top_up(pool, _candidates([900, 1200, 1800]), _no_reference)
    assert added > 0
    pd.testing.assert_frame_equal(pool, before)
    pd.testing.assert_frame_equal(out.iloc[:len(pool)], before, check_dtype=False)


def test_top_up_rooms_are_synthetic_live_and_eligible():
    """Each top-up is labeled synthetic with no scraped ID, is live on its period's dates, takes
    its facts from a candidate, and gets the next free pool_id."""
    from ml import generate_training_data as gen

    pool = _deficit_pool()
    cands = _candidates([900, 1200, 1800])
    out, added = gen.top_up(pool, cands, _no_reference)
    new = out.iloc[len(pool):]
    periods = {p.key: p for p in config.CO_OP_PERIODS}
    assert list(new["pool_id"]) == list(range(int(pool["pool_id"].max()) + 1, int(pool["pool_id"].max()) + 1 + added))
    assert set(new["period"]) == {SUMMER, FALL}  # spring was already covered
    for row in new.to_dict("records"):
        assert row["source"] == row["origin"] == "synthetic" and pd.isna(row["source_listing_id"])
        assert row["demo_status"] == "live" and not row["dates_adjusted"]
        p = periods[row["period"]]
        assert (row["start_date"], row["end_date"]) == (p.start, p.end)
        assert 0 < row["rent"] <= config.BUDGET_MAX
        assert row["neighborhood"] in set(cands["neighborhood"])


def test_top_up_is_a_no_op_when_coverage_passes():
    from ml import generate_training_data as gen

    pool = pd.DataFrame([_pool_row(i, p.key, config.BUDGET_MIN)
                         for i, p in enumerate([p for p in config.CO_OP_PERIODS
                                                for _ in range(config.MIN_ELIGIBLE)], start=1)])
    out, added = gen.top_up(pool, _candidates([900]), _no_reference)
    assert added == 0
    pd.testing.assert_frame_equal(out, pool)


def test_top_up_is_deterministic():
    from ml import generate_training_data as gen

    first, _ = gen.top_up(_deficit_pool(), _candidates([900, 1200, 1800]), _no_reference)
    second, _ = gen.top_up(_deficit_pool(), _candidates([900, 1200, 1800]), _no_reference)
    pd.testing.assert_frame_equal(first, second)


# --- Step 4: models, CF and the model card (sections 12.3-12.5) -----------------------------

MODEL_FILES = ("content_a.txt", "content_b.txt", "cf_calibration.json", "model_card.json")


def test_ML_beats_random(trained):
    """Section 12.5: each content model's AUC on held-out people is at least random + 0.1."""
    _, result = trained
    floor = 0.5 + config.CONTENT_MIN_AUC_GAIN
    aucs = result.card["model_auc"]
    assert aucs["subletter_likes"]["lightgbm"] >= floor  # model A, held-out subletters
    assert aucs["household_likes"]["lightgbm"] >= floor  # model B, held-out listings
    lightgbm = next(r for r in result.card["comparison"] if r["method"] == "lightgbm")
    assert lightgbm["roc_auc"] >= floor  # mutual likes, sqrt(pA * pB)


def test_ML_hybrid_equals_content_at_k0(trained):
    """With no swipes revealed, w = 0 (R-ML-03), so hybrid scores are the content scores exactly."""
    _, result = trained
    cards = result.cards
    assert (cards["hybrid_k0"] == cards["p_a"]).all()
    assert cards["cf_k0"].isna().all()
    curve = result.card["learning_curve"]
    assert curve["hybrid"][0] == curve["content"][0]


def test_ML_hybrid_curve(trained):
    """Section 12.5 (step 5 decision 1, 2026-12-02): hybrid at k = 10 is not worse than
    content-only at k = 10 by more than HYBRID_NONINFERIORITY_SES standard errors of the paired
    per-user difference. On the step 4 data: -0.004 against a floor of -2 * 0.015."""
    _, result = trained
    curve = result.card["learning_curve"]
    i = curve["k"].index(config.HYBRID_TABLE_K)
    diff = curve["hybrid_minus_content"][i]
    assert diff["mean"] == pytest.approx(curve["hybrid"][i]["mean"] - curve["content"][i]["mean"])
    assert diff["se"] > 0  # a real paired spread, so the margin is not vacuous
    assert diff["mean"] >= -config.HYBRID_NONINFERIORITY_SES * diff["se"]


def test_TC_CF_01_weight():
    """R-ML-03: w = 0 at 0 swipes, rises with swipes toward 1, and is 0 for a room with no
    swipe history (no CF evidence); blending with no CF score returns the content score."""
    from core import cf

    assert cf.cf_weight(0) == 0.0
    weights = [cf.cf_weight(n) for n in range(0, 60)]
    assert all(b > a for a, b in zip(weights, weights[1:])) and weights[-1] < 1
    assert cf.cf_weight(config.CF_K) == pytest.approx(0.5)
    assert cf.cf_weight(25, has_evidence=False) == 0.0

    model = cf.build([(1, 10, True), (1, 11, True), (2, 10, True), (2, 11, True), (3, 10, False), (3, 11, True)],
                     listing_ids=[99])
    assert not model.has_history(99) and model.has_history(10)
    raw = cf.raw_scores(model, liked=[10], passed=[], candidates=[11, 99, 12345])
    assert raw[99] is None and raw[12345] is None and raw[11] is not None
    assert cf.blend(0.3, None, cf.cf_weight(10, has_evidence=raw[99] is not None)) == 0.3
    assert cf.blend(0.3, 0.7, 0.5) == pytest.approx(0.5)


def test_cf_counts_update_equals_a_full_build():
    """Section 12.4: following new swipes with CFCounts.update gives exactly the model a full
    build gives (the app applies only the swipes since its last state), including a new room, a
    new user and a changed swipe (the last one wins)."""
    import numpy as np

    from core import cf

    rng = np.random.default_rng(config.SEED)
    swipes = [(int(u), int(r), bool(rng.random() < 0.5)) for u in range(30) for r in rng.choice(40, 12, replace=False)]
    later = [(5, 41, True), (99, 3, False), (99, 41, True), (5, 41, False), (7, swipes[90][1], not swipes[90][2])]
    counts = cf.CFCounts(swipes[:200])
    counts.update(swipes[200:])
    counts.update(later)
    full, inc = cf.build(swipes + later), counts.model()
    order = [inc.index[lid] for lid in full.listing_ids]
    assert sorted(inc.listing_ids) == list(full.listing_ids) and inc.n_users == full.n_users
    assert np.array_equal(inc.similarity[np.ix_(order, order)], full.similarity)  # exact, not approx
    assert np.array_equal(inc.swipe_counts[order], full.swipe_counts)
    assert counts.update([(5, 41, False)]) == set()  # an unchanged swipe changes nothing


def _two_cluster_swipes() -> list:
    """Hand-made history: rooms 1-4 (cluster A) and 5-8 (cluster B). Users 1-10 like A and pass
    B; users 11-20 the opposite. Every user swipes every room."""
    swipes = []
    for u in range(1, 21):
        likes_a = u <= 10
        for room in range(1, 9):
            swipes.append((u, room, (room <= 4) == likes_a))
    return swipes


def test_TC_CF_02_reranks():
    """Section 17: after liking 3 rooms in one cluster, the cluster's other room moves to the
    top of the CF ranking (the deck version of this test arrives with core/matching.py)."""
    from core import cf

    model = cf.build(_two_cluster_swipes())
    calibration = cf.Calibration(a=2.0, b=0.0)
    candidates = [4, 5, 6, 7, 8]
    before = cf.probabilities(model, calibration, [], [], candidates)
    assert all(p is None for p in before.values())  # no history: CF says nothing
    after = cf.probabilities(model, calibration, [1, 2, 3], [], candidates)
    assert max(after, key=after.get) == 4
    assert all(after[4] > after[r] for r in (5, 6, 7, 8))
    assert cf.most_similar_liked(model, [1, 2, 3], 4) in (1, 2, 3)
    assert cf.most_similar_liked(model, [1, 2, 3], 5) is None  # no positively similar liked room


def test_TC_CF_02_cluster_lift_on_training_data(generated, trained):
    """On the generated data, liking 3 rooms of a hidden cluster raises that cluster's other rooms
    compared with liking 3 rooms of another cluster in the same period (fixed-seed draws; rooms
    are co-swiped only within a period). Averaged over every period and cluster pair, because the
    lift is uneven: clear in spring, about zero in summer (see TRACE.md, step 4)."""
    import numpy as np

    from core import cf

    out, _ = generated
    _, result = trained
    truth = json.loads((out / "hidden_truth.json").read_text(encoding="utf-8"))
    cluster = {int(k): v for k, v in truth["room_clusters"].items()}
    period = {int(k): v for k, v in result.data.listings.set_index("pool_id")["period"].items()}
    rng = np.random.default_rng(config.SEED)
    diffs = []
    for p in sorted(set(period.values())):
        rooms = {c: sorted(r for r in cluster if cluster[r] == c and period[r] == p)
                 for c in sorted(set(cluster.values()))}
        for c, inside in rooms.items():
            for other, outside in rooms.items():
                if other == c or len(inside) < 6 or len(outside) < 3:
                    continue
                for _ in range(5):
                    liked_in = [int(x) for x in rng.choice(inside, 3, replace=False)]
                    liked_out = [int(x) for x in rng.choice(outside, 3, replace=False)]
                    targets = [r for r in inside if r not in liked_in]
                    p_in = cf.probabilities(result.cf_model, result.calibration, liked_in, [], targets)
                    p_out = cf.probabilities(result.cf_model, result.calibration, liked_out, [], targets)
                    both = [r for r in targets if p_in[r] is not None and p_out[r] is not None]
                    diffs.append(float(np.mean([p_in[r] - p_out[r] for r in both])))
    assert len(diffs) > 100 and float(np.mean(diffs)) > 0


def test_RT_ML_02_monotone(trained):
    """Sweeping commute up, or price ratio up, never raises a content score (section 12.3), for
    both models: the trained ones and, when present, the committed ones in models/."""
    import lightgbm as lgb
    import numpy as np

    from core.features import FEATURES_A, FEATURES_B

    models_dir, result = trained
    base = result.data.a.sample(n=60, random_state=config.SEED)
    sweeps = {"commute_min": np.linspace(0, 120, 49), "price_ratio": np.linspace(0.2, 1.2, 51)}
    folders = [models_dir] + ([config.MODELS_DIR] if config.CONTENT_A_MODEL.exists() else [])
    for folder in folders:
        for name, feats in (("content_a.txt", FEATURES_A), ("content_b.txt", FEATURES_B)):
            booster = lgb.Booster(model_file=str(folder / name))
            X = base[list(feats)]
            for column, grid in sweeps.items():
                scores = np.column_stack([booster.predict(X.assign(**{column: v})) for v in grid])
                assert (np.diff(scores, axis=1) <= 1e-12).all(), (folder, name, column)


def test_training_ignores_hidden_truth(generated, trained, tmp_path):
    """Team decision (2026-12-02): hidden_truth.json is read only for the printed comparison.
    Training on the same CSVs with it deleted gives byte-identical models and model card, which
    also shows that two runs are deterministic."""
    import shutil

    from ml import train

    out, _ = generated
    models_dir, _ = trained
    data = tmp_path / "data"
    data.mkdir()
    for name in train.DATA_FILES:
        shutil.copy(out / name, data / name)
    assert not (data / "hidden_truth.json").exists()
    train.train(data, tmp_path / "models", compare=True)
    for name in MODEL_FILES:
        assert (tmp_path / "models" / name).read_bytes() == (models_dir / name).read_bytes(), name


def test_split_never_trains_on_held_out_people(trained):
    """Section 12.5 and step 4 decision 2: held-out subletters and listings are never used for
    fitting, early stopping or CF; model B never sees a held-out subletter's pair."""
    _, result = trained
    s, a, b = result.split, result.data.a, result.data.b
    train_subs = set(a.loc[s.a_train, "user_id"])
    assert train_subs.isdisjoint(s.test_subletters) and s.test_subletters
    assert set(b.loc[s.b_train, "listing_id"]).isdisjoint(s.test_listings) and s.test_listings
    assert set(b.loc[s.b_train, "user_id"]).isdisjoint(s.test_subletters)
    assert result.fit_a.validation_groups <= train_subs
    assert result.fit_b.validation_groups <= set(b.loc[s.b_train, "listing_id"])
    assert set(result.cards["user_id"]) <= s.test_subletters
    assert result.cf_model.n_users == len(train_subs)  # evaluation CF: training subletters only
    assert (result.cards["seq"] >= config.EVAL_FROM_SEQ).all()


def test_train_never_loads_the_hidden_preferences():
    """Section 12.2 step 8: importing ml.train or core.cf never loads generator_config."""
    import subprocess
    import sys

    code = ("import sys, ml.train, core.cf; "
            "bad = [m for m in ('ml.generator_config', 'ml.generate_training_data') if m in sys.modules]; "
            "assert not bad, bad")
    subprocess.run([sys.executable, "-c", code], cwd=config.DEMO_DIR, check=True)


def test_model_card_contents(trained):
    """Section 12.5: the model card holds the data source, row counts, the comparison table, the
    learning curve and feature importance; features carry no protected trait (RT-FAIR-01)."""
    from core.features import FEATURES_A, FEATURES_B

    models_dir, result = trained
    card = json.loads((models_dir / "model_card.json").read_text(encoding="utf-8"))
    assert card == result.card
    assert card["data_source"] == "synthetic"
    assert card["rows"]["subletter_swipes"] == len(result.data.a)
    assert [r["method"] for r in card["comparison"]] == ["random", "rule", "logistic", "lightgbm", "hybrid"]
    assert card["learning_curve"]["k"] == list(config.LEARNING_CURVE_K)
    for name in ("content", "cf_only", "hybrid"):
        assert len(card["learning_curve"][name]) == len(config.LEARNING_CURVE_K)
    assert card["models"]["content_a"]["features"] == list(FEATURES_A)
    assert card["models"]["content_b"]["features"] == list(FEATURES_B)
    assert set(card["feature_importance"]["content_a"]) == set(FEATURES_A)
    for feats in (FEATURES_A, FEATURES_B):
        assert [f for f in feats if is_protected(f)] == []


def test_cf_calibration_missing_means_cf_off(tmp_path):
    """R-ML-01: no calibration file -> None, so the app falls back to content mode."""
    from core import cf

    assert cf.load_calibration(tmp_path / "missing.json") is None
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert cf.load_calibration(tmp_path / "bad.json") is None


def _r3(x):
    """Round floats to 3 decimals, recursively (machine-to-machine float noise)."""
    if isinstance(x, float):
        return round(x, 3)
    if isinstance(x, dict):
        return {k: _r3(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_r3(v) for v in x]
    return x


def test_committed_models_match_training(trained):
    """models/ is committed: it must be what training writes now on the current generated data.
    Metrics are compared to 3 decimals so small floating-point differences between machines don't
    fail it; rerun python -m ml.train if this fails after a generator change."""
    _, result = trained
    assert config.MODEL_CARD.exists(), "models/ is missing: run python -m ml.train"
    committed = json.loads(config.MODEL_CARD.read_text(encoding="utf-8"))
    for key in ("training_data_sha256", "rows", "split", "comparison", "model_auc", "learning_curve"):
        assert _r3(committed[key]) == _r3(result.card[key]), f"models/ is stale ({key}): rerun python -m ml.train"
