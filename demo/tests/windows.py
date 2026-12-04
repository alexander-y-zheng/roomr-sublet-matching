"""Shared helpers for the AppTest view tests (tests/test_views.py) and the acceptance checklist
(tests/test_checklist.py): a Window is one browser window (the app at ?role=...), and the write
guard fails a test when a view writes to the database outside a core/services.py call (CLAUDE.md
section 19). The `seeded` and `guard` fixtures are in conftest.py.
"""

import functools
import inspect
import re
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine
from streamlit.testing.v1 import AppTest

from core import config, matching, queries, services
from core import db as db_module
from core.models import Listing

DEMO = Path(__file__).resolve().parent.parent
APP = DEMO / "app.py"
VIEW_FILES = [APP, *sorted((DEMO / "views").glob("*.py"))]
ROLES = ("sublessor", "subletter", "landlord", "admin")
WRITE_SQL = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)
RANK = re.compile(r"Ranked #(\d+) of (\d+)")
PCT = re.compile(r'class="match-pct"><b>(\d+)%</b>')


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


def guarded(monkeypatch) -> Iterator[WriteGuard]:  # noqa: ANN001
    """The `guard` fixture's body: wrap every public service so its depth is counted, listen to
    every statement, and fail at the end if a view wrote outside a service."""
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


# --- One window -------------------------------------------------------------------------------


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


# --- Small helpers ----------------------------------------------------------------------------


def _setting(key: str) -> str | None:
    with db_module.session_scope() as s:
        return db_module.get_setting(s, key)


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
    from seed import cast

    made = services.create_audience_profile(**{**cast.QUINN, "budget": config.BUDGET_MAX, **changes})
    assert made.ok, made.message
    return made.data["user_id"]


def _persona(w: Window, role: str) -> str:
    return w.at.sidebar.selectbox(key=f"persona_{role}").value


def _button(w: Window, key: str):
    return next((b for b in w.buttons() if b.key == key), None)


def _spotlight(w: Window) -> tuple[int, int, int]:
    """(rank, of, match %) of the pinned audience card (the first card on the page)."""
    rank, of = map(int, RANK.search(w.text()).groups())
    pct = int(PCT.search(w.markdown('class="match-pct"')[0]).group(1))
    return rank, of, pct


def _spotlight_chips(w: Window) -> str:
    """The pinned audience card's reason and watch-out chips (the first such block on the page)."""
    return next(m.value for m in w.at.markdown if 'class="chip reason"' in m.value or 'class="chip watch"' in m.value)
