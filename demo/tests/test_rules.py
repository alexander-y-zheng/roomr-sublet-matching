"""Step 2 rule tests: snapshot cleaning, commute, price reference, red flags, rule score and the
simulated checks. Hand-made fixtures throughout; the few tests that read the real snapshot skip
when it is absent (it is not in git, CLAUDE.md section 6.1).

Spec sheet Part C IDs differ from CLAUDE.md section 17 for some of these; each docstring names
the spec ID where it differs (see CLAUDE.md section 22).
"""

from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from core import commute, config, pricing, rules, snapshot, verification
from core.models import LandlordResponse, VerificationStatus
from core.verification import CheckStatus

needs_snapshot = pytest.mark.skipif(
    not snapshot.snapshot_available(), reason="frozen snapshot not present (not in git)"
)


# --- Fixtures ---------------------------------------------------------------------------------


def raw_row(**overrides):
    """One raw snapshot row with every allowed column, defaults for a usable Fenway room."""
    row = {column: None for column in config.SNAPSHOT_COLUMNS}
    row.update(
        listing_id="L1", source="portal", price_low=1300.0, price_basis="per_room",
        room_type="private_room", beds=3.0, baths=1.0, available_from="2027-01-01",
        available_to="2027-06-30", neighborhood="Fenway", city=None, zip="02215",
        lat=42.345, lon=-71.100, seen_date="2026-12-01", zori_zip_month=3000.0, is_active=True,
        in_boston_area=True, price_outlier=False, dates_inconsistent=False,
    )
    row.update(overrides)
    return row


def raw_frame(*rows):
    return pd.DataFrame(list(rows), columns=list(config.SNAPSHOT_COLUMNS))


def comps_frame(rows):
    """Comparables as prepare_comparables returns them; rows are (id, type, nbhd, zip, lat, lon, price)."""
    frame = pd.DataFrame(rows, columns=["listing_id", "room_type", "neighborhood", "zip", "lat", "lon", "price_low"])
    frame["price_adj"] = frame["price_low"].astype(float)
    return frame


FENWAY = (42.3450, -71.1000)
ONE_AND_HALF_MI_NORTH = (42.3450 + 1.5 / 69.0, -71.1000)


# --- Snapshot cleaning (section 6.1) ----------------------------------------------------------


def test_usable_rows_only():
    frame = snapshot.prepare_usable(
        raw_frame(raw_row(), raw_row(listing_id="far", in_boston_area=False),
                  raw_row(listing_id="outlier", price_outlier=True)),
        {},
    )
    assert list(frame["listing_id"]) == ["L1"]


def test_inconsistent_dates_keep_the_start_only():
    frame = snapshot.prepare_usable(
        raw_frame(raw_row(available_from="2027-05-01", available_to="2027-01-01", dates_inconsistent=True)), {}
    )
    assert frame.loc[0, "available_from"] == date(2027, 5, 1)
    assert frame.loc[0, "available_to"] is None or pd.isna(frame.loc[0, "available_to"])


def test_missing_dates_are_none_not_nat():
    """A blank or unreadable date is None, so `date` comparisons in the generator never meet NaT."""
    frame = snapshot.prepare_usable(raw_frame(raw_row(available_from=None, available_to="not a date")), {})
    assert frame.loc[0, "available_from"] is None and frame.loc[0, "available_to"] is None
    assert frame.loc[0, "seen_date"] == date(2026, 12, 1)


def test_blank_room_facts_are_false_and_blank_preferences_stay_unknown():
    frame = snapshot.prepare_usable(raw_frame(raw_row(furnished=None, elevator=True, pref_quiet=None)), {})
    assert frame["furnished"].dtype == bool and not frame.loc[0, "furnished"]
    assert frame.loc[0, "elevator"]
    assert pd.isna(frame.loc[0, "pref_quiet"])  # "not stated", not "no"


