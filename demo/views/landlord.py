"""Landlord window (CLAUDE.md section 14.4). Placeholder until step 8: the approval queue, the
reject reasons and the list of units come then. The account badge already shows."""

import streamlit as st

from core import config, queries
from views import components as ui


def render(option: str | None, top: queries.TopBar) -> None:
    if option is None:
        return
    me = queries.user(int(option.removeprefix(queries.USER_PREFIX)))
    if me is None:
        st.info("That account no longer exists. Pick another one under Acting as.")
        return
    company = next((l for l in queries.landlords() if l.persona_key == me.persona_key), None)
    st.header(company.company if company else me.name)
    verified = company is not None and company.verified
    ui.markup(f'<div class="chips"><span class="chip badge">{ui.esc(config.SYNTHETIC_BADGE)}</span>'
              f'<span class="chip {"ok" if verified else "fail"}">'
              f'{"Verified account" if verified else "Account not verified"} · Simulated check</span></div>')
    st.info("The landlord approval queue arrives in step 8.")
