"""The trust chain (web/CLAUDE.md 3.1-3.2, S2): landlord ownership verification (R-TRUST-04) and
tenant confirmation (R-TRUST-05). Runs on the hand-made world (tests/factories.py) and the real
`assets/property_records.csv`; no snapshot needed.

The check is pure (`verification.check_landlord_ownership`); `services` applies it, records the
document, logs `ownership_checked`, verifies the account and moves its blocked listings.
"""

from datetime import date, timedelta

from sqlmodel import select

from core import config, db, matching, queries, services, trust, verification
from core.events import EventKind
from core.models import (
    Landlord,
    Listing,
    ListingStatus,
    OwnershipDocument,
    StaffItem,
    StaffItemStatus,
)
from core.verification import CheckStatus, PropertyRecord
from factories import MAYA_DATES, make_landlord, make_sublessor, ok, submit_listing
from seed import cast

RECORDS = {
    "RP-1": PropertyRecord("RP-1", "1 Test Lane (fictional)", "Elmwood Court Holdings LLC", "llc", 3),
    "RP-2": PropertyRecord("RP-2", "2 Test Lane (fictional)", "Wren Ashcombe", "individual", 2),
}


def _events(kind: str) -> list:
    from core.models import Event

    with db.session_scope() as s:
        return list(s.exec(select(Event).where(Event.kind == kind).order_by(Event.id)))


def _listing(listing_id: int) -> Listing:
    with db.session_scope() as s:
        return s.get(Listing, listing_id)


# --- RT-OWN-01: every row of the check table (web/CLAUDE.md 3.1) -------------------------------


def test_RT_OWN_01_ownership_check():
    check = verification.check_landlord_ownership
    # No document attached: fail, with the next step.
    r = check("deed", "Elmwood Court Holdings LLC", "RP-1", None, RECORDS)
    assert (r.status, r.reason, r.next_step) == (CheckStatus.FAIL, "Attach your deed or a management agreement.",
                                                 "Upload a PDF or image (max 5 MB).")
    assert check("deed", "Elmwood Court Holdings LLC", "RP-1", "  ", RECORDS).status == CheckStatus.FAIL
    # Parcel not in the records: pending, staff review.
    r = check("deed", "Elmwood Court Holdings LLC", "RP-404", "deed.pdf", RECORDS)
    assert (r.status, r.reason, r.next_step) == (CheckStatus.PENDING, "We couldn't find parcel RP-404 in city records.",
                                                 "Staff will review it within one business day.")
    # A deed naming the record owner passes, case- and punctuation-insensitive, ignoring LLC / Inc.
    for name in ("Elmwood Court Holdings LLC", "elmwood court holdings", "ELMWOOD COURT HOLDINGS, L.L.C.",
                 "Elmwood Court Holdings Inc."):
        assert check("deed", name, " rp-1 ", "deed.pdf", RECORDS).passed, name
    assert check("deed", "Wren Ashcombe", "RP-2", "deed.pdf", RECORDS).passed
    # A management agreement naming the record owner of a company-owned parcel passes.
    r = check("management_agreement", "Elmwood Court Holdings LLC", "RP-1", "agreement.pdf", RECORDS)
    assert r.passed and "management agreement is signed by Elmwood Court Holdings LLC" in r.reason
    # ...but not for a parcel a private person owns (the table accepts it for LLC-owned parcels only).
    r = check("management_agreement", "Wren Ashcombe", "RP-2", "agreement.pdf", RECORDS)
    assert r.status == CheckStatus.FAIL and r.next_step == "Upload the deed for parcel RP-2, or contact support."
    # Name mismatch: fail, naming both owners, with the next step.
    for kind in ("deed", "management_agreement"):
        r = check(kind, "Beacon Row Realty", "RP-1", "deed.pdf", RECORDS)
        assert r.status == CheckStatus.FAIL
        assert r.reason == ("The document names Beacon Row Realty, but city records list Elmwood Court Holdings LLC "
                            "as the owner of parcel RP-1.")
        assert r.next_step == "Upload a management agreement signed by Elmwood Court Holdings LLC, or contact support."
    # Every failure says what to do next (R-UX-01); a malformed kind or blank fields fail too.
    assert check("lease", "Elmwood Court Holdings LLC", "RP-1", "x.pdf", RECORDS).next_step
    assert check("deed", "", "RP-1", "x.pdf", RECORDS).next_step
    assert check("deed", "LLC", "RP-1", "x.pdf", RECORDS).status == CheckStatus.FAIL  # nothing but a suffix


