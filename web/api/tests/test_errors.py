"""S1 (web/CLAUDE.md section 4.1): error shapes and the model fallback.

- A Python exception never reaches the client as a bare 500: it gets the refusal shape with a
  plain message and next step, and the traceback goes to the server log.
- A malformed request is a 422 of the same shape.
- If the models fail to load at startup, the server still starts and ranking falls back to the
  rule score, which the top bar says (R-ML-01).
"""

import json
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


def test_S1_out_of_range_ids_and_amounts_are_malformed_not_server_errors(client):
    """Review round 1: ids beyond SQLite's integer and non-finite or backward clock amounts are a
    422, never a 500."""
    assert client.get("/api/users/99999999999999999999999").status_code == 422
    assert client.get("/api/users/0").status_code == 422
    for body in ({"days": 1, "hours": -100}, {"hours": "inf"}, {"days": "nan"}, {"days": 367}):
        r = client.post("/api/admin/clock/advance", json=body)
        assert r.status_code == 422 and r.json()["ok"] is False, body
    assert client.post("/api/matches/1/sign", json={"user_id": 2**64}).status_code == 422
    # Review round 2: money and counts are bounded too.
    assert client.post("/api/subletters/1/request", json={"start_date": "2027-01-04", "end_date": "2027-06-26",
                                                          "budget": 10**19, "work_area": "kendall"}).status_code == 422
    form = {"landlord_id": 1, "neighborhood": "Fenway", "rent": 10**19, "start_date": "2027-01-04",
            "end_date": "2027-06-26", "household": {}, "roommate_names": [], "lat": float("nan")}
    r = client.post("/api/sublessors/1/listings", content=json.dumps(form).replace("NaN", '"nan"'),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422


@needs_pool
def test_S1_unknown_top_pick_or_landlord_is_a_404(client, preset):
    """Review round 1: a top pick or a listing naming nobody is refused before the service runs,
    so it neither logs a bogus event nor fails on a foreign key."""
    preset("F11_MODEL_OFF")
    leo = queries.user_by_persona("leo")
    events_before = queries.change_signature()[2]
    r = client.post("/api/top-pick", json={"kind": "subletter", "owner_id": leo, "target_id": 999999})
    assert r.status_code == 404 and r.json()["ok"] is False
    r = client.post("/api/top-pick", json={"kind": "listing", "owner_id": 999999, "target_id": leo})
    assert r.status_code == 404
    assert queries.change_signature()[2] == events_before
    maya = queries.user_by_persona("maya")
    form = {"landlord_id": 99999, "neighborhood": "Fenway", "rent": 1200, "start_date": "2027-01-04",
            "end_date": "2027-06-26", "household": {}, "roommate_names": []}
    r = client.post(f"/api/sublessors/{maya}/listings", json=form)
    assert r.status_code == 404 and r.json()["message"] == "No landlord with id 99999."


@needs_pool
def test_S1_a_second_load_and_other_writes_wait_for_a_running_load(client, preset):
    """Review round 1: two loads at once would merge two populations. While one runs, another
    load and every other write are refused with a next step; reads still answer."""
    from core import services

    preset("LIVE")
    assert services._LOAD_LOCK.acquire(blocking=False)
    try:
        body = client.post("/api/admin/scenario", json={"name": "F9_ONE_SIDED"}).json()
        assert body["ok"] is False and body["message"] == "A scenario is loading right now." and body["next_step"]
        body = client.post("/api/admin/force-fail", json={"on": True}).json()
        assert body == {"ok": False, "message": "A scenario is loading right now.",
                        "next_step": "Wait a few seconds, then try again.", "data": {}}
        assert client.get("/api/health").json()["top"]["scenario"] == "LIVE"
    finally:
        services._LOAD_LOCK.release()
    assert client.get("/api/admin/switches").json()["force_fail"] is False
    assert client.post("/api/admin/scenario", json={"name": "F9_ONE_SIDED"}).json()["ok"] is True
    assert not services.scenario_loading()


@needs_pool
def test_S1_household_cards_carry_only_the_household_side_scores(client, preset):
    """Review round 1 (R-PRIV-01): the subletter's own side of the score comes from their budget and
    commute, so the sublessor window gets match, p_b and the mode only."""
    preset("F9_ONE_SIDED")
    room = queries.listings_of(queries.user_by_persona("maya"))[0].id
    for card in client.get(f"/api/listings/{room}/deck").json()["cards"] + client.get(f"/api/listings/{room}/likes").json():
        assert set(card["scores"]) <= {"match", "p_b", "model_mode"} and "match" in card["scores"]


@needs_pool
def test_S1_unknown_staff_actor_or_a_non_student_check_is_a_404(client, preset):
    """Review round 3: an admin action naming no staff user is a 404 (not a 500 from the event's
    foreign key), and the school-email check runs for students only."""
    preset("F4_SCAM_LISTING")
    events_before = queries.change_signature()[2]
    for path, body in (("/api/admin/force-fail", {"on": True}), ("/api/admin/model-mode", {"mode": "rules"}),
                       ("/api/admin/clock/advance", {"hours": 1}), ("/api/admin/add-listing", {}),
                       ("/api/admin/scenario", {"name": "LIVE"})):
        r = client.post(path, json={**body, "actor_id": 999999})
        assert r.status_code == 404 and r.json()["message"] == "No staff with id 999999.", path
    leo = queries.user_by_persona("leo")
    assert client.post("/api/admin/force-fail", json={"on": True, "actor_id": leo}).status_code == 404
    assert queries.change_signature()[2] == events_before
    staff = queries.user_by_persona("staff")
    assert client.post("/api/admin/force-fail", json={"on": True, "actor_id": staff}).json()["ok"] is True
    northline = queries.user_by_persona("northline")
    assert client.post(f"/api/users/{northline}/verify", json={}).status_code == 404
    assert queries.user(northline).tries_left == config.MAX_VERIFY_TRIES


def test_S1_strings_have_a_ceiling(client):
    """Review round 3: a 100,000-character email is malformed (422); the services keep their own,
    smaller limits with a refusal that says how long."""
    r = client.post("/api/signup", json={"role": "subletter", "display_name": "Sam", "email": "a" * 100_000 + "@bu.edu"})
    assert r.status_code == 422
    r = client.post("/api/matches/1/messages", json={"sender_id": 1, "text": "x" * 6_000})
    assert r.status_code == 422


@needs_pool
def test_S1_household_values_from_form_options_are_accepted(client, preset):
    """Review round 4: the form offers smoking_ok / pets_ok as "true"/"false"; the API turns them
    into the booleans the service checks, and a missing answer is the service's refusal."""
    preset("F2_LANDLORD_REJECTS_LISTING")
    options = client.get("/api/form-options").json()["household_questions"]
    maya = queries.user_by_persona("maya")
    values = client.get("/api/demo-values").json()
    northline = next(l["landlord_id"] for l in client.get("/api/landlords").json() if l["persona_key"] == "northline")
    form = {**values["listing"]["maya"], "landlord_id": northline}
    form["household"] = {**form["household"], "smoking_ok": options["smoking_ok"][1]["value"],
                         "pets_ok": options["pets_ok"][0]["value"]}
    assert client.post(f"/api/sublessors/{maya}/listings", json=form).json()["ok"] is True
    form["household"] = {"bedtime": "11_to_1"}
    body = client.post(f"/api/sublessors/{maya}/listings", json=form).json()
    assert body["ok"] is False and body["message"].startswith("Pick one of the fixed household answers")
