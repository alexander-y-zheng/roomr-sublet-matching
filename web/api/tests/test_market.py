"""S3 acceptance (web/CLAUDE.md section 11): no identifier field appears in any market response.

Around Boston shows real scraped rooms, so it is where a scraped identifier could leak: the
responses are scanned for the R-DATA-01 column names (and coordinates, ZIP, scraped ids) as keys,
for `http`, and for the snapshot's own values of those columns (R-AGG-01, R-DATA-01)."""

import json

import pandas as pd

from conftest import needs_pool
from core import commute, config, queries

pytestmark = needs_pool

IDENTIFIER_KEYS = {*config.NEVER_SHOW_COLUMNS, "listing_id", "listing_ids", "source_listing_id", "pool_id",
                   "lat", "lon", "zip", "address", "source_hosts", "possible_duplicate_of"}


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def _snapshot_values() -> list[str]:
    """The snapshot's identifying values that are specific to a post (12+ characters), and every
    scraped post ID (the part after "source:")."""
    raw = pd.read_csv(config.LISTINGS_SNAPSHOT, dtype=str, keep_default_na=False,
                      usecols=["listing_id", *config.NEVER_SHOW_COLUMNS])
    stations = {s.name for s in commute.stations()}  # public MBTA names (one equals a street name)
    values = [v.strip() for c in config.NEVER_SHOW_COLUMNS for v in raw[c]
              if len(v.strip()) >= 12 and v.strip() not in stations]
    return values + [i.split(":", 1)[1] for i in raw["listing_id"] if ":" in i]


def test_S3_no_identifier_in_any_market_response(client, preset):
    preset("LIVE_BACKUP")
    quinn = queries.top_bar().audience_user_id
    bodies = {"coverage": client.get("/api/market/coverage").json(),
              "around": client.get(f"/api/subletters/{quinn}/around-boston").json()}
    preset("F10_NO_MATCHES")
    bodies["taylor"] = client.get(f"/api/subletters/{queries.user_by_persona('taylor')}/around-boston").json()
    assert bodies["around"]["count"] >= 5
    text = json.dumps(bodies)
    assert not _keys(bodies) & IDENTIFIER_KEYS
    assert "http" not in text.lower()
    leaks = [v[:40] for v in _snapshot_values() if v in text]
    assert leaks == []


def test_S3_around_boston_never_enters_a_deck_or_match(client, preset):
    """R-AGG-01: an Around Boston room is never a card in the swipe deck, and its key is not a
    Roomr listing id the swipe or match routes accept."""
    preset("LIVE_BACKUP")
    quinn = queries.top_bar().audience_user_id
    around = client.get(f"/api/subletters/{quinn}/around-boston").json()["entries"]
    deck = client.get(f"/api/subletters/{quinn}/deck").json()["cards"]
    keys = {e["card"]["key"] for e in around}
    assert not keys & {str(c["listing_id"]) for c in deck}
    swipe = client.post(f"/api/subletters/{quinn}/swipes", json={"listing_id": around[0]["card"]["key"], "liked": True})
    assert swipe.status_code == 422  # not a listing id at all
