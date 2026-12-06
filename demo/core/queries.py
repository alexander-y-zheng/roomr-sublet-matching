"""Read-only questions the views ask (step 7, CLAUDE.md section 19: views only read state and call
core/services.py). Nothing here writes: every function opens a read session, returns plain frozen
dataclasses, and leaves the database as it found it (tests/test_views.py checks this at run time).

Privacy (R-PRIV-01, R-DATA-01): what a view can show about another person is first name, school,
dates, answers, note and badges. No function returns another person's email; an agreement's
fictional address is returned only once both sides have signed. The database holds no scraped
text at all (no address, URL, title, description or post ID), so nothing here can leak it.
"""

import csv
import json
import statistics
from dataclasses import dataclass
from typing import Any
from datetime import date, datetime, timedelta
from functools import lru_cache

from sqlmodel import Session, func, select

from core import clock, commute, config, db, events, matching, pricing, trust, verification
from core.eligibility import ADVANCED_DEAL_STATUSES
from core.events import EventKind
from core.models import (
    Agreement,
    Event,
    Approval,
    ApprovalDecision,
    ApproverKind,
    Household,
    Landlord,
    Listing,
    ListingStatus,
    Match,
    MatchStatus,
    Message,
    Outcome,
    OwnershipDocument,
    Payment,
    ProfileAnswer,
    Request,
    Role,
    SettingKey,
    StaffItem,
    Swipe,
    User,
    VerificationStatus,
    suggested_persona_key,
)
from core.snapshot import SnapshotError
from core.trust import TrustChain

# Persona option values in the "Acting as" dropdown (section 14.1, step 6 decision 3).
USER_PREFIX = "user:"


def user_option(user_id: int) -> str:
    return f"{USER_PREFIX}{user_id}"


def option_for_suggestion(value: str | None) -> str | None:
    """A suggested-persona setting (a user id, `signup:<persona>` or `new_audience`) as a
    dropdown option."""
    if not value:
        return None
    if value.isdigit():
        return user_option(int(value))
    return value


# --- Top bar and shared settings (section 14.1) -----------------------------------------------


@dataclass(frozen=True)
class TopBar:
    scenario: str | None
    now: datetime
    mode_label: str  # "Ranked by: hybrid model" (the mode that actually ranks, R-ML-01)
    generation: str | None  # reset_generation: changes on every scenario load
    suggestions: dict[str, str | None]  # role -> suggested persona option
    contrast: tuple[int, int] | None  # (A listing id, B listing id)
    audience_user_id: int | None
    contrast_pick: int | None  # id of the latest contrast_pair_picked event: each pick moves windows to A


def top_bar() -> TopBar:
    with db.session_scope() as s:
        models = matching.get_models()
        mode = matching.effective_mode(matching.requested_mode(s), models)
        a = db.get_setting(s, SettingKey.CONTRAST_A_LISTING)
        b = db.get_setting(s, SettingKey.CONTRAST_B_LISTING)
        audience = db.get_setting(s, SettingKey.AUDIENCE_USER_ID)
        return TopBar(
            scenario=db.get_setting(s, SettingKey.SCENARIO),
            now=clock.now(s),
            mode_label=matching.mode_label(mode),
            generation=db.get_setting(s, SettingKey.RESET_GENERATION),
            suggestions={r.value: option_for_suggestion(db.get_setting(s, suggested_persona_key(r))) for r in Role
                         if r != Role.STAFF},
            contrast=(int(a), int(b)) if a and b else None,
            audience_user_id=int(audience) if audience else None,
            contrast_pick=s.exec(select(func.max(Event.id)).where(Event.kind == EventKind.CONTRAST_PAIR_PICKED.value)).one(),
        )


def change_signature() -> tuple[str | None, str | None, int | None]:
    """What every window checks every 2 s to know whether to redraw (section 14.1): the reset
    generation (a scenario load), the scenario name (recorded last by a load) and the newest
    event id. Every state change writes an event (R-LOG-01), so a new event is the one signal any
    change in another window gives. One indexed lookup: cheap enough to run in every window."""
    with db.session_scope() as s:
        return (db.get_setting(s, SettingKey.RESET_GENERATION), db.get_setting(s, SettingKey.SCENARIO),
                s.exec(select(func.max(Event.id))).one())


# --- Personas (section 14.1) ------------------------------------------------------------------


@dataclass(frozen=True)
class PersonaOption:
    value: str  # "user:<id>", "signup:<persona>" or "new_audience"
    label: str
    group: str  # "new", "cast", "audience", "other", "background"


GROUP_ORDER = {"new": 0, "cast": 1, "audience": 2, "other": 3, "background": 4}


def _group(user: User) -> str:
    if user.is_audience:
        return "audience"
    key = user.persona_key or ""
    if key.startswith(config.GENERATED_PERSONA_PREFIX):
        return "background"
    return "cast" if key else "other"


def personas(role: Role | str, signups: dict[str, str] | None = None) -> list[PersonaOption]:
    """The users of this role a driver can act as: the named cast first, then audience profiles,
    then anyone else. Background users (generated, `gen:<id>`) are left out, about 280 of them,
    except the ones the demo points at: this role's suggested persona and the contrast pair's
    sublessors (A and B are often background sublessors). `signups` (persona key -> first name)
    adds a "Sign up" entry for each cast member not yet in the database; the subletter role also
    gets "New audience profile"."""
    role = Role(role)
    with db.session_scope() as s:
        keep: set[int] = set()
        suggested = db.get_setting(s, suggested_persona_key(role)) if role != Role.STAFF else None
        if suggested and suggested.isdigit():
            keep.add(int(suggested))
        for key in (SettingKey.CONTRAST_A_LISTING, SettingKey.CONTRAST_B_LISTING):
            raw = db.get_setting(s, key)
            listing = s.get(Listing, int(raw)) if raw else None
            if listing is not None:
                keep.add(listing.sublessor_id)
        users = [u for u in s.exec(select(User).where(User.role == role.value).order_by(User.id))
                 if _group(u) != "background" or u.id in keep]
        hoods: dict[int, list[str]] = {}
        if role == Role.SUBLESSOR:
            for sid, hood in s.exec(select(Listing.sublessor_id, Listing.neighborhood).order_by(Listing.id)):
                hoods.setdefault(sid, []).append(hood)
        companies = {l.user_id: l.company for l in s.exec(select(Landlord))}
    options: list[PersonaOption] = []
    if role == Role.SUBLETTER:
        options.append(PersonaOption(config.SUGGEST_NEW_AUDIENCE, "＋ New audience profile", "new"))
    present = {u.persona_key for u in users}
    for key, name in (signups or {}).items():
        if key not in present:
            options.append(PersonaOption(f"{config.SUGGEST_SIGNUP_PREFIX}{key}", f"＋ Sign up: {name}", "new"))
    for u in users:
        group = _group(u)
        if role == Role.SUBLESSOR:
            detail = " · ".join(dict.fromkeys(hoods.get(u.id, []))) or "no listing yet"
        elif role == Role.LANDLORD:
            detail = companies.get(u.id, "landlord")
        elif role == Role.SUBLETTER:
            detail = "audience profile" if u.is_audience else (u.school or "no school yet")
        else:
            detail = "staff"
        tail = " (background)" if group == "background" else ""
        options.append(PersonaOption(user_option(u.id), f"{u.display_name} · {detail}{tail}", group))
    return sorted(options, key=lambda o: GROUP_ORDER[o.group])  # stable: id order inside a group


