"""Admin window (CLAUDE.md section 14.5): Demo Control (the scenario loader, live controls, demo
clock, switches and the Add listing helper), the staff review queue, the dashboard (from events
only, R-LOG-01) and the model card (models/model_card.json).

Every control calls core/services.py, acting as the staff persona (Pat); nothing here writes to
the database (section 19). What an admin action changes reaches the other windows within about
2 s, because every action writes an event and each window's watcher redraws it on a new event
(components.live_watch): a scenario load or a contrast pick changes their suggested persona, a
mode switch re-ranks their deck (components.top_bar). This window redraws the same way when
another window acts (the audience profile, a deal, a flagged item, the dashboard's events).

Jump to move-in / move-out act on one deal: the "Deal" picker lists deals with an agreement that
aren't finished, most recently updated first, and defaults to the first. Move-in is the
agreement's start date and move-out its end date, both at CLOCK_JUMP_TIME (09:00); move-out waits
until move-in is confirmed for that deal (step 8 follow-up C). Every clock
move runs the 48 h reminders and 72 h expiries that fell due, stamped at their due times.
"""

from collections.abc import Sequence
from typing import Any

import streamlit as st

from core import config, matching, queries, services
from core.models import ModelMode
from seed import cast
from views import components as ui

CONFIRM_LOAD = "_adm_confirm_load"
SHOW_RANKING = "_adm_show_ranking"


def render(option: str | None, top: queries.TopBar) -> None:
    staff_id = int(option.removeprefix(queries.USER_PREFIX)) if option and option.startswith(queries.USER_PREFIX) else None
    st.header("Admin")
    control, review, dashboard, card = ui.tabs(["Demo Control", "Staff review", "Dashboard", "Model card"], "admin")
    with control:
        scenario_loader(top, staff_id)
        live_controls(top, staff_id)
        demo_clock(top, staff_id)
        switches(top, staff_id)
        add_listing(staff_id)
    with review:
        staff_review(staff_id)
    with dashboard:
        dashboard_panel()
    with card:
        model_card_page()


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
            left, right = st.columns(2)
            if item.decided_by == "approve_reject":  # an ownership review (R-TRUST-04)
                if left.button("Reject", key=f"staff_reject_{item.id}", use_container_width=True):
                    ui.act(services.reject_ownership_review(item.id, staff_id))
                if right.button("Approve", key=f"staff_approve_{item.id}", type="primary", use_container_width=True):
                    ui.act(services.approve_ownership_review(item.id, staff_id))
                continue
            if left.button("Clear", key=f"staff_clear_{item.id}", use_container_width=True):
                ui.act(services.clear_staff_item(item.id, staff_id))
            if right.button("Confirm fraud", key=f"staff_fraud_{item.id}", type="primary", use_container_width=True):
                ui.act(services.confirm_fraud(item.id, staff_id))
    if done:
        with st.expander(f"Resolved ({len(done)})"):
            for item in done:
                st.caption(f"{item.kind_label} · item {item.id} · {item.status_label} · {ui.md(item.context)}")


# --- Add listing helper (F10, section 14.5) ---------------------------------------------------


def add_listing(staff_id: int | None) -> None:
    room = cast.ADD_LISTING_ROOM
    name = cast.sublessor(room.sublessor).name
    st.subheader("Add listing")
    owner = queries.user_by_persona(room.sublessor)
    added = owner is not None and bool(queries.listings_of(owner))
    label = (f"Add listing: {name}'s {room.neighborhood} room ({ui.money(room.rent)}, "
             f"{room.start:%b %d} to {room.end:%b %d})")
    if st.button(label, key="adm_add_listing", disabled=added, use_container_width=True):
        ui.act(services.add_demo_listing(staff_id))
    if added:
        st.caption(f"{name}'s room is already listed. Load a scenario to start over.")
    else:
        st.caption(f"{name} signs up and lists the room, and {cast.landlord(room.landlord).company} approves it, "
                   "so it goes live and every waitlisted subletter it fits gets an alert (F10).")


# --- Dashboard (section 14.5, R-LOG-01) -------------------------------------------------------


def _rows_table(rows: tuple[queries.DashboardRow, ...]) -> str:
    lines = ["| | Counts | Preset setup | This run | Total |", "|---|---|---:|---:|---:|"]
    lines += [f"| {ui.md(r.label)} | {r.unit} | {r.setup} | {r.run} | **{r.total}** |" for r in rows]
    return "\n".join(lines)


def dashboard_panel() -> None:
    """Drawn with the page; the window redraws when a new event arrives (`components.live_watch`),
    and every number here comes from events."""
    d = queries.dashboard()
    st.subheader("Dashboard")
    st.caption(f"Computed only from events (R-LOG-01). It counts everything since the background population "
               f"loaded: the preset's own setup ({ui.count(d.setup_events, 'event')}) and this run "
               f"({ui.count(d.run_events, 'event')} since the scenario loaded). Updates within about 2 seconds "
               "of each event.")
    filled, days = st.columns(2)
    filled.metric("Listings filled before move-out", f"{d.filled_before_move_out} of {d.live_listings}",
                  help="Listings whose agreement was signed on or before the day the sublessor moves out "
                       "(the listing's start date), of every listing live in this scenario.")
    days.metric("Median days from listing to signed agreement",
                "none signed yet" if d.median_days_to_signed is None else f"{d.median_days_to_signed:.1f}",
                help="From the listing's creation (rooms in the starting population: from the load) to the "
                     "signed agreement, on the demo clock.")
    if d.median_days_to_signed is not None:
        st.caption(f"{d.signed_listings} listing{'' if d.signed_listings == 1 else 's'} with a signed "
                   "agreement. Days are on the demo clock: a run with no clock jumps reads 0.0.")
    st.markdown("**Funnel**\n\n" + _rows_table(d.funnel))
    st.caption("Each step counts its own unit: students, listings, people who swiped, or deals.")
    st.markdown("**Drop-off reasons**\n\n" + _rows_table(d.dropoffs))


