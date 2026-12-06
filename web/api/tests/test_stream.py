"""S1 acceptance (web/CLAUDE.md sections 4.1 and 11): a change made through one endpoint reaches an
SSE listener within 2 s. The stream is read from a real uvicorn server on a free local port (the
TestClient can't read an endless response as it arrives), the same way a browser's EventSource
reads it."""

import json
import queue
import socket
import threading
import time
from collections.abc import Callable, Iterator

import httpx
import pytest
import uvicorn

from conftest import needs_pool

pytestmark = needs_pool

DEADLINE = 2.0  # root section 2: other windows follow within about 2 seconds


class Server:
    def __init__(self, url: str, app) -> None:
        self.url = url
        self.app = app


@pytest.fixture
def start_server(dist) -> Iterator[Callable[..., Server]]:
    """Start the API (startup included) in a thread; stopped at the end of the test."""
    running: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(heartbeat_seconds: float = 15.0) -> Server:
        from server import create_app

        app = create_app(client_dist=dist, heartbeat_seconds=heartbeat_seconds)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                               timeout_graceful_shutdown=1))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 120
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "the API didn't start"
            time.sleep(0.05)
        running.append((server, thread))
        return Server(f"http://127.0.0.1:{port}", app)

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(timeout=15)


class Listener:
    """Reads `GET /api/stream` in a thread, like a window's EventSource; messages go to a queue."""

    def __init__(self, url: str) -> None:
        self.messages: queue.Queue[tuple[float, str, dict]] = queue.Queue()
        self.raw: list[str] = []
        self._client = httpx.Client(timeout=httpx.Timeout(5.0, read=60.0))
        self._thread = threading.Thread(target=self._read, args=(url,), daemon=True)
        self._thread.start()

    def _read(self, url: str) -> None:
        try:
            with self._client.stream("GET", f"{url}/api/stream") as response:
                self.content_type = response.headers.get("content-type", "")
                event = None
                for line in response.iter_lines():
                    self.raw.append(line)
                    if line.startswith("event: "):
                        event = line.removeprefix("event: ")
                    elif line.startswith("data: ") and event:
                        self.messages.put((time.monotonic(), event, json.loads(line.removeprefix("data: "))))
                        event = None
        except (httpx.HTTPError, RuntimeError):
            pass  # closed by the test

    def next(self, kind: str = "change", timeout: float = 10.0) -> tuple[float, dict]:
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            assert left > 0, f"no {kind} message within {timeout} s"
            at, event, data = self.messages.get(timeout=left)
            if event == kind:
                return at, data

    def close(self) -> None:
        self._client.close()
        self._thread.join(timeout=5)


@pytest.fixture
def listen() -> Iterator[Callable[[str], Listener]]:
    opened: list[Listener] = []

    def open_(url: str) -> Listener:
        opened.append(Listener(url))
        return opened[-1]

    yield open_
    for listener in opened:
        listener.close()


def test_S1_a_change_reaches_a_stream_listener_within_2_seconds(preset, start_server, listen):
    """Acceptance: an action through one endpoint (another window) reaches a listener in < 2 s,
    with the kinds of the new events and whom they notify."""
    preset("F9_ONE_SIDED")
    server = start_server()
    listener = listen(server.url)
    _, first = listener.next()
    assert first["initial"] is True and first["scenario"] == "F9_ONE_SIDED" and first["event_id"] > 0
    assert listener.content_type.startswith("text/event-stream")
    assert listener.raw[0] == "retry: 1000"

    from core import queries

    maya, jordan = queries.user_by_persona("maya"), queries.user_by_persona("jordan")
    room = queries.listings_of(maya)[0].id
    with httpx.Client(base_url=server.url) as window:
        sent = time.monotonic()
        r = window.post(f"/api/listings/{room}/swipes", json={"sublessor_id": maya, "subletter_id": jordan,
                                                                "liked": True})
        assert r.json()["ok"] is True and r.json()["data"]["matched"] is True
    at, change = listener.next()
    assert at - sent < DEADLINE, f"took {at - sent:.2f} s"
    assert change["initial"] is False and change["reset"] is False
    assert change["event_id"] > first["event_id"]
    kinds = [e["kind"] for e in change["events"]]
    assert "match_created" in kinds
    notified = {u for e in change["events"] for u in e["notify"]}
    assert jordan in notified  # Jordan's window can toast "It's a match!"