# --- People -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class UserView:
    """The acting persona itself (its own email may be shown to itself, never to others)."""

    id: int
    role: str
    name: str
    email: str
    school: str | None
    status: str
    tries_left: int
    is_audience: bool
    persona_key: str | None

    @property
    def verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED.value

    @property
    def locked(self) -> bool:
        return self.status == VerificationStatus.LOCKED.value


def user(user_id: int | None) -> UserView | None:
    if user_id is None:
        return None
    with db.session_scope() as s:
        u = s.get(User, user_id)
        if u is None:
            return None
        return UserView(u.id, u.role, u.display_name, u.email, u.school, u.verification_status,
                        max(0, config.MAX_VERIFY_TRIES - u.verify_tries), u.is_audience, u.persona_key)


def user_by_persona(persona_key: str) -> int | None:
    with db.session_scope() as s:
        return s.exec(select(User.id).where(User.persona_key == persona_key)).first()


@dataclass(frozen=True)
class RequestView:
    start_date: date
    end_date: date
    budget: int
    work_area: str
    work_area_name: str
    needs_furnished: str
    wants_private_bath: bool
    needs_step_free: bool
    waitlisted: bool
    answers: dict[str, str]


def request_for(subletter_id: int) -> RequestView | None:
    """The subletter's current request and answers (None without an active request)."""
    with db.session_scope() as s:
        r = s.exec(select(Request).where(Request.subletter_id == subletter_id, Request.active == True)  # noqa: E712
                   .order_by(Request.id.desc())).first()
        answers = {a.question: a.answer for a in s.exec(select(ProfileAnswer).where(ProfileAnswer.user_id == subletter_id))}
        if r is None:
            return None
        return RequestView(r.start_date, r.end_date, r.budget, r.work_area, work_area_names().get(r.work_area, r.work_area),
                           r.needs_furnished, r.wants_private_bath, r.needs_step_free, r.waitlisted, answers)


def answers_of(user_id: int) -> dict[str, str]:
    with db.session_scope() as s:
        return {a.question: a.answer for a in s.exec(select(ProfileAnswer).where(ProfileAnswer.user_id == user_id))}


def work_area_names() -> dict[str, str]:
    """Work-area key -> display name, in the order of assets/work_areas.csv."""
    return {k: p.name for k, p in commute.work_areas().items()}


# --- Listings (section 14.2) ------------------------------------------------------------------

LISTING_STATUS_TEXT = {  # (headline, next step) for the sublessor's status card (R-UX-01)
    ListingStatus.DRAFT.value: ("Draft.", "Submit the listing."),
    ListingStatus.LIVE.value: ("Live: subletters can see your room.", ""),
    ListingStatus.ON_HOLD.value: ("On hold for your approved subletter.", "Sign the agreement in Matches."),
    ListingStatus.FILLED.value: ("Filled: your subletter has moved in.", "Check the room at move-out in Matches."),
    ListingStatus.FLAGGED.value: ("Your listing is being reviewed by our team before it can go live.",
                                  "We'll let you know when the review is done; you don't need to do anything."),
    ListingStatus.REMOVED.value: ("Removed after a staff review.", "This listing can't go live again."),
}


@dataclass(frozen=True)
class ListingView:
    id: int
    sublessor_id: int
    neighborhood: str
    rent: int
    start_date: date
    end_date: date
    dates_adjusted: bool
    status: str
    headline: str  # what the status card says (R-UX-01)
    next_step: str
    can_resend: bool
    landlord_company: str | None
    landlord_verified: bool
    badge: str
    facts: tuple[str, ...]
    description: str
    listing_text: str | None
    roommates: tuple[str, ...]
    household: dict[str, str]
    price_text: str | None
    is_live: bool
    lease_on_file: bool  # R-TRUST-05
    lease_end: date | None
    tenant_confirmed_at: datetime | None
    trust: TrustChain  # owner -> tenant -> student (web/CLAUDE.md 3.2)


def _latest_document(s: Session, landlord_id: int | None) -> OwnershipDocument | None:
    """A landlord's most recent ownership document (R-TRUST-04), if any."""
    if landlord_id is None:
        return None
    return s.exec(select(OwnershipDocument).where(OwnershipDocument.landlord_id == landlord_id)
                  .order_by(OwnershipDocument.id.desc())).first()


def _deal_status(s: Session, listing: Listing) -> tuple[str, str] | None:
    """A room in a deal (on hold or filled): the headline and next step follow the deal's own stage,
    so the card never asks for a step that is already done (R-UX-01; web S6 review round 3)."""
    # The deal that holds the room (R-HOLD-01: one per listing), not a newer match still waiting.
    match = s.exec(select(Match).where(Match.listing_id == listing.id, Match.status.in_(ADVANCED_DEAL_STATUSES))
                   .order_by(Match.id.desc())).first()
    if match is None:
        return None
    subletter = s.get(User, match.subletter_id)
    name = subletter.display_name if subletter else "your subletter"
    agreement = s.get(Agreement, match.id)
    stage = match.status
    if stage == MatchStatus.LANDLORD_APPROVED.value:
        if agreement is not None and agreement.signed_by_sublessor_at is not None:
            return (f"On hold for {name}. You signed the agreement.", f"Waiting for {name} to sign.")
        return (f"On hold for {name}, approved by your landlord.", "Sign the agreement in Matches.")
    if stage == MatchStatus.SIGNED.value:
        return (f"On hold for {name}. The agreement is signed.",
                f"Waiting for {name} to pay the first month and deposit (simulated).")
    if stage == MatchStatus.PAID.value:
        return (f"On hold for {name}. The first month and deposit are held on Roomr.",
                f"Waiting for {name} to confirm move-in.")
    if stage == MatchStatus.MOVED_IN.value:
        return (f"Filled: {name} has moved in.", "Check the room at move-out in Matches.")
    if stage == MatchStatus.COMPLETED.value:
        return (f"Sublet completed: the deposit went back to {name}.", "")
    return None


def _listing_status(listing: Listing, landlord: Landlord | None, approval: Approval | None,
                    deal: tuple[str, str] | None = None) -> tuple[str, str]:
    company = landlord.company if landlord else "your landlord"
    status = listing.status
    if deal is not None and status in (ListingStatus.ON_HOLD.value, ListingStatus.FILLED.value):
        return deal
    if status == ListingStatus.PENDING_LANDLORD.value:
        return (f"Waiting for {company} to approve your listing.",
                f"We remind them after {config.LANDLORD_REMINDER_HOURS} hours; it expires after "
                f"{config.LANDLORD_TIMEOUT_HOURS}.")
    if status == ListingStatus.REJECTED.value:
        reason = approval.reason if approval and approval.reason else "no reason given"
        return f"{company} rejected your listing: {reason}.", "Talk to your landlord, then list the room again."
    if status == ListingStatus.BLOCKED.value:
        return ("Can't go live: landlord account not verified.",
                verification.blocked_next_step(landlord.company if landlord else None))
    if status == ListingStatus.LANDLORD_NO_RESPONSE.value:
        return (f"{company} didn't answer within {config.LANDLORD_TIMEOUT_HOURS} hours.",
                "Press Resend to ask again.")
    return LISTING_STATUS_TEXT.get(status, (status.replace("_", " ").capitalize() + ".", ""))