def test_neighborhood_names_are_cleaned():
    frame = snapshot.prepare_usable(
        raw_frame(
            raw_row(listing_id="a", neighborhood="Back Bay", zip="02116"),
            raw_row(listing_id="b", neighborhood="Back Bay", zip="02116"),
            raw_row(listing_id="c", neighborhood="BACK BAY", zip="02116"),
            raw_row(listing_id="d", neighborhood="BackBay ", zip="02116"),
            raw_row(listing_id="e", neighborhood="Brighton|Brighton|Chestnut Hill", zip="02135"),
            raw_row(listing_id="f", neighborhood="Coolidge Corner ", zip="02446"),
        ),
        {},
    )
    assert list(frame["neighborhood"]) == ["Back Bay"] * 4 + ["Brighton", "Coolidge Corner"]
    assert not frame["neighborhood_filled"].any()


def test_pipe_list_counts_spelling_variants_together():
    """PR #2 review: variants of one name count together before the most frequent part wins."""
    frame = snapshot.prepare_usable(
        raw_frame(
            raw_row(listing_id="a", neighborhood="Back Bay|BACK BAY|BackBay|Fenway|Fenway", zip="02116"),
            raw_row(listing_id="b", neighborhood="Fenway|Allston|Allston|Fenway", zip="02215"),
        ),
        {},
    )
    assert list(frame["neighborhood"]) == ["Back Bay", "Fenway"]  # 3 vs 2; then a tie goes to the first


def test_name_with_a_digit_is_treated_as_blank_and_filled():
    """R-DATA-01: "21 BEACON ST. / DOWNTOWN" may be a street address; it is never kept."""
    frame = snapshot.prepare_usable(
        raw_frame(
            raw_row(listing_id="a", neighborhood="Beacon Hill", zip="02108"),
            raw_row(listing_id="b", neighborhood="21 BEACON ST. / DOWNTOWN", zip="02108"),
        ),
        {},
    )
    assert frame.loc[1, "neighborhood"] == "Beacon Hill"
    assert bool(frame.loc[1, "neighborhood_filled"]) is True


def test_blank_neighborhood_fill_order():
    """ZIP majority, then city, then the ZIP name table, then "ZIP {zip} area"."""
    frame = snapshot.prepare_usable(
        raw_frame(
            raw_row(listing_id="lab1", neighborhood="Allston", zip="02134"),
            raw_row(listing_id="lab2", neighborhood="Allston", zip="02134"),
            raw_row(listing_id="lab3", neighborhood="Brighton", zip="02134"),
            raw_row(listing_id="by_zip", neighborhood=None, zip="02134"),
            raw_row(listing_id="by_city", neighborhood=None, zip="02474", city="Arlington"),
            raw_row(listing_id="by_table", neighborhood=None, zip="02148"),
            raw_row(listing_id="last", neighborhood="  ", zip="09999"),
        ),
        {"02148": "Malden"},
    )
    names = dict(zip(frame["listing_id"], frame["neighborhood"]))
    assert names["by_zip"] == "Allston"
    assert names["by_city"] == "Arlington"
    assert names["by_table"] == "Malden"
    assert names["last"] == "ZIP 09999 area"
    assert list(frame["neighborhood_filled"]) == [False] * 3 + [True] * 4


def test_zip_names_table_is_well_formed():
    names = snapshot.read_zip_names()
    assert names and all(len(z) == 5 and z.isdigit() for z in names)
    assert all(n and not any(ch.isdigit() for ch in n) for n in names.values())


@needs_snapshot
def test_real_snapshot_every_room_has_a_real_name():
    frame = snapshot.load_usable()
    assert len(frame) == 905  # CLAUDE.md section 6.1
    assert frame["neighborhood"].str.len().gt(0).all()
    assert not frame["neighborhood"].str.startswith("ZIP ").any(), "add the ZIP to assets/zip_names.csv"
    assert not frame["neighborhood"].str.contains(r"\d").any()
    assert not frame["neighborhood"].str.contains(r"\|").any()


