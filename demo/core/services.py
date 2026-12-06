"""State transitions (CLAUDE.md sections 7, 9, 10 and 13.2). Views call only these to change state.

Every public function opens its own transaction, writes one or more events for the changes it
makes (R-LOG-01), and returns a `Result`. A refused action returns `ok=False` with what happened
and what the user can do next (R-UX-01), never a bare exception, and logs `action_refused` so the
dashboard can count drop-offs. Notifications are events whose payload carries `notify` (user
ids) and `message` (step 5 decision 2). All times come from the demo clock (section 8).
"""

import csv
import os
import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from core import clock, config, db, events, matching, pricing, rules, verification
from core.eligibility import ADVANCED_DEAL_STATUSES
from core.events import EventKind
from core.models import (
    Agreement,
    ApprovalDecision,
    Approval,
    ApproverKind,
    CancelReason,
    CheckOutcome,
    Household,
    Landlord,
    LandlordResponse,
    Listing,
    ListingStatus,
    Match,
    MatchStatus,
    Message,
    ModelMode,
    Outcome,
    OwnershipDocKind,
    OwnershipDocument,
    Payment,
    PaymentKind,
    PaymentStatus,
    ProfileAnswer,
    Request,
    Role,
    RoomType,
    SettingKey,
    StaffItem,
    StaffItemKind,
    StaffItemStatus,
    Swipe,
    User,
    VerificationStatus,
    suggested_persona_key,
)
from core.snapshot import SnapshotError


@dataclass(frozen=True)
class Result:
    """What a service did. `ok=False` is a refusal: show `message` and `next_step` (R-UX-01)."""

    ok: bool
    message: str
    next_step: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.ok


def _refuse(s: Session, action: str, message: str, next_step: str, *, actor_id: int | None = None,
            **data: Any) -> Result:
    payload: dict[str, Any] = {"action": action, "message": message, **data}
    if actor_id is not None and s.get(User, actor_id) is None:
        # event.actor_id references user.id: log a stale or unknown persona anonymously, so the
        # refusal still reaches the window instead of failing on the foreign key (R-UX-01).
        payload["unknown_actor_id"], actor_id = actor_id, None
    events.log_event(s, EventKind.ACTION_REFUSED, actor_id=actor_id, payload=payload)
    return Result(False, message, next_step, data)


def _log(s: Session, kind: str, *, actor_id: int | None = None, ref: Any = None, notify: Sequence[int] = (),
         message: str | None = None, at: datetime | None = None, **payload: Any) -> None:
    body = dict(payload)
    if notify:
        body["notify"] = sorted({int(u) for u in notify if u is not None})
    if message:
        body["message"] = message
    ref_table = ref.__class__.__tablename__ if ref is not None else None
    events.log_event(s, kind, actor_id=actor_id, ref_table=ref_table, ref_id=getattr(ref, "id", None),
                     payload=body, at=at)


_FIRST_NAME = re.compile(r"^[A-Za-z][A-Za-z'\-]{0,29}$")


def _first_name_problem(name: str) -> str | None:
    if not _FIRST_NAME.match((name or "").strip()):
        return "Use a first name only (letters, no spaces)."
    return None


def _school_for(email: str) -> str | None:
    domain = (email or "").strip().lower().rpartition("@")[2]
    for suffix, school in config.SCHOOL_NAMES.items():
        if domain == suffix or domain.endswith("." + suffix):
            return school
    return domain if domain.endswith(config.SCHOOL_EMAIL_SUFFIX) else None


def _user(s: Session, user_id: int | None, role: Role | None = None) -> User | None:
    user = s.get(User, user_id) if user_id is not None else None
    if user is None or (role is not None and user.role != role.value):
        return None
    return user


def _verified(user: User) -> bool:
    return user.verification_status == VerificationStatus.VERIFIED.value


NOT_VERIFIED_STEP = "Verify your school email first (it must end in .edu)."


# --- People (R-TRUST-02) ----------------------------------------------------------------------


def _sign_up(s: Session, role: Role | str, display_name: str, email: str, *, school: str | None = None,
             persona_key: str | None = None, is_audience: bool = False) -> Result:
    role = Role(role)
    problem = _first_name_problem(display_name)
    if problem:
        return _refuse(s, "sign_up", problem, "Type just the first name.")
    if persona_key and s.exec(select(User.id).where(User.persona_key == persona_key)).first() is not None:
        # A cast member signs up once (a double click on Sign up, or a second window).
        return _refuse(s, "sign_up", f"{display_name.strip()} has already signed up.",
                       "Pick them under Acting as.", persona_key=persona_key)
    user = User(role=role.value, display_name=display_name.strip(), email=(email or "").strip(),
                school=school or _school_for(email), synthetic=True, is_audience=is_audience,
                persona_key=persona_key)
    s.add(user)
    s.flush()
    _log(s, EventKind.USER_SIGNED_UP, actor_id=user.id, ref=user, role=role.value, is_audience=is_audience)
    return Result(True, f"Welcome, {user.display_name}.", data={"user_id": user.id})


def sign_up(role: Role | str, display_name: str, email: str, *, school: str | None = None,
            persona_key: str | None = None, is_audience: bool = False) -> Result:
    """Create a user (unverified). Every user is synthetic (section 3)."""
    with db.session_scope(write=True) as s:
        return _sign_up(s, role, display_name, email, school=school, persona_key=persona_key,
                        is_audience=is_audience)


def _force_fail(s: Session) -> bool:
    return (db.get_setting(s, SettingKey.FORCE_FAIL_STUDENT_CHECK, "false") or "").lower() == "true"


def _verify(s: Session, user: User, email: str | None) -> Result:
    if user.verification_status == VerificationStatus.LOCKED.value:
        check = verification.check_student_email(email, tries_used=user.verify_tries)
        return _refuse(s, "verify_school_email", check.reason, check.next_step, actor_id=user.id,
                       user_id=user.id, check="fail")
    if user.verification_status == VerificationStatus.VERIFIED.value:
        return Result(True, "School email already confirmed.", data={"user_id": user.id, "check": "pass"})
    if email is not None:
        user.email = email.strip()
        user.school = _school_for(user.email) or user.school
    check = verification.check_student_email(user.email, tries_used=user.verify_tries, force_fail=_force_fail(s))
    update = verification.next_verification_state(check, tries_used=user.verify_tries,
                                                  current=user.verification_status)
    user.verification_status, user.verify_tries = update.status.value, update.verify_tries
    s.add(user)
    data = {"user_id": user.id, "check": check.status.value, "simulated": True,
            "tries_left": max(0, config.MAX_VERIFY_TRIES - user.verify_tries)}
    if check.passed:
        _log(s, EventKind.VERIFICATION_PASSED, actor_id=user.id, ref=user)
        return Result(True, check.reason, data=data)
    kind = EventKind.ACCOUNT_LOCKED if update.status == VerificationStatus.LOCKED else EventKind.VERIFICATION_FAILED
    _log(s, kind, actor_id=user.id, ref=user, reason=check.reason, tries=user.verify_tries)
    return Result(False, check.reason, check.next_step, data)


def verify_school_email(user_id: int, email: str | None = None) -> Result:
    """R-TRUST-02: the simulated school-email check. `email` replaces the address first (a retry).
    The third failure locks the account."""
    with db.session_scope(write=True) as s:
        user = _user(s, user_id)
        if user is None:
            return _refuse(s, "verify_school_email", "That account doesn't exist.", "Pick a persona first.")
        return _verify(s, user, email)


def create_landlord(display_name: str, company: str, *, account_verified: bool,
                    demo_response: LandlordResponse | str = LandlordResponse.APPROVE,
                    email: str | None = None, persona_key: str | None = None) -> Result:
    """A landlord account (fictional company). Landlord verification is R-TRUST-01's, not email."""
    with db.session_scope(write=True) as s:
        email = email or f"{display_name.strip().lower()}@{config.NON_SCHOOL_DEMO_DOMAIN}"
        made = _sign_up(s, Role.LANDLORD, display_name, email, persona_key=persona_key)
        if not made.ok:
            return made
        landlord = Landlord(user_id=made.data["user_id"], company=company, account_verified=account_verified,
                            demo_response=LandlordResponse(demo_response).value)
        s.add(landlord)
        s.flush()
        _log(s, EventKind.LANDLORD_CREATED, ref=landlord, company=company, account_verified=account_verified)
        return Result(True, f"{company} added.", data={"user_id": landlord.user_id, "landlord_id": landlord.id})


def _answers_problem(answers: Mapping[str, str]) -> str | None:
    for question, choices in config.SUBLETTER_QUESTIONS.items():
        if answers.get(question) not in choices:
            return f"Pick one of the fixed answers for {question}."
    return None


def _save_answers(s: Session, user: User, answers: Mapping[str, str]) -> Result:
    problem = _answers_problem(answers)
    if problem:
        return _refuse(s, "save_answers", problem, "Choose an answer for every question.", actor_id=user.id)
    existing = {a.question: a for a in s.exec(select(ProfileAnswer).where(ProfileAnswer.user_id == user.id))}
    for question in config.SUBLETTER_QUESTIONS:
        row = existing.get(question) or ProfileAnswer(user_id=user.id, question=question, answer=answers[question])
        row.answer = answers[question]
        s.add(row)
    s.flush()
    _log(s, EventKind.PROFILE_ANSWERS_SAVED, actor_id=user.id, ref=user)
    return Result(True, "Answers saved.", data={"user_id": user.id})


def save_answers(user_id: int, answers: Mapping[str, str]) -> Result:
    """The six fixed profile answers (section 7). Free text is never an answer."""
    with db.session_scope(write=True) as s:
        user = _user(s, user_id, Role.SUBLETTER)
        if user is None:
            return _refuse(s, "save_answers", "Only a subletter answers these questions.", "Pick a subletter persona.")
        return _save_answers(s, user, answers)


def _create_request(s: Session, user: User, start_date: date, end_date: date, budget: int, work_area: str,
                    needs_furnished: str, wants_private_bath: bool, needs_step_free: bool,
                    free_text: str | None) -> Result:
    if end_date < start_date:
        return _refuse(s, "create_request", "The end date is before the start date.", "Fix the dates.", actor_id=user.id)
    if budget <= 0:
        return _refuse(s, "create_request", "The budget must be more than $0.", "Enter a monthly budget.", actor_id=user.id)
    if work_area not in matching.commute_module.work_areas():
        return _refuse(s, "create_request", "Unknown work area.", "Pick a work area from the list.", actor_id=user.id)
    if needs_furnished not in config.NEEDS_FURNISHED:
        return _refuse(s, "create_request", "Pick yes, no or any for furnished.", "Choose a furnished option.",
                       actor_id=user.id)
    waitlisted = False
    for old in s.exec(select(Request).where(Request.subletter_id == user.id, Request.active == True)):  # noqa: E712
        old.active = False
        waitlisted = waitlisted or old.waitlisted  # widening a request keeps the waitlist (F10)
        s.add(old)
    request = Request(subletter_id=user.id, start_date=start_date, end_date=end_date, budget=int(budget),
                      work_area=work_area, needs_furnished=needs_furnished, wants_private_bath=wants_private_bath,
                      needs_step_free=needs_step_free, free_text=free_text, waitlisted=waitlisted)
    s.add(request)
    s.flush()
    _log(s, EventKind.REQUEST_CREATED, actor_id=user.id, ref=request, budget=int(budget), work_area=work_area)
    return Result(True, "Request saved.", data={"request_id": request.id})


def create_request(subletter_id: int, *, start_date: date, end_date: date, budget: int, work_area: str,
                   needs_furnished: str = "any", wants_private_bath: bool = False,
                   needs_step_free: bool = False, free_text: str | None = None) -> Result:
    """A subletter's request (section 7); replaces their previous active one."""
    with db.session_scope(write=True) as s:
        user = _user(s, subletter_id, Role.SUBLETTER)
        if user is None:
            return _refuse(s, "create_request", "Only a subletter can make a request.", "Pick a subletter persona.")
        return _create_request(s, user, start_date, end_date, budget, work_area, needs_furnished,
                               wants_private_bath, needs_step_free, free_text)


