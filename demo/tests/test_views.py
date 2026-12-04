"""View tests (step 7): the app run headless with Streamlit's AppTest.

- Views never write to the database (CLAUDE.md section 19): a static check of the imports, and a
  run-time guard that fails on any INSERT, UPDATE or DELETE issued outside a core/services.py call
  while a window runs.
- Every window loads in every scenario preset with no exception.
- The live run's subletter steps L2-L5 (preset LIVE) and sublessor steps L8-L10 (LIVE_BACKUP).
- Privacy (R-PRIV-01, R-DATA-01): no email, address or scraped identifier on a page before a match.

These need the frozen snapshot (the `seeded` fixture skips without it).
"""

import ast
import functools
import inspect
import re
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import select
from streamlit.testing.v1 import AppTest

from core import config, events, matching, queries, services
from core import db as db_module
from core.events import EventKind
from core.models import Listing, Role, SettingKey, Swipe, User
from seed import cast, scenarios
from views import admin as admin_view
from views import components

DEMO = Path(__file__).resolve().parent.parent
APP = DEMO / "app.py"
VIEW_FILES = [APP, *sorted((DEMO / "views").glob("*.py"))]
ROLES = ("sublessor", "subletter", "landlord", "admin")
WRITE_SQL = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)
RANK = re.compile(r"Ranked #(\d+) of (\d+)")
PCT = re.compile(r'class="match-pct"><b>(\d+)%</b>')


@pytest.fixture
def seeded(db, generated, monkeypatch):
    data_dir, _ = generated
    monkeypatch.setattr(config, "ML_DATA_DIR", data_dir)
    return data_dir


# --- The write guard (section 19) -------------------------------------------------------------


class WriteGuard:
    """Counts nested core/services.py calls; while `on`, a write statement outside one is recorded."""

    def __init__(self) -> None:
        self.depth = 0
        self.on = False
        self.bad: list[str] = []

    def listener(self, conn, cursor, statement, params, context, executemany) -> None:  # noqa: ANN001
        if self.on and self.depth == 0 and WRITE_SQL.match(statement):
            self.bad.append(statement[:160])


@pytest.fixture
def guard(monkeypatch):
    g = WriteGuard()
    for name, fn in list(vars(services).items()):
        if name.startswith("_") or not inspect.isfunction(fn) or fn.__module__ != services.__name__:
            continue

        def wrapped(fn=fn):
            @functools.wraps(fn)
            def inner(*args, **kwargs):
                g.depth += 1
                try:
                    return fn(*args, **kwargs)
                finally:
                    g.depth -= 1
            return inner

        monkeypatch.setattr(services, name, wrapped())
    event.listen(Engine, "before_cursor_execute", g.listener)
    yield g
    event.remove(Engine, "before_cursor_execute", g.listener)
    assert not g.bad, f"views wrote to the database outside services: {g.bad}"


class Window:
    """One browser window: the app at ?role=<role>, run under the write guard."""

    def __init__(self, role: str, guard: WriteGuard) -> None:
        self.guard = guard
        self.at = AppTest.from_file(str(APP), default_timeout=180)
        self.at.query_params["role"] = role
        self.run()

    def run(self) -> "Window":
        self.guard.on = True
        try:
            self.at.run()
        finally:
            self.guard.on = False
        assert not self.at.exception, [e.message for e in self.at.exception]
        return self

    def buttons(self) -> list:
        return [*self.at.button, *self.at.get("form_submit_button")]

    def click(self, label: str | None = None, *, key: str | None = None, startswith: bool = False) -> "Window":
        for b in self.buttons():
            if (key is not None and b.key == key) or (
                    label is not None and (b.label.startswith(label) if startswith else b.label == label)):
                b.click()
                return self.run()
        raise AssertionError(f"no button {label or key!r}; have {[b.label for b in self.buttons()]}")

    def texts(self) -> list[str]:
        at = self.at
        out = [e.value for kind in ("markdown", "caption", "success", "info", "warning", "error", "header",
                                    "subheader", "title") for e in getattr(at, kind)
               if not str(e.value).lstrip().startswith("<style>")]  # the style block is not page text ("@media")
        out += [p.proto.text for p in at.get("progress")]
        out += [str(t.value or "") for t in at.text_input]
        out += [o for s in at.selectbox for o in s.options]
        return out

    def text(self) -> str:
        return "\n".join(self.texts())

    def markdown(self, needle: str) -> list[str]:
        return [m.value for m in self.at.markdown if needle in m.value]


