"""Sublessor window (CLAUDE.md sections 14.2 and 16.1 L8-L11): sign-up, the listing form with the
suggested price (advice only, R-PRICE-01), the status card, the audience spotlight, the subletter
deck, Likes you, and matches with chat, proposal, roommate approvals and the agreement.

Reads come from core/queries.py and core/matching.py; every change is a core/services.py call.
"""

from typing import Any

import streamlit as st

from core import config, matching, queries, services
from core.matching import SubletterCard
from core.models import ListingStatus, Role, RoomType
from seed import cast
from views import components as ui

SIGNUPS = {k: cast.sublessor(k).name for k in cast.DEMO_VALUES.listing if k != "admin_add_listing"}
PENDING_LISTING = "_pending_listing"


def render(option: str | None, top: queries.TopBar) -> None:
    contrast_buttons(top)
    if option is None:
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
        ui.verify_panel(me, cast.DEMO_VALUES.signup.get(me.persona_key or "", {}).get("email", ""))
        return
    ui.notifications(me.id)
    listings = queries.listings_of(me.id)
    if not listings:
        st.info("List your room: subletters see it once your landlord approves it.")
        listing_form(me)
        return
    ui.match_banner(me.id)
    listing = pick_listing(me, listings, top)
    status_card(listing)
    if listing.is_live:
        review_panel(me, listing)
        spotlight(me, listing)
        swipe, likes, deals, mine = st.tabs(["Swipe subletters", "Likes you", "Matches", "My listing"])
        with swipe:
            deck_tab(me, listing)
        with likes:
            likes_tab(me, listing)
    else:
        deals, mine = st.tabs(["Matches", "My listing"])
    with deals:
        ui.matches_section(me, cast.DEMO_VALUES.chat.get(me.persona_key or "", ""))
    with mine:
        listing_summary(listing)
        with st.expander("List another room"):
            listing_form(me)


# --- Contrast pair buttons (section 14.1) -----------------------------------------------------


def contrast_buttons(top: queries.TopBar) -> None:
    people = queries.contrast_people() if top.contrast else None
    if people is None:
        return
    st.sidebar.caption("Contrast pair for the audience profile")
    left, right = st.sidebar.columns(2)
    for col, label, sublessor_id, listing_id in ((left, "View as strong match (A)", people.a_sublessor_id, people.a_listing_id),
                                                 (right, "View as weak match (B)", people.b_sublessor_id, people.b_listing_id)):
        if col.button(label, key=f"contrast_{label}", use_container_width=True):
            ui.set_pending_persona(Role.SUBLESSOR, queries.user_option(sublessor_id))
            st.session_state[PENDING_LISTING] = listing_id
            st.rerun()


def pick_listing(me: queries.UserView, listings: list[queries.ListingView], top: queries.TopBar) -> queries.ListingView:
    """One listing at a time. Defaults to this sublessor's room in the contrast pair, if any."""
    by_id = {l.id: l for l in listings}
    key = f"listing_pick_{me.id}"
    pending = st.session_state.pop(PENDING_LISTING, None)
    if pending in by_id:
        st.session_state[key] = pending
    if st.session_state.get(key) not in by_id:
        contrast = [i for i in (top.contrast or ()) if i in by_id]
        st.session_state[key] = contrast[0] if contrast else listings[0].id
    if len(listings) == 1:
        return by_id[st.session_state[key]]
    chosen = st.sidebar.selectbox("Listing", list(by_id), key=key,
                                  format_func=lambda i: f"{by_id[i].neighborhood} · {ui.money(by_id[i].rent)} · "
                                                        f"{by_id[i].status.replace('_', ' ')}")
    return by_id[chosen]


# --- Sign-up and listing form (section 14.2) --------------------------------------------------


def signup_form(key: str) -> None:
    facts = cast.sublessor(key)
    st.header(f"Sign up as a sublessor ({facts.name})")
    prefix = f"sls_{key}"
    st.session_state.setdefault(f"{prefix}_name", "")
    st.session_state.setdefault(f"{prefix}_email", "")
    ui.fill_button("Fill demo values", {f"{prefix}_name": facts.name, f"{prefix}_email": facts.email},
                   key=f"{prefix}_fill")
    with st.form(f"{prefix}_form"):
        name = st.text_input("First name", key=f"{prefix}_name")
        email = st.text_input("School email", key=f"{prefix}_email")
        submitted = st.form_submit_button("Sign up", type="primary")
    if not submitted:
        return
    made = services.sign_up(Role.SUBLESSOR, name, email, persona_key=key)
    if not made.ok:
        ui.act(made)
    uid = made.data["user_id"]
    ui.set_pending_persona(Role.SUBLESSOR, queries.user_option(uid))
    ui.act(services.verify_school_email(uid))


