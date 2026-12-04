"""Shared UI (CLAUDE.md sections 11.4, 14.1 and 14.6): the persona picker, the top bar, result
messages, the swipe cards and their buttons, deal cards with timelines, chat and notifications.

Views only read state (core/queries.py, core/matching.py) and call core/services.py; nothing here
writes to the database (tests/test_views.py). No custom JavaScript: plain Streamlit widgets plus
one small CSS block for big buttons and the card's large type. Every piece of text that came from
a person (names, notes, listing text, chat) is HTML-escaped before it goes into markup.
"""

import html
import re
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import streamlit as st

from core import config, queries, services
from core.events import EventKind
from core.matching import ListingCard, Reason, SubletterCard
from core.models import ListingStatus, MatchStatus, Role

CSS = """
<style>
div.stButton > button, div.stFormSubmitButton > button { min-height: 3rem; font-size: 1.1rem; font-weight: 600; }
.swipe-head { display: flex; gap: 1rem; align-items: stretch; margin-bottom: .6rem; }
.placeholder { flex: 1; background: #e9edf3; border-radius: 14px; min-height: 130px; display: flex;
  align-items: center; justify-content: center; font-size: 1.8rem; font-weight: 700; color: #4a5568; }
.match-pct { min-width: 9rem; text-align: center; border-radius: 14px; background: #edf6ee; padding: .8rem; }
.match-pct b { display: block; font-size: 3.2rem; line-height: 1; color: #1e7b34; }
.match-pct span { font-size: 1rem; color: #3d5a45; }
.top-pick { display: inline-block; background: #ffe58a; color: #5c4700; border-radius: 8px; padding: .15rem .6rem;
  font-weight: 700; margin-bottom: .4rem; }
.chips { margin: .25rem 0 .4rem 0; line-height: 2.1; }
.chip { display: inline-block; border-radius: 999px; padding: .15rem .7rem; margin: 0 .35rem .2rem 0;
  font-size: 1.02rem; border: 1px solid transparent; }
.chip.reason { background: #e3f4e6; color: #1b5e2b; border-color: #b8e0c0; }
.chip.watch { background: #fff1d6; color: #7a4b00; border-color: #f2cf8b; }
.chip.fact { background: #eef1f5; color: #384152; }
.chip.badge { background: #e7eefc; color: #23408e; font-size: .9rem; }
.chip.ok { background: #e3f4e6; color: #1b5e2b; font-size: .9rem; }
.chip.warn { background: #fff1d6; color: #7a4b00; font-size: .9rem; }
.chip.fail { background: #fde4e4; color: #8a1c1c; font-size: .9rem; }
.card-line { font-size: 1.1rem; margin: .15rem 0; }
.topbar { display: flex; gap: 1.5rem; flex-wrap: wrap; background: #f3f5f8; border-radius: 10px;
  padding: .35rem .9rem; font-size: .95rem; color: #384152; margin-bottom: .6rem; }
.topbar b { color: #1d2430; }
.step { display: inline-block; margin-right: .5rem; font-size: .92rem; }
.step.done { color: #1e7b34; } .step.current { color: #7a4b00; font-weight: 700; } .step.todo { color: #9aa3b2; }
/* Three windows tiled side by side are about 640 px each (section 14.6): stack the card head. */
@media (max-width: 760px) {
  .swipe-head { flex-direction: column-reverse; gap: .5rem; }
  .match-pct { min-width: 0; padding: .5rem; }
  .match-pct b { font-size: 2.8rem; }
  .placeholder { min-height: 70px; font-size: 1.4rem; }
  .topbar { gap: .4rem 1rem; font-size: .88rem; }
}
</style>
"""


# --- Status colors, the same in all four windows (section 14.6) --------------------------------
# Green: passed or going well. Amber: pending, waiting on someone, or a warning. Red: failed,
# refused or cancelled. Every status chip and status banner picks its color here.