def test_RT_OWN_01_property_records_are_fictional_and_cover_the_cast():
    records = verification.property_records()
    assert 10 <= len(records) <= 14
    assert all(r.address.endswith("(fictional)") and r.owner_type in ("individual", "llc") for r in records.values())
    for facts in cast.LANDLORDS:
        if facts.document is not None:
            result = verification.check_landlord_ownership(**facts.document.form(), records=records)
            assert result.passed == facts.verified, facts.key
    assert not verification.check_landlord_ownership(**cast.F12_DEED.form(), records=records).passed
    assert verification.check_landlord_ownership(**cast.F12_AGREEMENT.form(), records=records).passed


def test_RT_OWN_01_upload_rules():
    assert verification.ownership_file_problem("application/pdf", 1000) is None
    for content_type in config.OWNERSHIP_CONTENT_TYPES:
        assert verification.ownership_file_problem(content_type, config.OWNERSHIP_MAX_BYTES) is None
    assert verification.ownership_file_problem("application/pdf", config.OWNERSHIP_MAX_BYTES + 1).reason == \
        "That file is larger than 5 MB."
    for bad in ("text/html", "application/x-msdownload", None):
        assert verification.ownership_file_problem(bad, 10).status == CheckStatus.FAIL
    assert verification.ownership_file_problem("image/png", 0).reason == "That file is empty."
    assert verification.ownership_file_problem("application/octet-stream", 0).reason == "That file is empty."


def test_RT_OWN_01_service_records_every_outcome(world):
    """The service saves a document row and an `ownership_checked` event for every outcome; a
    failed check changes nothing else; a bad file or a blank field is a refusal with no row."""
    beacon_user, beacon = make_landlord("Bea", "Beacon Row Realty", verified=False)
    for blank in ("", "  ", "LLC", "Inc."):
        refused = services.submit_ownership_document(beacon_user, "deed", blank, "RP-02130-031", "deed.svg")
        assert not refused.ok and refused.next_step, blank
    refused = services.submit_ownership_document(beacon_user, "deed", "X", "RP-02130-031", "deed.exe",
                                                 content_type="application/octet-stream", size_bytes=10)
    assert not refused.ok and refused.next_step == "Upload a PDF or image (max 5 MB)."
    with db.session_scope() as s:
        assert not list(s.exec(select(OwnershipDocument)))
    failed = services.submit_ownership_document(beacon_user, **cast.F12_DEED.form())
    assert not failed.ok and failed.data["check"] == "fail" and failed.data["simulated"]
    assert failed.data["caption"] == config.SIMULATED_OWNERSHIP_CAPTION
    [event] = _events(EventKind.OWNERSHIP_CHECKED)
    assert event.payload["status"] == "fail" and event.payload["reason"] == failed.message
    with db.session_scope() as s:
        assert not s.get(Landlord, beacon).account_verified
    pending = services.submit_ownership_document(beacon_user, "deed", "Beacon Row Realty", "RP-77777-001", "d.pdf")
    assert pending.data["check"] == "pending" and _events(EventKind.OWNERSHIP_CHECKED)[-1].payload["status"] == "pending"
    services.approve_ownership_review(pending.data["staff_item_id"])
    other_user, _ = make_landlord("Ola", "Elmwood Court Holdings", verified=False)
    passed = ok(services.submit_ownership_document(other_user, **cast.F12_AGREEMENT.form()))
    event = _events(EventKind.OWNERSHIP_CHECKED)[-1]
    assert event.payload["status"] == "pass" and event.payload["reason"] == passed.message
    with db.session_scope() as s:
        assert len(list(s.exec(select(OwnershipDocument)))) == 3  # fail, pending, pass: one row each
    # Not a landlord: refused with a next step.
    refused = services.submit_ownership_document(world.maya, **cast.F12_AGREEMENT.form())
    assert not refused.ok and refused.next_step == "Pick a landlord under Acting as."


# --- RT-OWN-02: a pass verifies the account and unblocks its listings -------------------------