# --- Commute estimate (section 11.3) ----------------------------------------------------------

AREA = commute.Place("test_area", "Test Area", *FENWAY)


def test_commute_walks_within_one_mile():
    lat, lon = FENWAY[0] + 0.5 / 69.0, FENWAY[1]  # about 0.5 mi north
    c = commute.estimate(lat, lon, AREA)
    assert c.mode == "walk" and c.station is None
    assert c.minutes == 10  # 0.5 mi x 20 min/mi
    assert c.label == "10 min to Test Area (estimate)"


def test_commute_uses_nearest_station_beyond_one_mile():
    lat, lon = ONE_AND_HALF_MI_NORTH
    near = commute.Place("s1", "Near Station", lat + 0.25 / 69.0, lon)  # 0.25 mi from the room
    far = commute.Place("s2", "Far Station", lat + 3 / 69.0, lon)
    c = commute.estimate(lat, lon, AREA, candidates=(far, near))
    assert c.mode == "transit" and c.station == "Near Station"
    walk = 0.25 * config.STATION_WALK_MIN_PER_MI
    ride = commute.haversine_mi(near.lat, near.lon, *FENWAY) * config.TRANSIT_MIN_PER_MI
    assert c.minutes == round(walk + config.TRANSIT_WAIT_MIN + config.TRANSIT_TRANSFER_MIN + ride)


def test_transfer_allowance_applies_to_transit_only():
    """Team decision 2026-12-02: +TRANSIT_TRANSFER_MIN on every trip that uses the T."""
    assert config.TRANSIT_TRANSFER_MIN == 8
    lat, lon = ONE_AND_HALF_MI_NORTH
    station = commute.Place("s1", "Station", lat, lon)  # at the room: no walk to the station
    raw, mode, _ = commute.commute_minutes_raw(lat, lon, AREA, (station,))
    assert mode == "transit"
    assert raw == pytest.approx(config.TRANSIT_WAIT_MIN + config.TRANSIT_TRANSFER_MIN
                                + commute.haversine_mi(lat, lon, *FENWAY) * config.TRANSIT_MIN_PER_MI)
    walk_raw, walk_mode, _ = commute.commute_minutes_raw(FENWAY[0] + 0.9 / 69.0, FENWAY[1], AREA, (station,))
    assert walk_mode == "walk" and walk_raw == pytest.approx(0.9 * config.WALK_MIN_PER_MI, rel=1e-2)  # 1/69 deg is about a mile


def test_commute_is_clamped():
    assert commute.estimate(*FENWAY, AREA).minutes == config.COMMUTE_MIN_MINUTES  # 0 mi
    lonely = commute.Place("s", "Lonely Station", FENWAY[0] + 10 / 69.0, FENWAY[1])
    far_room = (FENWAY[0] + 6 / 69.0, FENWAY[1])  # 4 mi walk to the only station
    c = commute.estimate(*far_room, AREA, candidates=(lonely,))
    assert c.minutes == config.COMMUTE_MAX_MINUTES


def test_commute_to_every_real_work_area_is_in_range():
    for key in commute.work_areas():
        assert config.COMMUTE_MIN_MINUTES <= commute.commute_min(*FENWAY, key) <= config.COMMUTE_MAX_MINUTES


def test_waltham_is_reached_by_transit_and_unknown_area_is_refused():
    c = commute.estimate(*FENWAY, "waltham")
    assert c.mode == "transit" and c.station is not None
    with pytest.raises(ValueError):
        commute.estimate(*FENWAY, "nowhere")


# --- Price reference (section 13.1, R-PRICE-01) -----------------------------------------------


