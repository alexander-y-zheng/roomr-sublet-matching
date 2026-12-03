"""Synthetic training data: the shared listings pool, users, swipes and outcomes (CLAUDE.md 12.2).

Run from demo/:  python -m ml.generate_training_data  [--out DIR] [--card PATH]

What it does, in order (every step uses its own seeded random stream, so the output is
byte-identical run to run):
1. Pool: 200 active scraped private rooms from the frozen snapshot, stratified by co-op period,
   price band, source and neighborhood. Real dates are kept where they fit a period; other rooms
   are re-dated (`dates_adjusted=True`). Candidates priced under 60% of their comparable median
   (R-FLAG-01) are left out, and synthetic top-ups are priced to pass the same check, so every room
   in the demo passes it (Part 0 A, 2026-12-03, reversing decision 3a). The generator also picks the
   ~15 rooms section 15.2 shows as not live.
2. Coverage: every period x budget step must have MIN_ELIGIBLE eligible live rooms; synthetic
   top-ups are added only if it fails.
3. Households (one per room), seeded from the scraped stated preferences; then each period x
   price band gets a few smoking-and-pets-friendly households (step 5 option (a)).
4. About 300 subletters with requests, answers and hidden preferences.
5. Swipes: each subletter sees up to 30 eligible rooms in random order; each household reviews
   the subletters who liked it plus a few others.
6. Outcomes for mutual likes.
7. CSVs in ml/data/ (gitignored) and ml/DATA_CARD.md (committed), plus ml/data/hidden_truth.json
   (gitignored): the hidden preferences, which ml/train.py reads only for its printed comparison.

This is the only module that imports ml.generator_config (the hidden preferences). The CSVs
never carry a hidden preference (only hidden_truth.json does), a protected trait, or scraped text (R-FAIR-01, R-DATA-01).
They keep one internal identifier, `source_listing_id` (the snapshot's `listing_id`), for
provenance only; it is never a model feature and never displayed.
"""

import argparse
import json
import math
import zlib
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from faker import Faker

from core import commute, config, pricing, rules, snapshot
from core.eligibility import EligibilityListing, EligibilityRequest, check_eligibility
from core.features import HouseholdAnswers, ListingFacts, SubletterProfile, days_inclusive, overlap_days, pair_features
from ml import generator_config as gc

PERIODS = {p.key: p for p in config.CO_OP_PERIODS}
PERIOD_KEYS = tuple(PERIODS)
DATA_CARD_PATH = config.DEMO_DIR / "ml" / "DATA_CARD.md"
BUDGET_STEPS = tuple(range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP))
SCHOOL_DOMAINS = {  # fictional demo addresses at real schools, like the named cast (section 15.1)
    "Northeastern University": "northeastern.edu",
    "Boston University": "bu.edu",
    "Drexel University": "drexel.edu",
    "Tufts University": "tufts.edu",
    "Boston College": "bc.edu",
    "Suffolk University": "suffolk.edu",
    "Wentworth Institute of Technology": "wit.edu",
    "Rochester Institute of Technology": "rit.edu",
}
SUBLESSOR_SCHOOL = "Northeastern University"  # sublessors are Northeastern students leaving for co-op
FIXED, OPEN_ENDED, REDATED = "fixed", "open_ended", "redated"


def rng_for(stream: str) -> np.random.Generator:
    """An independent random stream per step, so changing one step never shifts another."""
    return np.random.default_rng([config.SEED, zlib.crc32(stream.encode())])


def faker_for(stream: str) -> Faker:
    fake = Faker("en_US")
    fake.seed_instance(config.SEED + zlib.crc32(stream.encode()) % 100_000)
    return fake


def choose(rng: np.random.Generator, weights: Mapping[Any, float]) -> Any:
    keys = list(weights)
    p = np.array([weights[k] for k in keys], dtype=float)
    return keys[int(rng.choice(len(keys), p=p / p.sum()))]


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


# --- 1. Candidates and the pool (section 12.2 step 1) -----------------------------------------


PlaceReference = Callable[..., "pricing.PriceReference | None"]


def place_reference(comps: pd.DataFrame | None = None) -> PlaceReference:
    """The price reference the app computes for a private room at a row's place (section 13.1):
    `reference(row, exclude_listing_id=None)`. A listing is never its own comparable."""
    comps = pricing.load_comparables() if comps is None else comps

    def reference(row: Mapping[str, Any], exclude_listing_id: str | None = None) -> pricing.PriceReference | None:
        return pricing.price_reference("private_room", row["neighborhood"], row["zip"], float(row["lat"]),
                                       float(row["lon"]), exclude_listing_id=exclude_listing_id, comps=comps)
    return reference


def rent_floor(reference: pricing.PriceReference | None) -> int:
    """The lowest rent R-FLAG-01 does not flag at this place: PRICE_LOW_FRAC of the median,
    rounded up to SYNTHETIC_RENT_STEP (0 without a reference, which is never flagged)."""
    if reference is None or reference.median <= 0:
        return 0
    step = config.SYNTHETIC_RENT_STEP
    return int(math.ceil(config.PRICE_LOW_FRAC * reference.median / step) * step)


def load_candidates(usable: pd.DataFrame, reference: PlaceReference | None = None) -> tuple[pd.DataFrame, dict[str, int]]:
    """Usable, active, priced private rooms within the budget range, minus duplicates, rooms
    priced for the whole unit, and rooms priced under 60% of their comparable median (R-FLAG-01;
    Part 0 A reverses decision 3a). Sorted by listing_id so the result doesn't depend on file order."""
    counts = {"usable": len(usable)}
    c = usable[(usable["is_active"] == True) & (usable["room_type"] == "private_room")  # noqa: E712
               & usable["price_low"].notna() & (usable["price_low"] <= config.BUDGET_MAX)]
    counts["active_private_priced"] = len(c)
    ids = set(c["listing_id"])
    duplicate = c["possible_duplicate_of"].map(lambda d: isinstance(d, str) and d in ids)
    c = c[~duplicate]
    counts["after_duplicates"] = len(c)
    c = c[c["price_basis"] != "whole_listing"]
    counts["after_whole_unit_prices"] = len(c)
    reference = reference or place_reference()
    flagged = [rules.price_low_flag(int(round(r["price_low"])), reference(r, r["listing_id"])) is not None
               for r in c.to_dict("records")]
    c = c[[not f for f in flagged]]
    counts["price_flagged"] = sum(flagged)
    counts["candidates"] = len(c)
    return c.sort_values("listing_id").reset_index(drop=True), counts


@dataclass(frozen=True)
class DateFit:
    kind: str  # FIXED (real dates kept), OPEN_ENDED (end invented), REDATED (both invented)
    periods: tuple[str, ...]  # periods this room may be assigned to


def period_cover(start: date, end: date, period_key: str) -> float:
    """Share of a co-op period's days that the dates [start, end] cover."""
    p = PERIODS[period_key]
    return overlap_days(start, end, p.start, p.end) / days_inclusive(p.start, p.end)


def classify_dates(start: date | None, end: date | None) -> DateFit:
    """Section 12.2 date rules: which periods a room can take and whether its dates are kept."""
    if start is not None and end is not None:
        covers = {k: period_cover(start, end, k) for k in PERIOD_KEYS}
        best = max(PERIOD_KEYS, key=lambda k: (covers[k], -PERIOD_KEYS.index(k)))
        if covers[best] >= config.MIN_OVERLAP_FRAC:
            return DateFit(FIXED, (best,))
    if start is not None and end is None:
        available_by = tuple(k for k in PERIOD_KEYS if start <= PERIODS[k].start)
        if available_by:
            return DateFit(OPEN_ENDED, available_by)
    return DateFit(REDATED, PERIOD_KEYS)


def price_band(rent: float) -> str:
    if rent <= config.POOL_LOW_PRICE_MAX:
        return "low"
    lo, hi = config.POOL_MID_PRICE_RANGE
    return "mid" if lo < rent <= hi else "high"


def period_targets() -> dict[str, int]:
    """POOL_SIZE split as evenly as possible across the periods (67 / 67 / 66)."""
    base, extra = divmod(config.POOL_SIZE, len(PERIOD_KEYS))
    return {k: base + (1 if i < extra else 0) for i, k in enumerate(PERIOD_KEYS)}


@dataclass
class PoolSelection:
    assigned: dict[int, str]  # candidate row -> period
    fits: list[DateFit]
    failed_targets: list[str] = field(default_factory=list)