def test_RT_OWN_02_ownership_unblocks(world):
    beacon_user, beacon = make_landlord("Bea", "Beacon Row Realty", verified=False)
    hana = make_sublessor("Hana")
    blocked = submit_listing(hana, beacon, place="Allston")
    assert not blocked.ok and blocked.message == "Can't go live: landlord account not verified."
    step = "Beacon Row Realty has to verify ownership first. Your listing goes to them as soon as they do."
    assert blocked.next_step == step == queries.listing_view(blocked.data["listing_id"]).next_step
    listing_id = blocked.data["listing_id"]
    assert _listing(listing_id).status == ListingStatus.BLOCKED
    passed = ok(services.submit_ownership_document(beacon_user, **cast.F12_AGREEMENT.form()))
    assert passed.data["check"] == "pass" and passed.data["moved_listings"] == 1
    assert "1 blocked listing moved to your approval queue." in passed.message
    with db.session_scope() as s:
        landlord = s.get(Landlord, beacon)
        assert landlord.account_verified and landlord.verified_via == "management_agreement"
        assert landlord.verified_at == config.DEMO_START
    assert _listing(listing_id).status == ListingStatus.PENDING_LANDLORD
    [item] = queries.landlord_queue(beacon_user)
    assert item.kind == "listing" and item.listing.id == listing_id
    verified = _events(EventKind.LANDLORD_VERIFIED)[-1]
    assert verified.payload["notify"] == [beacon_user]
    unblocked = _events(EventKind.LISTING_UNBLOCKED)[-1]
    assert unblocked.ref_id == listing_id and unblocked.payload["notify"] == [hana]
    # A second submission once verified changes nothing.
    again = services.submit_ownership_document(beacon_user, **cast.F12_DEED.form())
    assert again.ok and again.message == services.OWNERSHIP_ALREADY_VERIFIED
    assert len(_events(EventKind.OWNERSHIP_CHECKED)) == 1
    # Approve: live, in a fitting subletter's deck.
    ok(services.landlord_decide_listing(item.approval_id, beacon_user, approve=True))
    assert _listing(listing_id).status == ListingStatus.LIVE
    assert listing_id in [c.listing_id for c in matching.subletter_deck(world.leo).cards]


def test_RT_OWN_02_account_shows_the_evidence(world):
    beacon_user, _ = make_landlord("Bea", "Beacon Row Realty", verified=False)
    account = queries.landlord_account(beacon_user)
    assert not account.verified and account.badge == "Ownership not verified" and account.document is None
    assert account.reason == queries.NOT_VERIFIED[0] and account.next_step == queries.NOT_VERIFIED[1]
    assert account.caption == config.SIMULATED_OWNERSHIP_CAPTION and account.trust.steps[0].status == "pending"
    services.submit_ownership_document(beacon_user, **cast.F12_DEED.form())
    account = queries.landlord_account(beacon_user)
    assert account.reason.startswith("The document names Beacon Row Realty") and account.next_step
    assert account.document.status == "fail" and account.document.record_owner == "Elmwood Court Holdings LLC"
    assert account.trust.steps[0].status == "fail" and account.trust.steps[0].detail == account.reason
    services.submit_ownership_document(beacon_user, **cast.F12_AGREEMENT.form())
    account = queries.landlord_account(beacon_user)
    assert account.verified and account.badge == "Ownership verified · management agreement + city record (simulated)"
    assert account.document.file_name == "management_agreement_SAMPLE.svg" and account.document.parcel_id == "RP-02130-031"
    assert account.verified_at == config.DEMO_START and account.trust.passed
    # The owner step names the document that verified it (S7 review round 1), as the badge does.
    assert account.trust.steps[0].label == config.TRUST_OWNER_AGREEMENT_LABEL


# --- RT-OWN-03: staff review of a parcel the records don't hold -------------------------------


def test_RT_OWN_03_staff_review(world):
    beacon_user, beacon = make_landlord("Bea", "Beacon Row Realty", verified=False)
    hana = make_sublessor("Hana")
    listing_id = submit_listing(hana, beacon, place="Allston").data["listing_id"]
    pending = services.submit_ownership_document(beacon_user, "deed", "Beacon Row Realty", "RP-99999-001", "deed.pdf")
    assert not pending.ok and pending.data["check"] == "pending"
    assert pending.message == "We couldn't find parcel RP-99999-001 in city records."
    assert pending.next_step == "Staff will review it within one business day."
    [item] = [i for i in queries.staff_queue() if i.kind == "ownership_review"]
    assert item.open and item.kind_label == "Ownership review" and item.decided_by == "approve_reject"
    assert "Beacon Row Realty" in item.context and "RP-99999-001" in item.context
    assert queries.landlord_account(beacon_user).trust.steps[0].status == "pending"
    # While it waits, a second document is refused; Clear and Confirm fraud don't apply to it.
    again = services.submit_ownership_document(beacon_user, **cast.F12_AGREEMENT.form())
    assert not again.ok and again.message == "Your last document is waiting for staff review."
    for wrong in (services.clear_staff_item, services.confirm_fraud):
        refused = wrong(item.id)
        assert not refused.ok and refused.next_step == "Use Approve or Reject."
    # Approve verifies the account the same way a pass does, and unblocks the listing.
    approved = ok(services.approve_ownership_review(item.id))
    assert approved.data["moved_listings"] == 1
    with db.session_scope() as s:
        assert s.get(Landlord, beacon).account_verified and s.get(StaffItem, item.id).status == StaffItemStatus.APPROVED
    assert _listing(listing_id).status == ListingStatus.PENDING_LANDLORD
    assert queries.landlord_account(beacon_user).document.status == "pass"
    assert not services.approve_ownership_review(item.id).ok  # no longer open