def _active_request(s: Session, subletter_id: int) -> Request | None:
    return s.exec(select(Request).where(Request.subletter_id == subletter_id, Request.active == True)  # noqa: E712
                  .order_by(Request.id.desc())).first()


def join_waitlist(subletter_id: int) -> Result:
    """F10 (section 14.3): no room fits yet, so alert this subletter when a newly live listing fits
    their current request (`_alert_waitlist`)."""
    with db.session_scope(write=True) as s:
        user = _user(s, subletter_id, Role.SUBLETTER)
        if user is None:
            return _refuse(s, "join_waitlist", "Only a subletter can join the waitlist.", "Pick a subletter persona.")
        if not _verified(user):
            return _refuse(s, "join_waitlist", "Verify your school email before you join the waitlist.",
                           NOT_VERIFIED_STEP, actor_id=user.id)
        request = _active_request(s, user.id)
        if request is None:
            return _refuse(s, "join_waitlist", "Tell us your dates, budget and work area first.",
                           "Fill in your request.", actor_id=user.id)
        if request.waitlisted:
            return Result(True, "You're already on the waitlist.", "We'll alert you when a room fits.")
        request.waitlisted = True
        s.add(request)
        _log(s, EventKind.WAITLIST_JOINED, actor_id=user.id, ref=request)
        return Result(True, "You're on the waitlist.", "We'll alert you here when a new room fits your request.",
                      {"request_id": request.id})


def _alert_waitlist(s: Session, listing: Listing, actor_id: int | None) -> None:
    """A listing just went live: alert each waitlisted subletter it now fits (F10), once per room."""
    s.flush()
    waiting = s.exec(select(Request).where(Request.active == True, Request.waitlisted == True)).all()  # noqa: E712
    if not waiting:
        return
    alerted = {uid for e in events.list_events(s, kind=EventKind.WAITLIST_ALERT, ref_table="listing", ref_id=listing.id)
               for uid in (e.payload or {}).get("notify", ())}
    for request in waiting:
        if request.subletter_id in alerted:
            continue
        if not matching.eligibility_for(request.subletter_id, listing.id, matching.SUBLETTER, session=s).ok:
            continue
        _log(s, EventKind.WAITLIST_ALERT, actor_id=actor_id, ref=listing, request_id=request.id,
             notify=[request.subletter_id],
             message=f"A new room fits your request: {listing.neighborhood}, ${listing.rent:,}/month. "
                     "It's in your deck now.")


def create_audience_profile(display_name: str, email: str, *, period_key: str, budget: int, work_area: str,
                            answers: Mapping[str, str], needs_furnished: str = "any",
                            wants_private_bath: bool = False) -> Result:
    """The live audience profile (sections 7 and 14.3): only the form's allowed values, then the
    school-email check. A failed check keeps the profile (unverified) so the driver can retry with
    `verify_school_email(user_id, email)`; `data["user_id"]` is always set when it was created.
    The profile becomes the subletter window's suggested persona."""
    with db.session_scope(write=True) as s:
        period = next((p for p in config.CO_OP_PERIODS if p.key == period_key), None)
        problems = [
            (display_name not in config.AUDIENCE_NAMES, "Pick a name from the list."),
            (period is None, "Pick one of the co-op periods."),
            (not (config.BUDGET_MIN <= budget <= config.BUDGET_MAX and (budget - config.BUDGET_MIN) % config.BUDGET_STEP == 0),
             f"Pick a budget from ${config.BUDGET_MIN:,} to ${config.BUDGET_MAX:,} in steps of ${config.BUDGET_STEP}."),
            (work_area not in matching.commute_module.work_areas(), "Pick a work area from the list."),
            (_answers_problem(answers) is not None, "Pick one of the fixed answers for every question."),
            (needs_furnished not in config.NEEDS_FURNISHED, "Pick yes, no or any for furnished."),
        ]
        for bad, message in problems:
            if bad:
                return _refuse(s, "create_audience_profile", message, "Use the form's choices.")
        made = _sign_up(s, Role.SUBLETTER, display_name, email, is_audience=True)
        user = s.get(User, made.data["user_id"])
        _save_answers(s, user, answers)
        _create_request(s, user, period.start, period.end, budget, work_area, needs_furnished,
                        wants_private_bath, False, None)  # decision B: no step-free need on the live form
        db.set_setting(s, SettingKey.AUDIENCE_USER_ID, str(user.id))
        # A reloaded subletter window opens on this profile, not a blank form (step 9, as LIVE_BACKUP does).
        db.set_setting(s, suggested_persona_key(Role.SUBLETTER), str(user.id))
        _log(s, EventKind.AUDIENCE_PROFILE_CREATED, actor_id=user.id, ref=user, period=period_key,
             budget=budget, work_area=work_area)
        checked = _verify(s, user, None)
        return Result(checked.ok, checked.message, checked.next_step, {**checked.data, "user_id": user.id})


# --- Listings (R-TRUST-01, R-FLAG-01, R-PRICE-01) ---------------------------------------------


@lru_cache(maxsize=1)
def _zip_centroids() -> dict[str, tuple[float, float]]:
    with open(config.ZCTA_CENTROIDS_CSV, newline="", encoding="utf-8") as f:
        return {row["zip"].zfill(5): (float(row["lat"]), float(row["lon"])) for row in csv.DictReader(f)}


def describe_listing(neighborhood: str, beds: int | None, n_roommates: int | None, facts: Sequence[str],
                     room_type: str = RoomType.PRIVATE_ROOM.value) -> str:
    """Template description in the listing's own room type (never scraped text, R-DATA-01).
    `n_roommates=None` (a room listed elsewhere, with no household on Roomr, R-AGG-01) says
    nothing about roommates."""
    if room_type == RoomType.ENTIRE_UNIT.value:
        text = f"Entire {beds}-bedroom apartment in {neighborhood}." if beds else f"Entire apartment in {neighborhood}."
    else:
        unit = f"a {beds}-bedroom apartment" if beds and beds >= 2 else "a shared apartment"
        kind = "Shared room" if room_type == RoomType.SHARED_ROOM.value else "Private room"
        text = f"{kind} in {unit} in {neighborhood}."
    if facts:
        text += " " + " · ".join(facts) + "."
    if n_roommates is None or (n_roommates == 0 and room_type == RoomType.ENTIRE_UNIT.value):
        return text
    return text + f" {n_roommates} roommate{'' if n_roommates == 1 else 's'} staying."


def _household_problem(household: Mapping[str, Any], roommate_names: Sequence[str]) -> str | None:
    for question, choices in config.SHARED_HABIT_QUESTIONS.items():
        if household.get(question) not in choices:
            return f"Pick one of the fixed household answers for {question}."
    for key in ("smoking_ok", "pets_ok"):
        if not isinstance(household.get(key), bool):
            return f"Say yes or no for {key.replace('_ok', '')}."
    if any(_first_name_problem(n) for n in roommate_names):
        return "Roommates go by first name only."
    return None


def invite_external_poster(subletter_id: int, external_key: str) -> Result:
    """R-AGG-01 (web/CLAUDE.md 3.3): ask the poster of a room listed elsewhere (Around Boston) to
    join Roomr. Simulated: no contact details exist or are used, so only the event is recorded
    (R-LOG-01). Idempotent per (subletter, entry): a second invite logs nothing."""
    from core import aggregation  # aggregation imports this module (describe_listing)

    try:
        entry = aggregation.find_external((external_key or "").strip())  # cached; outside the write lock
        missing = False
    except (SnapshotError, OSError):
        entry, missing = None, True
    with db.session_scope(write=True) as s:
        user = _user(s, subletter_id, Role.SUBLETTER)
        if user is None:
            return _refuse(s, "invite_external_poster", "Only a subletter can invite a poster to Roomr.",
                           "Pick a subletter persona.", actor_id=subletter_id)
        if not _verified(user):
            return _refuse(s, "invite_external_poster", "Verify your school email before you invite anyone.",
                           NOT_VERIFIED_STEP, actor_id=user.id)
        if missing:
            return _refuse(s, "invite_external_poster", "The scraped market data isn't available on this machine.",
                           "Put the frozen snapshot in demo/data_frozen/ and generate the pool, then try again.",
                           actor_id=user.id)
        if entry is None:
            return _refuse(s, "invite_external_poster", "That room isn't in Around Boston.",
                           "Reload Around Boston and pick a room from the list.", actor_id=user.id)
        done = f"{config.AGG_INVITE_SENT}."
        if entry.key in aggregation.invited_keys(s, user.id):
            return Result(True, done, "", {"external_key": entry.key, "already_sent": True})
        _log(s, EventKind.EXTERNAL_INVITE_SENT, actor_id=user.id, ref=user, external_key=entry.key,
             sources=list(aggregation.source_names(entry.sources)), neighborhood=entry.neighborhood, rent=entry.rent)
        return Result(True, done, "", {"external_key": entry.key, "already_sent": False})


def _landlord_approved_listing(s: Session, listing_id: int) -> bool:
    return s.exec(select(Approval).where(Approval.listing_id == listing_id,
                                         Approval.decision == ApprovalDecision.APPROVED.value)).first() is not None


def _send_to_landlord(s: Session, listing: Listing, actor_id: int | None) -> Result:
    """After the red-flag check: R-TRUST-01 landlord check, then the approval request."""
    landlord = s.get(Landlord, listing.landlord_id) if listing.landlord_id else None
    check = verification.check_landlord_account(landlord)
    data = {"listing_id": listing.id, "status": None, "simulated": True}
    if not check.passed:
        listing.status = ListingStatus.BLOCKED.value
        s.add(listing)
        _log(s, EventKind.LISTING_BLOCKED, actor_id=actor_id, ref=listing, reason=check.reason,
             notify=[listing.sublessor_id], message=check.reason)
        return Result(False, check.reason, check.next_step, {**data, "status": listing.status})
    if _landlord_approved_listing(s, listing.id):  # a cleared flag on an approved listing
        listing.status = ListingStatus.LIVE.value
        s.add(listing)
        _log(s, EventKind.LISTING_APPROVED, actor_id=actor_id, ref=listing, via="staff_cleared",
             notify=[listing.sublessor_id], message="Your listing is live again.")
        _alert_waitlist(s, listing, actor_id)
        return Result(True, "Your listing is live again.", data={**data, "status": listing.status})
    listing.status = ListingStatus.PENDING_LANDLORD.value
    approval = Approval(listing_id=listing.id, approver_kind=ApproverKind.LANDLORD.value,
                        approver_name=landlord.company, requested_at=clock.now(s))
    s.add_all([listing, approval])
    s.flush()
    _log(s, EventKind.LISTING_SUBMITTED, actor_id=actor_id, ref=listing, approval_id=approval.id,
         notify=[landlord.user_id], message=f"New listing in {listing.neighborhood} waiting for your approval.")
    return Result(True, f"Sent to {landlord.company} for approval.",
                  f"We remind them after {config.LANDLORD_REMINDER_HOURS} hours.",
                  {**data, "status": listing.status, "approval_id": approval.id})


def _open_staff_item(s: Session, kind: StaffItemKind, ref_id: int, reasons: list[str]) -> StaffItem:
    item = StaffItem(kind=kind.value, ref_id=ref_id, reasons=reasons)
    s.add(item)
    s.flush()
    _log(s, EventKind.STAFF_ITEM_OPENED, ref=item, item_kind=kind.value, reasons=reasons)
    return item


