"""Hidden preferences for the synthetic training data (CLAUDE.md section 12.2, step 4).

ONLY ml/generate_training_data.py imports this module (a test enforces it). The models in step 4
must recover these preferences from swipes alone, without seeing them. Nothing here is written to
the generated CSVs; ml/DATA_CARD.md lists every value so the data can be explained.

Utilities are on the logit scale: a person likes a card when
    utility + offset + Logistic(0, 1) noise > 0.
Penalties are written as positive numbers and subtracted.
"""

from typing import NamedTuple

# --- Answer distributions (section 7) ---------------------------------------------------------

SUBLETTER_ANSWER_WEIGHTS: dict[str, dict[str, float]] = {
    "bedtime": {"before_11": 0.25, "11_to_1": 0.50, "after_1": 0.25},
    "cleanliness": {"relaxed": 0.20, "average": 0.50, "very_tidy": 0.30},
    "guests": {"rarely": 0.35, "sometimes": 0.50, "often": 0.15},
    "noise": {"quiet": 0.35, "some_noise": 0.50, "lively": 0.15},
    "smoking": {"no": 0.85, "outside_only": 0.10, "yes": 0.05},
    "pets": {"none": 0.88, "has_pet": 0.12},
}
# Households lean later to bed than subletters (section 12.2 step 2). Stated scraped preferences
# override these (pref_quiet -> quiet, pref_clean -> very_tidy, pref_no_smoking -> no smoking,
# pref_no_parties -> guests rarely, pets_text allowed / not_allowed).
HOUSEHOLD_ANSWER_WEIGHTS: dict[str, dict[str, float]] = {
    "bedtime": {"before_11": 0.20, "11_to_1": 0.45, "after_1": 0.35},
    "cleanliness": {"relaxed": 0.25, "average": 0.50, "very_tidy": 0.25},
    "guests": {"rarely": 0.25, "sometimes": 0.55, "often": 0.20},
    "noise": {"quiet": 0.30, "some_noise": 0.50, "lively": 0.20},
}
HOUSEHOLD_SMOKING_OK_P = 0.10
HOUSEHOLD_PETS_OK_P = 0.30
# Smoking-and-pets-friendly households (team decision, step 5 option (a), 2026-12-03): after the
# draws above, each co-op period x price band (<= $1,000, $1,000-1,400, above) gets at least this
# many live rooms whose household allows both smoking and pets, so a smoker or pet owner on the
# live form still has a strong match (section 16.3). Only households whose scrape states neither
# "no smoking" nor "no pets" are changed, picked with the seed.
SMOKING_PETS_HOUSEHOLDS_PER_BAND = 3
# Synthetic top-up for the contrast-gap half of section 16.3 (team: "whatever gives the best demo",
# 2026-12-03, option (iii)): this many synthetic rooms per period, at or below POOL_LOW_PRICE_MAX,
# covering the whole period, priced at or above 60% of their place's median (Part 0 A). Facts come
# from a scraped candidate (section 12.2 "synthetic top-up only if needed"); no real room is removed.
# No count makes every seeded cell pass (each regeneration retrains the models, which moves the
# gaps), so the counts were chosen by regenerating, retraining and scoring 2,000 fresh random answer
# sets: after Part 0 A, 8 / 6 / 4 cut the share missing the gap from 2.5% to 1.1% and keep the
# default-answer grid at 0.38 or more (it is 0.23 without them; see demo/TRACE.md).
GAP_TOP_UP_ROOMS: dict[str, int] = {"spring_2027": 8, "summer_2027": 6, "fall_2027": 4}
# Roommates staying. A scraped private room's `beds` is usually the room on offer, not the unit
# (Craigslist "1BR" room posts), so beds - 1 is used only when beds >= 2 (clipped to
# MAX_ROOMMATES); when beds is 0, 1 or blank the apartment is "shared" and the count is drawn.
ROOMMATES_IF_SHARED = {1: 0.5, 2: 0.5}
MAX_ROOMMATES = 3

# --- Subletter requests (section 7) -----------------------------------------------------------

