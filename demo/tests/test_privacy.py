"""Privacy and fairness tests (R-FAIR-01, R-DATA-01, R-PRIV-01).

Step 1 checks the database schema. Step 2 adds the feature-list half of RT-FAIR-01 once
core/features.py exists.
"""

from sqlmodel import SQLModel

from core import config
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
    """R-FAIR-01: no table or column stores a protected trait, including the scraped
    pref_gender, roommate_gender and lgbtq_friendly columns (section 3)."""
    offenders = [t.name for t in _tables() if is_protected(t.name)]
    offenders += [f"{t.name}.{c.name}" for t in _tables() for c in t.columns if is_protected(c.name)]
    assert offenders == []


def test_schema_has_no_column_for_scraped_identifiers():
    """R-DATA-01: street address, URL, title, original description and post ID have nowhere
    to land in the demo database."""
    columns = {c.name for t in _tables() for c in t.columns}
    assert columns.isdisjoint(config.NEVER_SHOW_COLUMNS)