def create_listing(sublessor_id: int, landlord_id: int | None, *, neighborhood: str, rent: int,
                   start_date: date, end_date: date, household: Mapping[str, Any],
                   roommate_names: Sequence[str], room_type: str = RoomType.PRIVATE_ROOM.value,
                   zip_code: str | None = None, lat: float | None = None, lon: float | None = None,
                   beds: int | None = None, baths: float | None = None, furnished: bool = False,
                   laundry_in_unit: bool = False, private_bath: bool = False, step_free: bool = False,
                   elevator: bool = False, listing_text: str | None = None, lease_end: date | None = None,
                   lease_file_name: str | None = None) -> Result:
    """Create and submit a listing (section 14.2): red flags first (R-FLAG-01; flagged listings go
    to staff), then the landlord check (R-TRUST-01; unverified -> blocked), then the approval
    request. The rent saved is the rent entered; the price reference is advice only (R-PRICE-01).

    R-TRUST-05: the sublessor attaches their lease (simulated: only "lease on file" is kept) and
    its end date, and the sublet may not run past it. The landlord's approval later confirms they
    are the current tenant (`tenant_confirmed_at`)."""
    with db.session_scope(write=True) as s:
        user = _user(s, sublessor_id, Role.SUBLESSOR)
        if user is None:
            return _refuse(s, "create_listing", "Only a sublessor can list a room.", "Pick a sublessor persona.")
        if not _verified(user):
            return _refuse(s, "create_listing", "You can't list a room before your school email is verified.",
                           NOT_VERIFIED_STEP, actor_id=user.id)
        problems = [
            (not neighborhood or not neighborhood.strip(), "Add the neighborhood."),
            (rent is None or rent <= 0, "Enter a monthly rent above $0."),
            (end_date < start_date, "The end date is before the start date."),
            (listing_text is not None and len(listing_text) > config.LISTING_TEXT_MAX_CHARS,
             f"Keep the listing text under {config.LISTING_TEXT_MAX_CHARS} characters."),
            (room_type not in {r.value for r in RoomType}, "Pick a room type."),
            (_household_problem(household, roommate_names) is not None,
             _household_problem(household, roommate_names) or ""),
        ]
        for bad, message in problems:
            if bad:
                return _refuse(s, "create_listing", message, "Fix the form and submit again.", actor_id=user.id)
        lease = _lease_problem(end_date, lease_end, lease_file_name)
        if lease is not None:
            return _refuse(s, "create_listing", *lease, actor_id=user.id)
        if (lat is None or lon is None) and zip_code:
            lat, lon = _zip_centroids().get(zip_code.zfill(5), (None, None))
        if lat is None or lon is None:
            return _refuse(s, "create_listing", "We need the ZIP code to estimate commutes.",
                           "Add the room's ZIP code.", actor_id=user.id)
        try:
            reference = pricing.price_reference(room_type, neighborhood, zip_code, lat, lon)
        except (SnapshotError, OSError):
            reference = None  # no snapshot: no suggestion and no price check
        facts = [n for n, on in (("Furnished", furnished), ("In-unit laundry", laundry_in_unit),
                                 ("Private bathroom", private_bath), ("Elevator", elevator),
                                 ("Step-free entry", step_free)) if on]
        listing = Listing(
            sublessor_id=user.id, landlord_id=landlord_id, neighborhood=neighborhood.strip(), zip=zip_code,
            lat=lat, lon=lon, room_type=room_type, beds=beds, baths=baths, rent=int(rent),
            start_date=start_date, end_date=end_date, furnished=furnished, laundry_in_unit=laundry_in_unit,
            private_bath=private_bath, step_free=step_free, elevator=elevator,
            generated_description=describe_listing(neighborhood.strip(), beds, len(roommate_names), facts,
                                                   room_type),
            listing_text=listing_text, status=ListingStatus.DRAFT.value,
            price_reference=reference.to_json() if reference else None, synthetic=True,
            lease_on_file=True, lease_end=lease_end,
        )
        s.add(listing)
        s.flush()
        s.add(Household(listing_id=listing.id, roommate_names=list(roommate_names),
                        **{k: household[k] for k in ("bedtime", "cleanliness", "guests", "noise", "smoking_ok", "pets_ok")}))
        _log(s, EventKind.LISTING_CREATED, actor_id=user.id, ref=listing, rent=int(rent),
             suggested_price=reference.suggested_price if reference else None)
        flags = rules.listing_red_flags(int(rent), listing_text, reference)
        if flags:
            listing.flag_reasons = [f.message for f in flags]
            listing.status = ListingStatus.FLAGGED.value
            s.add(listing)
            item = _open_staff_item(s, StaffItemKind.LISTING_FLAG, listing.id, listing.flag_reasons)
            _log(s, EventKind.LISTING_FLAGGED, actor_id=user.id, ref=listing, reasons=listing.flag_reasons,
                 staff_item_id=item.id)
            return Result(False, "Your listing is being reviewed by our team before it can go live.",
                          "We'll let you know when the review is done; you don't need to do anything.",
                          {"listing_id": listing.id, "status": listing.status, "flags": listing.flag_reasons})
        return _send_to_landlord(s, listing, user.id)


def _day(d: date) -> str:
    return f"{d:%b} {d.day}, {d.year}"


def _lease_problem(end_date: date, lease_end: date | None, lease_file_name: str | None) -> tuple[str, str] | None:
    """R-TRUST-05 (web/CLAUDE.md 3.2): (message, next step) when the lease doesn't back the sublet."""
    if not (lease_file_name or "").strip():
        return ("Attach your lease so your landlord can confirm you're the current tenant.",
                "Upload your lease, or use Fill demo values for the sample.")
    if lease_end is None:
        return "Add the date your lease ends.", "It's on your lease: your sublet must end by then."
    if end_date > lease_end:
        return (f"Your sublet can't run past your lease (ends {_day(lease_end)}).",
                "Shorten the sublet or update your lease date.")
    return None


def _landlord_for_user(s: Session, user_id: int) -> Landlord | None:
    return s.exec(select(Landlord).where(Landlord.user_id == user_id)).first()


def _pending(s: Session, approval_id: int, kind: ApproverKind) -> Approval | None:
    approval = s.get(Approval, approval_id)
    if approval is None or approval.approver_kind != kind.value:
        return None
    return approval


def landlord_decide_listing(approval_id: int, landlord_user_id: int, *, approve: bool,
                            reason: str | None = None) -> Result:
    """R-TRUST-01: a verified landlord approves (listing goes live) or rejects with a reason.
    R-TRUST-05: approving also confirms the sublessor is the unit's current tenant; "Not a current
    tenant of this unit" is one of the reasons to reject."""
    with db.session_scope(write=True) as s:
        approval = _pending(s, approval_id, ApproverKind.LANDLORD)
        listing = s.get(Listing, approval.listing_id) if approval and approval.listing_id else None
        landlord = _landlord_for_user(s, landlord_user_id)
        if approval is None or listing is None:
            return _refuse(s, "landlord_decide_listing", "That approval request doesn't exist.", "Refresh the queue.")
        if landlord is None or listing.landlord_id != landlord.id:
            return _refuse(s, "landlord_decide_listing", "This listing is managed by another landlord.",
                           "Switch to the listing's landlord.", actor_id=landlord_user_id)
        if approval.decision != ApprovalDecision.PENDING.value:
            return _refuse(s, "landlord_decide_listing", f"This request is already {approval.decision}.",
                           "Refresh the queue.", actor_id=landlord_user_id)
        if not landlord.account_verified:
            check = verification.check_landlord_account(landlord)
            return _refuse(s, "landlord_decide_listing", check.reason, check.next_step, actor_id=landlord_user_id)
        now = clock.now(s)
        if approve:
            approval.decision, approval.decided_at = ApprovalDecision.APPROVED.value, now
            listing.status = ListingStatus.LIVE.value
            listing.tenant_confirmed_at = now  # R-TRUST-05: approving confirms the current tenant
            s.add_all([approval, listing])
            _log(s, EventKind.LISTING_APPROVED, actor_id=landlord_user_id, ref=listing, approval_id=approval.id,
                 tenant_confirmed=True,
                 notify=[listing.sublessor_id], message=f"{landlord.company} approved your listing. It's live.")
            _alert_waitlist(s, listing, landlord_user_id)
            return Result(True, "Approved: the listing is live.", data={"listing_id": listing.id})
        if reason not in config.LANDLORD_REJECT_REASONS:
            return _refuse(s, "landlord_decide_listing", "Pick a reason for the rejection.",
                           "Choose one of the listed reasons.", actor_id=landlord_user_id)
        approval.decision, approval.decided_at, approval.reason = ApprovalDecision.REJECTED.value, now, reason
        listing.status = ListingStatus.REJECTED.value
        s.add_all([approval, listing])
        _log(s, EventKind.LISTING_REJECTED, actor_id=landlord_user_id, ref=listing, reason=reason,
             notify=[listing.sublessor_id], message=f"{landlord.company} rejected your listing: {reason}.")
        return Result(True, f"Rejected: {reason}.", data={"listing_id": listing.id})


def resend_listing_approval(listing_id: int, sublessor_id: int) -> Result:
    """R-TRUST-03: resend a listing whose approval timed out, or recheck a blocked one."""
    with db.session_scope(write=True) as s:
        listing = s.get(Listing, listing_id)
        if listing is None or listing.sublessor_id != sublessor_id:
            return _refuse(s, "resend_listing_approval", "That listing isn't yours.", "Pick your own listing.",
                           actor_id=sublessor_id)
        if listing.status not in (ListingStatus.LANDLORD_NO_RESPONSE.value, ListingStatus.BLOCKED.value):
            return _refuse(s, "resend_listing_approval", f"This listing is {listing.status.replace('_', ' ')}.",
                           "Only a listing with no landlord response, or a blocked one, can be resent.",
                           actor_id=sublessor_id)
        return _send_to_landlord(s, listing, sublessor_id)


def simulate_landlord(approval_id: int) -> Result:
    """Apply the landlord's `demo_response` to a pending request (section 10, step 5 decision 5):
    for tests and scenario presets; in the demo the landlord window clicks."""
    with db.session_scope(write=True) as s:
        approval = _pending(s, approval_id, ApproverKind.LANDLORD)
        if approval is None:
            return Result(False, "That approval request doesn't exist.", "Refresh the queue.")
        listing = s.get(Listing, approval.listing_id or s.get(Match, approval.match_id).listing_id)
        landlord = s.get(Landlord, listing.landlord_id)
        check = verification.landlord_decision(landlord)
        user_id = landlord.user_id
    if check.status == verification.CheckStatus.PENDING:
        return Result(False, check.reason, check.next_step, {"simulated": True})
    approve = check.passed
    reason = None if approve else config.LANDLORD_REJECT_REASONS[-1]
    if approval.listing_id is not None:
        return landlord_decide_listing(approval_id, user_id, approve=approve, reason=reason)
    return landlord_decide_match(approval_id, user_id, approve=approve, reason=reason)


# --- Landlord ownership (R-TRUST-04, web/CLAUDE.md 3.1) ----------------------------------------

OWNERSHIP_REVIEW_BUTTONS = ("An ownership review is decided with Approve or Reject.", "Use Approve or Reject.")
OWNERSHIP_ALREADY_VERIFIED = "Ownership already verified: you can approve listings and subletters."
_UPLOAD_NAME = re.compile(r"^[0-9a-f]{32}\.(?:" + "|".join(sorted(set(config.OWNERSHIP_CONTENT_TYPES.values()))) + r")$")


def uploads_dir() -> Path:
    """Where the API stores uploaded documents (never served back): `ROOMR_UPLOADS_DIR` if set
    (tests, e2e), else `web/api/uploads/`."""
    override = os.environ.get(config.UPLOADS_DIR_ENV)
    return Path(override) if override else config.UPLOADS_DIR


def is_upload_name(name: str) -> bool:
    """A stored upload's file name: `<uuid hex>.<ext>` (the API writes nothing else there)."""
    return bool(_UPLOAD_NAME.match(name))


def clear_uploads() -> int:
    """A scenario load deletes the uploaded documents (web/CLAUDE.md 3.1; seed.scenarios calls this
    on every load, the command-line reset included). Only files named like an upload are touched,
    so a misdirected folder can't be emptied. No event: it isn't demo state."""
    folder = uploads_dir()
    removed = 0
    if folder.is_dir():
        for path in folder.iterdir():
            if path.is_file() and is_upload_name(path.name):
                path.unlink(missing_ok=True)
                removed += 1
    return removed


def _verify_landlord(s: Session, landlord: Landlord, via: str, actor_id: int | None) -> int:
    """R-TRUST-04 passed (a matching document, or a staff approval): verify the account, then re-run
    the landlord check on its blocked listings (R-TRUST-01), which go to its approval queue.
    Returns how many listings moved."""
    landlord.account_verified, landlord.verified_via, landlord.verified_at = True, via, clock.now(s)
    s.add(landlord)
    _log(s, EventKind.LANDLORD_VERIFIED, actor_id=actor_id, ref=landlord, via=via, notify=[landlord.user_id],
         message=f"{landlord.company} is verified: you can approve listings and subletters.")
    blocked = list(s.exec(select(Listing).where(Listing.landlord_id == landlord.id,
                                                Listing.status == ListingStatus.BLOCKED.value).order_by(Listing.id)))
    for listing in blocked:
        _send_to_landlord(s, listing, actor_id)
        _log(s, EventKind.LISTING_UNBLOCKED, actor_id=actor_id, ref=listing, notify=[listing.sublessor_id],
             message=f"{landlord.company} verified its account: your listing went to them for approval.")
    return len(blocked)