# --- Model card (sections 12.5 and 14.5) ------------------------------------------------------
#
# The charts are plain Vega-Lite specs. st.line_chart and st.bar_chart build and validate an
# Altair chart on every run, which was 60% of the admin window's run (about 0.4 s); the admin
# window redraws on every event, so it paid that each time (performance pass, 2026-12-04).


def curve_spec(curve: Sequence[Any]) -> dict[str, Any]:
    """The learning curve: precision@5 at each k, one line per method (queries.CURVE_METHODS)."""
    methods = list(queries.CURVE_METHODS.values())
    return {
        "data": {"values": [{"k": p.k, "Method": p.method, "Precision@5": p.mean} for p in curve]},
        "mark": {"type": "line", "point": True},
        "encoding": {
            "x": {"field": "k", "type": "quantitative", "title": "Swipes of history (k)",
                  "axis": {"values": sorted({p.k for p in curve})}},
            "y": {"field": "Precision@5", "type": "quantitative", "title": "Precision@5"},
            "color": {"field": "Method", "type": "nominal", "sort": methods, "scale": {"domain": methods}},
            "tooltip": [{"field": "Method"}, {"field": "k"}, {"field": "Precision@5", "format": ".3f"}],
        },
    }


def factors_spec(factors: Sequence[tuple[str, float]]) -> dict[str, Any]:
    """One model's top factors as horizontal bars, largest first."""
    return {
        "data": {"values": [{"Factor": f, "Importance": v} for f, v in factors]},
        "mark": "bar",
        "encoding": {
            "y": {"field": "Factor", "type": "nominal", "sort": "-x", "title": None},
            "x": {"field": "Importance", "type": "quantitative", "title": "Importance"},
            "tooltip": [{"field": "Factor"}, {"field": "Importance"}],
        },
    }



def model_card_page() -> None:
    card = queries.model_card()
    st.subheader("Model card")
    if card is None:
        st.error("The model card is missing or unreadable (models/model_card.json).")
        st.info("Next: retrain the models (python -m ml.train), then reload this page.")
        return
    rows = card.rows
    ui.markup(f'<div class="chips">{ui.chips(["Data source: " + card.data_source], "badge")}</div>')
    st.caption(ui.md(card.data_note))
    st.markdown(f"Training data: **{rows['subletters']}** synthetic subletters, **{rows['listings']}** rooms, "
                f"**{rows['subletter_swipes']:,}** subletter swipes and **{rows['household_swipes']:,}** household "
                f"swipes ({rows['mutual_likes']:,} mutual likes). Held-out test: {card.evaluation['users']} "
                f"subletters, {card.evaluation['cards']} cards.")

    st.markdown("**How each method ranks held-out subletters' cards**")
    table = ["| Method | ROC AUC | Precision@5 |", "|---|---:|---:|"]
    table += [f"| {ui.md(r.label)} | {'' if r.roc_auc is None else f'{r.roc_auc:.3f}'} | "
              f"{r.precision:.3f} ± {r.precision_se:.3f} |" for r in card.comparison]
    st.markdown("\n".join(table))

    st.markdown("**Learning curve: precision@5 after k swipes of history**")
    st.vega_lite_chart(curve_spec(card.curve), width="stretch")
    st.info(card.curve_line)
    with st.expander("Curve numbers (mean ± se over held-out subletters)"):
        ks = sorted({p.k for p in card.curve})
        lines = ["| Method | " + " | ".join(f"k = {k}" for k in ks) + " |", "|---|" + "---:|" * len(ks)]
        for method in queries.CURVE_METHODS.values():
            cells = {p.k: f"{p.mean:.3f} ± {p.se:.3f}" for p in card.curve if p.method == method}
            lines.append(f"| {method} | " + " | ".join(cells[k] for k in ks) + " |")
        st.markdown("\n".join(lines))

    st.markdown("**Top factors** (LightGBM feature importance)")
    for col, (title, factors) in zip(st.columns(2), card.top_factors.items()):
        col.markdown(f"*{ui.md(title)}*")
        col.vega_lite_chart(factors_spec(factors), width="stretch")

    notes = queries.data_notes()
    redated = ", ".join(f"{n} in {period}" for period, n in notes.dates_set.items())
    st.markdown("**Notes from the data card**")
    st.markdown(
        f"- The demo pool has **{notes.pool_rooms} rooms**: {notes.real_rooms} real scraped rooms and "
        f"**{notes.synthetic_rooms} synthetic rooms**, added so every live-form answer has rooms to show.\n"
        f"- Dates set for the demo, not the poster's own: {sum(notes.dates_set.values())} real rooms ({redated}). "
        "Almost no scraped room has real dates in fall 2027.\n"
        f"- Real room facts come from the frozen snapshot (SHA-256 `{card.snapshot_sha256[:12]}…`); sublessors, "
        "households and swipes are generated.")
    for limitation in card.limitations:
        st.caption(ui.md(limitation))
