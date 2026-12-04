"""Subletter window (CLAUDE.md sections 14.3 and 16.1 L2-L5, L10): the New audience profile form,
sign-up for the named cast, the swipe deck, Likes you, matches with chat, the agreement, payment,
move-in, the outcome question and the no-match state with the waitlist.

Reads come from core/queries.py and core/matching.py; every change is a core/services.py call.
"""

from typing import Any

import streamlit as st

from core import config, matching, queries, services
from core.models import Role
from seed import cast
from views import components as ui

SIGNUPS = {f.key: f.name for f in cast.SUBLETTERS}
PERIODS = {p.key: p for p in config.CO_OP_PERIODS}
BUDGETS = list(range(config.BUDGET_MIN, config.BUDGET_MAX + 1, config.BUDGET_STEP))


def render(option: str | None, top: queries.TopBar) -> None:
    if option is None:
        return
    if option == config.SUGGEST_NEW_AUDIENCE:
        audience_form()
        return
    if option.startswith(config.SUGGEST_SIGNUP_PREFIX):
        signup_form(option.removeprefix(config.SUGGEST_SIGNUP_PREFIX))
        return
    me = queries.user(int(option.removeprefix(queries.USER_PREFIX)))
    if me is None:
        st.info("That profile no longer exists. Pick another one under Acting as.")
        return
    ui.persona_header(me)
    if not me.verified:
        retry = cast.DEMO_VALUES.retry_email.get(me.persona_key or "") or (
            config.AUDIENCE_DEFAULT_EMAIL if me.is_audience else "")
        ui.verify_panel(me, retry)
        return
    request = queries.request_for(me.id)
    if request is None or len(request.answers) < len(config.SUBLETTER_QUESTIONS):
        st.info("Tell us your dates, budget, work area and habits to see rooms.")
        request_form(me, request)
        return
    ui.notifications(me.id)
    ui.match_banner(me.id)
    swipe, likes, deals, mine = ui.tabs(["Swipe", "Likes you", "Matches", "My request"], "subletter")
    with swipe:
        deck_tab(me, request)
    with likes:
        likes_tab(me)
    with deals:
        ui.matches_section(me, cast.DEMO_VALUES.chat.get(me.persona_key or "", ""))
    with mine:
        request_summary(me, request)
        with st.expander("Change my request"):
            request_form(me, request)


# --- The live audience form (sections 7 and 14.3, L2-L3) --------------------------------------

AUDIENCE_KEYS = {"name": "aud_name", "email": "aud_email", "period": "aud_period", "budget": "aud_budget",
                 "work_area": "aud_work_area", "furnished": "aud_furnished", "bath": "aud_bath"}


def _audience_defaults() -> None:
    defaults = {AUDIENCE_KEYS["name"]: config.AUDIENCE_NAMES[0], AUDIENCE_KEYS["email"]: config.AUDIENCE_DEFAULT_EMAIL,
                AUDIENCE_KEYS["period"]: config.CO_OP_PERIODS[0].key, AUDIENCE_KEYS["budget"]: 1300,
                AUDIENCE_KEYS["work_area"]: next(iter(queries.work_area_names())),
                AUDIENCE_KEYS["furnished"]: "any", AUDIENCE_KEYS["bath"]: False,
                **{f"aud_{q}": a for q, a in config.DEFAULT_SUBLETTER_ANSWERS.items()}}
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def _audience_demo_values() -> dict[str, Any]:
    q = cast.DEMO_VALUES.audience
    return {AUDIENCE_KEYS["name"]: q["display_name"], AUDIENCE_KEYS["email"]: q["email"],
            AUDIENCE_KEYS["period"]: q["period_key"], AUDIENCE_KEYS["budget"]: q["budget"],
            AUDIENCE_KEYS["work_area"]: q["work_area"], AUDIENCE_KEYS["furnished"]: q["needs_furnished"],
            AUDIENCE_KEYS["bath"]: q["wants_private_bath"], **{f"aud_{k}": v for k, v in q["answers"].items()}}


