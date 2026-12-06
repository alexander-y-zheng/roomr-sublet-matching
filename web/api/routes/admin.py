"""Admin window, Demo Control (web/CLAUDE.md section 6.5): the scenario loader, live controls
(contrast pair, ranking before/after), the demo clock, the switches, Add listing, staff review,
the dashboard and the model card. Every control acts as the staff persona when one is given."""

from fastapi import APIRouter

from core import matching, queries, services
from core.models import Role
from routes.common import ApiNotFound, require_user, result, staff_actor
from schemas import (
    PathId,
    QueryId,
    AddListingOut,
    AdvanceClockIn,
    AudienceStatusOut,
    ContrastIn,
    ContrastSummaryOut,
    DashboardOut,
    DataNotesOut,
    DealOptionOut,
    ForceFailIn,
    JumpClockIn,
    ModelCardOut,
    ModelModeIn,
    RankingOut,
    ResultOut,
    ScenarioIn,
    StaffActorIn,
    StaffItemOut,
    SwitchesOut,
)
from seed import cast

router = APIRouter(prefix="/api", tags=["admin"])


@router.post("/admin/scenario", response_model=ResultOut)
def load_scenario(body: ScenarioIn) -> ResultOut:
    """**Load scenario** → **Yes, erase and load**: erase the database and build the preset. Open
    windows follow its suggested personas through the live stream (root 15.4)."""
    return result(services.load_scenario(body.name, staff_actor(body.actor_id)))


@router.get("/admin/audience", response_model=AudienceStatusOut | None)
def audience() -> AudienceStatusOut | None:
    """The audience profile, its swipe count, and whether it can be compared (null before one)."""
    found = queries.audience_status()
    return AudienceStatusOut.model_validate(found) if found is not None else None


@router.post("/admin/contrast-pair", response_model=ResultOut)
def pick_contrast_pair(body: ContrastIn) -> ResultOut:
    """**Pick contrast pair** (L7, root 11.6): saves A and B and moves the sublessor and landlord
    windows to A's people."""
    return result(services.save_contrast_pair(body.subletter_id, staff_actor(body.actor_id)))


@router.get("/admin/contrast", response_model=ContrastSummaryOut | None)
def contrast() -> ContrastSummaryOut | None:
    """The saved pair: "A: {name}, {x}% · B: {name}, {y}%" and a warning when the gap is small."""
    found = queries.contrast_summary()
    return ContrastSummaryOut.model_validate(found) if found is not None else None


@router.get("/admin/ranking", response_model=RankingOut)
def ranking(user_id: QueryId) -> RankingOut:
    """**Show ranking before/after swipes** (L6): the rooms still in the deck, top 5 at 0 swipes
    (content only) and top 5 now, each with its move."""
    require_user(user_id, Role.SUBLETTER)
    return RankingOut.model_validate(matching.ranking_before_after(user_id))


@router.get("/admin/clock-deals", response_model=list[DealOptionOut])
def clock_deals() -> list[DealOptionOut]:
    """The Deal select: open deals with an agreement, most recently updated first."""
    return [DealOptionOut.model_validate(d) for d in queries.clock_deals()]


@router.post("/admin/clock/advance", response_model=ResultOut)
def advance_clock(body: AdvanceClockIn) -> ResultOut:
    """**+1 day** / **+72 hours**: move the demo clock and run what fell due (R-TRUST-03)."""
    return result(services.advance_clock(days=body.days, hours=body.hours, actor_id=staff_actor(body.actor_id)))


@router.post("/admin/clock/jump", response_model=ResultOut)
def jump_clock(body: JumpClockIn) -> ResultOut:
    """**Jump to move-in** / **Jump to move-out** for the picked deal (move-out waits for move-in)."""
    return result(services.jump_clock(body.match_id, body.to, actor_id=staff_actor(body.actor_id)))


@router.get("/admin/switches", response_model=SwitchesOut)
def switches() -> SwitchesOut:
    """The ranking mode Demo Control asked for and the force-fail switch (the top bar shows the
    mode that actually ranks)."""
    return SwitchesOut.model_validate(queries.switches())


