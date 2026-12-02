"""Business rules that are pure checks: red flags (section 13.2) and the rule score (section 11.2).

Nothing here writes to the database. `core/services.py` turns a flag into a `flagged` listing,
a staff item and an event (R-FLAG-01, R-LOG-01); this module only decides whether there is one.
Eligibility (section 11.1) lives in `core/eligibility.py`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from core import config
from core.pricing import PriceReference

_OFF_PLATFORM = tuple(re.compile(p, re.IGNORECASE) for p in config.OFF_PLATFORM_PATTERNS)


class FlagCode(StrEnum):
    PRICE_LOW = "PRICE_LOW"
    OFF_PLATFORM = "OFF_PLATFORM"


@dataclass(frozen=True)
class FlagReason:
    code: FlagCode
    message: str  # shown in the staff queue (R-UX-01)

    def to_json(self) -> dict[str, str]:
        return {"code": self.code.value, "message": self.message}


# --- Red flags (R-FLAG-01, R-PAY-01) ----------------------------------------------------------


def off_platform_matches(text: str | None) -> list[str]:
    """The phrases in `text` that ask for payment outside the platform, as written, in order."""
    if not text:
        return []
    found = [(m.start(), m.group(0)) for pattern in _OFF_PLATFORM for m in pattern.finditer(text)]
    return [phrase for _, phrase in sorted(found)]


def off_platform_flag(text: str | None) -> FlagReason | None:
    """R-PAY-01 / R-FLAG-01: listing text, a like note or a chat message asking to pay off-platform."""
    phrases = off_platform_matches(text)
    if not phrases:
        return None
    quoted = ", ".join(f'"{p}"' for p in dict.fromkeys(phrases))
    return FlagReason(FlagCode.OFF_PLATFORM, f"Asks for payment outside the platform ({quoted}).")


def price_low_flag(rent: int, reference: PriceReference | None) -> FlagReason | None:
    """R-FLAG-01: rent under PRICE_LOW_FRAC of the comparable median."""
    if reference is None or reference.median <= 0:
        return None
    if rent >= config.PRICE_LOW_FRAC * reference.median:
        return None
    pct = round(100 * (1 - rent / reference.median))
    if reference.level == "neighborhood":
        message = f"Price is {pct}% below the neighborhood median."
    else:
        where = "within 1 mile" if reference.level == "radius" else f"in {reference.area}"
        message = f"Price is {pct}% below the median for similar listings {where}."
    return FlagReason(FlagCode.PRICE_LOW, message)


def listing_red_flags(
    rent: int, listing_text: str | None, reference: PriceReference | None
) -> list[FlagReason]:
    """Every red flag on a listing, price first (section 13.2)."""
    flags = [price_low_flag(rent, reference), off_platform_flag(listing_text)]
    return [f for f in flags if f is not None]


# --- Rule score (section 11.2, R-ML-01 fallback) ----------------------------------------------


@dataclass(frozen=True)
class RuleScore:
    total: float
    components: dict[str, float] = field(default_factory=dict)  # each 0..1, keys = RULE_WEIGHTS


def _clip01(x: float) -> float:
    return min(1.0, max(0.0, x))


def price_fit(price_ratio: float) -> float:
    """1 at RULE_PRICE_FULL_CREDIT_UNDER or more under budget, falling to 0 at the budget."""
    return _clip01((1 - price_ratio) / config.RULE_PRICE_FULL_CREDIT_UNDER)


def commute_fit(commute_min: float) -> float:
    """1 at RULE_COMMUTE_BEST_MIN minutes, falling linearly to 0 at RULE_COMMUTE_WORST_MIN."""
    best, worst = config.RULE_COMMUTE_BEST_MIN, config.RULE_COMMUTE_WORST_MIN
    return _clip01((worst - commute_min) / (worst - best))


def habit_match(features: Mapping[str, float]) -> float:
    """Mean of six 0-1 parts built from the section 12.1 features."""
    parts = [
        float(features["bedtime_match"]),
        *(1 - features[k] / config.ORDINAL_MAX_DIFF for k in ("cleanliness_diff", "guests_diff", "noise_diff")),
        1 - float(features["smoking_conflict"]),
        1 - float(features["pets_conflict"]),
    ]
    return sum(parts) / len(parts)


def rule_score(features: Mapping[str, float]) -> RuleScore:
    """The rule score used when the models are unavailable (R-ML-01) and as a baseline."""
    components = {
        "date_overlap_frac": _clip01(float(features["date_overlap_frac"])),
        "price_fit": price_fit(float(features["price_ratio"])),
        "commute_fit": commute_fit(float(features["commute_min"])),
        "habit_match": habit_match(features),
    }
    total = sum(config.RULE_WEIGHTS[k] * v for k, v in components.items())
    return RuleScore(total=total, components=components)
