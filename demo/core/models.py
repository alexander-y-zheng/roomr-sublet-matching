"""SQLModel tables for the demo database (CLAUDE.md section 8) and the allowed state values.

Status-like columns are plain strings guarded by CHECK constraints built from the enums below,
so a service can never write a state the state machines in section 7 don't know. Timestamp
columns have no defaults on purpose: services set them from `clock.now()` (section 8). They are
naive Boston local time, so they are typed `NaiveDatetime` (SQLModel otherwise demands aware
UTC datetimes). No table stores a protected trait (section 3, R-FAIR-01).
"""

from collections.abc import Iterable, Mapping
from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import NaiveDatetime
from sqlalchemy import JSON, CheckConstraint, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from core import config


# --- Allowed values (section 7) ---------------------------------------------------------------


class Role(StrEnum):
    SUBLESSOR = "sublessor"
    SUBLETTER = "subletter"
    LANDLORD = "landlord"
    STAFF = "staff"  # the admin persona that reviews flags and runs Demo Control


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    FAILED = "failed"
    LOCKED = "locked"  # R-TRUST-02: after MAX_VERIFY_TRIES failures


class LandlordResponse(StrEnum):
    """Simulated landlord behavior for the automatic decision (section 10)."""

    APPROVE = "approve"
    REJECT = "reject"
    NONE = "none"  # stays pending until the timeout


class ListingSource(StrEnum):
    SCRAPED = "scraped"
    SYNTHETIC = "synthetic"


class RoomType(StrEnum):
    PRIVATE_ROOM = "private_room"
    SHARED_ROOM = "shared_room"
    ENTIRE_UNIT = "entire_unit"


class ListingStatus(StrEnum):
    DRAFT = "draft"
    PENDING_LANDLORD = "pending_landlord"
    LIVE = "live"
    ON_HOLD = "on_hold"
    FILLED = "filled"
    REJECTED = "rejected"
    BLOCKED = "blocked"  # R-TRUST-01: landlord account not verified
    FLAGGED = "flagged"  # R-FLAG-01: hidden from every deck until staff review
    REMOVED = "removed"  # staff confirmed fraud
    LANDLORD_NO_RESPONSE = "landlord_no_response"  # R-TRUST-03: listing approval timed out


class MatchStatus(StrEnum):
    MATCHED = "matched"
    PROPOSED = "proposed"
    ROOMMATES_APPROVED = "roommates_approved"
    LANDLORD_PENDING = "landlord_pending"
    LANDLORD_APPROVED = "landlord_approved"
    SIGNED = "signed"
    PAID = "paid"
    MOVED_IN = "moved_in"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CancelReason(StrEnum):
    ROOMMATE_REJECTED = "roommate_rejected"
    LANDLORD_REJECTED = "landlord_rejected"
    LANDLORD_TIMEOUT = "landlord_timeout"
    WITHDRAWN = "withdrawn"
    FRAUD = "fraud"


class ApproverKind(StrEnum):
    ROOMMATE = "roommate"
    LANDLORD = "landlord"


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"  # R-TRUST-03: no answer within LANDLORD_TIMEOUT_HOURS


class PaymentKind(StrEnum):
    FIRST_MONTH = "first_month"
    DEPOSIT = "deposit"
    FEE = "fee"


class PaymentStatus(StrEnum):
    HELD = "held"
    RELEASED_TO_SUBLESSOR = "released_to_sublessor"
    RETURNED_TO_SUBLETTER = "returned_to_subletter"
    CHARGED = "charged"  # the sublessor's flat fee


class StaffItemKind(StrEnum):
    LISTING_FLAG = "listing_flag"
    MESSAGE_FLAG = "message_flag"
    NOTE_FLAG = "note_flag"  # a like note asking for off-platform payment; ref_id = swipe.id
    OWNERSHIP_REVIEW = "ownership_review"  # R-TRUST-04: parcel not in city records; ref_id = ownership_document.id


