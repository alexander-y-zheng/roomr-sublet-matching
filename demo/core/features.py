"""Pair features for the content models (CLAUDE.md section 12.1).

One function, `pair_features`, is used by training (ml/) and by the app (core/matching.py), so the
models always see features computed the same way. Inputs are small dataclasses that can be built
from database rows or from generated CSV rows.

R-FAIR-01: features use only the fixed answers, dates, price, commute and listing facts. No
protected trait, no free text (`request.free_text` is never read here), and no neighborhood:
neighborhood taste enters only through collaborative filtering (section 12.6).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from core import commute as commute_module
from core import config

# Feature order is the model's column order: never reorder without retraining.
FEATURES_ALL: tuple[str, ...] = (
    "date_overlap_frac",
    "coverage_frac",
    "price_ratio",
    "commute_min",
    "bedtime_match",
    "cleanliness_diff",
    "guests_diff",
    "noise_diff",
    "smoking_conflict",
    "pets_conflict",
    "furnished_match",
    "private_bath_match",
    "laundry_in_unit",
    "note_present",
)
FEATURES_A: tuple[str, ...] = tuple(f for f in FEATURES_ALL if f != "note_present")  # subletter side
FEATURES_B: tuple[str, ...] = FEATURES_ALL  # household side: note_present is household side only

# Monotone constraints (section 12.3): the model can never prefer a worse fact.
MONOTONE: dict[str, int] = {
    "date_overlap_frac": 1,
    "coverage_frac": 1,
    "price_ratio": -1,
    "commute_min": -1,
    "bedtime_match": 1,
    "cleanliness_diff": -1,
    "guests_diff": -1,
    "noise_diff": -1,
    "smoking_conflict": -1,
    "pets_conflict": -1,
    "furnished_match": 1,
    "private_bath_match": 1,
    "laundry_in_unit": 1,
    "note_present": 1,
}


def monotone_constraints(features: tuple[str, ...]) -> list[int]:
    """The LightGBM `monotone_constraints` vector for a feature list."""
    return [MONOTONE[f] for f in features]


# --- Record parsing (generated CSV rows or in-memory dicts) ----------------------------------


def as_bool(value: Any) -> bool:
    """A boolean from a Python bool or a CSV string ("True"/"False"; "1"/"0"). Blank is False."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1"):
            return True
        if text in ("false", "0", ""):
            return False
        raise ValueError(f"{value!r} is not a boolean.")
    return bool(value)