OK, WARN, FAIL = "ok", "warn", "fail"
LISTING_TONES = {
    ListingStatus.LIVE.value: OK, ListingStatus.ON_HOLD.value: OK, ListingStatus.FILLED.value: OK,
    ListingStatus.REJECTED.value: FAIL, ListingStatus.BLOCKED.value: FAIL, ListingStatus.REMOVED.value: FAIL,
    ListingStatus.FLAGGED.value: FAIL,
}  # draft, pending_landlord, landlord_no_response: amber
DEAL_TONES = {
    MatchStatus.PROPOSED.value: WARN, MatchStatus.ROOMMATES_APPROVED.value: WARN,
    MatchStatus.LANDLORD_PENDING.value: WARN, MatchStatus.CANCELLED.value: FAIL,
}  # matched, landlord approved, signed, paid, moved in, completed: green


def listing_tone(status: str) -> str:
    return LISTING_TONES.get(status, WARN)


def deal_tone(status: str) -> str:
    return DEAL_TONES.get(status, OK)


def chip(text: str, tone: str) -> str:
    """One status chip (tone: OK, WARN or FAIL), or a "badge" or "fact" chip."""
    return f'<span class="chip {tone}">{esc(text)}</span>'


def check_chip(passed: bool, text: str, *, pending: bool = False) -> str:
    """A simulated check's chip: green when it passed; amber while it can still pass (a student
    not verified yet); red when it failed."""
    return chip(f"{text} · Simulated check", OK if passed else WARN if pending else FAIL)


def banner(tone: str, text: str) -> None:
    {OK: st.success, WARN: st.warning, FAIL: st.error}[tone](text)


def synthetic_chip() -> str:
    return chip(config.SYNTHETIC_BADGE, "badge")


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(text: Any) -> str:
    """HTML-escape, and keep "$" from starting LaTeX in Streamlit markdown."""
    return html.escape(str(text)).replace("$", "&#36;")


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|$~#])")


def md(text: Any) -> str:
    """Escape data for plain Streamlit markdown (no HTML): markdown, table and LaTeX characters
    show as typed. Use `esc` for markup that allows HTML."""
    return _MD_SPECIAL.sub(r"\\\1", str(text))


def money(amount: int) -> str:
    return f"${amount:,}"


def dates(start: date, end: date) -> str:
    if start.year == end.year:
        return f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"
    return f"{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}"


def chips(items: Sequence[str], kind: str) -> str:
    return "".join(f'<span class="chip {kind}">{esc(i)}</span>' for i in items)


def markup(body: str) -> None:
    st.markdown(body, unsafe_allow_html=True)


# --- Results and messages (R-UX-01) -----------------------------------------------------------

FLASH = "_flash"


def flash(result: services.Result, *, celebrate: bool = False) -> None:
    """Keep a service's answer for the next run (most actions rerun the page)."""
    st.session_state.setdefault(FLASH, []).append((result.ok, result.message, result.next_step, celebrate))


def render_flash() -> None:
    for ok, message, next_step, celebrate in st.session_state.pop(FLASH, []):
        show(ok, message, next_step)
        if celebrate:
            st.balloons()


def show(ok: bool, message: str, next_step: str = "") -> None:
    """A result: what happened and, for a refusal, what to do next (R-UX-01)."""
    (st.success if ok else st.error)(message)
    if next_step:
        st.info(f"Next: {next_step}" if not ok else next_step)


def act(result: services.Result, *, rerun: bool = True, celebrate: bool = False) -> services.Result:
    """Show a service's result after the rerun it triggers."""
    flash(result, celebrate=celebrate)
    if rerun:
        st.rerun()
    return result


def on_click(service: Callable[..., services.Result], *args: Any, **kwargs: Any) -> Callable[[], None]:
    """A button callback that calls a service and keeps its answer for the run the click starts.
    Streamlit runs a callback before the page, so a click runs the page once; an `if st.button():`
    handler followed by st.rerun() runs it twice (performance pass, 2026-12-04)."""

    def callback() -> None:
        flash(service(*args, **kwargs))

    return callback


# --- Persona picker and top bar (section 14.1) ------------------------------------------------


