"""Pydantic response and request models. Each response model mirrors a dataclass in
`core/queries.py` or `core/matching.py` (the `MIRRORS` table; `tests/test_schemas.py` checks every
dataclass field is carried), so the generated TypeScript types (`web/client/src/api/types.gen.ts`)
follow the Python core (web/CLAUDE.md section 4.1).

Response models read the core dataclasses by attribute (`from_attributes`), which also picks up
their computed properties (`UserView.verified`, `MatchView.open`, ...). The core already limits
what a view may show about another person (R-PRIV-01) and never holds scraped identifiers
(R-DATA-01), so these models only reshape; they never add a field the core doesn't return.
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi.encoders import jsonable_encoder
from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

import photos
from core import aggregation, matching, queries, services, trust
from core.models import ModelMode


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Results (R-UX-01) ------------------------------------------------------------------------


class ResultOut(BaseModel):
    """What every POST returns: `services.Result`. `ok: false` is a business refusal (HTTP 200):
    show `message` and `next_step`."""

    ok: bool
    message: str
    next_step: str = ""
    data: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_core(cls, result: services.Result) -> "ResultOut":
        return cls(ok=result.ok, message=result.message, next_step=result.next_step,
                   data=jsonable_encoder(result.data))


class ErrorOut(BaseModel):
    """A malformed request (4xx) or a server error (500): same shape as a refusal."""

    ok: Literal[False] = False
    message: str
    next_step: str = ""
    detail: Any = None


# --- Session: health, top bar, personas -------------------------------------------------------


class ContrastPair(BaseModel):
    a_listing_id: int
    b_listing_id: int


class TopBarOut(BaseModel):
    """`queries.TopBar`: what every window's top bar shows (section 6.1)."""

    scenario: str | None
    now: datetime  # demo clock, naive Boston local time (root section 8)
    mode_label: str  # "Ranked by: hybrid model" (R-ML-01)
    generation: str | None  # reset_generation: changes on every scenario load
    suggestions: dict[str, str | None]  # role -> "user:<id>", "signup:<persona>" or "new_audience"
    contrast: ContrastPair | None
    audience_user_id: int | None
    contrast_pick: int | None  # newest contrast_pair_picked event id

    @classmethod
    def from_core(cls, top: queries.TopBar) -> "TopBarOut":
        contrast = ContrastPair(a_listing_id=top.contrast[0], b_listing_id=top.contrast[1]) if top.contrast else None
        return cls(scenario=top.scenario, now=top.now, mode_label=top.mode_label, generation=top.generation,
                   suggestions=dict(top.suggestions), contrast=contrast, audience_user_id=top.audience_user_id,
                   contrast_pick=top.contrast_pick)


class HealthOut(BaseModel):
    """`GET /api/health`: whether the database is usable, the top bar when it is, and why the
    models fell back to rules if they did (R-ML-01). `ok: false` comes with what to do next
    (R-UX-01), for example a database file built by an older schema."""

    ok: bool
    message: str
    next_step: str = ""
    models_problem: str | None = None
    top: TopBarOut | None = None


class PersonaOptionOut(Out):
    value: str  # "user:<id>", "signup:<persona>" or "new_audience"
    label: str
    group: str  # "new", "cast", "audience", "other", "background"


class PersonasOut(BaseModel):
    """The "Acting as" menu for one window (section 4.2): its options, the scenario's suggestion,
    the option a window opens on, and the marker that tells a window to follow the suggestion
    again (a scenario load, a new suggestion, or a contrast pick for the sublessor and landlord
    windows, root step 7 / step 8)."""

    role: str
    options: list[PersonaOptionOut]
    suggested: str | None
    default: str | None
    marker: list[Any]


class UserOut(Out):
    """`queries.UserView`: the acting persona itself, email included. There is no login (root
    section 3), so the API answers for any id: a window reads only its own persona here and never
    shows another person's email (R-PRIV-01)."""

    id: int
    role: str
    name: str
    email: str
    school: str | None
    status: str
    tries_left: int
    is_audience: bool
    persona_key: str | None
    verified: bool
    locked: bool


class NoteOut(Out):
    id: int
    at: datetime
    kind: str
    text: str