def _listing_view(s: Session, l: Listing) -> ListingView:
    landlord = s.get(Landlord, l.landlord_id) if l.landlord_id else None
    approval = s.exec(select(Approval).where(Approval.listing_id == l.id).order_by(Approval.id.desc())).first()
    household = s.get(Household, l.id)
    deal = _deal_status(s, l) if l.status in (ListingStatus.ON_HOLD.value, ListingStatus.FILLED.value) else None
    headline, step = _listing_status(l, landlord, approval, deal)
    ref = l.price_reference or {}
    rejected = approval.reason if approval is not None and approval.decision == ApprovalDecision.REJECTED.value else None
    chain = trust.listing_chain(l, landlord, _latest_document(s, l.landlord_id), s.get(User, l.sublessor_id), rejected)
    return ListingView(
        id=l.id, sublessor_id=l.sublessor_id, neighborhood=l.neighborhood, rent=l.rent, start_date=l.start_date,
        end_date=l.end_date, dates_adjusted=l.dates_adjusted, status=l.status, headline=headline, next_step=step,
        can_resend=l.status in (ListingStatus.LANDLORD_NO_RESPONSE.value, ListingStatus.BLOCKED.value),
        landlord_company=landlord.company if landlord else None,
        landlord_verified=bool(landlord and landlord.account_verified),
        badge=matching.listing_badge(l), facts=matching.fact_chips(l), description=l.generated_description,
        listing_text=l.listing_text, roommates=tuple(household.roommate_names) if household else (),
        household=_household_text(household) if household else {}, price_text=ref.get("text"),
        is_live=l.status == ListingStatus.LIVE.value, lease_on_file=l.lease_on_file, lease_end=l.lease_end,
        tenant_confirmed_at=l.tenant_confirmed_at, trust=chain,
    )


def listings_of(sublessor_id: int) -> list[ListingView]:
    with db.session_scope() as s:
        rows = s.exec(select(Listing).where(Listing.sublessor_id == sublessor_id).order_by(Listing.id))
        return [_listing_view(s, l) for l in rows]


def listing_view(listing_id: int) -> ListingView | None:
    with db.session_scope() as s:
        l = s.get(Listing, listing_id)
        return _listing_view(s, l) if l is not None else None


def _household_text(h: Household) -> dict[str, str]:
    labels = config.ANSWER_LABELS
    return {
        "bedtime": labels["bedtime"][h.bedtime], "cleanliness": labels["cleanliness"][h.cleanliness],
        "guests": labels["guests"][h.guests], "noise": labels["noise"][h.noise],
        "smoking": "smoking OK" if h.smoking_ok else "no smoking", "pets": "pets OK" if h.pets_ok else "no pets",
    }


@dataclass(frozen=True)
class LandlordOption:
    landlord_id: int
    company: str
    verified: bool
    persona_key: str | None


def landlords() -> list[LandlordOption]:
    with db.session_scope() as s:
        return [LandlordOption(l.id, l.company, l.account_verified, u.persona_key)
                for l, u in s.exec(select(Landlord, User).join(User, User.id == Landlord.user_id).order_by(Landlord.id))]


@lru_cache(maxsize=1)
def _zip_centroids() -> dict[str, tuple[float, float]]:
    with open(config.ZCTA_CENTROIDS_CSV, newline="", encoding="utf-8") as f:
        return {row["zip"].zfill(5): (float(row["lat"]), float(row["lon"])) for row in csv.DictReader(f)}


def price_suggestion(room_type: str, neighborhood: str, zip_code: str | None) -> str | None:
    """The price reference the listing form shows as advice (R-PRICE-01), or None."""
    if not neighborhood or not zip_code:
        return None
    point = _zip_centroids().get(zip_code.strip().zfill(5))
    if point is None:
        return None
    try:
        ref = pricing.price_reference(room_type, neighborhood.strip(), zip_code.strip(), *point)
    except (SnapshotError, OSError):
        return None
    return ref.text if ref else None


# --- Matches, deals and chat (sections 7 and 14.2-14.3) ----------------------------------------

TIMELINE = (  # (label, the match statuses at or past this step, the event that dates it)
    ("Matched", MatchStatus.MATCHED, EventKind.MATCH_CREATED),
    ("Proposed", MatchStatus.PROPOSED, EventKind.SUBLET_PROPOSED),
    ("Roommates approved", MatchStatus.ROOMMATES_APPROVED, EventKind.ROOMMATES_APPROVED),
    ("Landlord approved", MatchStatus.LANDLORD_APPROVED, EventKind.LANDLORD_APPROVED_SUBLETTER),
    ("Signed", MatchStatus.SIGNED, EventKind.AGREEMENT_SIGNED),
    ("Paid (held)", MatchStatus.PAID, EventKind.PAYMENT_HELD),
    ("Moved in", MatchStatus.MOVED_IN, EventKind.MOVED_IN),
    ("Completed", MatchStatus.COMPLETED, EventKind.MATCH_COMPLETED),
)
STATUS_ORDER = [MatchStatus.MATCHED, MatchStatus.PROPOSED, MatchStatus.ROOMMATES_APPROVED,
                MatchStatus.LANDLORD_PENDING, MatchStatus.LANDLORD_APPROVED, MatchStatus.SIGNED,
                MatchStatus.PAID, MatchStatus.MOVED_IN, MatchStatus.COMPLETED]


@dataclass(frozen=True)
class Step:
    label: str
    state: str  # "done", "current", "todo"
    at: datetime | None


@dataclass(frozen=True)
class ApprovalView:
    id: int
    name: str
    decision: str
    reason: str | None


@dataclass(frozen=True)
class AgreementView:
    rent: int
    deposit: int
    fee: int
    start_date: date
    end_date: date
    signed_by_sublessor: bool
    signed_by_subletter: bool
    address: str | None  # only once both have signed (R-PRIV-01)

    @property
    def fully_signed(self) -> bool:
        return self.signed_by_sublessor and self.signed_by_subletter


@dataclass(frozen=True)
class MatchView:
    id: int
    status: str
    status_label: str
    cancel_reason: str | None
    cancel_text: str | None  # what this viewer was told when it was cancelled
    listing_id: int
    neighborhood: str
    rent: int
    my_side: str  # "sublessor" or "subletter"
    other_name: str
    other_school: str | None
    roommates: tuple[ApprovalView, ...]
    landlord: ApprovalView | None
    landlord_company: str | None
    agreement: AgreementView | None
    payments: tuple[tuple[str, int, str], ...]  # (kind, amount, status)
    outcome_answered: bool
    steps: tuple[Step, ...]
    created_at: datetime

    @property
    def open(self) -> bool:
        return self.status not in (MatchStatus.CANCELLED.value, MatchStatus.COMPLETED.value)


STATUS_LABELS = {
    MatchStatus.MATCHED.value: "Matched: chat is open",
    MatchStatus.PROPOSED.value: "Proposed: waiting for the roommates",
    MatchStatus.ROOMMATES_APPROVED.value: "Roommates approved",
    MatchStatus.LANDLORD_PENDING.value: "Waiting for the landlord",
    MatchStatus.LANDLORD_APPROVED.value: "Landlord approved: ready to sign",
    MatchStatus.SIGNED.value: "Signed: payment next",
    MatchStatus.PAID.value: "Paid: money held until move-in",
    MatchStatus.MOVED_IN.value: "Moved in",
    MatchStatus.COMPLETED.value: "Completed",
    MatchStatus.CANCELLED.value: "Cancelled",
}