PERIOD_WEIGHTS = {"spring_2027": 1 / 3, "summer_2027": 1 / 3, "fall_2027": 1 / 3}
PERIOD_JITTER_DAYS = 5  # request start and end each move up to this many days
BUDGET_MEAN = 1600  # budgets sit around the pool's rents (median $1,380), with some headroom
BUDGET_SD = 300  # then clipped to BUDGET_MIN..BUDGET_MAX and rounded to BUDGET_STEP
WORK_AREA_WEIGHTS = {
    "kendall_square": 0.18, "longwood": 0.15, "downtown": 0.12, "seaport": 0.10, "back_bay": 0.10,
    "northeastern": 0.10, "waltham": 0.08, "harvard_square": 0.07, "fenway": 0.06,
    "davis_square": 0.04,
}
NEEDS_FURNISHED_WEIGHTS = {"yes": 0.45, "no": 0.10, "any": 0.45}
WANTS_PRIVATE_BATH_P = 0.30
NEEDS_STEP_FREE_P = 0.03

# --- Subletter side: does this person like this room? ----------------------------------------


class Persona(NamedTuple):
    share: float
    commute: float  # weight on the commute term
    price: float  # weight on the price term
    habits: float  # weight on the habit term


PERSONAS: dict[str, Persona] = {
    "commute_focused": Persona(share=0.35, commute=2.0, price=1.0, habits=0.8),
    "budget_focused": Persona(share=0.35, commute=1.0, price=2.0, habits=0.8),
    "lifestyle_focused": Persona(share=0.30, commute=0.8, price=1.0, habits=2.0),
}
WEIGHT_JITTER_SD = 0.2  # each persona weight x lognormal(0, 0.2) per person
PICKINESS_SD = 0.5  # per-person intercept ~ N(0, 0.5)

# Commute: flat up to a personal tolerance, then steep: -(max(0, c - T) / 10) ** 1.5
COMMUTE_TOLERANCE_MIN = (20, 40)  # T ~ Uniform(20, 40) minutes per person
COMMUTE_SCALE_MIN = 10
COMMUTE_EXPONENT = 1.5

# Price: mild linear slope, then a cliff above about 90% of budget.
#   -PRICE_SLOPE * (r - PRICE_PIVOT) - PRICE_CLIFF_DROP * clip((r - k) / PRICE_CLIFF_WIDTH, 0, 1)
PRICE_SLOPE = 1.5
PRICE_PIVOT = 0.75
PRICE_CLIFF_START = (0.85, 0.95)  # k ~ Uniform(0.85, 0.95) per person
PRICE_CLIFF_DROP = 3.0
PRICE_CLIFF_WIDTH = 0.10

# Habits (multiplied by the persona's habit weight).
BEDTIME_MISMATCH = 0.6
LIVELY_BEDTIME_MULTIPLIER = 2.5  # interaction: a bedtime mismatch hurts more in a lively household
CLEANLINESS_PER_STEP = 0.5
GUESTS_PER_STEP = 0.3
NOISE_PER_STEP = 0.4

# Dealbreakers (not weighted by persona).
NONSMOKER_HARD_NO_P = 0.80  # share of non-smokers ("no") for whom a smoking-ok household is a hard no
NONSMOKER_HARD_NO = 6.0
NONSMOKER_SOFT = 1.0  # the other non-smokers
SMOKER_IN_NO_SMOKING_HOUSE = 2.0  # "yes" with a no-smoking household
PET_IN_NO_PETS_HOUSE = 6.0
PET_AVOIDER_P = 0.25  # share of pet-free people who avoid pets_ok households
PET_AVOIDER = 1.5

# Needs and room facts.
FURNISHED_UNMET = 1.5
PRIVATE_BATH_UNMET = 0.8
LAUNDRY_BONUS = 0.3

# Dates: +DATE_OVERLAP_WEIGHT * (overlap - 1) - DATE_COVERAGE_WEIGHT * (1 - coverage)
DATE_OVERLAP_WEIGHT = 3.0
DATE_COVERAGE_WEIGHT = 0.5

