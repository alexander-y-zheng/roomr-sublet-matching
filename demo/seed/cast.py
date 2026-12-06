"""The named cast for the scenario presets (CLAUDE.md section 15.1). All fictional, all synthetic.

Every fact a preset or a "Fill demo values" button needs lives here, so the presets
(seed/scenarios.py) and the step 7 forms use the same numbers. Facts section 15.1 doesn't state
were chosen in the step 6 plan (TRACE.md, step 6 decision 4) and checked against the real pool:
- Maya's room is furnished, with no in-unit laundry (so her card keeps one true watch-out);
- every listing here except Riley's studio passes the price check (R-FLAG-01), and the studio
  fails it on both counts (price and off-platform payment);
- Maya's room is Leo's top pick, and Leo tops Maya's Likes you above Jordan (TC-MATCH-02).
Cast listings use their ZIP's centroid for coordinates (no hand-typed coordinates).

Trust chain (web/CLAUDE.md 3.1-3.2): each landlord's ownership document is here (Northline's deed,
Harbor Gate's management agreement, Quick Keys' deed naming the wrong owner; Beacon Row has none
until F12), matching rows of `assets/property_records.csv`. Every cast listing carries its lease:
the sample lease file and a lease end on the first Aug 31 after the sublet ends (R-TRUST-05).
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from core import config
from core.models import RoomType

# --- People -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class OwnershipFacts:
    """An ownership document as the landlord types it from the paper (R-TRUST-04)."""

    kind: str  # "deed" or "management_agreement"
    owner_name: str  # the owner named on the document
    parcel_id: str
    file_name: str  # the sample file in web/client/public/samples/ (or a seeded document's name)

    def form(self) -> dict[str, str]:
        """Keyword arguments for services.submit_ownership_document (and the Verify ownership form)."""
        return dict(kind=self.kind, owner_name=self.owner_name, parcel_id=self.parcel_id, file_name=self.file_name)


@dataclass(frozen=True)
class LandlordFacts:
    key: str  # persona_key
    person: str  # first name of the landlord's contact (fictional)
    company: str  # fictional company
    verified: bool  # what its seeded document gives: a pass verifies the account (R-TRUST-04)
    document: OwnershipFacts | None = None  # submitted when a scenario loads


@dataclass(frozen=True)
class PersonFacts:
    key: str  # persona_key
    name: str  # first name only (R-PRIV-01)
    email: str


@dataclass(frozen=True)
class SubletterFacts:
    key: str
    name: str
    email: str
    answers: dict[str, str]
    start: date
    end: date
    budget: int
    work_area: str  # a key of assets/work_areas.csv
    needs_furnished: str = "any"
    wants_private_bath: bool = False
    needs_step_free: bool = False
    note: str | None = None  # the note Leo leaves with his like (section 11.4)


NORTHLINE = LandlordFacts("northline", "Nadia", "Northline Properties", verified=True,
                          document=OwnershipFacts("deed", "Northline Properties LLC", "RP-02120-014",
                                                  "northline_deed_SAMPLE.pdf"))
HARBOR_GATE = LandlordFacts(  # a property manager: the record owner is Harbor Gate Holdings LLC
    "harbor_gate", "Dana", "Harbor Gate Rentals", verified=True,
    document=OwnershipFacts("management_agreement", "Harbor Gate Holdings LLC", "RP-02116-003",
                            "harbor_gate_management_agreement_SAMPLE.pdf"))
QUICK_KEYS = LandlordFacts(  # its deed names an LLC the records don't list for that parcel (F6)
    "quick_keys", "Quincy", "Quick Keys Management", verified=False,
    document=OwnershipFacts("deed", "Quick Keys Holdings LLC", "RP-02134-022", "quick_keys_deed_SAMPLE.pdf"))
BEACON_ROW = LandlordFacts("beacon_row", "Bea", "Beacon Row Realty", verified=False)  # F12: no document yet
LANDLORDS = (NORTHLINE, HARBOR_GATE, QUICK_KEYS, BEACON_ROW)
# F12's two attempts in the landlord window (Fill demo values): Beacon Row sold the building to
# Elmwood Court Holdings LLC and now manages it, so its old deed fails and the management
# agreement signed by the record owner passes (web/CLAUDE.md 3.1). The files are the samples.
F12_DEED = OwnershipFacts("deed", "Beacon Row Realty", "RP-02130-031", "deed_SAMPLE.svg")
F12_AGREEMENT = OwnershipFacts("management_agreement", "Elmwood Court Holdings LLC", "RP-02130-031",
                               "management_agreement_SAMPLE.svg")
LEASE_SAMPLE_FILE = "lease_SAMPLE.svg"  # Fill demo values attaches it (R-TRUST-05)
STAFF = PersonFacts("staff", "Pat", f"pat@{config.NON_SCHOOL_DEMO_DOMAIN}")  # the admin persona

MAYA = PersonFacts("maya", "Maya", "maya.demo@northeastern.edu")
RILEY = PersonFacts("riley", "Riley", "riley.demo@suffolk.edu")
CHRIS = PersonFacts("chris", "Chris", "chris.demo@bc.edu")
NOOR = PersonFacts("noor", "Noor", "noor.demo@northeastern.edu")  # Leo's second room (F8)
ELENA = PersonFacts("elena", "Elena", "elena.demo@northeastern.edu")  # the F10 Add listing room
HANA = PersonFacts("hana", "Hana", "hana.demo@northeastern.edu")  # F12: her room waits on Beacon Row
AVA = PersonFacts("ava", "Ava", "ava.demo@northeastern.edu")  # openers (section 15.3)
BEN = PersonFacts("ben", "Ben", "ben.demo@northeastern.edu")
CARMEN = PersonFacts("carmen", "Carmen", "carmen.demo@northeastern.edu")
DEV = PersonFacts("dev", "Dev", "dev.demo@northeastern.edu")
SUBLESSORS = (MAYA, RILEY, CHRIS, NOOR, ELENA, AVA, BEN, CARMEN, DEV, HANA)

SPRING, SUMMER, FALL = ((p.start, p.end) for p in config.CO_OP_PERIODS)

MAYA_ANSWERS = dict(bedtime="11_to_1", cleanliness="very_tidy", guests="sometimes", noise="quiet",
                    smoking="no", pets="none")  # Leo's answers match Maya's household (section 15.1)

LEO = SubletterFacts("leo", "Leo", "leo.demo@drexel.edu", dict(MAYA_ANSWERS), date(2027, 1, 3), date(2027, 6, 30),
                     1300, "kendall_square", note="Quiet, tidy, on co-op at a biotech.")
JORDAN = SubletterFacts("jordan", "Jordan", "jordan.demo@bu.edu",
                        dict(bedtime="before_11", cleanliness="average", guests="sometimes", noise="some_noise",
                             smoking="no", pets="none"),
                        *SPRING, 1250, "longwood")  # fits Maya's room, scores lower than Leo
TAYLOR = SubletterFacts("taylor", "Taylor", "taylor.demo@tufts.edu", dict(config.DEFAULT_SUBLETTER_ANSWERS),
                        *SPRING, 700, "back_bay")  # no room is that cheap: "No rooms match yet."
ALEX = SubletterFacts("alex", "Alex", f"alex@{config.NON_SCHOOL_DEMO_DOMAIN}", dict(config.DEFAULT_SUBLETTER_ANSWERS),
                      *SPRING, 1200, "downtown")  # fails the student check (F1)
SUBLETTERS = (LEO, JORDAN, TAYLOR, ALEX)

# The live audience profile in LIVE_BACKUP (section 15.4): default answers and a cell of the
# default-answer grid (section 16.3), so the contrast gap is at least CONTRAST_MIN_GAP.
QUINN = dict(display_name="Quinn", email=config.AUDIENCE_DEFAULT_EMAIL, period_key=config.CO_OP_PERIODS[0].key, budget=1300,
             work_area="kendall_square", answers=dict(config.DEFAULT_SUBLETTER_ANSWERS), needs_furnished="any",
             wants_private_bath=False)
# Quinn's 8 swipes in LIVE_BACKUP, each on the top card of the re-ranked deck: L = like, P = pass.
LIVE_BACKUP_SWIPES = "LLPLPLLP"

# --- Listings ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ListingFacts:
    key: str
    sublessor: str  # persona_key
    landlord: str  # persona_key
    neighborhood: str
    zip_code: str
    rent: int
    start: date
    end: date
    household: dict[str, Any]
    roommates: tuple[str, ...]
    room_type: str = RoomType.PRIVATE_ROOM.value
    beds: int | None = None
    furnished: bool = False
    laundry_in_unit: bool = False
    private_bath: bool = False
    step_free: bool = False
    elevator: bool = False
    listing_text: str | None = None

    @property
    def lease_end(self) -> date:
        """R-TRUST-05: the lease runs to the first Aug 31 on or after the sublet's end."""
        return lease_end_for(self.end)

    def form(self) -> dict[str, Any]:
        """Keyword arguments for services.create_listing (also the sublessor form's demo values)."""
        return dict(neighborhood=self.neighborhood, rent=self.rent, start_date=self.start, end_date=self.end,
                    household=dict(self.household), roommate_names=list(self.roommates), room_type=self.room_type,
                    zip_code=self.zip_code, beds=self.beds, furnished=self.furnished,
                    laundry_in_unit=self.laundry_in_unit, private_bath=self.private_bath, step_free=self.step_free,
                    elevator=self.elevator, listing_text=self.listing_text, lease_end=self.lease_end,
                    lease_file_name=LEASE_SAMPLE_FILE)