def persona_key(role: Role) -> str:
    return f"persona_{role.value}"


def set_pending_persona(role: Role, option: str) -> None:
    """Switch the "Acting as" dropdown on the next run (a widget's value can't change after it
    has been drawn in this run)."""
    st.session_state[f"_pending_{persona_key(role)}"] = option


def _marker(top: queries.TopBar, role: Role) -> tuple:
    """What the window follows: a scenario load (generation first), a new suggested persona, and,
    for the sublessor and landlord windows, every contrast pick, even one that picks the same pair
    after the driver switched to B (section 11.6: a pick moves them to A's people)."""
    pick = top.contrast_pick if role in (Role.SUBLESSOR, Role.LANDLORD) else None
    return top.generation, top.suggestions.get(role.value), pick


def persona_picker(role: Role, top: queries.TopBar, signups: dict[str, str] | None = None) -> str | None:
    """The sidebar "Acting as" dropdown. It follows the window's suggested persona whenever a
    scenario loads or the contrast pair is picked (both change the marker), and otherwise keeps the
    driver's choice."""
    key = persona_key(role)
    options = queries.personas(role, signups)
    values = [o.value for o in options]
    labels = {o.value: o.label for o in options}
    if not values:
        st.sidebar.info("No personas for this role yet: load a scenario in the admin window.")
        return None
    suggestion = top.suggestions.get(role.value)
    marker = _marker(top, role)
    pending = st.session_state.pop(f"_pending_{key}", None)
    seen = st.session_state.get(f"_seen_{key}")
    if seen != marker:
        st.session_state[f"_seen_{key}"] = marker
        if seen is not None and seen[0] != marker[0]:
            st.session_state.pop(key, None)  # a reset reuses ids: never keep a stale persona
        if suggestion in values:
            st.session_state[key] = suggestion
    if pending in values:
        st.session_state[key] = pending
    if st.session_state.get(key) not in values:
        existing = next((o.value for o in options if o.group != "new"), values[0])  # not a blank form
        st.session_state[key] = suggestion if suggestion in values else existing
    return st.sidebar.selectbox("Acting as", values, format_func=lambda v: labels.get(v, v), key=key)


CARD_PREFIX = "_card_"  # session keys of the cards held in place while acted on (`pinned`)
SEEN_MODE = "_seen_mode"


def release_cards() -> None:
    """Let every held card go, so the deck shows its new top card (after a ranking-mode switch)."""
    for key in [k for k in st.session_state if str(k).startswith(CARD_PREFIX)]:
        del st.session_state[key]


def top_bar(top: queries.TopBar) -> None:
    """Slim bar: scenario, demo clock, ranking mode (section 14.1), drawn with the page; the
    window's watcher (`live_watch`) redraws the page when any of them changes. When Demo Control
    switched the ranking mode, the held cards are let go so the deck re-ranks (F11). A mode switch
    keeps the persona: it isn't part of the persona marker."""
    seen_mode = st.session_state.get(SEEN_MODE)
    if seen_mode != top.mode_label:
        st.session_state[SEEN_MODE] = top.mode_label
        if seen_mode is not None:
            release_cards()
    markup(f'<div class="topbar"><span>Scenario: <b>{esc(top.scenario or "none")}</b></span>'
           f'<span>Demo clock: <b>{top.now:%a %b %d, %Y %H:%M}</b></span>'
           f'<span><b>{esc(top.mode_label)}</b></span></div>')


LIVE_SIGNATURE = "_live_sig"


