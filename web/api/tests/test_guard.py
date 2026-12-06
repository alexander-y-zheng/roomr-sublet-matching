"""S1 (web/CLAUDE.md section 4.1): GET handlers never write, and routes only read through queries
(or matching's pure deck reads) and write through exactly one service per POST (root section 19).

The run-time guard calls every GET route with real ids and records any INSERT, UPDATE, DELETE or
REPLACE (the same idea as demo/tests/windows.py). The static check reads the route modules."""

import ast
import json
import re
from pathlib import Path

import pytest

from conftest import WriteGuard, needs_pool
from core import queries

API_DIR = Path(__file__).resolve().parent.parent
ROUTE_FILES = sorted((API_DIR / "routes").glob("*.py")) + [API_DIR / "live.py", API_DIR / "server.py"]
# R-DATA-01: scraped identifiers never leave the server (the database doesn't hold them either).
SCRAPED_KEYS = {"address_street", "url", "title", "craigslist_post_id", "source_listing_id", "pool_id"}


def _get_paths() -> list[str]:
    from server import create_app

    return [p for p, ops in create_app().openapi()["paths"].items() if "get" in ops and p != "/api/stream"]


def _ids(name: str) -> dict[str, object]:
    """Path and query values for every GET route in a loaded preset."""
    top = queries.top_bar()
    if name == "AFTER_MATCH":
        subletter = queries.user_by_persona("leo")
        sublessor = queries.user_by_persona("maya")
    else:  # LIVE_BACKUP: the audience profile and the contrast pair's A
        subletter = top.audience_user_id
        sublessor = queries.contrast_people().a_sublessor_id
    listing = queries.listings_of(sublessor)[0].id
    matches = queries.matches_for(subletter)
    return {"window": "sublessor", "user_id": subletter, "listing_id": listing,
            "match_id": matches[0].id if matches else None, "sublessor": sublessor,
            "landlord": queries.user_by_persona("northline")}


def _url(path: str, ids: dict[str, object]) -> str | None:
    if "{match_id}" in path and ids["match_id"] is None:
        return None
    user = ids["user_id"]
    if path.startswith("/api/sublessors/"):
        user = ids["sublessor"]
    elif path.startswith("/api/landlords/{user_id}"):
        user = ids["landlord"]
    url = path.format(window=ids["window"], user_id=user, listing_id=ids["listing_id"], match_id=ids["match_id"])
    query = {"/api/matches/{match_id}/messages": f"viewer_id={ids['user_id']}",
             "/api/admin/ranking": f"user_id={ids['user_id']}",
             "/api/price-suggestion": "room_type=private_room&neighborhood=Mission%20Hill&zip=02120"}.get(path)
    return f"{url}?{query}" if query else url


# The Photo credits page must link each photo's license and source page (CC BY / BY-SA
# attribution, R-IMG-01). Those links are not scraped data: they may be exactly the reviewed
# manifest's own links and nothing else (S11; the scan below still covers every other GET).
CREDIT_PATHS = {"/api/photo-credits"}


def _credit_links(body: object) -> set[str]:
    """Every string in the response that contains a link (a whole field value)."""
    if isinstance(body, dict):
        return {link for v in body.values() for link in _credit_links(v)}
    if isinstance(body, list):
        return {link for v in body for link in _credit_links(v)}
    return {body} if isinstance(body, str) and re.search(r"https?://", body) else set()


def _manifest_links() -> set[str]:
    import photos

    return {link for p in photos.photo_set().all for link in (p.license_url, p.source_url)}


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


@needs_pool
@pytest.mark.parametrize("name", ["AFTER_MATCH", "LIVE_BACKUP"])
def test_S1_get_routes_never_write(name, client, preset):
    """Every GET route, with real ids, runs no INSERT/UPDATE/DELETE; 404s don't write either. The
    responses carry no scraped identifier or link (R-DATA-01)."""
    preset(name)
    ids = _ids(name)
    called = 0
    with WriteGuard() as guard:
        for path in _get_paths():
            url = _url(path, ids)
            if url is None:
                continue
            r = client.get(url)
            assert r.status_code == 200, (url, r.text)
            called += 1
            body = r.json()
            if path in CREDIT_PATHS:  # attribution links: only the reviewed manifest's own
                assert _credit_links(body) <= _manifest_links(), url
                assert not (_keys(body) & (SCRAPED_KEYS - {"title"})), url  # a photo's title, not a post's
                continue
            assert not (_keys(body) & SCRAPED_KEYS), url
            assert not re.search(r"https?://", json.dumps(body)), url
        assert client.get("/api/users/999999").status_code == 404
        assert client.get("/api/listings/999999/deck").status_code == 404
    assert guard.writes == []
    assert called >= len(_get_paths()) - 1


def _handlers() -> list[tuple[Path, str, str, ast.FunctionDef]]:
    out = []
    for path in sorted((API_DIR / "routes").glob("*.py")) + [API_DIR / "live.py"]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for deco in node.decorator_list:
                if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute) and deco.func.attr in ("get", "post"):
                    out.append((path, deco.func.attr, node.name, node))
    return out


def _service_calls(node: ast.AST) -> list[str]:
    return [n.func.attr for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "services"]


def test_S1_each_post_calls_exactly_one_service_and_gets_call_none():
    handlers = _handlers()
    assert sum(1 for h in handlers if h[1] == "post") >= 30
    for path, method, name, node in handlers:
        calls = _service_calls(node)
        if method == "post":
            assert len(calls) == 1, f"{path.name}:{name} calls {calls}"
        else:
            allowed = {"OLD_SCHEMA", "MOVE_OUT_BEFORE_MOVE_IN"}  # constants, not calls
            assert not set(calls) - allowed, f"{path.name}:{name} calls {calls}"


def test_S1_routes_never_touch_the_database_directly():
    """No session, SQL or setting writes in the API: reads go through queries (or matching's deck
    reads), writes through services."""
    banned = re.compile(r"session_scope|sqlmodel|sqlalchemy|\.commit\(|\.add\(|set_setting|log_event|"
                        r"\bfrom core\.models import .*\b(User|Listing|Match|Event)\b")
    for path in ROUTE_FILES:
        text = path.read_text(encoding="utf-8")
        found = [line for line in text.splitlines() if banned.search(line)]
        if path.name == "server.py":  # startup's model preload opens one read session for the CF counts
            found = [line for line in found if line.strip() != "with db.session_scope() as s:"]
        assert not found, f"{path.name}: {found}"