def lease_end_for(end: date) -> date:
    """The first Aug 31 on or after `end` (Boston leases mostly run Sep 1 to Aug 31)."""
    month, day = config.POOL_LEASE_END_MONTH_DAY
    candidate = date(end.year, month, day)
    return candidate if candidate >= end else date(end.year + 1, month, day)


def _household(bedtime: str, cleanliness: str, guests: str, noise: str, smoking_ok: bool, pets_ok: bool) -> dict:
    return dict(bedtime=bedtime, cleanliness=cleanliness, guests=guests, noise=noise, smoking_ok=smoking_ok,
                pets_ok=pets_ok)


QUIET_TIDY = _household("11_to_1", "very_tidy", "sometimes", "quiet", False, False)  # Maya's (section 15.1)
LIVELY = _household("after_1", "relaxed", "often", "lively", True, True)
EARLY_QUIET = _household("before_11", "very_tidy", "rarely", "quiet", False, True)
MIDDLE = _household("11_to_1", "average", "sometimes", "some_noise", False, False)

MAYA_ROOM = ListingFacts("maya_room", "maya", "northline", "Mission Hill", "02120", 1150, date(2027, 1, 2),
                         date(2027, 6, 30), QUIET_TIDY, ("Priya", "Sam"), beds=3, furnished=True)
