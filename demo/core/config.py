"""Every constant the demo uses (CLAUDE.md section 19: no magic numbers in views or services).

Grouped by the CLAUDE.md section that defines each value. Values marked [placeholder] are not
final and wait on the team's survey. Hidden generator preferences do NOT live here: they are in
`ml/generator_config.py`, which only the generator imports (section 12.2).
"""

from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import NamedTuple

# --- Paths (sections 4 and 6) -----------------------------------------------------------------

DEMO_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = DEMO_DIR.parent

DB_PATH = DEMO_DIR / "demo.db"
DB_PATH_ENV = "DEMO_DB_PATH"  # environment variable that overrides DB_PATH (used by tests)
SQLITE_BUSY_TIMEOUT_MS = 5000  # wait this long for another window's write lock

# Frozen scraped snapshot (section 6.1). Never point this at data/processed/.
LISTINGS_SNAPSHOT = DEMO_DIR / "data_frozen" / "listings_2026-12-01.csv"
LISTINGS_SNAPSHOT_SHA256 = "9859760420c2a705f113ad649d9184014180a9e67c69fdee580d9ffd1d6e3d08"
DATA_DICTIONARY = DEMO_DIR / "data_frozen" / "data_dictionary_2026-12-01.csv"

# Public reference data (section 6.2), read-only.
REFERENCE_DIR = REPO_DIR / "data" / "reference"
MBTA_STATIONS_CSV = REFERENCE_DIR / "mbta_stations.csv"
CAMPUSES_CSV = REFERENCE_DIR / "campuses.csv"
ZCTA_CENTROIDS_CSV = REFERENCE_DIR / "zcta_centroids.csv"
ZORI_CSV = REFERENCE_DIR / "zori_boston.csv"
WORK_AREAS_CSV = DEMO_DIR / "assets" / "work_areas.csv"
ZIP_NAMES_CSV = DEMO_DIR / "assets" / "zip_names.csv"  # names for ZIPs with no labeled room
# Fictional stand-in for city assessing and registry records (web/CLAUDE.md 3.1, R-TRUST-04).
PROPERTY_RECORDS_CSV = DEMO_DIR / "assets" / "property_records.csv"
# Uploaded ownership documents (web/CLAUDE.md 3.1): stored only so the landlord window can say
# "Document on file", never served back. A scenario load empties the folder. Tests point it at a
# temporary folder through UPLOADS_DIR_ENV.
UPLOADS_DIR = REPO_DIR / "web" / "api" / "uploads"
UPLOADS_DIR_ENV = "ROOMR_UPLOADS_DIR"

# Generated training data and trained models (sections 12.2 to 12.5).
ML_DATA_DIR = DEMO_DIR / "ml" / "data"
MODELS_DIR = DEMO_DIR / "models"
CONTENT_A_MODEL = MODELS_DIR / "content_a.txt"
CONTENT_B_MODEL = MODELS_DIR / "content_b.txt"
BASELINE_LR_MODEL = MODELS_DIR / "baseline_lr.joblib"
CF_CALIBRATION = MODELS_DIR / "cf_calibration.json"
MODEL_CARD = MODELS_DIR / "model_card.json"

# --- Seed and demo clock (sections 5 and 15.2) -------------------------------------------------

SEED = 4604
DEMO_START = datetime(2026, 12, 8, 9, 0)  # naive Boston local time (section 8)

# --- Money (sections 1 and 7) -----------------------------------------------------------------

FEE_USD = 49  # [placeholder] flat sublessor fee, charged only when a sublet is confirmed
DEPOSIT_MONTHS = 1  # [placeholder] deposit = one month's rent

# --- Trust and verification (sections 9 and 10) -----------------------------------------------

MAX_VERIFY_TRIES = 3  # R-TRUST-02: the third failed school-email check locks the account
SCHOOL_EMAIL_SUFFIX = ".edu"
NON_SCHOOL_DEMO_DOMAIN = "example.com"  # reserved domain for non-school demo emails
# School shown on a profile, from the email's domain (fictional demo addresses at real schools).
SCHOOL_NAMES = {
    "northeastern.edu": "Northeastern University",
    "bu.edu": "Boston University",
    "bc.edu": "Boston College",
    "drexel.edu": "Drexel University",
    "tufts.edu": "Tufts University",
    "suffolk.edu": "Suffolk University",
    "harvard.edu": "Harvard University",
    "mit.edu": "MIT",
    "umb.edu": "UMass Boston",
    "emerson.edu": "Emerson College",
}
LANDLORD_REMINDER_HOURS = 48  # R-TRUST-03
LANDLORD_TIMEOUT_HOURS = 72  # R-TRUST-03