def select_pool(cands: pd.DataFrame, rng: np.random.Generator) -> PoolSelection:
    """Stratified greedy draw (section 12.2): price-band minimums first, then period totals.

    Each pick fills the period with the largest shortfall (ties: fewest rooms left to choose
    from). A room whose real dates fit that period is preferred over an open-ended one, which is
    preferred over one that must be re-dated; within a tier the seeded random rank decides. No
    neighborhood may exceed POOL_MAX_NEIGHBORHOOD_SHARE of the pool.
    """
    fits = [classify_dates(s, e) for s, e in zip(cands["available_from"], cands["available_to"])]
    bands = [price_band(r) for r in cands["price_low"]]
    hoods = list(cands["neighborhood"])
    rank = {int(i): r for r, i in enumerate(rng.permutation(len(cands)))}
    tier = {FIXED: 0, OPEN_ENDED: 1, REDATED: 2}
    cap = int(config.POOL_MAX_NEIGHBORHOOD_SHARE * config.POOL_SIZE)
    assigned: dict[int, str] = {}
    hood_count: Counter[str] = Counter()

    def available(period: str, band: str | None) -> list[int]:
        return [i for i in range(len(cands)) if i not in assigned and period in fits[i].periods
                and hood_count[hoods[i]] < cap and (band is None or bands[i] == band)]

    def fill(deficit: dict[str, int], band: str | None) -> None:
        while True:
            options = {p: available(p, band) for p, d in deficit.items() if d > 0}
            options = {p: o for p, o in options.items() if o}
            if not options:
                return
            period = max(options, key=lambda p: (deficit[p], -len(options[p]), -PERIOD_KEYS.index(p)))
            pick = min(options[period], key=lambda i: (tier[fits[i].kind], rank[i]))
            assigned[pick] = period
            hood_count[hoods[pick]] += 1
            deficit[period] -= 1

    def band_count(period: str, band: str) -> int:
        return sum(1 for i, p in assigned.items() if p == period and bands[i] == band)

    for band, minimum in (("low", config.POOL_MIN_LOW_PRICE_ROOMS), ("mid", config.POOL_MIN_MID_PRICE_ROOMS)):
        fill({p: minimum - band_count(p, band) for p in PERIOD_KEYS}, band)
    targets = period_targets()
    fill({p: targets[p] - sum(1 for q in assigned.values() if q == p) for p in PERIOD_KEYS}, None)

    selection = PoolSelection(assigned=assigned, fits=fits)
    lo, hi = config.POOL_ROOMS_PER_PERIOD
    for p in PERIOD_KEYS:
        n = sum(1 for q in assigned.values() if q == p)
        if not lo <= n <= hi:
            selection.failed_targets.append(f"{p}: {n} rooms (target {lo}-{hi})")
        if (n_low := band_count(p, "low")) < config.POOL_MIN_LOW_PRICE_ROOMS:
            selection.failed_targets.append(f"{p}: {n_low} rooms at <= ${config.POOL_LOW_PRICE_MAX:,}")
        if (n_mid := band_count(p, "mid")) < config.POOL_MIN_MID_PRICE_ROOMS:
            selection.failed_targets.append(f"{p}: {n_mid} rooms in ${lo_hi_label()}")
    if len(assigned) != config.POOL_SIZE:
        selection.failed_targets.append(f"pool has {len(assigned)} rooms (target {config.POOL_SIZE})")
    sources = {cands["source"].iat[i] for i in assigned}
    if not {"craigslist", "portal"} <= sources:
        selection.failed_targets.append(f"sources represented: {sorted(sources)}")
    return selection


def lo_hi_label() -> str:
    lo, hi = config.POOL_MID_PRICE_RANGE
    return f"{lo:,}-{hi:,}"


def assign_dates(fit: DateFit, start: date | None, end: date | None, period_key: str,
                 rng: np.random.Generator) -> tuple[date, date, bool]:
    """(start, end, dates_adjusted) for a pool room assigned to `period_key` (section 12.2)."""
    p = PERIODS[period_key]
    jitter = config.REDATE_JITTER_DAYS
    if fit.kind == FIXED:
        return start, end, False
    if fit.kind == OPEN_ENDED:  # decision D: the end date is invented, so always adjusted
        lead = (p.start - start).days
        if 0 <= lead <= config.REAL_START_MAX_LEAD_DAYS:
            return start, p.end, True
        return p.start - timedelta(days=int(rng.integers(0, jitter + 1))), p.end, True
    early = int(rng.integers(0, jitter + 1))
    late = int(rng.integers(0, jitter + 1))
    return p.start - timedelta(days=early), p.end + timedelta(days=late), True


# --- Neighborhood clusters (section 12.2 step 4) ----------------------------------------------


def _name_key(name: str) -> str:
    return "".join(name.split()).lower()


@dataclass(frozen=True)
class ClusterLookup:
    by_name: dict[str, str]
    by_zip: dict[str, str]
    centres: dict[str, tuple[float, float]]

    def cluster_of(self, name: str, zip_code: str | None, lat: float, lon: float) -> tuple[str, str]:
        """(cluster, how): by listed name, else by ZIP majority, else by the nearest centre."""
        if (c := self.by_name.get(_name_key(name))) is not None:
            return c, "name"
        if zip_code is not None and (c := self.by_zip.get(zip_code)) is not None:
            return c, "zip"
        nearest = min(self.centres, key=lambda k: commute.haversine_mi(lat, lon, *self.centres[k]))
        return nearest, "nearest"


def build_cluster_lookup(usable: pd.DataFrame) -> ClusterLookup:
    by_name = {_name_key(n): c for c, names in gc.CLUSTERS.items() for n in names}
    listed = usable.assign(cluster=usable["neighborhood"].map(lambda n: by_name.get(_name_key(n))))
    listed = listed[listed["cluster"].notna()]
    by_zip: dict[str, str] = {}
    for z, group in listed[listed["zip"].notna()].groupby("zip", sort=True):
        counts = Counter(group["cluster"])
        by_zip[z] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    centres = {c: (float(g["lat"].mean()), float(g["lon"].mean()))
               for c, g in listed.groupby("cluster", sort=True)}
    return ClusterLookup(by_name=by_name, by_zip=by_zip, centres=centres)


# --- Pool table -------------------------------------------------------------------------------


def _int_or_none(x: Any) -> int | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else int(x)


def build_pool(cands: pd.DataFrame, selection: PoolSelection) -> pd.DataFrame:
    """One row per pool room, pool_id 1..N in listing_id order, with its assigned dates."""
    rng = rng_for("dates")
    rows = []
    for pool_id, i in enumerate(sorted(selection.assigned), start=1):
        c = cands.iloc[i]
        period = selection.assigned[i]
        fit = selection.fits[i]
        start, end, adjusted = assign_dates(fit, c["available_from"], c["available_to"], period, rng)
        rows.append({
            "pool_id": pool_id,
            "source": "scraped",
            "origin": c["source"],  # craigslist / portal (the scrape's source, for stratification)
            "source_listing_id": c["listing_id"],
            "period": period,
            "date_fit": fit.kind,
            "dates_adjusted": adjusted,
            "neighborhood": c["neighborhood"],
            "neighborhood_filled": bool(c["neighborhood_filled"]),
            "zip": c["zip"],
            "lat": float(c["lat"]),
            "lon": float(c["lon"]),
            "room_type": "private_room",
            "beds": _int_or_none(c["beds"]),
            "baths": None if pd.isna(c["baths"]) else float(c["baths"]),
            "rent": int(round(float(c["price_low"]))),
            "start_date": start,
            "end_date": end,
            "furnished": bool(c["furnished"]),
            "laundry_in_unit": bool(c["laundry_in_unit"]),
            "private_bath": bool(c["private_bath"]),
            "step_free": bool(c["wheelchair_accessible"]),
            "elevator": bool(c["elevator"]),
            "parking": bool(c["parking"]),
            "air_conditioning": bool(c["air_conditioning"]),
            "nearest_mbta_station": c["nearest_mbta_station"],
            "nearest_mbta_walk_min_est": _int_or_none(c["nearest_mbta_walk_min_est"]),
            # stated preferences, used only to seed the household (not written to the CSV)
            "_pref_no_smoking": c["pref_no_smoking"], "_pref_quiet": c["pref_quiet"],
            "_pref_clean": c["pref_clean"], "_pref_no_parties": c["pref_no_parties"],
            "_pets_text": c["pets_text"],
        })
    return pd.DataFrame(rows)


def pick_not_live(pool: pd.DataFrame) -> pd.Series:
    """Section 15.2: ~15 rooms shown as filled or pending, from rooms over the mid price band
    (budget cells above that have rooms to spare), the same number from each period."""
    rng = rng_for("not_live")
    status = pd.Series("live", index=pool.index, dtype=object)
    per_period = config.N_BACKGROUND_NOT_LIVE // len(PERIOD_KEYS)
    for p in PERIOD_KEYS:
        options = pool.index[(pool["period"] == p) & (pool["rent"] > config.POOL_MID_PRICE_RANGE[1])].tolist()
        chosen = sorted(rng.choice(options, size=min(per_period, len(options)), replace=False).tolist())
        for n, idx in enumerate(chosen):
            status[idx] = "filled" if n < (per_period + 1) // 2 else "pending_landlord"
    return status


# --- 2. Coverage (section 16.3, eligibility half) ----------------------------------------------


