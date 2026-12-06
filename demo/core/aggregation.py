"""Market aggregation: "Around Boston" (web/CLAUDE.md section 3.3, R-AGG-01).

Sublets are scattered over Craigslist, university portals and social media. Roomr pulls the rooms
the team's scrapers found into one search, merges duplicates, runs the same price check as any
listing (R-FLAG-01), and shows them as **external, unverified** listings. They never enter a swipe
deck, never match and never get a chat; they have no household and no landlord on Roomr. A
subletter can only ask the poster to join (`services.invite_external_poster`).

What is real: the frozen snapshot of 2026-12-01 (Craigslist Boston, six university portals, past
listings from the Internet Archive). Nothing is scraped at runtime (root section 3). Planned
sources (Reddit, Facebook, Instagram, student-built sites) appear in the sources registry only,
never with a listing.

Pure reads: nothing here writes. An entry shows room facts only (R-DATA-01): never a URL, title,
original description, street address, post ID or coordinates. Its key is a hash of the scraped
ids, so the post ID never leaves the server. The description is generated
(`services.describe_listing`), and the fit uses only the facts we have: the rule score's date,
price and commute parts (root section 11.2), re-weighted to sum to 1. Habits are unknown, so they
are never scored or guessed (R-ML-02).
"""

import hashlib
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from sqlmodel import Session, select

from core import commute, config, db, events, pricing, rules, services, snapshot
from core.eligibility import date_overlap_frac
from core.events import EventKind
from core.models import Request, Role, User
from core.pricing import PriceReference

PriceCheck = Literal["pass", "fail", "unknown"]

# Room facts shown as chips, in order (blank facts are False and never shown, R-ML-02).
FACT_LABELS = (
    ("furnished", "Furnished"), ("laundry_in_unit", "In-unit laundry"), ("private_bath", "Private bathroom"),
    ("elevator", "Elevator"), ("wheelchair_accessible", "Step-free entry"), ("air_conditioning", "Air conditioning"),
    ("parking", "Parking"),
)
SOURCE_ORDER = {key: i for i, key in enumerate(config.AGG_LIVE_SOURCES)}
OTHER_PORTAL = ("University off-campus housing portal", "University portal")


# --- Entries ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ExternalListing:
    """One room found elsewhere, after merging its duplicates. Internal: the API sends
    `ExternalCard`, which leaves out the provenance ids, coordinates and ZIP (R-DATA-01)."""

    key: str  # "ext-" + a hash of the scraped ids, never the post ID itself
    listing_ids: tuple[str, ...]  # scraped ids of the merged rows (provenance, never shown)
    in_pool: bool  # one of its rows is a Roomr pool room: it is on Roomr, not "elsewhere"
    lat: float
    lon: float
    zip: str | None
    neighborhood: str  # filled name (root section 6.1)
    room_type: str
    rent: int  # monthly price for what is offered (root section 13.1's price basis)
    start_date: date | None  # None: the post doesn't say
    end_date: date | None  # None: open-ended, or the post doesn't say
    beds: int | None
    baths: float | None
    facts: tuple[str, ...]
    step_free: bool
    elevator: bool
    nearest_station: str | None
    station_walk_min: int | None  # the scraped estimate (straight line)
    seen_date: date | None
    sources: tuple[str, ...]  # source keys (config.AGG_LIVE_SOURCES), registry order
    postings: int  # source postings merged into this entry (each portal it is on, each repost)
    price_reference: PriceReference | None
    price_flag: str | None  # R-FLAG-01 message when the rent is under 60% of the median
    generated_description: str  # template text, never the scraped description (R-DATA-01)

    @property
    def price_check(self) -> PriceCheck:
        if self.price_flag is not None:
            return "fail"
        return "pass" if self.price_reference is not None else "unknown"