# Landlord ownership verification (R-TRUST-04, web/CLAUDE.md 3.1). Nothing is parsed and nothing
# goes online: the typed fields are matched against PROPERTY_RECORDS_CSV.
OWNERSHIP_DOC_KINDS = {"deed": "Deed", "management_agreement": "Management agreement"}
OWNERSHIP_MAX_BYTES = 5 * 1024 * 1024  # "max 5 MB"
OWNERSHIP_CONTENT_TYPES = {  # accepted upload types -> the stored file's extension
    "application/pdf": "pdf",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/svg+xml": "svg",
}
OWNERSHIP_NAME_SUFFIXES = ("llc", "inc")  # ignored when owner names are compared
SIMULATED_OWNERSHIP_CAPTION = ("In production: deed or management agreement, matched against city property "
                               "records (assessing and registry of deeds). Simulated here, offline.")
# Tenant confirmation (R-TRUST-05): pool rooms' leases end on the first Aug 31 on or after the
# sublet's end (Boston leases mostly run Sep 1 to Aug 31). No event: it is the starting state.
POOL_LEASE_END_MONTH_DAY = (8, 31)
# The trust chain (web/CLAUDE.md 3.2): the three steps shown wherever a listing or person is shown.
TRUST_STEP_LABELS = {
    "owner": "Owner verified (deed + city record)",
    "tenant": "Tenant confirmed by owner",
    "student": "Student verified",
}
# An owner step passed on a property manager's management agreement says so (S7 review round 1: the
# deed wording contradicted the account's own badge).
TRUST_OWNER_AGREEMENT_LABEL = "Owner verified (management agreement + city record)"
SIMULATED_TRUST_CAPTION = ("Simulated checks. In production: the owner's deed or management agreement matched "
                           "against city property records, the owner confirming the tenant, and a school-email "
                           "check. Here they run offline on fictional data.")

# --- Profile questions (section 7) ------------------------------------------------------------
# Ordinal questions are listed low to high, so the index distance is the 0-2 "diff" feature.

BEDTIME = ("before_11", "11_to_1", "after_1")
CLEANLINESS = ("relaxed", "average", "very_tidy")
GUESTS = ("rarely", "sometimes", "often")
NOISE = ("quiet", "some_noise", "lively")
SUBLETTER_SMOKING = ("no", "outside_only", "yes")
SUBLETTER_PETS = ("none", "has_pet")
HOUSEHOLD_PETS = ("no_pets", "pets_ok")
NEEDS_FURNISHED = ("yes", "no", "any")

# Questions both sides answer with the same choices.
SHARED_HABIT_QUESTIONS = {
    "bedtime": BEDTIME,
    "cleanliness": CLEANLINESS,
    "guests": GUESTS,
    "noise": NOISE,
}
# Every fixed question a subletter answers (stored in profile_answer).
SUBLETTER_QUESTIONS = {
    **SHARED_HABIT_QUESTIONS,
    "smoking": SUBLETTER_SMOKING,
    "pets": SUBLETTER_PETS,
}
# Default answers for the coverage test (section 16.3) and the Fill demo values buttons.
DEFAULT_SUBLETTER_ANSWERS = {
    "bedtime": "11_to_1",
    "cleanliness": "average",
    "guests": "sometimes",
    "noise": "some_noise",
    "smoking": "no",
    "pets": "none",
}

# --- Live audience profile (sections 7 and 14.3) ----------------------------------------------


class CoOpPeriod(NamedTuple):
    """One co-op period offered on the live form."""

    key: str
    label: str
    start: date
    end: date


