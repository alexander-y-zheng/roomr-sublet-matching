"""Privacy and fairness tests (R-FAIR-01, R-DATA-01, R-PRIV-01).

Step 1 checks the database schema. Step 2 adds the feature lists (RT-FAIR-01) and the columns
the snapshot loader lets in (R-FAIR-01, R-DATA-01). Step 5 adds what the cards carry
(RT-DATA-01, R-PRIV-01).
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


# --- Step 5: what the cards carry (R-DATA-01, R-PRIV-01) --------------------------------------

# Card keys that must never exist before a match (R-PRIV-01) or at all (R-DATA-01).
FORBIDDEN_CARD_KEYS = {"email", "last_name", "address", "lat", "lon", "zip", "source_listing_id", "pool_id",
                       "budget", "work_area", "free_text", *config.NEVER_SHOW_COLUMNS}


def _keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, (list, tuple)):
        return {k for v in value for k in _keys(v)}
    return set()


def _rendered_cards(pool) -> list[dict]:
    """Every kind of card the views receive: subletter decks (fresh profile and background users),
    likes-you lists, sublessor decks and the audience spotlight."""
    from core import matching, services
    from factories import ok

    audience = ok(services.create_audience_profile(
        "Quinn", config.AUDIENCE_DEFAULT_EMAIL, period_key="spring_2027", budget=1600,
        work_area="kendall_square", answers=dict(config.DEFAULT_SUBLETTER_ANSWERS))).data["user_id"]
    cards = []
    for uid in [audience, *sorted(pool["background"].values())[:10]]:
        cards += list(matching.subletter_deck(uid).cards) + matching.likes_you_subletter(uid)
    for lid in sorted(pool["listing_by_pool"].values())[:40]:
        cards += list(matching.sublessor_deck(lid).cards) + matching.likes_you_listing(lid)
        spot = matching.spotlight(lid)
        if spot and spot.card:
            cards.append(spot.card)
    assert len(cards) > 500
    return [c.to_dict() for c in cards]


@pytest.mark.skipif(not snapshot.snapshot_available(), reason="frozen snapshot not present (not in git)")
def test_RT_DATA_01_no_scraped_identifiers(pool):
    """R-DATA-01 and R-PRIV-01: rendered card data never includes a street address, URL, title,
    original description or post ID from the scrape (values checked against the frozen snapshot),
    nor a listing's coordinates, ZIP or source id, nor a person's email, budget or work area."""
    import json

    import pandas as pd
    from sqlmodel import select

    from core import commute, db
    from core.models import Listing, Request, User

    dicts = _rendered_cards(pool)
    text = json.dumps(dicts, default=str)
    assert not _keys(dicts) & FORBIDDEN_CARD_KEYS, _keys(dicts) & FORBIDDEN_CARD_KEYS

    with db.session_scope() as s:
        listings = list(s.exec(select(Listing).where(Listing.pool_id.is_not(None))))
        people = list(s.exec(select(User)))
        requests = list(s.exec(select(Request)))
    source_ids = {l.source_listing_id for l in listings if l.source_listing_id}
    raw = pd.read_csv(config.LISTINGS_SNAPSHOT, dtype=str, keep_default_na=False,
                      usecols=["listing_id", *config.NEVER_SHOW_COLUMNS])
    raw = raw[raw["listing_id"].isin(source_ids)]
    assert len(raw) == len(source_ids)  # every pool room's scraped row was checked
    leaks = [sid for sid in source_ids if sid in text]
    # Station names come from the public MBTA reference (the description names the nearest stop);
    # one scraped street is also a station name ("Fenwood Road"), which is not an address leak.
    stations = {st.name for st in commute.stations()}
    for column in config.NEVER_SHOW_COLUMNS:
        # Short strings ("Room", a bare number) could match template text by chance; anything this
        # long is specific to the post.
        leaks += [f"{column}: {v[:40]}" for v in raw[column]
                  if len(v.strip()) >= 12 and v.strip() not in stations and v.strip() in text]
    assert leaks == []

    assert not [u.email for u in people if u.email and u.email in text]  # R-PRIV-01: no email on any card
    assert not [l.id for l in listings if f"{l.lat:.4f}" in text]  # no coordinates
    names = {wa.name for wa in commute.work_areas().values()}
    subletter_cards = json.dumps([d for d in dicts if "user_id" in d], default=str)
    assert not [n for n in names if n in subletter_cards]  # no work area on a subletter card
    assert not [r.budget for r in requests if f"${r.budget:,}" in subletter_cards]  # no budget either