class StaffItemStatus(StrEnum):
    OPEN = "open"
    CLEARED = "cleared"
    FRAUD_CONFIRMED = "fraud_confirmed"
    APPROVED = "approved"  # an ownership review staff approved (the landlord is verified)
    REJECTED = "rejected"  # an ownership review staff rejected


class OwnershipDocKind(StrEnum):
    """What a landlord uploads to prove ownership (R-TRUST-04, web/CLAUDE.md 3.1)."""

    DEED = "deed"
    MANAGEMENT_AGREEMENT = "management_agreement"  # signed by the record owner (property managers)


class CheckOutcome(StrEnum):
    """A stored simulated check's result (mirrors verification.CheckStatus)."""

    PASS = "pass"
    FAIL = "fail"
    PENDING = "pending"


class ModelMode(StrEnum):
    """Which ranker is active (R-ML-01). Labels are in config.MODEL_MODE_LABELS."""

    HYBRID = "hybrid"
    CONTENT = "content"
    RULES = "rules"


class SettingKey(StrEnum):
    DEMO_NOW = "demo_now"
    MODEL_MODE = "model_mode"
    FORCE_FAIL_STUDENT_CHECK = "force_fail_student_check"
    SCENARIO = "scenario"
    AUDIENCE_USER_ID = "audience_user_id"
    CONTRAST_A_LISTING = "contrast_a_listing"
    CONTRAST_B_LISTING = "contrast_b_listing"
    RESET_GENERATION = "reset_generation"  # new on every reset_db (cache key; no event)


def suggested_persona_key(role: Role | str) -> str:
    """Setting key for a window's suggested persona, e.g. `suggested_persona_sublessor`."""
    return f"suggested_persona_{Role(role).value}"


# --- Constraint helpers -----------------------------------------------------------------------


def _quoted(values: Iterable[str]) -> str:
    return ", ".join(f"'{str(v)}'" for v in values)


def _one_of(table: str, column: str, values: Iterable[str], *, nullable: bool = False) -> CheckConstraint:
    """CHECK that `column` holds one of `values` (or NULL when `nullable`)."""
    expr = f"{column} IN ({_quoted(values)})"
    if nullable:
        expr = f"{column} IS NULL OR {expr}"
    return CheckConstraint(expr, name=f"ck_{table}_{column}")


def _answer_check(table: str, questions: Mapping[str, Iterable[str]]) -> CheckConstraint:
    """CHECK that each (question, answer) row uses a fixed answer for that question (section 7)."""
    parts = [f"(question = '{q}' AND answer IN ({_quoted(a)}))" for q, a in questions.items()]
    return CheckConstraint(" OR ".join(parts), name=f"ck_{table}_fixed_answer")


# --- Tables (section 8) -----------------------------------------------------------------------


class User(SQLModel, table=True):
    """A person in the demo. Every user is synthetic (section 3, R-DATA-02)."""

    __table_args__ = (
        _one_of("user", "role", Role),
        _one_of("user", "verification_status", VerificationStatus),
        CheckConstraint("verify_tries >= 0", name="ck_user_verify_tries"),
    )

    id: int | None = Field(default=None, primary_key=True)
    role: str = Field(index=True)
    display_name: str  # first name only (R-PRIV-01)
    email: str
    school: str | None = None
    verification_status: str = VerificationStatus.UNVERIFIED.value
    verify_tries: int = 0
    synthetic: bool = True
    is_audience: bool = False
    persona_key: str | None = Field(default=None, index=True)  # cast persona or generated user id


class Landlord(SQLModel, table=True):
    __table_args__ = (
        _one_of("landlord", "demo_response", LandlordResponse),
        _one_of("landlord", "verified_via", OwnershipDocKind, nullable=True),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True)
    company: str  # fictional
    account_verified: bool = False  # R-TRUST-01, resting on R-TRUST-04's ownership check
    demo_response: str = LandlordResponse.APPROVE.value
    verified_via: str | None = None  # OwnershipDocKind that verified the account (R-TRUST-04)
    verified_at: NaiveDatetime | None = None


