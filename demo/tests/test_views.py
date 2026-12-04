"""View tests: the app run headless with Streamlit's AppTest (tests/windows.py).

- Views never write to the database (CLAUDE.md section 19): a static check of the imports, and a
  run-time guard that fails on any INSERT, UPDATE or DELETE issued outside a core/services.py call
  while a window runs.
- Every window loads in every scenario preset with no exception.
- Privacy (R-PRIV-01, R-DATA-01): no email, address or scraped identifier on a page before a match.
- Every landlord and admin control in every preset, and the admin actions that move the other
  windows (scenario load, contrast pick, clock jumps).

The section 16 checklist items themselves are in tests/test_checklist.py.

These need the frozen snapshot (the `seeded` fixture skips without it).
"""

import ast

import pytest

from core import config, events, queries, services
from core import db as db_module
from core.events import EventKind
from core.models import Role, SettingKey
from core.models import suggested_persona_key as models_key
from seed import cast, scenarios
from windows import VIEW_FILES, Window, _button, _messages, _persona, _setting, _successes

ROLES = ("sublessor", "subletter", "landlord", "admin")


# --- Static check ----------------------------------------------------------------------------

FORBIDDEN_MODULES = {"sqlmodel", "sqlalchemy", "core.db", "core.events", "seed.scenarios", "seed.population",
                     "seed.reset"}
FORBIDDEN_NAMES = {"db", "session_scope", "log_event", "scenarios", "population"}
EVENTS_ALLOWED = {"EventKind"}  # the kinds enum, for reading notifications


def test_views_never_import_a_writer():
    """Section 19: views import no database or event-writing module; they read through
    core/queries.py and core/matching.py and change state only through core/services.py."""
    for path in VIEW_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in {"sqlmodel", "sqlalchemy"}, (path.name, alias.name)
                    assert alias.name not in FORBIDDEN_MODULES, (path.name, alias.name)
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                names = {a.name for a in node.names}
                if module == "core.events":
                    assert names <= EVENTS_ALLOWED, (path.name, names)
                    continue
                assert module.split(".")[0] not in {"sqlmodel", "sqlalchemy"}, (path.name, module)
                assert module not in FORBIDDEN_MODULES, (path.name, module)
                assert not names & FORBIDDEN_NAMES, (path.name, module, names & FORBIDDEN_NAMES)


def test_write_guard_catches_a_write_outside_services(db, guard):
    """The run-time guard is not vacuous: a direct write while it is on is recorded; the same
    write through a service is not."""
    guard.on = True
    try:
        services.sign_up(Role.SUBLETTER, "Robin", "robin.demo@bu.edu")
        assert not guard.bad
        with db_module.session_scope() as s:
            db_module.set_setting(s, "scenario", "X")
        assert guard.bad and guard.bad[0].upper().startswith(("INSERT", "UPDATE"))
    finally:
        guard.on = False
        guard.bad.clear()


# --- Every window in every preset ------------------------------------------------------------


@pytest.mark.parametrize("name", list(scenarios.PRESETS))
def test_every_window_loads_in_every_preset(seeded, guard, name):
    scenarios.load_scenario(name)
    for role in ROLES:
        w = Window(role, guard)
        assert any(f"Scenario: <b>{name}</b>" in m for m in w.markdown("topbar")), (name, role)


def test_unknown_role_lists_the_windows(seeded, guard):
    scenarios.load_scenario("LIVE")
    w = Window("nobody", guard)
    assert all(f"?role={r}" in w.text() for r in ROLES)


# --- L2-L5: the live audience profile (preset LIVE) ------------------------------------------


# --- L8-L10: the contrast pair (preset LIVE_BACKUP) ------------------------------------------


# --- Privacy (R-PRIV-01, R-DATA-01) -----------------------------------------------------------


