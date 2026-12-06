"""S1 acceptance (web/CLAUDE.md section 11): loading every preset through the API works twice in a
row, with the same suggested personas and the same state each time (root section 15.4: loads are
deterministic)."""

import pytest

from conftest import needs_pool
from core import config

pytestmark = needs_pool


def _state(client) -> dict:
    """What the windows would show right after a load: top bar, every window's Acting as menu, the
    dashboard and the staff queue (ids included: a load reuses them)."""
    top = client.get("/api/health").json()["top"]
    windows = {w: client.get(f"/api/personas/{w}").json() for w in ("subletter", "sublessor", "landlord", "admin")}
    for menu in windows.values():
        menu["marker"][0] = None  # the reset generation is new on every load
    top.pop("generation")
    return {"top": top, "windows": windows, "dashboard": client.get("/api/admin/dashboard").json(),
            "staff": client.get("/api/admin/staff-queue").json()}


@pytest.mark.parametrize("name", list(config.SCENARIOS))
def test_S1_every_preset_loads_twice_through_the_api(name, client):
    states = []
    for attempt in (1, 2):
        r = client.post("/api/admin/scenario", json={"name": name})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True, body
        assert body["data"]["scenario"] == name
        states.append(_state(client))
        assert states[-1]["top"]["scenario"] == name
    assert body["data"]["seconds"] < config.SCENARIO_LOAD_MAX_SECONDS  # the second load, warm
    assert states[0] == states[1]
    suggested = states[1]["top"]["suggestions"]
    for window in ("subletter", "sublessor", "landlord"):
        menu = states[1]["windows"][window]
        if suggested[window]:
            assert menu["default"] == suggested[window]