def _moved_text(moved: int) -> str:
    if moved == 0:
        return ""
    return f" {moved} blocked listing{'' if moved == 1 else 's'} moved to your approval queue."


def submit_ownership_document(landlord_user_id: int, kind: str, owner_name: str, parcel_id: str,
                              file_name: str | None, stored_path: str | None = None, *,
                              content_type: str | None = None, size_bytes: int | None = None) -> Result:
    """R-TRUST-04: the simulated two-part ownership check (a document on file, and the owner name
    and parcel ID typed from it matching the property records). Nothing is parsed or sent online.

    A pass verifies the account and moves its blocked listings to `pending_landlord`; a parcel the
    records don't hold opens an `ownership_review` staff item (pending); a mismatch fails with both
    owner names. Every outcome is an `ownership_document` row and an `ownership_checked` event.
    `content_type` and `size_bytes` describe the uploaded file (the API sniffs the type); a file
    that breaks the upload rules is refused before anything is recorded."""
    with db.session_scope(write=True) as s:
        user = _user(s, landlord_user_id, Role.LANDLORD)
        landlord = _landlord_for_user(s, landlord_user_id) if user is not None else None
        if landlord is None:
            return _refuse(s, "submit_ownership_document", "Only a landlord account can verify ownership.",
                           "Pick a landlord under Acting as.", actor_id=landlord_user_id)
        if landlord.account_verified:
            return Result(True, OWNERSHIP_ALREADY_VERIFIED, data={"check": CheckOutcome.PASS.value, "simulated": True})
        if kind not in {k.value for k in OwnershipDocKind}:
            return _refuse(s, "submit_ownership_document", "Pick the document kind: deed or management agreement.",
                           "Choose one and submit again.", actor_id=user.id)
        if not verification.normalize_owner(owner_name) or not verification.normalize_parcel(parcel_id):
            return _refuse(s, "submit_ownership_document",
                           "Type the owner name and the parcel ID exactly as they appear on the document.",
                           "Fill in both fields and submit again.", actor_id=user.id)
        if (file_name or "").strip() and (content_type is not None or size_bytes is not None):
            problem = verification.ownership_file_problem(content_type, size_bytes)
            if problem is not None:
                return _refuse(s, "submit_ownership_document", problem.reason, problem.next_step, actor_id=user.id)
        waiting = s.exec(select(OwnershipDocument).where(OwnershipDocument.landlord_id == landlord.id,
                                                         OwnershipDocument.status == CheckOutcome.PENDING.value)).first()
        if waiting is not None:
            return _refuse(s, "submit_ownership_document", "Your last document is waiting for staff review.",
                           "Staff will review it within one business day.", actor_id=user.id)
        check = verification.check_landlord_ownership(kind, owner_name, parcel_id, file_name,
                                                      verification.property_records())
        document = OwnershipDocument(
            landlord_id=landlord.id, kind=kind, file_name=(file_name or "").strip() or None, stored_path=stored_path,
            owner_name=owner_name.strip(), parcel_id=verification.normalize_parcel(parcel_id),
            uploaded_at=clock.now(s), status=check.status.value, reason=check.reason, next_step=check.next_step)
        s.add(document)
        s.flush()
        _log(s, EventKind.OWNERSHIP_CHECKED, actor_id=user.id, ref=document, status=check.status.value,
             reason=check.reason, document_kind=kind, parcel_id=document.parcel_id)
        data = {"document_id": document.id, "check": check.status.value, "simulated": True,
                "caption": config.SIMULATED_OWNERSHIP_CAPTION}
        if check.passed:
            moved = _verify_landlord(s, landlord, kind, user.id)
            return Result(True, check.reason + _moved_text(moved), data={**data, "moved_listings": moved})
        if check.status == verification.CheckStatus.PENDING:
            data["staff_item_id"] = _open_staff_item(s, StaffItemKind.OWNERSHIP_REVIEW, document.id, [check.reason]).id
        return Result(False, check.reason, check.next_step, data)


def _ownership_review(s: Session, item_id: int, action: str,
                      staff_user_id: int | None) -> tuple[StaffItem, OwnershipDocument, Landlord] | Result:
    item = s.get(StaffItem, item_id)
    if item is None or item.status != StaffItemStatus.OPEN.value:
        return _refuse(s, action, "That review item is not open.", "Refresh the queue.", actor_id=staff_user_id)
    if item.kind != StaffItemKind.OWNERSHIP_REVIEW.value:
        return _refuse(s, action, "That item isn't an ownership review.", "Use Clear or Confirm fraud.",
                       actor_id=staff_user_id)
    document = s.get(OwnershipDocument, item.ref_id)
    landlord = s.get(Landlord, document.landlord_id) if document is not None else None
    if document is None or landlord is None:
        return _refuse(s, action, "That document no longer exists.", "Refresh the queue.", actor_id=staff_user_id)
    return item, document, landlord


def approve_ownership_review(item_id: int, staff_user_id: int | None = None) -> Result:
    """Staff matched the document to the owner's records by hand (R-TRUST-04): the account is
    verified the same way a passed check verifies it."""
    with db.session_scope(write=True) as s:
        found = _ownership_review(s, item_id, "approve_ownership_review", staff_user_id)
        if isinstance(found, Result):
            return found
        item, document, landlord = found
        item.status = StaffItemStatus.APPROVED.value
        document.status, document.next_step = CheckOutcome.PASS.value, ""
        document.reason = f"Ownership verified by staff review of parcel {document.parcel_id}."
        s.add_all([item, document])
        _log(s, EventKind.OWNERSHIP_REVIEWED, actor_id=staff_user_id, ref=item, decision="approved",
             document_id=document.id)
        if landlord.account_verified:
            return Result(True, "Approved. The account was already verified.")
        moved = _verify_landlord(s, landlord, document.kind, staff_user_id)
        return Result(True, f"Approved: {landlord.company} is verified." + _moved_text(moved),
                      data={"moved_listings": moved})


def reject_ownership_review(item_id: int, staff_user_id: int | None = None) -> Result:
    """Staff couldn't confirm the owner (R-TRUST-04): the document fails and the landlord is told
    what to upload instead (R-UX-01)."""
    with db.session_scope(write=True) as s:
        found = _ownership_review(s, item_id, "reject_ownership_review", staff_user_id)
        if isinstance(found, Result):
            return found
        item, document, landlord = found
        item.status = StaffItemStatus.REJECTED.value
        document.status = CheckOutcome.FAIL.value
        document.reason = f"Staff couldn't confirm that {document.owner_name} owns parcel {document.parcel_id}."
        document.next_step = "Upload a deed or management agreement for a parcel in city records, or contact support."
        s.add_all([item, document])
        _log(s, EventKind.OWNERSHIP_REVIEWED, actor_id=staff_user_id, ref=item, decision="rejected",
             document_id=document.id, notify=[landlord.user_id], message=document.reason)
        return Result(True, f"Rejected: {landlord.company} stays unverified.")


# --- Staff review (R-FLAG-01) -----------------------------------------------------------------


def _open_matches_on(s: Session, listing_id: int) -> list[Match]:
    return list(s.exec(select(Match).where(Match.listing_id == listing_id,
                                           Match.status.not_in([MatchStatus.CANCELLED.value, MatchStatus.COMPLETED.value]))))


def clear_staff_item(item_id: int, staff_user_id: int | None = None) -> Result:
    """Staff found nothing wrong. A cleared listing goes through the landlord check unless the
    landlord already approved it (step 5 decision 4); a cleared message loses its warning."""
    with db.session_scope(write=True) as s:
        item = s.get(StaffItem, item_id)
        if item is None or item.status != StaffItemStatus.OPEN.value:
            return _refuse(s, "clear_staff_item", "That review item is not open.", "Refresh the queue.",
                           actor_id=staff_user_id)
        if item.kind == StaffItemKind.OWNERSHIP_REVIEW.value:
            return _refuse(s, "clear_staff_item", *OWNERSHIP_REVIEW_BUTTONS, actor_id=staff_user_id)
        item.status = StaffItemStatus.CLEARED.value
        s.add(item)
        _log(s, EventKind.STAFF_ITEM_CLEARED, actor_id=staff_user_id, ref=item, item_kind=item.kind)
        if item.kind == StaffItemKind.LISTING_FLAG.value:
            listing = s.get(Listing, item.ref_id)
            if listing is not None and listing.status == ListingStatus.FLAGGED.value:
                sent = _send_to_landlord(s, listing, staff_user_id)
                return Result(True, f"Cleared. {sent.message}", data={"listing_id": listing.id, "status": listing.status})
        if item.kind == StaffItemKind.MESSAGE_FLAG.value:
            message = s.get(Message, item.ref_id)
            if message is not None:
                message.flagged = False
                s.add(message)
        return Result(True, "Cleared.")


def _remove_listing(s: Session, listing: Listing, staff_user_id: int | None) -> list[Match]:
    """Staff confirmed fraud on this listing: it is `removed` (never back in a deck); returns its
    open matches for the caller to cancel. Removing first means a cancelled hold can't put it back
    to `live`."""
    listing.status = ListingStatus.REMOVED.value
    s.add(listing)
    _log(s, EventKind.LISTING_REMOVED, actor_id=staff_user_id, ref=listing,
         notify=[listing.sublessor_id], message="Your listing was removed after a staff review.")
    return _open_matches_on(s, listing.id)


def confirm_fraud(item_id: int, staff_user_id: int | None = None) -> Result:
    """Staff confirmed fraud (R-FLAG-01): a flagged listing, or the listing of a flagged chat
    message its sublessor sent (Part 0 B), is removed and its open matches cancelled (`fraud`,
    held money returned); a flagged message from a subletter, or a like note, cancels its match."""
    with db.session_scope(write=True) as s:
        item = s.get(StaffItem, item_id)
        if item is None or item.status != StaffItemStatus.OPEN.value:
            return _refuse(s, "confirm_fraud", "That review item is not open.", "Refresh the queue.",
                           actor_id=staff_user_id)
        if item.kind == StaffItemKind.OWNERSHIP_REVIEW.value:
            return _refuse(s, "confirm_fraud", *OWNERSHIP_REVIEW_BUTTONS, actor_id=staff_user_id)
        item.status = StaffItemStatus.FRAUD_CONFIRMED.value
        s.add(item)
        _log(s, EventKind.FRAUD_CONFIRMED, actor_id=staff_user_id, ref=item, item_kind=item.kind)
        matches: list[Match] = []
        if item.kind == StaffItemKind.LISTING_FLAG.value:
            matches = _remove_listing(s, s.get(Listing, item.ref_id), staff_user_id)
        elif item.kind == StaffItemKind.MESSAGE_FLAG.value:
            message = s.get(Message, item.ref_id)
            match = s.get(Match, message.match_id) if message else None
            if match is not None and message.sender_id == match.sublessor_id:
                # The sublessor asked for off-platform payment: the listing itself is the scam.
                matches = _remove_listing(s, s.get(Listing, match.listing_id), staff_user_id)
            else:
                matches = [match] if match else []
        else:
            swipe = s.get(Swipe, item.ref_id)
            if swipe is not None:
                # Both people on the flagged swipe: a sublessor's note to one subletter must not
                # cancel the listing's matches with anyone else.
                pair = {swipe.from_user_id, swipe.to_user_id}
                matches = [m for m in _open_matches_on(s, swipe.listing_id)
                           if {m.subletter_id, m.sublessor_id} == pair]
        for match in matches:
            if match is not None and match.status not in (MatchStatus.CANCELLED.value, MatchStatus.COMPLETED.value):
                _cancel_match(s, match, CancelReason.FRAUD, staff_user_id)
        return Result(True, "Fraud confirmed.", data={"cancelled_matches": [m.id for m in matches if m]})


