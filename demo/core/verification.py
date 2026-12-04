"""Simulated checks (CLAUDE.md section 10). No real verification happens anywhere.

Every check is a pure function returning a CheckResult that the UI shows with a "Simulated
check" badge. Outcomes are deterministic: driven by data and the Demo Control switches, never
random. Checks never write to the database: `core/services.py` applies the result (counts the
try, sets `failed` or `locked`, blocks the listing) and logs the event (section 7, R-LOG-01).
Every failure says what happened and what to do next (R-UX-01).
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from core import config
from core.models import LandlordResponse, VerificationStatus

_EMAIL = re.compile(r"^[^@\s]+@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$")


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    PENDING = "pending"


@dataclass(frozen=True)
class CheckResult:
    status: CheckStatus
    reason: str  # what happened
    next_step: str  # what the user can do next (R-UX-01); empty on a pass

    @property
    def passed(self) -> bool:
        return self.status == CheckStatus.PASS


@dataclass(frozen=True)
class VerificationUpdate:
    """What services.py writes to the user after a school-email check."""

    status: VerificationStatus
    verify_tries: int


# --- School email (R-TRUST-02) ----------------------------------------------------------------


def is_school_email(email: str | None) -> bool:
    """A well-formed address whose domain ends in SCHOOL_EMAIL_SUFFIX (case-insensitive)."""
    address = (email or "").strip().lower()
    return bool(_EMAIL.match(address)) and address.endswith(config.SCHOOL_EMAIL_SUFFIX)


def _tries_left_text(n: int) -> str:
    return f"{n} {'try' if n == 1 else 'tries'} left"


_LOCKED = CheckResult(
    CheckStatus.FAIL,
    f"This account is locked after {config.MAX_VERIFY_TRIES} failed school-email checks.",
    "Ask staff to unlock it, or start a new profile.",
)


def check_student_email(email: str | None, *, tries_used: int, force_fail: bool = False) -> CheckResult:
    """R-TRUST-02: pass for a school (.edu) email unless Demo Control forces a failure.

    `tries_used` is the user's failed tries so far (user.verify_tries). The try that brings the
    count to MAX_VERIFY_TRIES locks the account; a locked account always fails.
    """
    if tries_used >= config.MAX_VERIFY_TRIES:
        return _LOCKED
    if is_school_email(email) and not force_fail:
        return CheckResult(CheckStatus.PASS, "School email confirmed.", "")

    if force_fail:
        reason = "We couldn't confirm this school email right now."
    elif not _EMAIL.match((email or "").strip().lower()):
        reason = "That doesn't look like an email address."
    else:
        reason = f"{(email or '').strip()} is not a school email (it must end in {config.SCHOOL_EMAIL_SUFFIX})."

    left = config.MAX_VERIFY_TRIES - (tries_used + 1)
    if left == 0:
        return CheckResult(CheckStatus.FAIL, f"{reason} {_LOCKED.reason}", _LOCKED.next_step)
    return CheckResult(
        CheckStatus.FAIL, reason, f"Use your school email and try again: {_tries_left_text(left)}."
    )


def next_verification_state(result: CheckResult, *, tries_used: int, current: str) -> VerificationUpdate:
    """The user's verification status and try count after `result` (section 7 state machine)."""
    if current == VerificationStatus.LOCKED:
        return VerificationUpdate(VerificationStatus.LOCKED, tries_used)
    if result.passed:
        return VerificationUpdate(VerificationStatus.VERIFIED, tries_used)
    tries = tries_used + 1
    status = VerificationStatus.LOCKED if tries >= config.MAX_VERIFY_TRIES else VerificationStatus.FAILED
    return VerificationUpdate(status, tries)


# --- Landlord (R-TRUST-01, R-TRUST-03) --------------------------------------------------------


def check_landlord_account(landlord: Any) -> CheckResult:
    """R-TRUST-01: a listing can go live only under a verified landlord account."""
    if landlord is not None and landlord.account_verified:
        return CheckResult(CheckStatus.PASS, "Landlord account verified.", "")
    return CheckResult(
        CheckStatus.FAIL,
        "Can't go live: landlord account not verified.",
        "Ask your landlord or property manager to verify their account, then resubmit.",
    )


def landlord_decision(landlord: Any, *, reason: str | None = None) -> CheckResult:
    """The simulated landlord's answer, from `landlord.demo_response` (section 10).

    The landlord window can still click Approve or Reject itself; this is the automatic answer.
    """
    response = LandlordResponse(landlord.demo_response)
    if response == LandlordResponse.APPROVE:
        return CheckResult(CheckStatus.PASS, "Landlord approved.", "")
    if response == LandlordResponse.REJECT:
        return CheckResult(
            CheckStatus.FAIL,
            f"Landlord rejected: {reason or config.LANDLORD_REJECT_REASONS[-1]}.",
            "Ask the landlord what would change their decision, or list a different room.",
        )
    return CheckResult(
        CheckStatus.PENDING,
        "Waiting for the landlord.",
        f"We remind them after {config.LANDLORD_REMINDER_HOURS} hours; the request expires after "
        f"{config.LANDLORD_TIMEOUT_HOURS} hours and you can resend it.",
    )
