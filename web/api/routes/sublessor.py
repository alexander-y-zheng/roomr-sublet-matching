"""Sublessor window (web/CLAUDE.md section 6.3): listings and their status cards, the listing form
(landlords, the suggested price), the household's deck, Likes you, the audience spotlight and the
contrast-pair buttons."""

from fastapi import APIRouter, Query

from core import matching, queries, services
from core.models import Role
from routes.common import ApiNotFound, require_listing, require_user, result
from schemas import (
    PathId,
    ContrastPeopleOut,
    LandlordOptionOut,
    ListingIn,
    ListingOut,
    PriceSuggestionOut,
    ResultOut,
    SpotlightOut,
    SubletterCardOut,
    SubletterDeckOut,
    SubletterSwipeIn,
    SublessorIn,
)

router = APIRouter(prefix="/api", tags=["sublessor"])


@router.get("/sublessors/{user_id}/listings", response_model=list[ListingOut])
def listings(user_id: PathId) -> list[ListingOut]:
    """This sublessor's listings, each with its status card text (R-UX-01)."""
    require_user(user_id, Role.SUBLESSOR)
    return [ListingOut.model_validate(l) for l in queries.listings_of(user_id)]


@router.post("/sublessors/{user_id}/listings", response_model=ResultOut)
def create_listing(user_id: PathId, body: ListingIn) -> ResultOut:
    """Create and submit a listing: red flags first (R-FLAG-01), then the landlord check
    (R-TRUST-01). The rent is the sublessor's own (R-PRICE-01)."""
    if body.landlord_id is not None and body.landlord_id not in {l.landlord_id for l in queries.landlords()}:
        raise ApiNotFound(f"No landlord with id {body.landlord_id}.", "Pick a landlord from the list.")
    fields = body.model_dump(exclude={"landlord_id"})  # household: a plain dict of its answers
    return result(services.create_listing(user_id, body.landlord_id, **fields))


@router.get("/landlords", response_model=list[LandlordOptionOut])
def landlords() -> list[LandlordOptionOut]:
    """The landlord accounts the listing form offers."""
    return [LandlordOptionOut.model_validate(l) for l in queries.landlords()]


@router.get("/price-suggestion", response_model=PriceSuggestionOut)
def price_suggestion(room_type: str = Query(...), neighborhood: str = Query(...),
                     zip_code: str = Query(..., alias="zip")) -> PriceSuggestionOut:
    """The price reference (R-PRICE-01: advice only); `text` is null when there is none."""
    return PriceSuggestionOut(text=queries.price_suggestion(room_type, neighborhood, zip_code))


@router.get("/listings/{listing_id}", response_model=ListingOut)
def listing(listing_id: PathId) -> ListingOut:
    return ListingOut.model_validate(require_listing(listing_id))


@router.post("/listings/{listing_id}/resend", response_model=ResultOut)
def resend(listing_id: PathId, body: SublessorIn) -> ResultOut:
    """R-TRUST-03: resend a listing whose approval timed out, or recheck a blocked one."""
    return result(services.resend_listing_approval(listing_id, body.sublessor_id))


@router.get("/listings/{listing_id}/deck", response_model=SubletterDeckOut)
def deck(listing_id: PathId) -> SubletterDeckOut:
    """Swipe subletters: this household's deck, best match first (root 11.4)."""
    require_listing(listing_id)
    return SubletterDeckOut.model_validate(matching.sublessor_deck(listing_id))


@router.get("/listings/{listing_id}/likes", response_model=list[SubletterCardOut])
def likes(listing_id: PathId) -> list[SubletterCardOut]:
    """Likes you: subletters who liked this room, best match first."""
    require_listing(listing_id)
    return [SubletterCardOut.model_validate(c) for c in matching.likes_you_listing(listing_id)]


@router.get("/listings/{listing_id}/spotlight", response_model=SpotlightOut | None)
def spotlight(listing_id: PathId) -> SpotlightOut | None:
    """L8-L9: the audience profile's match % and rank for this room (null without a profile)."""
    require_listing(listing_id)
    found = matching.spotlight(listing_id)
    return SpotlightOut.model_validate(found) if found is not None else None


@router.post("/listings/{listing_id}/swipes", response_model=ResultOut)
def swipe(listing_id: PathId, body: SubletterSwipeIn) -> ResultOut:
    """The household (through the sublessor) likes or passes a subletter for this room."""
    return result(services.swipe_subletter(body.sublessor_id, listing_id, body.subletter_id, liked=body.liked,
                                           note=body.note, pass_reason=body.pass_reason))


@router.get("/contrast-people", response_model=ContrastPeopleOut | None)
def contrast_people() -> ContrastPeopleOut | None:
    """The contrast pair's rooms and sublessors, for **View as strong match (A)** and **View as
    weak match (B)** (null before a pick)."""
    found = queries.contrast_people()
    return ContrastPeopleOut.model_validate(found) if found is not None else None
