"""Every window: health and the top bar, form options, demo values, the "Acting as" menu, the
acting persona, its notifications and matches, sign-up and the school-email check (web/CLAUDE.md
sections 4.2 and 6.1)."""

import dataclasses
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder

from core import config, db, matching, queries, services
from core.models import ModelMode, Role, RoomType
from routes.common import ApiNotFound, require_listing, require_user, result
from schemas import (
    PathId,
    Choice,
    DemoValuesOut,
    FormOptionsOut,
    HealthOut,
    MatchOut,
    NoteOut,
    PeriodOut,
    PersonaOptionOut,
    PersonasOut,
    ResultOut,
    ScenarioOut,
    SignUpIn,
    TopBarOut,
    TopPickIn,
    UserOut,
    VerifyIn,
    BudgetRange,
)
from seed import cast

router = APIRouter(prefix="/api", tags=["session"])

WindowRole = Literal["subletter", "sublessor", "landlord", "admin"]
ROLE_OF_WINDOW = {"subletter": Role.SUBLETTER, "sublessor": Role.SUBLESSOR, "landlord": Role.LANDLORD,
                  "admin": Role.STAFF}
# Cast members a window can sign up (the Streamlit views' SIGNUPS, root 14.1).
SIGNUPS = {
    Role.SUBLETTER: {f.key: f.name for f in cast.SUBLETTERS},
    Role.SUBLESSOR: {k: cast.sublessor(k).name for k in cast.DEMO_VALUES.listing if k != "admin_add_listing"},
}


@router.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    """Whether the database is usable, and the top bar every window shows (section 6.1): scenario,
    demo clock, ranking mode. A database built by an older schema is reported with the command
    that rebuilds it (R-UX-01); nothing is written."""
    problem = matching.get_models().problem
    if not db.schema_is_current():
        message, step = services.OLD_SCHEMA
        return HealthOut(ok=False, message=message, next_step=step, models_problem=problem)
    return HealthOut(ok=True, message="Ready.", models_problem=problem, top=TopBarOut.from_core(queries.top_bar()))


@router.get("/form-options", response_model=FormOptionsOut)
def form_options() -> FormOptionsOut:
    """The fixed choices of every form (root section 7), so the client never invents one."""
    labels = config.ANSWER_LABELS

    def choices(questions: dict) -> dict[str, list[Choice]]:
        return {q: [Choice(value=a, label=labels[q][a]) for a in answers] for q, answers in questions.items()}

    household = choices(config.SHARED_HABIT_QUESTIONS)
    household["smoking_ok"] = [Choice(value="false", label="no smoking"), Choice(value="true", label="smoking OK")]
    household["pets_ok"] = [Choice(value="false", label="no pets"), Choice(value="true", label="pets OK")]
    return FormOptionsOut(
        periods=[PeriodOut(key=p.key, label=p.label, start=p.start, end=p.end) for p in config.CO_OP_PERIODS],
        budget=BudgetRange(min=config.BUDGET_MIN, max=config.BUDGET_MAX, step=config.BUDGET_STEP),
        audience_names=list(config.AUDIENCE_NAMES), audience_default_email=config.AUDIENCE_DEFAULT_EMAIL,
        live_form_offers_step_free=config.LIVE_FORM_OFFERS_STEP_FREE,
        work_areas=[Choice(value=k, label=v) for k, v in queries.work_area_names().items()],
        subletter_questions=choices(config.SUBLETTER_QUESTIONS), household_questions=household,
        default_answers=dict(config.DEFAULT_SUBLETTER_ANSWERS), needs_furnished=list(config.NEEDS_FURNISHED),
        pass_reasons=[Choice(value=k, label=v) for k, v in config.PASS_REASONS.items()],
        landlord_reject_reasons=list(config.LANDLORD_REJECT_REASONS), room_types=[r.value for r in RoomType],
        like_note_max_chars=config.LIKE_NOTE_MAX_CHARS, message_max_chars=config.MESSAGE_MAX_CHARS,
        listing_text_max_chars=config.LISTING_TEXT_MAX_CHARS,
        landlord_reminder_hours=config.LANDLORD_REMINDER_HOURS, landlord_timeout_hours=config.LANDLORD_TIMEOUT_HOURS,
        move_out_before_move_in=list(services.MOVE_OUT_BEFORE_MOVE_IN),
        model_modes=[Choice(value=m.value, label=matching.mode_label(m)) for m in ModelMode],
        scenarios=[ScenarioOut(name=k, description=v) for k, v in config.SCENARIOS.items()],
        ownership_doc_kinds=[Choice(value=k, label=v) for k, v in config.OWNERSHIP_DOC_KINDS.items()],
        ownership_upload_types=list(config.OWNERSHIP_CONTENT_TYPES), ownership_max_bytes=config.OWNERSHIP_MAX_BYTES,
        ownership_caption=config.SIMULATED_OWNERSHIP_CAPTION,
        trust_steps=[Choice(value=k, label=v) for k, v in config.TRUST_STEP_LABELS.items()],
        trust_caption=config.SIMULATED_TRUST_CAPTION,
    )


