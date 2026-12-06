"""Market aggregation, "Around Boston" (web/CLAUDE.md section 3.3, R-AGG-01; S3).

RT_AGG_01: the external listings are the snapshot's active rooms outside the Roomr pool, merged,
price-checked, with no scraped identifier. RT_AGG_02: the fit uses only dates, price and commute.
RT_AGG_03: inviting a poster is logged once per (subletter, room). Plus the S3 acceptance checks:
the default LIVE audience sees at least 5 rooms elsewhere, and the coverage totals match the
snapshot.
"""

import dataclasses
import json
from datetime import date

import pandas as pd
import pytest

from core import aggregation, commute, config, db, events, pricing, queries, rules, services, snapshot
from core.events import EventKind

SPRING = config.CO_OP_PERIODS[0]
# R-DATA-01 field names and anything that could place or identify the real post.
FORBIDDEN_KEYS = {*config.NEVER_SHOW_COLUMNS, "listing_id", "listing_ids", "source_listing_id", "lat", "lon",
                  "zip", "address", "source_hosts"}


def _keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, (list, tuple)):
        return {k for v in value for k in _keys(v)}
    return set()


def _pool_ids(data_dir) -> set[str]:
    pool = pd.read_csv(data_dir / "listings.csv", dtype=str, keep_default_na=False)
    return {i for i in pool["source_listing_id"] if i}


def _ok(result: services.Result) -> services.Result:
    assert result.ok, (result.message, result.next_step)
    return result


def _audience(period=SPRING, budget=1300, work_area="kendall_square", answers=None, name="Quinn") -> int:
    made = _ok(services.create_audience_profile(
        name, config.AUDIENCE_DEFAULT_EMAIL, period_key=period.key, budget=budget, work_area=work_area,
        answers=dict(answers or config.DEFAULT_SUBLETTER_ANSWERS)))
    return made.data["user_id"]


def _entry(**changes) -> aggregation.ExternalListing:
    """A hand-made room in Allston (no snapshot needed)."""
    base = dict(
        key="ext-000000000001", listing_ids=("craigslist:x",), in_pool=False, lat=42.3529, lon=-71.1321,
        zip="02134", neighborhood="Allston", room_type="private_room", rent=1000, start_date=SPRING.start,
        end_date=SPRING.end, beds=3, baths=1.0, facts=("Furnished",), step_free=False, elevator=False,
        nearest_station="Harvard Ave", station_walk_min=5, seen_date=config.SNAPSHOT_DATE,
        sources=(config.AGG_CRAIGSLIST,), postings=1, price_reference=None, price_flag=None,
        generated_description="Private room in a 3-bedroom apartment in Allston. Furnished.",
    )
    base.update(changes)
    return aggregation.ExternalListing(**base)


def _request(**changes) -> aggregation.FitRequest:
    base = dict(start_date=SPRING.start, end_date=SPRING.end, budget=1300, work_area="kendall_square")
    base.update(changes)
    return aggregation.FitRequest(**base)


# --- RT-AGG-01 --------------------------------------------------------------------------------