# --- Swipes and matches (R-MATCH-01) ----------------------------------------------------------

SWIPE_INELIGIBLE_TEXT = {
    "listing_not_live": ("This room isn't available right now.", "Keep swiping: your deck has other rooms."),
    "landlord_not_verified": ("This room's landlord account isn't verified.", "Keep swiping: your deck has other rooms."),
    "subletter_not_verified": ("Verify your school email before you swipe.", NOT_VERIFIED_STEP),
    "no_active_request": ("Tell us your dates, budget and work area first.", "Fill in your request."),
    "subletter_has_deal": ("You already have an active sublet.", "Finish or cancel it before looking for another."),
    "date_overlap_too_small": ("This room doesn't cover enough of the dates.", "Look for rooms that fit the dates."),
    "over_budget": ("This room is over the budget.", "Widen the budget or keep swiping."),
    "step_free_need_not_met": ("This room doesn't meet the step-free need.", "Keep swiping: your deck has other rooms."),
    "already_swiped": ("You already swiped on this one.", "Keep swiping."),
}


def _match_between(s: Session, listing_id: int, subletter_id: int) -> Match | None:
    return s.exec(select(Match).where(Match.listing_id == listing_id, Match.subletter_id == subletter_id,
                                      Match.status != MatchStatus.CANCELLED.value)).first()


def _record_swipe(s: Session, *, actor: User, listing: Listing, subletter: User, liked: bool, note: str | None,
                  pass_reason: str | None, target_detail: str | None, side: str) -> Result:
    if note is not None and not note.strip():
        note = None
    if note is not None and not liked:
        return _refuse(s, "swipe", "A note can only go with a like.", "Remove the note or like instead.", actor_id=actor.id)
    if note is not None and len(note) > config.LIKE_NOTE_MAX_CHARS:
        return _refuse(s, "swipe", f"Keep the note under {config.LIKE_NOTE_MAX_CHARS} characters.",
                       "Shorten the note.", actor_id=actor.id)
    if pass_reason is not None and (liked or pass_reason not in config.PASS_REASONS):
        return _refuse(s, "swipe", "Pick a pass reason from the list, or skip it.", "Choose a listed reason.",
                       actor_id=actor.id)
    e = matching.eligibility_for(subletter.id, listing.id, side, session=s)
    if not e.ok:
        message, step = SWIPE_INELIGIBLE_TEXT.get(e.failed[0], ("You can't swipe on this one.", "Keep swiping."))
        if side == matching.HOUSEHOLD and e.failed[0] == "subletter_not_verified":
            message, step = "This subletter isn't verified yet.", "Keep swiping."
        return _refuse(s, "swipe", message, step, actor_id=actor.id, failed=list(e.failed))
    score = matching.pair_score(subletter.id, listing.id, session=s)
    to_user = listing.sublessor_id if side == matching.SUBLETTER else subletter.id
    swipe = Swipe(from_user_id=actor.id, to_user_id=to_user, listing_id=listing.id, target_detail=target_detail,
                  note=note, liked=liked, pass_reason=pass_reason,
                  score_at_time=score.match if score else None,
                  content_score=score.p_a_content if score else None,
                  cf_score=score.p_cf if score else None, cf_weight=score.w if score else None,
                  model_mode=score.mode.value if score else None, synthetic=True, created_at=clock.now(s))
    s.add(swipe)
    s.flush()
    _log(s, EventKind.SWIPE_LIKED if liked else EventKind.SWIPE_PASSED, actor_id=actor.id, ref=swipe,
         side=side, listing_id=listing.id, subletter_id=subletter.id, pass_reason=pass_reason,
         score=score.match if score else None)
    data: dict[str, Any] = {"swipe_id": swipe.id, "matched": False}
    flag = rules.off_platform_flag(note)
    if flag is not None:  # R-FLAG-01: like notes asking for off-platform payment
        item = _open_staff_item(s, StaffItemKind.NOTE_FLAG, swipe.id, [flag.message])
        _log(s, EventKind.NOTE_FLAGGED, actor_id=actor.id, ref=swipe, reason=flag.message, staff_item_id=item.id)
        data["flagged"] = True
    if liked:
        other = s.exec(select(Swipe).where(
            Swipe.listing_id == listing.id,
            Swipe.from_user_id == (listing.sublessor_id if side == matching.SUBLETTER else subletter.id),
            Swipe.to_user_id == (subletter.id if side == matching.SUBLETTER else listing.sublessor_id),
        )).first()
        if other is not None and other.liked and _match_between(s, listing.id, subletter.id) is None:
            now = clock.now(s)
            match = Match(listing_id=listing.id, sublessor_id=listing.sublessor_id, subletter_id=subletter.id,
                          status=MatchStatus.MATCHED.value, created_at=now, updated_at=now)
            s.add(match)
            s.flush()
            _log(s, EventKind.MATCH_CREATED, actor_id=actor.id, ref=match, listing_id=listing.id,
                 subletter_id=subletter.id, notify=[listing.sublessor_id, subletter.id], message="It's a match! Chat is open.")
            data.update(matched=True, match_id=match.id)
            return Result(True, "It's a match!", data=data)
    # R-MATCH-01: a one-sided like says nothing about the other side.
    return Result(True, "Liked." if liked else "Passed.", data=data)


def swipe_listing(subletter_id: int, listing_id: int, *, liked: bool, note: str | None = None,
                  target_detail: str | None = None, pass_reason: str | None = None) -> Result:
    """A subletter likes or passes a room (section 11.4). A like by both sides makes a match."""
    with db.session_scope(write=True) as s:
        user = _user(s, subletter_id, Role.SUBLETTER)
        listing = s.get(Listing, listing_id)
        if user is None or listing is None:
            return _refuse(s, "swipe_listing", "That room or profile doesn't exist.", "Refresh your deck.")
        if not _verified(user):
            return _refuse(s, "swipe_listing", "Verify your school email before you swipe.", NOT_VERIFIED_STEP,
                           actor_id=user.id)
        if target_detail is not None and target_detail not in matching.fact_chips(listing):
            return _refuse(s, "swipe_listing", "That detail isn't on this room.", "Like the whole card instead.",
                           actor_id=user.id)
        return _record_swipe(s, actor=user, listing=listing, subletter=user, liked=liked, note=note,
                             pass_reason=pass_reason, target_detail=target_detail, side=matching.SUBLETTER)


def swipe_subletter(sublessor_id: int, listing_id: int, subletter_id: int, *, liked: bool,
                    note: str | None = None, pass_reason: str | None = None) -> Result:
    """The household (through the sublessor) likes or passes a subletter for one listing."""
    with db.session_scope(write=True) as s:
        user = _user(s, sublessor_id, Role.SUBLESSOR)
        listing = s.get(Listing, listing_id)
        subletter = _user(s, subletter_id, Role.SUBLETTER)
        if user is None or listing is None or subletter is None:
            return _refuse(s, "swipe_subletter", "That listing or profile doesn't exist.", "Refresh your deck.")
        if listing.sublessor_id != user.id:
            return _refuse(s, "swipe_subletter", "That listing isn't yours.", "Pick your own listing.", actor_id=user.id)
        if not _verified(user):
            return _refuse(s, "swipe_subletter", "Verify your school email before you swipe.", NOT_VERIFIED_STEP,
                           actor_id=user.id)
        return _record_swipe(s, actor=user, listing=listing, subletter=subletter, liked=liked, note=note,
                             pass_reason=pass_reason, target_detail=None, side=matching.HOUSEHOLD)


def _match_for(s: Session, match_id: int, user_id: int) -> Match | None:
    match = s.get(Match, match_id)
    if match is None or user_id not in (match.sublessor_id, match.subletter_id):
        return None
    return match