def _setting(key: str) -> str | None:
    with db_module.session_scope() as s:
        return db_module.get_setting(s, key)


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


def test_L2_to_L5_live_audience(seeded, guard):
    scenarios.load_scenario("LIVE")
    w = Window("subletter", guard)
    at = w.at
    assert "New audience profile" in [h.value for h in at.header]

    # L3: only the allowed values; no step-free need on the live form (decision B).
    assert at.selectbox(key="aud_name").options == list(config.AUDIENCE_NAMES)
    assert at.selectbox(key="aud_period").options == [p.label for p in config.CO_OP_PERIODS]
    budget = at.slider(key="aud_budget")
    assert (budget.min, budget.max, budget.step) == (config.BUDGET_MIN, config.BUDGET_MAX, config.BUDGET_STEP)
    assert at.selectbox(key="aud_work_area").options == list(queries.work_area_names().values())
    for q, choices in config.SUBLETTER_QUESTIONS.items():
        assert len(at.radio(key=f"aud_{q}").options) == len(choices)
    assert not any("step-free" in c.label.lower() for c in at.checkbox)

    # L2: a non-school email fails with "2 tries left"; the school email passes.
    w.click(key="aud_bad_email").click("Create profile")
    assert any("2 tries left" in t for t in w.texts())
    assert any("not a school email" in e.value for e in at.error)
    w.click("Check my school email")
    assert "School email confirmed." in [s.value for s in at.success]
    uid = int(_setting(SettingKey.AUDIENCE_USER_ID))
    with db_module.session_scope() as s:
        user = s.get(User, uid)
        assert user.is_audience and user.synthetic and user.verification_status == "verified"

    # L4: match %, 2-3 true reasons, 1-2 watch-outs, "Ranked by: hybrid model".
    assert "Ranked by: hybrid model" in [c.value for c in at.caption]
    assert PCT.search("".join(w.markdown('class="match-pct"')))
    chips = w.markdown('class="chip reason"')[0]
    assert 2 <= chips.count('class="chip reason"') <= 3
    assert 1 <= chips.count('class="chip watch"') <= 2

    # L5: the counter and the CF weight bar grow with each swipe.
    seen = []
    for move in cast.LIVE_BACKUP_SWIPES:
        w.click("♥ Like" if move == "L" else "✕ Pass")
        text = next(p.proto.text for p in at.get("progress"))
        n = int(re.search(r"Learning from your swipes: (\d+)", text).group(1))
        weight = int(re.search(r"history (\d+)%", text).group(1))
        seen.append((n, weight))
    assert [n for n, _ in seen] == list(range(1, len(cast.LIVE_BACKUP_SWIPES) + 1))
    assert all(b[1] > a[1] for a, b in zip(seen, seen[1:]))
    deck = matching.subletter_deck(uid)
    assert any(r.feature == "cf" and r.text.startswith("Because you liked the room in")
               for c in deck.cards for r in c.reasons)


# --- L8-L10: the contrast pair (preset LIVE_BACKUP) ------------------------------------------


def _spotlight(w: Window) -> tuple[int, int, int]:
    """(rank, of, match %) of the pinned audience card (the first card on the page)."""
    rank, of = map(int, RANK.search(w.text()).groups())
    pct = int(PCT.search(w.markdown('class="match-pct"')[0]).group(1))
    return rank, of, pct


def _spotlight_chips(w: Window) -> str:
    """The pinned audience card's reason and watch-out chips (the first such block on the page)."""
    return next(m.value for m in w.at.markdown if 'class="chip reason"' in m.value or 'class="chip watch"' in m.value)