def test_privacy_before_a_match(seeded, guard):
    """Before a match, the household sees first name, school, dates, answers, note and badges
    only: no email or address. The subletter's deck shows no scraped identifier (none is stored)."""
    scenarios.load_scenario("LIVE_BACKUP")
    audience = queries.user(int(_setting(SettingKey.AUDIENCE_USER_ID)))
    w = Window("sublessor", guard).click("View as weak match (B)")
    page = w.text()
    assert audience.name in page
    assert "@" not in page and audience.email not in page
    assert "Address" not in page
    sub = Window("subletter", guard)
    page = sub.text()
    assert "http" not in page and "craigslist" not in page.lower()
    assert "Address" not in page


def test_acting_as_hides_background_users_except_the_contrast_pair(seeded):
    """Section 14.1: the "Acting as" list holds the cast, audience profiles and the people the demo
    points at (the suggested persona, A's and B's sublessors), not the ~280 background users."""
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    sublessors = queries.personas(Role.SUBLESSOR)
    background = {o.value for o in sublessors if o.group == "background"}
    assert background == {queries.user_option(people.a_sublessor_id), queries.user_option(people.b_sublessor_id)}
    subletters = queries.personas(Role.SUBLETTER)
    assert not [o for o in subletters if o.group == "background"]
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    assert queries.user_option(audience) in {o.value for o in subletters}


# --- Step 8: landlord window (section 14.4) and admin window (section 14.5) -------------------


def test_scenario_list_matches_the_presets():
    assert list(config.SCENARIOS) == list(scenarios.PRESETS)


def test_scenario_load_from_admin_moves_the_open_windows(seeded, guard):
    scenarios.load_scenario("LIVE")
    windows = {role: Window(role, guard) for role in ("sublessor", "subletter", "landlord")}
    admin = Window("admin", guard)
    admin.at.selectbox(key="adm_scenario").set_value("F1_STUDENT_FAIL")
    admin.click(key="adm_load").click(key="adm_load_no")
    assert _setting(SettingKey.SCENARIO) == "LIVE"
    admin.at.selectbox(key="adm_scenario").set_value("MAIN")
    admin.click(key="adm_load")
    assert any("erases the demo database" in x.value for x in admin.at.warning)
    admin.click(key="adm_load_yes")
    assert any(s.startswith("Loaded MAIN in") for s in _successes(admin))
    assert _setting(SettingKey.SCENARIO) == "MAIN"
    expected = {"sublessor": f"{config.SUGGEST_SIGNUP_PREFIX}maya", "subletter": f"{config.SUGGEST_SIGNUP_PREFIX}leo",
                "landlord": queries.user_option(queries.user_by_persona("northline"))}
    for role, w in windows.items():
        w.run()
        assert any("Scenario: <b>MAIN</b>" in m for m in w.markdown("topbar")), role
        assert _persona(w, role) == expected[role], role
    assert _persona(admin, "staff") == queries.user_option(queries.user_by_persona(cast.STAFF.key))


def test_jump_clock_service(seeded):
    b = scenarios.load_scenario("F8_DOUBLE_BOOKING").build
    deal_id = b.matches["leo:maya_room"]
    leo, maya = b.users["leo"], b.users["maya"]
    deals = queries.clock_deals()
    assert [d.match_id for d in deals] == [deal_id] and not deals[0].moved_in
    assert not services.jump_clock(deal_id, "sideways").ok
    assert "no agreement" in services.jump_clock(b.matches["jordan:maya_room"], "move_in").message
    early = services.jump_clock(deal_id, "move_out")  # step 8 follow-up C: move-in first
    assert not early.ok and early.message == services.MOVE_OUT_BEFORE_MOVE_IN[0] and early.next_step
    moved = services.jump_clock(deal_id, "move_in")
    assert moved.ok and moved.data["now"] == deals[0].move_in
    assert moved.data["expired"] == 1  # due-time rule kept (B1): Leo's second deal timed out on the way
    for user in (maya, leo):
        assert services.sign_agreement(deal_id, user).ok
    assert services.pay(deal_id, leo).ok and services.confirm_move_in(deal_id, leo).ok
    assert queries.clock_deals()[0].moved_in
    out = services.jump_clock(deal_id, "move_out")
    assert out.ok and out.data["now"] == deals[0].move_out
    back = services.jump_clock(deal_id, "move_in")
    assert not back.ok and "already past move-in" in back.message