RILEY_STUDIO = ListingFacts(  # the planted scam: 74% under the median, and off-platform payment
    "riley_studio", "riley", "harbor_gate", "Back Bay", "02116", 650, *SPRING, MIDDLE, (),
    room_type=RoomType.ENTIRE_UNIT.value, furnished=True, listing_text="Zelle the deposit to hold it")
RILEY_ROOM = ListingFacts("riley_room", "riley", "harbor_gate", "Fenway", "02215", 1150, *SPRING, MIDDLE,
                          ("Theo", "Wren"), beds=3, furnished=True)  # unflagged (F5)
CHRIS_ROOM = ListingFacts("chris_room", "chris", "quick_keys", "Allston", "02134", 1100, *SPRING, MIDDLE,
                          ("Jae",), beds=2)  # blocked: unverified landlord (F6)
NOOR_ROOM = ListingFacts("noor_room", "noor", "northline", "Brighton", "02135", 1200, date(2027, 1, 2),
                         date(2027, 6, 30), LIVELY, ("Ines", "Omar"), beds=3)  # Leo's second match (F8)
ADD_LISTING_ROOM = ListingFacts(  # admin "Add listing" in F10: fits Taylor's $700 and passes the price check
    "add_listing_room", "elena", "harbor_gate", "West Medford", "02155", 700, *SPRING, MIDDLE, ("Lior",), beds=2)
HANA_ROOM = ListingFacts(  # F12: blocked under Beacon Row until it verifies ownership; fits Leo once live
    "hana_room", "hana", "beacon_row", "Jamaica Plain", "02130", 1200, date(2027, 1, 2), date(2027, 6, 30),
    QUIET_TIDY, ("Ivy",), beds=2, furnished=True)

