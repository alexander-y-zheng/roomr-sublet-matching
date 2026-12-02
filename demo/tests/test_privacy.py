"""Privacy and fairness tests (R-FAIR-01, R-DATA-01, R-PRIV-01).

Step 1 checks the database schema. Step 2 adds the feature lists (RT-FAIR-01) and the columns
the snapshot loader lets in (R-FAIR-01, R-DATA-01).
"""

import pytest
from sqlmodel import SQLModel

from core import config, features, snapshot
from core import models  # noqa: F401  (registers every table)


def is_protected(name: str) -> bool:
    """True if a column or feature name refers to a protected trait (section 3).

    Names are compared word by word (split on "_"), so "pref_gender" matches "gender" but
    "message" does not match "age".
    """
    words = name.lower().split("_")
    for term in config.PROTECTED_TERMS:
        term_words = term.split("_")
        span = len(term_words)
        if any(words[i : i + span] == term_words for i in range(len(words) - span + 1)):
            return True
    return name.lower() in config.DROP_ON_LOAD


def _tables():
    return list(SQLModel.metadata.tables.values())


def test_protected_name_check_catches_traits_but_not_lookalikes():
    for name in (*config.DROP_ON_LOAD, "age", "user_gender", "religion", "national_origin",
                 "has_disability", "familial_status"):
        assert is_protected(name), name
    for name in ("message", "average", "page", "stage", "approver_kind", "pets_ok", "noise"):
        assert not is_protected(name), name


def test_RT_FAIR_01_no_protected_traits():
    """R-FAIR-01: no table, column or model feature refers to a protected trait, including the
    scraped pref_gender, roommate_gender and lgbtq_friendly columns (section 3). That request
    free text never changes a feature is checked in test_matching.py."""
    offenders = [t.name for t in _tables() if is_protected(t.name)]
    offenders += [f"{t.name}.{c.name}" for t in _tables() for c in t.columns if is_protected(c.name)]
    for name, feature_list in (("FEATURES_A", features.FEATURES_A), ("FEATURES_B", features.FEATURES_B),
                               ("MONOTONE", tuple(features.MONOTONE))):
        offenders += [f"{name}.{f}" for f in feature_list if is_protected(f)]
    assert offenders == []


def test_snapshot_loader_never_reads_protected_or_identifying_columns():
    """Section 3 and R-DATA-01: the loader's column list excludes both groups."""
    allowed = set(config.SNAPSHOT_COLUMNS)
    assert allowed.isdisjoint(config.DROP_ON_LOAD)
    assert allowed.isdisjoint(config.NEVER_SHOW_COLUMNS)
    assert not [c for c in allowed if is_protected(c)]


@pytest.mark.skipif(not snapshot.snapshot_available(), reason="frozen snapshot not present (not in git)")
def test_loaded_snapshot_has_no_protected_or_identifying_columns():
    columns = set(snapshot.load_usable().columns)
    assert columns.isdisjoint(config.DROP_ON_LOAD)
    assert columns.isdisjoint(config.NEVER_SHOW_COLUMNS)


def test_schema_has_no_column_for_scraped_identifiers():
    """R-DATA-01: street address, URL, title, original description and post ID have nowhere
    to land in the demo database."""
    columns = {c.name for t in _tables() for c in t.columns}
    assert columns.isdisjoint(config.NEVER_SHOW_COLUMNS)
