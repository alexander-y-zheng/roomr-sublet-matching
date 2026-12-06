"""The event log (R-LOG-01): every state change writes one row, stamped with demo time.

Dashboard metrics are computed only from these rows (section 14.5). Call `log_event` inside the
same session as the change it records, so both commit together or neither does.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlmodel import Session, SQLModel, select

from core import clock
from core.models import Event


class EventKind(StrEnum):
    """Every event kind (R-LOG-01). The dashboard (section 14.5) counts these."""

    CLOCK_SET = "clock_set"
    CLOCK_ADVANCED = "clock_advanced"
    CLOCK_JUMPED = "clock_jumped"  # Demo Control: jump to a deal's move-in or move-out
    # People (R-TRUST-02)
    USER_SIGNED_UP = "user_signed_up"
    LANDLORD_CREATED = "landlord_created"
    VERIFICATION_PASSED = "verification_passed"
    VERIFICATION_FAILED = "verification_failed"
    ACCOUNT_LOCKED = "account_locked"
    PROFILE_ANSWERS_SAVED = "profile_answers_saved"
    REQUEST_CREATED = "request_created"
    AUDIENCE_PROFILE_CREATED = "audience_profile_created"
    WAITLIST_JOINED = "waitlist_joined"  # F10 (step 7)
    WAITLIST_ALERT = "waitlist_alert"  # a newly live listing fits a waitlisted request
    # Landlord ownership (R-TRUST-04)
    OWNERSHIP_CHECKED = "ownership_checked"  # payload: status (pass/fail/pending), reason
    LANDLORD_VERIFIED = "landlord_verified"  # by a passed check or a staff approval
    OWNERSHIP_REVIEWED = "ownership_reviewed"  # staff approved or rejected an ownership review
    # Listings (R-TRUST-01, R-FLAG-01, R-TRUST-03)
    LISTING_CREATED = "listing_created"
    LISTING_FLAGGED = "listing_flagged"
    LISTING_BLOCKED = "listing_blocked"
    LISTING_UNBLOCKED = "listing_unblocked"  # its landlord verified ownership: sent for approval (R-TRUST-04)
    LISTING_SUBMITTED = "listing_submitted"
    LISTING_APPROVED = "listing_approved"
    LISTING_REJECTED = "listing_rejected"
    LISTING_APPROVAL_EXPIRED = "listing_approval_expired"
    LISTING_REMOVED = "listing_removed"
    LISTING_ON_HOLD = "listing_on_hold"
    LISTING_RELEASED = "listing_released"
    LISTING_FILLED = "listing_filled"
    LANDLORD_REMINDER_SENT = "landlord_reminder_sent"
    # Staff review (R-FLAG-01)
    STAFF_ITEM_OPENED = "staff_item_opened"
    STAFF_ITEM_CLEARED = "staff_item_cleared"
    FRAUD_CONFIRMED = "fraud_confirmed"
    NOTE_FLAGGED = "note_flagged"
    # Swipes and matches (R-MATCH-01)
    SWIPE_LIKED = "swipe_liked"
    SWIPE_PASSED = "swipe_passed"
    MATCH_CREATED = "match_created"
    MESSAGE_SENT = "message_sent"
    MESSAGE_FLAGGED = "message_flagged"
    # The deal (R-ROOM-01, R-TRUST-03, R-HOLD-01, R-PAY-01)
    SUBLET_PROPOSED = "sublet_proposed"
    ROOMMATE_APPROVED = "roommate_approved"
    ROOMMATE_REJECTED = "roommate_rejected"
    ROOMMATES_APPROVED = "roommates_approved"
    LANDLORD_APPROVAL_REQUESTED = "landlord_approval_requested"
    LANDLORD_APPROVED_SUBLETTER = "landlord_approved_subletter"
    LANDLORD_REJECTED_SUBLETTER = "landlord_rejected_subletter"
    LANDLORD_APPROVAL_EXPIRED = "landlord_approval_expired"
    AGREEMENT_CREATED = "agreement_created"
    AGREEMENT_SIGNED_BY = "agreement_signed_by"
    AGREEMENT_SIGNED = "agreement_signed"
    PAYMENT_HELD = "payment_held"
    MOVED_IN = "moved_in"
    PAYMENT_RELEASED = "payment_released"
    FEE_CHARGED = "fee_charged"
    ROOM_CHECKED = "room_checked"
    DEPOSIT_RETURNED = "deposit_returned"
    PAYMENTS_REFUNDED = "payments_refunded"  # held money returned when a paid deal is cancelled
    MATCH_COMPLETED = "match_completed"
    MATCH_CANCELLED = "match_cancelled"
    OUTCOME_RECORDED = "outcome_recorded"
    # Market aggregation (R-AGG-01): a subletter asked a poster outside Roomr to join
    EXTERNAL_INVITE_SENT = "external_invite_sent"  # payload: external_key (ref: the subletter)
    # Demo Control
    MODEL_MODE_SET = "model_mode_set"
    FORCE_FAIL_SET = "force_fail_set"
    CONTRAST_PAIR_PICKED = "contrast_pair_picked"
    TOP_PICK_CHOSEN = "top_pick_chosen"
    # A refused action (R-UX-01): not a state change, logged for the dashboard's drop-off reasons.
    ACTION_REFUSED = "action_refused"
    POPULATION_LOADED = "population_loaded"  # the seeded background (section 15.2): a starting state
    SCENARIO_LOADED = "scenario_loaded"  # a preset finished loading (section 15.4)


def _jsonable(value: Any) -> Any:
    """Make a payload storable as JSON (dates become ISO strings)."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return value