def test_RT_OWN_03_staff_reject(world):
    beacon_user, beacon = make_landlord("Bea", "Beacon Row Realty", verified=False)
    services.submit_ownership_document(beacon_user, "deed", "Beacon Row Realty", "RP-99999-001", "deed.pdf")
    [item] = [i for i in queries.staff_queue() if i.kind == "ownership_review"]
    ok(services.reject_ownership_review(item.id))
    account = queries.landlord_account(beacon_user)
    assert not account.verified and account.document.status == "fail"
    assert account.reason == "Staff couldn't confirm that Beacon Row Realty owns parcel RP-99999-001." and account.next_step
    assert _events(EventKind.OWNERSHIP_REVIEWED)[-1].payload["notify"] == [beacon_user]
    # The landlord can try again with a matching document.
    assert services.submit_ownership_document(beacon_user, **cast.F12_AGREEMENT.form()).ok
    # Approve / Reject refuse an item that isn't an ownership review.
    flagged = submit_listing(make_sublessor("Riley"), world.northline[1], rent=500, place="Fenway")
    assert flagged.data["status"] == ListingStatus.FLAGGED
    [listing_flag] = [i for i in queries.staff_queue() if i.kind == "listing_flag"]
    refused = services.approve_ownership_review(listing_flag.id)
    assert not refused.ok and refused.next_step == "Use Clear or Confirm fraud."


# --- RT-TEN-01 / 02: the lease and the tenant confirmation (R-TRUST-05) -----------------------


def test_RT_TEN_01_lease_end(world):
    maya = make_sublessor("Mia")
    northline = world.northline[1]
    lease_end = MAYA_DATES[1] - timedelta(days=30)
    refused = submit_listing(maya, northline, lease_end=lease_end)
    assert not refused.ok
    assert refused.message == "Your sublet can't run past your lease (ends May 31, 2027)."
    assert refused.next_step == "Shorten the sublet or update your lease date."
    refused = submit_listing(maya, northline, lease_end=None)
    assert not refused.ok and refused.message == "Add the date your lease ends." and refused.next_step
    refused = submit_listing(maya, northline, lease_file_name=None)
    assert not refused.ok and refused.message.startswith("Attach your lease") and refused.next_step
    with db.session_scope() as s:
        assert not list(s.exec(select(Listing).where(Listing.sublessor_id == maya)))
    # Ending exactly on the lease's last day is fine.
    made = ok(submit_listing(maya, northline, lease_end=MAYA_DATES[1]))
    listing = _listing(made.data["listing_id"])
    assert listing.lease_on_file and listing.lease_end == MAYA_DATES[1] and listing.tenant_confirmed_at is None


def test_RT_TEN_01_cast_and_pool_leases_back_their_sublets():
    for facts in cast.LISTINGS:
        assert facts.lease_end >= facts.end and facts.lease_end.month == 8 and facts.lease_end.day == 31
        form = facts.form()
        assert form["lease_end"] == facts.lease_end and form["lease_file_name"] == cast.LEASE_SAMPLE_FILE
    assert cast.lease_end_for(date(2027, 8, 31)) == date(2027, 8, 31)
    assert cast.lease_end_for(date(2027, 9, 1)) == date(2028, 8, 31)


