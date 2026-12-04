"""Entry point (CLAUDE.md section 14.1): the role comes from the URL (?role=sublessor, subletter,
landlord or admin), the persona from the sidebar "Acting as" dropdown. No login (section 3).

    streamlit run app.py
"""

import streamlit as st

from core import commute, config, matching, pricing, queries, services
from core.models import Role
from core.snapshot import SnapshotError
from views import admin, components, landlord, sublessor, subletter

ROLES = {  # URL role -> (persona role, title, view, sign-up entries)
    "sublessor": (Role.SUBLESSOR, "Sublessor", sublessor.render, sublessor.SIGNUPS),
    "subletter": (Role.SUBLETTER, "Subletter", subletter.render, subletter.SIGNUPS),
    "landlord": (Role.LANDLORD, "Landlord", landlord.render, None),
    "admin": (Role.STAFF, "Admin", admin.render, None),
}


@st.cache_resource(show_spinner="Loading the matching models…")
def warm_up() -> str | None:
    """Load the models, the price comparables and the commute tables once per server process, so
    the first swipe in each window is as fast as the rest. Returns a problem to show, if any."""
    models = matching.get_models()
    commute.work_areas()
    commute.stations()
    try:
        pricing.load_comparables()
    except (SnapshotError, OSError):
        pass  # the price suggestion is then left out (queries.price_suggestion)
    return models.problem


def main() -> None:
    role_key = st.query_params.get("role", "")
    known = role_key in ROLES
    title = ROLES[role_key][1] if known else "Choose a window"
    st.set_page_config(page_title=f"{title} · the app", layout="wide")
    components.inject_css()
    ready = services.ensure_database()
    if not ready.ok:
        components.show(False, ready.message, ready.next_step)
        st.stop()
    if not known:
        st.header("Open one window per role")
        for key, (_, label, _, _) in ROLES.items():
            st.markdown(f"- [{label}](?role={key})")
        st.stop()
    problem = warm_up()
    role, label, render, signups = ROLES[role_key]
    components.live_watch()  # the window's one 2 s check: redraws the page when anything changed
    st.sidebar.markdown(f"## {label} window")
    top = queries.top_bar()
    if top.scenario is None and role != Role.STAFF:
        components.waiting_for_scenario()  # no scenario yet, or one is loading right now
        st.stop()
    option = components.persona_picker(role, top, signups)
    components.top_bar(top)
    if problem:
        st.caption(f"Models unavailable ({problem}): ranking falls back to rules.")
    components.render_flash()
    render(option, top)


main()