ROOM_TYPES = [r.value for r in RoomType]
FACTS = (("furnished", "Furnished"), ("laundry_in_unit", "In-unit laundry"), ("private_bath", "Private bathroom"),
         ("step_free", "Step-free entry"), ("elevator", "Elevator"))


def _listing_keys(prefix: str) -> dict[str, str]:
    names = ("neighborhood", "zip_code", "room_type", "beds", "rent", "start_date", "end_date", "listing_text",
             "roommates", "landlord", "smoking_ok", "pets_ok", *(f for f, _ in FACTS),
             *(f"hh_{q}" for q in config.SHARED_HABIT_QUESTIONS))
    return {n: f"{prefix}_{n}" for n in names}


def _listing_defaults(keys: dict[str, str], landlords: list[queries.LandlordOption]) -> None:
    period = config.CO_OP_PERIODS[0]
    base: dict[str, Any] = {"neighborhood": "", "zip_code": "", "room_type": RoomType.PRIVATE_ROOM.value, "beds": None,
                            "rent": 1200, "start_date": period.start, "end_date": period.end, "listing_text": "",
                            "roommates": "", "landlord": landlords[0].landlord_id if landlords else None,
                            "smoking_ok": False, "pets_ok": False, **{f: False for f, _ in FACTS},
                            **{f"hh_{q}": a for q, a in config.DEFAULT_SUBLETTER_ANSWERS.items()
                               if q in config.SHARED_HABIT_QUESTIONS}}
    for k, v in base.items():
        st.session_state.setdefault(keys[k], v)


def _demo_listing_values(keys: dict[str, str], persona: str, landlords: list[queries.LandlordOption]) -> dict[str, Any]:
    form = dict(cast.DEMO_VALUES.listing[persona])
    facts = next(l for l in cast.LISTINGS if l.sublessor == persona)
    household = form.pop("household")
    values = {keys[k]: form[k] for k in ("neighborhood", "zip_code", "room_type", "beds", "rent", "start_date",
                                         "end_date", *(f for f, _ in FACTS))}
    values[keys["listing_text"]] = form.get("listing_text") or ""
    values[keys["roommates"]] = ", ".join(form["roommate_names"])
    values[keys["smoking_ok"]] = household["smoking_ok"]
    values[keys["pets_ok"]] = household["pets_ok"]
    values.update({keys[f"hh_{q}"]: household[q] for q in config.SHARED_HABIT_QUESTIONS})
    landlord = next((l.landlord_id for l in landlords if l.persona_key == facts.landlord), None)
    if landlord is not None:
        values[keys["landlord"]] = landlord
    return values


def listing_form(me: queries.UserView) -> None:
    """Room facts, dates, rent with the suggested price, household answers and roommates. Plain
    widgets (not an st.form) so the price suggestion follows the neighborhood and ZIP as typed."""
    prefix = f"ls_{me.id}"
    keys = _listing_keys(prefix)
    landlords = queries.landlords()
    if not landlords:
        st.warning("No landlord accounts exist yet. Load a scenario in the admin window.")
        return
    _listing_defaults(keys, landlords)
    if me.persona_key in cast.DEMO_VALUES.listing:
        ui.fill_button("Fill demo values", _demo_listing_values(keys, me.persona_key, landlords), key=f"{prefix}_fill")
    by_landlord = {l.landlord_id: l for l in landlords}
    st.subheader("Your room")
    cols = st.columns(3)
    hood = cols[0].text_input("Neighborhood", key=keys["neighborhood"])
    zip_code = cols[1].text_input("ZIP code", max_chars=5, key=keys["zip_code"])
    room_type = cols[2].selectbox("Room type", ROOM_TYPES, format_func=lambda r: ui.ROOM_TYPES.get(r, r),
                                  key=keys["room_type"])
    cols = st.columns(3)
    rent = cols[0].number_input("Monthly rent ($)", min_value=0, max_value=10_000, step=25, key=keys["rent"])
    start = cols[1].date_input("Available from", key=keys["start_date"])
    end = cols[2].date_input("Available until", key=keys["end_date"])
    suggestion = queries.price_suggestion(room_type, hood, zip_code)
    if suggestion:
        st.info(f"Suggested price (advice only, you set the rent): {suggestion}")
    beds = st.number_input("Bedrooms in the apartment", min_value=1, max_value=10, step=1, key=keys["beds"])
    cols = st.columns(len(FACTS))
    facts = {f: cols[i].checkbox(label, key=keys[f]) for i, (f, label) in enumerate(FACTS)}
    text = st.text_area("Anything else? (optional, shown to subletters)", max_chars=config.LISTING_TEXT_MAX_CHARS,
                        key=keys["listing_text"])
    st.subheader("Your household (the roommates who stay)")
    household = ui.radio_answers(f"{prefix}_hh", config.SHARED_HABIT_QUESTIONS, config.ANSWER_LABELS, ui.QUESTION_TITLES)
    cols = st.columns(2)
    smoking_ok = cols[0].toggle("Smoking OK at home", key=keys["smoking_ok"])
    pets_ok = cols[1].toggle("Pets OK at home", key=keys["pets_ok"])
    roommates = st.text_input("Roommates' first names (comma-separated)", key=keys["roommates"])
    landlord_id = st.selectbox("Landlord", list(by_landlord), key=keys["landlord"],
                               format_func=lambda i: by_landlord[i].company
                               + (" (verified)" if by_landlord[i].verified else " (not verified)"))
    if st.button("Submit listing", type="primary", key=f"{prefix}_submit"):
        names = [n.strip() for n in (roommates or "").split(",") if n.strip()]
        ui.act(services.create_listing(
            me.id, landlord_id, neighborhood=hood, rent=int(rent), start_date=start, end_date=end,
            household={**household, "smoking_ok": smoking_ok, "pets_ok": pets_ok}, roommate_names=names,
            room_type=room_type, zip_code=(zip_code or "").strip() or None, beds=int(beds) if beds else None,
            listing_text=(text or "").strip() or None, **facts))