def test_move_out_button_waits_for_move_in(seeded, guard):
    """Step 8 follow-up C: Jump to move-out is disabled, with the reason under it, until move-in
    is confirmed for the picked deal."""
    b = scenarios.load_scenario("F8_DOUBLE_BOOKING").build
    admin = Window("admin", guard)
    assert _button(admin, "adm_move_out").proto.disabled
    assert f"{services.MOVE_OUT_BEFORE_MOVE_IN[0]} {services.MOVE_OUT_BEFORE_MOVE_IN[1]}" in [c.value for c in admin.at.caption]
    deal_id, leo = b.matches["leo:maya_room"], b.users["leo"]
    admin.click(key="adm_move_in")
    for user in (b.users["maya"], leo):
        services.sign_agreement(deal_id, user)
    services.pay(deal_id, leo)
    services.confirm_move_in(deal_id, leo)
    admin.run()
    assert not _button(admin, "adm_move_out").proto.disabled
    admin.click(key="adm_move_out")
    assert any(s.startswith("Jumped to move-out.") for s in _successes(admin))


def test_load_scenario_service_refuses_an_unknown_name(seeded):
    scenarios.load_scenario("LIVE")
    refused = services.load_scenario("NOPE")
    assert not refused.ok and refused.next_step
    assert _setting(SettingKey.SCENARIO) == "LIVE"


# --- Every admin and landlord control in every preset ----------------------------------------

ADMIN_BUTTONS = ("adm_pick", "adm_ranking", "adm_day", "adm_move_in", "adm_move_out", "adm_72h", "adm_add_listing")


@pytest.mark.parametrize("name", list(scenarios.PRESETS))
def test_every_landlord_and_admin_control(seeded, guard, name):
    """Every control works in every preset: no exception, and a message after every action."""
    scenarios.load_scenario(name)
    land = Window("landlord", guard)
    for option in queries.personas(Role.LANDLORD):
        land.at.sidebar.selectbox(key="persona_landlord").set_value(option.value)
        land.run()
        user_id = int(option.value.removeprefix(queries.USER_PREFIX))
        items = queries.landlord_queue(user_id)
        if items:
            land.click(key=f"ll_ok_{items[0].approval_id}_{user_id}")
            assert _messages(land), (name, option.label, "approve")
        if len(items) > 1:
            k = f"{items[1].approval_id}_{user_id}"
            land.click(key=f"ll_no_{k}")
            assert "Pick a reason for the rejection." in [e.value for e in land.at.error]
            land.at.selectbox(key=f"ll_reason_{k}").set_value(config.LANDLORD_REJECT_REASONS[-1])
            land.click(key=f"ll_no_{k}")
            assert _messages(land), (name, option.label, "reject")

    admin = Window("admin", guard)
    for item in queries.staff_queue():
        if item.open:
            admin.click(key=f"staff_clear_{item.id}" if item.id % 2 else f"staff_fraud_{item.id}")
            assert _messages(admin), (name, item.kind)
    for key in ADMIN_BUTTONS:
        button = _button(admin, key)
        if button is None or button.proto.disabled:
            continue
        admin.click(key=key)
        if key != "adm_ranking":
            assert _messages(admin), (name, key)
    for mode in ("rules", "content", "hybrid"):
        admin.at.radio(key="adm_mode").set_value(mode)
        admin.run()
        assert _successes(admin), (name, mode)
    for on in (True, False):
        admin.at.toggle(key="adm_force_fail").set_value(on)
        admin.run()
        assert _successes(admin), (name, on)
    admin.click(key="adm_load").click(key="adm_load_no")
    assert _setting(SettingKey.SCENARIO) == name