CO_OP_PERIODS = (
    CoOpPeriod("spring_2027", "Jan 4 to Jun 26, 2027", date(2027, 1, 4), date(2027, 6, 26)),
    CoOpPeriod("summer_2027", "May 10 to Aug 20, 2027", date(2027, 5, 10), date(2027, 8, 20)),
    CoOpPeriod("fall_2027", "Jul 6 to Dec 18, 2027", date(2027, 7, 6), date(2027, 12, 18)),
)
BUDGET_MIN = 1000
BUDGET_MAX = 2200
BUDGET_STEP = 50
AUDIENCE_NAMES = ("Jamie", "Robin", "Casey", "Morgan", "Avery", "Quinn", "Rowan", "Skyler")
AUDIENCE_DEFAULT_EMAIL = "audience.demo@bu.edu"
LIVE_FORM_OFFERS_STEP_FREE = False  # decision B (2026-12-02): no step-free need on the live form

# --- Eligibility, scoring and decks (section 11) ----------------------------------------------

MIN_OVERLAP_FRAC = 0.6  # share of the subletter's requested days a listing must cover
RULE_WEIGHTS = {  # rule score used in "rules" mode (R-ML-01); each part scaled 0 to 1
    "date_overlap_frac": 0.35,
    "price_fit": 0.25,
    "commute_fit": 0.20,
    "habit_match": 0.20,
}
# How each rule-score part is scaled to 0-1 (section 11.2, step 2 decision 2).
RULE_PRICE_FULL_CREDIT_UNDER = 0.3  # price_fit = 1 at 30% or more under budget, 0 at budget
RULE_COMMUTE_BEST_MIN = 5  # commute_fit = 1 at this many minutes ...
RULE_COMMUTE_WORST_MIN = 90  # ... and 0 at this many
ORDINAL_MAX_DIFF = 2  # largest distance between two answers to a 3-choice question
DEFAULT_MODEL_MODE = "hybrid"  # the modes themselves are models.ModelMode
MODEL_MODE_LABELS = {  # shown on every deck as "Ranked by: {label}" (R-ML-01)
    "hybrid": "hybrid model",
    "content": "content model",
    "rules": "rules (model unavailable)",
}
MIN_REASONS = 2
MAX_REASONS = 3
MIN_WATCHOUTS = 1
MAX_WATCHOUTS = 2
LIKE_NOTE_MAX_CHARS = 140
PASS_REASONS = {
    "too_far": "Too far",
    "too_expensive": "Too expensive",
    "wrong_dates": "Wrong dates",
    "roommates": "Roommates",
    "other": "Other",
}
LANDLORD_REJECT_REASONS = (
    "Lease doesn't allow subletting",
    "Unit not available",
    "Subletter doesn't meet requirements",
    "Not a current tenant of this unit",  # R-TRUST-05: approving a listing confirms the tenant
    "Other",
)
LISTING_TEXT_MAX_CHARS = 500  # sublessor-written listing text (display-only, never a model input)
MESSAGE_MAX_CHARS = 500  # one chat message
# Reasons and watch-outs (section 11.5, step 5 decision 10): thresholds that decide whether a
# fact is favorable (a reason) or unfavorable (a watch-out). Percentages are rounded down.
WATCHOUT_COMMUTE_MIN = 30  # commute at or above this many minutes is a watch-out
PARTIAL_DATES_WATCHOUT_BELOW = 0.9  # date overlap / coverage below this share is a watch-out
BUDGET_WATCHOUT_RATIO = 0.9  # rent at or above this share of the budget is a watch-out
# Display labels for the fixed answers (section 7), used in reasons and on cards.
ANSWER_LABELS = {
    "bedtime": {"before_11": "before 11", "11_to_1": "11 to 1", "after_1": "after 1"},
    "cleanliness": {"relaxed": "relaxed", "average": "average", "very_tidy": "very tidy"},
    "guests": {"rarely": "rarely", "sometimes": "sometimes", "often": "often"},
    "noise": {"quiet": "quiet", "some_noise": "some noise", "lively": "lively"},
    "smoking": {"no": "non-smoker", "outside_only": "smokes outside only", "yes": "smoker"},
    "pets": {"none": "no pets", "has_pet": "has a pet"},
}
NOISE_BOTH = {  # favorable noise template: both sides gave the same answer
    "quiet": "Both prefer quiet",
    "some_noise": "Both fine with some noise",
    "lively": "Both like a lively home",
}
TOP_PICK_SETTING = "top_pick_{kind}_{id}"  # kind: subletter (user id) or listing (household)
# Users loaded from the generated users.csv carry persona_key "gen:<user_id>", so their demo
# swipes and their training swipes are the same CF user (section 12.4).
GENERATED_PERSONA_PREFIX = "gen:"
RESCORE_TARGET_MS = 300  # one deck re-score after a swipe should take less than this

