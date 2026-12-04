"""Admin window, Demo Control (CLAUDE.md section 14.5): the scenario loader, live controls, demo
clock, switches and the staff review queue. The Dashboard and Model card tabs come in step 9.

Every control calls core/services.py, acting as the staff persona (Pat); nothing here writes to
the database (section 19). What an admin action changes reaches the other windows through their
top bar within about 2 s: a scenario load or a contrast pick changes their suggested persona, a
mode switch redraws their deck (components.top_bar).

Jump to move-in / move-out act on one deal: the "Deal" picker lists deals with an agreement that
aren't finished, most recently updated first, and defaults to the first. Move-in is the
agreement's start date and move-out its end date, both at CLOCK_JUMP_TIME (09:00); move-out waits
until move-in is confirmed for that deal (step 8 follow-up C). Every clock
move runs the 48 h reminders and 72 h expiries that fell due, stamped at their due times.
"""

import streamlit as st

from core import config, matching, queries, services
from core.models import ModelMode
from views import components as ui

CONFIRM_LOAD = "_adm_confirm_load"
SHOW_RANKING = "_adm_show_ranking"


def render(option: str | None, top: queries.TopBar) -> None:
    staff_id = int(option.removeprefix(queries.USER_PREFIX)) if option and option.startswith(queries.USER_PREFIX) else None
    st.header("Admin")
    control, review, dashboard, card = st.tabs(["Demo Control", "Staff review", "Dashboard", "Model card"])
    with control:
        scenario_loader(top, staff_id)
        live_controls(top, staff_id)
        demo_clock(top, staff_id)
        switches(top, staff_id)
    with review:
        staff_review(staff_id)
    with dashboard:
        st.info("The dashboard (listings filled, days to signing, the funnel and drop-off reasons, all from events) "
                "arrives in step 9.")
    with card:
        st.info("The model card page (data source, comparison table, learning curve, top factors) arrives in step 9.")


# --- Scenario loader --------------------------------------------------------------------------


def scenario_loader(top: queries.TopBar, staff_id: int | None) -> None:
    st.subheader("Scenario")
    names = list(config.SCENARIOS)
    if st.session_state.get("adm_scenario") not in names:
        st.session_state["adm_scenario"] = top.scenario if top.scenario in names else names[0]
    name = st.selectbox("Preset", names, key="adm_scenario", format_func=lambda n: f"{n} · {config.SCENARIOS[n]}")
    pending = st.session_state.get(CONFIRM_LOAD)
    if pending is None:
        if st.button("Load scenario", key="adm_load", type="primary"):
            st.session_state[CONFIRM_LOAD] = name
            st.rerun()
        return
    st.warning(f"Loading {pending} erases the demo database: every profile, listing, swipe, match and event since "
               "the last load. Open windows switch to the new personas within about 2 seconds.")
    yes, no = st.columns(2)
    if yes.button("Yes, erase and load", key="adm_load_yes", type="primary", use_container_width=True):
        st.session_state.pop(CONFIRM_LOAD, None)
        with st.spinner(f"Loading {pending}…"):
            result = services.load_scenario(pending, staff_id)
        st.session_state.pop(SHOW_RANKING, None)
        ui.act(result)
    if no.button("Cancel", key="adm_load_no", use_container_width=True):
        st.session_state.pop(CONFIRM_LOAD, None)
        st.rerun()


# --- Live controls (L6, L7) -------------------------------------------------------------------


def live_controls(top: queries.TopBar, staff_id: int | None) -> None:
    st.subheader("Live controls")
    audience = queries.audience_status()
    if audience is None:
        st.caption("No audience profile yet: create one in the subletter window (New audience profile), "
                   "or load LIVE_BACKUP.")
    else:
        st.markdown(f"Audience profile: **{ui.md(audience.name)}** · {audience.n_swipes} "
                    f"swipe{'' if audience.n_swipes == 1 else 's'}")
        if not audience.ready:
            st.caption("The profile needs a verified school email and a request before it can be compared.")
    disabled = audience is None or not audience.ready
    left, right = st.columns(2)
    if left.button("Pick contrast pair", key="adm_pick", type="primary", disabled=disabled, use_container_width=True):
        result = services.save_contrast_pair(audience.user_id, staff_id)
        if result.ok:
            result = services.Result(True, "Contrast pair picked. The sublessor and landlord windows switch to A's "
                                           "people within about 2 seconds.")
        ui.act(result)
    showing = bool(st.session_state.get(SHOW_RANKING))
    label = "Hide ranking before/after swipes" if showing else "Show ranking before/after swipes"
    if right.button(label, key="adm_ranking", disabled=disabled, use_container_width=True):
        st.session_state[SHOW_RANKING] = not showing
        st.rerun()
    contrast_panel()
    if showing and not disabled:
        ranking_table(audience, top)


