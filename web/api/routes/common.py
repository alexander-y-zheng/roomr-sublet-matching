"""Helpers every route module shares: the POST result shape and the 404 for an id that names
nothing (web/CLAUDE.md section 4.1: 4xx only for malformed requests, such as bad ids)."""

from core import queries, services
from core.models import Role
from schemas import ResultOut


class ApiNotFound(Exception):
    """An id in the path names nothing of the expected kind: 404 with the refusal shape."""

    def __init__(self, message: str, next_step: str = "Reload the window, or pick another persona under Acting as."):
        super().__init__(message)
        self.message = message
        self.next_step = next_step


def result(r: services.Result) -> ResultOut:
    return ResultOut.from_core(r)


def require_user(user_id: int, role: Role | None = None) -> queries.UserView:
    """The user, or a 404 when the id names nobody (or someone with another role)."""
    found = queries.user(user_id)
    if found is None or (role is not None and found.role != role.value):
        kind = role.value if role is not None else "user"
        raise ApiNotFound(f"No {kind} with id {user_id}.")
    return found


def require_listing(listing_id: int) -> queries.ListingView:
    found = queries.listing_view(listing_id)
    if found is None:
        raise ApiNotFound(f"No listing with id {listing_id}.")
    return found


def staff_actor(actor_id: int | None) -> int | None:
    """The staff persona acting in the admin window, or None. An id that names no staff user is a
    404 (the services log the actor on every event, and an unknown one would fail its foreign key)."""
    if actor_id is not None:
        require_user(actor_id, Role.STAFF)
    return actor_id