def audience_form() -> None:
    """Only the form's allowed values: a name from the list, a period, a budget step, a work area
    and the fixed answers. No step-free need on the live form (decision B)."""
    st.header("New audience profile")
    st.caption("Everything here is synthetic. The answers build a new subletter profile on the spot.")
    _audience_defaults()
    cols = st.columns(2)
    with cols[0]:
        ui.fill_button("Fill demo values", _audience_demo_values(), key="aud_fill")
    with cols[1]:
        ui.fill_button("Use a non-school email (shows the failed check)",
                       {AUDIENCE_KEYS["email"]: cast.DEMO_VALUES.audience_bad_email}, key="aud_bad_email")
    areas = queries.work_area_names()
    with st.form("audience_form"):
        name = st.selectbox("First name", list(config.AUDIENCE_NAMES), key=AUDIENCE_KEYS["name"])
        email = st.text_input("School email", key=AUDIENCE_KEYS["email"])
        period = st.selectbox("Co-op period", list(PERIODS), format_func=lambda k: PERIODS[k].label,
                              key=AUDIENCE_KEYS["period"])
        budget = st.slider("Max monthly budget ($)", config.BUDGET_MIN, config.BUDGET_MAX, step=config.BUDGET_STEP,
                           key=AUDIENCE_KEYS["budget"])
        work_area = st.selectbox("Work area", list(areas), format_func=areas.get, key=AUDIENCE_KEYS["work_area"])
        answers = ui.radio_answers("aud", config.SUBLETTER_QUESTIONS, config.ANSWER_LABELS, ui.QUESTION_TITLES)
        furnished = st.radio("Furnished", list(config.NEEDS_FURNISHED), horizontal=True, key=AUDIENCE_KEYS["furnished"])
        bath = st.checkbox("Private bathroom preferred", key=AUDIENCE_KEYS["bath"])
        submitted = st.form_submit_button("Create profile", type="primary")
    if submitted:
        result = services.create_audience_profile(name, email, period_key=period, budget=int(budget),
                                                  work_area=work_area, answers=answers, needs_furnished=furnished,
                                                  wants_private_bath=bath)
        if "user_id" in result.data:  # created, even if the school-email check failed (L2)
            ui.set_pending_persona(Role.SUBLETTER, queries.user_option(result.data["user_id"]))
        ui.act(result)


# --- Sign-up and request forms for the named cast (MAIN, F1, F10) -----------------------------


def _request_keys(prefix: str) -> dict[str, str]:
    return {k: f"{prefix}_{k}" for k in ("start_date", "end_date", "budget", "work_area", "needs_furnished",
                                          "wants_private_bath", "needs_step_free")}


def _request_widgets(prefix: str) -> dict[str, Any]:
    """The regular request form (it keeps the step-free need, decision B)."""
    keys = _request_keys(prefix)
    areas = queries.work_area_names()
    cols = st.columns(2)
    out = {"start_date": cols[0].date_input("Start date", key=keys["start_date"]),
           "end_date": cols[1].date_input("End date", key=keys["end_date"]),
           "budget": st.number_input("Max monthly budget ($)", min_value=100, max_value=10_000, step=50,
                                     key=keys["budget"]),
           "work_area": st.selectbox("Work area", list(areas), format_func=areas.get, key=keys["work_area"]),
           "needs_furnished": st.radio("Furnished", list(config.NEEDS_FURNISHED), horizontal=True,
                                       key=keys["needs_furnished"]),
           "wants_private_bath": st.checkbox("Private bathroom preferred", key=keys["wants_private_bath"]),
           "needs_step_free": st.checkbox("Step-free entry or elevator needed", key=keys["needs_step_free"])}
    return out


def _request_defaults(prefix: str, request: queries.RequestView | None, answers: dict[str, str]) -> None:
    keys = _request_keys(prefix)
    period = config.CO_OP_PERIODS[0]
    base = {"start_date": period.start, "end_date": period.end, "budget": 1300,
            "work_area": next(iter(queries.work_area_names())), "needs_furnished": "any",
            "wants_private_bath": False, "needs_step_free": False}
    if request is not None:
        base.update(start_date=request.start_date, end_date=request.end_date, budget=request.budget,
                    work_area=request.work_area, needs_furnished=request.needs_furnished,
                    wants_private_bath=request.wants_private_bath, needs_step_free=request.needs_step_free)
    for k, v in base.items():
        st.session_state.setdefault(keys[k], v)
    for q, a in {**config.DEFAULT_SUBLETTER_ANSWERS, **answers}.items():
        st.session_state.setdefault(f"{prefix}_ans_{q}", a)