# --- Form options and demo values -------------------------------------------------------------


class Choice(BaseModel):
    value: str
    label: str


class PeriodOut(BaseModel):
    key: str
    label: str
    start: date
    end: date


class BudgetRange(BaseModel):
    min: int
    max: int
    step: int


class ScenarioOut(BaseModel):
    name: str
    description: str


class FormOptionsOut(BaseModel):
    """The fixed choices every form offers (root section 7): the client never types its own."""

    periods: list[PeriodOut]
    budget: BudgetRange
    audience_names: list[str]
    audience_default_email: str
    live_form_offers_step_free: bool
    work_areas: list[Choice]
    subletter_questions: dict[str, list[Choice]]
    household_questions: dict[str, list[Choice]]
    default_answers: dict[str, str]
    needs_furnished: list[str]
    pass_reasons: list[Choice]
    landlord_reject_reasons: list[str]
    room_types: list[str]
    like_note_max_chars: int
    message_max_chars: int
    listing_text_max_chars: int
    landlord_reminder_hours: int
    landlord_timeout_hours: int
    move_out_before_move_in: list[str]  # (message, next step): why Jump to move-out is disabled
    model_modes: list[Choice]
    scenarios: list[ScenarioOut]
    ownership_doc_kinds: list[Choice]  # R-TRUST-04: deed / management agreement
    ownership_upload_types: list[str]  # accepted upload types (web/CLAUDE.md 3.1)
    ownership_max_bytes: int
    ownership_caption: str  # "In production: ... Simulated here, offline."
    trust_steps: list[Choice]  # owner / tenant / student with their labels (web/CLAUDE.md 3.2)
    trust_caption: str


class DemoValuesOut(BaseModel):
    """`seed.cast.DEMO_VALUES`: what each form's **Fill demo values** puts in (root 14.1).
    `listing_landlord` maps a sublessor persona to its landlord's persona key, which
    `GET /api/landlords` lists next to each landlord id."""

    signup: dict[str, dict[str, str]]
    retry_email: dict[str, str]
    request: dict[str, dict[str, Any]]
    answers: dict[str, dict[str, str]]
    listing: dict[str, dict[str, Any]]
    listing_landlord: dict[str, str]
    like_note: dict[str, str]
    audience: dict[str, Any]
    audience_bad_email: str
    landlord_reject_reason: str
    chat: dict[str, str]
    ownership: dict[str, list[dict[str, str]]]  # landlord persona -> Verify ownership attempts, in order (F12)
    lease_file_name: str  # the sample lease Fill demo values attaches (R-TRUST-05)
    samples: dict[str, str]  # sample file name -> its URL in the built client (/samples/...)


class PriceSuggestionOut(BaseModel):
    text: str | None  # "Similar rooms in Fenway: median $1,300 (from 12 listings)" (R-PRICE-01: advice only)


# --- Illustrative photos (web/CLAUDE.md 3.4, R-IMG-01) -----------------------------------------


class PhotoOut(Out):
    """`photos.Assigned`: one illustrative photo on a room card. `src` is the file under
    `/api/photos/` (a key named `url` would read as a scraped link, R-DATA-01); `label` is always
    shown on the photo and is its alt text ("Illustrative photo · not this room"); `credit_id` is its
    entry on the Photo credits page. Never a photo of a person, never claimed to be the listing."""

    src: str
    kind: Literal["bedroom", "common", "neighborhood"]
    label: str
    credit_id: str


def room_photos(key: int | str, neighborhood: str | None) -> list[PhotoOut]:
    """Ordered room, common, neighborhood; empty when no reviewed photo exists (the card keeps its
    RoomArt placeholder)."""
    return [PhotoOut.model_validate(p) for p in photos.for_room(key, neighborhood)]


class PhotoCreditOut(BaseModel):
    """A reviewed photo's attribution (CC BY / BY-SA): author, license and source page."""

    id: str  # a card photo's `credit_id`
    src: str
    kind: Literal["bedroom", "common", "neighborhood"]
    neighborhood: str | None
    title: str
    author: str
    license: str
    license_url: str
    source_url: str
    origin: str  # "Wikimedia Commons", "Openverse (Flickr)", ...
    fetched_at: str
    changes: str  # "" or how the Roomr team adapted the photo (a crop), as BY / BY-SA attribution asks