def contrast_panel() -> None:
    pair = queries.contrast_summary()
    if pair is None:
        return
    with st.container(border=True):
        st.markdown(f"**{ui.md(pair.summary)}** · gap {pair.gap_points} points")
        rank = f"  \nB's household ranks the profile #{pair.b_rank} of {pair.b_of}." if pair.b_rank else ""
        st.caption(f"A: {ui.md(pair.a_room)}  \nB: {ui.md(pair.b_room)}{rank}")
        if pair.warning:
            st.warning(pair.warning)
        st.caption(f"The sublessor window acts as A's sublessor and the landlord window as A's landlord "
                   f"({pair.a_landlord or 'none'}); the sublessor sidebar switches between A and B.")


def move_text(row: matching.RankRow) -> str:
    """A room's move between the two columns, seen from "Now"."""
    if row.other_rank == row.rank:
        return "same place"
    arrow = "▲" if row.other_rank > row.rank else "▼"
    return f"{arrow} was #{row.other_rank}"


def ranking_table(audience: queries.AudienceStatus, top: queries.TopBar) -> None:
    """L6: the rooms still in the deck, top 5 at 0 swipes next to the top 5 now. Both columns rank
    the same rooms, so the moves are what the swipes changed."""
    ranking = matching.ranking_before_after(audience.user_id)
    tags = dict(zip(top.contrast or (), (" (A)", " (B)")))

    def table(rows: tuple[matching.RankRow, ...], moves: bool) -> str:
        if not rows:
            return "No rooms left in the deck."
        head = "| # | Room | Match |" + (" Move |" if moves else "")
        lines = [head, "|---|---|---|" + ("---|" if moves else "")]
        lines += [f"| {r.rank} | {ui.md(r.neighborhood)}{tags.get(r.listing_id, '')} | {r.match_pct}% |"
                  + (f" {move_text(r)} |" if moves else "") for r in rows]
        return "\n".join(lines)

    left, right = st.columns(2)
    left.markdown("**At 0 swipes**\n\n" + table(ranking.before, False))
    right.markdown(f"**Now, after {audience.n_swipes} swipe{'' if audience.n_swipes == 1 else 's'}**\n\n"
                   + table(ranking.now, True))
    n = ranking.left_out
    st.caption(f"Both columns rank the rooms still in the deck. {n} room{'' if n == 1 else 's'} already "
               f"swiped {'is' if n == 1 else 'are'} left out.")


# --- Demo clock -------------------------------------------------------------------------------