def live_watch() -> None:
    """The window's one refreshing panel (section 14.1): every 2 s it compares
    `queries.change_signature()` (reset generation, scenario, newest event) with the one this run
    drew, and redraws the page when another window changed anything. It draws nothing and sits at
    the top of the page, outside any tab.

    Performance pass (2026-12-04): before, each panel (top bar, notifications, Likes you, deal
    cards, chat, spotlight, status card, dashboard) re-ran its own queries and model scoring
    every 2 s in every window: about 110 s of server time per idle minute with four windows, which
    queued every click behind it. Panels nested in tabs also crashed the browser page now and
    then ("Cannot set a node at a delta path", a blank window). Now a panel's work runs only when
    something changed, and the page draws everything in one run."""
    st.session_state[LIVE_SIGNATURE] = queries.change_signature()

    @st.fragment(run_every=config.LIVE_REFRESH)
    def watch() -> None:
        if queries.change_signature() != st.session_state.get(LIVE_SIGNATURE):
            st.rerun(scope="app")

    watch()


def count(n: int, word: str) -> str:
    """ "1 room", "2 rooms" (step 9: the deck read "1 rooms")."""
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def tabs(labels: list[str], name: str) -> Sequence[Any]:
    """A window's tabs, keyed so the open tab survives every full redraw: another window's action,
    a sent message, a banner that comes or goes above the tabs (step 9: without a key the window
    jumped back to its first tab)."""
    return st.tabs(labels, key=f"_tabs_{name}", on_change="rerun")


def waiting_for_scenario() -> None:
    """A load resets the database, then builds the preset in many steps and records the scenario
    name last: until then the window waits instead of drawing a half-built state, and redraws
    within about 2 s once the scenario is there (the window's watcher, R-UX-01)."""
    st.info("No scenario is loaded yet, or one is loading right now.")
    st.caption("Next: load a scenario in the admin window. This window follows within about 2 seconds.")


def when(at: Any) -> str:
    return f"{at:%a %b %d, %H:%M}"


def persona_header(me: queries.UserView) -> None:
    status = (check_chip(True, "Verified") if me.verified else check_chip(False, "Locked") if me.locked
              else check_chip(False, "Not verified", pending=True))
    school = f" · {esc(me.school)}" if me.school else ""
    markup(f"### {esc(me.name)}{school}\n"
           f'<div class="chips">{synthetic_chip()}{status}</div>')


def verify_panel(me: queries.UserView, retry_email: str = "") -> None:
    """R-TRUST-02: the school-email check failed or hasn't run; retry with a school address."""
    if me.locked:
        show(False, f"This account is locked after {config.MAX_VERIFY_TRIES} failed school-email checks.",
             "Ask staff to unlock it, or start a new profile.")
        return
    st.warning(f"Your school email isn't verified yet ({me.tries_left} "
               f"{'try' if me.tries_left == 1 else 'tries'} left). Simulated check: it must end in .edu.")
    key = f"retry_email_{me.id}"
    if key not in st.session_state:
        st.session_state[key] = retry_email or me.email
    with st.form(f"verify_{me.id}"):
        email = st.text_input("School email", key=key)
        if st.form_submit_button("Check my school email", type="primary"):
            act(services.verify_school_email(me.id, email))


# --- Swipe cards (section 11.4) ---------------------------------------------------------------


def _reason_chips(reasons: Sequence[Reason], watchouts: Sequence[Reason]) -> str:
    return (f'<div class="chips">{chips(["✓ " + r.text for r in reasons], "reason")}'
            f'{chips(["! " + w.text for w in watchouts], "watch")}</div>')


def _head(place: str, pct: int, top_pick: bool) -> str:
    pick = '<div class="top-pick">★ Top pick today</div>' if top_pick else ""
    return (f'{pick}<div class="swipe-head"><div class="placeholder">{esc(place)}</div>'
            f'<div class="match-pct"><b>{pct}%</b><span>match</span></div></div>')


ROOM_TYPES = {"private_room": "Private room", "shared_room": "Shared room", "entire_unit": "Entire unit"}


