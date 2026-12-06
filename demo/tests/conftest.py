"""Shared fixtures. Every test runs against its own database file, never demo/demo.db."""

import pytest

from core import config
from core import db as db_module


@pytest.fixture(autouse=True)
def _isolated_db_path(tmp_path, monkeypatch):
    """Point the app at a throwaway file for every test, even ones that don't ask for `db`."""
    monkeypatch.setenv(config.DB_PATH_ENV, str(tmp_path / "demo_test.db"))
    monkeypatch.setenv(config.UPLOADS_DIR_ENV, str(tmp_path / "uploads"))  # never web/api/uploads (S2)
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


@pytest.fixture
def world(db, tmp_path, monkeypatch):
    """A hand-made world (tests/factories.py) in a fresh database: committed models, fixed
    comparables (no snapshot needed) and no training swipes, so CF learns only from the test."""
    import factories

    from core import pricing

    empty = tmp_path / "no_training_data"
    empty.mkdir()
    monkeypatch.setattr(config, "ML_DATA_DIR", empty)
    monkeypatch.setattr(pricing, "load_comparables", factories.fake_comparables)
    return factories.make_world()


@pytest.fixture
def pool(db, generated, monkeypatch):
    """The real generated pool loaded into a fresh database by the seed's own loader
    (seed/population.py, section 15.2), with the generated training swipes as CF history.
    Skips without the frozen snapshot."""
    from seed import population

    data_dir, _ = generated
    monkeypatch.setattr(config, "ML_DATA_DIR", data_dir)
    return population.load_population(data_dir=data_dir)


@pytest.fixture
def seeded(db, generated, monkeypatch):
    """A fresh database with the generated pool data in place, ready for a scenario load (AppTest
    view tests and the checklist). Skips without the frozen snapshot."""
    data_dir, _ = generated
    monkeypatch.setattr(config, "ML_DATA_DIR", data_dir)
    return data_dir


@pytest.fixture
def guard(monkeypatch):
    """The write guard (tests/windows.py): fails the test if a view writes outside services."""
    import windows

    yield from windows.guarded(monkeypatch)


@pytest.fixture(scope="session")
def trained(generated, tmp_path_factory):
    """One training run (section 12.3-12.5) on the `generated` data: (models folder, TrainResult).

    The learned-vs-hidden comparison is printed (pytest captures it); it never changes the files.
    """
    from ml import train

    data_dir, _ = generated
    models = tmp_path_factory.mktemp("models")
    return models, train.train(data_dir, models, compare=True)