def test_RT_AGG_01_external_listings(seeded):
    """R-AGG-01: active, priced snapshot rooms outside the Roomr pool; cross-posts and reposts
    merged into one entry listing every source; the R-FLAG-01 price check on each; generated
    descriptions; and no scraped identifier, link or coordinates on any card (R-DATA-01)."""
    from ml import generate_training_data as gen

    entries = aggregation.external_listings()
    usable = snapshot.load_usable().set_index("listing_id")
    pool = _pool_ids(seeded)
    assert len(entries) >= 100

    # Which rows: usable, active, a monthly price for what is offered, never a pool room.
    ids = [i for e in entries for i in e.listing_ids]
    assert len(ids) == len(set(ids))  # a row is in one entry only
    assert not set(ids) & pool and not any(e.in_pool for e in entries)
    for e in entries:
        for i in e.listing_ids:
            row = usable.loc[i]
            assert row["is_active"] == True and pd.notna(row["price_low"])  # noqa: E712
            assert row["price_basis"] in config.COMP_PRICE_BASIS[row["room_type"]]
    # Every active priced row outside the pool is somewhere: in Around Boston, or merged with a pool room.
    everything = {i for e in aggregation.all_entries() for i in e.listing_ids}
    assert everything == set(aggregation.active_priced(snapshot.load_usable())["listing_id"])

    # Cross-posts: a portal row on several portals is one entry naming each; reposts are one entry.
    on_many = [e for e in entries if len(e.sources) > 1]
    assert on_many, "the snapshot has portal listings on more than one portal"
    for e in on_many:
        hosts = {h for i in e.listing_ids for h in str(usable.loc[i, "source_hosts"]).split("|")}
        assert set(e.sources) <= hosts and len(aggregation.card(e).sources) == len(e.sources)
    reposts = [e for e in entries if len(e.listing_ids) > 1]
    assert reposts, "the snapshot has identical Craigslist reposts"
    keys = [aggregation._repost_key(usable.loc[i].to_dict() | {"listing_id": i}) for e in entries for i in e.listing_ids[:1]]
    assert len([k for k in keys if k is not None]) == len({k for k in keys if k is not None})

    # The price check, as the app runs it on any listing (a merged repost is never its own
    # comparable, root 13.1); the known scam-priced rooms are flagged.
    comps = pricing.load_comparables()
    for e in entries:
        ref = pricing.price_reference(e.room_type, e.neighborhood, e.zip, e.lat, e.lon,
                                      comps=comps[~comps["listing_id"].isin(e.listing_ids)])
        flag = rules.price_low_flag(e.rent, ref)
        assert e.price_flag == (flag.message if flag else None)
        assert aggregation.card(e).price_flag == (config.AGG_PRICE_FLAG_CHIP if flag else None)
    candidates, counts = _scam_priced(gen)
    by_id = {i: e for e in entries for i in e.listing_ids}
    assert counts and all(by_id[i].price_flag for i in candidates)
    assert sum(1 for e in entries if e.price_flag) >= len(candidates)

    # Room facts only: generated description, no roommate claim, no identifier anywhere.
    cards = [dataclasses.asdict(aggregation.card(e)) for e in entries]
    text = json.dumps(cards, default=str)
    assert not _keys(cards) & FORBIDDEN_KEYS
    assert "http" not in text and "roommate" not in text
    for e, c in zip(entries, cards):
        assert c["generated_description"] == services.describe_listing(
            e.neighborhood, e.beds, None, e.facts, e.room_type)
        assert c["badge"] == config.AGG_UNVERIFIED_BADGE and c["original_post_note"].startswith("Original post") and "hidden in the demo)" in c["original_post_note"]
        assert c["key"].startswith(config.AGG_KEY_PREFIX)
    raw = pd.read_csv(config.LISTINGS_SNAPSHOT, dtype=str, keep_default_na=False,
                      usecols=["listing_id", *config.NEVER_SHOW_COLUMNS])
    raw = raw[raw["listing_id"].isin(ids)]
    stations = {st.name for st in commute.stations()}
    leaks = [i for i in ids if i in text or i.split(":", 1)[1] in text]
    for column in config.NEVER_SHOW_COLUMNS:
        leaks += [f"{column}: {v[:40]}" for v in raw[column]
                  if len(v.strip()) >= 12 and v.strip() not in stations and v.strip() in text]
    assert leaks == []
    assert not [e for e in entries if f"{e.lat:.4f}" in text]


def _scam_priced(gen) -> tuple[list[str], int]:
    """The pool generator's scam-priced candidates (left out of the pool, root section 12.2): they
    must show in Around Boston with the red chip."""
    usable = snapshot.load_usable()
    reference = gen.place_reference()
    c = usable[(usable["is_active"] == True) & (usable["room_type"] == "private_room")  # noqa: E712
               & usable["price_low"].notna() & (usable["price_low"] <= config.BUDGET_MAX)
               & (usable["price_basis"] != "whole_listing")]
    flagged = [r["listing_id"] for r in c.to_dict("records")
               if rules.price_low_flag(int(round(r["price_low"])), reference(r, r["listing_id"])) is not None]
    _, counts = gen.load_candidates(usable, reference)
    assert len(flagged) == counts["price_flagged"]
    return flagged, counts["price_flagged"]


