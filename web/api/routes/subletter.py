"""Subletter window (web/CLAUDE.md section 6.2): the New audience profile, the request and
answers, the swipe deck, Likes you and the waitlist. Decks come from `core/matching.py` (pure
reads, as in the Streamlit views); every change is one `core/services.py` call."""

from fastapi import APIRouter

from core import matching, queries, services
from core.models import Role
from routes.common import require_user, result
from schemas import (
    PathId,
    AnswersIn,
    AudienceIn,
    ListingCardOut,
    ListingDeckOut,
    ListingSwipeIn,
    RequestIn,
    RequestOut,
    ResultOut,
)

router = APIRouter(prefix="/api", tags=["subletter"])


@router.post("/audience", response_model=ResultOut)
def create_audience_profile(body: AudienceIn) -> ResultOut:
    """L2-L3: the live audience profile, from the form's allowed values only, then the school
    check. `data.user_id` is set whenever the profile was created, even if the check failed."""
    return result(services.create_audience_profile(
        body.display_name, body.email, period_key=body.period_key, budget=body.budget, work_area=body.work_area,
        answers=body.answers, needs_furnished=body.needs_furnished, wants_private_bath=body.wants_private_bath))


@router.get("/subletters/{user_id}/request", response_model=RequestOut | None)
def request(user_id: PathId) -> RequestOut | None:
    """The subletter's current request and answers (null without an active request). Budget and
    work area are private (R-PRIV-01): only the subletter's own window reads them."""
    require_user(user_id, Role.SUBLETTER)
    found = queries.request_for(user_id)
    return RequestOut.model_validate(found) if found is not None else None


@router.get("/subletters/{user_id}/answers", response_model=dict[str, str])
def answers(user_id: PathId) -> dict[str, str]:
    """The six saved answers, request or not (the request form starts from them)."""
    require_user(user_id, Role.SUBLETTER)
    return queries.answers_of(user_id)


@router.post("/subletters/{user_id}/answers", response_model=ResultOut)
def save_answers(user_id: PathId, body: AnswersIn) -> ResultOut:
    """The six fixed profile answers (root section 7)."""
    return result(services.save_answers(user_id, body.answers))


@router.post("/subletters/{user_id}/request", response_model=ResultOut)
def create_request(user_id: PathId, body: RequestIn) -> ResultOut:
    """A request (dates, budget, work area, needs); replaces the previous active one (F10's
    "widen your search" uses this too)."""
    return result(services.create_request(user_id, **body.model_dump()))


@router.get("/subletters/{user_id}/deck", response_model=ListingDeckOut)
def deck(user_id: PathId) -> ListingDeckOut:
    """The swipe deck (root 11.4): eligible live rooms, best match first, re-scored on every call,
    with the learning counter, the CF weight and the mode that ranked it (R-ML-01)."""
    require_user(user_id, Role.SUBLETTER)
    return ListingDeckOut.model_validate(matching.subletter_deck(user_id))


@router.post("/subletters/{user_id}/swipes", response_model=ResultOut)
def swipe(user_id: PathId, body: ListingSwipeIn) -> ResultOut:
    """♥ Like (optionally one detail and a note) or ✕ Pass (optionally a reason). A like back
    makes a match (`data.matched`, R-MATCH-01)."""
    return result(services.swipe_listing(user_id, body.listing_id, liked=body.liked, note=body.note,
                                         target_detail=body.target_detail, pass_reason=body.pass_reason))


@router.get("/subletters/{user_id}/likes", response_model=list[ListingCardOut])
def likes(user_id: PathId) -> list[ListingCardOut]:
    """Likes you: rooms whose household liked this profile, best match first."""
    require_user(user_id, Role.SUBLETTER)
    return [ListingCardOut.model_validate(c) for c in matching.likes_you_subletter(user_id)]


@router.post("/subletters/{user_id}/waitlist", response_model=ResultOut)
def join_waitlist(user_id: PathId) -> ResultOut:
    """F10: no room fits yet; alert this subletter when a new room that fits goes live."""
    return result(services.join_waitlist(user_id))
