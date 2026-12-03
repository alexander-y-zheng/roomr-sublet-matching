"""Read-only questions the views ask (step 7, CLAUDE.md section 19: views only read state and call
core/services.py). Nothing here writes: every function opens a read session, returns plain frozen
dataclasses, and leaves the database as it found it (tests/test_views.py checks this at run time).

Privacy (R-PRIV-01, R-DATA-01): what a view can show about another person is first name, school,
dates, answers, note and badges. No function returns another person's email; an agreement's
fictional address is returned only once both sides have signed. The database holds no scraped
text at all (no address, URL, title, description or post ID), so nothing here can leak it.
"""

import csv
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache

from sqlmodel import Session, select

from core import clock, commute, config, db, events, matching, pricing
from core.events import EventKind
from core.models import (
    Agreement,
    Approval,
    ApproverKind,
    Household,
    Landlord,
    Listing,
    ListingStatus,
    Match,
    MatchStatus,
    Message,
    Outcome,
    Payment,
    ProfileAnswer,
    Request,
    Role,
    SettingKey,
    User,
    VerificationStatus,
    suggested_persona_key,
)
from core.snapshot import SnapshotError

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
        )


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


def _listing_status(listing: Listing, landlord: Landlord | None, approval: Approval | None) -> tuple[str, str]:
    company = landlord.company if landlord else "your landlord"
    status = listing.status
    if status == ListingStatus.PENDING_LANDLORD.value:
        return (f"Waiting for {company} to approve your listing.",
                f"We remind them after {config.LANDLORD_REMINDER_HOURS} hours; it expires after "
                f"{config.LANDLORD_TIMEOUT_HOURS}.")
    if status == ListingStatus.REJECTED.value:
        reason = approval.reason if approval and approval.reason else "no reason given"
        return f"{company} rejected your listing: {reason}.", "Talk to your landlord, then list the room again."
    if status == ListingStatus.BLOCKED.value:
        return ("Can't go live: landlord account not verified.",
                "Ask your landlord to verify their account, then press Resend.")
    if status == ListingStatus.LANDLORD_NO_RESPONSE.value:
        return (f"{company} didn't answer within {config.LANDLORD_TIMEOUT_HOURS} hours.",
                "Press Resend to ask again.")
    return LISTING_STATUS_TEXT.get(status, (status.replace("_", " ").capitalize() + ".", ""))


def _listing_view(s: Session, l: Listing) -> ListingView:
    landlord = s.get(Landlord, l.landlord_id) if l.landlord_id else None
    approval = s.exec(select(Approval).where(Approval.listing_id == l.id).order_by(Approval.id.desc())).first()
    household = s.get(Household, l.id)
    headline, step = _listing_status(l, landlord, approval)
    ref = l.price_reference or {}
    return ListingView(
        id=l.id, sublessor_id=l.sublessor_id, neighborhood=l.neighborhood, rent=l.rent, start_date=l.start_date,
        end_date=l.end_date, dates_adjusted=l.dates_adjusted, status=l.status, headline=headline, next_step=step,
        can_resend=l.status in (ListingStatus.LANDLORD_NO_RESPONSE.value, ListingStatus.BLOCKED.value),
        landlord_company=landlord.company if landlord else None,
        landlord_verified=bool(landlord and landlord.account_verified),
        badge=matching.listing_badge(l), facts=matching.fact_chips(l), description=l.generated_description,
        listing_text=l.listing_text, roommates=tuple(household.roommate_names) if household else (),
        household=_household_text(household) if household else {}, price_text=ref.get("text"),
        is_live=l.status == ListingStatus.LIVE.value,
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


def matches_signature(user_id: int) -> tuple:
    """A cheap fingerprint of this user's matches (ids and statuses), so a refreshing panel can
    tell when another window changed one."""
    with db.session_scope() as s:
        return tuple(s.exec(select(Match.id, Match.status).where(
            (Match.sublessor_id == user_id) | (Match.subletter_id == user_id)).order_by(Match.id)))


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