# The four live opener listings (section 15.3), all under Northline, spread across
# neighborhoods, prices, periods and household habits. Dev's is rejected on stage (L1).
OPENER_REJECT_REASON = "Lease doesn't allow subletting"
OPENERS = (
    ListingFacts("opener_ava", "ava", "northline", "Allston", "02134", 1050, *SPRING, LIVELY, ("Kai", "Lena"),
                 beds=3, furnished=True),
    ListingFacts("opener_ben", "ben", "northline", "Jamaica Plain", "02130", 1300, *SUMMER, EARLY_QUIET,
                 ("Mira",), beds=2, laundry_in_unit=True),
    ListingFacts("opener_carmen", "carmen", "northline", "Somerville", "02144", 1550, *FALL, MIDDLE,
                 ("Rafa", "June"), beds=3, furnished=True, laundry_in_unit=True),
    ListingFacts("opener_dev", "dev", "northline", "South End", "02118", 1450, *SPRING, MIDDLE, ("Tess", "Ola"),
                 beds=3, listing_text="Lease requires owner consent; not confirmed"),
)
LISTINGS = (MAYA_ROOM, RILEY_STUDIO, RILEY_ROOM, CHRIS_ROOM, NOOR_ROOM, ADD_LISTING_ROOM, HANA_ROOM, *OPENERS)

# --- Fill demo values (section 14.1) ----------------------------------------------------------

AFTER_MATCH_CHAT = (  # (sender persona, text)
    ("leo", "Hi Maya! The room looks great. Is a Jan 3 move-in OK?"),
    ("maya", "Hi Leo, Jan 3 works. Priya and Sam are happy to meet you on a call first."),
)
F5_OPENING_MESSAGE = ("leo", "Hi Riley, is the Fenway room still available for the spring?")
F5_SCAM_MESSAGE = "Zelle me the deposit to hold it"  # Riley sends this on stage (F5)


@dataclass(frozen=True)
class DemoValues:
    """What each form's "Fill demo values" button puts in (step 7 reads this)."""

    signup: dict[str, dict[str, str]] = field(default_factory=dict)  # persona -> name, email
    retry_email: dict[str, str] = field(default_factory=dict)  # persona -> school email for a retry
    request: dict[str, dict[str, Any]] = field(default_factory=dict)  # subletter persona -> request form
    answers: dict[str, dict[str, str]] = field(default_factory=dict)
    listing: dict[str, dict[str, Any]] = field(default_factory=dict)  # sublessor persona -> listing form
    like_note: dict[str, str] = field(default_factory=dict)
    audience: dict[str, Any] = field(default_factory=dict)  # New audience profile form
    audience_bad_email: str = f"audience.demo@{config.NON_SCHOOL_DEMO_DOMAIN}"  # shows the failed check (L2)
    landlord_reject_reason: str = OPENER_REJECT_REASON
    chat: dict[str, str] = field(default_factory=dict)  # persona -> a message to send
    # Landlord persona -> the Verify ownership form's attempts in order (F12: the deed that fails,
    # then the management agreement that passes; web/CLAUDE.md 3.1).
    ownership: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    lease_file_name: str = LEASE_SAMPLE_FILE


def _request(f: SubletterFacts) -> dict[str, Any]:
    return dict(start_date=f.start, end_date=f.end, budget=f.budget, work_area=f.work_area,
                needs_furnished=f.needs_furnished, wants_private_bath=f.wants_private_bath,
                needs_step_free=f.needs_step_free)


DEMO_VALUES = DemoValues(
    signup={p.key: {"name": p.name, "email": p.email} for p in (*SUBLESSORS, *SUBLETTERS)},
    retry_email={},  # F1: Alex's retry keeps his own non-school address, so two clicks lock it (step 9)
    request={f.key: _request(f) for f in SUBLETTERS},
    answers={f.key: dict(f.answers) for f in SUBLETTERS},
    listing={**{l.sublessor: l.form() for l in (MAYA_ROOM, CHRIS_ROOM, NOOR_ROOM, HANA_ROOM)},
             "admin_add_listing": ADD_LISTING_ROOM.form()},
    like_note={"leo": LEO.note or ""},
    audience={k: v for k, v in QUINN.items()},
    chat={"riley": F5_SCAM_MESSAGE, "leo": AFTER_MATCH_CHAT[0][1], "maya": AFTER_MATCH_CHAT[1][1]},
    ownership={BEACON_ROW.key: [F12_DEED.form(), F12_AGREEMENT.form()]},
)


def listing(key: str) -> ListingFacts:
    return next(l for l in LISTINGS if l.key == key)


def subletter(key: str) -> SubletterFacts:
    return next(f for f in SUBLETTERS if f.key == key)


def sublessor(key: str) -> PersonFacts:
    return next(p for p in SUBLESSORS if p.key == key)


def landlord(key: str) -> LandlordFacts:
    return next(l for l in LANDLORDS if l.key == key)