# --- Status card (section 14.2) ---------------------------------------------------------------


def status_card(listing: queries.ListingView) -> None:
    """Pending, live, blocked, rejected or no response (with Resend). Refreshes every 2 s and
    redraws the page when the landlord or staff change the status in another window."""
    key = f"_lstatus_{listing.id}"
    st.session_state[key] = listing.status

    @st.fragment(run_every=config.LIVE_REFRESH)
    def card() -> None:
        now = queries.listing_view(listing.id)
        if now is None:
            return
        if now.status != st.session_state.get(key):
            st.rerun(scope="app")
        good = now.status in (ListingStatus.LIVE.value, ListingStatus.ON_HOLD.value, ListingStatus.FILLED.value)
        bad = now.status in (ListingStatus.REJECTED.value, ListingStatus.BLOCKED.value, ListingStatus.REMOVED.value)
        with st.container(border=True):
            ui.markup(f"**{ui.esc(now.neighborhood)} · {ui.money(now.rent)}/month** · "
                      f"{ui.esc(ui.dates(now.start_date, now.end_date))}  \n"
                      f'<span class="chip badge">{ui.esc(now.badge)}</span>'
                      f'<span class="chip {"ok" if now.landlord_verified else "fail"}">'
                      f'{ui.esc(now.landlord_company or "No landlord")} · '
                      f'{"verified" if now.landlord_verified else "not verified"}</span>')
            (st.success if good else st.error if bad else st.warning)(now.headline)
            if now.next_step:
                st.caption(f"Next: {now.next_step}")
            if now.can_resend and st.button("Resend", key=f"resend_{now.id}", type="primary"):
                ui.act(services.resend_listing_approval(now.id, now.sublessor_id))

    card()


def listing_summary(listing: queries.ListingView) -> None:
    ui.markup(f"**{ui.esc(listing.neighborhood)}** · {ui.money(listing.rent)}/month · "
              f"{ui.esc(ui.dates(listing.start_date, listing.end_date))}"
              + (" <i>(dates set for the demo)</i>" if listing.dates_adjusted else ""))
    if listing.facts:
        ui.markup(f'<div class="chips">{ui.chips(listing.facts, "fact")}</div>')
    household = " · ".join(f"{k}: {v}" for k, v in listing.household.items())
    ui.markup(f'<div class="card-line">Household: {ui.esc(household)}</div>'
              f'<div class="card-line">Roommates staying: {ui.esc(", ".join(listing.roommates) or "none")}</div>')
    st.caption(listing.description)
    if listing.listing_text:
        st.caption(f"Your text: “{listing.listing_text}”")
    if listing.price_text:
        st.caption(f"Price reference when you listed (advice only): {listing.price_text}")


# --- Spotlight, review, deck and Likes you (section 11.4, L8-L10) -----------------------------


def _review_key(listing_id: int) -> str:
    return f"_review_l_{listing_id}"