def _fenway_comps(n_fenway=6, price=1300):
    rows = [(f"f{i}", "private_room", "Fenway", "02215", *FENWAY, price) for i in range(n_fenway)]
    rows += [(f"z{i}", "private_room", "Kenmore", "02215", *FENWAY, 1500) for i in range(5)]
    rows += [(f"b{i}", "private_room", "Allston", "02134", 42.353, -71.132, 1100) for i in range(10)]
    rows += [(f"u{i}", "entire_unit", "Fenway", "02215", *FENWAY, 2600) for i in range(6)]
    return comps_frame(rows)


def test_TC_PRICE_01_price_reference():
    """TC-PRICE-01 (spec Part C): the form shows "Similar rooms in Fenway: median $X (from n
    listings)". The saved rent staying at what the sublessor entered is checked in step 5."""
    ref = pricing.price_reference("private_room", "Fenway", "02215", *FENWAY, comps=_fenway_comps(n_fenway=12))
    assert ref.level == "neighborhood" and ref.n == 12 and ref.median == 1300
    assert ref.text == "Similar rooms in Fenway: median $1,300 (from 12 listings)"
    assert ref.suggested_price == ref.median  # advice only (R-PRICE-01)
    assert ref.to_json()["text"] == ref.text


def test_price_reference_small_sample_and_widening():
    comps = _fenway_comps(n_fenway=6)
    ref = pricing.price_reference("private_room", "Fenway", "02215", *FENWAY, comps=comps)
    assert (ref.level, ref.n, ref.small_sample) == ("neighborhood", 6, True)
    assert ref.text.endswith("(small sample)")

    ref = pricing.price_reference("private_room", "Fenway", "02215", *FENWAY, comps=_fenway_comps(n_fenway=4))
    assert (ref.level, ref.area, ref.n) == ("zip", "ZIP 02215", 9)  # 4 Fenway + 5 Kenmore

    ref = pricing.price_reference("private_room", "Somewhere", "02999", 42.353, -71.132, comps=comps)
    assert ref.level == "radius" and ref.text.startswith("Similar rooms within 1 mile")

    ref = pricing.price_reference("private_room", "Somewhere", "02999", 42.6, -71.5, comps=comps)
    assert ref.level == "boston_area" and ref.n == 21
    assert ref.text.startswith("Similar rooms in the Boston area: median $")


def test_price_reference_uses_same_room_type_and_never_itself():
    comps = _fenway_comps(n_fenway=5)
    unit = pricing.price_reference("entire_unit", "Fenway", "02215", *FENWAY, comps=comps)
    assert unit.median == 2600 and unit.text.startswith("Similar units in Fenway")
    room = pricing.price_reference("private_room", "Fenway", "02215", *FENWAY, comps=comps, exclude_listing_id="f0")
    assert room.level == "zip"  # 4 Fenway rooms left, so it widens
    assert pricing.price_reference("shared_room", "Fenway", "02215", *FENWAY, comps=comps) is None


def test_comparables_respect_price_basis_and_zori():
    usable = pd.DataFrame([
        dict(listing_id="room", room_type="private_room", price_basis="per_room", price_low=1000.0,
             neighborhood="Fenway", zip="02215", lat=1.0, lon=1.0, zori_zip_month=2000.0),
        dict(listing_id="room_whole", room_type="private_room", price_basis="whole_listing", price_low=3000.0,
             neighborhood="Fenway", zip="02215", lat=1.0, lon=1.0, zori_zip_month=2000.0),
        dict(listing_id="unit_per_bed", room_type="entire_unit", price_basis="per_bedroom", price_low=1200.0,
             neighborhood="Fenway", zip="02215", lat=1.0, lon=1.0, zori_zip_month=2000.0),
        dict(listing_id="unit", room_type="entire_unit", price_basis="whole_listing", price_low=2500.0,
             neighborhood="Fenway", zip="02999", lat=1.0, lon=1.0, zori_zip_month=None),
        dict(listing_id="unpriced", room_type="private_room", price_basis="per_room", price_low=None,
             neighborhood="Fenway", zip="02215", lat=1.0, lon=1.0, zori_zip_month=2000.0),
    ])
    comps = pricing.prepare_comparables(usable, {"02215": 2200.0})
    assert list(comps["listing_id"]) == ["room", "unit"]
    adj = dict(zip(comps["listing_id"], comps["price_adj"]))
    assert adj["room"] == pytest.approx(1100.0)  # 1000 x 2200 / 2000
    assert adj["unit"] == 2500.0  # no index for that month: unadjusted