def listing_card(card: ListingCard) -> None:
    """A room as the subletter sees it. No address or scraped identifier exists to show."""
    with st.container(border=True):
        markup(_head(card.neighborhood, card.match_pct, card.top_pick))
        when = dates(card.start_date, card.end_date)
        adjusted = " <i>(dates set for the demo)</i>" if card.dates_adjusted else ""
        kind = ROOM_TYPES.get(card.room_type, card.room_type)
        markup(f'<div class="card-line"><b>{money(card.rent)}/month</b> · {esc(when)}{adjusted} · {esc(kind)}</div>'
               f'<div class="card-line">{esc(card.commute_label)}</div>'
               + _reason_chips(card.reasons, card.watchouts))
        if card.warning:
            st.warning(card.warning)
        verified = check_chip(True, "Verified") if card.sublessor_verified else ""
        school = f", {esc(card.sublessor_school)}" if card.sublessor_school else ""
        markup(f'<div class="chips"><span class="chip badge">{esc(card.badge)}</span>{verified}</div>'
               f'<div class="card-line">Sublessor: {esc(card.sublessor_name)}{school}</div>'
               + (f'<div class="chips">{chips(card.facts, "fact")}</div>' if card.facts else ""))
        household = " · ".join(f"{k}: {v}" for k, v in card.household.items())
        roommates = ", ".join(card.roommate_names) or "none"
        markup(f'<div class="card-line">Household: {esc(household)}</div>'
               f'<div class="card-line">Roommates staying: {esc(roommates)}</div>')
        st.caption(card.generated_description)
        if card.listing_text:
            st.caption(f"From the sublessor: “{card.listing_text}”")


def subletter_card(card: SubletterCard) -> None:
    """A subletter as the household sees them: first name, school, dates, answers, note and
    badges only (R-PRIV-01)."""
    with st.container(border=True):
        markup(_head(card.first_name, card.match_pct, card.top_pick))
        school = esc(card.school) if card.school else "school not given"
        audience = '<span class="chip warn">Audience profile</span>' if card.is_audience else ""
        verified = check_chip(True, "Verified") if card.verified else ""
        markup(f'<div class="card-line"><b>{esc(card.first_name)}</b> · {school} · '
               f'{esc(dates(card.start_date, card.end_date))}</div>'
               + _reason_chips(card.reasons, card.watchouts)
               + f'<div class="chips"><span class="chip badge">{esc(card.badge)}</span>{verified}{audience}</div>')
        if card.warning:
            st.warning(card.warning)
        answers = " · ".join(f"{k}: {v}" for k, v in card.answers.items())
        markup(f'<div class="card-line">Answers: {esc(answers)}</div>')
        if card.note:
            markup(f'<div class="card-line">Note with their like: “{esc(card.note)}”</div>')


def learning_bar(n_swipes: int, cf_weight: float, mode_label: str) -> None:
    """ "Learning from your swipes: n" and the CF weight bar (section 11.4)."""
    st.progress(min(1.0, cf_weight), text=f"Learning from your swipes: {n_swipes} · "
                                          f"weight of your swipe history {round(100 * cf_weight)}%")
    st.caption(mode_label)


WHOLE_ROOM = "Whole room"


def listing_swipe_form(card: ListingCard, key: str, on_choice: Callable[[dict[str, Any]], None],
                       note_default: str = "") -> None:
    """✕ Pass / ♥ Like for one room. A like can target a detail chip and carry a note (<= 140
    characters); a pass can carry a reason chip. A click calls `on_choice(choice)` as the button's
    callback, so the swipe runs the page once (see `on_click`)."""
    detail_key, note_key, reason_key = (f"{k}_{key}_{card.listing_id}" for k in ("detail", "note", "reason"))

    def submit(liked: bool) -> None:
        detail, note, reason = (st.session_state.get(k) for k in (detail_key, note_key, reason_key))
        on_choice({"liked": liked, "target_detail": None if not detail or detail == WHOLE_ROOM else detail,
                   "note": (note or None) if liked else None, "pass_reason": reason if not liked else None})

    with st.form(f"swipe_{key}_{card.listing_id}", border=False):
        st.pills("Like a detail (optional)", [WHOLE_ROOM, *card.facts], default=WHOLE_ROOM, key=detail_key)
        st.text_input("Note with your like (optional)", value=note_default, max_chars=config.LIKE_NOTE_MAX_CHARS,
                      key=note_key)
        st.pills("Why pass? (optional)", list(config.PASS_REASONS), format_func=config.PASS_REASONS.get,
                 key=reason_key)
        left, right = st.columns(2)
        left.form_submit_button("✕ Pass", use_container_width=True, on_click=submit, args=(False,))
        right.form_submit_button("♥ Like", type="primary", use_container_width=True, on_click=submit, args=(True,))


