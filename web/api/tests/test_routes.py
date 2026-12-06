"""S1 acceptance (web/CLAUDE.md section 11): every route has a happy-path test and a refusal test.

Each route below registers two cases. `test_S1_every_route_has_both_cases` fails when a route is
added to the app without them. A business refusal is HTTP 200 with `ok: false`, a message and a
next step (R-UX-01); an id that names nothing is a 404 and a malformed request a 422, both with the
same shape (section 4.1). A GET that takes no input has no way to refuse: its "refusal" case only
checks that the wrong method gets a 405 of the refusal shape (the error contract, not the handler).
Each case starts from a fresh copy of the preset it names (`preset`), so the cases are independent.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import needs_pool
from core import config, queries
from seed import cast

pytestmark = needs_pool

Case = Callable[[TestClient, Callable[[str], None]], None]
CASES: dict[tuple[str, str], dict[str, Case]] = {}


def case(method: str, path: str, kind: str) -> Callable[[Case], Case]:
    def register(fn: Case) -> Case:
        CASES.setdefault((method, path), {})[kind] = fn
        return fn

    return register


# --- Helpers ----------------------------------------------------------------------------------


def uid(persona: str) -> int:
    found = queries.user_by_persona(persona)
    assert found is not None, persona
    return found


def listing_of(persona: str) -> int:
    return queries.listings_of(uid(persona))[0].id


def match_of(persona: str, status: str | None = None, neighborhood: str | None = None) -> int:
    for m in queries.matches_for(uid(persona)):
        if (status is None or m.status == status) and (neighborhood is None or m.neighborhood == neighborhood):
            return m.id
    raise AssertionError(f"no match for {persona} ({status}, {neighborhood})")


def ok(r) -> dict:
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True, body
    assert body["message"]
    return body


def refused(r, contains: str | None = None) -> dict:
    """A business refusal: HTTP 200, ok false, what happened and what to do next (R-UX-01)."""
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is False, body
    assert body["message"] and body["next_step"], body
    if contains:
        assert contains in body["message"], body
    return body


def error(r, status: int) -> dict:
    assert r.status_code == status, r.text
    body = r.json()
    assert body["ok"] is False and body["message"] and body["next_step"], body
    return body


def get(api: TestClient, path: str, **params) -> object:
    r = api.get(path, params=params or None)
    assert r.status_code == 200, r.text
    return r.json()


def not_allowed(api: TestClient, path: str, method: str = "post") -> None:
    error(getattr(api, method)(path), 405)


MISSING = 999_999


# --- Session ----------------------------------------------------------------------------------


@case("GET", "/api/health", "happy")
def _(api, preset):
    preset("LIVE")
    body = get(api, "/api/health")
    assert body["ok"] is True and body["top"]["scenario"] == "LIVE"
    assert body["top"]["mode_label"] == "Ranked by: hybrid model"
    assert body["models_problem"] is None


@case("GET", "/api/health", "refusal")
def _(api, preset):
    from core import db

    original = db.schema_is_current
    db.schema_is_current = lambda: False
    try:
        body = get(api, "/api/health")
    finally:
        db.schema_is_current = original
    assert body["ok"] is False and body["top"] is None
    assert body["message"] == "This database was built by an older version of the app."
    assert "seed.reset" in body["next_step"]


@case("GET", "/api/form-options", "happy")
def _(api, preset):
    body = get(api, "/api/form-options")
    assert [p["key"] for p in body["periods"]] == [p.key for p in config.CO_OP_PERIODS]
    assert body["budget"] == {"min": 1000, "max": 2200, "step": 50}
    assert body["audience_names"] == list(config.AUDIENCE_NAMES)
    assert body["live_form_offers_step_free"] is False
    assert {c["value"] for c in body["subletter_questions"]["smoking"]} == {"no", "outside_only", "yes"}
    assert "Not a current tenant of this unit" in body["landlord_reject_reasons"]  # R-TRUST-05 (S2)
    assert [c["value"] for c in body["ownership_doc_kinds"]] == ["deed", "management_agreement"]
    assert body["ownership_max_bytes"] == 5 * 1024 * 1024 and "image/svg+xml" in body["ownership_upload_types"]
    assert body["ownership_caption"].startswith("In production: deed or management agreement")
    assert [s["name"] for s in body["scenarios"]] == list(config.SCENARIOS)


@case("GET", "/api/form-options", "refusal")
def _(api, preset):
    not_allowed(api, "/api/form-options")


@case("GET", "/api/demo-values", "happy")
def _(api, preset):
    body = get(api, "/api/demo-values")
    assert body["audience"]["display_name"] == "Quinn"
    assert body["signup"]["maya"]["email"] == "maya.demo@northeastern.edu"
    assert body["listing"]["maya"]["start_date"] == "2027-01-02"
    assert body["listing_landlord"]["maya"] == "northline"
    assert [a["kind"] for a in body["ownership"]["beacon_row"]] == ["deed", "management_agreement"]  # F12
    assert body["listing"]["maya"]["lease_file_name"] == body["lease_file_name"] == "lease_SAMPLE.svg"
    assert body["samples"]["deed_SAMPLE.svg"] == "/samples/deed_SAMPLE.svg"
    assert body["chat"]["riley"] == cast.F5_SCAM_MESSAGE


@case("GET", "/api/demo-values", "refusal")
def _(api, preset):
    not_allowed(api, "/api/demo-values")


@case("GET", "/api/personas/{window}", "happy")
def _(api, preset):
    preset("LIVE")
    body = get(api, "/api/personas/subletter")
    assert body["suggested"] == body["default"] == "new_audience"
    preset("MAIN")
    body = get(api, "/api/personas/sublessor")
    assert body["default"] == "signup:maya" and body["marker"][1] == "signup:maya"
    assert any(o["value"] == "signup:maya" for o in body["options"])
    staff = get(api, "/api/personas/admin")
    assert [o["label"].split(" ·")[0] for o in staff["options"]] == ["Pat"]


@case("GET", "/api/personas/{window}", "refusal")
def _(api, preset):
    error(api.get("/api/personas/tenant"), 422)


@case("GET", "/api/users/{user_id}", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    body = get(api, f"/api/users/{uid('leo')}")
    assert body["name"] == "Leo" and body["verified"] is True and body["locked"] is False
    assert body["email"] == "leo.demo@drexel.edu"  # the persona's own email, shown to itself


@case("GET", "/api/users/{user_id}", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.get(f"/api/users/{MISSING}"), 404)
    error(api.get("/api/users/leo"), 422)


@case("GET", "/api/users/{user_id}/notifications", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    notes = get(api, f"/api/users/{uid('maya')}/notifications")
    assert notes and all(n["text"] for n in notes)
    assert any(n["kind"] == "match_created" for n in notes)


@case("GET", "/api/users/{user_id}/notifications", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.get(f"/api/users/{MISSING}/notifications"), 404)


@case("GET", "/api/users/{user_id}/matches", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    [m] = get(api, f"/api/users/{uid('leo')}/matches")
    assert m["status"] == "matched" and m["other_name"] == "Maya" and m["open"] is True
    assert m["agreement"] is None and m["payments"] == []
    assert [s["label"] for s in m["steps"]][0] == "Matched"


@case("GET", "/api/users/{user_id}/matches", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.get(f"/api/users/{MISSING}/matches"), 404)


@case("POST", "/api/signup", "happy")
def _(api, preset):
    preset("MAIN")
    body = ok(api.post("/api/signup", json={"role": "sublessor", "display_name": "Maya",
                                            "email": "maya.demo@northeastern.edu", "persona_key": "maya"}))
    assert queries.user(body["data"]["user_id"]).persona_key == "maya"


@case("POST", "/api/signup", "refusal")
def _(api, preset):
    preset("MAIN")
    refused(api.post("/api/signup", json={"role": "subletter", "display_name": "Leo Smith", "email": "x@bu.edu"}),
            "first name")
    error(api.post("/api/signup", json={"role": "landlord", "display_name": "Lee", "email": "x@bu.edu"}), 422)
    # Review round 2: a cast member signs up once, and only from their own window.
    leo = {"role": "subletter", "display_name": "Leo", "email": cast.LEO.email, "persona_key": "leo"}
    ok(api.post("/api/signup", json=leo))
    refused(api.post("/api/signup", json=leo), "Leo has already signed up.")
    assert [o["label"] for o in get(api, "/api/personas/subletter")["options"]].count("Leo · Drexel University") == 1
    error(api.post("/api/signup", json={**leo, "role": "sublessor", "persona_key": "northline"}), 422)


@case("POST", "/api/users/{user_id}/verify", "happy")
def _(api, preset):
    preset("MAIN")
    user_id = ok(api.post("/api/signup", json={"role": "sublessor", "display_name": "Maya",
                                               "email": "maya.demo@northeastern.edu"}))["data"]["user_id"]
    body = ok(api.post(f"/api/users/{user_id}/verify", json={}))
    assert body["data"]["check"] == "pass" and body["data"]["simulated"] is True


@case("POST", "/api/users/{user_id}/verify", "refusal")
def _(api, preset):
    """F1: a non-school email fails with "2 tries left"."""
    preset("F1_STUDENT_FAIL")
    user_id = ok(api.post("/api/signup", json={"role": "subletter", "display_name": "Alex",
                                               "email": cast.ALEX.email}))["data"]["user_id"]
    body = refused(api.post(f"/api/users/{user_id}/verify", json={}))
    assert "2 tries left" in body["next_step"] and body["data"]["tries_left"] == 2


@case("POST", "/api/top-pick", "happy")
def _(api, preset):
    preset("F11_MODEL_OFF")
    deck = get(api, f"/api/subletters/{uid('leo')}/deck")
    assert deck["top_pick_is_new"] is True
    body = ok(api.post("/api/top-pick", json={"kind": "subletter", "owner_id": uid("leo"),
                                              "target_id": deck["top_pick_id"]}))
    assert body["data"]["target_id"] == deck["top_pick_id"]
    assert get(api, f"/api/subletters/{uid('leo')}/deck")["top_pick_is_new"] is False


@case("POST", "/api/top-pick", "refusal")
def _(api, preset):
    error(api.post("/api/top-pick", json={"kind": "landlord", "owner_id": 1, "target_id": 2}), 422)


@case("GET", "/api/stream", "happy")
def _(api, preset):
    pytest.skip("covered by tests/test_stream.py, which needs a real server to read a live stream")


@case("GET", "/api/stream", "refusal")
def _(api, preset):
    not_allowed(api, "/api/stream")


@case("GET", "/api/signature", "happy")
def _(api, preset):
    preset("LIVE")
    body = get(api, "/api/signature")
    assert body["scenario"] == "LIVE" and body["generation"] and body["event_id"] > 0
    assert body["initial"] is True and body["events"] == []


@case("GET", "/api/signature", "refusal")
def _(api, preset):
    not_allowed(api, "/api/signature")


# --- Subletter --------------------------------------------------------------------------------


@case("POST", "/api/audience", "happy")
def _(api, preset):
    """L3: the profile is created with is_audience and becomes the subletter window's suggestion."""
    preset("LIVE")
    body = ok(api.post("/api/audience", json=cast.QUINN))
    me = get(api, f"/api/users/{body['data']['user_id']}")
    assert me["is_audience"] is True and me["verified"] is True
    assert get(api, "/api/personas/subletter")["default"] == f"user:{me['id']}"