def test_S1_every_listener_gets_the_change_and_a_scenario_load_is_a_reset(preset, start_server, listen):
    """Two windows both follow; a scenario load says `reset` (the client drops every cached read)."""
    preset("LIVE")
    server = start_server()
    windows = [listen(server.url), listen(server.url)]
    baselines = [w.next()[1] for w in windows]
    with httpx.Client(base_url=server.url, timeout=60) as admin:
        assert admin.post("/api/admin/force-fail", json={"on": True}).json()["ok"] is True
        for w, base in zip(windows, baselines):
            _, change = w.next()
            assert [e["kind"] for e in change["events"]] == ["force_fail_set"]
            assert change["event_id"] == base["event_id"] + 1
        assert admin.post("/api/admin/scenario", json={"name": "F10_NO_MATCHES"}).json()["ok"] is True
    for w, base in zip(windows, baselines):
        # A load can land in more than one poll (erase, then the preset): read until it says so.
        deadline = time.monotonic() + 10
        while True:
            _, change = w.next(timeout=max(0.1, deadline - time.monotonic()))
            # Review round 1: every change of a load is a reset without events, the one that
            # records the scenario included, so no preset setup step reaches a window as news.
            assert change["reset"] is True and change["events"] == [], change
            if change["scenario"] == "F10_NO_MATCHES":
                break
        assert change["generation"] != base["generation"]


def test_S1_heartbeat_keeps_the_stream_open(preset, start_server, listen):
    preset("LIVE")
    server = start_server(heartbeat_seconds=0.5)
    listener = listen(server.url)
    _, first = listener.next()
    _, beat = listener.next("heartbeat", timeout=5)
    assert beat == {"event_id": first["event_id"]}


def test_S1_nothing_polls_before_a_window_listens(client):
    """The poller starts with the first listener, so the API tests (and a server nobody opened)
    never read the database in the background."""
    assert client.app.state.broadcaster._task is None


def _brief(i: int, kind: str = "swipe_liked", notify: tuple[int, ...] = ()):
    from core import queries

    return queries.EventBrief(i, kind, notify)


def test_S1_tracker_reports_a_whole_load_as_one_reset_and_bounds_events():
    """Review round 1: a load is many commits; from the erase until the scenario is recorded every
    change is a reset with no events. Otherwise events are read up to the reported id only."""
    from live import Tracker

    calls: list[tuple] = []

    def events_after(after, up_to, limit):
        calls.append((after, up_to))
        return [_brief(i) for i in range(after + 1, up_to + 1)]

    t = Tracker()
    first = t.next(("g1", "LIVE", 10), events_after)
    assert first["reset"] is False and first["events"] == [] and calls == []
    assert t.next(("g1", "LIVE", 10), events_after) is None
    change = t.next(("g1", "LIVE", 12), events_after)
    assert change["reset"] is False and [e["id"] for e in change["events"]] == [11, 12] and calls == [(10, 12)]
    for signature in (("g2", None, 3), ("g2", None, 40), ("g2", "F9_ONE_SIDED", 41)):
        change = t.next(signature, events_after)
        assert change["reset"] is True and change["events"] == [], signature
    assert calls == [(10, 12)]
    change = t.next(("g2", "F9_ONE_SIDED", 43), events_after)
    assert change["reset"] is False and [e["id"] for e in change["events"]] == [42, 43]


def test_S1_tracker_reports_events_on_a_fresh_database_without_a_scenario():
    """Review round 2: no scenario yet but no load either (a fresh file): events are news."""
    from live import Tracker

    t = Tracker()
    t.next(("g0", None, 1), lambda after, up_to, limit: [])
    change = t.next(("g0", None, 3), lambda after, up_to, limit: [_brief(2), _brief(3)])
    assert change["reset"] is False and [e["id"] for e in change["events"]] == [2, 3]


def test_S1_events_after_stops_at_the_reported_id(preset):
    from core import queries

    preset("LIVE")
    newest = queries.change_signature()[2]
    found = queries.events_after(newest - 5, newest - 2)
    assert [e.id for e in found] == [newest - 4, newest - 3, newest - 2]
    assert [e.id for e in queries.events_after(newest - 60, newest, limit=50)][-1] == newest


def test_S1_a_new_listener_gets_the_signature_as_of_now(preset):
    """Review round 4: the first message is read when the listener connects, not taken from the
    poller's last reading, which can be a poll old (mid-load right after a scenario load)."""
    import asyncio

    from core import queries, services
    from live import Broadcaster

    preset("LIVE")

    async def run() -> dict:
        broadcaster = Broadcaster(poll_seconds=3600)  # polls once, then not again during the test
        await broadcaster.baseline()
        assert services.set_force_fail(True).ok  # a change the poller hasn't read
        _, initial = await broadcaster.baseline()
        await broadcaster.stop()
        return initial

    initial = asyncio.run(run())
    assert initial["initial"] is True and initial["event_id"] == queries.change_signature()[2]