# --- Collaborative filtering (sections 11.2, 11.5 and 12.4) ------------------------------------

CF_K = 10  # R-ML-03: CF weight w = n / (n + CF_K)
CF_SHRINK = 5  # similarity shrinkage: sim * n_co / (n_co + CF_SHRINK)
CF_PASS_WEIGHT = 0.5  # passes count against a listing at half the weight of likes
CF_REASON_MIN_WEIGHT = 0.2  # show "Because you liked..." only when w is at least this

# --- Contrast pair and coverage guarantee (sections 11.6 and 16.3) -----------------------------

CONTRAST_MIN_GAP = 0.30
# A real room (source "scraped") within this much of the top room's score is A, if the gap rule
# still holds for it (step 7 follow-up, team decision B2, 2026-12-03).
CONTRAST_REAL_A_WITHIN = 0.05
MIN_ELIGIBLE = 8
COVERAGE_RANDOM_HABIT_COMBOS = 200

# --- Commute estimate (section 11.3), always labeled "estimate" -------------------------------

WALK_ONLY_MAX_MI = 1.0
WALK_MIN_PER_MI = 20
STATION_WALK_MIN_PER_MI = 26  # same constant the scraped data uses
TRANSIT_WAIT_MIN = 5
TRANSIT_TRANSFER_MIN = 8  # every trip that uses the T (team decision 2026-12-02); walk-only trips get none
TRANSIT_MIN_PER_MI = 4
COMMUTE_MIN_MINUTES = 5
COMMUTE_MAX_MINUTES = 90

# --- Price reference and red flags (section 13) -----------------------------------------------

MIN_COMPS = 5
SMALL_SAMPLE_N = 10  # add "(small sample)" below this many comparables
COMP_RADIUS_MI = 1.0
BOSTON_AREA_LABEL = "the Boston area"  # widest comparable group: every usable row
# price_basis values that count as the room's own price, per room_type (section 13.1).
COMP_PRICE_BASIS = {
    "private_room": ("per_room", "per_bedroom"),
    "shared_room": ("per_room", "per_bedroom"),
    "entire_unit": ("whole_listing",),
}
EARTH_RADIUS_MI = 3958.8
PRICE_LOW_FRAC = 0.6  # R-FLAG-01: rent under 60% of the median is flagged
OFF_PLATFORM_PATTERNS = (  # R-FLAG-01 / R-PAY-01, matched case-insensitively
    r"\bvenmo\b",
    r"\bzelle\b",
    r"\bcash\s?app\b",
    r"\bwire\s+transfer\b",
    r"\be[-\s]?transfer\b",  # e-transfer, etransfer, e transfer
    r"\bwestern\s+union\b",
    r"\bgift\s?cards?\b",
    r"\bpaypal\s+friends\b",
    r"\bbitcoin\b",
    r"\bcrypto\b",
    r"\bsend\s+(?:me\s+|us\s+)?(?:the\s+|a\s+)?deposit\b",  # send (me/us) (the/a) deposit
    r"\bdeposit\s+first\b",
    # pay (the/a/your) (deposit) before (the) tour / you see / seeing / viewing
    r"\bpay\s+(?:the\s+|a\s+|your\s+)?(?:deposit\s+)?before\s+(?:the\s+)?(?:tour|you\s+see|seeing|viewing)\b",
)
OFF_PLATFORM_WARNING = "Only deposits paid here are protected. Never pay outside the platform."

# --- Scraped data handling (sections 3 and 6.1) -----------------------------------------------

