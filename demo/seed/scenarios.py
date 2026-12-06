"""Scenario presets (CLAUDE.md section 15.4): `load_scenario(name)`.

Each load:
1. resets the database (rebuilding the schema if models.py changed, `db.reset_db`);
2. creates the cast landlords and the staff persona through core/services.py, each landlord
   verified (or not) by submitting its ownership document (R-TRUST-04, web/CLAUDE.md 3.1);
3. loads the background population (seed/population.py, one `population_loaded` event);
4. builds the preset's state through core/services.py, so every step writes its events;
5. saves the scenario name and the suggested personas (`services.record_scenario`).

Every step happens at DEMO_START (2026-12-08 09:00); the clock never moves during a load, so F3's
landlord request is made at clock time. Loads are deterministic: the same ids and rows every time
(only the `reset_generation` setting differs, by design). Each preset holds only the cast its
section 16 line needs, plus the landlords and staff (step 6 decision 5): extra cast listings would
enter the decks. The openers appear only in LIVE and LIVE_BACKUP.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlmodel import select

from core import config, db, matching, services
from core.models import Approval, ApprovalDecision, ApproverKind, Landlord, LandlordResponse, Listing, Role, User
from seed import cast
from seed.population import PopulationIds, load_population


class ScenarioError(RuntimeError):
    """A preset step was refused: the preset no longer matches the rules or the data."""


def _ok(result: services.Result, step: str) -> services.Result:
    if not result.ok:
        raise ScenarioError(f"{step}: {result.message} {result.next_step}".strip())
    return result


@dataclass
class Build:
    """The ids a preset creates, by persona key (people) and listing key (rooms)."""

    users: dict[str, int] = field(default_factory=dict)
    landlords: dict[str, int] = field(default_factory=dict)  # persona -> landlord id
    listings: dict[str, int] = field(default_factory=dict)
    approvals: dict[str, int] = field(default_factory=dict)  # listing key -> pending approval id
    matches: dict[str, int] = field(default_factory=dict)  # "<subletter>:<listing key>" -> match id
    population: PopulationIds | None = None
    suggested: dict[Role, str] = field(default_factory=dict)

    # --- people ---

    def landlord_user(self, key: str) -> int:
        return self.users[key]

    def sublessor(self, key: str) -> int:
        if key not in self.users:
            p = cast.sublessor(key)
            uid = _ok(services.sign_up(Role.SUBLESSOR, p.name, p.email, persona_key=p.key), f"sign up {key}").data["user_id"]
            _ok(services.verify_school_email(uid), f"verify {key}")
            self.users[key] = uid
        return self.users[key]

    def subletter(self, key: str, *, verify: bool = True) -> int:
        if key not in self.users:
            f = cast.subletter(key)
            uid = _ok(services.sign_up(Role.SUBLETTER, f.name, f.email, persona_key=f.key), f"sign up {key}").data["user_id"]
            if verify:
                _ok(services.verify_school_email(uid), f"verify {key}")
            _ok(services.save_answers(uid, f.answers), f"answers {key}")
            _ok(services.create_request(uid, start_date=f.start, end_date=f.end, budget=f.budget,
                                        work_area=f.work_area, needs_furnished=f.needs_furnished,
                                        wants_private_bath=f.wants_private_bath, needs_step_free=f.needs_step_free),
                f"request {key}")
            self.users[key] = uid
        return self.users[key]

    # --- listings ---

    def submit(self, key: str) -> services.Result:
        """Create and submit a cast listing; returns the service's result (flagged and blocked
        listings are refusals, which some presets expect)."""
        facts = cast.listing(key)
        r = services.create_listing(self.sublessor(facts.sublessor), self.landlords[facts.landlord], **facts.form())
        if "listing_id" not in r.data:
            raise ScenarioError(f"submit {key}: {r.message}")
        self.listings[key] = r.data["listing_id"]
        if r.data.get("approval_id"):
            self.approvals[key] = r.data["approval_id"]
        return r

    def submit_pending(self, key: str) -> int:
        r = _ok(self.submit(key), f"submit {key}")
        return r.data["listing_id"]

    def approve_listing(self, key: str) -> None:
        facts = cast.listing(key)
        _ok(services.landlord_decide_listing(self.approvals.pop(key), self.landlord_user(facts.landlord), approve=True),
            f"approve {key}")

    def live(self, key: str) -> int:
        self.submit_pending(key)
        self.approve_listing(key)
        return self.listings[key]

    # --- deals ---

    def like_room(self, subletter: str, key: str, *, note: bool = False) -> services.Result:
        text = cast.subletter(subletter).note if note else None
        return _ok(services.swipe_listing(self.users[subletter], self.listings[key], liked=True, note=text),
                   f"{subletter} likes {key}")

    def like_subletter(self, key: str, subletter: str) -> services.Result:
        facts = cast.listing(key)
        return _ok(services.swipe_subletter(self.users[facts.sublessor], self.listings[key], self.users[subletter],
                                            liked=True), f"{facts.sublessor} likes {subletter}")

    def match(self, subletter: str, key: str, *, note: bool = False) -> int:
        self.like_room(subletter, key, note=note)
        r = self.like_subletter(key, subletter)
        if not r.data.get("matched"):
            raise ScenarioError(f"{subletter} and {key} did not match")
        self.matches[f"{subletter}:{key}"] = r.data["match_id"]
        return r.data["match_id"]

    def propose(self, subletter: str, key: str) -> int:
        match_id = self.matches[f"{subletter}:{key}"]
        _ok(services.propose_sublet(match_id, self.users[cast.listing(key).sublessor]), f"propose {subletter} {key}")
        return match_id

    def roommates_approve(self, match_id: int) -> int:
        """Every roommate approves; returns the landlord approval the last one triggered."""
        with db.session_scope() as s:
            pending = list(s.exec(select(Approval.id).where(Approval.match_id == match_id,
                                                            Approval.approver_kind == ApproverKind.ROOMMATE.value,
                                                            Approval.decision == ApprovalDecision.PENDING.value)
                                  .order_by(Approval.id)))
        for approval_id in pending:
            _ok(services.roommate_decide(approval_id, approve=True), f"roommate approves match {match_id}")
        return landlord_approval_id(match_id)

    def landlord_approves_subletter(self, key: str, match_id: int) -> None:
        _ok(services.landlord_decide_match(landlord_approval_id(match_id), self.landlord_user(cast.listing(key).landlord),
                                           approve=True), f"landlord approves match {match_id}")

    def chat(self, match_id: int, sender: str, text: str) -> None:
        _ok(services.send_message(match_id, self.users[sender], text), f"{sender} chats")


def landlord_approval_id(match_id: int) -> int:
    """The pending landlord approval for a match (R-TRUST-03)."""
    with db.session_scope() as s:
        approval_id = s.exec(select(Approval.id).where(Approval.match_id == match_id,
                                                       Approval.approver_kind == ApproverKind.LANDLORD.value,
                                                       Approval.decision == ApprovalDecision.PENDING.value)).first()
    if approval_id is None:
        raise ScenarioError(f"match {match_id} has no pending landlord approval")
    return approval_id


# --- Presets (section 15.4) ---------------------------------------------------------------------


def _signup(key: str) -> str:
    return f"{config.SUGGEST_SIGNUP_PREFIX}{key}"


def _live(b: Build) -> None:
    for opener in cast.OPENERS:
        b.submit_pending(opener.key)
    b.suggested = {Role.SUBLETTER: config.SUGGEST_NEW_AUDIENCE, Role.LANDLORD: str(b.landlord_user("northline"))}


def _live_backup(b: Build) -> None:
    _live(b)
    *approved, rejected = cast.OPENERS
    for opener in approved:
        b.approve_listing(opener.key)
    _ok(services.landlord_decide_listing(b.approvals.pop(rejected.key), b.landlord_user("northline"), approve=False,
                                         reason=cast.OPENER_REJECT_REASON), "reject opener")
    quinn = _ok(services.create_audience_profile(**cast.QUINN), "Quinn").data["user_id"]
    b.users["quinn"] = quinn
    # Quinn swipes the deck's top card each time. One deck build serves all 8 swipes: only the CF
    # part of the scores moves with Quinn's own swipes (matching.DeckOrder), so the load stays
    # under SCENARIO_LOAD_MAX_SECONDS without changing which cards are swiped.
    order = matching.deck_order(quinn)
    if order is None:
        raise ScenarioError("Quinn has no deck")
    for choice in cast.LIVE_BACKUP_SWIPES:
        top = order.top()
        if top is None:
            raise ScenarioError("Quinn ran out of cards")
        _ok(services.swipe_listing(quinn, top, liked=(choice == "L")), "Quinn swipes")
    _ok(services.save_contrast_pair(quinn), "contrast pair")  # suggests A's sublessor and A's landlord
    b.suggested = {Role.SUBLETTER: str(quinn)}


def _main(b: Build) -> None:
    b.suggested = {Role.SUBLESSOR: _signup("maya"), Role.SUBLETTER: _signup("leo"),
                   Role.LANDLORD: str(b.landlord_user("northline"))}


def _maya_and_leo(b: Build) -> None:
    b.live("maya_room")
    b.subletter("leo")
    b.suggested = {Role.SUBLESSOR: str(b.users["maya"]), Role.SUBLETTER: str(b.users["leo"]),
                   Role.LANDLORD: str(b.landlord_user("northline"))}


def _after_match(b: Build) -> None:
    _maya_and_leo(b)
    match_id = b.match("leo", "maya_room", note=True)
    for sender, text in cast.AFTER_MATCH_CHAT:
        b.chat(match_id, sender, text)


def _f1(b: Build) -> None:
    b.suggested = {Role.SUBLETTER: _signup("alex")}


def _f2(b: Build) -> None:
    b.submit_pending("maya_room")
    b.suggested = {Role.SUBLESSOR: str(b.users["maya"]), Role.LANDLORD: str(b.landlord_user("northline"))}


def _f3(b: Build) -> None:
    _maya_and_leo(b)
    b.match("leo", "maya_room", note=True)
    b.roommates_approve(b.propose("leo", "maya_room"))  # the landlord request is made now, at clock time


def _f4(b: Build) -> None:
    b.submit("riley_studio")  # flagged: price and off-platform payment (R-FLAG-01)
    b.subletter("leo")
    b.suggested = {Role.SUBLESSOR: str(b.users["riley"]), Role.SUBLETTER: str(b.users["leo"])}


def _f5(b: Build) -> None:
    b.submit("riley_studio")
    b.live("riley_room")
    b.subletter("leo")
    match_id = b.match("leo", "riley_room")
    b.chat(match_id, *cast.F5_OPENING_MESSAGE)
    b.suggested = {Role.SUBLESSOR: str(b.users["riley"]), Role.SUBLETTER: str(b.users["leo"])}


def _f6(b: Build) -> None:
    b.submit("chris_room")  # blocked: Quick Keys is not verified (R-TRUST-01)
    b.suggested = {Role.SUBLESSOR: str(b.users["chris"]), Role.LANDLORD: str(b.landlord_user("quick_keys"))}


def _f7(b: Build) -> None:
    _maya_and_leo(b)
    b.match("leo", "maya_room", note=True)
    b.propose("leo", "maya_room")
    b.suggested.pop(Role.LANDLORD)


def _f8(b: Build) -> None:
    """Maya's room on hold for Leo; Jordan matched with Maya earlier; Leo's second deal (Noor's
    room) waits for Northline, whose approval R-HOLD-01 refuses (step 6 decision 1)."""
    b.live("maya_room")
    b.live("noor_room")
    b.subletter("jordan")
    b.subletter("leo")
    b.match("jordan", "maya_room")
    b.match("leo", "maya_room", note=True)
    b.match("leo", "noor_room")
    b.roommates_approve(b.propose("leo", "noor_room"))
    maya_deal = b.propose("leo", "maya_room")
    b.roommates_approve(maya_deal)
    b.landlord_approves_subletter("maya_room", maya_deal)
    b.suggested = {Role.SUBLESSOR: str(b.users["maya"]), Role.SUBLETTER: str(b.users["jordan"]),
                   Role.LANDLORD: str(b.landlord_user("northline"))}


def _f9(b: Build) -> None:
    b.live("maya_room")
    b.subletter("jordan")
    b.like_room("jordan", "maya_room")
    b.suggested = {Role.SUBLESSOR: str(b.users["maya"]), Role.SUBLETTER: str(b.users["jordan"])}


def _f10(b: Build) -> None:
    b.subletter("taylor")
    b.suggested = {Role.SUBLETTER: str(b.users["taylor"])}


def _f11(b: Build) -> None:
    _maya_and_leo(b)
    b.suggested.pop(Role.LANDLORD)


def _f12(b: Build) -> None:
    """F12 (web/CLAUDE.md 3.1): Beacon Row Realty has no ownership document yet, so Hana's listing
    is blocked; Leo is ready to see it in his deck once it goes live."""
    b.submit("hana_room")  # blocked: Beacon Row is not verified (R-TRUST-01, R-TRUST-04)
    b.subletter("leo")
    b.suggested = {Role.SUBLESSOR: str(b.users["hana"]), Role.SUBLETTER: str(b.users["leo"]),
                   Role.LANDLORD: str(b.landlord_user("beacon_row"))}


PRESETS: dict[str, Callable[[Build], None]] = {
    "LIVE": _live,
    "LIVE_BACKUP": _live_backup,
    "MAIN": _main,
    "AFTER_MATCH": _after_match,
    "F1_STUDENT_FAIL": _f1,
    "F2_LANDLORD_REJECTS_LISTING": _f2,
    "F3_LANDLORD_TIMEOUT": _f3,
    "F4_SCAM_LISTING": _f4,
    "F5_SCAM_MESSAGE": _f5,
    "F6_UNVERIFIED_LANDLORD": _f6,
    "F7_ROOMMATE_REJECTS": _f7,
    "F8_DOUBLE_BOOKING": _f8,
    "F9_ONE_SIDED": _f9,
    "F10_NO_MATCHES": _f10,
    "F11_MODEL_OFF": _f11,
    "F12_LANDLORD_OWNERSHIP": _f12,
}
# Presets whose landlord never answers on its own (section 10: demo_response = none).
NO_RESPONSE = {"F3_LANDLORD_TIMEOUT": "northline"}


ADD_LISTING_KEY = "add_listing_room"  # Elena's West Medford room (section 15.1)


def add_listing(key: str = ADD_LISTING_KEY) -> int:
    """Demo Control's Add listing helper (F10, through services.add_demo_listing): sign up the
    listing's sublessor if needed, create the listing and have its landlord approve it, all
    through core/services.py on the loaded scenario. Returns the live listing's id."""
    facts = cast.listing(key)
    b = Build()
    with db.session_scope() as s:
        for persona in (facts.sublessor, facts.landlord):
            user = s.exec(select(User).where(User.persona_key == persona)).first()
            if user is not None:
                b.users[persona] = user.id
        if facts.landlord not in b.users:
            raise ScenarioError("No scenario is loaded.")
        b.landlords[facts.landlord] = s.exec(select(Landlord.id).where(Landlord.user_id == b.users[facts.landlord])).one()
        sublessor = b.users.get(facts.sublessor)
        if sublessor is not None and s.exec(select(Listing.id).where(Listing.sublessor_id == sublessor)).first():
            raise ScenarioError(f"{cast.sublessor(facts.sublessor).name}'s room is already listed.")
    return b.live(key)