class PhotoCreditsOut(BaseModel):
    note: str
    photos: list[PhotoCreditOut]


# --- Trust chain (web/CLAUDE.md 3.2) ------------------------------------------------------------


class TrustStepOut(Out):
    """`trust.TrustStep`: one step of the chain; `status` is pass (green), fail (red, with the
    reason in `detail`) or pending (grey)."""

    key: Literal["owner", "tenant", "student"]
    label: str
    status: Literal["pass", "fail", "pending"]
    detail: str


class TrustChainOut(Out):
    """`trust.TrustChain`: owner verified -> tenant confirmed by owner -> student verified (the
    steps a view shows), with the "Simulated check" caption for the popover."""

    steps: list[TrustStepOut]
    caption: str
    passed: bool


# --- Listings, cards and decks ----------------------------------------------------------------


class ListingOut(Out):
    """`queries.ListingView`: a sublessor's own listing and its status card (R-UX-01)."""

    id: int
    sublessor_id: int
    neighborhood: str
    rent: int
    start_date: date
    end_date: date
    dates_adjusted: bool
    status: str
    headline: str
    next_step: str
    can_resend: bool
    landlord_company: str | None
    landlord_verified: bool
    badge: str
    facts: list[str]
    description: str
    listing_text: str | None
    roommates: list[str]
    household: dict[str, str]
    price_text: str | None
    is_live: bool
    lease_on_file: bool  # R-TRUST-05
    lease_end: date | None
    tenant_confirmed_at: datetime | None
    trust: TrustChainOut  # all three steps

    @computed_field
    @property
    def photos(self) -> list[PhotoOut]:
        """Illustrative photos (R-IMG-01), the same for this room in every view."""
        return room_photos(self.id, self.neighborhood)


class LandlordOptionOut(Out):
    landlord_id: int
    company: str
    verified: bool
    persona_key: str | None


class ReasonOut(Out):
    feature: str  # a root section 12.1 feature, or "cf"
    text: str
    value: Any  # the fact the text shows (R-ML-02)


class ListingCardOut(Out):
    """`matching.ListingCard`: a room on the subletter's deck. No address, coordinates, ZIP or
    scraped identifier (R-DATA-01)."""

    listing_id: int
    neighborhood: str
    rent: int
    start_date: date
    end_date: date
    dates_adjusted: bool
    room_type: str
    beds: int | None
    baths: float | None
    facts: list[str]
    generated_description: str
    listing_text: str | None
    roommate_names: list[str]
    household: dict[str, str]
    sublessor_id: int
    sublessor_name: str
    sublessor_school: str | None
    sublessor_verified: bool
    badge: str
    match_score: float
    match_pct: int
    reasons: list[ReasonOut]
    watchouts: list[ReasonOut]
    warning: str | None
    commute_label: str
    top_pick: bool
    scores: dict[str, Any]
    reasons_text: str
    trust: TrustChainOut  # the owner and tenant steps
    # The photo the carousel opens on: 1 when this card's room photo is the one the card before it
    # in the deck opens on, so two cards in a row never look alike (section 3.4). Set by the deck.
    photo_start: int = 0

    @computed_field
    @property
    def photos(self) -> list[PhotoOut]:
        """Illustrative photos (R-IMG-01), the same for this room in every view."""
        return room_photos(self.listing_id, self.neighborhood)


class SubletterCardOut(Out):
    """`matching.SubletterCard`: first name, school, dates, answers, note and badges only
    (R-PRIV-01). No email, budget or work area."""

    user_id: int
    first_name: str
    school: str | None
    verified: bool
    badge: str
    is_audience: bool
    start_date: date
    end_date: date
    answers: dict[str, str]
    note: str | None
    match_score: float
    match_pct: int
    reasons: list[ReasonOut]
    watchouts: list[ReasonOut]
    warning: str | None
    top_pick: bool
    scores: dict[str, Any]  # the household side's: match, p_b and model_mode only
    reasons_text: str
    trust: TrustChainOut  # the student step

    @field_validator("scores", mode="before")
    @classmethod
    def _household_scores(cls, value: Any) -> Any:
        """The subletter's own side (content_score, cf_score, cf_weight) is computed from their
        budget and commute, which R-PRIV-01 keeps from the household before a match."""
        return {k: v for k, v in dict(value).items() if k in HOUSEHOLD_SCORE_KEYS}


