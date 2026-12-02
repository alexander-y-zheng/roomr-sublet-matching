"""Eligibility: which (listing, subletter) pairs may be ranked at all (CLAUDE.md section 11.1).

Written once and shared: the training-data generator (ml/generate_training_data.py) and the app's
ranking (core/matching.py) both call `check_eligibility`, so training sees the same pairs the app
would show. Pure: it reads the facts it is given and never touches the database.

R-ML-01: models rank only pairs that pass this check.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from core import config
from core.features import days_inclusive, overlap_days
from core.models import ListingStatus, MatchStatus

# A subletter with a deal at or past landlord approval is off the market (R-HOLD-01).
ADVANCED_DEAL_STATUSES: frozenset[str] = frozenset({
    MatchStatus.LANDLORD_APPROVED.value, MatchStatus.SIGNED.value, MatchStatus.PAID.value,
    MatchStatus.MOVED_IN.value, MatchStatus.COMPLETED.value,
})

# Names of the checks, in the order section 11.1 lists them (returned in Eligibility.failed).
LISTING_NOT_LIVE = "listing_not_live"
LANDLORD_NOT_VERIFIED = "landlord_not_verified"
SUBLETTER_NOT_VERIFIED = "subletter_not_verified"
NO_ACTIVE_REQUEST = "no_active_request"
SUBLETTER_HAS_DEAL = "subletter_has_deal"
DATES = "date_overlap_too_small"
BUDGET = "over_budget"
STEP_FREE = "step_free_need_not_met"
ALREADY_SWIPED = "already_swiped"


@dataclass(frozen=True)
class EligibilityListing:
    status: str
    landlord_verified: bool
    rent: int
    start_date: date
    end_date: date
    step_free: bool
    elevator: bool

    @classmethod
    def of(cls, row: Any, *, landlord_verified: bool) -> "EligibilityListing":
        """From a Listing row (or anything with the same attributes)."""
        return cls(
            status=row.status, landlord_verified=bool(landlord_verified), rent=int(row.rent),
            start_date=row.start_date, end_date=row.end_date,
            step_free=bool(row.step_free), elevator=bool(row.elevator),
        )


@dataclass(frozen=True)
class EligibilityRequest:
    start_date: date
    end_date: date
    budget: int
    needs_step_free: bool = False

    @classmethod
    def of(cls, row: Any) -> "EligibilityRequest":
        """From a Request row (or anything with the same attributes)."""
        return cls(
            start_date=row.start_date, end_date=row.end_date, budget=int(row.budget),
            needs_step_free=bool(row.needs_step_free),
        )


@dataclass(frozen=True)
class Eligibility:
    ok: bool
    failed: tuple[str, ...]  # names of the checks that failed, in section 11.1 order
    date_overlap_frac: float  # share of the subletter's requested days the listing covers
    partial_overlap: bool  # eligible but covering less than all requested days (yellow warning)

    def __bool__(self) -> bool:
        return self.ok


def date_overlap_frac(listing_start: date, listing_end: date, request_start: date, request_end: date) -> float:
    """Share of the requested days (both ends counted) that the listing's dates cover."""
    requested = days_inclusive(request_start, request_end)
    if requested == 0:
        return 0.0
    return overlap_days(listing_start, listing_end, request_start, request_end) / requested


def has_advanced_deal(match_statuses: Iterable[str]) -> bool:
    """True if any of a subletter's deals is at landlord approval or later (R-HOLD-01)."""
    return any(s in ADVANCED_DEAL_STATUSES for s in match_statuses)


def check_eligibility(
    listing: EligibilityListing,
    request: EligibilityRequest,
    *,
    subletter_verified: bool = True,
    request_active: bool = True,
    subletter_has_advanced_deal: bool = False,
    already_swiped: bool = False,
) -> Eligibility:
    """Section 11.1: every check, all reported (not just the first that fails).

    `already_swiped` is "the subletter already swiped on this listing" for the subletter deck and
    "the household already swiped on this subletter" for the sublessor deck; the caller decides.
    A step-free need is met by a step-free entry or an elevator (blank facts are False).
    """
    frac = date_overlap_frac(listing.start_date, listing.end_date, request.start_date, request.end_date)
    checks = (
        (LISTING_NOT_LIVE, listing.status == ListingStatus.LIVE.value),  # not flagged/held/rejected/blocked
        (LANDLORD_NOT_VERIFIED, listing.landlord_verified),  # R-TRUST-01
        (SUBLETTER_NOT_VERIFIED, subletter_verified),  # R-TRUST-02
        (NO_ACTIVE_REQUEST, request_active),
        (SUBLETTER_HAS_DEAL, not subletter_has_advanced_deal),  # R-HOLD-01
        (DATES, frac >= config.MIN_OVERLAP_FRAC),
        (BUDGET, listing.rent <= request.budget),
        (STEP_FREE, not request.needs_step_free or listing.step_free or listing.elevator),
        (ALREADY_SWIPED, not already_swiped),
    )
    failed = tuple(name for name, passed in checks if not passed)
    ok = not failed
    return Eligibility(ok=ok, failed=failed, date_overlap_frac=frac, partial_overlap=ok and frac < 1.0)