def as_date(value: Any) -> date:
    """A date from a date or an ISO string ("2027-01-04")."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


# --- Inputs -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ListingFacts:
    rent: int
    start_date: date
    end_date: date
    lat: float | None  # Listing.lat/lon are nullable; needed only to estimate the commute
    lon: float | None
    furnished: bool
    private_bath: bool
    laundry_in_unit: bool

    @classmethod
    def of(cls, row: Any) -> "ListingFacts":
        """From a Listing row or any object with the same attributes."""
        return cls(
            rent=int(row.rent), start_date=row.start_date, end_date=row.end_date,
            lat=None if row.lat is None else float(row.lat),
            lon=None if row.lon is None else float(row.lon),
            furnished=bool(row.furnished), private_bath=bool(row.private_bath),
            laundry_in_unit=bool(row.laundry_in_unit),
        )

    @classmethod
    def from_record(cls, row: Mapping[str, Any]) -> "ListingFacts":
        """From a pool row (ml/data/listings.csv, as read or as generated)."""
        return cls(
            rent=int(row["rent"]), start_date=as_date(row["start_date"]), end_date=as_date(row["end_date"]),
            lat=float(row["lat"]), lon=float(row["lon"]), furnished=as_bool(row["furnished"]),
            private_bath=as_bool(row["private_bath"]), laundry_in_unit=as_bool(row["laundry_in_unit"]),
        )


@dataclass(frozen=True)
class HouseholdAnswers:
    bedtime: str
    cleanliness: str
    guests: str
    noise: str
    smoking_ok: bool
    pets_ok: bool

    @classmethod
    def of(cls, row: Any) -> "HouseholdAnswers":
        """From a Household row or any object with the same attributes."""
        return cls(
            bedtime=row.bedtime, cleanliness=row.cleanliness, guests=row.guests, noise=row.noise,
            smoking_ok=bool(row.smoking_ok), pets_ok=bool(row.pets_ok),
        )

    @classmethod
    def from_record(cls, row: Mapping[str, Any]) -> "HouseholdAnswers":
        """From the household_* columns of a pool row (ml/data/listings.csv)."""
        return cls(
            bedtime=row["household_bedtime"], cleanliness=row["household_cleanliness"],
            guests=row["household_guests"], noise=row["household_noise"],
            smoking_ok=as_bool(row["household_smoking_ok"]), pets_ok=as_bool(row["household_pets_ok"]),
        )


@dataclass(frozen=True)
class SubletterProfile:
    start_date: date
    end_date: date
    budget: int
    work_area: str  # key in assets/work_areas.csv
    needs_furnished: str  # yes / no / any
    wants_private_bath: bool
    bedtime: str
    cleanliness: str
    guests: str
    noise: str
    smoking: str
    pets: str

    @classmethod
    def of(cls, request: Any, answers: Mapping[str, str]) -> "SubletterProfile":
        """From a Request row and the user's profile answers (question -> answer).

        `request.free_text` is deliberately not read (R-FAIR-01, RT-FAIR-01).
        """
        return cls(
            start_date=request.start_date, end_date=request.end_date, budget=int(request.budget),
            work_area=request.work_area, needs_furnished=request.needs_furnished,
            wants_private_bath=bool(request.wants_private_bath),
            **{q: answers[q] for q in config.SUBLETTER_QUESTIONS},
        )

    @classmethod
    def from_record(cls, user: Mapping[str, Any]) -> "SubletterProfile":
        """From a subletter row of ml/data/users.csv (as read or as generated)."""
        return cls(
            start_date=as_date(user["start_date"]), end_date=as_date(user["end_date"]),
            budget=int(user["budget"]), work_area=user["work_area"],
            needs_furnished=user["needs_furnished"], wants_private_bath=as_bool(user["wants_private_bath"]),
            **{q: user[q] for q in config.SUBLETTER_QUESTIONS},
        )


# --- Helpers ----------------------------------------------------------------------------------


def days_inclusive(start: date, end: date) -> int:
    """Days in a period, counting both ends (Jan 1 to Jan 1 is 1 day; reversed periods are 0)."""
    return max(0, (end - start).days + 1)


def overlap_days(a_start: date, a_end: date, b_start: date, b_end: date) -> int:
    return days_inclusive(max(a_start, b_start), min(a_end, b_end))


def ordinal_diff(question: str, a: str, b: str) -> int:
    """Distance 0-2 between two answers to an ordinal question (config lists them low to high)."""
    choices = config.SHARED_HABIT_QUESTIONS[question]
    for answer in (a, b):
        if answer not in choices:
            raise ValueError(f"{answer!r} is not an answer to {question!r}; allowed: {choices}.")
    return abs(choices.index(a) - choices.index(b))


def smoking_conflict(subletter_smoking: str, household_smoking_ok: bool) -> bool:
    """Decision C: a smoker with a no-smoking household, or a non-smoker with a smoking-ok one.
    `outside_only` never conflicts."""
    if subletter_smoking not in config.SUBLETTER_SMOKING:
        raise ValueError(f"{subletter_smoking!r} is not a smoking answer.")
    return (subletter_smoking == "yes" and not household_smoking_ok) or (
        subletter_smoking == "no" and household_smoking_ok
    )


def pets_conflict(subletter_pets: str, household_pets_ok: bool) -> bool:
    """Decision C: the subletter has a pet and the household is no_pets."""
    if subletter_pets not in config.SUBLETTER_PETS:
        raise ValueError(f"{subletter_pets!r} is not a pets answer.")
    return subletter_pets == "has_pet" and not household_pets_ok


def furnished_match(need: str, furnished: bool) -> bool:
    """Decision C: need met when it is `any` or equals the listing's furnished fact."""
    if need not in config.NEEDS_FURNISHED:
        raise ValueError(f"{need!r} is not a furnished need.")
    return need == "any" or (need == "yes") == furnished


# --- The features -----------------------------------------------------------------------------


def pair_features(
    listing: ListingFacts,
    household: HouseholdAnswers,
    subletter: SubletterProfile,
    *,
    commute_min: float | None = None,
    note_present: bool = False,
) -> dict[str, float]:
    """The 14 features of section 12.1 for one (listing, subletter) pair, in FEATURES_ALL order.

    `commute_min` may be passed in when the caller has it already (training computes it once per
    pair); otherwise it is estimated from the listing's coordinates (section 11.3).
    `note_present` is whether the subletter's like of this listing carried a note (decision A).
    """
    requested = days_inclusive(subletter.start_date, subletter.end_date)
    offered = days_inclusive(listing.start_date, listing.end_date)
    overlap = overlap_days(listing.start_date, listing.end_date, subletter.start_date, subletter.end_date)
    if commute_min is None:
        if listing.lat is None or listing.lon is None:
            raise ValueError(
                "This listing has no coordinates, so its commute can't be estimated: pass "
                "commute_min, or set the listing's lat/lon (for example from its ZIP centroid)."
            )
        commute_min = commute_module.commute_min(listing.lat, listing.lon, subletter.work_area)

    values = {
        "date_overlap_frac": overlap / requested if requested else 0.0,
        "coverage_frac": overlap / offered if offered else 0.0,
        "price_ratio": listing.rent / subletter.budget,
        "commute_min": float(commute_min),
        "bedtime_match": float(ordinal_diff("bedtime", subletter.bedtime, household.bedtime) == 0),
        "cleanliness_diff": float(ordinal_diff("cleanliness", subletter.cleanliness, household.cleanliness)),
        "guests_diff": float(ordinal_diff("guests", subletter.guests, household.guests)),
        "noise_diff": float(ordinal_diff("noise", subletter.noise, household.noise)),
        "smoking_conflict": float(smoking_conflict(subletter.smoking, household.smoking_ok)),
        "pets_conflict": float(pets_conflict(subletter.pets, household.pets_ok)),
        "furnished_match": float(furnished_match(subletter.needs_furnished, listing.furnished)),
        "private_bath_match": float(not subletter.wants_private_bath or listing.private_bath),
        "laundry_in_unit": float(listing.laundry_in_unit),
        "note_present": float(bool(note_present)),
    }
    return {name: values[name] for name in FEATURES_ALL}