def verify_landlord(user_id: int, facts: cast.LandlordFacts) -> None:
    """Submit a cast landlord's ownership document (R-TRUST-04): Northline's deed and Harbor
    Gate's management agreement pass, Quick Keys' deed fails on the owner name (F6 shows why), and
    Beacon Row has none (F12). The check's outcome must be the one the cast says."""
    if facts.document is None:
        return
    result = services.submit_ownership_document(user_id, **facts.document.form())
    if result.ok != facts.verified:
        raise ScenarioError(f"{facts.key}'s ownership check: {result.message}")


@dataclass(frozen=True)
class LoadReport:
    name: str
    seconds: float
    schema_recreated: bool
    build: Build
    suggested: dict[str, str]


def load_scenario(name: str) -> LoadReport:
    """Reset the database and build preset `name` (section 15.4)."""
    if name not in PRESETS:
        raise ScenarioError(f"Unknown scenario {name!r}. Pick one of: {', '.join(PRESETS)}.")
    started = time.perf_counter()
    services.clear_uploads()  # the uploaded documents belonged to the erased run (web/CLAUDE.md 3.1)
    recreated = db.reset_db()
    b = Build()
    for facts in cast.LANDLORDS:
        response = LandlordResponse.NONE if NO_RESPONSE.get(name) == facts.key else LandlordResponse.APPROVE
        made = _ok(services.create_landlord(facts.person, facts.company, account_verified=False,
                                            demo_response=response, persona_key=facts.key), f"landlord {facts.key}")
        b.users[facts.key], b.landlords[facts.key] = made.data["user_id"], made.data["landlord_id"]
        verify_landlord(b.users[facts.key], facts)
    b.users["staff"] = _ok(services.sign_up(Role.STAFF, cast.STAFF.name, cast.STAFF.email,
                                            persona_key=cast.STAFF.key), "staff").data["user_id"]
    b.population = load_population(b.users["harbor_gate"], b.landlords["harbor_gate"])
    PRESETS[name](b)
    recorded = _ok(services.record_scenario(name, b.suggested), "record scenario")
    return LoadReport(name, time.perf_counter() - started, recreated, b, recorded.data["suggested"])
