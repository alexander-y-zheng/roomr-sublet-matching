"""S1 (web/CLAUDE.md section 4.1): error shapes and the model fallback.

- A Python exception never reaches the client as a bare 500: it gets the refusal shape with a
  plain message and next step, and the traceback goes to the server log.
- A malformed request is a 422 of the same shape.
- If the models fail to load at startup, the server still starts and ranking falls back to the
  rule score, which the top bar says (R-ML-01).
"""

import logging

from fastapi.testclient import TestClient

from conftest import needs_pool
from core import config, matching, queries


def test_S1_unhandled_error_is_a_500_with_a_message(loose_client, monkeypatch, caplog):
    def broken():
        raise RuntimeError("boom: internal detail")

    monkeypatch.setattr(queries, "switches", broken)
    with caplog.at_level(logging.ERROR, logger="roomr.api"):
        r = loose_client.get("/api/admin/switches")
    assert r.status_code == 500
    assert r.json() == {"ok": False, "message": "Something went wrong on our side.",
                        "next_step": "Try again, or reload the window.", "detail": None}
    assert "boom" not in r.text  # no internals reach the client
    assert any("boom: internal detail" in (rec.exc_text or str(rec.exc_info)) for rec in caplog.records)


def test_S1_unhandled_error_in_a_post_is_a_500_with_a_message(loose_client, monkeypatch):
    from core import services

    def broken(*_args, **_kwargs):
        raise ValueError("bad state")

    monkeypatch.setattr(services, "set_force_fail", broken)
    r = loose_client.post("/api/admin/force-fail", json={"on": True})
    assert r.status_code == 500 and r.json()["ok"] is False and r.json()["next_step"]


def test_S1_malformed_request_is_a_422_with_the_refusal_shape(client):
    r = client.post("/api/subletters/abc/swipes", json={"listing_id": "x"})
    assert r.status_code == 422
    body = r.json()
    assert body["ok"] is False and body["message"] == "The request was malformed." and body["next_step"]
    assert {tuple(d["loc"])[-1] for d in body["detail"]} >= {"user_id", "listing_id", "liked"}


def test_S1_unknown_api_route_has_the_refusal_shape(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["ok"] is False and r.json()["message"] == "No API route /api/nope"
    r = client.post("/api/nope")
    assert r.status_code == 405 and r.json()["ok"] is False


def test_S1_models_missing_at_startup_fall_back_to_rules(dist, tmp_path, monkeypatch):
    """R-ML-01: the server starts without the content models; the top bar says rules mode."""
    from server import create_app

    monkeypatch.setattr(config, "CONTENT_A_MODEL", tmp_path / "missing.txt")
    with TestClient(create_app(client_dist=dist)) as c:
        body = c.get("/api/health").json()
    assert body["ok"] is True and body["models_problem"].startswith("Content models unavailable")
    assert body["top"]["mode_label"] == "Ranked by: rules (model unavailable)"


@needs_pool
def test_S1_models_missing_decks_still_rank_by_rules(dist, tmp_path, monkeypatch, preset):
    from server import create_app

    preset("F11_MODEL_OFF")
    monkeypatch.setattr(config, "CONTENT_A_MODEL", tmp_path / "missing.txt")
    with TestClient(create_app(client_dist=dist)) as c:
        leo = queries.user_by_persona("leo")
        deck = c.get(f"/api/subletters/{leo}/deck").json()
    assert deck["mode"] == "rules" and deck["mode_label"] == "Ranked by: rules (model unavailable)"
    assert deck["cards"] and all(card["scores"]["model_mode"] == "rules" for card in deck["cards"])


def test_S1_a_failing_preload_never_stops_the_server(dist, monkeypatch, caplog):
    from server import create_app

    def broken():
        raise ImportError("lightgbm DLL missing")

    monkeypatch.setattr(matching, "get_models", broken)
    with caplog.at_level(logging.ERROR, logger="roomr.api"), TestClient(create_app(client_dist=dist)) as c:
        assert c.get("/api/form-options").status_code == 200
    assert any("Model preload failed" in rec.getMessage() for rec in caplog.records)


def test_S1_old_database_is_reported_with_its_fix(client, monkeypatch):
    """S0 deferred: health surfaces a database built by an older schema, with the command that
    rebuilds it (R-UX-01), and writes nothing."""
    from core import db

    monkeypatch.setattr(db, "schema_is_current", lambda: False)
    body = client.get("/api/health").json()
    assert body == {"ok": False, "message": "This database was built by an older version of the app.",
                    "next_step": "Rebuild it: python -m seed.reset --scenario LIVE",
                    "models_problem": None, "top": None}