def send_message(match_id: int, sender_id: int, text: str) -> Result:
    """Chat after a match (R-MATCH-01). Off-platform payment requests are flagged, still shown with a
    warning to the recipient, and sent to staff (R-PAY-01, R-FLAG-01)."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, sender_id)
        if match is None:
            return _refuse(s, "send_message", "Chat opens only after a match.",
                           "Like each other first: a match opens the chat.", actor_id=sender_id)
        if match.status == MatchStatus.CANCELLED.value:
            return _refuse(s, "send_message", "This match was cancelled, so the chat is closed.",
                           "Keep swiping to find another match.", actor_id=sender_id)
        text = (text or "").strip()
        if not text or len(text) > config.MESSAGE_MAX_CHARS:
            return _refuse(s, "send_message", f"Write a message of 1 to {config.MESSAGE_MAX_CHARS} characters.",
                           "Edit the message.", actor_id=sender_id)
        flag = rules.off_platform_flag(text)
        message = Message(match_id=match.id, sender_id=sender_id, text=text, flagged=flag is not None,
                          flag_reason=flag.message if flag else None, created_at=clock.now(s))
        s.add(message)
        s.flush()
        recipient = match.subletter_id if sender_id == match.sublessor_id else match.sublessor_id
        _log(s, EventKind.MESSAGE_SENT, actor_id=sender_id, ref=message, match_id=match.id, notify=[recipient],
             message="New message.")
        if flag is not None:
            item = _open_staff_item(s, StaffItemKind.MESSAGE_FLAG, message.id, [flag.message])
            _log(s, EventKind.MESSAGE_FLAGGED, actor_id=sender_id, ref=message, reason=flag.message,
                 staff_item_id=item.id, notify=[recipient], message=config.OFF_PLATFORM_WARNING)
        return Result(True, "Sent.", data={"message_id": message.id, "flagged": flag is not None})


# --- The deal (R-ROOM-01, R-TRUST-03, R-HOLD-01, R-PAY-01) ------------------------------------

CANCEL_TEXT = {
    CancelReason.ROOMMATE_REJECTED: (
        "A roommate declined, so the match is cancelled. Your room stays live for others.",
        "The household declined this sublet. Keep swiping: your deck has other rooms."),
    CancelReason.LANDLORD_REJECTED: (
        "The landlord declined this subletter, so the match is cancelled. Your room stays live.",
        "The landlord declined this sublet. Keep swiping: your deck has other rooms."),
    CancelReason.LANDLORD_TIMEOUT: (
        f"The landlord didn't answer within {config.LANDLORD_TIMEOUT_HOURS} hours, so the match was cancelled. "
        "Your room is live again.",
        "The landlord didn't answer in time, so this deal was cancelled. This room is available again."),
    CancelReason.WITHDRAWN: ("The match was withdrawn.", "The match was withdrawn."),
    CancelReason.FRAUD: ("This match was closed after a staff review.", "This match was closed after a staff review."),
}


def _cancel_match(s: Session, match: Match, reason: CancelReason, actor_id: int | None,
                  at: datetime | None = None) -> None:
    held = match.status in ADVANCED_DEAL_STATUSES
    match.status, match.cancel_reason, match.updated_at = MatchStatus.CANCELLED.value, reason.value, at or clock.now(s)
    s.add(match)
    for approval in s.exec(select(Approval).where(Approval.match_id == match.id,
                                                  Approval.decision == ApprovalDecision.PENDING.value)):
        approval.decision, approval.decided_at, approval.reason = ApprovalDecision.EXPIRED.value, match.updated_at, "Match cancelled"
        s.add(approval)
    sublessor_text, subletter_text = CANCEL_TEXT[reason]
    _log(s, EventKind.MATCH_CANCELLED, actor_id=actor_id, ref=match, reason=reason.value, at=at,
         notify=[match.sublessor_id, match.subletter_id], message=sublessor_text,
         messages={str(match.sublessor_id): sublessor_text, str(match.subletter_id): subletter_text})
    # R-PAY-01: money still held for a cancelled deal goes back to the subletter (simulated).
    refunded = list(s.exec(select(Payment).where(Payment.match_id == match.id,
                                                 Payment.status == PaymentStatus.HELD.value)))
    for payment in refunded:
        payment.status = PaymentStatus.RETURNED_TO_SUBLETTER.value
        s.add(payment)
    if refunded:
        _log(s, EventKind.PAYMENTS_REFUNDED, actor_id=actor_id, ref=match, at=at,
             amount=sum(p.amount for p in refunded), kinds=sorted(p.kind for p in refunded),
             notify=[match.subletter_id],
             message="The deal was cancelled: the money held for it was returned to you (simulated).")
    listing = s.get(Listing, match.listing_id)
    if held and listing.status == ListingStatus.ON_HOLD.value:
        listing.status = ListingStatus.LIVE.value
        s.add(listing)
        _log(s, EventKind.LISTING_RELEASED, actor_id=actor_id, ref=listing, match_id=match.id, at=at)
        _alert_waitlist(s, listing, actor_id)


def _held_elsewhere(s: Session, match: Match) -> bool:
    """R-HOLD-01: the listing is on hold for a different deal."""
    listing = s.get(Listing, match.listing_id)
    if listing.status != ListingStatus.ON_HOLD.value:
        return False
    holder = s.exec(select(Match).where(Match.listing_id == listing.id,
                                        Match.status.in_(list(ADVANCED_DEAL_STATUSES)))).first()
    return holder is None or holder.id != match.id


def _subletter_other_deal(s: Session, match: Match) -> bool:
    """R-HOLD-01: the subletter has another deal at landlord approval or later."""
    return s.exec(select(Match).where(Match.subletter_id == match.subletter_id, Match.id != match.id,
                                      Match.status.in_(list(ADVANCED_DEAL_STATUSES - {MatchStatus.COMPLETED.value})))
                  ).first() is not None


ON_HOLD = ("This room is on hold for another subletter.",
           "It's reserved until that deal completes or is cancelled; we'll keep your match open.")
ACTIVE_SUBLET = ("You already have an active sublet.", "Finish or cancel it before signing another.")
SUBLETTER_BUSY = ("This subletter already has an active sublet.", "Pick another match.")
# The same refusal as the landlord reads it (F8, R-UX-01): the next step is the landlord's own.
SUBLETTER_BUSY_LANDLORD = (SUBLETTER_BUSY[0],
                           "Reject this request with a reason; their other sublet is already approved.")
ALREADY_PAID = "Already paid: the first month and deposit are held until move-in."  # Part 0 C: no next step


def _request_landlord(s: Session, match: Match, actor_id: int | None) -> None:
    listing = s.get(Listing, match.listing_id)
    landlord = s.get(Landlord, listing.landlord_id)
    approval = Approval(match_id=match.id, approver_kind=ApproverKind.LANDLORD.value,
                        approver_name=landlord.company, requested_at=clock.now(s))
    match.status, match.updated_at = MatchStatus.LANDLORD_PENDING.value, clock.now(s)
    s.add_all([approval, match])
    s.flush()
    _log(s, EventKind.LANDLORD_APPROVAL_REQUESTED, actor_id=actor_id, ref=match, approval_id=approval.id,
         notify=[landlord.user_id, match.sublessor_id, match.subletter_id],
         message="The landlord has been asked to approve the subletter.")


def propose_sublet(match_id: int, sublessor_id: int) -> Result:
    """The sublessor proposes the sublet; every remaining roommate must approve (R-ROOM-01)."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, sublessor_id)
        if match is None or match.sublessor_id != sublessor_id:
            return _refuse(s, "propose_sublet", "Only the sublessor of a match can propose.",
                           "Open one of your matches.", actor_id=sublessor_id)
        if match.status != MatchStatus.MATCHED.value:
            return _refuse(s, "propose_sublet", f"This match is already {match.status.replace('_', ' ')}.",
                           "Follow the status card for the next step.", actor_id=sublessor_id)
        listing = s.get(Listing, match.listing_id)
        if listing.status == ListingStatus.ON_HOLD.value:
            return _refuse(s, "propose_sublet", ON_HOLD[0], ON_HOLD[1], actor_id=sublessor_id, match_id=match.id)
        if listing.status != ListingStatus.LIVE.value:
            return _refuse(s, "propose_sublet", f"Your listing is {listing.status.replace('_', ' ')}.",
                           "Only a live listing can be proposed.", actor_id=sublessor_id)
        if _subletter_other_deal(s, match):
            return _refuse(s, "propose_sublet", SUBLETTER_BUSY[0], SUBLETTER_BUSY[1], actor_id=sublessor_id)
        household = s.get(Household, listing.id)
        now = clock.now(s)
        match.status, match.updated_at = MatchStatus.PROPOSED.value, now
        s.add(match)
        for name in household.roommate_names:
            s.add(Approval(match_id=match.id, approver_kind=ApproverKind.ROOMMATE.value, approver_name=name,
                           requested_at=now))
        s.flush()
        _log(s, EventKind.SUBLET_PROPOSED, actor_id=sublessor_id, ref=match, roommates=list(household.roommate_names),
             notify=[match.subletter_id], message="The sublessor proposed the sublet. The roommates are reviewing it.")
        if not household.roommate_names:
            match.status = MatchStatus.ROOMMATES_APPROVED.value
            _log(s, EventKind.ROOMMATES_APPROVED, actor_id=sublessor_id, ref=match)
            _request_landlord(s, match, sublessor_id)
        return Result(True, "Proposed. Waiting for the roommates.", data={"match_id": match.id})


def roommate_decide(approval_id: int, *, approve: bool, reason: str | None = None) -> Result:
    """One roommate's simulated answer (R-ROOM-01). Any rejection cancels the match; when all
    approve, the landlord is asked (R-TRUST-03)."""
    with db.session_scope(write=True) as s:
        approval = _pending(s, approval_id, ApproverKind.ROOMMATE)
        match = s.get(Match, approval.match_id) if approval else None
        if approval is None or match is None:
            return _refuse(s, "roommate_decide", "That roommate request doesn't exist.", "Refresh the page.")
        if approval.decision != ApprovalDecision.PENDING.value or match.status != MatchStatus.PROPOSED.value:
            return _refuse(s, "roommate_decide", "This request is no longer waiting for an answer.", "Refresh the page.")
        now = clock.now(s)
        approval.decided_at, approval.reason = now, reason
        if not approve:
            approval.decision = ApprovalDecision.REJECTED.value
            s.add(approval)
            _log(s, EventKind.ROOMMATE_REJECTED, ref=match, roommate=approval.approver_name, reason=reason)
            _cancel_match(s, match, CancelReason.ROOMMATE_REJECTED, None)
            return Result(True, f"{approval.approver_name} declined. The match is cancelled.",
                          data={"match_id": match.id, "status": match.status})
        approval.decision = ApprovalDecision.APPROVED.value
        s.add(approval)
        s.flush()
        _log(s, EventKind.ROOMMATE_APPROVED, ref=match, roommate=approval.approver_name)
        waiting = s.exec(select(Approval).where(Approval.match_id == match.id,
                                                Approval.approver_kind == ApproverKind.ROOMMATE.value,
                                                Approval.decision == ApprovalDecision.PENDING.value)).first()
        if waiting is None:
            match.status, match.updated_at = MatchStatus.ROOMMATES_APPROVED.value, now
            s.add(match)
            _log(s, EventKind.ROOMMATES_APPROVED, ref=match)
            _request_landlord(s, match, None)
        return Result(True, f"{approval.approver_name} approved.", data={"match_id": match.id, "status": match.status})


_STREETS = ("Wrenfield Lane", "Amberleigh Way", "Quillon Street", "Harrowgate Terrace", "Sorrel Court",
            "Larkmoor Road", "Fennimore Place", "Ashcombe Row", "Thistlewood Avenue", "Brierly Street")


def fictional_address(match_id: int, neighborhood: str, zip_code: str | None) -> str:
    """A made-up address for the signed agreement only (R-PRIV-01): invented street names, so it
    can't point at a real building."""
    from faker import Faker

    fake = Faker("en_US")
    fake.seed_instance(config.SEED + match_id)
    street = fake.random_element(_STREETS)
    tail = f", MA {zip_code}" if zip_code else ", MA"
    return f"{fake.random_int(10, 299)} {street}, Apt {fake.random_int(1, 9)}, {neighborhood}{tail} (fictional)"


def landlord_decide_match(approval_id: int, landlord_user_id: int, *, approve: bool,
                          reason: str | None = None) -> Result:
    """R-TRUST-03: the landlord approves the specific subletter (room goes on hold, agreement
    created) or rejects with a reason. R-HOLD-01 refuses a second active deal on either side."""
    with db.session_scope(write=True) as s:
        approval = _pending(s, approval_id, ApproverKind.LANDLORD)
        match = s.get(Match, approval.match_id) if approval and approval.match_id else None
        landlord = _landlord_for_user(s, landlord_user_id)
        if approval is None or match is None:
            return _refuse(s, "landlord_decide_match", "That approval request doesn't exist.", "Refresh the queue.")
        listing = s.get(Listing, match.listing_id)
        if landlord is None or listing.landlord_id != landlord.id:
            return _refuse(s, "landlord_decide_match", "This unit is managed by another landlord.",
                           "Switch to the unit's landlord.", actor_id=landlord_user_id)
        if approval.decision != ApprovalDecision.PENDING.value or match.status != MatchStatus.LANDLORD_PENDING.value:
            return _refuse(s, "landlord_decide_match", "This request is no longer waiting for you.", "Refresh the queue.",
                           actor_id=landlord_user_id)
        now = clock.now(s)
        if not approve:
            if reason not in config.LANDLORD_REJECT_REASONS:
                return _refuse(s, "landlord_decide_match", "Pick a reason for the rejection.",
                               "Choose one of the listed reasons.", actor_id=landlord_user_id)
            approval.decision, approval.decided_at, approval.reason = ApprovalDecision.REJECTED.value, now, reason
            s.add(approval)
            _log(s, EventKind.LANDLORD_REJECTED_SUBLETTER, actor_id=landlord_user_id, ref=match, reason=reason)
            _cancel_match(s, match, CancelReason.LANDLORD_REJECTED, landlord_user_id)
            return Result(True, f"Rejected: {reason}.", data={"match_id": match.id})
        if _held_elsewhere(s, match):
            return _refuse(s, "landlord_decide_match", ON_HOLD[0], ON_HOLD[1], actor_id=landlord_user_id)
        if listing.status != ListingStatus.LIVE.value:
            return _refuse(s, "landlord_decide_match", f"The listing is {listing.status.replace('_', ' ')}.",
                           "Only a live listing can be approved for a subletter.", actor_id=landlord_user_id)
        if _subletter_other_deal(s, match):
            return _refuse(s, "landlord_decide_match", *SUBLETTER_BUSY_LANDLORD, actor_id=landlord_user_id)
        request = s.exec(select(Request).where(Request.subletter_id == match.subletter_id, Request.active == True)  # noqa: E712
                         .order_by(Request.id.desc())).first()
        start = max(listing.start_date, request.start_date) if request else listing.start_date
        end = min(listing.end_date, request.end_date) if request else listing.end_date
        if request is not None:
            asked = (request.end_date - request.start_date).days + 1
            if end < start or ((end - start).days + 1) / asked < config.MIN_OVERLAP_FRAC:
                # The subletter changed their request after matching (section 11.1's overlap rule):
                # refuse before anything changes rather than sign for dates they no longer want.
                return _refuse(s, "landlord_decide_match",
                               "The subletter's current dates no longer fit this room.",
                               "Reject with a reason, or wait until the subletter updates their request.",
                               actor_id=landlord_user_id, match_id=match.id)
        approval.decision, approval.decided_at = ApprovalDecision.APPROVED.value, now
        match.status, match.updated_at = MatchStatus.LANDLORD_APPROVED.value, now
        listing.status = ListingStatus.ON_HOLD.value
        agreement = Agreement(match_id=match.id, rent=listing.rent, deposit=config.DEPOSIT_MONTHS * listing.rent,
                              fee=config.FEE_USD, start_date=start, end_date=end,
                              address=fictional_address(match.id, listing.neighborhood, listing.zip),
                              landlord_approval_id=approval.id)
        s.add_all([approval, match, listing, agreement])
        s.flush()
        _log(s, EventKind.LANDLORD_APPROVED_SUBLETTER, actor_id=landlord_user_id, ref=match,
             notify=[match.sublessor_id, match.subletter_id], message="The landlord approved the sublet. Time to sign.")
        _log(s, EventKind.LISTING_ON_HOLD, actor_id=landlord_user_id, ref=listing, match_id=match.id)
        _log(s, EventKind.AGREEMENT_CREATED, actor_id=landlord_user_id, ref=match, rent=agreement.rent,
             deposit=agreement.deposit, fee=agreement.fee)
        return Result(True, "Approved. The room is on hold and the agreement is ready to sign.",
                      data={"match_id": match.id})


