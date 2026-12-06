"""Landlord window (web/CLAUDE.md section 6.4): the account panel, the approval queue with its two
kinds of item, the units, and Approve / Reject (R-TRUST-01, R-TRUST-03)."""

from fastapi import APIRouter

from core import queries, services
from core.models import Role
from routes.common import ApiNotFound, require_user, result
from schemas import PathId, LandlordAccountOut, LandlordDecisionIn, QueueItemOut, ResultOut, UnitOut

router = APIRouter(prefix="/api", tags=["landlord"])


@router.get("/landlords/{user_id}/account", response_model=LandlordAccountOut)
def account(user_id: PathId) -> LandlordAccountOut:
    """The account badge: verified or not, with the reason and what to do next (R-UX-01)."""
    found = queries.landlord_account(user_id)
    if found is None:
        raise ApiNotFound(f"No landlord with id {user_id}.")
    return LandlordAccountOut.model_validate(found)


@router.get("/landlords/{user_id}/queue", response_model=list[QueueItemOut])
def queue(user_id: PathId) -> list[QueueItemOut]:
    """Listings and subletters waiting for this landlord, oldest first. About a subletter: first
    name, school, dates, answers and match facts only (R-PRIV-01)."""
    require_user(user_id, Role.LANDLORD)
    return [QueueItemOut.model_validate(i) for i in queries.landlord_queue(user_id)]


@router.get("/landlords/{user_id}/units", response_model=list[UnitOut])
def units(user_id: PathId) -> list[UnitOut]:
    """This landlord's units and their current deals (background units flagged)."""
    require_user(user_id, Role.LANDLORD)
    return [UnitOut.model_validate(u) for u in queries.landlord_units(user_id)]


@router.post("/landlord-approvals/{approval_id}/listing", response_model=ResultOut)
def decide_listing(approval_id: PathId, body: LandlordDecisionIn) -> ResultOut:
    """A queue item of kind "listing": **Approve** (it goes live) or **Reject** with a reason."""
    return result(services.landlord_decide_listing(approval_id, body.landlord_user_id, approve=body.approve,
                                                   reason=body.reason))


@router.post("/landlord-approvals/{approval_id}/subletter", response_model=ResultOut)
def decide_subletter(approval_id: PathId, body: LandlordDecisionIn) -> ResultOut:
    """A queue item of kind "subletter": **Approve** this subletter for the unit (the room goes on
    hold and the agreement is created) or **Reject** with a reason (R-TRUST-03, R-HOLD-01)."""
    return result(services.landlord_decide_match(approval_id, body.landlord_user_id, approve=body.approve,
                                                 reason=body.reason))