def _steps(match: Match, times: dict[str, datetime]) -> tuple[Step, ...]:
    if match.status == MatchStatus.CANCELLED.value:
        reached = {label for label, _, kind in TIMELINE if kind.value in times}
        return tuple(Step(label, "done" if label in reached else "todo", times.get(kind.value))
                     for label, _, kind in TIMELINE)
    position = STATUS_ORDER.index(MatchStatus(match.status))
    out = []
    for label, status, kind in TIMELINE:
        idx = STATUS_ORDER.index(status)
        if idx <= position:
            state = "done"
        elif idx == position + 1 or (status == MatchStatus.LANDLORD_APPROVED and match.status == MatchStatus.LANDLORD_PENDING.value):
            state = "current"
        else:
            state = "todo"
        out.append(Step(label, state, times.get(kind.value)))
    return tuple(out)


def matches_for(user_id: int) -> list[MatchView]:
    """This user's matches, newest first, with everything the deal card shows."""
    with db.session_scope() as s:
        rows = list(s.exec(select(Match).where((Match.sublessor_id == user_id) | (Match.subletter_id == user_id))
                           .order_by(Match.created_at.desc(), Match.id.desc())))
        out = []
        for m in rows:
            listing = s.get(Listing, m.listing_id)
            landlord = s.get(Landlord, listing.landlord_id) if listing.landlord_id else None
            mine_is_sublessor = m.sublessor_id == user_id
            other = s.get(User, m.subletter_id if mine_is_sublessor else m.sublessor_id)
            approvals = list(s.exec(select(Approval).where(Approval.match_id == m.id).order_by(Approval.id)))
            roommates = tuple(ApprovalView(a.id, a.approver_name, a.decision, a.reason) for a in approvals
                              if a.approver_kind == ApproverKind.ROOMMATE.value)
            landlord_rows = [a for a in approvals if a.approver_kind == ApproverKind.LANDLORD.value]
            landlord_view = (ApprovalView(landlord_rows[-1].id, landlord_rows[-1].approver_name,
                                          landlord_rows[-1].decision, landlord_rows[-1].reason)
                             if landlord_rows else None)
            agreement = s.get(Agreement, m.id)
            agreement_view = None
            if agreement is not None:
                both = bool(agreement.signed_by_sublessor_at and agreement.signed_by_subletter_at)
                agreement_view = AgreementView(agreement.rent, agreement.deposit, agreement.fee, agreement.start_date,
                                               agreement.end_date, agreement.signed_by_sublessor_at is not None,
                                               agreement.signed_by_subletter_at is not None,
                                               agreement.address if both else None)
            payments = tuple((p.kind, p.amount, p.status) for p in s.exec(select(Payment).where(Payment.match_id == m.id)
                                                                            .order_by(Payment.id)))
            evs = events.list_events(s, ref_table="match", ref_id=m.id)
            times: dict[str, datetime] = {}
            cancel_text = None
            for e in evs:
                times.setdefault(e.kind, e.at)
                if e.kind == EventKind.MATCH_CANCELLED.value:
                    cancel_text = events.notification_text(e, user_id)
            answered = s.exec(select(Outcome).where(Outcome.match_id == m.id, Outcome.answered_by == user_id)).first()
            out.append(MatchView(
                id=m.id, status=m.status, status_label=STATUS_LABELS.get(m.status, m.status),
                cancel_reason=m.cancel_reason, cancel_text=cancel_text, listing_id=listing.id,
                neighborhood=listing.neighborhood, rent=listing.rent,
                my_side="sublessor" if mine_is_sublessor else "subletter",
                other_name=other.display_name, other_school=other.school, roommates=roommates,
                landlord=landlord_view, landlord_company=landlord.company if landlord else None,
                agreement=agreement_view, payments=payments, outcome_answered=answered is not None,
                steps=_steps(m, times), created_at=m.created_at,
            ))
        return out




@dataclass(frozen=True)
class MessageView:
    id: int
    sender_name: str
    mine: bool
    text: str
    warning: str | None  # shown on the recipient's side of a flagged message (section 13.2)
    at: datetime


def messages(match_id: int, viewer_id: int) -> list[MessageView]:
    """The chat of a match the viewer is part of (empty otherwise: chat opens only after a match)."""
    with db.session_scope() as s:
        match = s.get(Match, match_id)
        if match is None or viewer_id not in (match.sublessor_id, match.subletter_id):
            return []
        names = {u.id: u.display_name for u in s.exec(select(User).where(User.id.in_([match.sublessor_id, match.subletter_id])))}
        return [MessageView(m.id, names.get(m.sender_id, "?"), m.sender_id == viewer_id, m.text,
                            config.OFF_PLATFORM_WARNING if m.flagged and m.sender_id != viewer_id else None, m.created_at)
                for m in s.exec(select(Message).where(Message.match_id == match_id).order_by(Message.id))]


# --- Notifications (section 3: database records) ----------------------------------------------


@dataclass(frozen=True)
class Note:
    id: int
    at: datetime
    kind: str
    text: str


def notifications(user_id: int, limit: int = 20) -> list[Note]:
    """Events addressed to this user, newest first."""
    with db.session_scope() as s:
        rows = events.notifications_for(s, user_id)[:limit]
        return [Note(e.id, e.at, e.kind, events.notification_text(e, user_id)) for e in rows]


@dataclass(frozen=True)
class EventBrief:
    """One event as the React client's live stream carries it (web/CLAUDE.md section 4.1): its
    kind and who it notifies, never its message or other payload."""

    id: int
    kind: str
    notify: tuple[int, ...]


def events_after(after_id: int | None, up_to: int | None = None, limit: int = 50) -> list[EventBrief]:
    """The newest `limit` events with an id above `after_id` and at most `up_to` (the newest id of
    the signature being reported, so the next report doesn't repeat them), oldest first."""
    with db.session_scope() as s:
        statement = select(Event)
        if after_id is not None:
            statement = statement.where(Event.id > after_id)
        if up_to is not None:
            statement = statement.where(Event.id <= up_to)
        rows = list(s.exec(statement.order_by(Event.id.desc()).limit(limit)))
        return [EventBrief(e.id, e.kind, tuple(int(u) for u in (e.payload or {}).get("notify", ())))
                for e in reversed(rows)]


# --- Contrast pair (section 14.2's A/B buttons) -----------------------------------------------


@dataclass(frozen=True)
class ContrastPeople:
    a_listing_id: int
    b_listing_id: int
    a_sublessor_id: int
    b_sublessor_id: int


def contrast_people() -> ContrastPeople | None:
    with db.session_scope() as s:
        a = db.get_setting(s, SettingKey.CONTRAST_A_LISTING)
        b = db.get_setting(s, SettingKey.CONTRAST_B_LISTING)
        la = s.get(Listing, int(a)) if a else None
        lb = s.get(Listing, int(b)) if b else None
        if la is None or lb is None:
            return None
        return ContrastPeople(la.id, lb.id, la.sublessor_id, lb.sublessor_id)


# --- Landlord window (section 14.4, step 8) ---------------------------------------------------


@dataclass(frozen=True)
class OwnershipDocumentView:
    """A landlord's ownership document as its own account panel shows it (R-TRUST-04). Only the
    file's name: the file itself is never served or shown to another role."""

    id: int
    kind: str  # "deed" or "management_agreement"
    kind_label: str
    file_name: str | None
    owner_name: str  # as typed from the document
    parcel_id: str
    record_owner: str | None  # the parcel's owner in the property records (None: parcel not found)
    status: str  # "pass", "fail" or "pending"
    reason: str
    next_step: str
    uploaded_at: datetime