@dataclass(frozen=True)
class ExternalCard:
    """What a window may show about an entry: room facts only (R-AGG-01, R-DATA-01)."""

    key: str
    neighborhood: str
    room_type: str
    rent: int
    start_date: date | None
    end_date: date | None
    dates_text: str  # "Jan 1, 2027 to Jun 30, 2027", "From Jan 1, 2027 (no end date given)"
    beds: int | None
    baths: float | None
    facts: tuple[str, ...]
    nearest_station: str | None
    transit_text: str | None  # "About 6 min walk to Harvard (estimate)"
    seen_date: date | None
    seen_text: str  # "Seen Dec 1, 2026"
    sources: tuple[str, ...]  # short source names for the badges
    original_post_note: str  # "Original post on Craigslist (link hidden in the demo)"
    badge: str  # "Unverified · not on Roomr"
    facts_badge: str  # a real post, shown as facts only (not synthetic)
    price_check: PriceCheck
    price_reference_text: str | None  # "Similar rooms in Allston: median $1,200 (from 31 listings)"
    price_flag: str | None  # the red chip, "Price far below area median: possible scam"
    price_flag_detail: str | None  # the R-FLAG-01 message
    generated_description: str


@dataclass(frozen=True)
class ExternalMatch:
    """An entry that passes a subletter's hard filters, with its fit on known facts only."""

    card: ExternalCard
    fit: float  # 0-1: dates, price and commute only
    fit_pct: int
    fit_label: str  # "Fit on dates, price and commute only" (never "match %")
    fit_parts: dict[str, float]  # each 0-1, keys = config.AGG_FIT_PARTS
    date_overlap_frac: float
    warning: str | None  # partial date overlap, as on a Roomr card
    commute_min: int
    commute_label: str  # "18 min to Kendall Square (estimate)"
    under_budget: int  # budget - rent (>= 0)
    invited: bool  # this subletter already asked the poster to join


@dataclass(frozen=True)
class AroundBoston:
    """The subletter window's Around Boston tab, and the count the deck's end and F10 show."""

    has_request: bool
    count: int  # every entry, price-flagged ones included
    flagged: int  # entries that fail the price check ("possible scam"), listed last
    headline: str  # "12 more rooms elsewhere fit your dates and budget" (+ "(2 flagged as possible scams)")
    deck_end_text: str  # "Nothing left on Roomr right now. 12 rooms elsewhere fit: see Around Boston."
    fit_label: str
    badge: str
    entries: tuple[ExternalMatch, ...]


# --- Sources and coverage ---------------------------------------------------------------------


@dataclass(frozen=True)
class SourceInfo:
    key: str
    name: str
    short_name: str
    status: Literal["live", "planned"]
    rows: int | None  # rows in the snapshot found on this source (a portal row counts for each portal)
    active_rows: int | None
    last_crawl: date | None
    note: str  # what was searched, or how a planned source would be connected


@dataclass(frozen=True)
class MarketCoverage:
    """The admin dashboard's Market coverage card (web 3.3). Counts come from the frozen snapshot."""

    snapshot_date: date
    total_rows: int  # every row the scrapers collected
    rows_by_origin: dict[str, int]  # craigslist / portals (live crawl) and internet_archive: sums to total_rows
    active_rows: int  # on the latest crawl and not past their end date
    active_usable_rows: int  # ... inside the Boston area and not a price outlier (root section 6.1)
    active_priced_rows: int  # ... with a monthly price for what is offered
    portal_cross_posts: int  # extra portal postings shown once (a listing on 3 portals counts 2)
    reposts_merged: int  # rows collapsed into another: flagged cross-posts and identical reposts
    duplicates_merged: int  # the two above
    active_entries: int  # rooms after merging
    on_roomr: int  # rooms that are Roomr pool rooms (shown in the decks instead)
    around_boston: int  # rooms shown as external, unverified listings
    price_flagged: int  # Around Boston rooms that fail the price check ("possible scam")
    sources: tuple[SourceInfo, ...]  # live, then planned
    planned_note: str


# --- Building the entries (pure) --------------------------------------------------------------