def _demo_request_values(prefix: str, key: str) -> dict[str, Any]:
    keys = _request_keys(prefix)
    values = {keys[k]: v for k, v in cast.DEMO_VALUES.request.get(key, {}).items()}
    values.update({f"{prefix}_ans_{q}": a for q, a in cast.DEMO_VALUES.answers.get(key, {}).items()})
    return values


def signup_form(key: str) -> None:
    """A cast subletter's sign-up: name, email, request and answers in one form (Fill demo values)."""
    facts = cast.subletter(key)
    st.header(f"Sign up as a subletter ({facts.name})")
    prefix = f"su_{key}"
    _request_defaults(prefix, None, {})
    st.session_state.setdefault(f"{prefix}_name", "")
    st.session_state.setdefault(f"{prefix}_email", "")
    demo = {f"{prefix}_name": facts.name, f"{prefix}_email": facts.email, **_demo_request_values(prefix, key)}
    ui.fill_button("Fill demo values", demo, key=f"{prefix}_fill")
    with st.form(f"{prefix}_form"):
        name = st.text_input("First name", key=f"{prefix}_name")
        email = st.text_input("School email", key=f"{prefix}_email")
        request = _request_widgets(prefix)
        answers = ui.radio_answers(f"{prefix}_ans", config.SUBLETTER_QUESTIONS, config.ANSWER_LABELS, ui.QUESTION_TITLES)
        submitted = st.form_submit_button("Sign up", type="primary")
    if not submitted:
        return
    made = services.sign_up(Role.SUBLETTER, name, email, persona_key=key)
    if not made.ok:
        ui.act(made)
    uid = made.data["user_id"]
    ui.set_pending_persona(Role.SUBLETTER, queries.user_option(uid))
    for step in (services.save_answers(uid, answers), services.create_request(uid, **_clean_request(request))):
        if not step.ok:
            ui.act(step)
    ui.act(services.verify_school_email(uid))


def _clean_request(values: dict[str, Any]) -> dict[str, Any]:
    return {**values, "budget": int(values["budget"])}


def request_form(me: queries.UserView, request: queries.RequestView | None) -> None:
    prefix = f"rq_{me.id}"
    answers = queries.answers_of(me.id)
    _request_defaults(prefix, request, answers)
    if me.persona_key in cast.DEMO_VALUES.request:
        ui.fill_button("Fill demo values", _demo_request_values(prefix, me.persona_key), key=f"{prefix}_fill")
    with st.form(f"{prefix}_form"):
        values = _request_widgets(prefix)
        chosen = ui.radio_answers(f"{prefix}_ans", config.SUBLETTER_QUESTIONS, config.ANSWER_LABELS, ui.QUESTION_TITLES)
        submitted = st.form_submit_button("Save my request", type="primary")
    if submitted:
        saved = services.save_answers(me.id, chosen)
        if not saved.ok:
            ui.act(saved)
        ui.act(services.create_request(me.id, **_clean_request(values)))


def request_summary(me: queries.UserView, request: queries.RequestView) -> None:
    labels = config.ANSWER_LABELS
    st.markdown(f"**{ui.esc(ui.dates(request.start_date, request.end_date))}** · budget "
                f"{ui.money(request.budget)}/month · works at {ui.esc(request.work_area_name)}  \n"
                "Answers: " + " · ".join(labels[q][a] for q, a in request.answers.items() if q in labels),
                unsafe_allow_html=True)
    if request.waitlisted:
        st.success("You're on the waitlist: we'll alert you here when a new room fits.")


# --- Deck (section 11.4, L4-L5) ---------------------------------------------------------------