SNAPSHOT_COLUMNS = (
    "listing_id", "source", "price_low", "price_basis", "room_type", "beds", "baths",
    "available_from", "available_to", "neighborhood", "city", "zip", "lat", "lon", "furnished",
    "laundry_in_unit", "private_bath", "elevator", "wheelchair_accessible", "parking",
    "air_conditioning", "pets_text", "pref_no_smoking", "pref_quiet", "pref_clean",
    "pref_no_parties", "landlord_approval_required", "nearest_mbta_station",
    "nearest_mbta_walk_min_est", "dist_northeastern_mi", "seen_date", "zori_zip_month",
    "is_active", "in_boston_area", "price_outlier", "dates_inconsistent", "possible_duplicate_of",
    "origin", "source_hosts",  # where a row was found (market aggregation, web/CLAUDE.md 3.3)
)
# Room facts where blank means "not stated" and is stored as False (section 6.1, R-ML-02).
BLANK_MEANS_FALSE = (
    "furnished", "laundry_in_unit", "private_bath", "elevator", "wheelchair_accessible",
    "parking", "air_conditioning",
)
# Stated preferences: blank means "not stated", not "no", so they stay nullable (section 6.1).
STATED_PREFERENCES = ("pref_no_smoking", "pref_quiet", "pref_clean", "pref_no_parties")
# Scraped columns that describe protected traits: never loaded into the demo database (section 3).
DROP_ON_LOAD = ("pref_gender", "roommate_gender", "lgbtq_friendly")
# Scraped columns that identify a real post: never shown in the app (R-DATA-01).
NEVER_SHOW_COLUMNS = ("address_street", "url", "title", "description", "craigslist_post_id")
# Protected traits (R-FAIR-01), as underscore-separated words. A column or feature whose name
# contains one of these word sequences is treated as a protected attribute in the tests.
PROTECTED_TERMS = (
    "age", "birth", "dob", "gender", "sex", "sexual_orientation", "lgbtq", "race", "racial",
    "ethnicity", "ethnic", "religion", "religious", "national_origin", "nationality",
    "citizenship", "disability", "disabled", "familial_status", "family_status", "marital",
    "pregnancy", "pregnant",
)

# --- Market aggregation: "Around Boston" (web/CLAUDE.md 3.3, R-AGG-01) -------------------------

SNAPSHOT_DATE = date(2026, 12, 1)  # the day the frozen snapshot was crawled (section 6.1)
# Live sources the scrapers crawled, in display order: key -> (name, short badge name, note).
# Craigslist rows are `source == "craigslist"`; a portal row lists every portal it was on in
# `source_hosts` (already merged across portals); archive rows are `origin == "wayback"`.
AGG_CRAIGSLIST = "craigslist"
AGG_ARCHIVE = "internet_archive"
AGG_LIVE_SOURCES = {
    AGG_CRAIGSLIST: ("Craigslist Boston", "Craigslist",
                     'Two searches: "sublets & temporary", and "rooms & shares" searched for "sublet".'),
    "aptsearch.northeastern.edu": ("Northeastern off-campus housing portal", "Northeastern portal",
                                   "University off-campus housing site, sublets section."),
    "offcampus.bu.edu": ("BU off-campus housing portal", "BU portal",
                         "University off-campus housing site, sublets section."),
    "offcampus.tufts.edu": ("Tufts off-campus housing portal", "Tufts portal",
                            "University off-campus housing site, sublets section."),
    "offcampushousing.bc.edu": ("Boston College off-campus housing portal", "Boston College portal",
                                "University off-campus housing site, sublets section."),
    "offcampushousing.suffolk.edu": ("Suffolk off-campus housing portal", "Suffolk portal",
                                     "University off-campus housing site, sublets section."),
    "offcampus.massart.edu": ("MassArt off-campus housing portal", "MassArt portal",
                              "University off-campus housing site, sublets section."),
    AGG_ARCHIVE: ("Internet Archive", "Internet Archive",
                  "Past listings from archived snapshots of the same sites; they set price history and "
                  "never appear in Around Boston, which shows active listings only."),
}
# Planned sources: shown as "Planned", never with listings (web 3.3). key -> (name, how).
AGG_PLANNED_SOURCES = {
    "reddit": ("Reddit (Boston-area housing communities)", "Through Reddit's official API."),
    "facebook": ("Facebook Marketplace and housing groups",
                 "Partnerships, and users pasting a link to their own post (Meta platforms don't allow scraping)."),
    "instagram": ("Instagram sublet accounts",
                  "Partnerships, and users pasting a link to their own post (Meta platforms don't allow scraping)."),
    "student_sites": ("Student-built sublet sites", "Partnerships with the sites' builders."),
}
AGG_PLANNED_NOTE = ("Meta platforms don't allow scraping, so Facebook and Instagram would come from partnerships "
                    "and from users pasting a link to their own post; Reddit through its official API.")