def test_RT_TEN_02_tenant_confirmed_on_approval(world):
    hana = make_sublessor("Hana")
    submitted = ok(submit_listing(hana, world.northline[1], place="Allston"))
    listing_id = submitted.data["listing_id"]
    view = queries.listing_view(listing_id)
    assert [s.status for s in view.trust.steps] == ["pass", "pending", "pass"]
    assert view.trust.steps[1].detail == "Lease on file; waiting for Northline Properties to confirm the tenant."
    [item] = [i for i in queries.landlord_queue(world.northline[0]) if i.listing.id == listing_id]
    assert item.tenant_confirmation == "Approving confirms Hana is your current tenant."
    assert item.listing.lease_on_file and item.listing.lease_end == cast.lease_end_for(MAYA_DATES[1])
    ok(services.landlord_decide_listing(item.approval_id, world.northline[0], approve=True))
    listing = _listing(listing_id)
    assert listing.status == ListingStatus.LIVE and listing.tenant_confirmed_at == config.DEMO_START
    assert _events(EventKind.LISTING_APPROVED)[-1].payload["tenant_confirmed"] is True
    view = queries.listing_view(listing_id)
    assert view.trust.passed and view.trust.steps[1].detail == "Confirmed by Northline Properties on Dec 8, 2026."
    card = next(c for c in matching.subletter_deck(world.leo).cards if c.listing_id == listing_id)
    assert [s.key for s in card.trust.steps] == ["owner", "tenant"] and card.trust.passed


def test_RT_TEN_02_not_a_current_tenant(world):
    assert "Not a current tenant of this unit" in config.LANDLORD_REJECT_REASONS
    hana = make_sublessor("Hana")
    submitted = ok(submit_listing(hana, world.northline[1], place="Allston"))
    ok(services.landlord_decide_listing(submitted.data["approval_id"], world.northline[0], approve=False,
                                        reason="Not a current tenant of this unit"))
    view = queries.listing_view(submitted.data["listing_id"])
    assert view.status == ListingStatus.REJECTED and view.tenant_confirmed_at is None
    assert view.headline == "Northline Properties rejected your listing: Not a current tenant of this unit."
    assert view.trust.steps[1].status == "fail"
    # Rejected for another reason: the tenant step stays open and says why.
    other = ok(submit_listing(make_sublessor("Iris"), world.northline[1], place="Fenway"))
    ok(services.landlord_decide_listing(other.data["approval_id"], world.northline[0], approve=False,
                                        reason="Unit not available"))
    step = queries.listing_view(other.data["listing_id"]).trust.steps[1]
    assert (step.status, step.detail) == ("pending", "Not confirmed: Northline Properties rejected the listing.")


# --- The chain's other steps, and the uploads folder ------------------------------------------


def test_trust_chain_steps(world):
    deck = matching.sublessor_deck(world.maya_listing)
    assert deck.cards and all([s.key for s in c.trust.steps] == ["student"] and c.trust.passed for c in deck.cards)
    assert trust.student_step(None).status == "pending"
    assert trust.owner_step(None, None).status == "pending"
    labels = [s.label for s in queries.listing_view(world.maya_listing).trust.steps]
    assert labels == list(config.TRUST_STEP_LABELS.values())


def test_reset_command_clears_the_uploads(seeded, tmp_path, monkeypatch):
    """Every reset deletes the uploads (web/CLAUDE.md 3.1): `python -m seed.reset` too."""
    from seed import reset

    folder = tmp_path / "uploads"
    folder.mkdir()
    monkeypatch.setenv(config.UPLOADS_DIR_ENV, str(folder))
    upload = folder / ("b" * 32 + ".png")
    upload.write_bytes(b"png")
    assert reset.main(["--scenario", "F12_LANDLORD_OWNERSHIP"]) == 0
    assert not upload.exists()


def test_scenario_load_clears_only_upload_files(tmp_path, monkeypatch):
    folder = tmp_path / "uploads"
    folder.mkdir()
    monkeypatch.setenv(config.UPLOADS_DIR_ENV, str(folder))
    upload = folder / ("a" * 32 + ".pdf")
    upload.write_bytes(b"%PDF-1.4")
    keep = folder / "notes.txt"
    keep.write_text("not an upload")
    assert services.uploads_dir() == folder
    assert services.clear_uploads() == 1
    assert not upload.exists() and keep.exists()
    assert services.is_upload_name("0123456789abcdef0123456789abcdef.svg")
    assert not services.is_upload_name("../0123456789abcdef0123456789abcdef.svg")


def test_blocked_listing_without_a_landlord_says_what_to_do(world):
    blocked = submit_listing(make_sublessor("Hana"), None, place="Allston")
    assert not blocked.ok and blocked.next_step == "Pick your landlord on the listing form and submit the room again."
    assert queries.listing_view(blocked.data["listing_id"]).next_step == blocked.next_step
