"""Training-data generator tests (CLAUDE.md section 12.2, step 3).

The model tests (ML_beats_random, ML_hybrid_curve, RT-ML-02) arrive with ml/train.py in step 4.
Every test that needs data uses one generator run (the `generated` fixture in conftest.py) and
skips when the frozen snapshot is absent.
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
    """200 rooms; 65-70 per period, each with at least 12 at <= $1,000 and 15 in $1,000-1,400;
    both sources; no neighborhood over 15%. A missed target fails here (targets are never relaxed)."""
    out, report = generated
    pool = _read(out, "listings.csv")
    pool["rent"] = pool["rent"].astype(int)
    assert report.failed_targets == []
    assert len(pool) == config.POOL_SIZE == pool["pool_id"].nunique()
    lo, hi = config.POOL_ROOMS_PER_PERIOD
    mid_lo, mid_hi = config.POOL_MID_PRICE_RANGE
    for period in config.CO_OP_PERIODS:
        rooms = pool[pool["period"] == period.key]
        assert lo <= len(rooms) <= hi, period.key
        assert (rooms["rent"] <= config.POOL_LOW_PRICE_MAX).sum() >= config.POOL_MIN_LOW_PRICE_ROOMS, period.key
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
    """Section 12.2: room facts come from the snapshot row (we expect no synthetic top-ups)."""
    out, report = generated
    pool = _read(out, "listings.csv")
    assert report.top_ups == 0 and (pool["source"] == "scraped").all()
    real = snapshot.load_usable().set_index("listing_id")
    for row in pool.itertuples():
        src = real.loc[row.source_listing_id]
        assert int(row.rent) == round(src["price_low"]) and row.zip == src["zip"]
        assert row.neighborhood == src["neighborhood"]
        assert row.step_free == str(bool(src["wheelchair_accessible"]))
        assert row.furnished == str(bool(src["furnished"]))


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
    out, added = gen.top_up(pool, _candidates(prices))
    assert added == _min_rooms_needed(pool) == len(out) - len(pool)
    assert min(gen.coverage_counts(out).values()) >= config.MIN_ELIGIBLE


def test_top_up_preserves_the_real_rooms():
    """Top-ups are appended: every original row is kept unchanged (no real room is removed or
    edited to make room), and the input frame is not modified."""
    from ml import generate_training_data as gen

    pool = _deficit_pool()
    before = pool.copy(deep=True)
    out, added = gen.top_up(pool, _candidates([900, 1200, 1800]))
    assert added > 0
    pd.testing.assert_frame_equal(pool, before)
    pd.testing.assert_frame_equal(out.iloc[:len(pool)], before, check_dtype=False)


def test_top_up_rooms_are_synthetic_live_and_eligible():
    """Each top-up is labeled synthetic with no scraped ID, is live on its period's dates, takes
    its facts from a candidate, and gets the next free pool_id."""
    from ml import generate_training_data as gen

    pool = _deficit_pool()
    cands = _candidates([900, 1200, 1800])
    out, added = gen.top_up(pool, cands)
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
    out, added = gen.top_up(pool, _candidates([900]))
    assert added == 0
    pd.testing.assert_frame_equal(out, pool)


def test_top_up_is_deterministic():
    from ml import generate_training_data as gen

    first, _ = gen.top_up(_deficit_pool(), _candidates([900, 1200, 1800]))
    second, _ = gen.top_up(_deficit_pool(), _candidates([900, 1200, 1800]))
    pd.testing.assert_frame_equal(first, second)
