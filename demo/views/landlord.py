"""Landlord window (CLAUDE.md section 14.4): the account badge, one approval queue with two kinds
of item ("Listing" and "Subletter for unit"), and the landlord's units with their current deals.

Approve, or Reject with a reason from LANDLORD_REJECT_REASONS: both buttons work whatever the
landlord's `demo_response` is (section 10: demo_response never fires by itself). The queue and the
units redraw within about 2 s when another window changes them; the buttons are drawn in the main
run, so they never refresh under the driver (section 14.1). About a subletter the landlord sees
first name, school, dates, answers and match facts only (R-PRIV-01).
"""

import streamlit as st

from core import config, queries, services
from core.models import ListingStatus
from views import components as ui


def render(option: str | None, top: queries.TopBar) -> None:
    if option is None:
        return
    me = queries.user(int(option.removeprefix(queries.USER_PREFIX)))
    account = queries.landlord_account(me.id) if me else None
    if me is None or account is None:
        st.info("That account no longer exists. Pick another one under Acting as.")
        return
    ui.notifications(me.id)
    ui.redraw_on_change(f"_lsig_{me.id}", lambda: queries.landlord_signature(me.id))
    st.header(account.company)
    ui.markup(f'<div class="chips"><span class="chip badge">{ui.esc(config.SYNTHETIC_BADGE)}</span>'
              f'<span class="chip {"ok" if account.verified else "fail"}">'
              f'{"Verified account" if account.verified else "Account not verified"} · Simulated check</span></div>')
    if not account.verified:
        ui.show(False, account.reason, account.next_step)
    queue(me.id)
    units(me.id)


# --- Approval queue (R-TRUST-01, R-TRUST-03) --------------------------------------------------


def queue(user_id: int) -> None:
    items = queries.landlord_queue(user_id)
    st.subheader(f"Approval queue ({len(items)})")
    if not items:
        st.info("No requests waiting. New listings and subletters to approve appear here within about 2 seconds.")
    for item in items:
        with st.container(border=True):
            if item.kind == "listing":
                listing_item(item)
            else:
                subletter_item(item)
            due = (f"Requested {ui.when(item.requested_at)} · reminder {ui.when(item.remind_at)}"
                   + (" (sent)" if item.reminded else "") + f" · expires {ui.when(item.expire_at)}")
            st.caption(due)
            actions(user_id, item)


def _verified_chip(verified: bool) -> str:
    return '<span class="chip ok">Verified · Simulated check</span>' if verified else \
        '<span class="chip warn">Not verified · Simulated check</span>'


def listing_item(item: queries.QueueItem) -> None:
    l = item.listing
    adjusted = " <i>(dates set for the demo)</i>" if l.dates_adjusted else ""
    school = f", {ui.esc(item.sublessor_school)}" if item.sublessor_school else ""
    ui.markup(f"**Listing** · {ui.esc(l.neighborhood)} · {ui.money(l.rent)}/month  \n"
              f'<div class="card-line">{ui.esc(ui.dates(l.start_date, l.end_date))}{adjusted}</div>'
              f'<div class="chips"><span class="chip badge">{ui.esc(l.badge)}</span>{ui.chips(l.facts, "fact")}</div>'
              f'<div class="card-line">Sublessor: {ui.esc(item.sublessor_name)}{school}</div>'
              f'<div class="chips">{_verified_chip(item.sublessor_verified)}</div>'
              f'<div class="card-line">Household: {ui.esc(" · ".join(f"{k}: {v}" for k, v in l.household.items()))}</div>'
              f'<div class="card-line">Roommates staying: {ui.esc(", ".join(l.roommates) or "none")}</div>')
    if l.listing_text:
        st.warning(f"From the sublessor: “{ui.md(l.listing_text)}”")
    st.caption(l.description)