HOUSEHOLD_SCORE_KEYS = ("match", "p_b", "model_mode")


class DeckFields(Out):
    mode: ModelMode
    mode_label: str  # "Ranked by: ..." (R-ML-01)
    n_swipes: int  # "Learning from your swipes: n"
    cf_weight: float  # the learning bar: w = n / (n + CF_K) in hybrid mode
    top_pick_id: int | None
    top_pick_is_new: bool  # the client keeps it for the day: POST /api/top-pick
    empty_message: str | None
    next_steps: list[str]
    failed_checks: dict[str, int]


class ListingDeckOut(DeckFields):
    """`matching.Deck` of rooms (the subletter's deck)."""

    cards: list[ListingCardOut]

    @model_validator(mode="after")
    def _no_photo_twice_in_a_row(self) -> "ListingDeckOut":
        """A card whose room photo is the photo the previous card opens on opens on its next photo
        instead (section 3.4). The photos themselves never change, so the room looks the same in
        every view; the client also skips a repeat of the card it just swiped."""
        previous: str | None = None
        for card in self.cards:
            srcs = [p.src for p in card.photos]
            card.photo_start = 1 if srcs and srcs[0] == previous and len(srcs) > 1 else 0
            previous = srcs[card.photo_start] if srcs else None
        return self


class SubletterDeckOut(DeckFields):
    """`matching.Deck` of subletters (a household's deck)."""

    cards: list[SubletterCardOut]


class SpotlightOut(Out):
    """`matching.Spotlight`: the pinned audience profile in the sublessor window (root 11.4)."""

    card: SubletterCardOut | None
    rank: int | None
    of: int
    eligible: bool
    message: str
    household_liked: bool | None


class ContrastPeopleOut(Out):
    a_listing_id: int
    b_listing_id: int
    a_sublessor_id: int
    b_sublessor_id: int


class RequestOut(Out):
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


# --- Matches and chat -------------------------------------------------------------------------


class StepOut(Out):
    label: str
    state: str  # "done", "current", "todo"
    at: datetime | None


class ApprovalOut(Out):
    id: int
    name: str
    decision: str
    reason: str | None


class AgreementOut(Out):
    rent: int
    deposit: int
    fee: int
    start_date: date
    end_date: date
    signed_by_sublessor: bool
    signed_by_subletter: bool
    address: str | None  # only once both have signed (R-PRIV-01)
    fully_signed: bool


class PaymentOut(BaseModel):
    kind: str  # first_month, deposit, fee
    amount: int
    status: str  # held, released_to_sublessor, returned_to_subletter, charged


class MatchOut(Out):
    id: int
    status: str
    status_label: str
    cancel_reason: str | None
    cancel_text: str | None
    listing_id: int
    neighborhood: str
    rent: int
    my_side: str
    other_name: str
    other_school: str | None
    roommates: list[ApprovalOut]
    landlord: ApprovalOut | None
    landlord_company: str | None
    agreement: AgreementOut | None
    payments: list[PaymentOut]
    outcome_answered: bool
    steps: list[StepOut]
    created_at: datetime
    open: bool

    @computed_field
    @property
    def photos(self) -> list[PhotoOut]:
        """The matched room's illustrative photos (R-IMG-01)."""
        return room_photos(self.listing_id, self.neighborhood)

    @field_validator("payments", mode="before")
    @classmethod
    def _payments(cls, value: Any) -> Any:
        return [dict(zip(("kind", "amount", "status"), p)) if isinstance(p, tuple) else p for p in value]


class MessageOut(Out):
    id: int
    sender_name: str
    mine: bool
    text: str
    warning: str | None  # the off-platform warning, on the recipient's side only (root 13.2)
    at: datetime


# --- Landlord window --------------------------------------------------------------------------