def subletter_swipe_form(card: SubletterCard, key: str, on_choice: Callable[[dict[str, Any]], None]) -> None:
    """✕ Pass / ♥ Like for one subletter; a click calls `on_choice(choice)` as its callback."""
    reason_key = f"reason_{key}_{card.user_id}"

    def submit(liked: bool) -> None:
        on_choice({"liked": liked, "pass_reason": st.session_state.get(reason_key) if not liked else None})

    with st.form(f"swipe_{key}_{card.user_id}", border=False):
        st.pills("Why pass? (optional)", list(config.PASS_REASONS), format_func=config.PASS_REASONS.get,
                 key=reason_key)
        left, right = st.columns(2)
        left.form_submit_button("✕ Pass", use_container_width=True, on_click=submit, args=(False,))
        right.form_submit_button("♥ Like", type="primary", use_container_width=True, on_click=submit, args=(True,))


def pinned(key: str, ids: Sequence[int]) -> int | None:
    """The card being acted on stays put until it is swiped, even if other windows' swipes re-rank
    the deck meanwhile; then the best remaining card is shown (section 14.1)."""
    current = st.session_state.get(key)
    if current in ids:
        return current
    st.session_state[key] = ids[0] if ids else None
    return st.session_state[key]


# --- Deals: timeline, actions, agreement and chat (sections 7, 14.2-14.3) ----------------------


def timeline(steps: Sequence[queries.Step]) -> None:
    marks = {"done": "●", "current": "◐", "todo": "○"}
    markup("".join(f'<span class="step {s.state}">{marks[s.state]} {esc(s.label)}'
                   + (f" ({s.at:%b %d})" if s.at and s.state == "done" else "") + "</span>" for s in steps))


PAYMENT_KINDS = {"first_month": "First month", "deposit": "Deposit", "fee": "Platform fee"}
PAYMENT_STATUS = {"held": "Held", "released_to_sublessor": "Released to the sublessor",
                  "returned_to_subletter": "Returned to the subletter", "charged": "Charged to the sublessor"}


def deal_card(m: queries.MatchView, me: queries.UserView) -> None:
    """One match: status, timeline and the next action for this side (buttons call services)."""
    with st.container(border=True):
        who = f"{m.other_name}" + (f" ({m.other_school})" if m.other_school else "")
        markup(f"**{esc(who)}** · {esc(m.neighborhood)} · {money(m.rent)}/month  \n"
               + chip(m.status_label, deal_tone(m.status)))
        timeline(m.steps)
        if m.status == MatchStatus.CANCELLED.value:
            st.info(m.cancel_text or "This match was cancelled.")
            return
        sublessor = m.my_side == "sublessor"
        k = f"{m.id}_{me.id}"
        if m.status == MatchStatus.MATCHED.value and sublessor:
            st.button("Propose sublet", key=f"propose_{k}", type="primary",
                      on_click=on_click(services.propose_sublet, m.id, me.id))
        if m.status == MatchStatus.PROPOSED.value:
            st.write("Roommate approvals (simulated):")
            for a in m.roommates:
                cols = st.columns([2, 1, 1])
                cols[0].write(f"{a.name}: {a.decision}")
                if sublessor and a.decision == "pending":
                    cols[1].button(f"Approve ({a.name})", key=f"rm_ok_{a.id}_{me.id}",
                                   on_click=on_click(services.roommate_decide, a.id, approve=True))
                    cols[2].button(f"Reject ({a.name})", key=f"rm_no_{a.id}_{me.id}",
                                   on_click=on_click(services.roommate_decide, a.id, approve=False,
                                                     reason="Roommate declined"))
        if m.status == MatchStatus.LANDLORD_PENDING.value:
            st.info(f"Waiting for {m.landlord_company or 'the landlord'} to approve this subletter "
                    f"(reminder after {config.LANDLORD_REMINDER_HOURS} h, expires after {config.LANDLORD_TIMEOUT_HOURS} h).")
        if m.agreement is not None:
            agreement(m, me, k)
        if m.status in (MatchStatus.MOVED_IN.value, MatchStatus.COMPLETED.value) and not m.outcome_answered:
            st.write("Did it work out?")
            cols = st.columns(2)
            cols[0].button("Yes", key=f"out_yes_{k}", on_click=on_click(services.record_outcome, m.id, me.id,
                                                                        worked_out=True))
            cols[1].button("No", key=f"out_no_{k}", on_click=on_click(services.record_outcome, m.id, me.id,
                                                                      worked_out=False))


