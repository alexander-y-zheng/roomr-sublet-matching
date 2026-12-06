"""Simulated checks (CLAUDE.md section 10). No real verification happens anywhere.

Every check is a pure function returning a CheckResult that the UI shows with a "Simulated
check" badge. Outcomes are deterministic: driven by data and the Demo Control switches, never
random. Checks never write to the database: `core/services.py` applies the result (counts the
try, sets `failed` or `locked`, blocks the listing) and logs the event (section 7, R-LOG-01).
Every failure says what happened and what to do next (R-UX-01).
"""

import csv
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from core import config
from core.models import LandlordResponse, OwnershipDocKind, VerificationStatus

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


def blocked_next_step(company: str | None) -> str:
    """What a sublessor whose listing is blocked can do next (R-UX-01). With a landlord, nothing:
    a passed ownership check (R-TRUST-04) sends the listing on by itself."""
    if not company:
        return "Pick your landlord on the listing form and submit the room again."
    return f"{company} has to verify ownership first. Your listing goes to them as soon as they do."


def check_landlord_account(landlord: Any) -> CheckResult:
    """R-TRUST-01: a listing can go live only under a verified landlord account (R-TRUST-04)."""
    if landlord is not None and landlord.account_verified:
        return CheckResult(CheckStatus.PASS, "Landlord account verified.", "")
    return CheckResult(
        CheckStatus.FAIL,
        "Can't go live: landlord account not verified.",
        blocked_next_step(getattr(landlord, "company", None)),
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


# --- Landlord ownership (R-TRUST-04, web/CLAUDE.md 3.1) ---------------------------------------


@dataclass(frozen=True)
class PropertyRecord:
    """One row of the fictional property records (a stand-in for city assessing and registry)."""

    parcel_id: str
    address: str  # fictional; never shown in the app
    record_owner: str
    owner_type: str  # "individual" or "llc"
    units: int


def normalize_parcel(parcel_id: str | None) -> str:
    return (parcel_id or "").strip().upper()


@lru_cache(maxsize=4)
def _records(path: str) -> dict[str, PropertyRecord]:
    with open(path, newline="", encoding="utf-8") as f:
        return {normalize_parcel(r["parcel_id"]): PropertyRecord(normalize_parcel(r["parcel_id"]), r["address"],
                                                                 r["record_owner"], r["owner_type"], int(r["units"]))
                for r in csv.DictReader(f)}


def property_records(path: Path | None = None) -> dict[str, PropertyRecord]:
    """The records table by parcel ID (read once per process). Reading a file is the only I/O
    here; the check itself takes the table as an argument and stays pure."""
    return _records(str(path or config.PROPERTY_RECORDS_CSV))


def normalize_owner(name: str | None) -> str:
    """Owner names compare case- and punctuation-insensitively, ignoring "LLC" and "Inc"."""
    text = (name or "").lower().replace(".", "").replace(",", "")
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return " ".join(w for w in words if w not in config.OWNERSHIP_NAME_SUFFIXES)


def ownership_file_problem(content_type: str | None, size_bytes: int | None) -> CheckResult | None:
    """The upload rules (web/CLAUDE.md 3.1): a PDF, PNG, JPEG or SVG of at most 5 MB."""
    next_step = "Upload a PDF or image (max 5 MB)."
    if size_bytes is not None and size_bytes <= 0:
        return CheckResult(CheckStatus.FAIL, "That file is empty.", next_step)
    if size_bytes is not None and size_bytes > config.OWNERSHIP_MAX_BYTES:
        return CheckResult(CheckStatus.FAIL, "That file is larger than 5 MB.", next_step)
    if content_type not in config.OWNERSHIP_CONTENT_TYPES:
        return CheckResult(CheckStatus.FAIL, "That file type can't be used: upload a PDF, PNG, JPEG or SVG.", next_step)
    return None


def check_landlord_ownership(kind: str | None, owner_name: str | None, parcel_id: str | None,
                             file_name: str | None, records: Mapping[str, PropertyRecord]) -> CheckResult:
    """R-TRUST-04: a document on file whose typed owner name and parcel ID match the property
    records. Nothing is parsed (no OCR, no AI) and nothing goes online: the typed fields are
    compared with `records` (web/CLAUDE.md 3.1, every row of its table):

    - no document attached: fail;
    - parcel not in the records: pending (staff review);
    - a deed naming the record owner: pass;
    - a management agreement naming the record owner of a company-owned parcel: pass;
    - otherwise: fail, naming both owners.
    """
    if not (file_name or "").strip():
        return CheckResult(CheckStatus.FAIL, "Attach your deed or a management agreement.",
                           "Upload a PDF or image (max 5 MB).")
    if kind not in {k.value for k in OwnershipDocKind}:
        return CheckResult(CheckStatus.FAIL, "Pick the document kind: deed or management agreement.",
                           "Choose one and submit again.")
    if not normalize_owner(owner_name) or not normalize_parcel(parcel_id):
        return CheckResult(CheckStatus.FAIL, "Type the owner name and the parcel ID exactly as they appear on the document.",
                           "Fill in both fields and submit again.")
    parcel = normalize_parcel(parcel_id)
    record = records.get(parcel)
    if record is None:
        return CheckResult(CheckStatus.PENDING, f"We couldn't find parcel {parcel} in city records.",
                           "Staff will review it within one business day.")
    doc_owner = (owner_name or "").strip()
    named = normalize_owner(doc_owner) == normalize_owner(record.record_owner)
    if named and kind == OwnershipDocKind.DEED.value:
        return CheckResult(CheckStatus.PASS,
                           f"Ownership verified: the deed names {record.record_owner}, the owner of parcel "
                           f"{parcel} in city records.", "")
    if named and record.owner_type == "llc":
        return CheckResult(CheckStatus.PASS,
                           f"Ownership verified: the management agreement is signed by {record.record_owner}, "
                           f"the owner of parcel {parcel} in city records.", "")
    if named:  # a management agreement for a parcel a private person owns
        return CheckResult(CheckStatus.FAIL,
                           f"A management agreement is accepted for company-owned buildings, and city records "
                           f"list a private owner, {record.record_owner}, for parcel {parcel}.",
                           f"Upload the deed for parcel {parcel}, or contact support.")
    return CheckResult(CheckStatus.FAIL,
                       f"The document names {doc_owner}, but city records list {record.record_owner} as the "
                       f"owner of parcel {parcel}.",
                       f"Upload a management agreement signed by {record.record_owner}, or contact support.")