class OwnershipDocumentOut(Out):
    """`queries.OwnershipDocumentView`: the landlord's own evidence (R-TRUST-04). Only the file's
    name: an uploaded file is never served back (web/CLAUDE.md 3.1)."""

    id: int
    kind: Literal["deed", "management_agreement"]
    kind_label: str
    file_name: str | None
    owner_name: str
    parcel_id: str
    record_owner: str | None
    status: Literal["pass", "fail", "pending"]
    reason: str
    next_step: str
    uploaded_at: datetime


class LandlordAccountOut(Out):
    """`queries.LandlordAccount`: the account panel, verified or not, with its evidence."""

    landlord_id: int
    company: str
    verified: bool
    reason: str
    next_step: str
    badge: str
    verified_via: Literal["deed", "management_agreement"] | None
    verified_at: datetime | None
    document: OwnershipDocumentOut | None
    caption: str
    blocked_listings: int
    trust: TrustChainOut  # the owner step


class QueueItemOut(Out):
    """`queries.QueueItem`. About a subletter: first name, school, dates, answers and match facts
    only (R-PRIV-01)."""

    approval_id: int
    kind: str  # "listing" or "subletter"
    requested_at: datetime
    remind_at: datetime
    expire_at: datetime
    reminded: bool
    listing: ListingOut
    sublessor_name: str
    sublessor_school: str | None
    sublessor_verified: bool
    match_id: int | None
    subletter_name: str | None
    subletter_school: str | None
    subletter_verified: bool
    their_start: date | None
    their_end: date | None
    sublet_start: date | None
    sublet_end: date | None
    covered_pct: int | None
    answers: dict[str, str] | None
    roommates_approved: list[str]
    matched_at: datetime | None
    tenant_confirmation: str | None  # a listing item: "Approving confirms {name} is your current tenant."
    subletter_trust: TrustChainOut | None  # a subletter item: that subletter's student step


class UnitOut(Out):
    listing_id: int
    neighborhood: str
    rent: int
    status: str
    status_text: str
    sublessor_name: str
    deal: str | None
    background: bool

    @computed_field
    @property
    def photos(self) -> list[PhotoOut]:
        """The unit's illustrative photos (R-IMG-01)."""
        return room_photos(self.listing_id, self.neighborhood)


# --- Admin window -----------------------------------------------------------------------------


class StaffItemOut(Out):
    id: int
    kind: str
    kind_label: str
    status: str
    status_label: str
    reasons: list[str]
    context: str
    text: str | None
    open: bool
    decided_by: Literal["clear_fraud", "approve_reject"]  # which two buttons the item takes


class SwitchesOut(Out):
    requested_mode: ModelMode
    force_fail: bool


class AudienceStatusOut(Out):
    user_id: int
    name: str
    n_swipes: int
    ready: bool


class ContrastSummaryOut(Out):
    summary: str
    warning: str | None
    gap_points: int
    a_room: str
    b_room: str
    b_rank: int | None
    b_of: int | None
    a_landlord: str | None


class RankRowOut(Out):
    listing_id: int
    neighborhood: str
    match_pct: int
    rank: int
    other_rank: int


class RankingOut(Out):
    before: list[RankRowOut]
    now: list[RankRowOut]
    left_out: int


class DealOptionOut(Out):
    match_id: int
    label: str
    move_in: datetime
    move_out: datetime
    moved_in: bool


class AddListingOut(BaseModel):
    """Demo Control's Add listing helper (F10): whether it already ran in this load."""

    added: bool
    sublessor_name: str
    landlord_company: str
    neighborhood: str
    rent: int
    start_date: date
    end_date: date


class DashboardRowOut(Out):
    label: str
    unit: str
    setup: int
    run: int
    total: int


class DashboardOut(Out):
    scenario: str | None
    funnel: list[DashboardRowOut]
    dropoffs: list[DashboardRowOut]
    market: list[DashboardRowOut]  # invites sent to posters outside Roomr (R-AGG-01)
    filled_before_move_out: int
    signed_listings: int
    live_listings: int
    median_days_to_signed: float | None
    setup_events: int
    run_events: int


# --- Market aggregation: Around Boston (web/CLAUDE.md 3.3, R-AGG-01) -------------------------