def eligibility_listing(row: Mapping[str, Any], status: str | None = None) -> EligibilityListing:
    return EligibilityListing(
        status=status or row.get("demo_status", "live"),
        landlord_verified=True, rent=int(row["rent"]), start_date=row["start_date"],
        end_date=row["end_date"], step_free=bool(row["step_free"]), elevator=bool(row["elevator"]),
    )


def coverage_counts(pool: pd.DataFrame) -> dict[tuple[str, int], int]:
    """Eligible live rooms for each period x budget step, default request (no step-free need)."""
    listings = [eligibility_listing(r) for r in pool.to_dict("records")]
    counts = {}
    for p in config.CO_OP_PERIODS:
        for budget in BUDGET_STEPS:
            request = EligibilityRequest(p.start, p.end, budget, needs_step_free=False)
            counts[(p.key, budget)] = sum(check_eligibility(l, request).ok for l in listings)
    return counts


def _synthetic_room(pool: pd.DataFrame, template: pd.Series, rent: int, period: Any) -> dict[str, Any]:
    """One synthetic listing: room facts and place from a scraped candidate, the given rent, the
    whole period's dates; source = "synthetic" (section 12.2)."""
    row = pool.iloc[0].to_dict()  # same columns as the pool; every fact is overwritten below
    row.update({
        "pool_id": int(pool["pool_id"].max()) + 1, "source": "synthetic", "origin": "synthetic",
        "source_listing_id": None, "period": period.key, "date_fit": "synthetic",
        "dates_adjusted": False, "neighborhood": template["neighborhood"],
        "neighborhood_filled": bool(template["neighborhood_filled"]), "zip": template["zip"],
        "lat": float(template["lat"]), "lon": float(template["lon"]), "rent": rent,
        "start_date": period.start, "end_date": period.end, "demo_status": "live",
        "furnished": bool(template["furnished"]), "laundry_in_unit": bool(template["laundry_in_unit"]),
        "private_bath": bool(template["private_bath"]), "step_free": bool(template["wheelchair_accessible"]),
        "elevator": bool(template["elevator"]), "parking": bool(template["parking"]),
        "air_conditioning": bool(template["air_conditioning"]),
        "nearest_mbta_station": template["nearest_mbta_station"],
        "nearest_mbta_walk_min_est": _int_or_none(template["nearest_mbta_walk_min_est"]),
        "beds": _int_or_none(template["beds"]),
        "baths": None if pd.isna(template["baths"]) else float(template["baths"]),
        "_pref_no_smoking": pd.NA, "_pref_quiet": pd.NA, "_pref_clean": pd.NA,
        "_pref_no_parties": pd.NA, "_pets_text": None,
    })
    return row


def priced_synthetic(rng: np.random.Generator, cands: pd.DataFrame, reference: PlaceReference,
                     lo: float, hi: float) -> tuple[pd.Series, int]:
    """A place and a rent in (lo, hi] that R-FLAG-01 does not flag there (Part 0 A2). The rent is
    drawn from the candidates priced in (lo, hi] and raised to the place's floor (60% of its
    median, rounded up to $25); a place whose floor is above hi is skipped for another draw."""
    rents = cands.loc[(cands["price_low"] > lo) & (cands["price_low"] <= hi), "price_low"]
    for _ in range(config.SYNTHETIC_PLACE_TRIES):
        template = cands.iloc[int(rng.integers(len(cands)))]
        drawn = int(round(rents.iloc[int(rng.integers(len(rents)))])) if len(rents) else int(hi)
        rent = max(drawn, rent_floor(reference(template)))
        if lo < rent <= hi:
            return template, rent
    raise RuntimeError(f"no candidate place can price a room in (${lo:,.0f}, ${hi:,.0f}] at 60% of its median")


def top_up(pool: pd.DataFrame, cands: pd.DataFrame,
           reference: PlaceReference | None = None) -> tuple[pd.DataFrame, int]:
    """Add the fewest synthetic listings that make coverage pass (section 12.2). Facts come from a
    scraped candidate whose place lets the rent (at most the failing cell's budget) pass the price
    check; dates are the period's; source = "synthetic"."""
    rng = rng_for("top_up")
    reference = reference or place_reference()
    added = 0
    while True:
        counts = coverage_counts(pool)
        failing = sorted((n, PERIOD_KEYS.index(k[0]), k[1]) for k, n in counts.items() if n < config.MIN_ELIGIBLE)
        if not failing:
            return pool, added
        _, period_index, budget = failing[0]
        period = config.CO_OP_PERIODS[period_index]
        template, rent = priced_synthetic(rng, cands, reference, 0, budget)
        pool = pd.concat([pool, pd.DataFrame([_synthetic_room(pool, template, rent, period)])], ignore_index=True)
        added += 1


def gap_top_up(pool: pd.DataFrame, cands: pd.DataFrame,
               reference: PlaceReference | None = None) -> tuple[pd.DataFrame, dict[str, int]]:
    """Add GAP_TOP_UP_ROOMS synthetic rooms per period at or below POOL_LOW_PRICE_MAX, covering
    the whole period, for the contrast-gap half of section 16.3 (option (iii), 2026-12-03). Place
    and room facts come from a scraped candidate whose place lets a low-band rent pass the price
    check (Part 0 A2)."""
    rng = rng_for("gap_top_up")
    reference = reference or place_reference()
    added: dict[str, int] = {}
    for period in config.CO_OP_PERIODS:
        for _ in range(gc.GAP_TOP_UP_ROOMS.get(period.key, 0)):
            template, rent = priced_synthetic(rng, cands, reference, 0, config.POOL_LOW_PRICE_MAX)
            pool = pd.concat([pool, pd.DataFrame([_synthetic_room(pool, template, rent, period)])], ignore_index=True)
            added[period.key] = added.get(period.key, 0) + 1
    return pool, added


# --- 3. Households (section 12.2 step 2) ------------------------------------------------------


def _stated(x: Any) -> bool:
    return x is not None and not (x is pd.NA) and not (isinstance(x, float) and math.isnan(x)) and bool(x)