def test_L8_to_L10_contrast_pair(seeded, guard):
    report = scenarios.load_scenario("LIVE_BACKUP")
    a_id, b_id = int(_setting(SettingKey.CONTRAST_A_LISTING)), int(_setting(SettingKey.CONTRAST_B_LISTING))
    people = queries.contrast_people()
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    w = Window("sublessor", guard)
    assert w.at.sidebar.selectbox(key="persona_sublessor").value == queries.user_option(people.a_sublessor_id)

    # L8: A shows a high match % and a top rank, with reasons.
    a_rank, a_of, a_pct = _spotlight(w)
    assert not matching.in_bottom_half(a_rank, a_of)
    assert 'class="chip reason"' in _spotlight_chips(w)

    # L9: B shows a low match % and a low rank, with watch-outs; B's deck top fits B better.
    w.click("View as weak match (B)")
    assert w.at.sidebar.selectbox(key="persona_sublessor").value == queries.user_option(people.b_sublessor_id)
    b_rank, b_of, b_pct = _spotlight(w)
    assert matching.in_bottom_half(b_rank, b_of)
    assert a_pct - b_pct >= round(100 * config.CONTRAST_MIN_GAP) - 1
    assert 'class="chip watch"' in _spotlight_chips(w)
    deck_top = int(PCT.search(w.markdown('class="match-pct"')[1]).group(1))
    assert deck_top > b_pct

    # L10: back as A, A likes the audience profile; a match if the audience liked A's room,
    # otherwise A's room shows in the subletter's Likes you and a like there makes the match.
    # The window that made the match says so itself; the other window gets the banner.
    banner = "It's a match! Chat is open in Matches."
    sub = Window("subletter", guard)  # open before the like, as on stage
    assert sub.at.sidebar.selectbox(key="persona_subletter").value == queries.user_option(audience)
    with db_module.session_scope() as s:
        audience_liked = s.exec(select(Swipe).where(Swipe.from_user_id == audience, Swipe.listing_id == a_id,
                                                    Swipe.liked == True)).first() is not None  # noqa: E712
    w.click("View as strong match (A)")
    w.click("Swipe on this profile").click("♥ Like")
    maker, other = (w, sub) if audience_liked else (sub, w)
    if not audience_liked:
        assert "It's a match!" not in [x.value for x in w.at.success]
        sub.run().click(key=f"likes_review_{audience}_{a_id}").click("♥ Like")
    assert "It's a match!" in [x.value for x in maker.at.success]
    maker.run()
    assert banner not in [x.value for x in maker.at.success]
    other.run()
    assert banner in [x.value for x in other.at.success]
    w.click("View as weak match (B)")
    assert banner not in [x.value for x in w.at.success]
    w.click("View as strong match (A)")

    # Chat works both ways.
    w.run()
    w.at.text_input(key=next(t.key for t in w.at.text_input if t.key.startswith("chat_text_"))).set_value("Hi from A")
    w.click("Send")
    sub.run()
    assert any("Hi from A" in m for m in sub.markdown("Hi from A"))
    sub.at.text_input(key=next(t.key for t in sub.at.text_input if t.key.startswith("chat_text_"))).set_value("Hi back")
    sub.click("Send")
    w.run()
    assert w.markdown("Hi back")
    assert report.name == "LIVE_BACKUP" and b_id != a_id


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


def _successes(w: Window) -> list[str]:
    return [x.value for x in w.at.success]


def _messages(w: Window) -> list[str]:
    return [x.value for kind in ("success", "error") for x in getattr(w.at, kind)]


def _status(listing_id: int) -> str:
    with db_module.session_scope() as s:
        return s.get(Listing, listing_id).status


def _deck_ids(user_id: int) -> set[int]:
    return {c.listing_id for c in matching.subletter_deck(user_id).cards}


def _fresh_profile(**changes) -> int:
    """A verified spring profile, by default with the highest budget: every live spring room fits it."""
    made = services.create_audience_profile(**{**cast.QUINN, "budget": config.BUDGET_MAX, **changes})
    assert made.ok, made.message
    return made.data["user_id"]


def _persona(w: Window, role: str) -> str:
    return w.at.sidebar.selectbox(key=f"persona_{role}").value


def test_scenario_list_matches_the_presets():
    assert list(config.SCENARIOS) == list(scenarios.PRESETS)