def test_windows_wait_until_a_scenario_is_loaded(db, guard):
    """A load records the scenario name last: until then the role windows wait instead of drawing
    a half-built state; the admin window can still load one."""
    for role in ("sublessor", "subletter", "landlord"):
        w = Window(role, guard)
        assert "No scenario is loaded yet, or one is loading right now." in [x.value for x in w.at.info], role
    admin = Window("admin", guard)
    assert _button(admin, "adm_load") is not None


def test_a_new_pick_moves_the_sublessor_window_back_to_a(seeded, guard):
    """Picking again moves the sublessor window to A's sublessor even when the pair (and so the
    suggested persona) is unchanged, after the driver switched to B."""
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    w = Window("sublessor", guard).click("View as weak match (B)")
    assert _persona(w, "sublessor") == queries.user_option(people.b_sublessor_id)
    Window("admin", guard).click(key="adm_pick")
    assert queries.contrast_people() == people
    assert _persona(w.run(), "sublessor") == queries.user_option(people.a_sublessor_id)


# --- Step 9: dashboard, model card and the Add listing helper --------------------------------


def test_dashboard_counts_the_preset_setup_and_the_run_from_events(seeded):
    """R-LOG-01: computed from events only. The background population is the starting state (its
    thousands of swipes are not counted); the preset's setup counts in its own column; what
    happens after the load counts as the run."""
    b = scenarios.load_scenario("F9_ONE_SIDED").build
    d = queries.dashboard()
    rows = {r.label: r for r in d.funnel + d.dropoffs}
    assert d.run_events == 0 and d.setup_events > 0
    assert (rows["Signed up"].setup, rows["Signed up"].run) == (2, 0)  # Maya and Jordan; not landlords or staff
    assert rows["Swiped"].total == 1  # Jordan only: the population's swipes are not events
    assert rows["One-sided likes (no match yet)"].setup == 1
    maya, jordan, room = b.users["maya"], b.users["jordan"], b.listings["maya_room"]
    assert services.swipe_subletter(maya, room, jordan, liked=True).data["matched"]
    d = queries.dashboard()
    rows = {r.label: r for r in d.funnel + d.dropoffs}
    assert (rows["Matched"].setup, rows["Matched"].run) == (0, 1)
    assert (rows["Swiped"].setup, rows["Swiped"].run) == (1, 1)
    assert rows["One-sided likes (no match yet)"].total == 0  # the like found its match
    assert d.run_events > 0 and d.median_days_to_signed is None and d.signed_listings == 0


def _card(diff_mean: float, diff_se: float) -> dict:
    point = lambda m: {"mean": m, "se": 0.04}  # noqa: E731
    return {"learning_curve": {"k": [0, 5, 10, 15], "hybrid": [point(0.57)] * 4, "content": [point(0.57)] * 4,
                               "hybrid_minus_content": [{"mean": diff_mean, "se": diff_se}] * 4}}


def test_curve_line_follows_the_numbers_and_never_claims_hybrid_ranks_better():
    """Section 12.5: the model card reports the curve as it comes out."""
    within = queries.curve_line(_card(0.003, 0.012))
    assert within.startswith("At 10 swipes the hybrid is within noise of the content model alone")
    assert "+0.003 ± 0.012" in within
    below = queries.curve_line(_card(-0.05, 0.01))
    above = queries.curve_line(_card(0.05, 0.01))
    assert "below" in below and "above" in above
    for line in (within, below, above):
        assert "ranks better" not in line and "outperform" not in line and "improves" not in line
    card = queries.model_card()  # the shipped card
    assert card is not None and card.data_source == "synthetic"
    assert card.curve_line.startswith("At 10 swipes the hybrid is within noise")
    assert all(len(f) == config.MODEL_CARD_TOP_FACTORS for f in card.top_factors.values())


def test_data_notes_count_the_pool(seeded):
    scenarios.load_scenario("LIVE")
    notes = queries.data_notes()
    assert (notes.pool_rooms, notes.real_rooms, notes.synthetic_rooms) == (220, 200, 20)
    assert list(notes.dates_set) == [p.label for p in config.CO_OP_PERIODS]
    assert sum(notes.dates_set.values()) > 0