def deck_tab(me: queries.UserView, request: queries.RequestView) -> None:
    deck = matching.subletter_deck(me.id)
    if deck.top_pick_is_new and deck.top_pick_id is not None:
        services.remember_top_pick("subletter", me.id, deck.top_pick_id)
    ui.learning_bar(deck.n_swipes, deck.cf_weight, deck.mode_label)
    if not deck.cards:
        no_match(me, request, deck)
        return
    by_id = {c.listing_id: c for c in deck.cards}
    card = by_id[ui.pinned(f"_card_{me.id}", [c.listing_id for c in deck.cards])]
    st.caption(ui.count(len(deck.cards), "room") + " in your deck")
    ui.listing_card(card)
    note = cast.DEMO_VALUES.like_note.get(me.persona_key or "", "")
    choice = ui.listing_swipe_form(card, f"deck_{me.id}", note_default=note)
    if choice is not None:
        swipe(me, card.listing_id, choice)


def swipe(me: queries.UserView, listing_id: int, choice: dict[str, Any]) -> None:
    result = services.swipe_listing(me.id, listing_id, **choice)
    st.session_state.pop(f"_card_{me.id}", None)
    st.session_state.pop(f"_review_{me.id}", None)
    if result.data.get("matched"):
        ui.mark_notifications_seen(me.id)
    ui.act(result, celebrate=bool(result.data.get("matched")))


def no_match(me: queries.UserView, request: queries.RequestView, deck: matching.Deck) -> None:
    """F10: what happened and what to do next (R-UX-01)."""
    st.warning(deck.empty_message or "No rooms match yet.")
    if not deck.next_steps:
        return
    st.markdown("You can: " + " · ".join(deck.next_steps))
    with st.form(f"widen_{me.id}", border=True):
        st.write("Widen your search")
        budget = st.number_input("Max monthly budget ($)", min_value=100, max_value=10_000, step=50,
                                 value=int(request.budget), key=f"widen_budget_{me.id}")
        areas = queries.work_area_names()
        keys = list(areas)
        area = st.selectbox("Work area", keys, index=keys.index(request.work_area) if request.work_area in keys else 0,
                            format_func=areas.get, key=f"widen_area_{me.id}")
        if st.form_submit_button("Update my search"):
            ui.act(services.create_request(me.id, start_date=request.start_date, end_date=request.end_date,
                                           budget=int(budget), work_area=area, needs_furnished=request.needs_furnished,
                                           wants_private_bath=request.wants_private_bath,
                                           needs_step_free=request.needs_step_free))
    if request.waitlisted:
        st.success("You're on the waitlist: we'll alert you here when a new room fits.")
    elif st.button("Join waitlist", key=f"waitlist_{me.id}", type="primary"):
        ui.act(services.join_waitlist(me.id))


# --- Likes you (section 14.3) -----------------------------------------------------------------


def likes_tab(me: queries.UserView) -> None:
    """Rooms whose household liked this profile. The list refreshes; the card being reviewed
    doesn't (section 14.1)."""
    review_key = f"_review_{me.id}"
    current = st.session_state.get(review_key)
    if current is not None:
        card = next((c for c in matching.likes_you_subletter(me.id) if c.listing_id == current), None)
        if card is None:
            st.session_state.pop(review_key, None)
        else:
            ui.listing_card(card)
            choice = ui.listing_swipe_form(card, f"likes_{me.id}")
            if choice is not None:
                swipe(me, card.listing_id, choice)
            if st.button("Back to the list", key=f"likes_back_{me.id}"):
                st.session_state.pop(review_key, None)
                st.rerun()

    @st.fragment(run_every=config.LIVE_REFRESH)
    def listing() -> None:
        cards = matching.likes_you_subletter(me.id)
        if not cards:
            st.caption("No one has liked your profile yet. When a household likes you, they show up here.")
        for c in cards:
            cols = st.columns([4, 1])
            cols[0].markdown(f"**{c.match_pct}%** · {ui.esc(c.neighborhood)} · {ui.money(c.rent)}/month · "
                             f"{ui.esc(c.sublessor_name)}", unsafe_allow_html=True)
            if cols[1].button("Review", key=f"likes_review_{me.id}_{c.listing_id}"):
                st.session_state[review_key] = c.listing_id
                st.rerun(scope="app")

    listing()