def entry_key(listing_ids: Iterable[str]) -> str:
    """Stable and opaque: the same rows give the same key in every process (R-DATA-01)."""
    digest = hashlib.sha256("|".join(sorted(listing_ids)).encode("utf-8")).hexdigest()
    return config.AGG_KEY_PREFIX + digest[: config.AGG_KEY_HEX]


def _hosts(value: object) -> list[str]:
    return [h.strip() for h in value.split("|") if h.strip()] if isinstance(value, str) else []


def row_sources(row: Mapping[str, Any]) -> list[str]:
    """Source keys of one snapshot row: "craigslist", or every portal in `source_hosts`."""
    if row["source"] == config.AGG_CRAIGSLIST:
        return [config.AGG_CRAIGSLIST]
    portals = [h for h in _hosts(row["source_hosts"]) if h in config.AGG_LIVE_SOURCES and h != config.AGG_ARCHIVE
               and h != config.AGG_CRAIGSLIST]
    return portals or ["portal"]


def _price_basis_ok(row: Mapping[str, Any]) -> bool:
    return row["price_basis"] in config.COMP_PRICE_BASIS.get(row["room_type"], ())


def active_priced(usable: pd.DataFrame) -> pd.DataFrame:
    """Usable active rows with a monthly price for what is offered (a private room priced for the
    whole unit, or a whole unit priced per bedroom, has no rent for what is offered)."""
    rows = usable[(usable["is_active"] == True) & usable["price_low"].notna()]  # noqa: E712
    keep = [_price_basis_ok(r) for r in rows.to_dict("records")]
    return rows[pd.Series(keep, index=rows.index, dtype=bool)]


def _num(value: object) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def _repost_key(row: Mapping[str, Any]) -> tuple | None:
    """Identical Craigslist reposts: same place (to about 10 m), price, room type, dates, size and
    facts. Portals list each unit once per portal (already merged by `source_hosts`), and two
    identical rooms in one building are not a repost, so portal rows are never merged this way."""
    if row["source"] != config.AGG_CRAIGSLIST:
        return None
    return (round(float(row["lat"]), 4), round(float(row["lon"]), 4), float(row["price_low"]), row["room_type"],
            row["available_from"], row["available_to"], _num(row["beds"]), _num(row["baths"]),
            *(bool(row[c]) for c, _ in FACT_LABELS))