@dataclass(frozen=True)
class LandlordAccount:
    landlord_id: int
    company: str
    verified: bool  # R-TRUST-01, resting on the ownership check (R-TRUST-04)
    reason: str
    next_step: str
    badge: str  # "Ownership verified · deed + city record (simulated)" or "Ownership not verified"
    verified_via: str | None  # "deed" or "management_agreement"
    verified_at: datetime | None
    document: OwnershipDocumentView | None  # the latest document, if any
    caption: str  # the "Simulated check" caption (web/CLAUDE.md 3.1)
    blocked_listings: int  # listings waiting for this account to be verified
    trust: TrustChain  # the owner step, to explain the badge


OWNERSHIP_BADGES = {
    "deed": "Ownership verified · deed + city record (simulated)",
    "management_agreement": "Ownership verified · management agreement + city record (simulated)",
}
NOT_VERIFIED = ("This account isn't verified, so the listings it manages can't go live.",
                "Verify ownership: upload your deed, or a management agreement signed by the record owner.")


def _document_view(d: OwnershipDocument) -> OwnershipDocumentView:
    record = verification.property_records().get(d.parcel_id)
    return OwnershipDocumentView(d.id, d.kind, config.OWNERSHIP_DOC_KINDS.get(d.kind, d.kind), d.file_name,
                                 d.owner_name, d.parcel_id, record.record_owner if record else None, d.status,
                                 d.reason, d.next_step, d.uploaded_at)


def landlord_account(user_id: int) -> LandlordAccount | None:
    """The landlord window's account panel (web/CLAUDE.md 6.4): verified or not, the evidence (the
    latest ownership document and the record it matched), and what to do next (R-UX-01)."""
    with db.session_scope() as s:
        landlord = s.exec(select(Landlord).where(Landlord.user_id == user_id)).first()
        if landlord is None:
            return None
        document = _latest_document(s, landlord.id)
        blocked = len(list(s.exec(select(Listing.id).where(Listing.landlord_id == landlord.id,
                                                           Listing.status == ListingStatus.BLOCKED.value))))
        common = dict(landlord_id=landlord.id, company=landlord.company, verified_via=landlord.verified_via,
                      verified_at=landlord.verified_at, document=_document_view(document) if document else None,
                      caption=config.SIMULATED_OWNERSHIP_CAPTION, blocked_listings=blocked,
                      trust=trust.TrustChain((trust.owner_step(landlord, document),)))
        if verification.check_landlord_account(landlord).passed:
            return LandlordAccount(**common, verified=True,
                                   reason="Account verified: you can approve listings and subletters.", next_step="",
                                   badge=OWNERSHIP_BADGES.get(landlord.verified_via or "", "Account verified"))
        if document is not None and document.status != "pass":
            reason, next_step = document.reason, document.next_step
        else:
            reason, next_step = NOT_VERIFIED
        return LandlordAccount(**common, verified=False, reason=reason, next_step=next_step,
                               badge="Ownership not verified")


@dataclass(frozen=True)
class QueueItem:
    """One request waiting for this landlord: a listing, or a subletter for a unit (R-TRUST-01,
    R-TRUST-03). About the subletter it holds first name, school, dates, answers and match facts
    only (R-PRIV-01): no email, budget, work area, commute or note."""

    approval_id: int
    kind: str  # "listing" or "subletter"
    requested_at: datetime
    remind_at: datetime
    expire_at: datetime
    reminded: bool
    listing: ListingView
    sublessor_name: str
    sublessor_school: str | None
    sublessor_verified: bool
    match_id: int | None = None
    subletter_name: str | None = None
    subletter_school: str | None = None
    subletter_verified: bool = False
    their_start: date | None = None  # the subletter's requested dates
    their_end: date | None = None
    sublet_start: date | None = None  # the dates the agreement would cover
    sublet_end: date | None = None
    covered_pct: int | None = None  # share of the subletter's dates the sublet covers, rounded down
    answers: dict[str, str] | None = None
    roommates_approved: tuple[str, ...] = ()
    matched_at: datetime | None = None
    # A listing item: "Approving confirms {name} is your current tenant." (R-TRUST-05). The
    # listing view carries the lease on file, the lease end and the trust chain.
    tenant_confirmation: str | None = None
    # A subletter item: the student step of the subletter being approved (the listing's chain has
    # the sublessor's).
    subletter_trust: TrustChain | None = None


def _answer_text(answers: dict[str, str]) -> dict[str, str]:
    return {q: config.ANSWER_LABELS[q].get(answers[q], answers[q]) for q in config.SUBLETTER_QUESTIONS if q in answers}


def _landlord_approvals(s: Session, landlord_id: int) -> list[tuple[Approval, Listing, Match | None]]:
    """Pending landlord requests on this landlord's units, oldest first."""
    out = []
    pending = s.exec(select(Approval).where(Approval.approver_kind == ApproverKind.LANDLORD.value,
                                            Approval.decision == ApprovalDecision.PENDING.value)
                     .order_by(Approval.requested_at, Approval.id))
    for a in pending:
        match = s.get(Match, a.match_id) if a.match_id else None
        listing = s.get(Listing, a.listing_id if a.listing_id else match.listing_id)
        if listing is not None and listing.landlord_id == landlord_id:
            out.append((a, listing, match))
    return out


def _landlord_of(s: Session, user_id: int) -> Landlord | None:
    return s.exec(select(Landlord).where(Landlord.user_id == user_id)).first()


def landlord_queue(user_id: int) -> list[QueueItem]:
    """This landlord's approval queue, oldest request first."""
    with db.session_scope() as s:
        landlord = _landlord_of(s, user_id)
        if landlord is None:
            return []
        out = []
        for a, listing, match in _landlord_approvals(s, landlord.id):
            sublessor = s.get(User, listing.sublessor_id)
            base = dict(approval_id=a.id, requested_at=a.requested_at,
                        remind_at=a.requested_at + timedelta(hours=config.LANDLORD_REMINDER_HOURS),
                        expire_at=a.requested_at + timedelta(hours=config.LANDLORD_TIMEOUT_HOURS),
                        reminded=a.reminded_at is not None, listing=_listing_view(s, listing),
                        sublessor_name=sublessor.display_name, sublessor_school=sublessor.school,
                        sublessor_verified=sublessor.verification_status == VerificationStatus.VERIFIED.value)
            if match is None:
                out.append(QueueItem(kind="listing", **base, tenant_confirmation=(
                    f"Approving confirms {sublessor.display_name} is your current tenant.")))
                continue
            sub = s.get(User, match.subletter_id)
            request = s.exec(select(Request).where(Request.subletter_id == sub.id, Request.active == True)  # noqa: E712
                             .order_by(Request.id.desc())).first()
            answers = {x.question: x.answer for x in s.exec(select(ProfileAnswer).where(ProfileAnswer.user_id == sub.id))}
            start = end = pct = None
            if request is not None:
                start, end = max(listing.start_date, request.start_date), min(listing.end_date, request.end_date)
                asked = (request.end_date - request.start_date).days + 1
                pct = ((end - start).days + 1) * 100 // asked if end >= start else 0
            approved = tuple(x.approver_name for x in s.exec(select(Approval).where(
                Approval.match_id == match.id, Approval.approver_kind == ApproverKind.ROOMMATE.value,
                Approval.decision == ApprovalDecision.APPROVED.value).order_by(Approval.id)))
            out.append(QueueItem(
                kind="subletter", match_id=match.id, subletter_name=sub.display_name, subletter_school=sub.school,
                subletter_verified=sub.verification_status == VerificationStatus.VERIFIED.value,
                their_start=request.start_date if request else None, their_end=request.end_date if request else None,
                sublet_start=start, sublet_end=end, covered_pct=pct, answers=_answer_text(answers),
                roommates_approved=approved, matched_at=match.created_at, subletter_trust=trust.person_chain(sub),
                **base))
        return out