class ExternalCardOut(Out):
    """`aggregation.ExternalCard`: a room listed elsewhere, shown as room facts only (R-AGG-01,
    R-DATA-01): no link, title, original text, street address, post ID, coordinates or ZIP. It
    never enters a deck, never matches and has no chat."""

    key: str  # opaque ("ext-" + a hash), for the invite
    neighborhood: str
    room_type: str
    rent: int
    start_date: date | None  # null: the post gives no start date
    end_date: date | None  # null: open-ended, or not given
    dates_text: str
    beds: int | None
    baths: float | None
    facts: list[str]
    nearest_station: str | None
    transit_text: str | None
    seen_date: date | None
    seen_text: str  # "Seen Dec 1, 2026"
    sources: list[str]  # source badges ("Craigslist", "Tufts portal")
    original_post_note: str  # "Original post on {source} (link hidden in the demo)"
    badge: str  # "Unverified · not on Roomr" (amber)
    facts_badge: str  # a real post, shown as room facts only
    price_check: Literal["pass", "fail", "unknown"]
    price_reference_text: str | None
    price_flag: str | None  # the red chip: "Price far below area median: possible scam"
    price_flag_detail: str | None
    generated_description: str

    @computed_field
    @property
    def photos(self) -> list[PhotoOut]:
        """Illustrative photos keyed on the opaque entry key (R-IMG-01): never the poster's own
        photos, which belong to them (section 3.4)."""
        return room_photos(self.key, self.neighborhood)


class ExternalMatchOut(Out):
    """`aggregation.ExternalMatch`: a room elsewhere that passes the subletter's hard filters."""

    card: ExternalCardOut
    fit: float  # 0-1 from dates, price and commute only
    fit_pct: int
    fit_label: str  # "Fit on dates, price and commute only": never call it "match %"
    fit_parts: dict[str, float]
    date_overlap_frac: float
    warning: str | None  # partial date overlap
    commute_min: int
    commute_label: str
    under_budget: int
    invited: bool  # show "Invite sent: we'll let you know if they join"


class AroundBostonOut(Out):
    """`aggregation.AroundBoston`: the subletter window's Around Boston tab, and the count for the
    end of the deck and the no-match state (F10)."""

    has_request: bool
    count: int  # every entry, price-flagged ones included
    flagged: int  # entries flagged as possible scams (listed last)
    headline: str
    deck_end_text: str  # counts only rooms that pass the price check
    fit_label: str
    badge: str
    entries: list[ExternalMatchOut]


class SourceInfoOut(Out):
    key: str
    name: str
    short_name: str
    status: Literal["live", "planned"]  # planned sources never come with listings
    rows: int | None
    active_rows: int | None
    last_crawl: date | None
    note: str


class MarketCoverageOut(Out):
    """`aggregation.MarketCoverage`: the admin dashboard's Market coverage card (frozen snapshot of
    2026-12-01; nothing is scraped at runtime)."""

    snapshot_date: date
    total_rows: int
    rows_by_origin: dict[str, int]
    active_rows: int
    active_usable_rows: int
    active_priced_rows: int
    portal_cross_posts: int
    reposts_merged: int
    duplicates_merged: int
    active_entries: int
    on_roomr: int
    around_boston: int
    price_flagged: int
    sources: list[SourceInfoOut]
    planned_note: str


class ComparisonRowOut(Out):
    label: str
    roc_auc: float | None
    precision: float
    precision_se: float


class CurvePointOut(Out):
    k: int
    method: str
    mean: float
    se: float


class FactorOut(BaseModel):
    label: str
    importance: float


class ModelCardOut(Out):
    data_source: str
    data_note: str
    rows: dict[str, Any]
    evaluation: dict[str, Any]
    comparison: list[ComparisonRowOut]
    curve: list[CurvePointOut]
    curve_line: str  # queries.curve_line: never claims the hybrid ranks better (root 12.5)
    top_factors: dict[str, list[FactorOut]]
    limitations: list[str]
    snapshot_sha256: str

    @field_validator("top_factors", mode="before")
    @classmethod
    def _factors(cls, value: Any) -> Any:
        return {title: [dict(zip(("label", "importance"), f)) if isinstance(f, tuple) else f for f in rows]
                for title, rows in value.items()}


