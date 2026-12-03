"""Admin window, Demo Control (CLAUDE.md section 14.5). Placeholder until step 8: the scenario
loader, live controls, clock, switches, staff queue, dashboard and model card come then."""

import streamlit as st

from core import queries


def render(option: str | None, top: queries.TopBar) -> None:
    st.header("Demo Control")
    st.info("Demo Control arrives in step 8. Until then, load a scenario from the command line: "
            "python -m seed.reset --scenario LIVE")
    st.caption(f"Scenario: {top.scenario or 'none'} · demo clock {top.now:%Y-%m-%d %H:%M} · {top.mode_label}")
