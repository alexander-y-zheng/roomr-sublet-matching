"""S10 review round 2: while no scenario is recorded (a load is running; it records the scenario
last), `/api/personas` offers the role windows no default. A personas read made mid-load used to
fall back to the first existing person, and a window kept acting as them for a moment after the
load (the checklist caught a like sent as an opener's sublessor). Demo Control keeps its staff
persona, so a load can always be started."""

from sqlmodel import delete

from conftest import needs_pool
from core import db
from core.models import Setting, SettingKey

pytestmark = needs_pool


def _forget_scenario() -> None:
    """The state a load is in before it records its scenario."""
    with db.session_scope(write=True) as s:
        s.exec(delete(Setting).where(Setting.key == SettingKey.SCENARIO))


def test_S10_role_windows_get_no_default_persona_while_a_load_runs(client, preset):
    preset("LIVE")
    before = {w: client.get(f"/api/personas/{w}").json() for w in ("subletter", "sublessor", "landlord", "admin")}
    assert before["landlord"]["default"] == before["landlord"]["suggested"] is not None
    _forget_scenario()
    assert client.get("/api/health").json()["top"]["scenario"] is None
    for window in ("subletter", "sublessor", "landlord"):
        body = client.get(f"/api/personas/{window}").json()
        assert body["options"], window  # the menu still lists people
        assert body["default"] is None, window  # but the window is sent to no one
    staff = client.get("/api/personas/admin").json()
    assert staff["default"] == before["admin"]["default"] is not None  # Demo Control can still load