def test_latest_zori_is_per_zip():
    zori = pd.DataFrame({"zip": ["a", "a", "b"], "month": ["2026-09", "2026-10", "2025-01"], "zori": [1.0, 2.0, 3.0]})
    assert pricing.latest_zori_by_zip(zori) == {"a": 2.0, "b": 3.0}


@needs_snapshot
def test_real_comparables_exclude_whole_unit_prices_for_rooms():
    comps = pricing.load_comparables()
    usable = snapshot.load_usable().set_index("listing_id")
    bases = usable.loc[comps["listing_id"], "price_basis"].to_numpy()
    for room_type, basis in zip(comps["room_type"], bases):
        assert basis in config.COMP_PRICE_BASIS[room_type]


# --- Red flags (section 13.2, R-FLAG-01, R-PAY-01) --------------------------------------------


def _ref(median, level="neighborhood", area="Fenway"):
    return pricing.PriceReference(median=median, n=12, level=level, area=area,
                                  room_type="private_room", small_sample=False)


def test_RT_FRAUD_01_low_price():
    """Spec RT-PRICE-01: a Fenway room at $500 when the median of similar listings is $1,300."""
    flag = rules.price_low_flag(500, _ref(1300))
    assert flag.code == rules.FlagCode.PRICE_LOW
    assert flag.message == "Price is 62% below the neighborhood median."
    assert rules.price_low_flag(780, _ref(1300)) is None  # exactly 60%: not under it
    assert rules.price_low_flag(779, _ref(1300)) is not None
    assert rules.price_low_flag(500, None) is None  # no reference, no price flag
    wider = rules.price_low_flag(650, _ref(2519, level="radius", area="within 1 mile"))
    assert wider.message == "Price is 74% below the median for similar listings within 1 mile."


OFF_PLATFORM_TEXTS = [
    "Venmo me the deposit to hold the room.",  # spec RT-PAY-01
    "Zelle the deposit to hold it",  # Riley's listing (section 15.1)
    "Zelle me the deposit to hold it",  # F5
    "pay by CashApp please", "cash app works", "Wire transfer only", "WESTERN UNION",
    "I accept gift cards", "PayPal friends and family", "bitcoin accepted", "crypto is fine",
    "send deposit today", "Please send the deposit first", "deposit first, then keys",
    "you must pay before the tour", "pay before tour",
    # Widened 2026-12-02 (team decision):
    "Send me the deposit and the room is yours", "send us a deposit to hold it",
    "I take e-transfer", "Interac etransfer only", "e transfer works",
    "You need to pay the deposit before you see it",
]
CLEAN_TEXTS = [
    "Quiet, tidy, on co-op at a biotech.",
    "Lease requires owner consent; not confirmed",
    "Deposit is paid through the app at signing.",
    "Close to the Green Line, cashier at the corner store.",
    "pay the deposit on the platform",  # team decision 2026-12-02: must not be flagged
    "I study cryptography",  # team decision 2026-12-02: must not be flagged
    "The bank transfer through the app is fine", "one transfer at Park Street",
    "", None,
]


@pytest.mark.parametrize("text", OFF_PLATFORM_TEXTS)
def test_RT_FRAUD_02_off_platform(text):
    """Spec RT-PAY-01 / RT-FRAUD-02: the same scanner covers listing text, like notes and chat
    messages (services.py wires it to all three in step 5)."""
    flag = rules.off_platform_flag(text)
    assert flag is not None and flag.code == rules.FlagCode.OFF_PLATFORM
    assert flag.message.startswith("Asks for payment outside the platform (")