def sign_agreement(match_id: int, user_id: int) -> Result:
    """Both sides sign after landlord approval. A subletter can't sign a second active sublet
    (R-HOLD-01)."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, user_id)
        agreement = s.get(Agreement, match_id) if match else None
        if match is None or agreement is None:
            return _refuse(s, "sign_agreement", "There is no agreement to sign yet.",
                           "The landlord approves the subletter first.", actor_id=user_id)
        if match.status != MatchStatus.LANDLORD_APPROVED.value:
            return _refuse(s, "sign_agreement", f"This deal is {match.status.replace('_', ' ')}.",
                           "Only an agreement waiting for signatures can be signed.", actor_id=user_id)
        is_subletter = user_id == match.subletter_id
        if is_subletter and _subletter_other_deal(s, match):  # landlord-approved or later, signed or not
            return _refuse(s, "sign_agreement", ACTIVE_SUBLET[0], ACTIVE_SUBLET[1], actor_id=user_id, match_id=match.id)
        now = clock.now(s)
        if is_subletter:
            agreement.signed_by_subletter_at = agreement.signed_by_subletter_at or now
        else:
            agreement.signed_by_sublessor_at = agreement.signed_by_sublessor_at or now
        s.add(agreement)
        s.flush()
        s.refresh(agreement)  # the write lock serializes signers; re-read the other side's signature
        _log(s, EventKind.AGREEMENT_SIGNED_BY, actor_id=user_id, ref=match, side="subletter" if is_subletter else "sublessor")
        if agreement.signed_by_subletter_at and agreement.signed_by_sublessor_at:
            match.status, match.updated_at = MatchStatus.SIGNED.value, now
            s.add(match)
            listing = s.get(Listing, match.listing_id)
            # The dashboard reads only events (R-LOG-01): the room and the day its sublessor moves
            # out (the listing's start date) travel with the signing.
            _log(s, EventKind.AGREEMENT_SIGNED, actor_id=user_id, ref=match, listing_id=listing.id,
                 listing_start=listing.start_date.isoformat(), notify=[match.sublessor_id, match.subletter_id], message="The agreement is signed.")
            return Result(True, "Signed by both. Next: pay the first month and deposit.", data={"match_id": match.id})
        return Result(True, "Signed. Waiting for the other side.", data={"match_id": match.id})


def pay(match_id: int, subletter_id: int) -> Result:
    """Simulated payment: first month + deposit are held on the platform (R-PAY-01)."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, subletter_id)
        if match is None or match.subletter_id != subletter_id:
            return _refuse(s, "pay", "Only the subletter of this deal pays.", "Open your own deal.", actor_id=subletter_id)
        if match.status == MatchStatus.PAID.value:
            return _refuse(s, "pay", ALREADY_PAID, "", actor_id=subletter_id, match_id=match.id)
        if match.status in (MatchStatus.MOVED_IN.value, MatchStatus.COMPLETED.value):
            return _refuse(s, "pay", "Already paid: the first month went to the sublessor at move-in.", "",
                           actor_id=subletter_id, match_id=match.id)
        if match.status != MatchStatus.SIGNED.value:
            return _refuse(s, "pay", "Payment opens after both sides sign.", "Sign the agreement first.",
                           actor_id=subletter_id)
        agreement = s.get(Agreement, match.id)
        s.add_all([Payment(match_id=match.id, kind=PaymentKind.FIRST_MONTH.value, amount=agreement.rent,
                           status=PaymentStatus.HELD.value),
                   Payment(match_id=match.id, kind=PaymentKind.DEPOSIT.value, amount=agreement.deposit,
                           status=PaymentStatus.HELD.value)])
        match.status, match.updated_at = MatchStatus.PAID.value, clock.now(s)
        s.add(match)
        _log(s, EventKind.PAYMENT_HELD, actor_id=subletter_id, ref=match, amount=agreement.rent + agreement.deposit,
             notify=[match.sublessor_id], message="The first month and deposit are held on the platform (simulated).")
        return Result(True, "Paid (simulated). The money is held until move-in.", data={"match_id": match.id})


def confirm_move_in(match_id: int, subletter_id: int) -> Result:
    """Move-in confirmed: the first month goes to the sublessor and the flat fee is charged."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, subletter_id)
        if match is None or match.subletter_id != subletter_id:
            return _refuse(s, "confirm_move_in", "Only the subletter confirms move-in.", "Open your own deal.",
                           actor_id=subletter_id)
        if match.status != MatchStatus.PAID.value:
            return _refuse(s, "confirm_move_in", "Move-in comes after payment.", "Pay the first month and deposit first.",
                           actor_id=subletter_id)
        first = s.exec(select(Payment).where(Payment.match_id == match.id, Payment.kind == PaymentKind.FIRST_MONTH.value)).one()
        first.status = PaymentStatus.RELEASED_TO_SUBLESSOR.value
        s.add_all([first, Payment(match_id=match.id, kind=PaymentKind.FEE.value, amount=config.FEE_USD,
                                  status=PaymentStatus.CHARGED.value)])
        listing = s.get(Listing, match.listing_id)
        listing.status = ListingStatus.FILLED.value
        match.status, match.updated_at = MatchStatus.MOVED_IN.value, clock.now(s)
        s.add_all([listing, match])
        _log(s, EventKind.MOVED_IN, actor_id=subletter_id, ref=match)
        _log(s, EventKind.PAYMENT_RELEASED, actor_id=subletter_id, ref=match, amount=first.amount,
             notify=[match.sublessor_id], message="Move-in confirmed: the first month was released to you (simulated).")
        _log(s, EventKind.FEE_CHARGED, ref=match, amount=config.FEE_USD)
        _log(s, EventKind.LISTING_FILLED, ref=listing, match_id=match.id)
        return Result(True, "Welcome home. The first month went to the sublessor.", data={"match_id": match.id})


def room_checked(match_id: int, sublessor_id: int) -> Result:
    """Move-out check passed: the deposit goes back to the subletter and the deal completes."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, sublessor_id)
        if match is None or match.sublessor_id != sublessor_id:
            return _refuse(s, "room_checked", "Only the sublessor checks the room.", "Open your own deal.",
                           actor_id=sublessor_id)
        if match.status != MatchStatus.MOVED_IN.value:
            return _refuse(s, "room_checked", "The room is checked at move-out, after move-in.",
                           "Wait for move-in to be confirmed.", actor_id=sublessor_id)
        deposit = s.exec(select(Payment).where(Payment.match_id == match.id, Payment.kind == PaymentKind.DEPOSIT.value)).one()
        deposit.status = PaymentStatus.RETURNED_TO_SUBLETTER.value
        match.status, match.updated_at = MatchStatus.COMPLETED.value, clock.now(s)
        s.add_all([deposit, match])
        _log(s, EventKind.ROOM_CHECKED, actor_id=sublessor_id, ref=match)
        _log(s, EventKind.DEPOSIT_RETURNED, actor_id=sublessor_id, ref=match, amount=deposit.amount,
             notify=[match.subletter_id], message="Your deposit was returned (simulated).")
        _log(s, EventKind.MATCH_COMPLETED, actor_id=sublessor_id, ref=match,
             notify=[match.sublessor_id, match.subletter_id], message="Did it work out? Tell us in one click.")
        return Result(True, "Room checked. The deposit went back to the subletter.", data={"match_id": match.id})