def test_L1_landlord_approves_three_openers_and_rejects_one(seeded, guard):
    b = scenarios.load_scenario("LIVE").build
    northline = b.users["northline"]
    w = Window("landlord", guard)
    assert _persona(w, "landlord") == queries.user_option(northline)
    queue = {i.listing.id: i.approval_id for i in queries.landlord_queue(northline)}
    assert set(queue) == {b.listings[o.key] for o in cast.OPENERS}
    assert len(w.markdown("**Listing**")) == len(cast.OPENERS)
    assert any("Lease requires owner consent" in x.value for x in w.at.warning)  # the opener's note shows

    *approved, rejected = cast.OPENERS
    for opener in approved:
        w.click(key=f"ll_ok_{queue[b.listings[opener.key]]}_{northline}")
        assert "Approved: the listing is live." in _successes(w)
    k = f"{queue[b.listings[rejected.key]]}_{northline}"
    w.at.selectbox(key=f"ll_reason_{k}").set_value(cast.OPENER_REJECT_REASON)
    w.click(key=f"ll_no_{k}")
    assert f"Rejected: {cast.OPENER_REJECT_REASON}." in _successes(w)
    assert "No requests waiting" in w.text()
    assert [_status(b.listings[o.key]) for o in approved] == ["live"] * len(approved)
    assert _status(b.listings[rejected.key]) == "rejected"

    # The rejected room is in no deck: a profile that fits its dates and price sees the approved
    # spring opener, never the rejected one.
    deck = _deck_ids(_fresh_profile())
    assert b.listings[approved[0].key] in deck
    assert b.listings[rejected.key] not in deck


def test_L6_ranking_before_and_after_swipes(seeded, guard):
    """Both columns rank the same rooms (the ones still in the deck), so the moves are what the
    swipes changed; swiped rooms are left out and counted (step 8 follow-up A)."""
    scenarios.load_scenario("LIVE_BACKUP")
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    w = Window("admin", guard).click(key="adm_ranking")
    tables = w.markdown("| # | Room | Match |")
    assert len(tables) == 2
    assert tables[0].startswith("**At 0 swipes**")
    assert tables[1].startswith(f"**Now, after {len(cast.LIVE_BACKUP_SWIPES)} swipes**")
    ranking = matching.ranking_before_after(audience)
    for table, rows in zip(tables, (ranking.before, ranking.now)):
        assert [r.rank for r in rows] == [1, 2, 3, 4, 5]
        for r in rows:
            assert re.search(rf"\| {r.rank} \| {re.escape(components.md(r.neighborhood))}( \([AB]\))? \| {r.match_pct}% \|",
                             table), table
    for r in ranking.now:
        assert admin_view.move_text(r) in tables[1]
    deck = [c.listing_id for c in matching.subletter_deck(audience).cards]
    assert [r.listing_id for r in ranking.now] == deck[:5]
    assert {r.listing_id for r in ranking.before} <= set(deck)  # the same rooms in both columns
    with db_module.session_scope() as s:
        swiped = set(s.exec(select(Swipe.listing_id).where(Swipe.from_user_id == audience)))
    assert not swiped & {r.listing_id for r in ranking.before + ranking.now}
    assert ranking.left_out == len(cast.LIVE_BACKUP_SWIPES)  # every swiped room is still eligible
    assert f"{ranking.left_out} rooms already swiped are left out." in " ".join(c.value for c in w.at.caption)
    w.click(key="adm_ranking")
    assert not w.markdown("| # | Room | Match |")


def test_L7_pick_contrast_pair_moves_the_sublessor_and_landlord_windows(seeded, guard):
    scenarios.load_scenario("LIVE")
    _fresh_profile(budget=cast.QUINN["budget"])
    sublessor, landlord = Window("sublessor", guard), Window("landlord", guard)
    admin = Window("admin", guard).click(key="adm_pick")
    assert any(s.startswith("Contrast pair picked") for s in _successes(admin))
    summary = admin.markdown("gap ")[0]
    m = re.search(r"A: (\S+), (\d+)% · B: (\S+), (\d+)%\*\* · gap (\d+) points", summary)
    assert m, summary
    assert int(m.group(5)) >= round(100 * config.CONTRAST_MIN_GAP)
    assert not any("The gap is only" in x.value for x in admin.at.warning)
    people = queries.contrast_people()
    a_landlord = int(_setting(f"suggested_persona_{Role.LANDLORD.value}"))
    assert _persona(sublessor.run(), "sublessor") == queries.user_option(people.a_sublessor_id)
    assert _persona(landlord.run(), "landlord") == queries.user_option(a_landlord)