class DataNotesOut(Out):
    pool_rooms: int
    real_rooms: int
    synthetic_rooms: int
    dates_set: dict[str, int]


# --- Live stream (section 4.1) ----------------------------------------------------------------


class EventBriefOut(Out):
    id: int
    kind: str
    notify: list[int]


class ChangeOut(BaseModel):
    """One `change` message on `GET /api/stream`: the new `queries.change_signature()` and the
    events since the last one (kinds and notify lists only, so a window can toast what is
    addressed to its persona after fetching `/api/users/{id}/notifications`)."""

    generation: str | None
    scenario: str | None
    event_id: int | None
    reset: bool  # a scenario load erased the database (from the erase until its name is recorded):
    # drop every cached read; `events` is empty, since a preset's setup is never news
    initial: bool  # the first message on a (re)connection: compare it with the last signature the
    # window saw, and refetch if it differs (changes made while the stream was reconnecting)
    events: list[EventBriefOut]


# --- Request bodies ---------------------------------------------------------------------------

MAX_ID = 2**63 - 1  # SQLite's largest integer: a bigger id is malformed (422), not a server error
Id = Annotated[int, Field(ge=1, le=MAX_ID)]
PathId = Annotated[int, Path(ge=1, le=MAX_ID)]
QueryId = Annotated[int, Query(ge=1, le=MAX_ID)]
Days = Annotated[float, Field(ge=0, le=366, allow_inf_nan=False)]  # the demo clock moves forward only
Hours = Annotated[float, Field(ge=0, le=24 * 366, allow_inf_nan=False)]
Dollars = Annotated[int, Field(ge=0, le=1_000_000)]  # a monthly rent or budget (services refuse 0 where it matters)
Count = Annotated[int, Field(ge=0, le=100)]  # bedrooms
Baths = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Coordinate = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
# Strings: a hard ceiling against junk. The services keep their own, smaller limits with a
# refusal that says how long (R-UX-01), so these sit well above them.
Name = Annotated[str, Field(max_length=100)]  # first names, keys, neighborhoods, reasons
Email = Annotated[str, Field(max_length=254)]
Text = Annotated[str, Field(max_length=5_000)]  # chat, notes, listing text


class SignUpIn(BaseModel):
    role: Literal["sublessor", "subletter"]
    display_name: Name
    email: Email
    persona_key: Name | None = None


class VerifyIn(BaseModel):
    email: Email | None = None  # replaces the address first (a retry)


class TopPickIn(BaseModel):
    kind: Literal["subletter", "listing"]
    owner_id: Id
    target_id: Id


class AudienceIn(BaseModel):
    display_name: Name
    email: Email
    period_key: Name
    budget: Dollars
    work_area: Name
    answers: dict[Name, Name]
    needs_furnished: Name = "any"
    wants_private_bath: bool = False


class AnswersIn(BaseModel):
    answers: dict[Name, Name]


class RequestIn(BaseModel):
    start_date: date
    end_date: date
    budget: Dollars
    work_area: Name
    needs_furnished: Name = "any"
    wants_private_bath: bool = False
    needs_step_free: bool = False
    free_text: Text | None = None


class ListingSwipeIn(BaseModel):
    listing_id: Id
    liked: bool
    note: Text | None = None
    target_detail: Name | None = None
    pass_reason: Name | None = None


class HouseholdIn(BaseModel):
    """The household answers of a listing (root section 7). A missing answer is refused by the
    service with what to pick; "true"/"false" (the form-options values) become booleans."""

    bedtime: Name | None = None
    cleanliness: Name | None = None
    guests: Name | None = None
    noise: Name | None = None
    smoking_ok: bool | None = None
    pets_ok: bool | None = None


class ListingIn(BaseModel):
    landlord_id: Id | None
    neighborhood: Name
    rent: Dollars
    start_date: date
    end_date: date
    household: HouseholdIn
    roommate_names: list[Name] = Field(default_factory=list, max_length=20)
    room_type: Name = "private_room"
    zip_code: Name | None = None
    lat: Coordinate | None = None
    lon: Coordinate | None = None
    beds: Count | None = None
    baths: Baths | None = None
    furnished: bool = False
    laundry_in_unit: bool = False
    private_bath: bool = False
    step_free: bool = False
    elevator: bool = False
    listing_text: Text | None = None
    lease_end: date | None = None  # R-TRUST-05: the service refuses a missing one with what to do
    lease_file_name: Name | None = None  # the lease on file (simulated: only its name is kept)