def record_outcome(match_id: int, user_id: int, *, worked_out: bool) -> Result:
    """The "Did it work out?" answer, once per side, after move-in."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, user_id)
        if match is None or match.status not in (MatchStatus.MOVED_IN.value, MatchStatus.COMPLETED.value):
            return _refuse(s, "record_outcome", "You can answer after move-in.", "Come back after move-in.",
                           actor_id=user_id)
        if s.exec(select(Outcome).where(Outcome.match_id == match.id, Outcome.answered_by == user_id)).first():
            return _refuse(s, "record_outcome", "You already answered.", "Thanks!", actor_id=user_id)
        outcome = Outcome(match_id=match.id, worked_out=worked_out, answered_by=user_id)
        s.add(outcome)
        s.flush()
        _log(s, EventKind.OUTCOME_RECORDED, actor_id=user_id, ref=outcome, match_id=match.id, worked_out=worked_out)
        return Result(True, "Thanks for telling us.", data={"outcome_id": outcome.id})


def withdraw(match_id: int, user_id: int) -> Result:
    """Either side cancels a deal before signing (`withdrawn`); a held room goes live again."""
    with db.session_scope(write=True) as s:
        match = _match_for(s, match_id, user_id)
        before_signing = {MatchStatus.MATCHED.value, MatchStatus.PROPOSED.value, MatchStatus.ROOMMATES_APPROVED.value,
                          MatchStatus.LANDLORD_PENDING.value, MatchStatus.LANDLORD_APPROVED.value}
        if match is None or match.status not in before_signing:
            return _refuse(s, "withdraw", "This deal can't be withdrawn now.",
                           "A deal can be withdrawn only before it is signed.", actor_id=user_id)
        _cancel_match(s, match, CancelReason.WITHDRAWN, user_id)
        return Result(True, "Withdrawn.", data={"match_id": match.id})


# --- Timeouts on the demo clock (R-TRUST-03) --------------------------------------------------


def _process_due(s: Session) -> dict[str, int]:
    now = clock.now(s)
    remind = timedelta(hours=config.LANDLORD_REMINDER_HOURS)
    expire = timedelta(hours=config.LANDLORD_TIMEOUT_HOURS)
    counts = {"reminded": 0, "expired": 0}
    pending = s.exec(select(Approval).where(Approval.approver_kind == ApproverKind.LANDLORD.value,
                                            Approval.decision == ApprovalDecision.PENDING.value)
                     .order_by(Approval.requested_at, Approval.id)).all()
    for approval in pending:
        listing = s.get(Listing, approval.listing_id) if approval.listing_id else None
        match = s.get(Match, approval.match_id) if approval.match_id else None
        unit = listing or s.get(Listing, match.listing_id)
        landlord = s.get(Landlord, unit.landlord_id)
        due_remind, due_expire = approval.requested_at + remind, approval.requested_at + expire
        if approval.reminded_at is None and now >= due_remind:
            approval.reminded_at = due_remind
            s.add(approval)
            _log(s, EventKind.LANDLORD_REMINDER_SENT, ref=approval, at=due_remind, notify=[landlord.user_id],
                 message="Reminder: a request is waiting for your approval.",
                 target="listing" if listing else "match")
            counts["reminded"] += 1
        if now >= due_expire:
            approval.decision, approval.decided_at = ApprovalDecision.EXPIRED.value, due_expire
            s.add(approval)
            counts["expired"] += 1
            if listing is not None:
                if listing.status == ListingStatus.PENDING_LANDLORD.value:
                    listing.status = ListingStatus.LANDLORD_NO_RESPONSE.value
                    s.add(listing)
                _log(s, EventKind.LISTING_APPROVAL_EXPIRED, ref=listing, at=due_expire, notify=[listing.sublessor_id],
                     message=f"{landlord.company} didn't answer within {config.LANDLORD_TIMEOUT_HOURS} hours. "
                             "You can resend the request.")
            elif match is not None and match.status == MatchStatus.LANDLORD_PENDING.value:
                _log(s, EventKind.LANDLORD_APPROVAL_EXPIRED, ref=match, at=due_expire)
                _cancel_match(s, match, CancelReason.LANDLORD_TIMEOUT, None, at=due_expire)
    return counts


def process_due() -> Result:
    """Send due reminders (48 h) and expire due requests (72 h), stamped at their due times.
    Idempotent: views can call it on every refresh."""
    with db.session_scope(write=True) as s:
        counts = _process_due(s)
        return Result(True, f"{counts['reminded']} reminders, {counts['expired']} expired.", data=counts)


def advance_clock(*, days: float = 0, hours: float = 0, actor_id: int | None = None) -> Result:
    """Demo Control: move the clock forward, then run the reminders and timeouts that fell due."""
    with db.session_scope(write=True) as s:
        if days <= 0 and hours <= 0:
            return _refuse(s, "advance_clock", "The demo clock only moves forward.", "Pick a positive amount.",
                           actor_id=actor_id)
        when = clock.advance(days=days, hours=hours, session=s, actor_id=actor_id)
        counts = _process_due(s)
        return Result(True, _clock_text(when, counts), data={"now": when, **counts})


def set_clock(when: datetime, *, actor_id: int | None = None) -> Result:
    """Demo Control: jump to a moment (move-in day, move-out day), then run what fell due."""
    with db.session_scope(write=True) as s:
        if when < clock.now(s):
            return _refuse(s, "set_clock", "The demo clock only moves forward.", "Load a scenario to start over.",
                           actor_id=actor_id)
        clock.set_now(when, session=s, actor_id=actor_id)
        counts = _process_due(s)
        return Result(True, _clock_text(when, counts), data={"now": when, **counts})


def _clock_text(when: datetime, counts: Mapping[str, int]) -> str:
    """ "Clock: Fri Dec 11, 2026 09:00. Fell due: 1 reminder sent, 1 request expired." """
    due = [f"{n} {word}{'' if n == 1 else 's'} {verb}" for n, word, verb in
           ((counts.get("reminded", 0), "reminder", "sent"), (counts.get("expired", 0), "request", "expired")) if n]
    return f"Clock: {when:%a %b %d, %Y %H:%M}." + (f" Fell due: {', '.join(due)}." if due else "")


JUMPS = {"move_in": ("move-in", "start_date"), "move_out": ("move-out", "end_date")}
OPEN_DEAL_STATUSES = ADVANCED_DEAL_STATUSES - {MatchStatus.COMPLETED.value}  # deals with an agreement
MOVE_OUT_BEFORE_MOVE_IN = ("Move-in isn't confirmed for this deal yet.",
                           "Jump to move-in, then confirm move-in in the subletter window, then jump to move-out.")


def jump_clock(match_id: int, to: str, *, actor_id: int | None = None) -> Result:
    """Demo Control (section 14.5): jump to a deal's move-in day (agreement start) or move-out day
    (agreement end), at CLOCK_JUMP_TIME, then run the reminders and timeouts that fell due. The
    admin window picks the deal: with several, the most recently updated one is the default.
    Move-out needs move-in confirmed for that deal first (step 8 follow-up C)."""
    with db.session_scope(write=True) as s:
        if to not in JUMPS:
            return _refuse(s, "jump_clock", "Unknown jump.", "Use Jump to move-in or Jump to move-out.",
                           actor_id=actor_id)
        label, field_name = JUMPS[to]
        match = s.get(Match, match_id)
        agreement = s.get(Agreement, match_id) if match is not None else None
        if agreement is None:
            return _refuse(s, "jump_clock", "That deal has no agreement yet.",
                           "Jump once a landlord has approved a subletter.", actor_id=actor_id)
        if match.status not in OPEN_DEAL_STATUSES:
            return _refuse(s, "jump_clock", f"That deal is {match.status.replace('_', ' ')}.",
                           "Pick an open deal.", actor_id=actor_id)
        if to == "move_out" and match.status != MatchStatus.MOVED_IN.value:  # step 8 follow-up C
            return _refuse(s, "jump_clock", MOVE_OUT_BEFORE_MOVE_IN[0], MOVE_OUT_BEFORE_MOVE_IN[1],
                           actor_id=actor_id)
        when = datetime.combine(getattr(agreement, field_name), config.CLOCK_JUMP_TIME)
        if when <= clock.now(s):
            return _refuse(s, "jump_clock", f"The demo clock is already past {label} ({when:%b %d, %Y %H:%M}).",
                           "Pick another deal, or load a scenario to start over.", actor_id=actor_id)
        clock.set_now(when, session=s, actor_id=actor_id)
        counts = _process_due(s)
        _log(s, EventKind.CLOCK_JUMPED, actor_id=actor_id, ref=match, to=to, now=when.isoformat())
        return Result(True, f"Jumped to {label}. " + _clock_text(when, counts), data={"now": when, **counts})


# --- App start and Demo Control settings ------------------------------------------------------

OLD_SCHEMA = ("This database was built by an older version of the app.",
              "Rebuild it: python -m seed.reset --scenario LIVE")


def ensure_database() -> Result:
    """App start (section 14.1): create a missing database with its default settings. A file built
    by an older models.py is left alone (a reset would erase the demo state) and reported, so the
    window can say how to rebuild it (R-UX-01). No event: nothing in the demo changes."""
    db.init_db()
    if not db.schema_is_current():
        return Result(False, OLD_SCHEMA[0], OLD_SCHEMA[1])
    return Result(True, "Database ready.")



def set_model_mode(mode: ModelMode | str, actor_id: int | None = None) -> Result:
    """Ranking mode switch (R-ML-01). The deck shows the mode that actually ranks it."""
    with db.session_scope(write=True) as s:
        try:
            mode = ModelMode(mode)
        except ValueError:
            return _refuse(s, "set_model_mode", "Unknown ranking mode.", "Pick hybrid, content or rules.", actor_id=actor_id)
        db.set_setting(s, SettingKey.MODEL_MODE, mode.value)
        _log(s, EventKind.MODEL_MODE_SET, actor_id=actor_id, mode=mode.value)
        return Result(True, matching.mode_label(mode))


def set_force_fail(on: bool, actor_id: int | None = None) -> Result:
    """Demo Control: force the school-email check to fail (section 10)."""
    with db.session_scope(write=True) as s:
        db.set_setting(s, SettingKey.FORCE_FAIL_STUDENT_CHECK, "true" if on else "false")
        _log(s, EventKind.FORCE_FAIL_SET, actor_id=actor_id, on=bool(on))
        return Result(True, "Student check will fail." if on else "Student check back to normal.")


def save_contrast_pair(subletter_id: int, actor_id: int | None = None) -> Result:
    """Section 11.6: pick A and B for the audience profile, save them, and point the sublessor and
    landlord windows at A's people."""
    with db.session_scope(write=True) as s:
        pair = matching.pick_contrast_pair(subletter_id, session=s)
        if pair is None:
            return _refuse(s, "save_contrast_pair", "Not enough eligible rooms for this profile to compare.",
                           "Check the profile's verification and request.", actor_id=actor_id)
        db.set_setting(s, SettingKey.CONTRAST_A_LISTING, str(pair.a_listing_id))
        db.set_setting(s, SettingKey.CONTRAST_B_LISTING, str(pair.b_listing_id))
        db.set_setting(s, suggested_persona_key(Role.SUBLESSOR), str(pair.a_sublessor_id))
        if pair.a_landlord_user_id is not None:
            db.set_setting(s, suggested_persona_key(Role.LANDLORD), str(pair.a_landlord_user_id))
        _log(s, EventKind.CONTRAST_PAIR_PICKED, actor_id=actor_id, subletter_id=subletter_id,
             a_listing_id=pair.a_listing_id, b_listing_id=pair.b_listing_id, a_score=pair.a_score,
             b_score=pair.b_score, warning=pair.warning, summary=pair.summary, b_rank=pair.b_rank, b_of=pair.b_of)
        return Result(True, pair.summary, pair.warning or "", {"pair": pair})


def remember_top_pick(kind: str, owner_id: int, target_id: int) -> Result:
    """Keep today's top pick fixed for the rest of the demo day (step 5 decision 7)."""
    if kind not in ("subletter", "listing"):
        return Result(False, "Unknown top-pick owner.", "Use 'subletter' or 'listing'.")
    with db.session_scope(write=True) as s:
        key = config.TOP_PICK_SETTING.format(kind=kind, id=owner_id)
        today = clock.now(s).date().isoformat()
        raw = db.get_setting(s, key) or ""
        if raw.startswith(today + ":"):
            return Result(True, "Already set for today.", data={"target_id": int(raw.partition(":")[2])})
        db.set_setting(s, key, f"{today}:{target_id}")
        _log(s, EventKind.TOP_PICK_CHOSEN, owner_kind=kind, owner_id=owner_id, target_id=target_id, day=today)
        return Result(True, "Top pick set.", data={"target_id": target_id})


def record_scenario(name: str, suggestions: Mapping[Role | str, str]) -> Result:
    """A preset finished loading (section 15.4): save its name and the windows' suggested personas
    (a user id, `signup:<persona>` or `new_audience`; step 6 decision 3)."""
    with db.session_scope(write=True) as s:
        db.set_setting(s, SettingKey.SCENARIO, name)
        suggested = {Role(role).value: str(value) for role, value in suggestions.items()}
        for role, value in suggested.items():
            db.set_setting(s, suggested_persona_key(role), value)
        _log(s, EventKind.SCENARIO_LOADED, scenario=name, suggested=suggested)
        return Result(True, f"Loaded {name}.", data={"scenario": name, "suggested": suggested})


def add_demo_listing(actor_id: int | None = None) -> Result:
    """Demo Control's Add listing helper (section 14.5, F10): Elena signs up and lists her West
    Medford room, and Harbor Gate approves it, each step through this module, so the room goes
    live and every waitlisted subletter it fits gets an alert (step 9 decision 1).

    seed.scenarios is imported here for the same reason as in load_scenario."""
    from seed import scenarios

    try:
        listing_id = scenarios.add_listing()
    except scenarios.ScenarioError as error:
        with db.session_scope(write=True) as s:
            return _refuse(s, "add_demo_listing", str(error), ADD_LISTING_NEXT_STEP, actor_id=actor_id)
    with db.session_scope() as s:
        listing = s.get(Listing, listing_id)
        alerts = len(events.list_events(s, kind=EventKind.WAITLIST_ALERT, ref_table="listing", ref_id=listing_id))
    who = "1 waitlisted subletter" if alerts == 1 else f"{alerts} waitlisted subletters"
    return Result(True, f"Added Elena's {listing.neighborhood} room (${listing.rent:,}). Harbor Gate approved it, "
                        f"so it is live. Alerted {who}.", data={"listing_id": listing_id, "alerts": alerts})


ADD_LISTING_NEXT_STEP = "Load a scenario to start over (F10_NO_MATCHES shows the waitlist alert)."


SCENARIO_LOADING = ("A scenario is loading right now.", "Wait a few seconds, then try again.")
_LOAD_LOCK = threading.Lock()  # one load at a time in this process (two windows share the database)


def scenario_loading() -> bool:
    """True while a scenario load runs in this process (the React API refuses other writes)."""
    return _LOAD_LOCK.locked()


def load_scenario(name: str, actor_id: int | None = None) -> Result:
    """Demo Control's scenario loader (section 14.5): erase the database and build preset `name`
    (section 15.4). The admin window asks for confirmation first. Open windows follow the new
    suggested personas through their top bar (section 14.1).

    One load at a time: a second load while one runs (a double click, two admin windows) is
    refused, because two loads interleaving would merge two populations into one database. That
    refusal logs nothing: the database is being rebuilt under it (R-UX-01 still applies).

    seed.scenarios is imported here, not at the top, because the presets are built through this
    module; views may not import seed.scenarios themselves (section 19, tests/test_views.py)."""
    if not _LOAD_LOCK.acquire(blocking=False):
        return Result(False, *SCENARIO_LOADING)
    try:
        return _load_scenario(name, actor_id)
    finally:
        _LOAD_LOCK.release()


def _load_scenario(name: str, actor_id: int | None) -> Result:
    from seed import scenarios
    from seed.population import PopulationError

    if name not in scenarios.PRESETS:
        with db.session_scope(write=True) as s:
            return _refuse(s, "load_scenario", f"Unknown scenario {name!r}.", "Pick one from the list.",
                           actor_id=actor_id)
    try:
        report = scenarios.load_scenario(name)
    except (scenarios.ScenarioError, PopulationError) as error:
        with db.session_scope(write=True) as s:  # the old ids are gone: logged without an actor
            return _refuse(s, "load_scenario", f"Could not load {name}: {error}",
                           "Regenerate the data (python -m ml.generate_training_data), then load again.")
    return Result(True, f"Loaded {name} in {report.seconds:.2f} s.",
                  "Open windows switch to the new personas within about 2 seconds.",
                  {"scenario": name, "seconds": report.seconds, "suggested": report.suggested})