def test_RT_AGG_01_merge_groups_pure():
    """Rows linked by `possible_duplicate_of`, and identical Craigslist reposts, become one room;
    identical portal rows (two rooms in one building) stay apart."""
    base = dict(source="craigslist", lat=42.35, lon=-71.13, price_low=1000.0, room_type="private_room",
                available_from=SPRING.start, available_to=SPRING.end, beds=3.0, baths=1.0,
                possible_duplicate_of=None, **{c: False for c, _ in aggregation.FACT_LABELS})
    rows = [
        {**base, "listing_id": "craigslist:a"},
        {**base, "listing_id": "craigslist:b"},  # identical repost of a
        {**base, "listing_id": "craigslist:c", "price_low": 1050.0},  # another price: another room
        {**base, "listing_id": "portal:p1", "source": "portal"},
        {**base, "listing_id": "portal:p2", "source": "portal"},  # same facts on a portal: kept apart
        {**base, "listing_id": "craigslist:d", "price_low": 900.0, "possible_duplicate_of": "portal:p2"},
    ]
    groups = [[rows[i]["listing_id"] for i in g] for g in aggregation.merge_groups(rows)]
    assert sorted(groups) == [["craigslist:a", "craigslist:b"], ["craigslist:c"], ["portal:p1"],
                              ["portal:p2", "craigslist:d"]]
    assert aggregation.entry_key(["b", "a"]) == aggregation.entry_key(["a", "b"]) != aggregation.entry_key(["a"])
    assert aggregation.row_sources({"source": "portal", "source_hosts": "offcampus.bu.edu|offcampus.tufts.edu"}) == [
        "offcampus.bu.edu", "offcampus.tufts.edu"]


def test_RT_AGG_01_describe_listing_says_nothing_about_roommates():
    assert services.describe_listing("Allston", 3, None, ["Furnished"]) == (
        "Private room in a 3-bedroom apartment in Allston. Furnished.")
    assert services.describe_listing("Allston", 3, 2, []).endswith("2 roommates staying.")


# --- RT-AGG-02 --------------------------------------------------------------------------------


def test_RT_AGG_02_external_fit_uses_known_facts_only(db):
    """The fit is the rule score's date, price and commute parts re-weighted to sum to 1; habits,
    needs we can't check and anything unknown never enter it (R-ML-02)."""
    entry = _entry()
    request = _request()
    found = aggregation.fit_of(entry, request)
    assert set(found.parts) == set(config.AGG_FIT_PARTS) == {"date_overlap_frac", "price_fit", "commute_fit"}
    minutes = commute.commute_min(entry.lat, entry.lon, "kendall_square")
    w = {k: config.RULE_WEIGHTS[k] for k in config.AGG_FIT_PARTS}
    expected = (w["date_overlap_frac"] * 1.0 + w["price_fit"] * rules.price_fit(1000 / 1300)
                + w["commute_fit"] * rules.commute_fit(minutes)) / sum(w.values())
    assert found.total == pytest.approx(expected) and 0 <= found.total <= 1
    assert aggregation.fit_of(_entry(rent=1300, lat=42.3629, lon=-71.0843), request).parts["price_fit"] == 0.0

    # Unknown dates are never guessed; an open-ended room covers through the request.
    assert aggregation.fit_of(_entry(start_date=None), request) is None
    assert aggregation.overlap(_entry(end_date=None), request) == 1.0
    assert not aggregation.passes_hard_filters(_entry(start_date=None), request)

    # Hard filters: dates (MIN_OVERLAP_FRAC), budget, step-free need (an elevator meets it).
    assert aggregation.passes_hard_filters(entry, request)
    late = date(2027, 4, 15)  # covers about 41% of the spring dates
    assert not aggregation.passes_hard_filters(_entry(start_date=late), request)
    assert not aggregation.passes_hard_filters(_entry(rent=1350), request)
    assert not aggregation.passes_hard_filters(entry, _request(needs_step_free=True))
    assert aggregation.passes_hard_filters(_entry(elevator=True), _request(needs_step_free=True))

    # The subletter's habits never change the fit: same request, opposite answers.
    opposite = {"bedtime": "before_11", "cleanliness": "very_tidy", "guests": "often", "noise": "lively",
                "smoking": "yes", "pets": "has_pet"}
    a = _audience(name="Jamie")
    b = _audience(name="Robin", answers=opposite)
    assert aggregation.external_fit(a, entry) == aggregation.external_fit(b, entry) == pytest.approx(expected)
    made = _ok(services.sign_up("subletter", "Casey", "casey.demo@bu.edu"))
    assert aggregation.external_fit(made.data["user_id"], entry) is None  # no request yet
    assert aggregation.external_for(made.data["user_id"]) == []
    assert config.AGG_FIT_LABEL == "Fit on dates, price and commute only" and "match" not in config.AGG_FIT_LABEL.lower()