UNIT_STATUS_TEXT = {  # a unit's listing status as its landlord reads it
    ListingStatus.DRAFT.value: "Draft",
    ListingStatus.PENDING_LANDLORD.value: "Waiting for your approval",
    ListingStatus.LIVE.value: "Live",
    ListingStatus.ON_HOLD.value: "On hold for an approved subletter",
    ListingStatus.FILLED.value: "Filled",
    ListingStatus.REJECTED.value: "Rejected by you",
    ListingStatus.BLOCKED.value: "Blocked: account not verified",
    ListingStatus.FLAGGED.value: "Under staff review",
    ListingStatus.REMOVED.value: "Removed after a staff review",
    ListingStatus.LANDLORD_NO_RESPONSE.value: "Expired: no answer in time",
}


@dataclass(frozen=True)
class UnitView:
    listing_id: int
    neighborhood: str
    rent: int
    status: str
    status_text: str
    sublessor_name: str
    deal: str | None  # "Leo · Signed: payment next"
    background: bool  # a generated room with no deal and no request (the window folds these away)


def landlord_units(user_id: int) -> list[UnitView]:
    """This landlord's units: ones with a deal or a request first, then the rest by id. A unit's
    deal is its most advanced match that isn't cancelled."""
    with db.session_scope() as s:
        landlord = _landlord_of(s, user_id)
        if landlord is None:
            return []
        listings = list(s.exec(select(Listing).where(Listing.landlord_id == landlord.id).order_by(Listing.id)))
        ids = [l.id for l in listings]
        names = {u.id: (u.display_name, u.persona_key or "") for u in s.exec(select(User).where(User.role.in_(
            [Role.SUBLESSOR.value, Role.SUBLETTER.value])))}
        deals: dict[int, Match] = {}
        for m in s.exec(select(Match).where(Match.listing_id.in_(ids)).order_by(Match.id)):
            if m.status == MatchStatus.CANCELLED.value:
                continue
            best = deals.get(m.listing_id)
            if best is None or STATUS_ORDER.index(MatchStatus(m.status)) >= STATUS_ORDER.index(MatchStatus(best.status)):
                deals[m.listing_id] = m
        waiting = {l.id for _, l, _ in _landlord_approvals(s, landlord.id)}
        out = []
        for l in listings:
            name, key = names.get(l.sublessor_id, ("?", ""))
            deal = deals.get(l.id)
            deal_text = f"{names.get(deal.subletter_id, ('?', ''))[0]} · {STATUS_LABELS[deal.status]}" if deal else None
            busy = deal is not None or l.id in waiting
            out.append(UnitView(l.id, l.neighborhood, l.rent, l.status, UNIT_STATUS_TEXT.get(l.status, l.status),
                                name, deal_text, key.startswith(config.GENERATED_PERSONA_PREFIX) and not busy))
        return sorted(out, key=lambda u: (u.background, u.deal is None and u.listing_id not in waiting, u.listing_id))




# --- Admin window: staff review (section 13.2, step 8) ----------------------------------------

STAFF_KIND_LABELS = {"listing_flag": "Listing", "message_flag": "Chat message", "note_flag": "Like note",
                     "ownership_review": "Ownership review"}
STAFF_STATUS_LABELS = {"open": "Open", "cleared": "Cleared", "fraud_confirmed": "Fraud confirmed",
                       "approved": "Approved", "rejected": "Rejected"}


@dataclass(frozen=True)
class StaffItemView:
    id: int
    kind: str
    kind_label: str
    status: str
    status_label: str
    reasons: tuple[str, ...]
    context: str  # who and which room (or which landlord and parcel)
    text: str | None  # the flagged text: listing text, chat message or like note (an ownership
    #                   review: "Document on file: <name>")

    @property
    def open(self) -> bool:
        return self.status == "open"

    @property
    def decided_by(self) -> str:
        """The buttons it takes: "approve_reject" for an ownership review, else "clear_fraud"."""
        return "approve_reject" if self.kind == "ownership_review" else "clear_fraud"


def staff_queue() -> list[StaffItemView]:
    """Every staff item, open ones first (oldest first), then the resolved ones."""
    with db.session_scope() as s:
        names = {u.id: u.display_name for u in s.exec(select(User))}
        out = []
        for item in s.exec(select(StaffItem).order_by(StaffItem.id)):
            context, text = "", None
            if item.kind == "listing_flag":
                l = s.get(Listing, item.ref_id)
                if l is not None:
                    context = (f"{names.get(l.sublessor_id, '?')}'s listing in {l.neighborhood} · ${l.rent:,}/month · "
                               f"{UNIT_STATUS_TEXT.get(l.status, l.status).lower()}")
                    text = l.listing_text
            elif item.kind == "message_flag":
                msg = s.get(Message, item.ref_id)
                m = s.get(Match, msg.match_id) if msg else None
                if m is not None:
                    l = s.get(Listing, m.listing_id)
                    side = "sublessor" if msg.sender_id == m.sublessor_id else "subletter"
                    other = m.subletter_id if side == "sublessor" else m.sublessor_id
                    context = (f"From {names.get(msg.sender_id, '?')} ({side}) to {names.get(other, '?')}, "
                               f"in the chat about the room in {l.neighborhood}")
                    text = msg.text
            elif item.kind == "ownership_review":
                d = s.get(OwnershipDocument, item.ref_id)
                landlord = s.get(Landlord, d.landlord_id) if d else None
                if d is not None and landlord is not None:
                    context = (f"{landlord.company}: {config.OWNERSHIP_DOC_KINDS.get(d.kind, d.kind).lower()} naming "
                               f"{d.owner_name} for parcel {d.parcel_id}")
                    text = f"Document on file: {d.file_name}" if d.file_name else None
            else:
                sw = s.get(Swipe, item.ref_id)
                if sw is not None:
                    l = s.get(Listing, sw.listing_id)
                    context = (f"{names.get(sw.from_user_id, '?')}'s like on {names.get(sw.to_user_id, '?')}"
                               f" (room in {l.neighborhood})")
                    text = sw.note
            out.append(StaffItemView(item.id, item.kind, STAFF_KIND_LABELS.get(item.kind, item.kind), item.status,
                                     STAFF_STATUS_LABELS.get(item.status, item.status), tuple(item.reasons or ()),
                                     context, text))
        return sorted(out, key=lambda v: (not v.open, v.id))




# --- Admin window: live controls, clock and switches (section 14.5, step 8) --------------------


@dataclass(frozen=True)
class Switches:
    requested_mode: str  # what Demo Control asked for; the top bar shows the mode that ranks
    force_fail: bool


def switches() -> Switches:
    with db.session_scope() as s:
        force = (db.get_setting(s, SettingKey.FORCE_FAIL_STUDENT_CHECK, "false") or "").lower() == "true"
        return Switches(matching.requested_mode(s).value, force)


@dataclass(frozen=True)
class AudienceStatus:
    user_id: int
    name: str
    n_swipes: int
    ready: bool  # verified with an active request: the picker and the ranking table can run


