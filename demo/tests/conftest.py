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