def test_L11_L12_propose_roommates_landlord_sign_pay(seeded, guard):
    scenarios.load_scenario("LIVE_BACKUP")
    people = queries.contrast_people()
    audience = int(_setting(SettingKey.AUDIENCE_USER_ID))
    services.swipe_listing(audience, people.a_listing_id, liked=True)  # refused if already liked: fine
    made = services.swipe_subletter(people.a_sublessor_id, people.a_listing_id, audience, liked=True)
    assert made.data.get("matched"), made.message  # L10 itself runs through the windows above
    match_id = made.data["match_id"]
    lessor, sub, land = Window("sublessor", guard), Window("subletter", guard), Window("landlord", guard)
    land_id = int(_persona(land, "landlord").removeprefix(queries.USER_PREFIX))

    # L11: propose, both roommates approve.
    lessor.click("Propose sublet")
    deal = next(m for m in queries.matches_for(people.a_sublessor_id) if m.id == match_id)
    assert deal.roommates
    for roommate in deal.roommates:
        lessor.click(f"Approve ({roommate.name})")

    # L12: the landlord approves the audience profile for the unit; the room goes on hold.
    land.run()
    item = next(i for i in queries.landlord_queue(land_id) if i.match_id == match_id)
    page = land.text()
    assert land.markdown("**Subletter for unit**") and "@" not in page  # R-PRIV-01: no email
    assert f"{item.covered_pct}% of their dates" in page
    land.click(key=f"ll_ok_{item.approval_id}_{land_id}")
    assert "Approved. The room is on hold and the agreement is ready to sign." in _successes(land)
    assert _status(people.a_listing_id) == "on_hold"
    assert land.markdown("On hold for an approved subletter")
    lessor.run().click("Sign")
    sub.run().click("Sign")
    sub.click("Pay first month + deposit (simulated)")
    held = sub.markdown("**Held**")
    assert len(held) == 1 and held[0].count("**Held**") == 2  # first month and deposit
    assert lessor.run().markdown("**Held**")


def test_F1_student_check_fails_then_locks(seeded, guard):
    scenarios.load_scenario("F1_STUDENT_FAIL")
    w = Window("subletter", guard).click(key="su_alex_fill").click("Sign up")
    assert any("not a school email" in e.value for e in w.at.error)
    assert any("2 tries left" in t for t in w.texts())
    for _ in range(2):
        retry = next(t for t in w.at.text_input if t.key.startswith("retry_email_"))
        retry.set_value(cast.ALEX.email)
        w.click("Check my school email")
    assert any("locked" in e.value for e in w.at.error)


def test_F2_landlord_rejects_the_listing(seeded, guard):
    b = scenarios.load_scenario("F2_LANDLORD_REJECTS_LISTING").build
    maya, land = Window("sublessor", guard), Window("landlord", guard)
    northline = b.users["northline"]
    item = queries.landlord_queue(northline)[0]
    k = f"{item.approval_id}_{northline}"
    reason = config.LANDLORD_REJECT_REASONS[0]
    land.at.selectbox(key=f"ll_reason_{k}").set_value(reason)
    land.click(key=f"ll_no_{k}")
    maya.run()
    assert any(f"rejected your listing: {reason}" in e.value for e in maya.at.error)
    assert b.listings["maya_room"] not in _deck_ids(_fresh_profile())