def audience_status() -> AudienceStatus | None:
    with db.session_scope() as s:
        raw = db.get_setting(s, SettingKey.AUDIENCE_USER_ID)
        u = s.get(User, int(raw)) if raw else None
        if u is None:
            return None
        n = len(s.exec(select(Swipe.id).where(Swipe.from_user_id == u.id)).all())
        request = s.exec(select(Request.id).where(Request.subletter_id == u.id, Request.active == True)).first()  # noqa: E712
        return AudienceStatus(u.id, u.display_name, n,
                              u.verification_status == VerificationStatus.VERIFIED.value and request is not None)


@dataclass(frozen=True)
class ContrastSummary:
    """The saved contrast pair (section 11.6), as Demo Control shows it after a pick."""

    summary: str  # "A: Ashley, 75% · B: Frank, 21%"
    warning: str | None
    gap_points: int
    a_room: str  # "Davis Square · $950/month · Synthetic · real room facts"
    b_room: str
    b_rank: int | None
    b_of: int | None
    a_landlord: str | None


def contrast_summary() -> ContrastSummary | None:
    with db.session_scope() as s:
        a = db.get_setting(s, SettingKey.CONTRAST_A_LISTING)
        b = db.get_setting(s, SettingKey.CONTRAST_B_LISTING)
        la = s.get(Listing, int(a)) if a else None
        lb = s.get(Listing, int(b)) if b else None
        if la is None or lb is None:
            return None
        picked = [e.payload or {} for e in events.list_events(s, kind=EventKind.CONTRAST_PAIR_PICKED)]
        picked = [p for p in picked if p.get("a_listing_id") == la.id and p.get("b_listing_id") == lb.id]
        p = picked[-1] if picked else {}
        landlord = s.get(Landlord, la.landlord_id) if la.landlord_id else None

        def room(l: Listing) -> str:
            return f"{l.neighborhood} · ${l.rent:,}/month · {matching.listing_badge(l)}"

        gap = (p.get("a_score") or 0) - (p.get("b_score") or 0)
        return ContrastSummary(p.get("summary") or "", p.get("warning"), round(100 * gap), room(la), room(lb),
                               p.get("b_rank"), p.get("b_of"), landlord.company if landlord else None)


@dataclass(frozen=True)
class DealOption:
    """A deal with an agreement that isn't finished: what Jump to move-in / move-out acts on."""

    match_id: int
    label: str
    move_in: datetime
    move_out: datetime
    moved_in: bool  # move-in confirmed: Jump to move-out needs it (step 8 follow-up C)


def clock_deals() -> list[DealOption]:
    """Open deals with an agreement, most recently updated first (the default jump target)."""
    open_statuses = ADVANCED_DEAL_STATUSES - {MatchStatus.COMPLETED.value}
    with db.session_scope() as s:
        out = []
        for m in s.exec(select(Match).where(Match.status.in_(open_statuses))
                        .order_by(Match.updated_at.desc(), Match.id.desc())):
            agreement = s.get(Agreement, m.id)
            if agreement is None:
                continue
            l = s.get(Listing, m.listing_id)
            sub, lessor = s.get(User, m.subletter_id), s.get(User, m.sublessor_id)
            out.append(DealOption(
                m.id, f"{sub.display_name} in {lessor.display_name}'s room ({l.neighborhood}) · "
                      f"{STATUS_LABELS.get(m.status, m.status)}",
                datetime.combine(agreement.start_date, config.CLOCK_JUMP_TIME),
                datetime.combine(agreement.end_date, config.CLOCK_JUMP_TIME),
                m.status == MatchStatus.MOVED_IN.value))
        return out




# --- Dashboard (section 14.5, R-LOG-01: computed only from events) ----------------------------
#
# What counts (step 9 decision): every event after `population_loaded`. The background
# population is the starting state; the preset's own setup (the cast it signs up, the listings it
# submits, the deals it builds) counts, because presets are built through services as if people
# had done those things; leaving it out would show more listings live than people signed up. The
# events after `scenario_loaded` are the run itself, shown in their own column (L13).


@dataclass(frozen=True)
class DashboardRow:
    label: str
    unit: str
    setup: int  # from the preset's setup (after the population, up to scenario_loaded)
    run: int  # since the scenario loaded

    @property
    def total(self) -> int:
        return self.setup + self.run


@dataclass(frozen=True)
class Dashboard:
    scenario: str | None
    funnel: tuple[DashboardRow, ...]
    dropoffs: tuple[DashboardRow, ...]
    market: tuple[DashboardRow, ...]  # Around Boston (R-AGG-01): invites sent to posters elsewhere
    filled_before_move_out: int  # listings whose agreement was signed on or before their start date
    signed_listings: int  # listings with a signed agreement
    live_listings: int  # live at the population load, plus every listing approved since
    median_days_to_signed: float | None  # listed (created, or the population load) -> signed
    setup_events: int
    run_events: int


STUDENT_ROLES = {Role.SUBLESSOR.value, Role.SUBLETTER.value}
SWIPE_KINDS = {EventKind.SWIPE_LIKED.value, EventKind.SWIPE_PASSED.value}


def _counted_events(s: Session) -> tuple[list[Event], Event | None, int | None]:
    """(events after the population load, that load's event, the scenario_loaded event's id)."""
    population = s.exec(select(Event).where(Event.kind == EventKind.POPULATION_LOADED.value)
                        .order_by(Event.id.desc())).first()
    start = population.id if population is not None else 0
    rows = list(s.exec(select(Event).where(Event.id > start).order_by(Event.id)))
    loaded = next((e.id for e in reversed(rows) if e.kind == EventKind.SCENARIO_LOADED.value), None)
    return rows, population, loaded


def _pair(e: Event) -> tuple[Any, Any]:
    p = e.payload or {}
    return p.get("listing_id"), p.get("subletter_id")