class SublessorIn(BaseModel):
    sublessor_id: Id


class SubletterSwipeIn(BaseModel):
    sublessor_id: Id
    subletter_id: Id
    liked: bool
    note: Text | None = None
    pass_reason: Name | None = None


class ActorIn(BaseModel):
    user_id: Id


class MessageIn(BaseModel):
    sender_id: Id
    text: Text


class RoommateDecisionIn(BaseModel):
    approve: bool
    reason: Name | None = None


class OutcomeIn(BaseModel):
    user_id: Id
    worked_out: bool


class LandlordDecisionIn(BaseModel):
    landlord_user_id: Id
    approve: bool
    reason: Name | None = None


class ExternalInviteIn(BaseModel):
    external_key: Name  # an Around Boston entry's key


class StaffActorIn(BaseModel):
    actor_id: Id | None = None  # the staff persona (Pat), if the admin window picked one


class ScenarioIn(StaffActorIn):
    name: Name


class ContrastIn(StaffActorIn):
    subletter_id: Id


class AdvanceClockIn(StaffActorIn):
    days: Days = 0
    hours: Hours = 0


class JumpClockIn(StaffActorIn):
    match_id: Id
    to: Literal["move_in", "move_out"]


class ModelModeIn(StaffActorIn):
    mode: ModelMode


class ForceFailIn(StaffActorIn):
    on: bool


# Response model -> the core dataclass it mirrors (tests/test_schemas.py).
MIRRORS: list[tuple[type[BaseModel], type]] = [
    (TopBarOut, queries.TopBar),
    (PersonaOptionOut, queries.PersonaOption),
    (UserOut, queries.UserView),
    (NoteOut, queries.Note),
    (ListingOut, queries.ListingView),
    (LandlordOptionOut, queries.LandlordOption),
    (ReasonOut, matching.Reason),
    (ListingCardOut, matching.ListingCard),
    (SubletterCardOut, matching.SubletterCard),
    (ListingDeckOut, matching.Deck),
    (SubletterDeckOut, matching.Deck),
    (SpotlightOut, matching.Spotlight),
    (ContrastPeopleOut, queries.ContrastPeople),
    (RequestOut, queries.RequestView),
    (StepOut, queries.Step),
    (ApprovalOut, queries.ApprovalView),
    (AgreementOut, queries.AgreementView),
    (MatchOut, queries.MatchView),
    (MessageOut, queries.MessageView),
    (LandlordAccountOut, queries.LandlordAccount),
    (OwnershipDocumentOut, queries.OwnershipDocumentView),
    (TrustStepOut, trust.TrustStep),
    (TrustChainOut, trust.TrustChain),
    (QueueItemOut, queries.QueueItem),
    (UnitOut, queries.UnitView),
    (StaffItemOut, queries.StaffItemView),
    (SwitchesOut, queries.Switches),
    (AudienceStatusOut, queries.AudienceStatus),
    (ContrastSummaryOut, queries.ContrastSummary),
    (RankRowOut, matching.RankRow),
    (RankingOut, matching.RankingBeforeAfter),
    (DealOptionOut, queries.DealOption),
    (DashboardRowOut, queries.DashboardRow),
    (DashboardOut, queries.Dashboard),
    (ComparisonRowOut, queries.ComparisonRow),
    (CurvePointOut, queries.CurvePoint),
    (ModelCardOut, queries.ModelCardView),
    (DataNotesOut, queries.DataNotes),
    (EventBriefOut, queries.EventBrief),
    (ExternalCardOut, aggregation.ExternalCard),
    (ExternalMatchOut, aggregation.ExternalMatch),
    (AroundBostonOut, aggregation.AroundBoston),
    (SourceInfoOut, aggregation.SourceInfo),
    (MarketCoverageOut, aggregation.MarketCoverage),
    (PhotoOut, photos.Assigned),
]