AGG_KEY_PREFIX = "ext-"  # opaque entry key: a hash, never the scraped post ID (R-DATA-01)
AGG_KEY_HEX = 12
AGG_UNVERIFIED_BADGE = "Unverified · not on Roomr"
AGG_REAL_FACTS_BADGE = "Real listing · room facts only"  # not synthetic: a real post, shown as facts
AGG_FIT_LABEL = "Fit on dates, price and commute only"  # never "match %" (R-ML-02)
AGG_FIT_PARTS = ("date_overlap_frac", "price_fit", "commute_fit")  # the rule score's known parts
AGG_PRICE_FLAG_CHIP = "Price far below area median: possible scam"
AGG_INVITE_SENT = "Invite sent: we'll let you know if they join"

# --- Listings pool and training data (sections 12.2 and 15.2) ----------------------------------

POOL_SIZE = 200
POOL_ROOMS_PER_PERIOD = (65, 70)  # min, max rooms assigned to each co-op period
POOL_LOW_PRICE_MAX = 1000
POOL_MIN_LOW_PRICE_ROOMS = 12  # per period, at or below POOL_LOW_PRICE_MAX
POOL_MID_PRICE_RANGE = (1000, 1400)  # exclusive low end, inclusive high end
POOL_MIN_MID_PRICE_ROOMS = 15  # per period, inside POOL_MID_PRICE_RANGE
SYNTHETIC_RENT_STEP = 25  # a synthetic top-up's minimum rent is rounded up to this (Part 0 A)
SYNTHETIC_PLACE_TRIES = 2000  # draws before a top-up gives up finding a place it can price
POOL_MAX_NEIGHBORHOOD_SHARE = 0.15
REDATE_JITTER_DAYS = 7  # re-dated rooms start up to 7 days early and end up to 7 days late
REAL_START_MAX_LEAD_DAYS = 14  # decision D: open-ended rooms keep a real start this close
N_TRAINING_SUBLETTERS = 300
MAX_CARDS_PER_SUBLETTER = 30
N_BACKGROUND_SUBLETTERS = 60
N_BACKGROUND_NOT_LIVE = 15  # pool rooms shown as filled or pending for realism

# --- Seed and scenario presets (section 15) ---------------------------------------------------