def test_RT_AGG_02_external_for_sorting_and_labels(seeded):
    """Rooms that pass the hard filters, best fit first, price-flagged rooms last; every room
    carries the fit label, never a match %."""
    services.load_scenario("LIVE")
    quinn = _audience()
    found = aggregation.external_for(quinn)
    request = aggregation.FitRequest(SPRING.start, SPRING.end, 1300, "kendall_square")
    expected = [e.key for e in aggregation.external_listings() if aggregation.passes_hard_filters(e, request)]
    assert sorted(m.card.key for m in found) == sorted(expected)
    flags = [m.card.price_flag is not None for m in found]
    assert flags == sorted(flags), "price-flagged rooms come last"
    clean = [m.fit for m in found if m.card.price_flag is None]
    assert clean == sorted(clean, reverse=True)
    for m in found:
        assert m.fit_label == config.AGG_FIT_LABEL and m.card.rent <= 1300 and m.date_overlap_frac >= 0.6
        assert m.under_budget == 1300 - m.card.rent and m.fit_pct == round(100 * m.fit)
        assert (m.warning is None) == (m.date_overlap_frac >= 1.0)
    assert not {"match_pct", "match_score", "reasons", "household"} & {f.name for f in dataclasses.fields(m)}


# --- RT-AGG-03 --------------------------------------------------------------------------------


def test_RT_AGG_03_invite_idempotent(seeded):
    """One `external_invite_sent` per (subletter, room), however often the button is pressed; the
    card then says the invite was sent; refusals say what to do next (R-UX-01)."""
    services.load_scenario("LIVE")
    quinn = _audience()
    first, second = aggregation.external_for(quinn)[:2]
    sent = _ok(services.invite_external_poster(quinn, first.card.key))
    assert sent.message == "Invite sent: we'll let you know if they join." and sent.data["already_sent"] is False
    again = _ok(services.invite_external_poster(quinn, first.card.key))
    assert again.data["already_sent"] is True
    _ok(services.invite_external_poster(quinn, second.card.key))

    with db.session_scope() as s:
        logged = events.list_events(s, kind=EventKind.EXTERNAL_INVITE_SENT)
    assert sorted(e.payload["external_key"] for e in logged) == sorted([first.card.key, second.card.key])
    assert all(e.actor_id == quinn and e.ref_table == "user" and e.ref_id == quinn for e in logged)
    assert not _keys([e.payload for e in logged]) & FORBIDDEN_KEYS  # no contact details or identifiers
    invited = {m.card.key for m in aggregation.external_for(quinn) if m.invited}
    assert invited == {first.card.key, second.card.key}
    assert queries.dashboard().market[0].run == 2  # the dashboard counts them (from events)

    # Another subletter's invite of the same room is its own.
    robin = _audience(name="Robin")
    assert _ok(services.invite_external_poster(robin, first.card.key)).data["already_sent"] is False

    # Refusals: unknown room, not a subletter, not verified.
    for who, key, text in ((quinn, "ext-000000000000", "isn't in Around Boston"),
                           (queries.user_by_persona("northline"), first.card.key, "Only a subletter"),
                           (999_999, first.card.key, "Only a subletter")):
        refused = services.invite_external_poster(who, key)
        assert not refused.ok and text in refused.message and refused.next_step
    unverified = _ok(services.sign_up("subletter", "Casey", "casey@example.com")).data["user_id"]
    refused = services.invite_external_poster(unverified, first.card.key)
    assert not refused.ok and "Verify your school email" in refused.message
    with db.session_scope() as s:
        assert len(events.list_events(s, kind=EventKind.EXTERNAL_INVITE_SENT)) == 3


def test_RT_AGG_03_invite_without_market_data_is_a_refusal(db, tmp_path, monkeypatch):
    """No snapshot or pool on this machine: the invite is a refusal with what to do next, not a
    server error (R-UX-01)."""
    monkeypatch.setattr(config, "ML_DATA_DIR", tmp_path / "missing")
    made = _ok(services.sign_up("subletter", "Casey", "casey.demo@bu.edu"))
    _ok(services.verify_school_email(made.data["user_id"]))
    refused = services.invite_external_poster(made.data["user_id"], "ext-000000000000")
    assert not refused.ok and "isn't available" in refused.message and "snapshot" in refused.next_step


# --- S3 acceptance ----------------------------------------------------------------------------