def demo_clock(top: queries.TopBar, staff_id: int | None) -> None:
    st.subheader("Demo clock")
    st.markdown(f"Now: **{top.now:%a %b %d, %Y %H:%M}**")
    day, hours = st.columns(2)
    if day.button("+1 day", key="adm_day", use_container_width=True):
        ui.act(services.advance_clock(days=1, actor_id=staff_id))
    if hours.button(f"+{config.LANDLORD_TIMEOUT_HOURS} hours", key="adm_72h", use_container_width=True):
        ui.act(services.advance_clock(hours=config.LANDLORD_TIMEOUT_HOURS, actor_id=staff_id))
    deals = queries.clock_deals()
    by_id = {d.match_id: d for d in deals}
    deal = None
    if deals:
        if st.session_state.get("adm_deal") not in by_id:
            st.session_state["adm_deal"] = deals[0].match_id
        deal = by_id[st.selectbox("Deal", list(by_id), key="adm_deal", format_func=lambda i: by_id[i].label)]
    move_in, move_out = st.columns(2)
    for col, to, label, at in ((move_in, "move_in", "Jump to move-in", deal.move_in if deal else None),
                               (move_out, "move_out", "Jump to move-out", deal.move_out if deal else None)):
        passed = at is not None and at <= top.now
        waiting = to == "move_out" and deal is not None and not deal.moved_in  # step 8 follow-up C
        text = f"{label} ({at:%b %d})" if at else label
        if col.button(text, key=f"adm_{to}", disabled=deal is None or passed or waiting, use_container_width=True):
            ui.act(services.jump_clock(deal.match_id, to, actor_id=staff_id))
        if passed:
            col.caption(f"Already past ({at:%b %d, %Y %H:%M}).")
        elif waiting:
            col.caption(f"{services.MOVE_OUT_BEFORE_MOVE_IN[0]} {services.MOVE_OUT_BEFORE_MOVE_IN[1]}")
    if deal is None:
        st.caption("Jump to move-in and move-out need a deal with an agreement: one appears once a landlord "
                   "approves a subletter.")
    else:
        st.caption("Move-in is the agreement's start date and move-out its end date, at "
                   f"{config.CLOCK_JUMP_TIME:%H:%M}. With several deals, the most recently updated one is picked "
                   "first.")
    st.caption(f"Each move sends the reminders ({config.LANDLORD_REMINDER_HOURS} h) and expires the requests "
               f"({config.LANDLORD_TIMEOUT_HOURS} h) that fell due.")


# --- Switches ---------------------------------------------------------------------------------


def _follow(key: str, value: object) -> None:
    """Set a switch widget to the database's value when that value changed elsewhere (a scenario
    load, another admin window), and otherwise leave the driver's input alone."""
    seen = f"_db_{key}"
    if st.session_state.get(seen) != value or key not in st.session_state:
        st.session_state[key] = value
        st.session_state[seen] = value


def switches(top: queries.TopBar, staff_id: int | None) -> None:
    st.subheader("Switches")
    current = queries.switches()
    modes = [m.value for m in ModelMode]
    _follow("adm_mode", current.requested_mode)
    mode = st.radio("Ranking mode", modes, key="adm_mode", horizontal=True,
                    format_func=lambda m: config.MODEL_MODE_LABELS[m])
    if mode != current.requested_mode:
        ui.act(services.set_model_mode(mode, staff_id))
    if top.mode_label != matching.mode_label(current.requested_mode):
        st.caption(f"Models unavailable for this mode: {top.mode_label}.")
    _follow("adm_force_fail", current.force_fail)
    force = st.toggle("Force the student check to fail", key="adm_force_fail")
    if force != current.force_fail:
        ui.act(services.set_force_fail(force, staff_id))


# --- Staff review (R-FLAG-01, section 13.2) ---------------------------------------------------


def staff_review(staff_id: int | None) -> None:
    ui.redraw_on_change("_adm_staff_sig", queries.staff_signature)
    items = queries.staff_queue()
    waiting = [i for i in items if i.open]
    done = [i for i in items if not i.open]
    st.subheader(f"Staff review ({len(waiting)} open)")
    if not waiting:
        st.info("Nothing to review. Flagged listings, chat messages and like notes appear here within about "
                "2 seconds.")
    for item in waiting:
        with st.container(border=True):
            ui.markup(f"**{ui.esc(item.kind_label)}** · item {item.id}  \n"
                      f'<div class="chips">{ui.chips(item.reasons, "fail")}</div>'
                      f'<div class="card-line">{ui.esc(item.context)}</div>'
                      + (f'<div class="card-line">“{ui.esc(item.text)}”</div>' if item.text else ""))
            clear, fraud = st.columns(2)
            if clear.button("Clear", key=f"staff_clear_{item.id}", use_container_width=True):
                ui.act(services.clear_staff_item(item.id, staff_id))
            if fraud.button("Confirm fraud", key=f"staff_fraud_{item.id}", type="primary", use_container_width=True):
                ui.act(services.confirm_fraud(item.id, staff_id))
    if done:
        with st.expander(f"Resolved ({len(done)})"):
            for item in done:
                st.caption(f"{item.kind_label} · item {item.id} · {item.status_label} · {ui.md(item.context)}")
