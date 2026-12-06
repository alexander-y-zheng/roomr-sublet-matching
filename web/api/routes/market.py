"""Market aggregation, "Around Boston" (web/CLAUDE.md section 3.3, R-AGG-01): rooms the scrapers
found elsewhere, shown as external, unverified listings (room facts only, R-DATA-01), the invite to
their posters, and the admin's Market coverage card. Reads come from `core/aggregation.py` (pure
reads over the frozen snapshot); the invite is one `core/services.py` call."""

from fastapi import APIRouter

from core import aggregation, services
from core.models import Role
from core.snapshot import SnapshotError
from routes.common import ApiNotFound, require_user, result
from schemas import AroundBostonOut, ExternalInviteIn, MarketCoverageOut, PathId, ResultOut

router = APIRouter(prefix="/api", tags=["market"])

NO_MARKET_DATA = ("The scraped market data isn't available on this machine.",
                  "Put the frozen snapshot in demo/data_frozen/ (check FROZEN.md), then run "
                  "`python -m ml.generate_training_data` in demo/.")


@router.get("/subletters/{user_id}/around-boston", response_model=AroundBostonOut)
def around_boston(user_id: PathId) -> AroundBostonOut:
    """The Around Boston tab: rooms elsewhere that fit the subletter's dates, budget and step-free
    need, best fit first and price-flagged ones last, with the count the end of the deck and the
    no-match state show. Never a deck, never a match, never a chat (R-AGG-01)."""
    require_user(user_id, Role.SUBLETTER)
    try:
        return AroundBostonOut.model_validate(aggregation.around_boston(user_id))
    except (SnapshotError, FileNotFoundError):
        raise ApiNotFound(*NO_MARKET_DATA) from None


@router.post("/subletters/{user_id}/external-invites", response_model=ResultOut)
def invite_external_poster(user_id: PathId, body: ExternalInviteIn) -> ResultOut:
    """**Ask them to join Roomr**: logs `external_invite_sent` once per (subletter, room); no
    contact details exist or are used. A repeat answers ok with `data.already_sent`."""
    return result(services.invite_external_poster(user_id, body.external_key))


@router.get("/market/coverage", response_model=MarketCoverageOut)
def market_coverage() -> MarketCoverageOut:
    """The Market coverage card: rows scraped, active and usable, duplicates merged, scams caught by
    the price check, and the sources (live with their last crawl, planned with how they'd connect)."""
    try:
        return MarketCoverageOut.model_validate(aggregation.market_coverage())
    except (SnapshotError, FileNotFoundError):
        raise ApiNotFound(*NO_MARKET_DATA) from None