@router.get("/demo-values", response_model=DemoValuesOut)
def demo_values() -> DemoValuesOut:
    """`seed.cast.DEMO_VALUES` for the **Fill demo values** buttons (root 14.1)."""
    values = jsonable_encoder(dataclasses.asdict(cast.DEMO_VALUES))
    values["listing_landlord"] = {l.sublessor: l.landlord for l in cast.LISTINGS}
    values["listing_landlord"]["admin_add_listing"] = cast.ADD_LISTING_ROOM.landlord
    values["samples"] = {name: f"/samples/{name}" for name in SAMPLE_FILES}
    return DemoValuesOut(**values)


# The synthetic sample documents in web/client/public/samples/ that Fill demo values attaches
# (web/CLAUDE.md 3.1-3.2): the client fetches one and uploads it as a File.
SAMPLE_FILES = (cast.F12_DEED.file_name, cast.F12_AGREEMENT.file_name, cast.LEASE_SAMPLE_FILE)


@router.get("/personas/{window}", response_model=PersonasOut)
def personas(window: WindowRole) -> PersonasOut:
    """The "Acting as" menu (section 4.2): options, the scenario's suggestion, the option a window
    opens on (the suggestion, else an existing persona, never a blank sign-up form), and the marker
    a window follows: when it changes, the window switches to the suggestion again (root 14.1)."""
    role = ROLE_OF_WINDOW[window]
    options = queries.personas(role, SIGNUPS.get(role))
    values = [o.value for o in options]
    top = queries.top_bar()
    suggested = top.suggestions.get(role.value)
    default = suggested if suggested in values else next((o.value for o in options if o.group != "new"),
                                                         values[0] if values else None)
    if top.scenario is None and role != Role.STAFF:
        # No scenario recorded: a load is running (it records the scenario last) or none ran yet.
        # The role windows wait for it, so offer no one: a read made mid-load would otherwise send a
        # window to whoever exists first and act as them after the load (S10 review round 2).
        default = None
    pick = top.contrast_pick if role in (Role.SUBLESSOR, Role.LANDLORD) else None
    return PersonasOut(role=role.value, options=[PersonaOptionOut.model_validate(o) for o in options],
                       suggested=suggested, default=default, marker=[top.generation, suggested, pick])


@router.get("/users/{user_id}", response_model=UserOut)
def user(user_id: PathId) -> UserOut:
    """The acting persona itself (its own email; never another person's, R-PRIV-01)."""
    return UserOut.model_validate(require_user(user_id))


@router.get("/users/{user_id}/notifications", response_model=list[NoteOut])
def notifications(user_id: PathId) -> list[NoteOut]:
    """The latest 20 notifications addressed to this persona, newest first (the bell)."""
    require_user(user_id)
    return [NoteOut.model_validate(n) for n in queries.notifications(user_id)]


@router.get("/users/{user_id}/matches", response_model=list[MatchOut])
def matches(user_id: PathId) -> list[MatchOut]:
    """This persona's matches, newest first, with each deal's timeline and next actions."""
    require_user(user_id)
    return [MatchOut.model_validate(m) for m in queries.matches_for(user_id)]


@router.post("/signup", response_model=ResultOut)
def sign_up(body: SignUpIn) -> ResultOut:
    """A cast member signs up (unverified until the school-email check, R-TRUST-02). The persona
    key, if any, must be one this window can sign up (its **Fill demo values** cast); a second
    sign-up of the same persona is refused by the service."""
    if body.persona_key is not None and body.persona_key not in SIGNUPS[Role(body.role)]:
        raise HTTPException(status_code=422, detail=f"No {body.role} sign-up for persona {body.persona_key!r}.")
    return result(services.sign_up(body.role, body.display_name, body.email, persona_key=body.persona_key))


@router.post("/users/{user_id}/verify", response_model=ResultOut)
def verify(user_id: PathId, body: VerifyIn) -> ResultOut:
    """R-TRUST-02: the simulated school-email check; three failures lock the account. Students
    only: a landlord or staff account is never checked (404)."""
    if require_user(user_id).role not in (Role.SUBLETTER.value, Role.SUBLESSOR.value):
        raise ApiNotFound(f"No student with id {user_id}.")
    return result(services.verify_school_email(user_id, body.email))


@router.post("/top-pick", response_model=ResultOut)
def top_pick(body: TopPickIn) -> ResultOut:
    """Keep today's top pick fixed (root 11.4): the client sends this when a deck says
    `top_pick_is_new`, since a GET never writes. Ids that name nothing are a 404."""
    if body.kind == "subletter":
        require_user(body.owner_id, Role.SUBLETTER)
        require_listing(body.target_id)
    else:
        require_listing(body.owner_id)
        require_user(body.target_id, Role.SUBLETTER)
    return result(services.remember_top_pick(body.kind, body.owner_id, body.target_id))