@pytest.mark.parametrize("text", CLEAN_TEXTS)
def test_off_platform_ignores_clean_text(text):
    assert rules.off_platform_flag(text) is None


def test_off_platform_quotes_what_it_found_once():
    assert rules.off_platform_matches("Zelle or zelle or Venmo") == ["Zelle", "zelle", "Venmo"]
    assert rules.off_platform_flag("Zelle or zelle or Venmo").message == (
        'Asks for payment outside the platform ("Zelle", "zelle", "Venmo").'
    )


def test_riley_listing_gets_both_flags():
    """F4: Riley's $650 studio with "Zelle the deposit to hold it" shows both reasons."""
    flags = rules.listing_red_flags(650, "Zelle the deposit to hold it", _ref(2519, "radius", "within 1 mile"))
    assert [f.code for f in flags] == [rules.FlagCode.PRICE_LOW, rules.FlagCode.OFF_PLATFORM]
    assert rules.listing_red_flags(1300, "Sunny room", _ref(1300)) == []


# --- Rule score (section 11.2) ----------------------------------------------------------------

PERFECT = dict(date_overlap_frac=1.0, price_ratio=0.7, commute_min=5.0, bedtime_match=1.0,
               cleanliness_diff=0.0, guests_diff=0.0, noise_diff=0.0, smoking_conflict=0.0,
               pets_conflict=0.0)


def test_rule_score_parts():
    assert rules.price_fit(0.7) == 1.0 and rules.price_fit(1.0) == 0.0
    assert rules.price_fit(0.85) == pytest.approx(0.5) and rules.price_fit(0.4) == 1.0
    assert rules.commute_fit(5) == 1.0 and rules.commute_fit(90) == 0.0
    assert rules.commute_fit(47.5) == pytest.approx(0.5)
    worst = dict(PERFECT, bedtime_match=0.0, cleanliness_diff=2.0, guests_diff=2.0, noise_diff=2.0,
                 smoking_conflict=1.0, pets_conflict=1.0)
    assert rules.habit_match(worst) == 0.0
    assert rules.habit_match(dict(PERFECT, noise_diff=1.0)) == pytest.approx(1 - 0.5 / 6)


def test_rule_score_total_uses_config_weights():
    assert rules.rule_score(PERFECT).total == pytest.approx(1.0)
    half = rules.rule_score(dict(PERFECT, date_overlap_frac=0.6, price_ratio=0.85, commute_min=47.5))
    expected = 0.35 * 0.6 + 0.25 * 0.5 + 0.20 * 0.5 + 0.20 * 1.0
    assert half.total == pytest.approx(expected)
    assert set(half.components) == set(config.RULE_WEIGHTS)
    assert all(0 <= v <= 1 for v in half.components.values())


# --- Simulated checks (section 10, R-TRUST-01..03, R-UX-01) -----------------------------------


@pytest.mark.parametrize("email", [
    "maya.demo@northeastern.edu", "leo.demo@drexel.edu", "  Audience.Demo@BU.EDU ", "a@cs.mit.edu",
])
def test_school_email_passes(email):
    result = verification.check_student_email(email, tries_used=0)
    assert result.status == CheckStatus.PASS and result.next_step == ""


@pytest.mark.parametrize("email", [
    "alex@example.com", "x@.edu", "@school.edu", "school.edu", "me@school.edu.example.com",
    "me@schooledu", "", None,
])
def test_non_school_email_fails_with_next_step(email):
    result = verification.check_student_email(email, tries_used=0)
    assert result.status == CheckStatus.FAIL
    assert result.reason and result.next_step.endswith("2 tries left.")