@case("POST", "/api/audience", "refusal")
def _(api, preset):
    """L2: a non-school email fails with "2 tries left"; a name off the list is refused."""
    preset("LIVE")
    body = refused(api.post("/api/audience", json={**cast.QUINN, "email": cast.DEMO_VALUES.audience_bad_email}))
    assert "2 tries left" in body["next_step"] and body["data"]["user_id"]
    refused(api.post("/api/audience", json={**cast.QUINN, "display_name": "Bob"}), "Pick a name from the list.")


@case("GET", "/api/subletters/{user_id}/request", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    body = get(api, f"/api/subletters/{uid('leo')}/request")
    assert body["budget"] == cast.LEO.budget and body["work_area_name"]
    assert body["answers"] == cast.LEO.answers


@case("GET", "/api/subletters/{user_id}/request", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    error(api.get(f"/api/subletters/{uid('maya')}/request"), 404)  # Maya is a sublessor


@case("GET", "/api/subletters/{user_id}/answers", "happy")
def _(api, preset):
    """Review round 2: the saved answers, even without an active request (the form starts there)."""
    preset("AFTER_MATCH")
    assert get(api, f"/api/subletters/{uid('leo')}/answers") == cast.LEO.answers


@case("GET", "/api/subletters/{user_id}/answers", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    error(api.get(f"/api/subletters/{uid('maya')}/answers"), 404)


@case("POST", "/api/subletters/{user_id}/answers", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    answers = {**cast.LEO.answers, "noise": "lively"}
    ok(api.post(f"/api/subletters/{uid('leo')}/answers", json={"answers": answers}))
    assert queries.answers_of(uid("leo"))["noise"] == "lively"


@case("POST", "/api/subletters/{user_id}/answers", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    refused(api.post(f"/api/subletters/{uid('leo')}/answers", json={"answers": {**cast.LEO.answers, "noise": "loud"}}))


@case("POST", "/api/subletters/{user_id}/request", "happy")
def _(api, preset):
    preset("F10_NO_MATCHES")
    request = {"start_date": "2027-01-04", "end_date": "2027-06-26", "budget": 1500, "work_area": cast.TAYLOR.work_area}
    ok(api.post(f"/api/subletters/{uid('taylor')}/request", json=request))
    assert get(api, f"/api/subletters/{uid('taylor')}/request")["budget"] == 1500


@case("POST", "/api/subletters/{user_id}/request", "refusal")
def _(api, preset):
    preset("F10_NO_MATCHES")
    request = {"start_date": "2027-06-26", "end_date": "2027-01-04", "budget": 1500, "work_area": cast.TAYLOR.work_area}
    refused(api.post(f"/api/subletters/{uid('taylor')}/request", json=request), "end date")
    error(api.post(f"/api/subletters/{uid('taylor')}/request", json={**request, "start_date": "soon"}), 422)


@case("GET", "/api/subletters/{user_id}/deck", "happy")
def _(api, preset):
    """M1 / TC-MATCH-02: Maya's room is Leo's top pick; cards carry reasons and watch-outs."""
    preset("F11_MODEL_OFF")
    deck = get(api, f"/api/subletters/{uid('leo')}/deck")
    assert deck["mode"] == "hybrid" and deck["mode_label"] == "Ranked by: hybrid model"
    top = deck["cards"][0]
    assert top["listing_id"] == listing_of("maya") and top["top_pick"] is True
    assert 2 <= len(top["reasons"]) <= 3 and 1 <= len(top["watchouts"]) <= 2
    assert deck["n_swipes"] == 0 and deck["cf_weight"] == 0


@case("GET", "/api/subletters/{user_id}/deck", "refusal")
def _(api, preset):
    preset("F11_MODEL_OFF")
    error(api.get(f"/api/subletters/{uid('maya')}/deck"), 404)


@case("POST", "/api/subletters/{user_id}/swipes", "happy")
def _(api, preset):
    preset("F11_MODEL_OFF")
    leo = uid("leo")
    top = get(api, f"/api/subletters/{leo}/deck")["cards"][0]["listing_id"]
    body = ok(api.post(f"/api/subletters/{leo}/swipes", json={"listing_id": top, "liked": True, "note": "Quiet!"}))
    assert body["data"].get("matched") in (None, False)
    deck = get(api, f"/api/subletters/{leo}/deck")
    assert deck["n_swipes"] == 1 and top not in [c["listing_id"] for c in deck["cards"]]


@case("POST", "/api/subletters/{user_id}/swipes", "refusal")
def _(api, preset):
    preset("F11_MODEL_OFF")
    refused(api.post(f"/api/subletters/{uid('leo')}/swipes", json={"listing_id": MISSING, "liked": True}))


@case("GET", "/api/subletters/{user_id}/likes", "happy")
def _(api, preset):
    preset("F11_MODEL_OFF")
    room = listing_of("maya")
    ok(api.post(f"/api/listings/{room}/swipes", json={"sublessor_id": uid("maya"), "subletter_id": uid("leo"),
                                                      "liked": True}))
    likes = get(api, f"/api/subletters/{uid('leo')}/likes")
    assert [c["listing_id"] for c in likes] == [room]


@case("GET", "/api/subletters/{user_id}/likes", "refusal")
def _(api, preset):
    preset("F11_MODEL_OFF")
    error(api.get(f"/api/subletters/{MISSING}/likes"), 404)


@case("POST", "/api/subletters/{user_id}/waitlist", "happy")
def _(api, preset):
    """F10: Taylor has no rooms and joins the waitlist."""
    preset("F10_NO_MATCHES")
    taylor = uid("taylor")
    assert get(api, f"/api/subletters/{taylor}/deck")["cards"] == []
    ok(api.post(f"/api/subletters/{taylor}/waitlist"))
    assert get(api, f"/api/subletters/{taylor}/request")["waitlisted"] is True


@case("POST", "/api/subletters/{user_id}/waitlist", "refusal")
def _(api, preset):
    preset("F10_NO_MATCHES")
    refused(api.post(f"/api/subletters/{uid('northline')}/waitlist"), "Only a subletter")


# --- Market aggregation: Around Boston (S3, R-AGG-01) -------------------------------------------


def audience() -> int:
    found = queries.top_bar().audience_user_id
    assert found is not None
    return found


@case("GET", "/api/subletters/{user_id}/around-boston", "happy")
def _(api, preset):
    """S3 acceptance: the default LIVE audience (Quinn: spring, $1,300, Kendall Square, default
    answers) sees at least 5 rooms elsewhere, each labeled unverified with the fit label."""
    preset("LIVE_BACKUP")
    body = get(api, f"/api/subletters/{audience()}/around-boston")
    assert body["has_request"] is True and body["count"] >= 5 and len(body["entries"]) == body["count"]
    assert body["headline"].startswith(f"{body['count']} more rooms elsewhere fit your dates and budget")
    assert body["flagged"] == sum(1 for e in body["entries"] if e["card"]["price_flag"])
    for entry in body["entries"]:
        assert entry["fit_label"] == "Fit on dates, price and commute only"
        assert entry["card"]["badge"] == "Unverified · not on Roomr" and entry["card"]["rent"] <= 1300
        assert entry["card"]["key"].startswith("ext-") and entry["invited"] is False
    flags = [e["card"]["price_flag"] is not None for e in body["entries"]]
    assert flags == sorted(flags)  # price-flagged rooms come last


@case("GET", "/api/subletters/{user_id}/around-boston", "refusal")
def _(api, preset):
    preset("LIVE_BACKUP")
    error(api.get(f"/api/subletters/{MISSING}/around-boston"), 404)
    error(api.get(f"/api/subletters/{uid('northline')}/around-boston"), 404)


@case("POST", "/api/subletters/{user_id}/external-invites", "happy")
def _(api, preset):
    """Ask them to join Roomr: once per (subletter, room); the card then shows the invite."""
    preset("LIVE_BACKUP")
    quinn = audience()
    key = get(api, f"/api/subletters/{quinn}/around-boston")["entries"][0]["card"]["key"]
    sent = ok(api.post(f"/api/subletters/{quinn}/external-invites", json={"external_key": key}))
    assert sent["message"] == "Invite sent: we'll let you know if they join." and sent["data"]["already_sent"] is False
    again = ok(api.post(f"/api/subletters/{quinn}/external-invites", json={"external_key": key}))
    assert again["data"]["already_sent"] is True
    entries = get(api, f"/api/subletters/{quinn}/around-boston")["entries"]
    assert [e["card"]["key"] for e in entries if e["invited"]] == [key]
    assert get(api, "/api/admin/dashboard")["market"][0]["run"] == 1


@case("POST", "/api/subletters/{user_id}/external-invites", "refusal")
def _(api, preset):
    preset("LIVE_BACKUP")
    refused(api.post(f"/api/subletters/{audience()}/external-invites", json={"external_key": "ext-000000000000"}),
            "isn't in Around Boston")
    refused(api.post(f"/api/subletters/{uid('northline')}/external-invites", json={"external_key": "ext-1"}),
            "Only a subletter")
    error(api.post(f"/api/subletters/{audience()}/external-invites", json={}), 422)


@case("GET", "/api/market/coverage", "happy")
def _(api, preset):
    """S3 acceptance: the totals match the snapshot (983 rows; Craigslist, 6 portals and the
    Internet Archive live; the planned sources carry no listings)."""
    body = get(api, "/api/market/coverage")
    assert body["total_rows"] == 983 and sum(body["rows_by_origin"].values()) == 983
    live = [s["short_name"] for s in body["sources"] if s["status"] == "live"]
    assert live[0] == "Craigslist" and live[-1] == "Internet Archive" and len(live) == 8
    assert sum(1 for s in live if s.endswith("portal")) == 6
    assert all(s["rows"] is None for s in body["sources"] if s["status"] == "planned")
    assert body["price_flagged"] > 0 and body["duplicates_merged"] > 0


@case("GET", "/api/market/coverage", "refusal")
def _(api, preset):
    from pathlib import Path

    original = config.ML_DATA_DIR
    config.ML_DATA_DIR = Path(original) / "missing"
    try:
        body = error(api.get("/api/market/coverage"), 404)
    finally:
        config.ML_DATA_DIR = original
    assert "generate_training_data" in body["next_step"]


# --- Photos (S11, R-IMG-01) -------------------------------------------------------------------


@case("GET", "/api/photo-credits", "happy")
def _(api, preset):
    """The Photo credits page: every reviewed photo with its author, license and source page."""
    body = get(api, "/api/photo-credits")
    assert "illustrative" in body["note"] and len(body["photos"]) >= 40
    assert all(p["author"] and p["license"] and p["source_url"].startswith("https://") for p in body["photos"])
    assert api.get(body["photos"][0]["src"]).status_code == 200


@case("GET", "/api/photo-credits", "refusal")
def _(api, preset):
    not_allowed(api, "/api/photo-credits")


# --- Sublessor --------------------------------------------------------------------------------


@case("GET", "/api/sublessors/{user_id}/listings", "happy")
def _(api, preset):
    preset("F6_UNVERIFIED_LANDLORD")
    [listing] = get(api, f"/api/sublessors/{uid('chris')}/listings")
    assert listing["status"] == "blocked" and listing["can_resend"] is True
    assert listing["headline"] == "Can't go live: landlord account not verified."  # F6
    assert listing["badge"] == "Synthetic"


@case("GET", "/api/sublessors/{user_id}/listings", "refusal")
def _(api, preset):
    preset("F6_UNVERIFIED_LANDLORD")
    error(api.get(f"/api/sublessors/{uid('quick_keys')}/listings"), 404)


def _maya_listing_form(api) -> dict:
    values = get(api, "/api/demo-values")
    landlords = get(api, "/api/landlords")
    landlord_id = next(l["landlord_id"] for l in landlords if l["persona_key"] == values["listing_landlord"]["maya"])
    return {**values["listing"]["maya"], "landlord_id": landlord_id}


@case("POST", "/api/sublessors/{user_id}/listings", "happy")
def _(api, preset):
    """M1: Maya lists her room with the demo values; it goes to Northline."""
    preset("F2_LANDLORD_REJECTS_LISTING")
    body = ok(api.post(f"/api/sublessors/{uid('maya')}/listings", json=_maya_listing_form(api)))
    assert body["data"]["status"] == "pending_landlord"


@case("POST", "/api/sublessors/{user_id}/listings", "refusal")
def _(api, preset):
    preset("F2_LANDLORD_REJECTS_LISTING")
    form = {**_maya_listing_form(api), "end_date": "2026-12-01"}
    refused(api.post(f"/api/sublessors/{uid('maya')}/listings", json=form))


@case("GET", "/api/landlords", "happy")
def _(api, preset):
    preset("LIVE")
    found = {l["company"]: l["verified"] for l in get(api, "/api/landlords")}
    assert found["Northline Properties"] is True and found["Quick Keys Management"] is False


@case("GET", "/api/landlords", "refusal")
def _(api, preset):
    not_allowed(api, "/api/landlords")


@case("GET", "/api/price-suggestion", "happy")
def _(api, preset):
    body = get(api, "/api/price-suggestion", room_type="private_room", neighborhood="Mission Hill", zip="02120")
    assert "median" in body["text"]


@case("GET", "/api/price-suggestion", "refusal")
def _(api, preset):
    error(api.get("/api/price-suggestion", params={"room_type": "private_room", "neighborhood": "Fenway"}), 422)
    assert get(api, "/api/price-suggestion", room_type="private_room", neighborhood="", zip="02120")["text"] is None


@case("GET", "/api/listings/{listing_id}", "happy")
def _(api, preset):
    preset("F2_LANDLORD_REJECTS_LISTING")
    body = get(api, f"/api/listings/{listing_of('maya')}")
    assert body["status"] == "pending_landlord" and body["landlord_company"] == "Northline Properties"
    assert body["roommates"] == ["Priya", "Sam"]


@case("GET", "/api/listings/{listing_id}", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.get(f"/api/listings/{MISSING}"), 404)


@case("POST", "/api/listings/{listing_id}/resend", "happy")
def _(api, preset):
    """A listing approval that timed out (72 h) is resent to the landlord (R-TRUST-03)."""
    preset("F2_LANDLORD_REJECTS_LISTING")
    room = listing_of("maya")
    ok(api.post("/api/admin/clock/advance", json={"hours": config.LANDLORD_TIMEOUT_HOURS}))
    assert get(api, f"/api/listings/{room}")["status"] == "landlord_no_response"
    body = ok(api.post(f"/api/listings/{room}/resend", json={"sublessor_id": uid("maya")}))
    assert body["data"]["status"] == "pending_landlord"


@case("POST", "/api/listings/{listing_id}/resend", "refusal")
def _(api, preset):
    preset("F6_UNVERIFIED_LANDLORD")
    room = listing_of("chris")
    refused(api.post(f"/api/listings/{room}/resend", json={"sublessor_id": uid("chris")}))  # still unverified
    refused(api.post(f"/api/listings/{room}/resend", json={"sublessor_id": uid("quick_keys")}), "isn't yours")


@case("GET", "/api/listings/{listing_id}/deck", "happy")
def _(api, preset):
    preset("F11_MODEL_OFF")
    deck = get(api, f"/api/listings/{listing_of('maya')}/deck")
    assert deck["cards"] and deck["mode_label"] == "Ranked by: hybrid model"
    leo = next(c for c in deck["cards"] if c["user_id"] == uid("leo"))
    assert leo["first_name"] == "Leo" and "email" not in leo and "budget" not in leo  # R-PRIV-01


@case("GET", "/api/listings/{listing_id}/deck", "refusal")
def _(api, preset):
    preset("F11_MODEL_OFF")
    error(api.get(f"/api/listings/{MISSING}/deck"), 404)


@case("GET", "/api/listings/{listing_id}/likes", "happy")
def _(api, preset):
    """F9: Jordan liked Maya's room, so Jordan is in Maya's Likes you."""
    preset("F9_ONE_SIDED")
    likes = get(api, f"/api/listings/{listing_of('maya')}/likes")
    assert [c["first_name"] for c in likes] == ["Jordan"]


@case("GET", "/api/listings/{listing_id}/likes", "refusal")
def _(api, preset):
    preset("F9_ONE_SIDED")
    error(api.get(f"/api/listings/{MISSING}/likes"), 404)


@case("GET", "/api/listings/{listing_id}/spotlight", "happy")
def _(api, preset):
    """L8: A's spotlight shows the audience profile with its match % and rank."""
    preset("LIVE_BACKUP")
    a = get(api, "/api/health")["top"]["contrast"]["a_listing_id"]
    spot = get(api, f"/api/listings/{a}/spotlight")
    assert spot["card"]["first_name"] == "Quinn" and spot["card"]["is_audience"] is True
    assert spot["message"] == f"Ranked #{spot['rank']} of {spot['of']} for this room"
    preset("LIVE")
    assert api.get(f"/api/listings/{a}/spotlight").json() is None  # no audience profile yet


@case("GET", "/api/listings/{listing_id}/spotlight", "refusal")
def _(api, preset):
    preset("LIVE_BACKUP")
    error(api.get(f"/api/listings/{MISSING}/spotlight"), 404)


@case("POST", "/api/listings/{listing_id}/swipes", "happy")
def _(api, preset):
    """F9: Maya passes on Jordan: no match, no chat."""
    preset("F9_ONE_SIDED")
    body = ok(api.post(f"/api/listings/{listing_of('maya')}/swipes",
                       json={"sublessor_id": uid("maya"), "subletter_id": uid("jordan"), "liked": False,
                             "pass_reason": "other"}))
    assert not body["data"].get("matched")
    assert get(api, f"/api/users/{uid('jordan')}/matches") == []


@case("POST", "/api/listings/{listing_id}/swipes", "refusal")
def _(api, preset):
    preset("F9_ONE_SIDED")
    refused(api.post(f"/api/listings/{listing_of('maya')}/swipes",
                     json={"sublessor_id": uid("jordan"), "subletter_id": uid("jordan"), "liked": True}))


@case("GET", "/api/contrast-people", "happy")
def _(api, preset):
    preset("LIVE_BACKUP")
    body = get(api, "/api/contrast-people")
    top = get(api, "/api/health")["top"]
    assert (body["a_listing_id"], body["b_listing_id"]) == (top["contrast"]["a_listing_id"],
                                                            top["contrast"]["b_listing_id"])
    preset("LIVE")
    assert api.get("/api/contrast-people").json() is None


@case("GET", "/api/contrast-people", "refusal")
def _(api, preset):
    not_allowed(api, "/api/contrast-people")


# --- Matches and chat -------------------------------------------------------------------------


@case("GET", "/api/matches/{match_id}/messages", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    msgs = get(api, f"/api/matches/{match_of('leo')}/messages", viewer_id=uid("leo"))
    assert [m["mine"] for m in msgs] == [True, False]
    assert msgs[1]["sender_name"] == "Maya" and msgs[0]["warning"] is None


@case("GET", "/api/matches/{match_id}/messages", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    error(api.get(f"/api/matches/{match_of('leo', neighborhood='Mission Hill')}/messages",
                  params={"viewer_id": uid("jordan")}), 404)


@case("POST", "/api/matches/{match_id}/messages", "happy")
def _(api, preset):
    """F5: Riley's scam message is flagged; Leo sees the warning banner."""
    preset("F5_SCAM_MESSAGE")
    match_id = match_of("riley")
    body = ok(api.post(f"/api/matches/{match_id}/messages", json={"sender_id": uid("riley"),
                                                                 "text": cast.F5_SCAM_MESSAGE}))
    assert body["data"]["flagged"] is True
    last = get(api, f"/api/matches/{match_id}/messages", viewer_id=uid("leo"))[-1]
    assert last["warning"] == config.OFF_PLATFORM_WARNING


@case("POST", "/api/matches/{match_id}/messages", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    refused(api.post(f"/api/matches/{match_of('leo')}/messages", json={"sender_id": uid("leo"), "text": "  "}))


@case("POST", "/api/matches/{match_id}/propose", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    ok(api.post(f"/api/matches/{match_of('maya')}/propose", json={"user_id": uid("maya")}))
    [m] = get(api, f"/api/users/{uid('maya')}/matches")
    assert m["status"] == "proposed" and [r["name"] for r in m["roommates"]] == ["Priya", "Sam"]


@case("POST", "/api/matches/{match_id}/propose", "refusal")
def _(api, preset):
    """F8: Jordan's proposal is refused because Maya's room is on hold."""
    preset("F8_DOUBLE_BOOKING")
    jordan_deal = match_of("jordan")
    refused(api.post(f"/api/matches/{jordan_deal}/propose", json={"user_id": uid("maya")}), "on hold")


@case("POST", "/api/roommate-approvals/{approval_id}", "happy")
def _(api, preset):
    preset("F7_ROOMMATE_REJECTS")
    [m] = get(api, f"/api/users/{uid('maya')}/matches")
    for r in m["roommates"]:
        ok(api.post(f"/api/roommate-approvals/{r['id']}", json={"approve": True}))
    [m] = get(api, f"/api/users/{uid('maya')}/matches")
    assert m["status"] == "landlord_pending"


@case("POST", "/api/roommate-approvals/{approval_id}", "refusal")
def _(api, preset):
    preset("F7_ROOMMATE_REJECTS")
    refused(api.post(f"/api/roommate-approvals/{MISSING}", json={"approve": True}))


def _signed(api) -> int:
    """F8's landlord-approved deal between Maya and Leo, signed by both."""
    match_id = match_of("maya", status="landlord_approved")
    ok(api.post(f"/api/matches/{match_id}/sign", json={"user_id": uid("maya")}))
    ok(api.post(f"/api/matches/{match_id}/sign", json={"user_id": uid("leo")}))
    return match_id


def _status(match_id: int, persona: str) -> dict:
    return next(m for m in queries.matches_for(uid(persona)) if m.id == match_id).__dict__


@case("POST", "/api/matches/{match_id}/sign", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _signed(api)
    [m] = [m for m in get(api, f"/api/users/{uid('leo')}/matches") if m["id"] == match_id]
    assert m["status"] == "signed" and m["agreement"]["fully_signed"] is True
    assert m["agreement"]["address"]  # R-PRIV-01: the address appears on the signed agreement only


@case("POST", "/api/matches/{match_id}/sign", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    refused(api.post(f"/api/matches/{match_of('maya')}/sign", json={"user_id": uid("maya")}))


@case("POST", "/api/matches/{match_id}/pay", "happy")
def _(api, preset):
    """L12: payment shows "held"."""
    preset("F8_DOUBLE_BOOKING")
    match_id = _signed(api)
    ok(api.post(f"/api/matches/{match_id}/pay", json={"user_id": uid("leo")}))
    [m] = [m for m in get(api, f"/api/users/{uid('leo')}/matches") if m["id"] == match_id]
    assert {p["kind"]: p["status"] for p in m["payments"]} == {"first_month": "held", "deposit": "held"}


@case("POST", "/api/matches/{match_id}/pay", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = match_of("maya", status="landlord_approved")
    refused(api.post(f"/api/matches/{match_id}/pay", json={"user_id": uid("leo")}))


def _paid(api) -> int:
    match_id = _signed(api)
    ok(api.post(f"/api/matches/{match_id}/pay", json={"user_id": uid("leo")}))
    return match_id


@case("POST", "/api/matches/{match_id}/move-in", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _paid(api)
    ok(api.post("/api/admin/clock/jump", json={"match_id": match_id, "to": "move_in"}))
    ok(api.post(f"/api/matches/{match_id}/move-in", json={"user_id": uid("leo")}))
    assert _status(match_id, "leo")["status"] == "moved_in"


@case("POST", "/api/matches/{match_id}/move-in", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _signed(api)
    refused(api.post(f"/api/matches/{match_id}/move-in", json={"user_id": uid("leo")}))


def _moved_in(api) -> int:
    match_id = _paid(api)
    ok(api.post("/api/admin/clock/jump", json={"match_id": match_id, "to": "move_in"}))
    ok(api.post(f"/api/matches/{match_id}/move-in", json={"user_id": uid("leo")}))
    return match_id


@case("POST", "/api/matches/{match_id}/room-checked", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _moved_in(api)
    ok(api.post("/api/admin/clock/jump", json={"match_id": match_id, "to": "move_out"}))
    ok(api.post(f"/api/matches/{match_id}/room-checked", json={"user_id": uid("maya")}))
    assert _status(match_id, "maya")["status"] == "completed"


@case("POST", "/api/matches/{match_id}/room-checked", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _paid(api)
    refused(api.post(f"/api/matches/{match_id}/room-checked", json={"user_id": uid("maya")}))


@case("POST", "/api/matches/{match_id}/outcome", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    match_id = _moved_in(api)
    ok(api.post(f"/api/matches/{match_id}/outcome", json={"user_id": uid("leo"), "worked_out": True}))
    assert _status(match_id, "leo")["outcome_answered"] is True


@case("POST", "/api/matches/{match_id}/outcome", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    refused(api.post(f"/api/matches/{match_of('leo')}/outcome", json={"user_id": uid("leo"), "worked_out": True}))


@case("POST", "/api/matches/{match_id}/withdraw", "happy")
def _(api, preset):
    preset("AFTER_MATCH")
    match_id = match_of("leo")
    ok(api.post(f"/api/matches/{match_id}/withdraw", json={"user_id": uid("leo")}))
    assert _status(match_id, "leo")["status"] == "cancelled"


@case("POST", "/api/matches/{match_id}/withdraw", "refusal")
def _(api, preset):
    preset("AFTER_MATCH")
    refused(api.post(f"/api/matches/{match_of('leo')}/withdraw", json={"user_id": uid("northline")}))


# --- Landlord ---------------------------------------------------------------------------------


@case("GET", "/api/landlords/{user_id}/account", "happy")
def _(api, preset):
    preset("F6_UNVERIFIED_LANDLORD")
    body = get(api, f"/api/landlords/{uid('quick_keys')}/account")
    assert body["company"] == "Quick Keys Management" and body["verified"] is False and body["next_step"]
    assert body["reason"] == ("The document names Quick Keys Holdings LLC, but city records list Larkmoor Realty "
                              "Trust LLC as the owner of parcel RP-02134-022.")  # F6 says why (S2)
    assert body["document"]["status"] == "fail" and body["trust"]["steps"][0]["status"] == "fail"
    northline = get(api, f"/api/landlords/{uid('northline')}/account")
    assert northline["verified"] is True and northline["badge"] == "Ownership verified · deed + city record (simulated)"
    assert northline["document"]["record_owner"] == "Northline Properties LLC"
    assert "stored_path" not in northline["document"]


@case("GET", "/api/landlords/{user_id}/account", "refusal")
def _(api, preset):
    preset("F6_UNVERIFIED_LANDLORD")
    error(api.get(f"/api/landlords/{uid('chris')}/account"), 404)


SAMPLES = Path(__file__).resolve().parents[2] / "client" / "public" / "samples"
NOT_A_DOCUMENT = bytes([0x4D, 0x5A, 0x90, 0x00]) + b" not a document"  # an executable's first bytes


def _ownership(api, user_id: int, attempt: dict, *, content: bytes | None = None, name: str | None = None):
    sample = SAMPLES / attempt["file_name"]
    files = {"file": (name or attempt["file_name"], content if content is not None else sample.read_bytes(),
                      "image/svg+xml")}
    form = {k: attempt[k] for k in ("kind", "owner_name", "parcel_id")}
    return api.post(f"/api/landlords/{user_id}/ownership", data=form, files=files)


@case("POST", "/api/landlords/{user_id}/ownership", "happy")
def _(api, preset):
    """F12: the sample deed fails on the owner name, the sample management agreement passes, the
    badge turns green and the blocked listing moves to Beacon Row's queue (R-TRUST-04)."""
    preset("F12_LANDLORD_OWNERSHIP")
    beacon = uid("beacon_row")
    attempts = get(api, "/api/demo-values")["ownership"]["beacon_row"]
    failed = refused(_ownership(api, beacon, attempts[0]), "but city records list Elmwood Court Holdings LLC")
    assert failed["data"]["check"] == "fail" and failed["data"]["simulated"] is True
    assert get(api, f"/api/listings/{listing_of('hana')}")["status"] == "blocked"
    body = ok(_ownership(api, beacon, attempts[1]))
    assert body["data"]["check"] == "pass" and body["data"]["moved_listings"] == 1
    account = get(api, f"/api/landlords/{beacon}/account")
    assert account["verified"] is True and account["document"]["file_name"] == "management_agreement_SAMPLE.svg"
    [item] = get(api, f"/api/landlords/{beacon}/queue")
    assert item["kind"] == "listing" and item["tenant_confirmation"] == "Approving confirms Hana is your current tenant."
    assert item["listing"]["lease_on_file"] is True
    assert [s["key"] for s in item["listing"]["trust"]["steps"]] == ["owner", "tenant", "student"]


@case("POST", "/api/landlords/{user_id}/ownership", "refusal")
def _(api, preset):
    """A file that isn't a PDF or image is refused with the next step; nothing is recorded. Only a
    landlord can submit (another role is a 404)."""
    preset("F12_LANDLORD_OWNERSHIP")
    attempt = get(api, "/api/demo-values")["ownership"]["beacon_row"][1]
    body = refused(_ownership(api, uid("beacon_row"), attempt, content=NOT_A_DOCUMENT, name="deed.svg"))
    assert body["next_step"] == "Upload a PDF or image (max 5 MB)."
    assert get(api, f"/api/landlords/{uid('beacon_row')}/account")["document"] is None
    form = {k: attempt[k] for k in ("kind", "owner_name", "parcel_id")}
    error(api.post(f"/api/landlords/{uid('hana')}/ownership", data=form), 404)


def _ownership_review(api) -> int:
    """F12 with a parcel the records don't hold: a pending check opens an ownership review."""
    beacon = uid("beacon_row")
    attempt = {**get(api, "/api/demo-values")["ownership"]["beacon_row"][0], "parcel_id": "RP-99999-001"}
    body = refused(_ownership(api, beacon, attempt), "We couldn't find parcel RP-99999-001 in city records.")
    assert body["data"]["check"] == "pending"
    [item] = [i for i in get(api, "/api/admin/staff-queue") if i["kind"] == "ownership_review"]
    assert item["open"] and item["decided_by"] == "approve_reject" and item["kind_label"] == "Ownership review"
    return item["id"]


@case("POST", "/api/staff-items/{item_id}/approve-ownership", "happy")
def _(api, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    item = _ownership_review(api)
    body = ok(api.post(f"/api/staff-items/{item}/approve-ownership", json={"actor_id": uid("staff")}))
    assert body["data"]["moved_listings"] == 1
    assert get(api, f"/api/landlords/{uid('beacon_row')}/account")["verified"] is True
    assert get(api, f"/api/listings/{listing_of('hana')}")["status"] == "pending_landlord"


@case("POST", "/api/staff-items/{item_id}/approve-ownership", "refusal")
def _(api, preset):
    """A flagged listing is not an ownership review: Approve is refused, naming the right buttons."""
    preset("F4_SCAM_LISTING")
    [item] = get(api, "/api/admin/staff-queue")
    body = refused(api.post(f"/api/staff-items/{item['id']}/approve-ownership", json={}))
    assert body["next_step"] == "Use Clear or Confirm fraud."


@case("POST", "/api/staff-items/{item_id}/reject-ownership", "happy")
def _(api, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    item = _ownership_review(api)
    ok(api.post(f"/api/staff-items/{item}/reject-ownership", json={}))
    account = get(api, f"/api/landlords/{uid('beacon_row')}/account")
    assert account["verified"] is False and account["document"]["status"] == "fail" and account["next_step"]


@case("POST", "/api/staff-items/{item_id}/reject-ownership", "refusal")
def _(api, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    refused(api.post(f"/api/staff-items/{MISSING}/reject-ownership", json={}))


@case("GET", "/api/landlords/{user_id}/queue", "happy")
def _(api, preset):
    """L1: the four opener listings wait in Northline's queue."""
    preset("LIVE")
    queue = get(api, f"/api/landlords/{uid('northline')}/queue")
    assert [i["kind"] for i in queue] == ["listing"] * 4
    assert {i["sublessor_name"] for i in queue} == {"Ava", "Ben", "Carmen", "Dev"}


@case("GET", "/api/landlords/{user_id}/queue", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.get(f"/api/landlords/{MISSING}/queue"), 404)


@case("GET", "/api/landlords/{user_id}/units", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    units = get(api, f"/api/landlords/{uid('northline')}/units")
    maya = next(u for u in units if u["sublessor_name"] == "Maya")
    assert maya["status"] == "on_hold" and maya["deal"].startswith("Leo")


@case("GET", "/api/landlords/{user_id}/units", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    error(api.get(f"/api/landlords/{uid('maya')}/units"), 404)


@case("POST", "/api/landlord-approvals/{approval_id}/listing", "happy")
def _(api, preset):
    """L1: approve an opener (it goes live); reject another with a reason."""
    preset("LIVE")
    northline = uid("northline")
    first, second, *_ = get(api, f"/api/landlords/{northline}/queue")
    ok(api.post(f"/api/landlord-approvals/{first['approval_id']}/listing",
                json={"landlord_user_id": northline, "approve": True}))
    assert get(api, f"/api/listings/{first['listing']['id']}")["status"] == "live"
    ok(api.post(f"/api/landlord-approvals/{second['approval_id']}/listing",
                json={"landlord_user_id": northline, "approve": False, "reason": cast.OPENER_REJECT_REASON}))
    assert get(api, f"/api/listings/{second['listing']['id']}")["status"] == "rejected"


@case("POST", "/api/landlord-approvals/{approval_id}/listing", "refusal")
def _(api, preset):
    preset("LIVE")
    first = get(api, f"/api/landlords/{uid('northline')}/queue")[0]
    refused(api.post(f"/api/landlord-approvals/{first['approval_id']}/listing",
                     json={"landlord_user_id": uid("harbor_gate"), "approve": True}))


@case("POST", "/api/landlord-approvals/{approval_id}/subletter", "happy")
def _(api, preset):
    """L12 / F3 setup: Northline approves Leo for Maya's room; the room goes on hold."""
    preset("F3_LANDLORD_TIMEOUT")
    northline = uid("northline")
    [item] = get(api, f"/api/landlords/{northline}/queue")
    assert item["kind"] == "subletter" and item["subletter_name"] == "Leo"
    assert "budget" not in item and "email" not in item  # R-PRIV-01
    ok(api.post(f"/api/landlord-approvals/{item['approval_id']}/subletter",
                json={"landlord_user_id": northline, "approve": True}))
    assert get(api, f"/api/listings/{item['listing']['id']}")["status"] == "on_hold"


@case("POST", "/api/landlord-approvals/{approval_id}/subletter", "refusal")
def _(api, preset):
    """F8: Northline's approval of Leo for Noor's room is refused (one active sublet)."""
    preset("F8_DOUBLE_BOOKING")
    northline = uid("northline")
    item = next(i for i in get(api, f"/api/landlords/{northline}/queue") if i["kind"] == "subletter")
    refused(api.post(f"/api/landlord-approvals/{item['approval_id']}/subletter",
                     json={"landlord_user_id": northline, "approve": True}),
            "This subletter already has an active sublet")


# --- Admin ------------------------------------------------------------------------------------


@case("POST", "/api/admin/scenario", "happy")
def _(api, preset):
    preset("LIVE")
    body = ok(api.post("/api/admin/scenario", json={"name": "F9_ONE_SIDED"}))
    assert body["data"]["scenario"] == "F9_ONE_SIDED"
    assert get(api, "/api/health")["top"]["scenario"] == "F9_ONE_SIDED"


@case("POST", "/api/admin/scenario", "refusal")
def _(api, preset):
    preset("LIVE")
    refused(api.post("/api/admin/scenario", json={"name": "NOPE"}), "Unknown scenario")
    assert get(api, "/api/health")["top"]["scenario"] == "LIVE"


@case("GET", "/api/admin/audience", "happy")
def _(api, preset):
    preset("LIVE_BACKUP")
    body = get(api, "/api/admin/audience")
    assert body["name"] == "Quinn" and body["n_swipes"] == 8 and body["ready"] is True
    preset("LIVE")
    assert api.get("/api/admin/audience").json() is None


@case("GET", "/api/admin/audience", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/audience")


@case("POST", "/api/admin/contrast-pair", "happy")
def _(api, preset):
    """L7: the pick moves the sublessor and landlord windows to A's people."""
    preset("LIVE_BACKUP")
    quinn = get(api, "/api/admin/audience")["user_id"]
    before = get(api, "/api/personas/sublessor")["marker"]
    body = ok(api.post("/api/admin/contrast-pair", json={"subletter_id": quinn}))
    assert body["message"].startswith("A: ")
    a_sublessor = get(api, "/api/contrast-people")["a_sublessor_id"]
    after = get(api, "/api/personas/sublessor")
    assert after["marker"] != before and after["default"] == f"user:{a_sublessor}"


@case("POST", "/api/admin/contrast-pair", "refusal")
def _(api, preset):
    preset("LIVE")
    refused(api.post("/api/admin/contrast-pair", json={"subletter_id": MISSING}))


@case("GET", "/api/admin/contrast", "happy")
def _(api, preset):
    preset("LIVE_BACKUP")
    body = get(api, "/api/admin/contrast")
    assert body["summary"].startswith("A: ") and " · B: " in body["summary"]
    assert body["gap_points"] >= round(100 * config.CONTRAST_MIN_GAP) or body["warning"]


@case("GET", "/api/admin/contrast", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/contrast")


@case("GET", "/api/admin/ranking", "happy")
def _(api, preset):
    """L6: the same rooms ranked at 0 swipes and now."""
    preset("LIVE_BACKUP")
    quinn = get(api, "/api/admin/audience")["user_id"]
    body = get(api, "/api/admin/ranking", user_id=quinn)
    assert len(body["before"]) == len(body["now"]) == 5 and body["left_out"] >= 0
    assert [r["rank"] for r in body["now"]] == [1, 2, 3, 4, 5]


@case("GET", "/api/admin/ranking", "refusal")
def _(api, preset):
    preset("LIVE_BACKUP")
    error(api.get("/api/admin/ranking", params={"user_id": uid("northline")}), 404)
    error(api.get("/api/admin/ranking"), 422)


@case("GET", "/api/admin/clock-deals", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    [deal] = get(api, "/api/admin/clock-deals")
    assert deal["moved_in"] is False and "Leo" in deal["label"]


@case("GET", "/api/admin/clock-deals", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/clock-deals")


@case("POST", "/api/admin/clock/advance", "happy")
def _(api, preset):
    """F3: +72 h -> reminder at 48 h, then cancelled at 72 h."""
    preset("F3_LANDLORD_TIMEOUT")
    before = get(api, "/api/health")["top"]["now"]
    body = ok(api.post("/api/admin/clock/advance", json={"hours": 72}))
    assert body["data"]["expired"] >= 1
    assert get(api, "/api/health")["top"]["now"] > before
    assert _status(match_of("leo"), "leo")["status"] == "cancelled"


@case("POST", "/api/admin/clock/advance", "refusal")
def _(api, preset):
    preset("LIVE")
    refused(api.post("/api/admin/clock/advance", json={"hours": 0}), "only moves forward")


@case("POST", "/api/admin/clock/jump", "happy")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    [deal] = get(api, "/api/admin/clock-deals")
    ok(api.post("/api/admin/clock/jump", json={"match_id": deal["match_id"], "to": "move_in"}))
    assert get(api, "/api/health")["top"]["now"] == deal["move_in"]


@case("POST", "/api/admin/clock/jump", "refusal")
def _(api, preset):
    preset("F8_DOUBLE_BOOKING")
    [deal] = get(api, "/api/admin/clock-deals")
    body = refused(api.post("/api/admin/clock/jump", json={"match_id": deal["match_id"], "to": "move_out"}))
    assert [body["message"], body["next_step"]] == get(api, "/api/form-options")["move_out_before_move_in"]
    error(api.post("/api/admin/clock/jump", json={"match_id": deal["match_id"], "to": "tomorrow"}), 422)


@case("GET", "/api/admin/switches", "happy")
def _(api, preset):
    preset("LIVE")
    assert get(api, "/api/admin/switches") == {"requested_mode": "hybrid", "force_fail": False}


@case("GET", "/api/admin/switches", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/switches")


@case("POST", "/api/admin/model-mode", "happy")
def _(api, preset):
    """F11: switch to rules; the deck says so and still has cards."""
    preset("F11_MODEL_OFF")
    ok(api.post("/api/admin/model-mode", json={"mode": "rules"}))
    deck = get(api, f"/api/subletters/{uid('leo')}/deck")
    assert deck["mode_label"] == "Ranked by: rules (model unavailable)" and deck["cards"]
    assert get(api, "/api/health")["top"]["mode_label"] == "Ranked by: rules (model unavailable)"


@case("POST", "/api/admin/model-mode", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.post("/api/admin/model-mode", json={"mode": "turbo"}), 422)


@case("POST", "/api/admin/force-fail", "happy")
def _(api, preset):
    preset("MAIN")
    ok(api.post("/api/admin/force-fail", json={"on": True}))
    assert get(api, "/api/admin/switches")["force_fail"] is True
    user_id = ok(api.post("/api/signup", json={"role": "subletter", "display_name": "Leo",
                                               "email": cast.LEO.email}))["data"]["user_id"]
    refused(api.post(f"/api/users/{user_id}/verify", json={}))


@case("POST", "/api/admin/force-fail", "refusal")
def _(api, preset):
    preset("LIVE")
    error(api.post("/api/admin/force-fail", json={"on": "maybe"}), 422)


@case("GET", "/api/admin/add-listing", "happy")
def _(api, preset):
    preset("F10_NO_MATCHES")
    body = get(api, "/api/admin/add-listing")
    assert body["added"] is False and body["sublessor_name"] == "Elena"
    from seed import cast  # the button names the room's dates (S8)

    assert (body["start_date"], body["end_date"]) == (cast.ADD_LISTING_ROOM.start.isoformat(), cast.ADD_LISTING_ROOM.end.isoformat())
    ok(api.post("/api/admin/add-listing", json={}))
    assert get(api, "/api/admin/add-listing")["added"] is True


@case("GET", "/api/admin/add-listing", "refusal")
def _(api, preset):
    error(api.delete("/api/admin/add-listing"), 405)


@case("POST", "/api/admin/add-listing", "happy")
def _(api, preset):
    """F10: Add listing -> Taylor (on the waitlist) gets an alert."""
    preset("F10_NO_MATCHES")
    taylor = uid("taylor")
    ok(api.post(f"/api/subletters/{taylor}/waitlist"))
    body = ok(api.post("/api/admin/add-listing", json={}))
    assert body["data"]["alerts"] == 1
    assert any(n["kind"] == "waitlist_alert" for n in get(api, f"/api/users/{taylor}/notifications"))


@case("POST", "/api/admin/add-listing", "refusal")
def _(api, preset):
    preset("F10_NO_MATCHES")
    ok(api.post("/api/admin/add-listing", json={}))
    refused(api.post("/api/admin/add-listing", json={}))  # once per load


@case("GET", "/api/admin/staff-queue", "happy")
def _(api, preset):
    """F4: Riley's listing shows both flag reasons."""
    preset("F4_SCAM_LISTING")
    [item] = get(api, "/api/admin/staff-queue")
    assert item["kind"] == "listing_flag" and item["open"] is True and len(item["reasons"]) == 2


@case("GET", "/api/admin/staff-queue", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/staff-queue")


@case("POST", "/api/staff-items/{item_id}/clear", "happy")
def _(api, preset):
    preset("F4_SCAM_LISTING")
    [item] = get(api, "/api/admin/staff-queue")
    ok(api.post(f"/api/staff-items/{item['id']}/clear", json={"actor_id": uid("staff")}))
    assert get(api, "/api/admin/staff-queue")[0]["status"] == "cleared"


@case("POST", "/api/staff-items/{item_id}/clear", "refusal")
def _(api, preset):
    preset("F4_SCAM_LISTING")
    refused(api.post(f"/api/staff-items/{MISSING}/clear", json={}))


@case("POST", "/api/staff-items/{item_id}/confirm-fraud", "happy")
def _(api, preset):
    """F4: Confirm fraud removes Riley's listing."""
    preset("F4_SCAM_LISTING")
    [item] = get(api, "/api/admin/staff-queue")
    ok(api.post(f"/api/staff-items/{item['id']}/confirm-fraud", json={}))
    assert get(api, f"/api/listings/{listing_of('riley')}")["status"] == "removed"


@case("POST", "/api/staff-items/{item_id}/confirm-fraud", "refusal")
def _(api, preset):
    preset("F4_SCAM_LISTING")
    refused(api.post(f"/api/staff-items/{MISSING}/confirm-fraud", json={}))


@case("GET", "/api/admin/dashboard", "happy")
def _(api, preset):
    """L13: the dashboard counts the run (events after scenario_loaded)."""
    preset("LIVE")
    before = get(api, "/api/admin/dashboard")
    assert before["scenario"] == "LIVE" and before["run_events"] == 0
    first = get(api, f"/api/landlords/{uid('northline')}/queue")[0]
    ok(api.post(f"/api/landlord-approvals/{first['approval_id']}/listing",
                json={"landlord_user_id": uid("northline"), "approve": True}))
    after = get(api, "/api/admin/dashboard")
    live = next(r for r in after["funnel"] if r["label"] == "Listing live")
    assert after["run_events"] > 0 and live["run"] == 1 and live["total"] == live["setup"] + 1
    assert [r["label"] for r in after["market"]] == ["Invites sent to posters outside Roomr"]  # S3


@case("GET", "/api/admin/dashboard", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/dashboard")


@case("GET", "/api/admin/model-card", "happy")
def _(api, preset):
    import json

    body = get(api, "/api/admin/model-card")
    card = json.loads(config.MODEL_CARD.read_text(encoding="utf-8"))
    assert body["curve_line"] == queries.curve_line(card)  # S8 acceptance: the line, exactly
    assert body["data_source"] == "synthetic" and body["comparison"] and body["curve"]
    assert all(f["label"] for rows in body["top_factors"].values() for f in rows)


@case("GET", "/api/admin/model-card", "refusal")
def _(api, preset):
    from pathlib import Path

    original = config.MODEL_CARD
    config.MODEL_CARD = Path(original).with_name("missing_model_card.json")
    try:
        body = error(api.get("/api/admin/model-card"), 404)
    finally:
        config.MODEL_CARD = original
    assert "ml.train" in body["next_step"]


@case("GET", "/api/admin/data-notes", "happy")
def _(api, preset):
    preset("LIVE")
    body = get(api, "/api/admin/data-notes")
    assert body["pool_rooms"] == body["real_rooms"] + body["synthetic_rooms"] and body["real_rooms"] == 200


@case("GET", "/api/admin/data-notes", "refusal")
def _(api, preset):
    not_allowed(api, "/api/admin/data-notes")


# --- The tests --------------------------------------------------------------------------------


def _app_routes() -> set[tuple[str, str]]:
    from server import create_app

    paths = create_app().openapi()["paths"]
    return {(method.upper(), path) for path, ops in paths.items() for method in ops}


def test_S1_every_route_has_both_cases():
    """Acceptance: every route has a happy path and one refusal (and no case names a route the app
    doesn't have)."""
    assert set(CASES) == _app_routes()
    assert all(set(kinds) == {"happy", "refusal"} for kinds in CASES.values()), CASES


IDS = [f"{m} {p}" for m, p in CASES]


@pytest.mark.parametrize("route", list(CASES), ids=IDS)
def test_S1_route_happy(route, client, preset):
    CASES[route]["happy"](client, preset)


@pytest.mark.parametrize("route", list(CASES), ids=IDS)
def test_S1_route_refusal(route, client, preset):
    CASES[route]["refusal"](client, preset)