def agreement(m: queries.MatchView, me: queries.UserView, k: str) -> None:
    a = m.agreement
    sublessor = m.my_side == "sublessor"
    st.markdown(f"**Agreement:** {money(a.rent)}/month · deposit {money(a.deposit)} · "
                f"{esc(dates(a.start_date, a.end_date))}  \n"
                f"Signed by sublessor: {'yes' if a.signed_by_sublessor else 'not yet'} · "
                f"by subletter: {'yes' if a.signed_by_subletter else 'not yet'}"
                + (f"  \nSublessor's fee when confirmed: {money(a.fee)}" if sublessor else ""))
    if a.address:  # R-PRIV-01: only on the signed agreement
        st.markdown(f"**Address:** {esc(a.address)}")
    mine_signed = a.signed_by_sublessor if sublessor else a.signed_by_subletter
    if m.status == MatchStatus.LANDLORD_APPROVED.value and not mine_signed:
        st.button("Sign", key=f"sign_{k}", type="primary", on_click=on_click(services.sign_agreement, m.id, me.id))
    if m.status == MatchStatus.SIGNED.value and not sublessor:
        st.button("Pay first month + deposit (simulated)", key=f"pay_{k}", type="primary",
                  on_click=on_click(services.pay, m.id, me.id))
    if m.payments:
        st.markdown("  \n".join(f"{PAYMENT_KINDS.get(kind, kind)} {money(amount)}: **{PAYMENT_STATUS.get(status, status)}**"
                                " (simulated)" for kind, amount, status in m.payments))
    if m.status == MatchStatus.PAID.value and not sublessor:
        st.button("Confirm move-in", key=f"movein_{k}", type="primary",
                  on_click=on_click(services.confirm_move_in, m.id, me.id))
    if m.status == MatchStatus.MOVED_IN.value and sublessor:
        st.button("Room checked", key=f"checked_{k}", type="primary",
                  on_click=on_click(services.room_checked, m.id, me.id))


def matches_section(me: queries.UserView, demo_message: str = "") -> None:
    """Deal cards and the chat of one open match. The window redraws when another window changes
    a deal or sends a message (`live_watch`); the send form keeps what is typed."""
    found = queries.matches_for(me.id)
    if not found:
        st.info("No matches yet. A match needs a like from both sides; chat opens when you match.")
    for m in found:
        deal_card(m, me)
    chats = [m for m in found if m.status != MatchStatus.CANCELLED.value]
    if not chats:
        return
    st.subheader("Chat")
    labels = {m.id: f"{m.other_name} · {m.neighborhood}" for m in chats}
    match_id = st.selectbox("Chat with", list(labels), format_func=labels.get, key=f"chat_pick_{me.id}")
    chat_messages(match_id, me.id)
    key = f"chat_text_{me.id}_{match_id}"
    if demo_message:
        st.button("Fill demo values", key=f"chat_fill_{me.id}_{match_id}",
                  on_click=lambda: st.session_state.__setitem__(key, demo_message))
    def send() -> None:
        result = services.send_message(match_id, me.id, st.session_state.get(key) or "")
        if not result.ok:
            flash(result)

    with st.form(f"chat_form_{me.id}_{match_id}", clear_on_submit=True, border=False):
        st.text_input("Message", max_chars=config.MESSAGE_MAX_CHARS, key=key)
        st.form_submit_button("Send", on_click=send)