def add_households(pool: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Sublessor name, roommate names and household answers for every room. Stated scraped
    preferences set the matching answer; blanks are drawn from the distributions."""
    rng = rng_for("households")
    roommate_rng = rng_for("roommates")
    fake = faker_for("household_names")
    stated = Counter()
    out = []
    for row in pool.to_dict("records"):
        answers = {q: choose(rng, w) for q, w in gc.HOUSEHOLD_ANSWER_WEIGHTS.items()}
        smoking_ok = bool(rng.random() < gc.HOUSEHOLD_SMOKING_OK_P)
        pets_ok = bool(rng.random() < gc.HOUSEHOLD_PETS_OK_P)
        if _stated(row["_pref_quiet"]):
            answers["noise"] = "quiet"; stated["pref_quiet"] += 1
        if _stated(row["_pref_clean"]):
            answers["cleanliness"] = "very_tidy"; stated["pref_clean"] += 1
        if _stated(row["_pref_no_parties"]):
            answers["guests"] = "rarely"; stated["pref_no_parties"] += 1
        if _stated(row["_pref_no_smoking"]):
            smoking_ok = False; stated["pref_no_smoking"] += 1
        if row["_pets_text"] in ("allowed", "not_allowed"):
            pets_ok = row["_pets_text"] == "allowed"; stated["pets_text"] += 1

        size = unit_bedrooms(row)
        if size is None:
            n_roommates = int(choose(roommate_rng, gc.ROOMMATES_IF_SHARED))
        else:
            n_roommates = int(min(gc.MAX_ROOMMATES, size - 1))
        sublessor = fake.first_name()
        names: list[str] = []
        while len(names) < n_roommates:
            name = fake.first_name()
            if name != sublessor and name not in names:
                names.append(name)
        out.append({
            **row, "sublessor_name": sublessor, "roommate_names": json.dumps(names),
            "household_bedtime": answers["bedtime"], "household_cleanliness": answers["cleanliness"],
            "household_guests": answers["guests"], "household_noise": answers["noise"],
            "household_smoking_ok": smoking_ok, "household_pets_ok": pets_ok,
            # not written to the CSV: may ensure_smoking_pets_households change this household?
            "_smoking_pets_open": not _stated(row["_pref_no_smoking"]) and row["_pets_text"] != "not_allowed",
        })
    return pd.DataFrame(out), dict(stated)


def ensure_smoking_pets_households(pool: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Give each co-op period x price band at least SMOKING_PETS_HOUSEHOLDS_PER_BAND live rooms
    whose household allows both smoking and pets (step 5 option (a), section 16.3). Only drawn
    households change: never one whose scrape states "no smoking" or "no pets". Returns the pool
    and how many households changed per period."""
    rng = rng_for("smoking_pets_households")
    pool = pool.copy()
    changed: Counter[str] = Counter()
    live = pool[pool["demo_status"] == "live"]
    for (period, band), rows in sorted(live.groupby([live["period"], live["rent"].map(price_band)])):
        both = rows["household_smoking_ok"] & rows["household_pets_ok"]
        need = gc.SMOKING_PETS_HOUSEHOLDS_PER_BAND - int(both.sum())
        options = rows.index[~both & rows["_smoking_pets_open"]].tolist()
        if need <= 0 or not options:
            continue
        picked = rng.choice(options, size=min(need, len(options)), replace=False)
        pool.loc[picked, ["household_smoking_ok", "household_pets_ok"]] = True
        changed[period] += len(picked)
    return pool, dict(changed)


def unit_bedrooms(row: Mapping[str, Any]) -> int | None:
    """The apartment's bedroom count when the data states one, else None ("shared apartment").

    A scraped private room's `beds` is usually the room on offer (Craigslist "1BR" room posts),
    so only beds >= 2 is read as the unit's size; 0, 1 or blank says nothing about it (R-ML-02).
    """
    beds = row["beds"]
    if beds is None or pd.isna(beds) or int(beds) < 2:
        return None
    return int(beds)


def describe(row: Mapping[str, Any]) -> str:
    """Generated listing description, built from room facts only (R-DATA-01, R-ML-02)."""
    size = unit_bedrooms(row)
    unit = "shared apartment" if size is None else f"{size}-bedroom apartment"
    parts = [f"Private room in a {unit} in {row['neighborhood']}."]
    facts = [label for column, label in (
        ("furnished", "Furnished"), ("laundry_in_unit", "In-unit laundry"),
        ("private_bath", "Private bathroom"), ("step_free", "Step-free entry"),
        ("elevator", "Elevator"), ("air_conditioning", "Air conditioning"), ("parking", "Parking"),
    ) if row[column]]
    if facts:
        parts.append(" · ".join(facts) + ".")
    walk = row["nearest_mbta_walk_min_est"]
    if isinstance(row["nearest_mbta_station"], str) and walk is not None and not pd.isna(walk):
        parts.append(f"About {int(walk)} min walk to {row['nearest_mbta_station']} (estimate).")
    n = len(json.loads(row["roommate_names"]))
    parts.append(f"{n} roommate{'s' if n != 1 else ''} staying.")
    return " ".join(parts)


# --- 4. Subletters and their hidden preferences (section 12.2 steps 3-4) ----------------------


@dataclass(frozen=True)
class Hidden:
    """One subletter's hidden preferences. Never written to the CSVs."""

    persona: str
    w_commute: float
    w_price: float
    w_habits: float
    tolerance: float
    cliff: float
    pickiness: float
    favourite: str
    disliked: str
    taste: float
    nonsmoker_hard_no: bool
    pet_avoider: bool


def make_subletters(n: int, first_id: int) -> tuple[list[dict[str, Any]], list[Hidden]]:
    rng = rng_for("subletters")
    fake = faker_for("subletter_names")
    schools = [s for s in SCHOOL_DOMAINS if s != SUBLESSOR_SCHOOL] + [SUBLESSOR_SCHOOL]
    clusters = list(gc.CLUSTERS)
    users, hidden = [], []
    for k in range(n):
        uid = first_id + k
        period = PERIODS[choose(rng, gc.PERIOD_WEIGHTS)]
        j = gc.PERIOD_JITTER_DAYS
        start = period.start + timedelta(days=int(rng.integers(-j, j + 1)))
        end = period.end + timedelta(days=int(rng.integers(-j, j + 1)))
        budget = float(rng.normal(gc.BUDGET_MEAN, gc.BUDGET_SD))
        budget = int(min(config.BUDGET_MAX, max(config.BUDGET_MIN, config.BUDGET_STEP * round(budget / config.BUDGET_STEP))))
        work_area = choose(rng, gc.WORK_AREA_WEIGHTS)
        answers = {q: choose(rng, w) for q, w in gc.SUBLETTER_ANSWER_WEIGHTS.items()}
        needs_furnished = choose(rng, gc.NEEDS_FURNISHED_WEIGHTS)
        wants_private_bath = bool(rng.random() < gc.WANTS_PRIVATE_BATH_P)
        needs_step_free = bool(rng.random() < gc.NEEDS_STEP_FREE_P)
        school = schools[int(rng.integers(len(schools)))]

        persona = choose(rng, {k2: p.share for k2, p in gc.PERSONAS.items()})
        weights = gc.PERSONAS[persona]
        jit = np.exp(rng.normal(0.0, gc.WEIGHT_JITTER_SD, size=3))
        fav = int(rng.integers(len(clusters)))
        dis = int(rng.integers(len(clusters) - 1))
        dis = dis if dis < fav else dis + 1  # a different cluster
        hidden.append(Hidden(
            persona=persona,
            w_commute=float(weights.commute * jit[0]), w_price=float(weights.price * jit[1]),
            w_habits=float(weights.habits * jit[2]),
            tolerance=float(rng.uniform(*gc.COMMUTE_TOLERANCE_MIN)),
            cliff=float(rng.uniform(*gc.PRICE_CLIFF_START)),
            pickiness=float(rng.normal(0.0, gc.PICKINESS_SD)),
            favourite=clusters[fav], disliked=clusters[dis],
            taste=float(max(0.0, rng.normal(gc.CLUSTER_TASTE_MEAN, gc.CLUSTER_TASTE_SD))),
            nonsmoker_hard_no=bool(rng.random() < gc.NONSMOKER_HARD_NO_P),
            pet_avoider=bool(rng.random() < gc.PET_AVOIDER_P),
        ))
        name = fake.first_name()
        users.append({
            "user_id": uid, "role": "subletter", "display_name": name,
            "email": f"{name.lower()}.demo{uid}@{SCHOOL_DOMAINS[school]}", "school": school,
            "verification_status": "verified", "period": period.key,
            "start_date": start, "end_date": end, "budget": budget, "work_area": work_area,
            "needs_furnished": needs_furnished, "wants_private_bath": wants_private_bath,
            "needs_step_free": needs_step_free, **answers,
        })
    return users, hidden


def subletter_utility(h: Hidden, f: Mapping[str, float], sub: SubletterProfile,
                      hh: HouseholdAnswers, cluster: str) -> float:
    """Hidden utility of a room for a subletter (logit scale, before offset and noise)."""
    u_commute = -(max(0.0, f["commute_min"] - h.tolerance) / gc.COMMUTE_SCALE_MIN) ** gc.COMMUTE_EXPONENT
    r = f["price_ratio"]
    cliff = min(1.0, max(0.0, (r - h.cliff) / gc.PRICE_CLIFF_WIDTH))
    u_price = -gc.PRICE_SLOPE * (r - gc.PRICE_PIVOT) - gc.PRICE_CLIFF_DROP * cliff
    bedtime = gc.BEDTIME_MISMATCH * (1 - f["bedtime_match"])
    if hh.noise == "lively":
        bedtime *= gc.LIVELY_BEDTIME_MULTIPLIER
    u_habits = -(bedtime + gc.CLEANLINESS_PER_STEP * f["cleanliness_diff"]
                 + gc.GUESTS_PER_STEP * f["guests_diff"] + gc.NOISE_PER_STEP * f["noise_diff"])
    deal = 0.0
    if sub.smoking == "no" and hh.smoking_ok:
        deal -= gc.NONSMOKER_HARD_NO if h.nonsmoker_hard_no else gc.NONSMOKER_SOFT
    if sub.smoking == "yes" and not hh.smoking_ok:
        deal -= gc.SMOKER_IN_NO_SMOKING_HOUSE
    if sub.pets == "has_pet" and not hh.pets_ok:
        deal -= gc.PET_IN_NO_PETS_HOUSE
    if sub.pets == "none" and hh.pets_ok and h.pet_avoider:
        deal -= gc.PET_AVOIDER
    needs = (-gc.FURNISHED_UNMET * (1 - f["furnished_match"])
             - gc.PRIVATE_BATH_UNMET * (1 - f["private_bath_match"])
             + gc.LAUNDRY_BONUS * f["laundry_in_unit"])
    dates = gc.DATE_OVERLAP_WEIGHT * (f["date_overlap_frac"] - 1) - gc.DATE_COVERAGE_WEIGHT * (1 - f["coverage_frac"])
    taste = h.taste if cluster == h.favourite else (-gc.DISLIKED_FRACTION * h.taste if cluster == h.disliked else 0.0)
    return (h.w_commute * u_commute + h.w_price * u_price + h.w_habits * u_habits
            + deal + needs + dates + taste + h.pickiness)


def household_utility(f: Mapping[str, float], sub: SubletterProfile, hh: HouseholdAnswers,
                      pickiness: float) -> float:
    """Hidden utility of a subletter for a household (logit scale, before offset and noise)."""
    bedtime = gc.H_BEDTIME_MISMATCH * (1 - f["bedtime_match"])
    if hh.noise == "lively":
        bedtime *= gc.H_LIVELY_BEDTIME_MULTIPLIER
    clean = gc.H_CLEANLINESS_PER_STEP * f["cleanliness_diff"]
    if hh.cleanliness == "very_tidy":
        clean *= gc.H_TIDY_CLEANLINESS_MULTIPLIER
    noise = gc.H_NOISE_PER_STEP * f["noise_diff"]
    if hh.noise == "quiet":
        noise *= gc.H_QUIET_NOISE_MULTIPLIER
    v = -(bedtime + clean + noise + gc.H_GUESTS_PER_STEP * f["guests_diff"])
    if sub.smoking == "yes" and not hh.smoking_ok:
        v -= gc.H_SMOKER_IN_NO_SMOKING_HOUSE
    v -= gc.H_PET_IN_NO_PETS_HOUSE * f["pets_conflict"]
    v += gc.H_COVERAGE_WEIGHT * (f["coverage_frac"] - 1) + gc.H_NOTE_BONUS * f["note_present"]
    return v + pickiness


# --- 5-6. Swipes and outcomes (section 12.2 steps 5-6) ----------------------------------------


@dataclass
class Simulation:
    swipes: pd.DataFrame
    outcomes: pd.DataFrame
    cards_per_subletter: list[int]


def simulate(pool: pd.DataFrame, users: list[dict[str, Any]], hidden: list[Hidden],
             clusters: Mapping[int, str]) -> Simulation:
    rows = pool.to_dict("records")
    by_pool = {r["pool_id"]: r for r in rows}
    facts = {r["pool_id"]: ListingFacts.from_record(r) for r in rows}
    households = {r["pool_id"]: HouseholdAnswers.from_record(r) for r in rows}
    elig_listing = {r["pool_id"]: eligibility_listing(r, status="live") for r in rows}  # all rooms were live once
    profiles = [SubletterProfile.from_record(u) for u in users]
    commute_cache: dict[tuple[int, str], int] = {}

    def commute_of(pool_id: int, area: str) -> int:
        key = (pool_id, area)
        if key not in commute_cache:
            r = by_pool[pool_id]
            commute_cache[key] = commute.commute_min(float(r["lat"]), float(r["lon"]), area)
        return commute_cache[key]

    def features(pool_id: int, s: int, note: bool = False) -> dict[str, float]:
        return pair_features(facts[pool_id], households[pool_id], profiles[s],
                             commute_min=commute_of(pool_id, profiles[s].work_area), note_present=note)

    eligible: list[list[int]] = []
    for u in users:
        request = EligibilityRequest(u["start_date"], u["end_date"], int(u["budget"]), bool(u["needs_step_free"]))
        eligible.append([pid for pid in sorted(by_pool) if check_eligibility(elig_listing[pid], request).ok])

    swipes: list[dict[str, Any]] = []
    rng = rng_for("subletter_swipes")
    liked: dict[tuple[int, int], str] = {}  # (pool_id, subletter index) -> note ("" if none)
    cards = []
    for s, u in enumerate(users):
        deck = [int(x) for x in rng.permutation(eligible[s])[: config.MAX_CARDS_PER_SUBLETTER]]
        cards.append(len(deck))
        for seq, pid in enumerate(deck, start=1):
            f = features(pid, s)
            utility = subletter_utility(hidden[s], f, profiles[s], households[pid], clusters[pid])
            like = utility + gc.SUBLETTER_OFFSET + float(rng.logistic()) > 0
            note = ""
            if like and rng.random() < gc.NOTE_P[hidden[s].persona]:
                note = gc.NOTE_TEMPLATES[int(rng.integers(len(gc.NOTE_TEMPLATES)))]
            if like:
                liked[(pid, s)] = note
            swipes.append({"side": "subletter", "from_user_id": u["user_id"],
                           "to_user_id": by_pool[pid]["sublessor_id"], "listing_id": pid,
                           "seq": seq, "liked": bool(like), "note": note})

    eligible_for_room: dict[int, list[int]] = {pid: [] for pid in by_pool}
    for s, pids in enumerate(eligible):
        for pid in pids:
            eligible_for_room[pid].append(s)
    rng = rng_for("household_swipes")
    mutual: list[tuple[int, int]] = []
    for pid in sorted(by_pool):
        pickiness = float(rng.normal(0.0, gc.H_PICKINESS_SD))
        likers = sorted(s for (p, s) in liked if p == pid)
        others = [s for s in eligible_for_room[pid] if (pid, s) not in liked]
        extra = rng.choice(others, size=min(gc.HOUSEHOLD_EXTRA_REVIEWS, len(others)), replace=False).tolist() if others else []
        reviewed = [int(x) for x in rng.permutation(likers + [int(e) for e in extra])]
        for seq, s in enumerate(reviewed, start=1):
            note = liked.get((pid, s), "")
            f = features(pid, s, note=bool(note))
            like = household_utility(f, profiles[s], households[pid], pickiness) + gc.HOUSEHOLD_OFFSET \
                + float(rng.logistic()) > 0
            swipes.append({"side": "household", "from_user_id": by_pool[pid]["sublessor_id"],
                           "to_user_id": users[s]["user_id"], "listing_id": pid,
                           "seq": seq, "liked": bool(like), "note": ""})
            if like and (pid, s) in liked:
                mutual.append((pid, s))

    rng = rng_for("outcomes")
    outcomes = []
    for n, (pid, s) in enumerate(sorted(mutual), start=1):
        f = features(pid, s, note=bool(liked[(pid, s)]))
        p = sigmoid(gc.OUTCOME_INTERCEPT + gc.OUTCOME_HABIT_WEIGHT * rules.habit_match(f))
        outcomes.append({"outcome_id": n, "listing_id": pid, "subletter_id": users[s]["user_id"],
                         "sublessor_id": by_pool[pid]["sublessor_id"],
                         "worked_out": bool(rng.random() < p), "synthetic": True})

    frame = pd.DataFrame(swipes)
    frame.insert(0, "swipe_id", range(1, len(frame) + 1))
    frame["synthetic"] = True
    return Simulation(swipes=frame, outcomes=pd.DataFrame(outcomes), cards_per_subletter=cards)


# --- 7. Output -------------------------------------------------------------------------------

LISTING_COLUMNS = (
    "pool_id", "sublessor_id", "source", "origin", "source_listing_id", "synthetic", "demo_status",
    "period", "date_fit", "dates_adjusted", "neighborhood", "neighborhood_filled", "zip", "lat",
    "lon", "room_type", "beds", "baths", "rent", "start_date", "end_date", "furnished",
    "laundry_in_unit", "private_bath", "step_free", "elevator", "parking", "air_conditioning",
    "nearest_mbta_station", "nearest_mbta_walk_min_est", "generated_description",
    "roommate_names", "household_bedtime", "household_cleanliness", "household_guests",
    "household_noise", "household_smoking_ok", "household_pets_ok",
)
USER_COLUMNS = (
    "user_id", "role", "display_name", "email", "school", "verification_status", "synthetic",
    "period", "start_date", "end_date", "budget", "work_area", "needs_furnished",
    "wants_private_bath", "needs_step_free", *config.SUBLETTER_QUESTIONS,
)


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, lineterminator="\n")