SCENARIO_LOAD_MAX_SECONDS = 2.0  # each preset loads in under this, from a warm process (section 15.4)
BACKGROUND_SWIPES_BEFORE_START = timedelta(days=7)  # background swipes are stamped from here, 1 min apart
# Suggested-persona setting values besides a user id (step 6 decision 3): open the sign-up form
# prefilled with that cast member's Fill demo values, or the New audience profile form.
SUGGEST_SIGNUP_PREFIX = "signup:"
SUGGEST_NEW_AUDIENCE = "new_audience"
# Demo Control's scenario loader (section 14.5): one line per preset in section 15.4, in its
# order. The keys are seed.scenarios.PRESETS (tests/test_seed.py checks they agree).
SCENARIOS = {
    "LIVE": "Live demo: base pool live, four opener listings waiting for Northline, no audience profile yet",
    "LIVE_BACKUP": "Live demo after L7: openers decided, audience profile Quinn with 8 swipes, contrast pair picked",
    "MAIN": "Scripted rehearsal: Maya and Leo not signed up yet (Fill demo values)",
    "AFTER_MATCH": "Maya and Leo matched, chat open",
    "F1_STUDENT_FAIL": "F1: Alex signs up with a non-school email",
    "F2_LANDLORD_REJECTS_LISTING": "F2: Maya's listing waiting for Northline, which rejects it",
    "F3_LANDLORD_TIMEOUT": "F3: Maya and Leo waiting for Northline, which never answers (+72 hours)",
    "F4_SCAM_LISTING": "F4: Riley's scam listing flagged, staff item open",
    "F5_SCAM_MESSAGE": "F5: Leo matched with Riley's second listing, chat open",
    "F6_UNVERIFIED_LANDLORD": "F6: Chris's listing under unverified Quick Keys",
    "F7_ROOMMATE_REJECTS": "F7: Maya and Leo proposed, roommate approvals pending",
    "F8_DOUBLE_BOOKING": "F8: Maya's room on hold for Leo; Jordan matched with Maya; Leo waiting on Noor's room",
    "F9_ONE_SIDED": "F9: Jordan has liked Maya's room",
    "F10_NO_MATCHES": "F10: Taylor with a $700 Back Bay request",
    "F11_MODEL_OFF": "F11: Leo's deck ready, to switch the ranking mode",
    "F12_LANDLORD_OWNERSHIP": "F12: Beacon Row Realty unverified, Hana's listing blocked until it verifies ownership",
}
# Jump to move-in / move-out (section 14.5) lands on the chosen deal's agreement start or end
# date at this time of day.
CLOCK_JUMP_TIME = time(9, 0)
# Model card page (section 14.5): the top factors shown per model, with plain feature names.
MODEL_CARD_TOP_FACTORS = 5
MODEL_CARD_MODELS = {
    "content_a": "Model A: does the subletter like the room?",
    "content_b": "Model B: does the household like the subletter?",
}
FEATURE_LABELS = {  # section 12.1 features, as the model card names them (short: chart axes cut at ~18 characters)
    "date_overlap_frac": "Their dates covered",
    "coverage_frac": "Sublet period taken",
    "price_ratio": "Rent / budget",
    "commute_min": "Commute minutes",
    "bedtime_match": "Same bedtime",
    "cleanliness_diff": "Tidiness difference",
    "guests_diff": "Guests difference",
    "noise_diff": "Noise difference",
    "smoking_conflict": "Smoking conflict",
    "pets_conflict": "Pets conflict",
    "furnished_match": "Furnished need met",
    "private_bath_match": "Private bath met",
    "laundry_in_unit": "In-unit laundry",
    "note_present": "Like had a note",
}

# --- Models and evaluation (sections 12.3 and 12.5) -------------------------------------------

LGBM_PARAMS = {
    "num_leaves": 15,
    "min_child_samples": 30,
    "learning_rate": 0.05,
    "n_estimators": 400,  # upper bound; early stopping on a validation split picks fewer
}
LGBM_FIXED_PARAMS = {  # deterministic training: two runs give identical boosters
    "objective": "binary",
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 1,
    "random_state": SEED,
    "verbose": -1,
}
TEST_FRACTION = 0.2  # GroupShuffleSplit 80/20 by person
VALIDATION_FRACTION = 0.2  # early-stopping split, carved from the training side only
EARLY_STOPPING_ROUNDS = 30
CF_CALIBRATION_FOLDS = 5  # CF calibration: folds of training subletters, scored on the others
PRECISION_AT = 5
LEARNING_CURVE_K = (0, 5, 10, 15)
HYBRID_TABLE_K = 10  # the comparison table's hybrid row reveals this many swipes
# Every method ranks the same cards: each held-out subletter's swipes after the largest k, for
# subletters with at least max(k) + PRECISION_AT swipes (step 4 decision 4, 2026-12-02).
EVAL_FROM_SEQ = max(LEARNING_CURVE_K) + 1
EVAL_MIN_SWIPES = max(LEARNING_CURVE_K) + PRECISION_AT
CONTENT_MIN_AUC_GAIN = 0.1  # content model AUC must beat random (0.5) by at least this
# Non-inferiority (step 5 decision 1): hybrid at k = HYBRID_TABLE_K may trail content-only by at
# most this many standard errors of the paired per-user difference.
HYBRID_NONINFERIORITY_SES = 2

# --- UI (section 14) --------------------------------------------------------------------------

SYNTHETIC_BADGE = "Synthetic"  # every synthetic user and listing (R-DATA-02)
SYNTHETIC_REAL_FACTS_BADGE = "Synthetic · real room facts"  # listings with source="scraped"
LIVE_REFRESH = "2s"  # st.fragment(run_every=...) for panels showing other windows' actions