def merge_groups(rows: list[Mapping[str, Any]]) -> list[list[int]]:
    """Indices of `rows` grouped into rooms: rows linked by `possible_duplicate_of` (the data
    teammate's cross-post flag) or sharing a repost key. Groups and members are sorted."""
    parent = list(range(len(rows)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        a, b = find(i), find(j)
        if a != b:
            parent[max(a, b)] = min(a, b)

    by_id = {r["listing_id"]: i for i, r in enumerate(rows)}
    first_with: dict[tuple, int] = {}
    for i, r in enumerate(rows):
        for other in _hosts(r.get("possible_duplicate_of")):
            if other in by_id:
                union(i, by_id[other])
        key = _repost_key(r)
        if key is not None:
            union(i, first_with.setdefault(key, i))
    groups: dict[int, list[int]] = {}
    for i in range(len(rows)):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values())


def _date(value: object) -> date | None:
    return value if isinstance(value, date) else None


def _entry(members: list[Mapping[str, Any]], pool_ids: frozenset[str], comps: pd.DataFrame | None) -> ExternalListing:
    members = sorted(members, key=lambda r: r["listing_id"])
    rep = members[0]
    ids = tuple(r["listing_id"] for r in members)
    sources = sorted({s for r in members for s in row_sources(r)}, key=lambda s: SOURCE_ORDER.get(s, len(SOURCE_ORDER)))
    postings = sum(len(row_sources(r)) for r in members)
    zip_code = rep["zip"] if isinstance(rep["zip"], str) and rep["zip"] else None
    lat, lon = float(rep["lat"]), float(rep["lon"])
    rent = int(round(float(rep["price_low"])))
    if comps is not None and len(ids) > 1:  # a merged repost is never its own comparable (root 13.1)
        comps = comps[~comps["listing_id"].isin(ids)]
    reference = pricing.price_reference(rep["room_type"], rep["neighborhood"], zip_code, lat, lon,
                                        exclude_listing_id=rep["listing_id"], comps=comps)
    flag = rules.price_low_flag(rent, reference)
    facts = tuple(label for column, label in FACT_LABELS if bool(rep[column]))
    beds = _num(rep["beds"])
    walk = _num(rep["nearest_mbta_walk_min_est"])
    station = rep["nearest_mbta_station"] if isinstance(rep["nearest_mbta_station"], str) else None
    return ExternalListing(
        key=entry_key(ids), listing_ids=ids, in_pool=any(i in pool_ids for i in ids), lat=lat, lon=lon,
        zip=zip_code, neighborhood=rep["neighborhood"], room_type=rep["room_type"], rent=rent,
        start_date=_date(rep["available_from"]), end_date=_date(rep["available_to"]),
        beds=int(beds) if beds is not None else None, baths=_num(rep["baths"]), facts=facts,
        step_free=bool(rep["wheelchair_accessible"]), elevator=bool(rep["elevator"]), nearest_station=station,
        station_walk_min=int(round(walk)) if walk is not None and station else None,
        seen_date=max((d for d in (_date(r["seen_date"]) for r in members) if d), default=None),
        sources=tuple(sources), postings=postings, price_reference=reference,
        price_flag=flag.message if flag else None,
        # No household on Roomr: the description makes no claim about roommates (R-ML-02).
        generated_description=services.describe_listing(rep["neighborhood"], int(beds) if beds is not None else None,
                                                        None, facts, rep["room_type"]),
    )


def build_entries(usable: pd.DataFrame, pool_ids: frozenset[str],
                  comps: pd.DataFrame | None = None) -> tuple[ExternalListing, ...]:
    """Every active room in the snapshot, merged, pool rooms included (`in_pool`). Pure: tests
    pass hand-made frames and comparables."""
    rows = active_priced(usable).to_dict("records")
    entries = [_entry([rows[i] for i in group], pool_ids, comps) for group in merge_groups(rows)]
    return tuple(sorted(entries, key=lambda e: e.key))


# --- Cached reads -----------------------------------------------------------------------------


def _pool_file() -> Path:
    return Path(config.ML_DATA_DIR) / "listings.csv"


def _file_key(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return str(path.resolve()), stat.st_mtime_ns, stat.st_size


@lru_cache(maxsize=4)
def _pool_ids(key: tuple[str, int, int]) -> frozenset[str]:
    pool = pd.read_csv(key[0], dtype=str, keep_default_na=False, usecols=["source_listing_id"])
    return frozenset(i for i in pool["source_listing_id"] if i)


@lru_cache(maxsize=4)
def _all_entries(pool_key: tuple[str, int, int]) -> tuple[ExternalListing, ...]:
    return build_entries(snapshot.load_usable(), _pool_ids(pool_key), pricing.load_comparables())


def all_entries() -> tuple[ExternalListing, ...]:
    """Every active room, merged, pool rooms included (computed once per process and pool file)."""
    path = _pool_file()
    if not path.is_file():
        raise FileNotFoundError(f"The listings pool {path} is missing: run `python -m ml.generate_training_data`.")
    return _all_entries(_file_key(path))


def external_listings() -> tuple[ExternalListing, ...]:
    """The rooms shown in Around Boston: active, priced, merged, and not a Roomr pool room."""
    return tuple(e for e in all_entries() if not e.in_pool)


def find_external(key: str) -> ExternalListing | None:
    return next((e for e in external_listings() if e.key == key), None)


# --- Cards and fit ----------------------------------------------------------------------------


def _day(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def source_names(keys: Iterable[str]) -> tuple[str, ...]:
    return tuple(config.AGG_LIVE_SOURCES.get(k, OTHER_PORTAL)[1] for k in keys)


def card(entry: ExternalListing) -> ExternalCard:
    if entry.start_date is None:
        dates = "Dates not given"
    elif entry.end_date is None:
        dates = f"From {_day(entry.start_date)} (no end date given)"
    else:
        dates = f"{_day(entry.start_date)} to {_day(entry.end_date)}"
    names = list(source_names(entry.sources))
    note = (f"Original post on {names[0]} (link hidden in the demo)" if len(names) == 1
            else f"Original posts on {_join(names)} (links hidden in the demo)")
    transit = (f"About {entry.station_walk_min} min walk to {entry.nearest_station} (estimate)"
               if entry.nearest_station and entry.station_walk_min is not None else None)
    return ExternalCard(
        key=entry.key, neighborhood=entry.neighborhood, room_type=entry.room_type, rent=entry.rent,
        start_date=entry.start_date, end_date=entry.end_date, dates_text=dates, beds=entry.beds, baths=entry.baths,
        facts=entry.facts, nearest_station=entry.nearest_station, transit_text=transit, seen_date=entry.seen_date,
        seen_text=f"Seen {_day(entry.seen_date)}" if entry.seen_date else "Seen in the 2026-12-01 snapshot",
        sources=tuple(names), original_post_note=note, badge=config.AGG_UNVERIFIED_BADGE,
        facts_badge=config.AGG_REAL_FACTS_BADGE, price_check=entry.price_check,
        price_reference_text=entry.price_reference.text if entry.price_reference else None,
        price_flag=config.AGG_PRICE_FLAG_CHIP if entry.price_flag else None, price_flag_detail=entry.price_flag,
        generated_description=entry.generated_description,
    )


@dataclass(frozen=True)
class FitRequest:
    """The parts of a subletter's request the fit and the hard filters use (no habits)."""

    start_date: date
    end_date: date
    budget: int
    work_area: str
    needs_step_free: bool = False

    @classmethod
    def of(cls, row: Any) -> "FitRequest":
        return cls(row.start_date, row.end_date, int(row.budget), row.work_area, bool(row.needs_step_free))


@dataclass(frozen=True)
class Fit:
    total: float
    parts: dict[str, float] = field(default_factory=dict)
    date_overlap_frac: float = 0.0
    trip: commute.Commute | None = None


def overlap(entry: ExternalListing, request: FitRequest) -> float | None:
    """Share of the requested days the room covers; None when the post gives no start date. An
    open-ended room (no end date) covers through the end of the request."""
    if entry.start_date is None:
        return None
    end = entry.end_date or max(request.end_date, entry.start_date)
    return date_overlap_frac(entry.start_date, end, request.start_date, request.end_date)


def fit_of(entry: ExternalListing, request: FitRequest) -> Fit | None:
    """The rule score's date, price and commute parts (root 11.2), re-weighted to sum to 1. None
    when the dates are unknown: they are never guessed (R-ML-02)."""
    frac = overlap(entry, request)
    if frac is None:
        return None
    ratio = entry.rent / request.budget if request.budget > 0 else math.inf
    trip = commute.estimate(entry.lat, entry.lon, request.work_area)
    parts = {"date_overlap_frac": min(1.0, max(0.0, frac)), "price_fit": rules.price_fit(ratio),
             "commute_fit": rules.commute_fit(trip.minutes)}
    weights = {k: config.RULE_WEIGHTS[k] for k in config.AGG_FIT_PARTS}
    total = sum(weights[k] * parts[k] for k in weights) / sum(weights.values())
    return Fit(total=total, parts=parts, date_overlap_frac=frac, trip=trip)


def passes_hard_filters(entry: ExternalListing, request: FitRequest) -> bool:
    """The eligibility rules that need no household or landlord (root 11.1): the room covers at
    least MIN_OVERLAP_FRAC of the requested days, the rent is within budget, and a step-free need
    is met by a step-free entry or an elevator. Unknown dates never pass."""
    frac = overlap(entry, request)
    return (frac is not None and frac >= config.MIN_OVERLAP_FRAC and entry.rent <= request.budget
            and (not request.needs_step_free or entry.step_free or entry.elevator))


def _active_request(s: Session, subletter_id: int) -> Request | None:
    return s.exec(select(Request).where(Request.subletter_id == subletter_id, Request.active == True)  # noqa: E712
                  .order_by(Request.id.desc())).first()


def invited_keys(s: Session, subletter_id: int) -> set[str]:
    """Entries this subletter already asked to join (events only, R-LOG-01)."""
    found = events.list_events(s, kind=EventKind.EXTERNAL_INVITE_SENT, ref_table="user", ref_id=subletter_id)
    return {(e.payload or {}).get("external_key") for e in found}


def external_fit(subletter_id: int, entry: ExternalListing) -> float | None:
    """0-1 fit of an entry for this subletter's active request, from dates, price and commute only
    (labeled config.AGG_FIT_LABEL, never "match %"). None without an active request, or when the
    post gives no dates."""
    with db.session_scope() as s:
        request = _active_request(s, subletter_id)
        if request is None:
            return None
        found = fit_of(entry, FitRequest.of(request))
    return found.total if found else None


def _pct(x: float) -> int:
    return int(math.floor(100 * x + 1e-9))


def _match(entry: ExternalListing, request: FitRequest, invited: set[str]) -> ExternalMatch:
    found = fit_of(entry, request)
    assert found is not None and found.trip is not None  # passes_hard_filters needs known dates
    warning = (f"Partial date overlap: covers {_pct(found.date_overlap_frac)}% of your dates"
               if found.date_overlap_frac < 1.0 else None)
    return ExternalMatch(
        card=card(entry), fit=found.total, fit_pct=int(round(100 * found.total)), fit_label=config.AGG_FIT_LABEL,
        fit_parts=found.parts, date_overlap_frac=found.date_overlap_frac, warning=warning,
        commute_min=found.trip.minutes, commute_label=found.trip.label, under_budget=request.budget - entry.rent,
        invited=entry.key in invited,
    )


def _read_request(subletter_id: int) -> tuple[FitRequest | None, set[str]]:
    with db.session_scope() as s:
        user = s.get(User, subletter_id)
        if user is None or user.role != Role.SUBLETTER.value:
            return None, set()
        request = _active_request(s, subletter_id)
        return (FitRequest.of(request) if request is not None else None), invited_keys(s, subletter_id)


def external_for(subletter_id: int) -> list[ExternalMatch]:
    """Rooms elsewhere that pass this subletter's hard filters, best fit first; rooms that fail
    the price check are kept but sorted last (R-AGG-01). Empty without an active request."""
    request, invited = _read_request(subletter_id)
    if request is None:
        return []
    matches = [_match(e, request, invited) for e in external_listings() if passes_hard_filters(e, request)]
    return sorted(matches, key=lambda m: (m.card.price_flag is not None, -m.fit, m.card.rent, m.card.key))


def around_boston(subletter_id: int) -> AroundBoston:
    """The Around Boston tab (web 3.3), with the text the deck's end and the no-match state show."""
    request, _ = _read_request(subletter_id)
    entries = tuple(external_for(subletter_id)) if request is not None else ()
    n = len(entries)
    flagged = sum(1 for m in entries if m.card.price_flag is not None)
    clean = n - flagged
    if n:
        rooms = "1 more room elsewhere fits" if n == 1 else f"{n} more rooms elsewhere fit"
        headline = f"{rooms} your dates and budget"
        if flagged:
            headline += f" ({'all' if flagged == n else flagged} flagged as possible scams)"
    else:
        headline = "No rooms elsewhere fit your dates and budget right now."
    # The deck's end and the no-match state point only at rooms that pass the price check.
    if clean:
        fits = "1 room elsewhere fits" if clean == 1 else f"{clean} rooms elsewhere fit"
        deck_end = f"Nothing left on Roomr right now. {fits}: see Around Boston."
    elif flagged:
        deck_end = (f"Nothing left on Roomr right now. Around Boston has {n} room{'' if n == 1 else 's'} "
                    "in your budget, all flagged as possible scams.")
    else:
        deck_end = "Nothing left on Roomr right now."
    return AroundBoston(has_request=request is not None, count=n, flagged=flagged, headline=headline,
                        deck_end_text=deck_end, fit_label=config.AGG_FIT_LABEL, badge=config.AGG_UNVERIFIED_BADGE,
                        entries=entries)


# --- Market coverage --------------------------------------------------------------------------


def _parse_day(value: object) -> date | None:
    parsed = pd.to_datetime(value, errors="coerce")
    return parsed.date() if pd.notna(parsed) else None


def coverage_of(raw: pd.DataFrame, usable: pd.DataFrame, entries: tuple[ExternalListing, ...]) -> MarketCoverage:
    """Pure: the coverage card from the raw snapshot rows, the usable rows and the merged entries."""
    live = raw["origin"] != "wayback"
    archive = raw[~live]
    craigslist = raw[live & (raw["source"] == config.AGG_CRAIGSLIST)]
    portals = raw[live & (raw["source"] != config.AGG_CRAIGSLIST)]
    active = raw["is_active"] == True  # noqa: E712

    sources: list[SourceInfo] = []
    for key, (name, short, note) in config.AGG_LIVE_SOURCES.items():
        if key == config.AGG_ARCHIVE:
            found, crawl = archive, config.SNAPSHOT_DATE
            seen = [d for d in (_parse_day(v) for v in archive["seen_date"]) if d]
            if seen:
                note = f"{note} Captures from {min(seen):%b %Y} to {max(seen):%b %Y}."
        else:
            found = craigslist if key == config.AGG_CRAIGSLIST else portals[
                portals["source_hosts"].map(lambda v, k=key: k in _hosts(v))]
            days = [d for d in (_parse_day(v) for v in found["seen_date"]) if d]
            crawl = max(days, default=None)
        sources.append(SourceInfo(key, name, short, "live", len(found), int((found["is_active"] == True).sum()),  # noqa: E712
                                  crawl, note))
    for key, (name, how) in config.AGG_PLANNED_SOURCES.items():
        sources.append(SourceInfo(key, name, name, "planned", None, None, None, how))

    usable_active = usable[usable["is_active"] == True]  # noqa: E712
    priced = active_priced(usable)
    portal_rows = priced[priced["source"] != config.AGG_CRAIGSLIST].to_dict("records")
    cross_posts = sum(len(row_sources(r)) - 1 for r in portal_rows)
    reposts = len(priced) - len(entries)
    outside = [e for e in entries if not e.in_pool]
    return MarketCoverage(
        snapshot_date=config.SNAPSHOT_DATE, total_rows=len(raw),
        rows_by_origin={"craigslist": len(craigslist), "portals": len(portals), "internet_archive": len(archive)},
        active_rows=int(active.sum()), active_usable_rows=len(usable_active), active_priced_rows=len(priced),
        portal_cross_posts=cross_posts, reposts_merged=reposts, duplicates_merged=cross_posts + reposts,
        active_entries=len(entries), on_roomr=len(entries) - len(outside), around_boston=len(outside),
        price_flagged=sum(1 for e in outside if e.price_flag), sources=tuple(sources),
        planned_note=config.AGG_PLANNED_NOTE,
    )


@lru_cache(maxsize=4)
def _coverage(pool_key: tuple[str, int, int]) -> MarketCoverage:
    return coverage_of(snapshot.read_raw(), snapshot.load_usable(), _all_entries(pool_key))


def market_coverage() -> MarketCoverage:
    """Rows scraped, active, usable, duplicates merged, price-flagged, the count per source, and the
    sources registry (live and planned) with last crawl dates. Computed once per process."""
    all_entries()  # the same missing-pool error
    return _coverage(_file_key(_pool_file()))