def test_F3_landlord_timeout_on_the_demo_clock(seeded, guard):
    scenarios.load_scenario("F3_LANDLORD_TIMEOUT")
    maya, leo, land = Window("sublessor", guard), Window("subletter", guard), Window("landlord", guard)
    assert land.markdown("**Subletter for unit**")
    admin = Window("admin", guard).click(key="adm_72h")
    assert any("Fell due: 1 reminder sent, 1 request expired." in s for s in _successes(admin))
    with db_module.session_scope() as s:
        reminders = events.list_events(s, kind=EventKind.LANDLORD_REMINDER_SENT)
        cancelled = events.list_events(s, kind=EventKind.MATCH_CANCELLED)
    assert [e.at for e in reminders] == [config.DEMO_START + timedelta(hours=config.LANDLORD_REMINDER_HOURS)]
    assert [e.at for e in cancelled] == [config.DEMO_START + timedelta(hours=config.LANDLORD_TIMEOUT_HOURS)]
    assert "didn't answer within" in maya.run().text()
    assert "This room is available again" in leo.run().text()
    assert "No requests waiting" in land.run().text()


def test_F4_scam_listing_in_staff_review(seeded, guard):
    b = scenarios.load_scenario("F4_SCAM_LISTING").build
    admin = Window("admin", guard)
    item = queries.staff_queue()[0]
    assert item.kind == "listing_flag" and len(item.reasons) == 2
    card = admin.markdown("**Listing** · item")[0]
    assert "below the median" in card and "Zelle" in card
    assert b.listings["riley_studio"] not in _deck_ids(b.users["leo"])
    admin.click(key=f"staff_fraud_{item.id}")
    assert "Fraud confirmed." in _successes(admin)
    assert _status(b.listings["riley_studio"]) == "removed"
    assert "Nothing to review" in admin.text()


def test_F5_scam_message_warns_the_subletter(seeded, guard):
    b = scenarios.load_scenario("F5_SCAM_MESSAGE").build
    riley, leo = Window("sublessor", guard), Window("subletter", guard)
    match_id = b.matches["leo:riley_room"]
    riley.click(key=f"chat_fill_{b.users['riley']}_{match_id}").click("Send")
    assert config.OFF_PLATFORM_WARNING in [x.value for x in leo.run().at.warning]
    admin = Window("admin", guard)
    card = admin.markdown("**Chat message** · item")[0]
    assert cast.F5_SCAM_MESSAGE in card


def test_F6_unverified_landlord(seeded, guard):
    b = scenarios.load_scenario("F6_UNVERIFIED_LANDLORD").build
    chris = Window("sublessor", guard)
    assert "Can't go live: landlord account not verified." in [e.value for e in chris.at.error]
    land = Window("landlord", guard)
    assert _persona(land, "landlord") == queries.user_option(b.users["quick_keys"])
    assert land.markdown("Account not verified · Simulated check")
    assert land.markdown("Blocked: account not verified")


def test_F7_roommate_rejects(seeded, guard):
    b = scenarios.load_scenario("F7_ROOMMATE_REJECTS").build
    maya, leo = Window("sublessor", guard), Window("subletter", guard)
    roommate = cast.listing("maya_room").roommates[0]
    maya.click(f"Reject ({roommate})")
    assert f"{roommate} declined. The match is cancelled." in _successes(maya)
    assert _status(b.listings["maya_room"]) == "live"
    leo.run()
    assert "The household declined this sublet" in leo.text()
    assert leo.markdown('class="match-pct"')  # Leo is back in his deck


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


def test_mode_switch_reaches_the_other_windows(seeded, guard):
    scenarios.load_scenario("F11_MODEL_OFF")
    leo = Window("subletter", guard)
    assert "Ranked by: hybrid model" in [c.value for c in leo.at.caption]
    admin = Window("admin", guard)
    admin.at.radio(key="adm_mode").set_value("rules")
    admin.run()
    assert "Ranked by: rules (model unavailable)" in _successes(admin)
    leo.run()
    assert "Ranked by: rules (model unavailable)" in [c.value for c in leo.at.caption]
    assert leo.markdown('class="match-pct"')  # the deck still works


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

ADMIN_BUTTONS = ("adm_pick", "adm_ranking", "adm_day", "adm_move_in", "adm_move_out", "adm_72h")


def _button(w: Window, key: str):
    return next((b for b in w.buttons() if b.key == key), None)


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
