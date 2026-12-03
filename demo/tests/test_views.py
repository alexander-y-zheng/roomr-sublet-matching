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
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import select
from streamlit.testing.v1 import AppTest

from core import config, matching, queries, services
from core import db as db_module
from core.models import Role, SettingKey, Swipe, User
from seed import cast, scenarios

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
                                    "subheader", "title") for e in getattr(at, kind)]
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