def subletter_item(item: queries.QueueItem) -> None:
    l = item.listing
    school = ui.esc(item.subletter_school) if item.subletter_school else "school not given"
    their = ui.dates(item.their_start, item.their_end) if item.their_start else "no active request"
    sublet = ui.dates(item.sublet_start, item.sublet_end) if item.sublet_start else "—"
    covered = f" ({item.covered_pct}% of their dates)" if item.covered_pct is not None else ""
    approved = ", ".join(item.roommates_approved) or "none"
    answers = " · ".join(f"{k}: {v}" for k, v in (item.answers or {}).items())
    ui.markup(f"**Subletter for unit** · {ui.esc(l.neighborhood)} · {ui.money(l.rent)}/month "
              f"({ui.esc(item.sublessor_name)}'s room)  \n"
              f'<div class="card-line"><b>{ui.esc(item.subletter_name)}</b> · {school}</div>'
              f'<div class="chips"><span class="chip badge">{ui.esc(config.SYNTHETIC_BADGE)}</span>'
              f'{_verified_chip(item.subletter_verified)}</div>'
              f'<div class="card-line">Their dates: {ui.esc(their)} · the sublet would run {ui.esc(sublet)}'
              f'{ui.esc(covered)}</div>'
              f'<div class="card-line">Answers: {ui.esc(answers)}</div>'
              f'<div class="card-line">Matched {ui.esc(ui.when(item.matched_at))} · roommates who approved: '
              f'{ui.esc(approved)}</div>')


def actions(user_id: int, item: queries.QueueItem) -> None:
    """Approve, or Reject with a reason (either works whatever demo_response is, section 10)."""
    decide = services.landlord_decide_listing if item.kind == "listing" else services.landlord_decide_match
    k = f"{item.approval_id}_{user_id}"
    left, middle, right = st.columns([1, 2, 1])
    if left.button("Approve", key=f"ll_ok_{k}", type="primary", use_container_width=True):
        ui.act(decide(item.approval_id, user_id, approve=True), rerun=False)
        st.rerun(scope="app")
    reason = middle.selectbox("Reason to reject", list(config.LANDLORD_REJECT_REASONS), index=None,
                              placeholder="Pick a reason to reject", key=f"ll_reason_{k}",
                              label_visibility="collapsed")
    if right.button("Reject", key=f"ll_no_{k}", use_container_width=True):
        ui.act(decide(item.approval_id, user_id, approve=False, reason=reason), rerun=False)
        st.rerun(scope="app")


# --- Units and their deals --------------------------------------------------------------------


GOOD = {ListingStatus.LIVE.value, ListingStatus.ON_HOLD.value, ListingStatus.FILLED.value}
BAD = {ListingStatus.REJECTED.value, ListingStatus.BLOCKED.value, ListingStatus.REMOVED.value, ListingStatus.FLAGGED.value}


def units(user_id: int) -> None:
    found = queries.landlord_units(user_id)
    main = [u for u in found if not u.background]
    rest = [u for u in found if u.background]
    st.subheader(f"Your units ({len(found)})")
    if not found:
        st.info("No units under this account yet.")
    for u in main:
        good = u.status in GOOD
        bad = u.status in BAD
        chip = "ok" if good else "fail" if bad else "warn"
        deal = f" · Deal: {ui.esc(u.deal)}" if u.deal else " · no deal yet"
        ui.markup(f'<div class="card-line"><b>{ui.esc(u.neighborhood)}</b> · {ui.money(u.rent)}/month · '
                  f'{ui.esc(u.sublessor_name)}\'s room <span class="chip {chip}">{ui.esc(u.status_text)}</span>'
                  f'{deal}</div>')
    if rest:
        with st.expander(f"Background units ({len(rest)}): generated rooms with no deal or request"):
            st.dataframe([{"Neighborhood": u.neighborhood, "Rent": ui.money(u.rent), "Sublessor": u.sublessor_name,
                           "Status": u.status_text} for u in rest], hide_index=True, use_container_width=True)