class Listing(SQLModel, table=True):
    """A room offered for sublet. Scraped rows supply room facts only (R-DATA-01).

    Every demo listing is synthetic (R-DATA-02, team decision 2026-12-02): the sublessor,
    household and offer are fictional even when the room facts are real (`source="scraped"`),
    so the database refuses `synthetic=False`. Badges: config.SYNTHETIC_BADGE and
    config.SYNTHETIC_REAL_FACTS_BADGE.
    """

    __table_args__ = (
        _one_of("listing", "status", ListingStatus),
        _one_of("listing", "source", ListingSource),
        _one_of("listing", "room_type", RoomType),
        CheckConstraint("rent > 0", name="ck_listing_rent"),
        CheckConstraint("end_date >= start_date", name="ck_listing_dates"),
        CheckConstraint(
            f"listing_text IS NULL OR length(listing_text) <= {config.LISTING_TEXT_MAX_CHARS}",
            name="ck_listing_text_length",
        ),
        CheckConstraint("synthetic = 1", name="ck_listing_synthetic"),
        CheckConstraint("lease_end IS NULL OR end_date <= lease_end", name="ck_listing_within_lease"),
    )

    id: int | None = Field(default=None, primary_key=True)
    sublessor_id: int = Field(foreign_key="user.id", index=True)
    landlord_id: int | None = Field(default=None, foreign_key="landlord.id", index=True)
    pool_id: int | None = None  # row in the shared listings pool (ml/data/listings.csv)
    source: str = ListingSource.SYNTHETIC.value
    source_listing_id: str | None = None  # scraped listing_id, never shown
    dates_adjusted: bool = False  # True when any shown date is not the poster's own
    neighborhood_filled: bool = False
    neighborhood: str
    zip: str | None = None
    lat: float | None = None
    lon: float | None = None
    room_type: str = RoomType.PRIVATE_ROOM.value
    beds: int | None = None
    baths: float | None = None
    rent: int
    start_date: date
    end_date: date
    furnished: bool = False
    laundry_in_unit: bool = False
    private_bath: bool = False
    step_free: bool = False  # from scraped wheelchair_accessible; blank means False
    elevator: bool = False
    generated_description: str = ""  # from templates, never the scraped text (R-DATA-01)
    listing_text: str | None = None  # sublessor-written; display-only; scanned by R-FLAG-01
    status: str = Field(default=ListingStatus.DRAFT.value, index=True)
    flag_reasons: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    price_reference: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    synthetic: bool = True
    # R-TRUST-05: the sublessor is the current tenant. A lease is on file (simulated), the sublet
    # ends by the lease's end, and the landlord's listing approval confirms the tenancy.
    lease_on_file: bool = False
    lease_end: date | None = None
    tenant_confirmed_at: NaiveDatetime | None = None


class Household(SQLModel, table=True):
    """The roommates who stay, with their fixed habit answers (section 7)."""

    __table_args__ = tuple(
        _one_of("household", q, answers) for q, answers in config.SHARED_HABIT_QUESTIONS.items()
    )

    listing_id: int = Field(foreign_key="listing.id", primary_key=True)
    roommate_names: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    bedtime: str
    cleanliness: str
    guests: str
    noise: str
    smoking_ok: bool
    pets_ok: bool


class Request(SQLModel, table=True):
    """What a subletter is looking for. `free_text` is display-only (R-FAIR-01)."""

    __table_args__ = (
        _one_of("request", "needs_furnished", config.NEEDS_FURNISHED),
        CheckConstraint("budget > 0", name="ck_request_budget"),
        CheckConstraint("end_date >= start_date", name="ck_request_dates"),
    )

    id: int | None = Field(default=None, primary_key=True)
    subletter_id: int = Field(foreign_key="user.id", index=True)
    start_date: date
    end_date: date
    budget: int
    work_area: str  # key in assets/work_areas.csv
    needs_furnished: str = "any"
    wants_private_bath: bool = False
    needs_step_free: bool = False
    free_text: str | None = None
    active: bool = True
    waitlisted: bool = False  # F10: alert when a newly live listing fits this request (step 7)


