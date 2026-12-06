"""Matches, chat and the deal steps both student windows share (web/CLAUDE.md sections 6.2-6.3):
propose, roommate approvals, sign, pay, move-in, room checked, the outcome question, withdraw."""

from fastapi import APIRouter

from core import queries, services
from routes.common import ApiNotFound, result
from schemas import PathId, QueryId, ActorIn, MessageIn, MessageOut, OutcomeIn, ResultOut, RoommateDecisionIn

router = APIRouter(prefix="/api", tags=["matches"])


@router.get("/matches/{match_id}/messages", response_model=list[MessageOut])
def messages(match_id: PathId, viewer_id: QueryId) -> list[MessageOut]:
    """The chat of a match the viewer is part of; anyone else gets a 404 (R-MATCH-01: chat opens
    only after a match, and only for its two people)."""
    if not any(m.id == match_id for m in queries.matches_for(viewer_id)):
        raise ApiNotFound(f"No chat {match_id} for user {viewer_id}.", "Open a chat from your matches.")
    return [MessageOut.model_validate(m) for m in queries.messages(match_id, viewer_id)]


@router.post("/matches/{match_id}/messages", response_model=ResultOut)
def send_message(match_id: PathId, body: MessageIn) -> ResultOut:
    """Send a chat message. Off-platform payment requests are flagged and shown with a warning on
    the recipient's side (R-PAY-01, R-FLAG-01)."""
    return result(services.send_message(match_id, body.sender_id, body.text))


@router.post("/matches/{match_id}/propose", response_model=ResultOut)
def propose(match_id: PathId, body: ActorIn) -> ResultOut:
    """**Propose sublet** (sublessor): every remaining roommate must approve (R-ROOM-01); a held
    room refuses (R-HOLD-01, F8)."""
    return result(services.propose_sublet(match_id, body.user_id))


@router.post("/roommate-approvals/{approval_id}", response_model=ResultOut)
def roommate_decide(approval_id: PathId, body: RoommateDecisionIn) -> ResultOut:
    """One roommate's simulated answer; any rejection cancels the match (R-ROOM-01, F7)."""
    return result(services.roommate_decide(approval_id, approve=body.approve, reason=body.reason))


@router.post("/matches/{match_id}/sign", response_model=ResultOut)
def sign(match_id: PathId, body: ActorIn) -> ResultOut:
    """**Sign** the agreement, after the landlord approved this subletter (R-TRUST-03)."""
    return result(services.sign_agreement(match_id, body.user_id))


@router.post("/matches/{match_id}/pay", response_model=ResultOut)
def pay(match_id: PathId, body: ActorIn) -> ResultOut:
    """**Pay first month + deposit (simulated)**: held on the platform until move-in (R-PAY-01)."""
    return result(services.pay(match_id, body.user_id))


@router.post("/matches/{match_id}/move-in", response_model=ResultOut)
def move_in(match_id: PathId, body: ActorIn) -> ResultOut:
    """**Confirm move-in** (subletter): the first month goes to the sublessor."""
    return result(services.confirm_move_in(match_id, body.user_id))


@router.post("/matches/{match_id}/room-checked", response_model=ResultOut)
def room_checked(match_id: PathId, body: ActorIn) -> ResultOut:
    """**Room checked** at move-out (sublessor): the deposit goes back and the deal completes."""
    return result(services.room_checked(match_id, body.user_id))


@router.post("/matches/{match_id}/outcome", response_model=ResultOut)
def outcome(match_id: PathId, body: OutcomeIn) -> ResultOut:
    """The "Did it work out?" answer, once per side, after move-in."""
    return result(services.record_outcome(match_id, body.user_id, worked_out=body.worked_out))


@router.post("/matches/{match_id}/withdraw", response_model=ResultOut)
def withdraw(match_id: PathId, body: ActorIn) -> ResultOut:
    """Either side cancels a deal before signing; a held room goes live again."""
    return result(services.withdraw(match_id, body.user_id))
