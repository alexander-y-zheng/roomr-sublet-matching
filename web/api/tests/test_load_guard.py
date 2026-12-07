"""Reads during a scenario load (fix after S10): a load erases the database and rebuilds it through
many commits, so a read made meanwhile used to 500 for a moment (a query that expects whole data)
or answer half-built rows. The server now answers those reads 503 "loading", and the client
retries them quietly."""

import threading
import time

from core import queries, services
from core.services import Result

LOADING = {"ok": False, "message": "A scenario is loading right now.",
           "next_step": "Wait a few seconds, then try again.", "detail": {"loading": True}}


def _assert_loading(response) -> None:
    assert response.status_code == 503
    assert response.json() == LOADING
    assert response.headers["retry-after"] == "1"


def test_reads_wait_while_a_load_runs_and_the_live_paths_stay_open(client):
    assert client.get("/api/admin/audience").status_code == 200
    assert services._LOAD_LOCK.acquire(blocking=False)
    try:
        _assert_loading(client.get("/api/admin/audience"))
        _assert_loading(client.get("/api/personas/subletter"))
        _assert_loading(client.get("/api/users/1/matches"))
        head = client.head("/api/admin/audience")  # no body on a HEAD
        assert head.status_code == 503 and head.headers["retry-after"] == "1"
        # Open during a load: the top bar (it shows the load), the live signature (it announces the
        # load's end) and the photo credits (no database).
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/signature").status_code == 200
        assert client.get("/api/photo-credits").status_code == 200
        # Writes keep their refusal (HTTP 200, R-UX-01), not the 503.
        body = client.post("/api/admin/force-fail", json={"on": True})
        assert body.status_code == 200 and body.json()["message"] == LOADING["message"]
        # The built client is never held.
        assert client.get("/").status_code == 200
    finally:
        services._LOAD_LOCK.release()
    assert client.get("/api/admin/audience").status_code == 200
    assert client.get("/api/nope").status_code == 404


def test_a_read_that_fails_because_a_load_began_under_it_answers_loading(loose_client, monkeypatch):
    """The reported case: matches_for / household rank raise mid-load ("coroutine raised
    StopIteration"). The read started before the load, so only the overlap check can catch it."""
    def racing_read():
        assert services._LOAD_LOCK.acquire(blocking=False)  # the load starts while this read runs
        raise RuntimeError("coroutine raised StopIteration")

    monkeypatch.setattr(queries, "audience_status", racing_read)
    try:
        _assert_loading(loose_client.get("/api/admin/audience"))
    finally:
        services._LOAD_LOCK.release()


def test_a_read_that_succeeds_on_half_built_rows_answers_loading(client, monkeypatch):
    """A read can also succeed on partial rows (an empty deck, a missing match). It is held back the
    same way, so no window shows that answer."""
    def partial_read():
        assert services._LOAD_LOCK.acquire(blocking=False)
        return None

    monkeypatch.setattr(queries, "audience_status", partial_read)
    try:
        _assert_loading(client.get("/api/admin/audience"))
    finally:
        services._LOAD_LOCK.release()


def test_a_read_that_a_whole_load_ran_under_answers_loading(client, monkeypatch):
    """A slow read can outlast a whole load: the lock is free again when it answers, but the load
    request moved the epoch, so its answer (built partly on the old preset, partly on the new) is
    still held back."""
    entered, finish = threading.Event(), threading.Event()

    def slow_read():
        entered.set()
        assert finish.wait(5)
        return None

    def fast_load(name, actor_id=None):
        assert services._LOAD_LOCK.acquire(blocking=False)
        try:
            time.sleep(0.02)
        finally:
            services._LOAD_LOCK.release()
        return Result(True, f"Loaded {name}.", "", {"scenario": name, "seconds": 0.02, "suggested": {}})

    monkeypatch.setattr(queries, "audience_status", slow_read)
    monkeypatch.setattr(services, "load_scenario", fast_load)
    answers = {}
    reader = threading.Thread(target=lambda: answers.setdefault("read", client.get("/api/admin/audience")))
    reader.start()
    try:
        assert entered.wait(5)
        assert client.post("/api/admin/scenario", json={"name": "LIVE"}).json()["ok"] is True
        assert not services.scenario_loading()
    finally:
        finish.set()
        reader.join(5)
    _assert_loading(answers["read"])
    # The next read, after the load, answers normally.
    monkeypatch.setattr(queries, "audience_status", lambda: None)
    assert client.get("/api/admin/audience").status_code == 200


def test_a_server_error_with_no_load_is_still_a_500(loose_client, monkeypatch):
    def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(queries, "audience_status", broken)
    r = loose_client.get("/api/admin/audience")
    assert r.status_code == 500
    assert r.json()["message"] == "Something went wrong on our side."


def _run_in_thread(fn):
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("value", fn()))
    t.start()
    return t, out


def _fake_load(started: threading.Event | None = None, go: threading.Event | None = None):
    def load(name, actor_id=None):
        if started is not None:
            started.set()
        if go is not None:
            assert go.wait(5)  # the moment before the load takes the lock
        assert services._LOAD_LOCK.acquire(blocking=False)
        try:
            time.sleep(0.02)
        finally:
            services._LOAD_LOCK.release()
        return Result(True, f"Loaded {name}.", "", {"scenario": name, "seconds": 0.02, "suggested": {}})
    return load


def test_a_read_that_fails_after_a_whole_load_ran_under_it_answers_loading(loose_client, monkeypatch):
    entered, finish = threading.Event(), threading.Event()

    def slow_broken_read():
        entered.set()
        assert finish.wait(5)
        raise RuntimeError("coroutine raised StopIteration")

    monkeypatch.setattr(queries, "audience_status", slow_broken_read)
    monkeypatch.setattr(services, "load_scenario", _fake_load())
    reader, answers = _run_in_thread(lambda: loose_client.get("/api/admin/audience"))
    try:
        assert entered.wait(5)
        assert loose_client.post("/api/admin/scenario", json={"name": "LIVE"}).json()["ok"] is True
    finally:
        finish.set()
        reader.join(5)
    _assert_loading(answers["value"])


def test_reads_and_writes_wait_from_the_moment_a_load_request_arrives(client, monkeypatch):
    """Review: the lock is taken a moment after the load request arrives (its body is parsed, then
    the service runs on a worker thread). A read or write in that moment waits too."""
    started, go = threading.Event(), threading.Event()
    monkeypatch.setattr(services, "load_scenario", _fake_load(started, go))
    loader, loaded = _run_in_thread(lambda: client.post("/api/admin/scenario", json={"name": "LIVE"}))
    try:
        assert started.wait(5)
        assert not services.scenario_loading()  # the lock isn't taken yet
        _assert_loading(client.get("/api/admin/audience"))
        assert client.post("/api/admin/force-fail", json={"on": True}).json()["message"] == LOADING["message"]
    finally:
        go.set()
        loader.join(5)
    assert loaded["value"].json()["ok"] is True
    assert client.get("/api/admin/audience").status_code == 200