def test_RT_TRUST_01_student_check():
    """Spec RT-TRUST-01 (first half): "2 tries left", "1 try left", then locked on the third failure.
    Saving the lock on the user row is services.py's job (step 5)."""
    status, tries, steps = VerificationStatus.UNVERIFIED.value, 0, []
    for _ in range(3):
        result = verification.check_student_email("alex@example.com", tries_used=tries)
        steps.append(result.next_step)
        update = verification.next_verification_state(result, tries_used=tries, current=status)
        status, tries = update.status, update.verify_tries
    assert steps[0].endswith("2 tries left.") and steps[1].endswith("1 try left.")
    assert "locked" in verification.check_student_email("alex@example.com", tries_used=2).reason
    assert (status, tries) == (VerificationStatus.LOCKED, 3)

    # A locked account fails even with a school email, and the count stops at 3.
    after = verification.check_student_email("alex.demo@tufts.edu", tries_used=3)
    assert after.status == CheckStatus.FAIL and "locked" in after.reason
    update = verification.next_verification_state(after, tries_used=3, current=status)
    assert (update.status, update.verify_tries) == (VerificationStatus.LOCKED, 3)


def test_pass_after_a_failure_verifies():
    result = verification.check_student_email("alex.demo@tufts.edu", tries_used=1)
    update = verification.next_verification_state(result, tries_used=1, current=VerificationStatus.FAILED)
    assert (update.status, update.verify_tries) == (VerificationStatus.VERIFIED, 1)


def test_force_fail_switch_fails_a_school_email():
    result = verification.check_student_email("audience.demo@bu.edu", tries_used=0, force_fail=True)
    assert result.status == CheckStatus.FAIL and result.next_step.endswith("2 tries left.")


def test_landlord_account_check():
    """R-TRUST-01 / F6: an unverified landlord blocks the listing with a clear reason."""
    ok = verification.check_landlord_account(SimpleNamespace(account_verified=True))
    assert ok.passed
    blocked = verification.check_landlord_account(SimpleNamespace(account_verified=False))
    assert blocked.status == CheckStatus.FAIL
    assert blocked.reason == "Can't go live: landlord account not verified."
    assert blocked.next_step
    assert verification.check_landlord_account(None).status == CheckStatus.FAIL


def test_landlord_decision_follows_demo_response():
    def landlord(response):
        return SimpleNamespace(demo_response=response.value)

    assert verification.landlord_decision(landlord(LandlordResponse.APPROVE)).passed
    rejected = verification.landlord_decision(landlord(LandlordResponse.REJECT), reason="Lease doesn't allow subletting")
    assert rejected.status == CheckStatus.FAIL
    assert rejected.reason == "Landlord rejected: Lease doesn't allow subletting." and rejected.next_step
    waiting = verification.landlord_decision(landlord(LandlordResponse.NONE))
    assert waiting.status == CheckStatus.PENDING
    assert "48 hours" in waiting.next_step and "72 hours" in waiting.next_step


# --- Step 5: the same rules applied by core/services.py ---------------------------------------

from sqlmodel import select  # noqa: E402


def _session():
    from core import db

    return db.session_scope()


def _deck_ids(*subletters):
    from core import matching

    return {c.listing_id for u in subletters for c in matching.subletter_deck(u).cards}


def test_TC_PRICE_01_saved_rent_is_the_rent_entered(world):
    """R-PRICE-01: the listing stores the price reference (median and count) as advice, and the
    rent saved is exactly the rent entered, even far from the suggestion."""
    from core.models import Listing
    from factories import make_sublessor, ok, submit_listing

    r = ok(submit_listing(make_sublessor("Sam"), world.northline[1], place="Fenway", rent=1495))
    with _session() as s:
        listing = s.get(Listing, r.data["listing_id"])
    assert listing.rent == 1495
    expected = pricing.price_reference("private_room", "Fenway", listing.zip, listing.lat, listing.lon)
    assert expected.median != 1495
    ref = listing.price_reference
    assert (ref["median"], ref["n"], ref["text"]) == (expected.median, expected.n, expected.text)
    assert f"median ${expected.median:,}" in ref["text"] and f"(from {expected.n} listings)" in ref["text"]