HIDDEN_TRUTH_NAME = "hidden_truth.json"


def _jsonable(value: Any) -> Any:
    if isinstance(value, tuple) and hasattr(value, "_asdict"):  # NamedTuple (Persona)
        return {k: _jsonable(v) for k, v in value._asdict().items()}
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    return value


def hidden_truth(users: list[dict[str, Any]], hidden: list[Hidden], clusters: Mapping[int, str]) -> dict[str, Any]:
    """The hidden preferences, for step 4's printed comparison only (team decision, 2026-12-02).

    ml/train.py reads this file only to print learned effects next to the truth; it never fits,
    stops early or calibrates on it (a step 4 test trains with the file deleted). It lives in
    ml/data/ (gitignored) and never reaches the app.
    """
    constants = {name: _jsonable(getattr(gc, name)) for name in sorted(vars(gc))
                 if name.isupper() and name != "NOTE_TEMPLATES"}
    return {
        "purpose": "Printed comparison in ml/train.py only. Never a training input.",
        "synthetic": True,
        "constants": constants,
        "room_clusters": {str(pid): clusters[pid] for pid in sorted(clusters)},
        "subletters": {str(u["user_id"]): {k: (round(v, 6) if isinstance(v, float) else v)
                                           for k, v in vars(h).items() if not k.startswith("_")}
                       for u, h in zip(users, hidden)},
    }


