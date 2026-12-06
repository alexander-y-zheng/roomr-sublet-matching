"""S0: the health route returns the top bar (web/CLAUDE.md section 11, S0), and the server serves
the built client with an SPA fallback."""

import pytest
from sqlalchemy import event

from core import config, db
from conftest import pool_data_available


def test_S0_health_returns_top_bar_on_a_fresh_database(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    body = r.json()["top"]
    assert body["scenario"] is None  # nothing loaded yet: the client shows the "not loaded" line
    assert body["now"] == config.DEMO_START.isoformat()
    assert body["mode_label"].startswith("Ranked by: ")
    assert set(body["suggestions"]) == {"sublessor", "subletter", "landlord"}
    assert body["contrast"] is None


@pytest.mark.skipif(not pool_data_available(), reason="frozen snapshot or generated pool not present (not in git)")
def test_S0_health_shows_the_loaded_scenario(client):
    from core import services

    assert services.load_scenario("LIVE").ok
    body = client.get("/api/health").json()["top"]
    assert body["scenario"] == "LIVE"
    assert body["suggestions"]["subletter"] == "new_audience"
    assert body["mode_label"] == "Ranked by: hybrid model"
    assert body["generation"]


def test_S0_health_never_writes(client):
    """GET handlers never write (section 4.1): no INSERT, UPDATE or DELETE while it runs."""
    writes: list[str] = []

    def record(_conn, _cursor, statement, *_args):
        if statement.lstrip().split(" ", 1)[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", record)
    try:
        assert client.get("/api/health").status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert writes == []


def test_S0_serves_the_built_client_with_spa_fallback(client):
    for path in ("/", "/?role=admin", "/admin/anything"):
        r = client.get(path)
        assert r.status_code == 200
        assert "<div id=root>" in r.text
    assert client.get("/assets/app.js").text == "console.log('roomr')"


def test_S0_never_serves_files_outside_dist(client):
    for path in ("/..%2Fsecret.txt", "/%2e%2e/secret.txt", "/assets/..%2F..%2Fsecret.txt"):
        r = client.get(path)
        assert "outside dist" not in r.text


def test_S0_odd_paths_are_refused_before_resolving(client):
    """Backslashes, drive colons, UNC and `..` paths are a 404 without touching the filesystem."""
    for path in ("/%5C%5Chost%5Cshare%5Cx", "/C:/Windows/win.ini", "/assets%5C..%5Csecret.txt",
                 "/..%2Fsecret.txt", "/%2e%2e/secret.txt"):
        r = client.get(path)
        assert r.status_code == 404, path
        assert "outside dist" not in r.text


def test_S0_unknown_api_route_is_404_not_the_client(client):
    r = client.get("/api/nope")
    assert r.status_code == 404
    assert "<div id=root>" not in r.text


def test_S0_missing_build_says_how_to_build(tmp_path):
    from fastapi.testclient import TestClient

    from server import create_app

    with TestClient(create_app(client_dist=tmp_path / "missing")) as c:
        r = c.get("/?role=admin")
    assert r.status_code == 503
    assert "npm run build" in r.text


def test_S0_no_docs_pages_that_need_a_cdn(client):
    """FastAPI's /docs and /redoc load scripts and fonts from CDNs; the demo is offline (root
    section 3), so they are off. The schema stays for `npm run gen:types`."""
    for path in ("/docs", "/redoc", "/docs/oauth2-redirect"):
        r = client.get(path)
        assert "cdn.jsdelivr.net" not in r.text and "fonts.googleapis.com" not in r.text
        assert "swagger" not in r.text.lower() and "redoc" not in r.text.lower()
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    assert "/api/health" in schema.json()["paths"]


def test_S0_missing_asset_is_404_not_the_page(client):
    """An old build's chunk must fail clearly, not come back as index.html with a 200."""
    for path in ("/assets/index-old.js", "/favicon.ico", "/assets/missing.css"):
        r = client.get(path)
        assert r.status_code == 404
        assert "<div id=root>" not in r.text