def test_S3_default_live_audience_sees_rooms_elsewhere(seeded):
    """S3 acceptance: the default LIVE audience (default answers, spring, $1,300, Kendall Square)
    gets at least 5 rooms in Around Boston, and the tab's texts count them."""
    services.load_scenario("LIVE")
    quinn = _audience()
    tab = aggregation.around_boston(quinn)
    assert tab.has_request and tab.count >= 5 and len(tab.entries) == tab.count
    clean = tab.count - tab.flagged
    assert tab.flagged == sum(1 for m in tab.entries if m.card.price_flag) and clean >= 5
    assert tab.headline == (f"{tab.count} more rooms elsewhere fit your dates and budget"
                            + (f" ({tab.flagged} flagged as possible scams)" if tab.flagged else ""))
    assert tab.deck_end_text == f"Nothing left on Roomr right now. {clean} rooms elsewhere fit: see Around Boston."
    assert tab.fit_label == config.AGG_FIT_LABEL and tab.badge == config.AGG_UNVERIFIED_BADGE


def test_S3_no_match_state_points_only_at_rooms_that_pass_the_price_check(seeded):
    """F10: the end of the deck and the no-match state count only rooms that pass the price check;
    possible scams are listed (last, with the red chip) but never offered as a way out."""
    services.load_scenario("F10_NO_MATCHES")
    taylor = queries.user_by_persona("taylor")
    tab = aggregation.around_boston(taylor)
    clean = tab.count - tab.flagged
    if clean:
        assert f"{clean} room" in tab.deck_end_text
    elif tab.flagged:
        assert tab.deck_end_text.endswith("all flagged as possible scams.")
        assert tab.headline.endswith("(all flagged as possible scams)")
    else:
        assert tab.deck_end_text == "Nothing left on Roomr right now."
    assert tab.flagged == sum(1 for m in tab.entries if m.card.price_flag)


def test_S3_market_coverage_matches_the_snapshot(seeded):
    """S3 acceptance: 983 rows scraped; sources Craigslist + 6 university portals + the Internet
    Archive (live) and 4 planned sources with no listings; every count follows from the rows."""
    raw = snapshot.read_raw()
    cov = aggregation.market_coverage()
    assert cov.total_rows == len(raw) == 983
    assert sum(cov.rows_by_origin.values()) == cov.total_rows
    assert cov.rows_by_origin["internet_archive"] == int((raw["origin"] == "wayback").sum())
    assert cov.active_rows == int((raw["is_active"] == True).sum())  # noqa: E712
    live = [s for s in cov.sources if s.status == "live"]
    planned = [s for s in cov.sources if s.status == "planned"]
    assert [s.short_name for s in live] == ["Craigslist", "Northeastern portal", "BU portal", "Tufts portal",
                                            "Boston College portal", "Suffolk portal", "MassArt portal",
                                            "Internet Archive"]
    assert all(s.rows and s.rows > 0 and s.last_crawl == config.SNAPSHOT_DATE for s in live)
    assert [s.key for s in planned] == ["reddit", "facebook", "instagram", "student_sites"]
    assert all(s.rows is None and s.active_rows is None and s.last_crawl is None and s.note for s in planned)
    assert "Meta platforms don't allow scraping" in cov.planned_note

    outside = aggregation.external_listings()
    assert cov.around_boston == len(outside) and cov.active_entries == cov.on_roomr + cov.around_boston
    assert cov.price_flagged == sum(1 for e in outside if e.price_flag) > 0
    assert cov.duplicates_merged == cov.portal_cross_posts + cov.reposts_merged > 0
    assert cov.active_priced_rows - cov.reposts_merged == cov.active_entries
    assert cov.active_rows >= cov.active_usable_rows >= cov.active_priced_rows

    # Each live source's rows, counted straight from the snapshot.
    live_rows = raw[raw["origin"] == "live"]
    by_key = {s.key: s for s in live}
    craigslist = live_rows[live_rows["source"] == "craigslist"]
    assert cov.rows_by_origin["craigslist"] == by_key["craigslist"].rows == len(craigslist)
    assert cov.rows_by_origin["portals"] == int((live_rows["source"] == "portal").sum())
    for host in [k for k in by_key if "." in k]:
        on_host = live_rows[live_rows["source_hosts"].fillna("").str.split("|").map(lambda hs, h=host: h in hs)]
        assert by_key[host].rows == len(on_host) > 0, host
        assert by_key[host].active_rows == int((on_host["is_active"] == True).sum())  # noqa: E712
    assert by_key["internet_archive"].active_rows == 0  # past listings are never active
