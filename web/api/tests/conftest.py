"""API test fixtures. Every test runs against its own database file, never demo/demo.db
(the same isolation as demo/tests/conftest.py)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import config
from core import db as db_module


@pytest.fixture(autouse=True)
def _isolated_db_path(tmp_path, monkeypatch):
    monkeypatch.setenv(config.DB_PATH_ENV, str(tmp_path / "api_test.db"))
    db_module.dispose_engine()
    yield
    db_module.dispose_engine()


@pytest.fixture
def dist(tmp_path) -> Path:
    """A stand-in for the built client (web/client/dist)."""
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Roomr</title><div id=root></div>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log('roomr')", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside dist", encoding="utf-8")
    return root


@pytest.fixture
def client(dist) -> Iterator[TestClient]:
    """The app with its startup run (database created, models preloaded)."""
    from server import create_app

    with TestClient(create_app(client_dist=dist)) as c:
        yield c


def pool_data_available() -> bool:
    """Scenario loads need the frozen snapshot and the generated pool, which are not in git."""
    from core import snapshot

    return snapshot.snapshot_available() and (Path(config.ML_DATA_DIR) / "listings.csv").is_file()