@router.post("/admin/model-mode", response_model=ResultOut)
def set_model_mode(body: ModelModeIn) -> ResultOut:
    """Ranking mode: hybrid / content / rules (R-ML-01, F11)."""
    return result(services.set_model_mode(body.mode, staff_actor(body.actor_id)))


@router.post("/admin/force-fail", response_model=ResultOut)
def set_force_fail(body: ForceFailIn) -> ResultOut:
    """Force the school-email check to fail (root section 10)."""
    return result(services.set_force_fail(body.on, staff_actor(body.actor_id)))


def _add_listing_status() -> AddListingOut:
    room = cast.ADD_LISTING_ROOM
    owner = queries.user_by_persona(room.sublessor)
    return AddListingOut(added=owner is not None and bool(queries.listings_of(owner)),
                         sublessor_name=cast.sublessor(room.sublessor).name,
                         landlord_company=cast.landlord(room.landlord).company, neighborhood=room.neighborhood,
                         rent=room.rent, start_date=room.start, end_date=room.end)


@router.get("/admin/add-listing", response_model=AddListingOut)
def add_listing_status() -> AddListingOut:
    """Whether **Add listing** (F10) already ran in this load, and which room it lists."""
    return _add_listing_status()


@router.post("/admin/add-listing", response_model=ResultOut)
def add_listing(body: StaffActorIn) -> ResultOut:
    """**Add listing** (F10): Elena's room goes live and alerts the waitlist; once per load."""
    return result(services.add_demo_listing(staff_actor(body.actor_id)))


@router.get("/admin/staff-queue", response_model=list[StaffItemOut])
def staff_queue() -> list[StaffItemOut]:
    """Flagged listings, chat messages, like notes and ownership reviews, open ones first (root
    13.2); `decided_by` says which buttons an item takes."""
    return [StaffItemOut.model_validate(i) for i in queries.staff_queue()]


@router.post("/staff-items/{item_id}/clear", response_model=ResultOut)
def clear(item_id: PathId, body: StaffActorIn) -> ResultOut:
    """**Clear**: nothing wrong; a never-approved listing goes on to its landlord (root 13.2)."""
    return result(services.clear_staff_item(item_id, staff_actor(body.actor_id)))


@router.post("/staff-items/{item_id}/confirm-fraud", response_model=ResultOut)
def confirm_fraud(item_id: PathId, body: StaffActorIn) -> ResultOut:
    """**Confirm fraud**: remove the listing or cancel the match, returning held money (R-FLAG-01)."""
    return result(services.confirm_fraud(item_id, staff_actor(body.actor_id)))


@router.post("/staff-items/{item_id}/approve-ownership", response_model=ResultOut)
def approve_ownership(item_id: PathId, body: StaffActorIn) -> ResultOut:
    """**Approve** an ownership review: the landlord is verified the same way a passed check
    verifies it, and its blocked listings move to its queue (R-TRUST-04)."""
    return result(services.approve_ownership_review(item_id, staff_actor(body.actor_id)))


@router.post("/staff-items/{item_id}/reject-ownership", response_model=ResultOut)
def reject_ownership(item_id: PathId, body: StaffActorIn) -> ResultOut:
    """**Reject** an ownership review: the document fails and the landlord is told what to upload."""
    return result(services.reject_ownership_review(item_id, staff_actor(body.actor_id)))


@router.get("/admin/dashboard", response_model=DashboardOut)
def dashboard() -> DashboardOut:
    """The dashboard, computed from events only (R-LOG-01)."""
    return DashboardOut.model_validate(queries.dashboard())


@router.get("/admin/model-card", response_model=ModelCardOut)
def model_card() -> ModelCardOut:
    """The shipped model card (root 12.5); its `curve_line` never claims the hybrid ranks better."""
    card = queries.model_card()
    if card is None:
        raise ApiNotFound("The model card file is missing or unreadable.",
                          "Run python -m ml.train from demo/ to write models/model_card.json.")
    return ModelCardOut.model_validate(card)


@router.get("/admin/data-notes", response_model=DataNotesOut)
def data_notes() -> DataNotesOut:
    """Notes from the data card: real and synthetic pool rooms, dates set for the demo per period."""
    return DataNotesOut.model_validate(queries.data_notes())
