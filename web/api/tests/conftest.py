"""API test fixtures. Every test runs against its own database file, never demo/demo.db
(the same isolation as demo/tests/conftest.py)."""

import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from core import config
from core import db as db_module


def pool_data_available() -> bool:
    """Scenario loads need the frozen snapshot and the generated pool, which are not in git."""
    from core import snapshot

    return snapshot.snapshot_available() and (Path(config.ML_DATA_DIR) / "listings.csv").is_file()


needs_pool = pytest.mark.skipif(not pool_data_available(),
                                reason="frozen snapshot or generated pool not present (not in git)")


@pytest.fixture(autouse=True)
def _isolated_db_path(tmp_path, monkeypatch):
    monkeypatch.setenv(config.DB_PATH_ENV, str(tmp_path / "api_test.db"))
    monkeypatch.setenv(config.UPLOADS_DIR_ENV, str(tmp_path / "uploads"))  # never web/api/uploads (S2)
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


@pytest.fixture
def loose_client(dist) -> Iterator[TestClient]:
    """The app, with server errors answered as responses instead of raised into the test."""
    from server import create_app

    with TestClient(create_app(client_dist=dist), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="session")
def _preset_files(tmp_path_factory) -> Callable[[str], Path]:
    """A database file per preset, loaded once per test session through the services."""
    root = tmp_path_factory.mktemp("presets")
    built: dict[str, Path] = {}

    def build(name: str) -> Path:
        if name not in built:
            from core import services

            path = root / f"{name}.db"
            old = os.environ.get(config.DB_PATH_ENV)
            os.environ[config.DB_PATH_ENV] = str(path)
            db_module.dispose_engine()
            try:
                assert services.ensure_database().ok
                loaded = services.load_scenario(name)
                assert loaded.ok, loaded.message
            finally:
                db_module.dispose_engine()  # closes the file (checkpoints the WAL) before copying
                if old is None:
                    os.environ.pop(config.DB_PATH_ENV, None)
                else:
                    os.environ[config.DB_PATH_ENV] = old
            built[name] = path
        return built[name]

    return build


@pytest.fixture
def preset(_preset_files) -> Callable[[str], None]:
    """`preset("MAIN")`: this test's database becomes a fresh copy of that preset, as loaded."""

    def load(name: str) -> None:
        source = _preset_files(name)
        db_module.dispose_engine()
        target = db_module.db_path()
        for suffix in ("", "-wal", "-shm"):
            Path(str(target) + suffix).unlink(missing_ok=True)
        shutil.copyfile(source, target)
        db_module.dispose_engine()

    return load


class WriteGuard:
    """Records every INSERT, UPDATE, DELETE or REPLACE the engine runs while active (section 4.1:
    GET handlers never write; the same idea as demo/tests/windows.py)."""

    def __init__(self) -> None:
        self.writes: list[str] = []

    def _record(self, _conn, _cursor, statement, *_args) -> None:
        if statement.lstrip().split(" ", 1)[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            self.writes.append(statement)

    def __enter__(self) -> "WriteGuard":
        self.engine = db_module.get_engine()
        event.listen(self.engine, "before_cursor_execute", self._record)
        return self

    def __exit__(self, *_exc) -> None:
        event.remove(self.engine, "before_cursor_execute", self._record)