def log_event(
    session: Session,
    kind: str,
    *,
    actor_id: int | None = None,
    ref_table: str | None = None,
    ref_id: int | None = None,
    payload: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> Event:
    """Record one state change at the current demo time (R-LOG-01) and return the row.

    `at` stamps a due-time event (the 48 h reminder, the 72 h expiry) with its due time instead of
    the time a clock jump found it (step 5 decision 3). It may not be later than the demo clock.
    """
    if not str(kind).strip():
        raise ValueError("An event needs a kind.")
    if ref_table is not None and ref_table not in SQLModel.metadata.tables:
        raise ValueError(f"Unknown table for an event reference: {ref_table!r}.")
    if ref_id is not None and ref_table is None:
        raise ValueError("An event that references a row must name its table.")
    current = clock.now(session)
    if at is not None and at > current:
        raise ValueError("An event can't be stamped later than the demo clock.")
    event = Event(
        at=at or current,
        actor_id=actor_id,
        kind=str(kind),
        ref_table=ref_table,
        ref_id=ref_id,
        payload=_jsonable(payload or {}),
    )
    session.add(event)
    session.flush()
    return event


def list_events(
    session: Session,
    *,
    kind: str | None = None,
    since: datetime | None = None,
    ref_table: str | None = None,
    ref_id: int | None = None,
) -> list[Event]:
    """Events in demo-time order, optionally filtered (the dashboard reads only these)."""
    statement = select(Event)
    if kind is not None:
        statement = statement.where(Event.kind == str(kind))
    if since is not None:
        statement = statement.where(Event.at >= since)
    if ref_table is not None:
        statement = statement.where(Event.ref_table == ref_table)
    if ref_id is not None:
        statement = statement.where(Event.ref_id == ref_id)
    return list(session.exec(statement.order_by(Event.at, Event.id)))


def notifications_for(session: Session, user_id: int, *, since: datetime | None = None) -> list[Event]:
    """Events addressed to `user_id` (payload `notify`), newest first (step 5 decision 2).

    Notifications are database records (section 3): an event whose payload carries `notify`
    (user ids) and `message` (the text to show).
    """
    statement = select(Event)
    if since is not None:
        statement = statement.where(Event.at >= since)
    rows = session.exec(statement.order_by(Event.at.desc(), Event.id.desc()))
    return [e for e in rows if user_id in (e.payload or {}).get("notify", ())]


def notification_text(event: Event, user_id: int) -> str:
    """The text for `user_id`: its own entry in `messages` if the event has one, else `message`."""
    payload = event.payload or {}
    return (payload.get("messages") or {}).get(str(user_id)) or payload.get("message", "")