def test_RT_FRAUD_01_low_price_listing_is_flagged_and_hidden(world):
    """R-FLAG-01 through services: rent under 60% of the median -> flagged, a staff item with the
    reason, hidden from every deck; Clear sends it to the landlord (decision 4), Confirm fraud
    removes it."""
    from core import services
    from core.models import Listing, ListingStatus, StaffItem
    from factories import make_sublessor, ok, submit_listing

    riley = make_sublessor("Riley", "riley.demo@suffolk.edu")
    r = submit_listing(riley, world.northline[1], place="Back Bay", rent=650)
    assert not r.ok and r.data["status"] == ListingStatus.FLAGGED and r.next_step
    with _session() as s:
        listing = s.get(Listing, r.data["listing_id"])
        (item,) = s.exec(select(StaffItem)).all()
    reference = pricing.price_reference_for(listing)
    pct = round(100 * (1 - 650 / reference.median))
    assert len(listing.flag_reasons) == 1 and listing.flag_reasons[0].startswith(f"Price is {pct}% below")
    assert item.kind == "listing_flag" and item.ref_id == listing.id and item.reasons == listing.flag_reasons
    assert listing.id not in _deck_ids(world.leo, world.jordan)

    cleared = ok(services.clear_staff_item(item.id))
    assert cleared.data["status"] == ListingStatus.PENDING_LANDLORD  # never approved: goes to the landlord
    assert listing.id not in _deck_ids(world.leo, world.jordan)

    second = submit_listing(riley, world.northline[1], place="Back Bay", rent=600)
    with _session() as s:
        item2 = s.exec(select(StaffItem).where(StaffItem.ref_id == second.data["listing_id"])).one()
    ok(services.confirm_fraud(item2.id))
    with _session() as s:
        assert s.get(Listing, second.data["listing_id"]).status == ListingStatus.REMOVED
        assert s.get(StaffItem, item2.id).status == "fraud_confirmed"


def test_RT_FRAUD_02_off_platform_listing_note_and_message(world):
    """R-FLAG-01 / R-PAY-01 through services: off-platform payment requests in listing text, a like
    note and a chat message each open a staff item; the listing is hidden, the like still counts,
    and the message is delivered with the recipient's warning. Spec RT-PAY-01 and RT-FRAUD-02."""
    from core import events, services
    from core.models import Listing, ListingStatus, Message, StaffItem
    from factories import make_sublessor, ok, submit_listing

    riley = make_sublessor("Riley", "riley.demo@suffolk.edu")
    text_listing = submit_listing(riley, world.northline[1], place="Back Bay", rent=1300,
                                  listing_text="Zelle the deposit to hold it")
    assert not text_listing.ok and text_listing.data["status"] == ListingStatus.FLAGGED
    assert text_listing.data["listing_id"] not in _deck_ids(world.leo)

    liked = ok(services.swipe_listing(world.jordan, world.maya_listing, liked=True,
                                      note="Can I send you the deposit by Venmo?"))
    assert liked.data["flagged"]
    ok(services.swipe_subletter(world.maya, world.maya_listing, world.leo, liked=True))
    match_id = ok(services.swipe_listing(world.leo, world.maya_listing, liked=True)).data["match_id"]
    sent = ok(services.send_message(match_id, world.maya, "Please e-transfer the first month"))
    with _session() as s:
        kinds = sorted(i.kind for i in s.exec(select(StaffItem)))
        msg = s.get(Message, sent.data["message_id"])
        warned = [e for e in events.notifications_for(s, world.leo)
                  if events.notification_text(e, world.leo) == config.OFF_PLATFORM_WARNING]
    assert kinds == ["listing_flag", "message_flag", "note_flag"]
    assert msg.flagged and warned
    clean = ok(services.send_message(match_id, world.leo, "Can we pay the deposit on the platform?"))
    assert clean.data["flagged"] is False