# Neighborhood taste clusters (section 12.2 step 4). The content model cannot see these; only
# swipe history reveals them. Each person gets a favourite cluster (+s) and a different disliked
# cluster (-DISLIKED_FRACTION * s), both uniform at random and independent of the work area, with
# s ~ N(CLUSTER_TASTE_MEAN, CLUSTER_TASTE_SD). A name not listed takes the cluster most common
# among listed names in its ZIP (all usable snapshot rows), else the cluster with the nearest
# centre (mean coordinates of its listed rows).
CLUSTERS: dict[str, tuple[str, ...]] = {
    "allston_brighton_brookline": (
        "Allston", "Brighton", "Brighton/Allston", "Packard's Corner", "Coolidge Corner",
        "Brookline", "Chestnut Hill", "Cleveland Circle", "Newton", "Watertown",
    ),
    "cambridge_somerville_medford": (
        "Cambridge", "East Cambridge", "Cambridgeport", "Kendall Square", "Somerville",
        "Davis Square", "Medford", "West Medford", "Malden", "Everett", "Arlington",
        "East Arlington", "Belmont",
    ),
    "fenway_missionhill_symphony_roxbury": (
        "Fenway/Kenmore", "Fenway", "Symphony", "Mission Hill", "Roxbury",
    ),
    "backbay_southend_downtown_jp": (
        "Back Bay", "Back Bay/South End", "South End", "Boston Downtown", "Beacon Hill",
        "South Boston", "East Boston", "Jamaica Plain", "Dorchester", "Roslindale",
        "West Roxbury",
    ),
}
CLUSTER_TASTE_MEAN = 1.2
CLUSTER_TASTE_SD = 0.3
DISLIKED_FRACTION = 0.5

# Like notes (decision A: the model sees only whether a note exists, never its text).
NOTE_P = {"commute_focused": 0.25, "budget_focused": 0.25, "lifestyle_focused": 0.35}
NOTE_TEMPLATES = (
    "My co-op dates line up well with yours.",
    "Quiet and tidy, I would take good care of the room.",
    "Love the location for my commute.",
    "Happy to chat about house rules any time.",
    "Looks like a great fit for my co-op term.",
    "I keep regular hours and like a calm home.",
    "Would love to hear more about the household.",
    "The in-unit laundry is a big plus for me.",
)

# Base like rate. Set once at build time (2026-12-02) so the subletter like rate lands near 35%
# before any model was trained (solved by bisection, rounded to 0.1); never adjusted after
# looking at model results.
SUBLETTER_OFFSET = 3.1

# --- Household side: does this household like this subletter? -------------------------------

H_BEDTIME_MISMATCH = 0.8
H_LIVELY_BEDTIME_MULTIPLIER = 1.5
H_CLEANLINESS_PER_STEP = 0.7
H_TIDY_CLEANLINESS_MULTIPLIER = 1.5  # very_tidy households care more about cleanliness
H_GUESTS_PER_STEP = 0.4
H_NOISE_PER_STEP = 0.6
H_QUIET_NOISE_MULTIPLIER = 1.5  # quiet households care more about noise
H_SMOKER_IN_NO_SMOKING_HOUSE = 5.0
H_PET_IN_NO_PETS_HOUSE = 5.0
H_COVERAGE_WEIGHT = 2.0  # +2 * (coverage - 1): households want their dates covered
H_NOTE_BONUS = 0.6
H_PICKINESS_SD = 0.5
HOUSEHOLD_EXTRA_REVIEWS = 3  # eligible subletters who did not like the room, also reviewed
# Set once at build time (2026-12-02) so the household like rate lands near 45%.
HOUSEHOLD_OFFSET = 2.0

# --- Outcomes (section 12.2 step 6) ----------------------------------------------------------

OUTCOME_INTERCEPT = -1.0  # P(worked_out) = sigmoid(-1 + 3 * habit_match), habit_match in 0..1
OUTCOME_HABIT_WEIGHT = 3.0