def _find_card(listing_id: int, subletter_id: int) -> SubletterCard | None:
    spot = matching.spotlight(listing_id)
    if spot is not None and spot.card is not None and spot.card.user_id == subletter_id:
        return spot.card
    return next((c for c in matching.likes_you_listing(listing_id) if c.user_id == subletter_id), None)


def review_panel(me: queries.UserView, listing: queries.ListingView) -> None:
    """The card picked from the spotlight or Likes you, outside any refreshing panel (section
    14.1), so it holds still while the household decides."""
    key = _review_key(listing.id)
    subletter_id = st.session_state.get(key)
    if subletter_id is None:
        return
    card = _find_card(listing.id, subletter_id)
    if card is None:
        st.session_state.pop(key, None)
        return
    st.subheader(f"Reviewing {card.first_name}")
    ui.subletter_card(card)
    choice = ui.subletter_swipe_form(card, f"review_{listing.id}")
    if choice is not None:
        swipe(me, listing.id, card.user_id, choice)
    if st.button("Back", key=f"review_back_{listing.id}"):
        st.session_state.pop(key, None)
        st.rerun()


def spotlight(me: queries.UserView, listing: queries.ListingView) -> None:
    """Pinned "Audience profile" card with its match % and rank in this household's list."""
    review = _review_key(listing.id)

    @st.fragment(run_every=config.LIVE_REFRESH)
    def pinned() -> None:
        spot = matching.spotlight(listing.id)
        if spot is None:
            return
        with st.container(border=True):
            st.markdown("**Audience profile** (demo mode)")
            st.markdown(f"#### {spot.message}")
            if spot.card is not None:
                ui.subletter_card(spot.card)
            if spot.household_liked is True:
                st.success("You liked this profile.")
            elif spot.household_liked is False:
                st.info("You passed on this profile.")
            elif spot.card is not None and spot.eligible and st.session_state.get(review) != spot.card.user_id:
                if st.button("Swipe on this profile", key=f"spot_review_{listing.id}", type="primary"):
                    st.session_state[review] = spot.card.user_id
                    st.rerun(scope="app")

    pinned()


def deck_tab(me: queries.UserView, listing: queries.ListingView) -> None:
    deck = matching.sublessor_deck(listing.id)
    if deck.top_pick_is_new and deck.top_pick_id is not None:
        services.remember_top_pick("listing", listing.id, deck.top_pick_id)
    st.caption(deck.mode_label)
    if not deck.cards:
        st.info(deck.empty_message or "No subletters to swipe right now. New profiles appear here as they sign up.")
        return
    by_id = {c.user_id: c for c in deck.cards}
    card = by_id[ui.pinned(f"_card_l_{listing.id}", [c.user_id for c in deck.cards])]
    st.caption(f"{len(deck.cards)} subletters in your deck")
    ui.subletter_card(card)
    choice = ui.subletter_swipe_form(card, f"deck_{listing.id}")
    if choice is not None:
        swipe(me, listing.id, card.user_id, choice)
    rest = [c for c in deck.cards if c.user_id != card.user_id][:4]
    if rest:
        st.caption("Next in your deck: " + " · ".join(f"{c.first_name} {c.match_pct}%" for c in rest))


def swipe(me: queries.UserView, listing_id: int, subletter_id: int, choice: dict[str, Any]) -> None:
    result = services.swipe_subletter(me.id, listing_id, subletter_id, **choice)
    st.session_state.pop(f"_card_l_{listing_id}", None)
    st.session_state.pop(_review_key(listing_id), None)
    if result.data.get("matched"):
        ui.mark_notifications_seen(me.id)
    ui.act(result, celebrate=bool(result.data.get("matched")))


def likes_tab(me: queries.UserView, listing: queries.ListingView) -> None:
    review = _review_key(listing.id)

    @st.fragment(run_every=config.LIVE_REFRESH)
    def listing_likes() -> None:
        cards = matching.likes_you_listing(listing.id)
        if not cards:
            st.caption("No one has liked your room yet. Subletters who like it show up here, best match first.")
        for c in cards:
            cols = st.columns([4, 1])
            note = f" · “{ui.esc(c.note)}”" if c.note else ""
            cols[0].markdown(f"**{c.match_pct}%** · {ui.esc(c.first_name)}"
                             f"{' (' + ui.esc(c.school) + ')' if c.school else ''}{note}", unsafe_allow_html=True)
            if cols[1].button("Review", key=f"likes_review_{listing.id}_{c.user_id}"):
                st.session_state[review] = c.user_id
                st.rerun(scope="app")

    listing_likes()