@dataclass
class Report:
    counts: dict[str, int]
    failed_targets: list[str]
    top_ups: int
    pool: pd.DataFrame
    coverage: dict[tuple[str, int], int]
    room_clusters: dict[int, tuple[str, str]]  # pool_id -> (cluster, how it was assigned)
    stated: dict[str, int]
    smoking_pets: dict[str, int]  # period -> households changed by ensure_smoking_pets_households
    gap_top_ups: dict[str, int]  # period -> synthetic rooms added by gap_top_up
    price_flagged: dict[str, int]  # period -> pool rooms R-FLAG-01 flags (always empty)
    swipes: pd.DataFrame
    outcomes: pd.DataFrame
    personas: dict[int, str]  # user_id -> persona (for the report only, never written)
    cards: list[int]
    users: pd.DataFrame


def generate(out_dir: Path | None = None, card_path: Path | None = None) -> Report:
    """Build everything and write the CSVs and the data card. Returns the numbers it reports."""
    out_dir = Path(out_dir or config.ML_DATA_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    usable = snapshot.load_usable()
    reference = place_reference()
    cands, counts = load_candidates(usable, reference)
    selection = select_pool(cands, rng_for("pool"))
    pool = build_pool(cands, selection)
    pool["demo_status"] = pick_not_live(pool)
    pool, top_ups = top_up(pool, cands, reference)
    pool, gap_top_ups = gap_top_up(pool, cands, reference)
    pool["sublessor_id"] = config.N_TRAINING_SUBLETTERS + pool["pool_id"]
    pool, stated = add_households(pool)
    pool, smoking_pets = ensure_smoking_pets_households(pool)
    pool["generated_description"] = [describe(r) for r in pool.to_dict("records")]
    pool["synthetic"] = True

    lookup = build_cluster_lookup(usable)
    room_clusters = {int(r["pool_id"]): lookup.cluster_of(r["neighborhood"], r["zip"], float(r["lat"]), float(r["lon"]))
                     for r in pool.to_dict("records")}
    clusters = {pid: c for pid, (c, _) in room_clusters.items()}

    price_flagged: Counter[str] = Counter()  # Part 0 A: must stay empty
    for r in pool.to_dict("records"):
        own = r["source_listing_id"] if isinstance(r["source_listing_id"], str) else None
        if rules.price_low_flag(int(r["rent"]), reference(r, own)) is not None:
            price_flagged[r["period"]] += 1
    if price_flagged:
        raise RuntimeError(f"pool rooms priced under 60% of their median: {dict(price_flagged)}")

    users, hidden = make_subletters(config.N_TRAINING_SUBLETTERS, first_id=1)
    sim = simulate(pool, users, hidden, clusters)

    sublessors = [{
        "user_id": int(r["sublessor_id"]), "role": "sublessor", "display_name": r["sublessor_name"],
        "email": f"{r['sublessor_name'].lower()}.demo{int(r['sublessor_id'])}@{SCHOOL_DOMAINS[SUBLESSOR_SCHOOL]}",
        "school": SUBLESSOR_SCHOOL, "verification_status": "verified",
    } for r in pool.to_dict("records")]
    user_frame = pd.DataFrame(users + sublessors)
    user_frame["synthetic"] = True
    user_frame = user_frame.reindex(columns=list(USER_COLUMNS))

    for column in ("beds", "nearest_mbta_walk_min_est"):
        pool[column] = pool[column].astype("Int64")  # blanks stay blank, numbers print as integers
    user_frame["budget"] = user_frame["budget"].astype("Int64")
    _write_csv(pool.reindex(columns=list(LISTING_COLUMNS)), out_dir / "listings.csv")
    _write_csv(user_frame, out_dir / "users.csv")
    _write_csv(sim.swipes, out_dir / "swipes.csv")
    _write_csv(sim.outcomes, out_dir / "outcomes.csv")
    (out_dir / HIDDEN_TRUTH_NAME).write_text(
        json.dumps(hidden_truth(users, hidden, clusters), indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")

    report = Report(
        counts=counts, failed_targets=selection.failed_targets, top_ups=top_ups, pool=pool,
        coverage=coverage_counts(pool), room_clusters=room_clusters, stated=stated, smoking_pets=smoking_pets, gap_top_ups=gap_top_ups,
        price_flagged=dict(price_flagged), swipes=sim.swipes, outcomes=sim.outcomes,
        personas={u["user_id"]: h.persona for u, h in zip(users, hidden)},
        cards=sim.cards_per_subletter, users=user_frame,
    )
    Path(card_path or DATA_CARD_PATH).write_text(data_card(report), encoding="utf-8", newline="\n")
    return report


# --- Report and data card --------------------------------------------------------------------


def summary(report: Report) -> dict[str, Any]:
    """The numbers the step 3 report and the data card show."""
    pool, sw = report.pool, report.swipes
    per_period = {}
    for p in PERIOD_KEYS:
        rows = pool[pool["period"] == p]
        per_period[p] = {
            "rooms": len(rows),
            "live": int((rows["demo_status"] == "live").sum()),
            "dates_adjusted": int(rows["dates_adjusted"].sum()),
            "open_ended": int((rows["date_fit"] == OPEN_ENDED).sum()),
            "redated": int((rows["date_fit"] == REDATED).sum()),
            "low": int((rows["rent"] <= config.POOL_LOW_PRICE_MAX).sum()),
            "mid": int(rows["rent"].map(lambda r: price_band(r) == "mid").sum()),
            "price_flagged": report.price_flagged.get(p, 0),
            "synthetic": int((rows["source"] == "synthetic").sum()),
        }
    hoods = pool["neighborhood"].value_counts()
    sub = sw[sw["side"] == "subletter"]
    hh = sw[sw["side"] == "household"]
    persona_of = sub["from_user_id"].map(report.personas)
    lowest = min(report.coverage.values())
    min_cells = sorted((k for k, n in report.coverage.items() if n == lowest),
                       key=lambda k: (PERIOD_KEYS.index(k[0]), k[1]))
    return {
        "per_period": per_period,
        "largest_neighborhood": (hoods.index[0], int(hoods.iloc[0]), float(hoods.iloc[0] / len(pool))),
        "origins": pool["origin"].value_counts().to_dict(),
        "not_live": pool["demo_status"].value_counts().to_dict(),
        "min_count": lowest,
        "min_cells": min_cells,
        "cells_below": sum(1 for n in report.coverage.values() if n < config.MIN_ELIGIBLE),
        "subletter_swipes": len(sub), "subletter_like_rate": float(sub["liked"].mean()),
        "persona_like_rate": {k: float(g["liked"].mean()) for k, g in sub.groupby(persona_of, sort=True)},
        "persona_counts": dict(sorted(Counter(report.personas.values()).items())),
        "household_swipes": len(hh), "household_like_rate": float(hh["liked"].mean()),
        "notes": int((sub["note"] != "").sum()),
        "mutual_likes": len(report.outcomes),
        "worked_out_rate": float(report.outcomes["worked_out"].mean()) if len(report.outcomes) else 0.0,
        "subletters_under_30": sum(1 for n in report.cards if n < config.MAX_CARDS_PER_SUBLETTER),
        "subletters_no_cards": sum(1 for n in report.cards if n == 0),
    }


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def data_card(report: Report) -> str:
    s = summary(report)
    c = report.counts
    pp = s["per_period"]
    label = {p.key: p.label for p in config.CO_OP_PERIODS}
    lines = [
        "# DATA_CARD.md: synthetic training data",
        "",
        "Generated by `python -m ml.generate_training_data` (CLAUDE.md section 12.2). Do not edit by",
        "hand: rerun the generator. Every number below comes from the run that wrote `ml/data/`.",
        "",
        "## What this data is",
        "",
        "- **Everything is synthetic** (`synthetic=True` on every row). The rooms' facts are real",
        "  (from the frozen scrape); their sublessors, households, offers, the subletters, swipes and",
        "  outcomes are generated. Listings built from real rooms show \"Synthetic · real room facts\".",
        "- **No protected traits** are stored or generated (section 3). People have first names only.",
        "  Emails are fictional demo addresses.",
        "- **No scraped text.** The CSVs and this card carry no street address, URL, title or original",
        "  description (R-DATA-01). Each room gets a description built from its facts.",
        "- **One internal identifier is kept.** `listings.csv` has `source_listing_id`: the snapshot's",
        "  `listing_id` (`source:native_id`), which contains the scraped post's ID. It is there only to",
        "  trace a pool room back to its snapshot row (and to keep a room out of its own price",
        "  comparables). It is never a model feature and never displayed in the app (R-DATA-01).",
        "  Synthetic top-ups have none.",
        "- **Hidden preferences** are in `ml/generator_config.py`. Only the generator imports it, and",
        "  no CSV column carries them (persona, tolerances, clusters). The models must recover them",
        "  from swipes alone. The generator also writes them, with each room's cluster and each",
        "  subletter's draws, to `ml/data/hidden_truth.json`; `ml/train.py` reads that file only to",
        "  print learned effects next to the truth, never to fit, stop early or calibrate.",
        "- The generator is deterministic (`SEED = 4604`): running it twice gives byte-identical CSVs.",
        "",
        "## Source",
        "",
        f"- Snapshot: `demo/data_frozen/{config.LISTINGS_SNAPSHOT.name}`, SHA-256",
        f"  `{config.LISTINGS_SNAPSHOT_SHA256}` (checked on load).",
        f"- Usable rows (in the Boston area, not a price outlier): {c['usable']}.",
        f"- Active private rooms with a price at or under ${config.BUDGET_MAX:,}: {c['active_private_priced']};",
        f"  after dropping duplicates: {c['after_duplicates']}; after dropping rooms priced for the whole",
        f"  unit: {c['after_whole_unit_prices']}; after dropping rooms priced under 60% of their comparable median",
        f"  (R-FLAG-01): **{c['candidates']} candidates** ({c['price_flagged']} dropped).",
        "",
        "## Listings pool (`ml/data/listings.csv`)",
        "",
        f"- **{len(report.pool)} rooms**: {int((report.pool['source'] == 'scraped').sum())} real scraped rooms, "
        f"**{report.top_ups} synthetic top-ups** for the eligibility half of section 16.3 and "
        f"**{sum(report.gap_top_ups.values())} for its contrast-gap half**"
        + (" (" + ", ".join(f"{label[p]}: {n}" for p, n in report.gap_top_ups.items()) + ")" if report.gap_top_ups else "")
        + ". Gap top-ups (option (iii), 2026-12-03) cover the whole period at or below "
        f"${config.POOL_LOW_PRICE_MAX:,}; place and room facts come from a random scraped candidate, the rent from a "
        "random low-price one raised to at least 60% of the place's median (rounded up to $25), and the household is drawn. No count makes every seeded coverage cell pass, because "
        "each regeneration retrains the models; the counts (`GAP_TOP_UP_ROOMS`) were chosen by regenerating, "
        "retraining and scoring 2,000 fresh random answer sets (see `demo/TRACE.md`).",
        f"- Sources: " + ", ".join(f"{k} {v}" for k, v in sorted(s["origins"].items())) + ".",
        f"- Largest neighborhood: {s['largest_neighborhood'][0]}, {s['largest_neighborhood'][1]} rooms "
        f"({_pct(s['largest_neighborhood'][2])}; cap {_pct(config.POOL_MAX_NEIGHBORHOOD_SHARE)}).",
        f"- Neighborhood names filled from the ZIP (section 6.1): {int(report.pool['neighborhood_filled'].sum())} rooms.",
        "",
        f"| Period | Rooms | Live in the demo | Dates adjusted (open-ended / re-dated) | <= ${config.POOL_LOW_PRICE_MAX:,} | ${lo_hi_label()} | Synthetic |",
        "|---|---|---|---|---|---|---|",
    ]
    for p in PERIOD_KEYS:
        r = pp[p]
        lines.append(f"| {label[p]} | {r['rooms']} | {r['live']} | {r['dates_adjusted']} ({r['open_ended']} / {r['redated']}) "
                     f"| {r['low']} | {r['mid']} | {r['synthetic']} |")
    lines += [
        "",
        "Targets (section 12.2): 65 to 70 rooms per period, at least 12 at $1,000 or less and 15",
        "between $1,000 and $1,400 per period, both sources represented, no neighborhood over 15%.",
        "**Targets missed: " + ("; ".join(report.failed_targets) if report.failed_targets else "none") + ".**",
        "",
        "**Dates.** A room whose real dates cover at least 60% of a co-op period keeps them and is",
        "assigned that period. An open-ended room (no end date) available by a period's start gets that",
        "period's end date, and keeps its real start only if it is at most",
        f"{config.REAL_START_MAX_LEAD_DAYS} days before the period start (decision D); every other room is re-dated to its",
        f"period (start up to {config.REDATE_JITTER_DAYS} days early, end up to {config.REDATE_JITTER_DAYS} days late). "
        "`dates_adjusted=True` whenever a shown date is not",
        "the poster's own. Almost no scraped room has real dates in fall 2027, so **most fall rooms are",
        "re-dated**; the app must never show adjusted dates as the poster's own.",
        "",
        f"**Every room passes the price check (R-FLAG-01).** {report.counts['price_flagged']} candidates priced under 60%",
        "of their comparable median are left out (Part 0 A, 2026-12-03, reversing decision 3a), and every synthetic",
        f"top-up's rent is at least 60% of its place's median, rounded up to ${config.SYNTHETIC_RENT_STEP}, inside the band it",
        "fills; places where that is impossible are skipped. The generator checks every pool room with the reference",
        "the app uses (section 13.1) and stops if any is flagged. Seeded rooms go through the same check as any",
        "listing.",
        "",
        f"**Not live in the demo (section 15.2).** {sum(v for k, v in s['not_live'].items() if k != 'live')} rooms "
        f"(`demo_status`: " + ", ".join(f"{k} {v}" for k, v in sorted(s["not_live"].items()) if k != "live") + "), "
        f"{config.N_BACKGROUND_NOT_LIVE // len(PERIOD_KEYS)} per period,",
        f"all priced over ${config.POOL_MID_PRICE_RANGE[1]:,}, so the low budget steps keep every room. In training every pool room",
        "counts as live (each was live at some point).",
        "",
        f"**Coverage (section 16.3, eligibility half).** Lowest eligible live-room count over every period x",
        f"budget step: **{s['min_count']}**, at " + "; ".join(f"{label[p]}, ${b:,}" for p, b in s["min_cells"]) + "; "
        f"minimum required {config.MIN_ELIGIBLE}; cells below it: {s['cells_below']}.",
        "",
        "**Households.** One per room. Stated scraped preferences set the matching answer "
        "(" + ", ".join(f"{k} {v}" for k, v in sorted(report.stated.items())) + " rooms); every",
        "blank is drawn from the distributions below. Roommates: beds - 1 (up to 3) when `beds` is 2 or",
        "more; otherwise 1 or 2 (equal odds), because a scraped private room's `beds` is usually the room",
        "on offer, not the unit. Those rooms are described as \"Private room in a shared apartment\"",
        f"({sum(1 for r in report.pool.to_dict('records') if unit_bedrooms(r) is None)} rooms). Names are fictional first names (Faker, seeded).",
        "",
        f"**Smoking-and-pets-friendly households** (team decision, step 5 option (a)). After the draws, each",
        f"period x price band (<= ${config.POOL_LOW_PRICE_MAX:,}, ${lo_hi_label()}, above) gets at least "
        f"{gc.SMOKING_PETS_HOUSEHOLDS_PER_BAND} live rooms",
        "whose household allows both smoking and pets, so a smoker or pet owner on the live form still has a",
        "strong match (section 16.3). Only drawn households change, never one whose scrape states \"no",
        "smoking\" or \"no pets\". Households changed: "
        + "; ".join(f"{label[p]}: {report.smoking_pets.get(p, 0)}" for p in PERIOD_KEYS) + ". In the pool: "
        f"{int(report.pool['household_smoking_ok'].sum())} households allow smoking, "
        f"{int(report.pool['household_pets_ok'].sum())} allow pets, "
        f"{int((report.pool['household_smoking_ok'] & report.pool['household_pets_ok']).sum())} allow both "
        f"(of {len(report.pool)}).",
        "",
        "## Users (`ml/data/users.csv`)",
        "",
        f"- {config.N_TRAINING_SUBLETTERS} subletters and {len(report.pool)} sublessors (one per room). All verified.",
        f"- Subletter periods: equal thirds, start and end each moved up to {gc.PERIOD_JITTER_DAYS} days.",
        f"- Budgets: N({gc.BUDGET_MEAN}, {gc.BUDGET_SD}), clipped to ${config.BUDGET_MIN:,}-${config.BUDGET_MAX:,}, rounded to ${config.BUDGET_STEP}.",
        "- Work areas: " + ", ".join(f"{k} {v:.0%}" for k, v in gc.WORK_AREA_WEIGHTS.items()) + ".",
        "- Needs: furnished " + ", ".join(f"{k} {v:.0%}" for k, v in gc.NEEDS_FURNISHED_WEIGHTS.items())
        + f"; private bath wanted {gc.WANTS_PRIVATE_BATH_P:.0%}; step-free needed {gc.NEEDS_STEP_FREE_P:.0%}.",
        "",
        "| Answer | Subletters | Households (before stated preferences) |",
        "|---|---|---|",
    ]
    for q in config.SUBLETTER_QUESTIONS:
        sub_w = ", ".join(f"{k} {v:.0%}" for k, v in gc.SUBLETTER_ANSWER_WEIGHTS[q].items())
        if q in gc.HOUSEHOLD_ANSWER_WEIGHTS:
            hh_w = ", ".join(f"{k} {v:.0%}" for k, v in gc.HOUSEHOLD_ANSWER_WEIGHTS[q].items())
        elif q == "smoking":
            hh_w = f"smoking_ok {gc.HOUSEHOLD_SMOKING_OK_P:.0%}"
        else:
            hh_w = f"pets_ok {gc.HOUSEHOLD_PETS_OK_P:.0%}"
        lines.append(f"| {q} | {sub_w} | {hh_w} |")
    lines += [
        "",
        "## Hidden preferences (`ml/generator_config.py`)",
        "",
        "A subletter likes a room when `utility + offset + Logistic(0, 1) > 0`; a household likes a",
        "subletter the same way. Values below are what the generator used.",
        "",
        "**Subletter side.**",
        "",
        "| Persona | Share | Commute weight | Price weight | Habit weight | Like rate |",
        "|---|---|---|---|---|---|",
    ]
    for k, p in gc.PERSONAS.items():
        lines.append(f"| {k} | {p.share:.0%} | {p.commute} | {p.price} | {p.habits} | {_pct(s['persona_like_rate'].get(k, 0))} |")
    lines += [
        "",
        f"- Per person: each persona weight x lognormal(0, {gc.WEIGHT_JITTER_SD}); pickiness ~ N(0, {gc.PICKINESS_SD}).",
        f"- **Commute**: flat up to a personal tolerance T ~ Uniform{gc.COMMUTE_TOLERANCE_MIN} min, then",
        f"  `-(max(0, commute - T) / {gc.COMMUTE_SCALE_MIN}) ** {gc.COMMUTE_EXPONENT}`.",
        f"- **Price** (r = rent / budget): `-{gc.PRICE_SLOPE} * (r - {gc.PRICE_PIVOT})`, plus a cliff of up to",
        f"  -{gc.PRICE_CLIFF_DROP} over {gc.PRICE_CLIFF_WIDTH:.0%} of budget starting at k ~ Uniform{gc.PRICE_CLIFF_START} per person.",
        f"- **Habits** (x habit weight): bedtime mismatch -{gc.BEDTIME_MISMATCH}, **x{gc.LIVELY_BEDTIME_MULTIPLIER} when the household is",
        f"  lively** (interaction); cleanliness -{gc.CLEANLINESS_PER_STEP}, guests -{gc.GUESTS_PER_STEP}, noise -{gc.NOISE_PER_STEP} per step of difference.",
        f"- **Dealbreakers**: a smoking-ok household is -{gc.NONSMOKER_HARD_NO} for {gc.NONSMOKER_HARD_NO_P:.0%} of non-smokers and",
        f"  -{gc.NONSMOKER_SOFT} for the rest; a smoker in a no-smoking household -{gc.SMOKER_IN_NO_SMOKING_HOUSE}; a pet in a no-pets household",
        f"  -{gc.PET_IN_NO_PETS_HOUSE}; {gc.PET_AVOIDER_P:.0%} of pet-free people avoid pets_ok households (-{gc.PET_AVOIDER}).",
        f"- **Needs**: furnished need unmet -{gc.FURNISHED_UNMET}; wanted private bath missing -{gc.PRIVATE_BATH_UNMET}; in-unit laundry +{gc.LAUNDRY_BONUS}.",
        f"- **Dates**: `{gc.DATE_OVERLAP_WEIGHT} * (overlap - 1) - {gc.DATE_COVERAGE_WEIGHT} * (1 - coverage)`.",
        f"- **Neighborhood clusters** (content model cannot see them): favourite cluster +s, one different",
        f"  disliked cluster -{gc.DISLIKED_FRACTION} s, s ~ N({gc.CLUSTER_TASTE_MEAN}, {gc.CLUSTER_TASTE_SD}); both uniform at random,",
        "  independent of the work area.",
        f"- Offset: {gc.SUBLETTER_OFFSET} (set once at build time for the base like rate; never tuned on model results).",
        "",
        "**Household side.**",
        "",
        f"- Bedtime mismatch -{gc.H_BEDTIME_MISMATCH} (x{gc.H_LIVELY_BEDTIME_MULTIPLIER} when lively); cleanliness -{gc.H_CLEANLINESS_PER_STEP} per step",
        f"  (x{gc.H_TIDY_CLEANLINESS_MULTIPLIER} when very tidy); guests -{gc.H_GUESTS_PER_STEP} per step; noise -{gc.H_NOISE_PER_STEP} per step (x{gc.H_QUIET_NOISE_MULTIPLIER} when quiet).",
        f"- Smoker in a no-smoking household -{gc.H_SMOKER_IN_NO_SMOKING_HOUSE}; pet in a no-pets household -{gc.H_PET_IN_NO_PETS_HOUSE}.",
        f"- Dates: `+{gc.H_COVERAGE_WEIGHT} * (coverage - 1)`; a note on the like +{gc.H_NOTE_BONUS}; pickiness ~ N(0, {gc.H_PICKINESS_SD}) per household.",
        f"- Offset: {gc.HOUSEHOLD_OFFSET} (set once at build time).",
        "",
        "**Clusters.** Listed names, then how every other pool neighborhood was assigned:",
        "",
    ]
    per_cluster = Counter(c2 for c2, _ in report.room_clusters.values())
    for cl, names in gc.CLUSTERS.items():
        lines.append(f"- `{cl}` ({per_cluster.get(cl, 0)} pool rooms): {', '.join(names)}.")
    hood = dict(zip(report.pool["pool_id"], report.pool["neighborhood"]))
    fallback = Counter((hood[pid], c2, how) for pid, (c2, how) in report.room_clusters.items() if how != "name")
    lines += ["", "| Pool neighborhood not listed | Cluster | How | Pool rooms |", "|---|---|---|---|"]
    lines += [f"| {h} | `{c2}` | {'ZIP majority' if how == 'zip' else 'nearest cluster centre'} | {n} |"
              for (h, c2, how), n in sorted(fallback.items())]
    lines += [
        "",
        "## Swipes (`ml/data/swipes.csv`) and outcomes (`ml/data/outcomes.csv`)",
        "",
        f"- Each subletter sees up to {config.MAX_CARDS_PER_SUBLETTER} rooms that pass `core.eligibility.check_eligibility`, in random",
        f"  order (not ranked). {s['subletters_under_30']} subletters had fewer than {config.MAX_CARDS_PER_SUBLETTER} eligible rooms; "
        f"{s['subletters_no_cards']} had none.",
        f"- **Subletter swipes: {s['subletter_swipes']:,}**, like rate {_pct(s['subletter_like_rate'])}; "
        f"{s['notes']:,} likes carry a note (templates only; " + ", ".join(f"{k} {v:.0%}" for k, v in gc.NOTE_P.items()) + ").",
        f"- **Household swipes: {s['household_swipes']:,}**, like rate {_pct(s['household_like_rate'])}. Each household reviews every",
        f"  subletter who liked its room plus {gc.HOUSEHOLD_EXTRA_REVIEWS} eligible subletters who did not.",
        f"- **Mutual likes: {s['mutual_likes']:,}**. Outcomes: `worked_out` ~ Bernoulli(sigmoid({gc.OUTCOME_INTERCEPT} + {gc.OUTCOME_HABIT_WEIGHT} x habit_match));",
        f"  {_pct(s['worked_out_rate'])} worked out.",
        "- `seq` is each person's swipe order (the learning curve in section 12.5 reveals the first k).",
        "",
    ]
    return "\n".join(lines)


def print_report(report: Report) -> None:
    s = summary(report)
    print(f"Candidates: {report.counts['candidates']}  Pool: {len(report.pool)}  Top-ups: {report.top_ups}"
          f"  Gap top-ups: {report.gap_top_ups or 'none'}")
    print("Targets missed:", report.failed_targets or "none")
    for p, r in s["per_period"].items():
        print(f"  {p}: {r}")
    print("Largest neighborhood:", s["largest_neighborhood"], " Sources:", s["origins"])
    print("Not live:", s["not_live"], " Lowest coverage:", s["min_count"], "at", s["min_cells"],
          " Cells below:", s["cells_below"])
    print(f"Subletter swipes {s['subletter_swipes']}, like rate {s['subletter_like_rate']:.3f}; by persona",
          {k: round(v, 3) for k, v in s["persona_like_rate"].items()}, s["persona_counts"])
    print(f"Household swipes {s['household_swipes']}, like rate {s['household_like_rate']:.3f}")
    print(f"Mutual likes {s['mutual_likes']}, worked out {s['worked_out_rate']:.3f}; notes {s['notes']}")
    print(f"Subletters with < 30 cards: {s['subletters_under_30']} (none: {s['subletters_no_cards']})")
    pool = report.pool
    print("Smoking-and-pets households changed:", report.smoking_pets,
          f" smoking_ok {int(pool['household_smoking_ok'].sum())}, pets_ok {int(pool['household_pets_ok'].sum())},"
          f" both {int((pool['household_smoking_ok'] & pool['household_pets_ok']).sum())} of {len(pool)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=None, help="output folder (default ml/data/)")
    parser.add_argument("--card", type=Path, default=None, help="data card path (default ml/DATA_CARD.md)")
    args = parser.parse_args(argv)
    print_report(generate(args.out, args.card))


if __name__ == "__main__":
    main()