def chat_messages(match_id: int, viewer_id: int) -> None:
    found = queries.messages(match_id, viewer_id)
    if not found:
        st.caption("No messages yet. Say hi!")
    for msg in found:
        with st.chat_message("user" if msg.mine else "assistant", avatar="🙂" if msg.mine else "💬"):
            st.markdown(f"**{esc(msg.sender_name)}**: {esc(msg.text)}", unsafe_allow_html=True)
            if msg.warning:
                st.warning(msg.warning)


# --- Notifications (section 3: events with `notify`) ------------------------------------------

def _banner_key(user_id: int) -> str:
    return f"_match_banner_{user_id}"


def _notes_seen_key(user_id: int) -> str:
    return f"_notes_seen_{user_id}"


def mark_notifications_seen(user_id: int) -> None:
    """After this window's own action (a like that made a match), skip the notifications it
    caused: they are for the other window."""
    st.session_state.pop(_notes_seen_key(user_id), None)


def notifications(user_id: int) -> None:
    """Sidebar list of this persona's notifications. New ones pop up as a toast; the window's
    watcher redraws the page when one arrives (`live_watch`), so this run already shows what it
    changed (a match, a listing decision). A new match also sets the "It's a match!" banner."""
    seen_key = _notes_seen_key(user_id)
    notes = queries.notifications(user_id)
    newest = max((n.id for n in notes), default=0)
    seen = st.session_state.get(seen_key)
    if seen is None:
        st.session_state[seen_key] = newest  # don't replay old ones in a new window
    elif newest > seen:
        fresh = [n for n in notes if n.id > seen]
        st.session_state[seen_key] = newest
        for n in reversed(fresh):
            st.toast(n.text)
        if any(n.kind == EventKind.MATCH_CREATED.value for n in fresh):
            st.session_state[_banner_key(user_id)] = True
    with st.sidebar.expander(f"Notifications ({len(notes)})", expanded=False):
        for n in notes[:8]:
            st.caption(f"{n.at:%b %d %H:%M} · {n.text}")


def match_banner(user_id: int) -> None:
    """ "It's a match!" in the window that didn't make the last like (L10)."""
    if st.session_state.get(_banner_key(user_id)):
        st.success("It's a match! Chat is open in Matches.")
        st.button("OK", key=f"match_banner_ok_{user_id}",
                  on_click=lambda: st.session_state.__setitem__(_banner_key(user_id), False))


def fill_button(label: str, values: dict[str, Any], disabled: bool = False, key: str | None = None) -> None:
    """ "Fill demo values" (section 14.1): sets the form's widgets before they are drawn."""

    def fill() -> None:
        for k, v in values.items():
            st.session_state[k] = v

    st.button(label, on_click=fill, disabled=disabled, key=key)


def radio_answers(prefix: str, questions: dict[str, Sequence[str]], labels: dict[str, dict[str, str]],
                  titles: dict[str, str]) -> dict[str, str]:
    """One horizontal radio per fixed question (section 7)."""
    out = {}
    for q, choices in questions.items():
        out[q] = st.radio(titles.get(q, q), list(choices), format_func=lambda a, q=q: labels[q].get(a, a),
                          horizontal=True, key=f"{prefix}_{q}")
    return out


QUESTION_TITLES = {"bedtime": "Bedtime", "cleanliness": "Tidiness", "guests": "Guests", "noise": "Noise at home",
                   "smoking": "Smoking", "pets": "Pets"}


def set_state(key: str, value: Any) -> Callable[[], None]:
    """A button callback that sets one session key (picking a card to review, going back)."""
    return lambda: st.session_state.__setitem__(key, value)


def pop_state(key: str) -> Callable[[], None]:
    return lambda: st.session_state.pop(key, None)