def test_add_demo_listing_once_per_load(seeded):
    """F10's helper goes through services (sign-up, listing, Harbor Gate's approval) and is
    refused, with a next step, once Elena's room exists."""
    scenarios.load_scenario("LIVE")
    added = services.add_demo_listing()
    assert added.ok and added.data["alerts"] == 0
    with db_module.session_scope() as s:
        kinds = [e.kind for e in events.list_events(s, ref_table="listing", ref_id=added.data["listing_id"])]
    assert EventKind.LISTING_CREATED.value in kinds and EventKind.LISTING_APPROVED.value in kinds
    again = services.add_demo_listing()
    assert not again.ok and "already listed" in again.message and again.next_step


def test_audience_profile_becomes_the_subletter_windows_suggestion(seeded, guard):
    """A subletter window opened (or reloaded) after the profile exists acts as that profile, not
    the blank New audience form, even before the school email passes (L2)."""
    scenarios.load_scenario("LIVE")
    made = services.create_audience_profile(**{**cast.QUINN, "email": "quinn@example.com"})
    assert not made.ok
    uid = made.data["user_id"]
    assert _setting(models_key(Role.SUBLETTER)) == str(uid)
    w = Window("subletter", guard)
    assert _persona(w, "subletter") == queries.user_option(uid)


def test_change_signature_follows_the_other_windows(seeded):
    """Every window redraws when `queries.change_signature()` changes (components.live_watch,
    performance pass 2026-12-04). It changes on each action another window takes (creating,
    verifying and swiping with the audience profile, as step 9's Demo Control needed; a message;
    a landlord decision; a scenario load) and not on reads, so an idle window stays idle."""
    from core import matching

    scenarios.load_scenario("LIVE")
    seen = [queries.change_signature()]
    made = services.create_audience_profile(**{**cast.QUINN, "email": "quinn@example.com"})
    seen.append(queries.change_signature())
    uid = made.data["user_id"]
    services.verify_school_email(uid, config.AUDIENCE_DEFAULT_EMAIL)
    seen.append(queries.change_signature())
    card = matching.subletter_deck(uid).cards[0]
    assert services.swipe_listing(uid, card.listing_id, liked=True).ok
    seen.append(queries.change_signature())
    approval = queries.landlord_queue(queries.user_by_persona("northline"))[0]
    assert services.landlord_decide_listing(approval.approval_id, queries.user_by_persona("northline"),
                                            approve=True).ok
    seen.append(queries.change_signature())
    assert len(set(seen)) == len(seen)

    still = queries.change_signature()
    matching.subletter_deck(uid), matching.likes_you_subletter(uid), queries.dashboard(), queries.top_bar()
    assert queries.change_signature() == still  # reads never look like a change

    scenarios.load_scenario("AFTER_MATCH")
    before = queries.change_signature()
    match = queries.matches_for(queries.user_by_persona("leo"))[0]
    assert services.send_message(match.id, queries.user_by_persona("leo"), "Hi Maya!").ok
    assert queries.change_signature() != before
    before = queries.change_signature()
    scenarios.load_scenario("AFTER_MATCH")  # the same preset again: the same ids, a new generation
    assert queries.change_signature() != before


def test_one_refreshing_panel_per_window():
    """Each window has one 2 s check (components.live_watch) and no other refreshing panel: the
    per-panel refreshes kept the server busy and, nested in tabs, blanked the admin page
    ("Cannot set a node at a delta path"; performance pass 2026-12-04)."""
    found = {p.name: p.read_text(encoding="utf-8").count("run_every") for p in VIEW_FILES}
    assert found["components.py"] == 1 and sum(found.values()) == 1, found
    source = (VIEW_FILES[0].parent / "views" / "components.py").read_text(encoding="utf-8")
    assert "def live_watch" in source and "components.live_watch()" in VIEW_FILES[0].read_text(encoding="utf-8")