def dashboard() -> Dashboard:
    """The admin dashboard, from events only (R-LOG-01)."""
    with db.session_scope() as s:
        rows, population, loaded = _counted_events(s)
        scenario = db.get_setting(s, SettingKey.SCENARIO)

    def in_run(e: Event) -> bool:
        return loaded is not None and e.id > loaded

    def split(found: list[Event], key=lambda e: e.id) -> tuple[int, int]:
        """Distinct keys, each counted where it first appears (setup or run)."""
        first: dict[Any, Event] = {}
        for e in found:
            first.setdefault(key(e), e)
        run = sum(1 for e in first.values() if in_run(e))
        return len(first) - run, run

    def of(*kinds: str) -> list[Event]:
        wanted = {str(k) for k in kinds}
        return [e for e in rows if e.kind in wanted]

    def row(label: str, unit: str, counts: tuple[int, int]) -> DashboardRow:
        return DashboardRow(label, unit, *counts)

    signed_up = [e for e in of(EventKind.USER_SIGNED_UP) if (e.payload or {}).get("role") in STUDENT_ROLES]
    students = {e.ref_id for e in signed_up}
    verified = [e for e in of(EventKind.VERIFICATION_PASSED) if e.ref_id in students]
    swiped = [e for e in rows if e.kind in SWIPE_KINDS]
    by_ref = lambda e: e.ref_id  # noqa: E731
    funnel = (
        row("Signed up", "students", split(signed_up, by_ref)),
        row("Verified (school email)", "students", split(verified, by_ref)),
        row("Listing live", "listings", split(of(EventKind.LISTING_APPROVED), by_ref)),
        row("Swiped", "people", split(swiped, lambda e: e.actor_id)),
        row("Matched", "deals", split(of(EventKind.MATCH_CREATED), by_ref)),
        row("Proposed", "deals", split(of(EventKind.SUBLET_PROPOSED), by_ref)),
        row("Landlord approved", "deals", split(of(EventKind.LANDLORD_APPROVED_SUBLETTER), by_ref)),
        row("Signed", "deals", split(of(EventKind.AGREEMENT_SIGNED), by_ref)),
    )

    matched_pairs = {_pair(e) for e in of(EventKind.MATCH_CREATED)}
    one_sided = [e for e in of(EventKind.SWIPE_LIKED) if _pair(e) not in matched_pairs]
    dropoffs = (
        row("Failed school-email checks", "checks", split(of(EventKind.VERIFICATION_FAILED))),
        row("Accounts locked (3 failed checks)", "students", split(of(EventKind.ACCOUNT_LOCKED), by_ref)),
        row("Landlord rejected a listing", "listings", split(of(EventKind.LISTING_REJECTED))),
        row("Landlord rejected a subletter", "deals", split(of(EventKind.LANDLORD_REJECTED_SUBLETTER))),
        row(f"Landlord didn't answer in {config.LANDLORD_TIMEOUT_HOURS} h", "requests",
            split(of(EventKind.LANDLORD_APPROVAL_EXPIRED, EventKind.LISTING_APPROVAL_EXPIRED))),
        row("Roommate rejections", "deals", split(of(EventKind.ROOMMATE_REJECTED))),
        row("One-sided likes (no match yet)", "pairs", split(one_sided, _pair)),
    )

    market = (row("Invites sent to posters outside Roomr", "invites", split(of(EventKind.EXTERNAL_INVITE_SENT))),)

    signed: dict[int, Event] = {}
    for e in of(EventKind.AGREEMENT_SIGNED):
        listing_id = (e.payload or {}).get("listing_id")
        if listing_id is not None:
            signed.setdefault(int(listing_id), e)
    before_move_out = sum(1 for e in signed.values() if (e.payload or {}).get("listing_start")
                          and e.at.date() <= date.fromisoformat(e.payload["listing_start"]))
    created = {e.ref_id: e.at for e in of(EventKind.LISTING_CREATED)}
    days = []
    for listing_id, e in signed.items():
        listed = created.get(listing_id) or (population.at if population is not None else None)
        if listed is not None:
            days.append((e.at - listed).total_seconds() / 86400)
    pool_live = int((population.payload or {}).get("live_listings", 0)) if population is not None else 0
    approved = {e.ref_id for e in of(EventKind.LISTING_APPROVED)}
    return Dashboard(
        scenario=scenario, funnel=funnel, dropoffs=dropoffs, market=market, filled_before_move_out=before_move_out,
        signed_listings=len(signed), live_listings=pool_live + len(approved),
        median_days_to_signed=statistics.median(days) if days else None,
        setup_events=sum(1 for e in rows if not in_run(e)), run_events=sum(1 for e in rows if in_run(e)))


# --- Model card (section 14.5, from models/model_card.json) -----------------------------------


@dataclass(frozen=True)
class ComparisonRow:
    label: str
    roc_auc: float | None
    precision: float
    precision_se: float


@dataclass(frozen=True)
class CurvePoint:
    k: int
    method: str
    mean: float
    se: float


@dataclass(frozen=True)
class DataNotes:
    pool_rooms: int
    real_rooms: int
    synthetic_rooms: int
    dates_set: dict[str, int]  # period label -> real rooms whose dates were set for the demo


@dataclass(frozen=True)
class ModelCardView:
    data_source: str
    data_note: str
    rows: dict[str, Any]
    evaluation: dict[str, Any]
    comparison: tuple[ComparisonRow, ...]
    curve: tuple[CurvePoint, ...]
    curve_line: str
    top_factors: dict[str, tuple[tuple[str, float], ...]]  # model title -> (feature label, importance)
    limitations: tuple[str, ...]
    snapshot_sha256: str


CURVE_METHODS = {"random": "Random order", "content": "Content model", "cf_only": "CF only", "hybrid": "Hybrid"}
CURVE_LINE_K = 10  # section 12.5: the non-inferiority check is at k = 10


def curve_line(card: dict[str, Any], k: int = CURVE_LINE_K) -> str:
    """One plain line on what the learning curve shows at k swipes, from the card's own numbers.
    Section 12.5: it reports the curve as it comes out and never claims hybrid ranks better."""
    curve = card["learning_curve"]
    i = curve["k"].index(k)
    hybrid, content = curve["hybrid"][i]["mean"], curve["content"][i]["mean"]
    diff = curve["hybrid_minus_content"][i]
    numbers = (f"precision@5 {hybrid:.3f} vs {content:.3f}; paired difference {diff['mean']:+.3f} "
               f"± {diff['se']:.3f} se")
    if abs(diff["mean"]) <= config.HYBRID_NONINFERIORITY_SES * diff["se"]:
        return (f"At {k} swipes the hybrid is within noise of the content model alone ({numbers}). Swipes add "
                "\"Because you liked…\" reasons and re-order the deck; on our synthetic data they don't make "
                "the ranking measurably better.")
    side = "below" if diff["mean"] < 0 else "above"
    return f"At {k} swipes the hybrid's precision@5 is {side} the content model's by more than noise ({numbers})."


def model_card() -> ModelCardView | None:
    """The shipped model card (section 12.5), or None when the file is missing or unreadable."""
    try:
        card = json.loads(config.MODEL_CARD.read_text(encoding="utf-8"))
        comparison = tuple(ComparisonRow(c["label"], c.get("roc_auc"), c["precision_at_5"]["mean"],
                                         c["precision_at_5"]["se"]) for c in card["comparison"])
        curve = card["learning_curve"]
        points = tuple(CurvePoint(k, label, curve[m][i]["mean"], curve[m][i]["se"])
                       for m, label in CURVE_METHODS.items() for i, k in enumerate(curve["k"]))
        top = {}
        for model, title in config.MODEL_CARD_MODELS.items():
            ranked = sorted(card["feature_importance"][model].items(), key=lambda kv: -kv[1])
            top[title] = tuple((config.FEATURE_LABELS.get(f, f), v) for f, v in ranked[:config.MODEL_CARD_TOP_FACTORS])
        return ModelCardView(
            data_source=card["data_source"], data_note=card.get("data_note", ""), rows=card["rows"],
            evaluation=card["evaluation"], comparison=comparison, curve=points, curve_line=curve_line(card),
            top_factors=top, limitations=tuple(card.get("limitations", ())), snapshot_sha256=card["snapshot_sha256"])
    except (OSError, ValueError, KeyError, IndexError):
        return None


def _period_of(start: date, end: date) -> config.CoOpPeriod:
    """The co-op period a room's dates cover best (a re-dated room covers exactly one)."""
    return max(config.CO_OP_PERIODS, key=lambda p: (min(end, p.end) - max(start, p.start)).days)


def data_notes() -> DataNotes:
    """Notes from the data card (section 12.2), counted from the pool rooms in the database (the
    same pool as ml/data/listings.csv): real and synthetic rooms, and the real rooms whose dates
    were set for the demo, per co-op period."""
    with db.session_scope() as s:
        pool = list(s.exec(select(Listing).where(Listing.pool_id.is_not(None))))
    real = [l for l in pool if l.source == "scraped"]
    dates = {p.label: 0 for p in config.CO_OP_PERIODS}
    for l in real:
        if l.dates_adjusted:
            dates[_period_of(l.start_date, l.end_date).label] += 1
    return DataNotes(len(pool), len(real), len(pool) - len(real), dates)