class ProfileAnswer(SQLModel, table=True):
    """A subletter's fixed answer to one profile question (section 7)."""

    __tablename__ = "profile_answer"
    __table_args__ = (
        UniqueConstraint("user_id", "question", name="uq_profile_answer_user_question"),
        _answer_check("profile_answer", config.SUBLETTER_QUESTIONS),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    question: str
    answer: str


class Swipe(SQLModel, table=True):
    """One like or pass. Subletter swipes: to = sublessor; household swipes: from = sublessor."""

    __table_args__ = (
        UniqueConstraint("from_user_id", "to_user_id", "listing_id", name="uq_swipe_once"),
        _one_of("swipe", "model_mode", ModelMode, nullable=True),
        CheckConstraint("from_user_id <> to_user_id", name="ck_swipe_not_self"),
        CheckConstraint(
            f"note IS NULL OR length(note) <= {config.LIKE_NOTE_MAX_CHARS}", name="ck_swipe_note_length"
        ),
        CheckConstraint("liked = 1 OR note IS NULL", name="ck_swipe_note_on_like"),
        CheckConstraint("liked = 0 OR pass_reason IS NULL", name="ck_swipe_reason_on_pass"),
        CheckConstraint("cf_weight IS NULL OR (cf_weight >= 0 AND cf_weight <= 1)", name="ck_swipe_cf_weight"),
    )

    id: int | None = Field(default=None, primary_key=True)
    from_user_id: int = Field(foreign_key="user.id", index=True)
    to_user_id: int = Field(foreign_key="user.id", index=True)
    listing_id: int = Field(foreign_key="listing.id", index=True)
    target_detail: str | None = None  # the detail chip a like targeted
    note: str | None = None
    liked: bool
    pass_reason: str | None = None
    score_at_time: float | None = None
    content_score: float | None = None
    cf_score: float | None = None
    cf_weight: float | None = None
    model_mode: str | None = None
    synthetic: bool = True
    created_at: NaiveDatetime


class Match(SQLModel, table=True):
    """Created only by a mutual like (R-MATCH-01)."""

    __table_args__ = (
        _one_of("match", "status", MatchStatus),
        _one_of("match", "cancel_reason", CancelReason, nullable=True),
        CheckConstraint(
            "(status = 'cancelled') = (cancel_reason IS NOT NULL)", name="ck_match_reason_iff_cancelled"
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    listing_id: int = Field(foreign_key="listing.id", index=True)
    sublessor_id: int = Field(foreign_key="user.id")
    subletter_id: int = Field(foreign_key="user.id", index=True)
    status: str = Field(default=MatchStatus.MATCHED.value, index=True)
    cancel_reason: str | None = None
    created_at: NaiveDatetime
    updated_at: NaiveDatetime


class Approval(SQLModel, table=True):
    """A landlord approval of a listing, or a roommate or landlord approval of a match."""

    __table_args__ = (
        _one_of("approval", "approver_kind", ApproverKind),
        _one_of("approval", "decision", ApprovalDecision),
        CheckConstraint("(match_id IS NULL) <> (listing_id IS NULL)", name="ck_approval_one_target"),
    )

    id: int | None = Field(default=None, primary_key=True)
    match_id: int | None = Field(default=None, foreign_key="match.id", index=True)
    listing_id: int | None = Field(default=None, foreign_key="listing.id", index=True)
    approver_kind: str
    approver_name: str
    decision: str = Field(default=ApprovalDecision.PENDING.value, index=True)
    reason: str | None = None
    requested_at: NaiveDatetime
    reminded_at: NaiveDatetime | None = None
    decided_at: NaiveDatetime | None = None


class Agreement(SQLModel, table=True):
    """The sublease. Its fictional address is the only place an address appears (R-PRIV-01)."""

    __table_args__ = (
        CheckConstraint("rent > 0 AND deposit >= 0 AND fee >= 0", name="ck_agreement_amounts"),
        CheckConstraint("end_date >= start_date", name="ck_agreement_dates"),
    )

    match_id: int = Field(foreign_key="match.id", primary_key=True)
    rent: int
    deposit: int
    fee: int
    start_date: date
    end_date: date
    address: str  # fictional, generated when the agreement is created
    landlord_approval_id: int | None = Field(default=None, foreign_key="approval.id")
    signed_by_sublessor_at: NaiveDatetime | None = None
    signed_by_subletter_at: NaiveDatetime | None = None


class Payment(SQLModel, table=True):
    """A simulated payment record; no real money moves (section 3, R-PAY-01)."""

    __table_args__ = (
        UniqueConstraint("match_id", "kind", name="uq_payment_match_kind"),
        _one_of("payment", "kind", PaymentKind),
        _one_of("payment", "status", PaymentStatus),
        CheckConstraint("amount >= 0", name="ck_payment_amount"),
    )

    id: int | None = Field(default=None, primary_key=True)
    match_id: int = Field(foreign_key="match.id", index=True)
    kind: str
    amount: int
    status: str


class Message(SQLModel, table=True):
    """A chat message. A flagged message is still shown, with a warning (section 13.2)."""

    id: int | None = Field(default=None, primary_key=True)
    match_id: int = Field(foreign_key="match.id", index=True)
    sender_id: int = Field(foreign_key="user.id")
    text: str
    flagged: bool = False
    flag_reason: str | None = None
    created_at: NaiveDatetime


class StaffItem(SQLModel, table=True):
    """A red flag waiting for staff review (R-FLAG-01)."""

    __tablename__ = "staff_item"
    __table_args__ = (
        _one_of("staff_item", "kind", StaffItemKind),
        _one_of("staff_item", "status", StaffItemStatus),
    )

    id: int | None = Field(default=None, primary_key=True)
    kind: str
    ref_id: int  # listing.id, message.id or swipe.id, depending on kind
    reasons: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    status: str = Field(default=StaffItemStatus.OPEN.value, index=True)


class OwnershipDocument(SQLModel, table=True):
    """A landlord's ownership evidence and the simulated check's result (R-TRUST-04). The file is
    stored only to say "Document on file" (`stored_path`, never served or shown to another role);
    nothing is parsed: the check reads the typed owner name and parcel ID."""

    __tablename__ = "ownership_document"
    __table_args__ = (
        _one_of("ownership_document", "kind", OwnershipDocKind),
        _one_of("ownership_document", "status", CheckOutcome),
    )

    id: int | None = Field(default=None, primary_key=True)
    landlord_id: int = Field(foreign_key="landlord.id", index=True)
    kind: str
    file_name: str | None = None
    stored_path: str | None = None
    owner_name: str
    parcel_id: str
    uploaded_at: NaiveDatetime
    status: str
    reason: str
    next_step: str = ""


class Outcome(SQLModel, table=True):
    """The answer to "Did it work out?" from one side of a match."""

    __table_args__ = (UniqueConstraint("match_id", "answered_by", name="uq_outcome_match_user"),)

    id: int | None = Field(default=None, primary_key=True)
    match_id: int = Field(foreign_key="match.id", index=True)
    worked_out: bool
    answered_by: int = Field(foreign_key="user.id")


class Event(SQLModel, table=True):
    """One state change (R-LOG-01). Dashboard metrics are computed only from these rows."""

    id: int | None = Field(default=None, primary_key=True)
    at: NaiveDatetime = Field(index=True)  # demo clock time
    actor_id: int | None = Field(default=None, foreign_key="user.id")
    kind: str = Field(index=True)
    ref_table: str | None = None
    ref_id: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class Setting(SQLModel, table=True):
    """Shared demo state: clock, switches, scenario and suggested personas (section 8)."""

    key: str = Field(primary_key=True)
    value: str
