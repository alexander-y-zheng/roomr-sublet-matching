"""Shared fixtures. Every test runs against its own database file, never demo/demo.db."""

import pytest

from core import config
from core import db as db_module


@pytest.fixture(autouse=True)
def _isolated_db_path(tmp_path, monkeypatch):
    """Point the app at a throwaway file for every test, even ones that don't ask for `db`."""
    monkeypatch.setenv(config.DB_PATH_ENV, str(tmp_path / "demo_test.db"))
    db_module.dispose_engine()
    yield
    db_module.dispose_engine()


@pytest.fixture
def db():
    """A fresh, initialized demo database; yields the `core.db` module."""
    db_module.init_db()
    return db_module


@pytest.fixture(scope="session")
def generated(tmp_path_factory):
    """One generator run (section 12.2) into a temporary folder: (folder, report).

    Skips when the frozen snapshot is absent (it is not in git, section 6.1).
    """
    from core import snapshot

    if not snapshot.snapshot_available():
        pytest.skip("frozen snapshot not present (not in git)")
    from ml import generate_training_data as gen

    out = tmp_path_factory.mktemp("generated")
    report = gen.generate(out, out / "DATA_CARD.md")
    return out, report
