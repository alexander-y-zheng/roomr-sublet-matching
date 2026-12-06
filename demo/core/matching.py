"""Matching: eligibility, hybrid scoring, ranking, reasons and watch-outs (CLAUDE.md section 11).

Read-only: nothing here writes to the database (core/services.py does). The views and the tests
read decks through these functions, and everything that ranks goes through one scoring core,
`score_rows`, so the subletter deck, the sublessor deck, the audience spotlight, the contrast
picker and the coverage test (section 16.3) all compute the same number for the same pair.

- Eligibility (section 11.1) is `core.eligibility.check_eligibility`; models rank only pairs that
  pass it (R-ML-01).
- Scores (section 11.2): pA = (1 - w) * pA_content + w * p_cf on the subletter side (R-ML-03),
  pB = content model B on the household side, match = sqrt(pA * pB). In rules mode, match is the
  rule score.
- Fallback (R-ML-01): the `model_mode` setting asks for a mode; a missing calibration drops hybrid
  to content, and a missing or failing booster drops anything to rules. Every deck carries the
  label of the mode that actually ranked it.
- CF (section 12.4): built from the training swipes plus every subletter swipe in the database,
  and rebuilt whenever the database's swipes change, so a swipe moves the next card at once.
- Reasons and watch-outs (section 11.5, R-ML-02): templates applied only when their fact holds.
- Cards carry only what R-PRIV-01 allows before a match, and no scraped identifier (R-DATA-01).
"""

import math
import threading
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from sqlalchemy import func
from sqlmodel import Session, select

from core import cf, clock, config, db, rules, trust
from core import commute as commute_module
from core import eligibility as elig
from core.eligibility import Eligibility, EligibilityListing, EligibilityRequest, check_eligibility
from core.features import (
    FEATURES_A,
    FEATURES_ALL,
    FEATURES_B,
    HouseholdAnswers,
    ListingFacts,
    SubletterProfile,
    pair_features,
)
from core.models import (
    Household,
    Landlord,
    Listing,
    ListingSource,
    ListingStatus,
    Match,
    ModelMode,
    OwnershipDocument,
    ProfileAnswer,
    Request,
    Role,
    SettingKey,
    Swipe,
    User,
    VerificationStatus,
)

Side = Literal["subletter", "household"]
SUBLETTER: Side = "subletter"  # the subletter deck: does this subletter like the room?
HOUSEHOLD: Side = "household"  # the sublessor deck: does the household like this subletter?


@contextmanager
def _session(session: Session | None) -> Iterator[Session]:
    if session is not None:
        yield session
    else:
        with db.session_scope() as own:
            yield own


# --- Models and the fallback chain (R-ML-01) --------------------------------------------------


@dataclass(frozen=True)
class Models:
    """What the app ranks with. A None booster or calibration means that part is unavailable."""

    booster_a: Any | None
    booster_b: Any | None
    calibration: cf.Calibration | None
    training_swipes: tuple[cf.Swipe, ...] = ()
    problem: str | None = None  # why the content models are unavailable, if they are


def _stamp(path: Path) -> tuple[str, int | None, int | None]:
    try:
        st = path.stat()
        return str(path), st.st_mtime_ns, st.st_size
    except OSError:
        return str(path), None, None


def load_models(content_a: Path, content_b: Path, calibration: Path, training_swipes: Path) -> Models:
    """Load the boosters, the CF calibration and the training swipes; never raises."""
    import lightgbm as lgb

    booster_a = booster_b = None
    problem = None
    try:
        booster_a = lgb.Booster(model_file=str(content_a))
        booster_b = lgb.Booster(model_file=str(content_b))
        if booster_a.num_feature() != len(FEATURES_A) or booster_b.num_feature() != len(FEATURES_B):
            raise ValueError("feature count does not match core/features.py")
    except Exception as exc:  # a missing or broken model file means rules mode (R-ML-01)
        booster_a = booster_b = None
        problem = f"Content models unavailable ({type(exc).__name__}: {exc})"
    try:
        swipes = tuple(cf.load_training_swipes(training_swipes))
    except (OSError, KeyError, ValueError):
        swipes = ()  # CF still learns from the demo database's swipes
    return Models(booster_a, booster_b, cf.load_calibration(calibration), swipes, problem)


_MODELS_CACHE: dict[str, tuple[tuple, Models]] = {}


def get_models() -> Models:
    """The models in config's paths, reloaded when any file changes (cached otherwise)."""
    paths = (config.CONTENT_A_MODEL, config.CONTENT_B_MODEL, config.CF_CALIBRATION,
             Path(config.ML_DATA_DIR) / "swipes.csv")
    key = tuple(_stamp(Path(p)) for p in paths)
    cached = _MODELS_CACHE.get("models")
    if cached is not None and cached[0] == key:
        return cached[1]
    models = load_models(*(Path(p) for p in paths))
    _MODELS_CACHE["models"] = (key, models)
    return models


def requested_mode(session: Session) -> ModelMode:
    """The mode Demo Control asks for (setting `model_mode`)."""
    raw = db.get_setting(session, SettingKey.MODEL_MODE, config.DEFAULT_MODEL_MODE)
    try:
        return ModelMode(raw)
    except ValueError:
        return ModelMode(config.DEFAULT_MODEL_MODE)


def effective_mode(requested: ModelMode | str, models: Models) -> ModelMode:
    """R-ML-01: hybrid -> content (no CF calibration) -> rules (no content models)."""
    requested = ModelMode(requested)
    if requested == ModelMode.RULES or models.booster_a is None or models.booster_b is None:
        return ModelMode.RULES
    if requested == ModelMode.CONTENT or models.calibration is None:
        return ModelMode.CONTENT
    return ModelMode.HYBRID


def mode_label(mode: ModelMode | str) -> str:
    """For example "Ranked by: hybrid model" (shown on every deck, R-ML-01)."""
    return f"Ranked by: {config.MODEL_MODE_LABELS[ModelMode(mode).value]}"


# --- Collaborative filtering state (section 12.4, R-ML-03) ------------------------------------


def listing_key(listing: Any) -> int:
    """CF key of a listing: its row in the shared pool, or -id for a room outside the pool (which
    has no swipe history in training, so w = 0 for it until people swipe it)."""
    return int(listing.pool_id) if listing.pool_id is not None else -int(listing.id)


def user_key(user: Any) -> int:
    """CF key of a subletter: the generated user id for users loaded from users.csv (so their
    demo swipes and training swipes are one user), otherwise -id."""
    persona = user.persona_key or ""
    if persona.startswith(config.GENERATED_PERSONA_PREFIX):
        try:
            return int(persona[len(config.GENERATED_PERSONA_PREFIX):])
        except ValueError:
            pass
    return -int(user.id)


@dataclass(frozen=True)
class CFState:
    model: cf.CFModel
    liked: dict[int, tuple[int, ...]]  # user key -> liked listing keys
    passed: dict[int, tuple[int, ...]]

    def history(self, ukey: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
        return self.liked.get(ukey, ()), self.passed.get(ukey, ())

    def n_swipes(self, ukey: int) -> int:
        liked, passed = self.history(ukey)
        return len(liked) + len(passed)


def _state(counts: cf.CFCounts, previous: CFState | None = None, changed: Iterable[int] | None = None) -> CFState:
    """CFState from the running counts; with `previous`, only the `changed` users' history is redone."""
    if previous is None:
        users: Iterable[int] = counts.rows
        liked, passed = {}, {}
    else:
        users = changed or ()
        liked, passed = dict(previous.liked), dict(previous.passed)
    for u in users:
        row = counts.rows.get(u, {})
        likes = tuple(lid for lid, v in row.items() if v > 0)
        passes = tuple(lid for lid, v in row.items() if v < 0)
        for target, ids in ((liked, likes), (passed, passes)):
            if ids:
                target[u] = ids
            else:
                target.pop(u, None)
    return CFState(counts.model(), liked, passed)


def build_cf_state(swipes: Iterable[cf.Swipe]) -> CFState:
    """CF model and per-user history from (user key, listing key, liked); the last swipe of a
    repeated pair wins, as in cf.build."""
    return _state(cf.CFCounts(swipes))


def _db_subletter_swipes(session: Session, after_id: int | None = None) -> list[cf.Swipe]:
    """The database's subletter swipes as CF triples, oldest first (only ids above `after_id`)."""
    statement = (
        select(Swipe.from_user_id, Swipe.listing_id, Swipe.liked, User.persona_key, Listing.pool_id)
        .join(User, User.id == Swipe.from_user_id)
        .join(Listing, Listing.id == Swipe.listing_id)
        .where(User.role == Role.SUBLETTER.value)
    )
    if after_id is not None:
        statement = statement.where(Swipe.id > after_id)
    rows = session.exec(statement.order_by(Swipe.created_at, Swipe.id)).all()
    out = []
    for uid, lid, liked, persona, pool_id in rows:
        ukey = user_key(_Keyed(uid, persona))
        lkey = int(pool_id) if pool_id is not None else -int(lid)
        out.append((ukey, lkey, bool(liked)))
    return out


@dataclass(frozen=True)
class _Keyed:
    id: int
    persona_key: str | None


@dataclass
class _CFEntry:
    base: tuple  # (database file, reset generation, models)
    count: int  # swipe rows seen (every side)
    max_id: int  # highest swipe id seen (0 before any)
    counts: cf.CFCounts
    state: CFState


_CF_CACHE: dict[str, Any] = {}  # "cf": _CFEntry; "training": (id(models), CFCounts)
_CF_LOCK = threading.Lock()  # Streamlit sessions are threads of one process and share this cache


def _training_counts(models: Models) -> cf.CFCounts:
    """The training swipes' counts, built once per loaded model set (callers copy before updating)."""
    cached = _CF_CACHE.get("training")
    if cached is None or cached[0] is not models:
        cached = (models, cf.CFCounts(models.training_swipes))
        _CF_CACHE["training"] = cached
    return cached[1]


def get_cf_state(session: Session, models: Models) -> CFState:
    """Training swipes plus the database's subletter swipes (section 12.4).

    Swipes are only ever added (a reset clears them and changes the reset generation), so when
    the cached state is for the same database and generation, only the swipes with a higher id
    are applied (cf.CFCounts.update, exactly the full rebuild's numbers). Anything else (a reset,
    another database file, new models, a row count that doesn't add up) rebuilds from the
    training counts. A reset reuses swipe ids, which is why the generation is part of the key.
    """
    count, max_id = session.exec(select(func.count(Swipe.id), func.max(Swipe.id))).one()
    max_id = int(max_id or 0)
    base = (str(db.db_path()), db.get_setting(session, SettingKey.RESET_GENERATION), id(models))
    with _CF_LOCK:
        entry: _CFEntry | None = _CF_CACHE.get("cf")
        if entry is not None and entry.base == base:
            if (entry.count, entry.max_id) == (count, max_id):
                return entry.state
            if max_id > entry.max_id:
                added = session.exec(select(func.count(Swipe.id)).where(Swipe.id > entry.max_id)).one()
                if entry.count + added == count:  # nothing removed: apply only the new swipes
                    try:
                        changed = entry.counts.update(_db_subletter_swipes(session, after_id=entry.max_id))
                        state = _state(entry.counts, entry.state, changed)
                    except Exception:
                        _CF_CACHE.pop("cf", None)  # the counts may be half updated
                        raise
                    _CF_CACHE["cf"] = _CFEntry(base, count, max_id, entry.counts, state)
                    return state
        counts = _training_counts(models).copy()
        counts.update(_db_subletter_swipes(session))
        state = _state(counts)
        if entry is None or entry.base != base or (count, max_id) >= (entry.count, entry.max_id):
            _CF_CACHE["cf"] = _CFEntry(base, count, max_id, counts, state)  # never step back to an older view
        return state


# --- The scoring core (section 11.2) ----------------------------------------------------------


@lru_cache(maxsize=65536)
def commute_for(lat: float, lon: float, work_area: str) -> commute_module.Commute:
    """Commute estimate (section 11.3), cached per room and work area."""
    return commute_module.estimate(lat, lon, work_area)


@dataclass(frozen=True)
class PairInput:
    """One (listing, subletter) pair to score."""

    profile: SubletterProfile
    listing: ListingFacts
    household: HouseholdAnswers
    commute: commute_module.Commute
    listing_key: int | None = None  # CF keys; None means no CF for this pair
    user_key: int | None = None
    note_present: bool = False  # the subletter's like of this listing carried a note (decision A)


@dataclass(frozen=True)
class PairScore:
    match: float
    p_a: float | None  # subletter side, after the CF blend
    p_a_content: float | None
    p_b: float | None  # household side (content only, R-ML-03)
    p_cf: float | None
    w: float  # CF weight used for this pair (0 without CF evidence)
    mode: ModelMode
    features: dict[str, float]
    push_a: dict[str, float]  # per-feature push on the subletter side (content model or rule parts)
    push_b: dict[str, float]  # per-feature push on the household side
    rule: rules.RuleScore

    @property
    def pct(self) -> int:
        return round(100 * self.match)


_HABIT_PARTS = ("bedtime_match", "cleanliness_diff", "guests_diff", "noise_diff", "smoking_conflict",
                "pets_conflict")


def rule_push(features: dict[str, float], rule: rules.RuleScore) -> dict[str, float]:
    """Rule mode's per-feature push: each rule component centered at 0.5 and weighted, habit
    parts at a sixth of the habit weight (section 11.5: largest and smallest components)."""
    w, c = config.RULE_WEIGHTS, rule.components
    push = {k: 0.0 for k in FEATURES_ALL}
    push["date_overlap_frac"] = w["date_overlap_frac"] * (c["date_overlap_frac"] - 0.5)
    push["price_ratio"] = w["price_fit"] * (c["price_fit"] - 0.5)
    push["commute_min"] = w["commute_fit"] * (c["commute_fit"] - 0.5)
    parts = {
        "bedtime_match": features["bedtime_match"],
        **{k: 1 - features[k] / config.ORDINAL_MAX_DIFF for k in ("cleanliness_diff", "guests_diff", "noise_diff")},
        "smoking_conflict": 1 - features["smoking_conflict"],
        "pets_conflict": 1 - features["pets_conflict"],
    }
    for k in _HABIT_PARTS:
        push[k] = w["habit_match"] / len(_HABIT_PARTS) * (parts[k] - 0.5)
    return push


def _rules_scores(feats: list[dict[str, float]]) -> list[PairScore]:
    out = []
    for f in feats:
        rs = rules.rule_score(f)
        push = rule_push(f, rs)
        out.append(PairScore(match=rs.total, p_a=None, p_a_content=None, p_b=None, p_cf=None, w=0.0,
                             mode=ModelMode.RULES, features=f, push_a=push, push_b=push, rule=rs))
    return out


def _blend_a(p_a_content: float, p_cf: float | None, n_swipes: int, use_cf: bool) -> tuple[float, float]:
    """Section 11.2 / R-ML-03: (pA, w) with w = n / (n + CF_K), 0 without CF evidence."""
    w = cf.cf_weight(n_swipes, has_evidence=p_cf is not None) if use_cf else 0.0
    return cf.blend(p_a_content, p_cf, w), w


def _model_scores(rows: Sequence[PairInput], feats: list[dict[str, float]], models: Models,
                  mode: ModelMode, cf_state: CFState | None) -> list[PairScore]:
    xa = np.array([[f[k] for k in FEATURES_A] for f in feats], dtype=float)
    xb = np.array([[f[k] for k in FEATURES_B] for f in feats], dtype=float)
    pa = models.booster_a.predict(xa)
    pb = models.booster_b.predict(xb)
    ca = models.booster_a.predict(xa, pred_contrib=True)  # last column is the bias
    cb = models.booster_b.predict(xb, pred_contrib=True)

    p_cf: list[float | None] = [None] * len(rows)
    use_cf = mode == ModelMode.HYBRID and cf_state is not None and models.calibration is not None
    if use_cf:
        by_user: dict[int, list[int]] = defaultdict(list)
        for i, r in enumerate(rows):
            if r.user_key is not None and r.listing_key is not None:
                by_user[r.user_key].append(i)
        for ukey, idx in by_user.items():
            liked, passed = cf_state.history(ukey)
            if not liked and not passed:
                continue
            probs = cf.probabilities(cf_state.model, models.calibration, liked, passed,
                                     [rows[i].listing_key for i in idx])
            for i in idx:
                p_cf[i] = probs[rows[i].listing_key]

    out = []
    for i, (r, f) in enumerate(zip(rows, feats)):
        n = cf_state.n_swipes(r.user_key) if (use_cf and r.user_key is not None) else 0
        p_a_content, p_b = float(pa[i]), float(pb[i])
        p_a, w = _blend_a(p_a_content, p_cf[i], n, use_cf)
        rs = rules.rule_score(f)
        out.append(PairScore(
            match=math.sqrt(p_a * p_b), p_a=p_a, p_a_content=p_a_content, p_b=p_b, p_cf=p_cf[i], w=w,
            mode=mode, features=f,
            push_a={k: float(ca[i][j]) for j, k in enumerate(FEATURES_A)} | {"note_present": 0.0},
            push_b={k: float(cb[i][j]) for j, k in enumerate(FEATURES_B)},
            rule=rs,
        ))
    return out


def score_rows(rows: Sequence[PairInput], models: Models, mode: ModelMode | str,
               cf_state: CFState | None = None) -> list[PairScore]:
    """Score pairs in one batch. A model that fails while predicting falls back to rules (R-ML-01);
    the returned scores carry the mode that actually scored them."""
    if not rows:
        return []
    feats = [pair_features(r.listing, r.household, r.profile, commute_min=r.commute.minutes,
                           note_present=r.note_present) for r in rows]
    mode = ModelMode(mode)
    if mode != ModelMode.RULES and models.booster_a is not None and models.booster_b is not None:
        try:
            return _model_scores(rows, feats, models, mode, cf_state)
        except Exception:  # noqa: BLE001  R-ML-01: never crash a deck because a model failed
            pass
    return _rules_scores(feats)


# --- Reasons and watch-outs (section 11.5, R-ML-02) -------------------------------------------


@dataclass(frozen=True)
class Reason:
    feature: str  # a section 12.1 feature, or "cf"
    text: str
    value: Any  # the fact the text shows; tests compare it with the computed facts


def _pct(frac: float) -> int:
    return int(math.floor(100 * frac + 1e-9))


def _label(question: str, answer: str) -> str:
    return config.ANSWER_LABELS[question][answer]


def _diff_reason(feature: str, question: str, title: str, side: Side, p: SubletterProfile,
                 h: HouseholdAnswers) -> Reason:
    sub, hh = getattr(p, question), getattr(h, question)
    theirs, yours = (hh, sub) if side == SUBLETTER else (sub, hh)
    return Reason(feature, f"{title} ({_label(question, theirs)} vs {_label(question, yours)})", (theirs, yours))


def favorable(feature: str, side: Side, f: dict[str, float], inp: PairInput) -> Reason | None:
    """The reason template for `feature`, if its favorable fact holds (CLAUDE.md 11.5 table)."""
    p, h, v, s = inp.profile, inp.household, f[feature], side == SUBLETTER
    cut = config.PARTIAL_DATES_WATCHOUT_BELOW
    if feature == "date_overlap_frac" and s:
        if v >= 1:
            return Reason(feature, "Covers your dates", 100)
        if v >= cut:
            return Reason(feature, f"Covers {_pct(v)}% of your dates", _pct(v))
    elif feature == "coverage_frac" and not s:
        if v >= 1:
            return Reason(feature, "Takes your whole sublet period", 100)
        if v >= cut:
            return Reason(feature, f"Takes {_pct(v)}% of your sublet period", _pct(v))
    elif feature == "price_ratio" and s:
        if inp.listing.rent < p.budget and v < config.BUDGET_WATCHOUT_RATIO:
            under = p.budget - inp.listing.rent
            return Reason(feature, f"${under:,} under budget", under)
    elif feature == "commute_min" and s:
        if inp.commute.minutes < config.WATCHOUT_COMMUTE_MIN:
            return Reason(feature, f"{inp.commute.minutes} min to {inp.commute.work_area}", inp.commute.minutes)
    elif feature == "bedtime_match":
        if v == 1:
            return Reason(feature, "Same bedtime", p.bedtime)
    elif feature == "cleanliness_diff":
        if v == 0:
            return Reason(feature, f"Both {_label('cleanliness', p.cleanliness)}", p.cleanliness)
    elif feature == "guests_diff":
        if v == 0:
            return Reason(feature, f"Both have guests {_label('guests', p.guests)}", p.guests)
    elif feature == "noise_diff":
        if v == 0:
            return Reason(feature, config.NOISE_BOTH[p.noise], p.noise)
    elif feature == "smoking_conflict" and v == 0:
        if s:
            if p.smoking == "no" and not h.smoking_ok:
                return Reason(feature, "Smoke-free home", (p.smoking, h.smoking_ok))
            if p.smoking == "yes" and h.smoking_ok:
                return Reason(feature, "Smoking OK here", (p.smoking, h.smoking_ok))
        else:
            text = {"no": "Non-smoker", "outside_only": "Smokes outside only",
                    "yes": "Smoker (your household allows smoking)"}[p.smoking]
            return Reason(feature, text, (p.smoking, h.smoking_ok))
    elif feature == "pets_conflict" and v == 0:
        if s:
            if p.pets == "has_pet" and h.pets_ok:
                return Reason(feature, "Pets allowed", (p.pets, h.pets_ok))
        else:
            text = "No pets" if p.pets == "none" else "Has a pet (you allow pets)"
            return Reason(feature, text, (p.pets, h.pets_ok))
    elif feature == "furnished_match" and s:
        if p.needs_furnished == "yes" and inp.listing.furnished:
            return Reason(feature, "Furnished", True)
    elif feature == "private_bath_match" and s:
        if p.wants_private_bath and inp.listing.private_bath:
            return Reason(feature, "Private bathroom", True)
    elif feature == "laundry_in_unit" and s:
        if v == 1:
            return Reason(feature, "In-unit laundry", True)
    elif feature == "note_present" and not s:
        if v == 1:
            return Reason(feature, "Left a note with their like", True)
    return None


def unfavorable(feature: str, side: Side, f: dict[str, float], inp: PairInput) -> Reason | None:
    """The watch-out template for `feature`, if its unfavorable fact holds (CLAUDE.md 11.5 table)."""
    p, h, v, s = inp.profile, inp.household, f[feature], side == SUBLETTER
    cut = config.PARTIAL_DATES_WATCHOUT_BELOW
    if feature == "date_overlap_frac" and v < cut:
        text = f"Only covers {_pct(v)}% of your dates" if s else f"Your room covers {_pct(v)}% of their dates"
        return Reason(feature, text, _pct(v))
    if feature == "coverage_frac" and not s and v < cut:
        return Reason(feature, f"Only takes {_pct(v)}% of your sublet period", _pct(v))
    if feature == "price_ratio" and s and v >= config.BUDGET_WATCHOUT_RATIO:
        return Reason(feature, "Near the top of your budget", (inp.listing.rent, p.budget))
    if feature == "commute_min" and s and inp.commute.minutes >= config.WATCHOUT_COMMUTE_MIN:
        return Reason(feature, f"{inp.commute.minutes} min commute", inp.commute.minutes)
    if feature == "bedtime_match" and v == 0:
        return _diff_reason(feature, "bedtime", "Different bedtimes", side, p, h)
    if feature == "cleanliness_diff" and v > 0:
        return _diff_reason(feature, "cleanliness", "Different tidiness", side, p, h)
    if feature == "guests_diff" and v > 0:
        return _diff_reason(feature, "guests", "Different guest habits", side, p, h)
    if feature == "noise_diff" and v > 0:
        return _diff_reason(feature, "noise", "Different noise levels", side, p, h)
    if feature == "smoking_conflict" and v == 1:
        return Reason(feature, "Smoking conflict", (p.smoking, h.smoking_ok))
    if feature == "pets_conflict" and v == 1:
        return Reason(feature, "No pets allowed" if s else "Has a pet (your household: no pets)", (p.pets, h.pets_ok))
    if feature == "furnished_match" and s and v == 0:
        text = "Furnished not listed" if p.needs_furnished == "yes" else "Comes furnished (you asked for unfurnished)"
        return Reason(feature, text, (p.needs_furnished, inp.listing.furnished))
    if feature == "private_bath_match" and s and v == 0:
        return Reason(feature, "Private bathroom not listed", False)
    if feature == "laundry_in_unit" and s and v == 0:
        return Reason(feature, "In-unit laundry not listed", False)
    return None


def _ensure(chosen: list[tuple[float, Reason]], item: tuple[float, Reason] | None, cap: int) -> None:
    """Make sure `item` is in `chosen`, replacing the last entry when the list is full."""
    if item is None or any(r.feature == item[1].feature for _, r in chosen):
        return
    if len(chosen) >= cap and chosen:
        chosen[-1] = item
    else:
        chosen.append(item)


def explain(score: PairScore, inp: PairInput, side: Side,
            cf_reason: Reason | None = None) -> tuple[list[Reason], list[Reason]]:
    """Reasons and watch-outs for one card (section 11.5). Every one is a template whose fact
    holds (R-ML-02); ranking uses the model's per-feature push (rule parts in rules mode)."""
    push = score.push_a if side == SUBLETTER else score.push_b
    good: list[tuple[float, Reason]] = []
    bad: list[tuple[float, Reason]] = []
    for feature in FEATURES_ALL:
        g = favorable(feature, side, score.features, inp)
        b = unfavorable(feature, side, score.features, inp)
        if g is not None:
            good.append((push.get(feature, 0.0), g))
        if b is not None:
            bad.append((push.get(feature, 0.0), b))
    good.sort(key=lambda t: -t[0])
    bad.sort(key=lambda t: t[0])

    cap = config.MAX_REASONS - (1 if cf_reason else 0)
    floor = max(0, config.MIN_REASONS - (1 if cf_reason else 0))
    reasons = [t for t in good if t[0] > 0][:cap]
    reasons += [t for t in good if t not in reasons][: max(0, floor - len(reasons))]
    watch = [t for t in bad if t[0] < 0][: config.MAX_WATCHOUTS]
    watch += [t for t in bad if t not in watch][: max(0, config.MIN_WATCHOUTS - len(watch))]

    if side == SUBLETTER:  # commute always appears as a fact on the subletter deck
        _ensure(reasons, next((t for t in good if t[1].feature == "commute_min"), None), cap)
        _ensure(watch, next((t for t in bad if t[1].feature == "commute_min"), None), config.MAX_WATCHOUTS)
    reasons.sort(key=lambda t: -t[0])
    watch.sort(key=lambda t: t[0])
    return ([cf_reason] if cf_reason else []) + [r for _, r in reasons], [r for _, r in watch]


def cf_reason_for(score: PairScore, inp: PairInput, cf_state: CFState | None,
                  neighborhoods: dict[int, tuple[int, str]]) -> Reason | None:
    """ "Because you liked the room in {neighborhood}" when w >= 0.2 and CF pushed the card up
    (section 11.5). `neighborhoods` maps a CF listing key to (listing id, neighborhood)."""
    if (score.mode != ModelMode.HYBRID or cf_state is None or score.p_cf is None
            or score.p_a_content is None or inp.user_key is None or inp.listing_key is None):
        return None
    if score.w < config.CF_REASON_MIN_WEIGHT or score.w * (score.p_cf - score.p_a_content) <= 0:
        return None
    liked, _ = cf_state.history(inp.user_key)
    best = cf.most_similar_liked(cf_state.model, liked, inp.listing_key)
    if best is None or best not in neighborhoods:
        return None
    listing_id, name = neighborhoods[best]
    return Reason("cf", f"Because you liked the room in {name}", listing_id)


# --- Cards (R-PRIV-01, R-DATA-01) -------------------------------------------------------------


def _household_labels(h: Household) -> dict[str, str]:
    return {
        "Bedtime": _label("bedtime", h.bedtime),
        "Tidiness": _label("cleanliness", h.cleanliness),
        "Guests": _label("guests", h.guests),
        "Noise": _label("noise", h.noise),
        "Smoking": "Smoking OK" if h.smoking_ok else "No smoking",
        "Pets": "Pets OK" if h.pets_ok else "No pets",
    }


def _answer_labels(answers: dict[str, str]) -> dict[str, str]:
    names = {"bedtime": "Bedtime", "cleanliness": "Tidiness", "guests": "Guests", "noise": "Noise",
             "smoking": "Smoking", "pets": "Pets"}
    return {names[q]: _label(q, a) for q, a in answers.items() if q in names}


def listing_badge(listing: Any) -> str:
    """R-DATA-02: every listing is synthetic; real scraped rooms say so."""
    return config.SYNTHETIC_REAL_FACTS_BADGE if listing.source == ListingSource.SCRAPED.value else config.SYNTHETIC_BADGE


def fact_chips(listing: Any) -> tuple[str, ...]:
    """Room facts the poster stated (blank facts are False and never shown, R-ML-02); a like can
    target one of these chips (section 11.4)."""
    facts = (("Furnished", listing.furnished), ("In-unit laundry", listing.laundry_in_unit),
             ("Private bathroom", listing.private_bath), ("Elevator", listing.elevator),
             ("Step-free entry", listing.step_free))
    return tuple(name for name, on in facts if on)


@dataclass(frozen=True)
class ListingCard:
    """A room on the subletter's deck. No address, coordinates, ZIP or scraped identifier."""

    listing_id: int
    neighborhood: str
    rent: int
    start_date: date
    end_date: date
    dates_adjusted: bool  # True: the dates shown are not the poster's own
    room_type: str
    beds: int | None
    baths: float | None
    facts: tuple[str, ...]
    generated_description: str  # template text, never the scraped description (R-DATA-01)
    listing_text: str | None
    roommate_names: tuple[str, ...]
    household: dict[str, str]
    sublessor_id: int
    sublessor_name: str
    sublessor_school: str | None
    sublessor_verified: bool
    badge: str
    match_score: float
    match_pct: int
    reasons: tuple[Reason, ...]
    watchouts: tuple[Reason, ...]
    warning: str | None  # partial date overlap (yellow)
    commute_label: str
    top_pick: bool
    scores: dict[str, Any]  # stored on the swipe (section 8)
    trust: trust.TrustChain  # the owner and tenant steps (web/CLAUDE.md 3.2)

    @property
    def reasons_text(self) -> str:
        return " · ".join(r.text for r in self.reasons)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SubletterCard:
    """A subletter on the sublessor's deck: first name, school, dates, answers, note and badges
    only (R-PRIV-01). No email, budget or work area."""

    user_id: int
    first_name: str
    school: str | None
    verified: bool
    badge: str
    is_audience: bool
    start_date: date
    end_date: date
    answers: dict[str, str]
    note: str | None
    match_score: float
    match_pct: int
    reasons: tuple[Reason, ...]
    watchouts: tuple[Reason, ...]
    warning: str | None
    top_pick: bool
    scores: dict[str, Any]
    trust: trust.TrustChain  # the student step (web/CLAUDE.md 3.2)

    @property
    def reasons_text(self) -> str:
        return " · ".join(r.text for r in self.reasons)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _scores_dict(score: PairScore) -> dict[str, Any]:
    return {"match": score.match, "content_score": score.p_a_content, "cf_score": score.p_cf,
            "cf_weight": score.w, "model_mode": score.mode.value, "p_b": score.p_b}


# --- Loading rooms and people -----------------------------------------------------------------


@dataclass(frozen=True)
class _Room:
    listing: Listing
    household: Household
    sublessor: User
    landlord_verified: bool
    landlord: Landlord | None = None
    document: OwnershipDocument | None = None  # the landlord's latest ownership document

    @property
    def eligibility_listing(self) -> EligibilityListing:
        return EligibilityListing.of(self.listing, landlord_verified=self.landlord_verified)


@dataclass(frozen=True)
class _Person:
    user: User
    request: Request | None
    answers: dict[str, str]
    advanced_deal: bool

    @property
    def verified(self) -> bool:
        return self.user.verification_status == VerificationStatus.VERIFIED.value

    @property
    def profile(self) -> SubletterProfile | None:
        if self.request is None or any(q not in self.answers for q in config.SUBLETTER_QUESTIONS):
            return None
        return SubletterProfile.of(self.request, self.answers)


def _rooms(session: Session, *, live_only: bool = True, ids: Iterable[int] | None = None) -> list[_Room]:
    statement = (select(Listing, Household, User)
                 .join(Household, Household.listing_id == Listing.id)
                 .join(User, User.id == Listing.sublessor_id))
    if live_only:
        statement = statement.where(Listing.status == ListingStatus.LIVE.value)
    if ids is not None:
        statement = statement.where(Listing.id.in_(list(ids)))
    landlords = {l.id: l for l in session.exec(select(Landlord))}
    documents: dict[int, OwnershipDocument] = {}
    for d in session.exec(select(OwnershipDocument).order_by(OwnershipDocument.id)):
        documents[d.landlord_id] = d  # the latest per landlord
    out = []
    for listing, household, sublessor in session.exec(statement.order_by(Listing.id)):
        if listing.lat is None or listing.lon is None:
            continue  # no commute estimate possible; services refuse such listings
        landlord = landlords.get(listing.landlord_id)
        out.append(_Room(listing, household, sublessor, bool(landlord and landlord.account_verified), landlord,
                         documents.get(listing.landlord_id)))
    return out


def _people(session: Session, ids: Iterable[int] | None = None) -> dict[int, _Person]:
    users = select(User).where(User.role == Role.SUBLETTER.value)
    if ids is not None:
        users = users.where(User.id.in_(list(ids)))
    found = {u.id: u for u in session.exec(users)}
    if not found:
        return {}
    keys = list(found)
    requests: dict[int, Request] = {}
    for r in session.exec(select(Request).where(Request.subletter_id.in_(keys), Request.active == True)  # noqa: E712
                          .order_by(Request.id)):
        requests[r.subletter_id] = r  # the newest active request wins
    answers: dict[int, dict[str, str]] = defaultdict(dict)
    for a in session.exec(select(ProfileAnswer).where(ProfileAnswer.user_id.in_(keys))):
        answers[a.user_id][a.question] = a.answer
    statuses: dict[int, list[str]] = defaultdict(list)
    for m in session.exec(select(Match).where(Match.subletter_id.in_(keys))):
        statuses[m.subletter_id].append(m.status)
    return {uid: _Person(u, requests.get(uid), dict(answers[uid]), elig.has_advanced_deal(statuses[uid]))
            for uid, u in found.items()}


def _check(room: _Room, person: _Person, already_swiped: bool) -> Eligibility:
    if person.request is None:
        return Eligibility(ok=False, failed=(elig.NO_ACTIVE_REQUEST,), date_overlap_frac=0.0, partial_overlap=False)
    return check_eligibility(
        room.eligibility_listing, EligibilityRequest.of(person.request),
        subletter_verified=person.verified, request_active=bool(person.request.active),
        subletter_has_advanced_deal=person.advanced_deal, already_swiped=already_swiped,
    )


def _pair_input(room: _Room, person: _Person, note: str | None = None) -> PairInput:
    profile = person.profile
    assert profile is not None
    listing = room.listing
    return PairInput(
        profile=profile, listing=ListingFacts.of(listing), household=HouseholdAnswers.of(room.household),
        commute=commute_for(float(listing.lat), float(listing.lon), profile.work_area),
        listing_key=listing_key(listing), user_key=user_key(person.user),
        note_present=bool(note and note.strip()),
    )


def _neighborhoods(session: Session) -> dict[int, tuple[int, str]]:
    """CF key -> (listing id, neighborhood) for every listing (liked rooms may no longer be live)."""
    return {listing_key(l): (l.id, l.neighborhood) for l in session.exec(select(Listing))}


def _subletter_swipes(session: Session, user_id: int) -> dict[int, bool]:
    """listing id -> liked, for one subletter's own swipes."""
    return {lid: bool(liked) for lid, liked in session.exec(
        select(Swipe.listing_id, Swipe.liked).where(Swipe.from_user_id == user_id))}


def _household_swipes(session: Session, listing: Listing) -> dict[int, bool]:
    """subletter id -> liked, for the household's swipes on this listing."""
    return {to: bool(liked) for to, liked in session.exec(
        select(Swipe.to_user_id, Swipe.liked).where(Swipe.from_user_id == listing.sublessor_id,
                                                    Swipe.listing_id == listing.id))}


def _household_swiped_me(session: Session, subletter_id: int, *, liked_only: bool = False) -> set[int]:
    """Listing ids whose own household swiped (or liked) this subletter."""
    statement = (select(Swipe.listing_id).join(Listing, Listing.id == Swipe.listing_id)
                 .where(Swipe.to_user_id == subletter_id, Swipe.from_user_id == Listing.sublessor_id))
    if liked_only:
        statement = statement.where(Swipe.liked == True)  # noqa: E712
    return set(session.exec(statement))


def _like_notes(session: Session, listing_id: int) -> dict[int, str | None]:
    """subletter id -> note, for the subletters who liked this listing."""
    rows = session.exec(select(Swipe.from_user_id, Swipe.note).join(User, User.id == Swipe.from_user_id)
                        .where(Swipe.listing_id == listing_id, Swipe.liked == True,  # noqa: E712
                               User.role == Role.SUBLETTER.value))
    return {uid: note for uid, note in rows}


# --- Decks (section 11.4) ---------------------------------------------------------------------


@dataclass(frozen=True)
class Deck:
    cards: tuple[Any, ...]  # ListingCard or SubletterCard, best first
    mode: ModelMode
    mode_label: str
    n_swipes: int  # "Learning from your swipes: n" (subletter deck)
    cf_weight: float  # the bar: w = n / (n + CF_K) in hybrid mode, else 0
    top_pick_id: int | None = None
    top_pick_is_new: bool = False  # the view asks services.remember_top_pick to keep it for today
    empty_message: str | None = None
    next_steps: tuple[str, ...] = ()
    failed_checks: dict[str, int] = field(default_factory=dict)  # why live rooms were left out


def _top_pick(session: Session, kind: str, owner_id: int, ids: Sequence[int]) -> tuple[int | None, bool]:
    """Section 11.4 / step 5 decision 7: one top pick per owner per demo day."""
    raw = db.get_setting(session, config.TOP_PICK_SETTING.format(kind=kind, id=owner_id))
    today = clock.now(session).date().isoformat()
    if raw:
        day, _, picked = raw.partition(":")
        if day == today:
            pid = int(picked)
            return (pid if pid in ids else None), False
    return (ids[0], True) if ids else (None, False)


def _listing_cards(session: Session, person: _Person, rooms: list[_Room], eligibilities: list[Eligibility],
                   models: Models, mode: ModelMode, cf_state: CFState | None,
                   *, use_history: bool = True) -> tuple[list[ListingCard], ModelMode]:
    # The subletter's own like notes (rooms in the contrast picker may already be liked): model B
    # reads note_present, and spotlight() / pair_score() count them too. Not with use_history=False,
    # which scores as at 0 swipes.
    notes = ({lid: note for lid, note in session.exec(
        select(Swipe.listing_id, Swipe.note).where(Swipe.from_user_id == person.user.id,
                                                   Swipe.liked == True))}  # noqa: E712
             if use_history else {})
    inputs = [_pair_input(r, person, notes.get(r.listing.id)) for r in rooms]
    if not use_history:
        inputs = [PairInput(i.profile, i.listing, i.household, i.commute) for i in inputs]
    scores = score_rows(inputs, models, mode, cf_state if use_history else None)
    used = scores[0].mode if scores else mode
    names = _neighborhoods(session) if used == ModelMode.HYBRID else {}
    cards = []
    for room, e, inp, sc in zip(rooms, eligibilities, inputs, scores):
        reasons, watch = explain(sc, inp, SUBLETTER, cf_reason_for(sc, inp, cf_state, names))
        l = room.listing
        warning = (f"Partial date overlap: covers {_pct(e.date_overlap_frac)}% of your dates"
                   if e.partial_overlap else None)
        cards.append(ListingCard(
            listing_id=l.id, neighborhood=l.neighborhood, rent=l.rent, start_date=l.start_date,
            end_date=l.end_date, dates_adjusted=l.dates_adjusted, room_type=l.room_type, beds=l.beds,
            baths=l.baths, facts=fact_chips(l), generated_description=l.generated_description,
            listing_text=l.listing_text, roommate_names=tuple(room.household.roommate_names),
            household=_household_labels(room.household), sublessor_id=room.sublessor.id,
            sublessor_name=room.sublessor.display_name, sublessor_school=room.sublessor.school,
            sublessor_verified=room.sublessor.verification_status == VerificationStatus.VERIFIED.value,
            badge=listing_badge(l), match_score=sc.match, match_pct=sc.pct, reasons=tuple(reasons),
            watchouts=tuple(watch), warning=warning, commute_label=inp.commute.label, top_pick=False,
            scores=_scores_dict(sc), trust=trust.room_chain(l, room.landlord, room.document),
        ))
    cards.sort(key=lambda c: (-c.match_score, c.listing_id))
    return cards, used


def _subletter_cards(session: Session, room: _Room, people: list[_Person], eligibilities: list[Eligibility],
                     notes: dict[int, str | None], models: Models, mode: ModelMode,
                     cf_state: CFState | None) -> tuple[list[SubletterCard], ModelMode]:
    inputs = [_pair_input(room, p, notes.get(p.user.id)) for p in people]
    scores = score_rows(inputs, models, mode, cf_state)
    used = scores[0].mode if scores else mode
    cards = []
    for person, e, inp, sc in zip(people, eligibilities, inputs, scores):
        reasons, watch = explain(sc, inp, HOUSEHOLD)
        u, r = person.user, person.request
        warning = (f"Partial date overlap: your room covers {_pct(e.date_overlap_frac)}% of their dates"
                   if e.partial_overlap else None)
        cards.append(SubletterCard(
            user_id=u.id, first_name=u.display_name, school=u.school, verified=person.verified,
            badge=config.SYNTHETIC_BADGE, is_audience=u.is_audience, start_date=r.start_date,
            end_date=r.end_date, answers=_answer_labels(person.answers), note=notes.get(u.id),
            match_score=sc.match, match_pct=sc.pct, reasons=tuple(reasons), watchouts=tuple(watch),
            warning=warning, top_pick=False, scores=_scores_dict(sc), trust=trust.person_chain(u),
        ))
    cards.sort(key=lambda c: (-c.match_score, c.user_id))
    return cards, used


def _mode_and_cf(session: Session, models: Models | None) -> tuple[Models, ModelMode, CFState | None]:
    models = models or get_models()
    mode = effective_mode(requested_mode(session), models)
    return models, mode, (get_cf_state(session, models) if mode == ModelMode.HYBRID else None)


NO_MATCH_STEPS = ("Widen your budget", "Pick a different work area or dates", "Join the waitlist")


def _subletter_empty_message(person: _Person | None) -> tuple[str, tuple[str, ...]]:
    if person is None:
        return "Pick a subletter profile first.", ()
    if not person.verified:
        return "Verify your school email to see rooms.", ("Use your school email address (.edu).",)
    if person.request is None:
        return "Tell us your dates, budget and work area to see rooms.", ()
    if person.profile is None:
        return "Answer the six profile questions to see rooms.", ()
    if person.advanced_deal:
        return "You have an active sublet, so your deck is paused.", ()
    return "No rooms match yet.", NO_MATCH_STEPS


def _listing_candidates(session: Session, person: _Person, *, swiped: Callable[[_Room], bool],
                        ids: Iterable[int] | None = None) -> tuple[list[_Room], list[Eligibility], Counter]:
    rooms, eligibilities, failed = [], [], Counter()
    for room in _rooms(session, ids=ids):
        e = _check(room, person, swiped(room))
        if e.ok:
            rooms.append(room)
            eligibilities.append(e)
        else:
            failed.update(e.failed)
    return rooms, eligibilities, failed


def subletter_deck(user_id: int, *, session: Session | None = None, models: Models | None = None) -> Deck:
    """The subletter's swipe deck (section 11.4): eligible live rooms they haven't swiped, best
    match first, re-scored on every call (so after every swipe)."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        person = _people(s, [user_id]).get(user_id)
        n = 0
        if person is not None:
            n = cf_state.n_swipes(user_key(person.user)) if cf_state else len(_subletter_swipes(s, user_id))
        weight = cf.cf_weight(n) if mode == ModelMode.HYBRID else 0.0
        if person is None or person.profile is None or not person.verified:
            message, steps = _subletter_empty_message(person)
            return Deck((), mode, mode_label(mode), n, weight, empty_message=message, next_steps=steps)
        own = _subletter_swipes(s, user_id)
        rooms, eligibilities, failed = _listing_candidates(s, person, swiped=lambda r: r.listing.id in own)
        cards, used = _listing_cards(s, person, rooms, eligibilities, models, mode, cf_state)
        pick, new = _top_pick(s, "subletter", user_id, [c.listing_id for c in cards])
        cards = [c if c.listing_id != pick else _with_top_pick(c) for c in cards]
        message, steps = (None, ()) if cards else _subletter_empty_message(person)
        return Deck(tuple(cards), used, mode_label(used), n, weight if used == ModelMode.HYBRID else 0.0,
                    top_pick_id=pick, top_pick_is_new=new, empty_message=message, next_steps=steps,
                    failed_checks=dict(failed))


@dataclass(frozen=True)
class DeckOrder:
    """One subletter's deck order, for a preset that swipes the top card again and again
    (LIVE_BACKUP's 8 swipes, section 15.4, which must load in under 2 s).

    The eligible rooms and their content scores are computed once (`deck_order`); `top()` then
    re-ranks the rooms not swiped yet with the current CF state, as subletter_deck re-scores after
    every swipe, without building every card's reasons. Only the CF part of a score changes with
    the subletter's own swipes, so `top()` is subletter_deck(...).cards[0] as long as nothing
    else changes meanwhile (no room goes live or on hold, no request changes, no like note).
    """

    user_id: int
    user_key: int
    listing_keys: dict[int, int]  # listing id -> CF key, in deck-candidate order
    scores: dict[int, PairScore]  # listing id -> score when the order was built
    models: Models
    mode: ModelMode  # the mode that scored them (a failing model already fell back to rules)

    def top(self, *, session: Session | None = None) -> int | None:
        """The listing id the deck would show first now, or None when every room is swiped."""
        with _session(session) as s:
            own = _subletter_swipes(s, self.user_id)
            remaining = [lid for lid in self.listing_keys if lid not in own]
            if not remaining:
                return None
            if self.mode != ModelMode.HYBRID:
                match = {lid: self.scores[lid].match for lid in remaining}
            else:
                cf_state = get_cf_state(s, self.models)
                liked, passed = cf_state.history(self.user_key)
                probs: dict[int, float | None] = {}
                if liked or passed:
                    probs = cf.probabilities(cf_state.model, self.models.calibration, liked, passed,
                                             [self.listing_keys[lid] for lid in remaining])
                n = cf_state.n_swipes(self.user_key)
                match = {}
                for lid in remaining:
                    sc = self.scores[lid]
                    p_a, _ = _blend_a(sc.p_a_content, probs.get(self.listing_keys[lid]), n, True)
                    match[lid] = math.sqrt(p_a * sc.p_b)
            return min(remaining, key=lambda lid: (-match[lid], lid))  # the deck's sort


def deck_order(user_id: int, *, session: Session | None = None, models: Models | None = None) -> DeckOrder | None:
    """Build a DeckOrder for this subletter (None when they have no deck: unverified, no request)."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        person = _people(s, [user_id]).get(user_id)
        if person is None or person.profile is None or not person.verified:
            return None
        own = _subletter_swipes(s, user_id)
        rooms, _, _ = _listing_candidates(s, person, swiped=lambda r: r.listing.id in own)
        notes = {lid: note for lid, note in s.exec(
            select(Swipe.listing_id, Swipe.note).where(Swipe.from_user_id == user_id, Swipe.liked == True))}  # noqa: E712
        inputs = [_pair_input(r, person, notes.get(r.listing.id)) for r in rooms]
        scores = score_rows(inputs, models, mode, cf_state)
        used = scores[0].mode if scores else mode
        return DeckOrder(user_id, user_key(person.user), {r.listing.id: i.listing_key for r, i in zip(rooms, inputs)},
                         {r.listing.id: sc for r, sc in zip(rooms, scores)}, models, used)


def _with_top_pick(card: Any) -> Any:
    from dataclasses import replace

    return replace(card, top_pick=True)


def likes_you_subletter(user_id: int, *, session: Session | None = None, models: Models | None = None) -> list[ListingCard]:
    """Rooms whose household liked this subletter and that they haven't swiped yet (section 14.3)."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        person = _people(s, [user_id]).get(user_id)
        if person is None or person.profile is None:
            return []
        liked_me = _household_swiped_me(s, user_id, liked_only=True)
        own = _subletter_swipes(s, user_id)
        ids = [lid for lid in sorted(liked_me) if lid not in own]
        if not ids:
            return []
        rooms, eligibilities, _ = _listing_candidates(s, person, swiped=lambda r: False, ids=ids)
        return _listing_cards(s, person, rooms, eligibilities, models, mode, cf_state)[0]


def _room(session: Session, listing_id: int) -> _Room | None:
    found = _rooms(session, live_only=False, ids=[listing_id])
    return found[0] if found else None


def sublessor_deck(listing_id: int, *, session: Session | None = None, models: Models | None = None) -> Deck:
    """The household's deck of subletters for one listing (section 11.4)."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        room = _room(s, listing_id)
        if room is None:
            return Deck((), mode, mode_label(mode), 0, 0.0, empty_message="Pick a listing first.")
        if room.listing.status != ListingStatus.LIVE.value:
            return Deck((), mode, mode_label(mode), 0, 0.0,
                        empty_message="Your listing isn't live, so there is no one to swipe yet.")
        seen = _household_swipes(s, room.listing)
        cards, used = _household_candidates_cards(s, room, models, mode, cf_state, swiped=lambda uid: uid in seen)
        pick, new = _top_pick(s, "listing", listing_id, [c.user_id for c in cards])
        cards = [c if c.user_id != pick else _with_top_pick(c) for c in cards]
        message = None if cards else "No subletters to show yet."
        return Deck(tuple(cards), used, mode_label(used), len(seen), 0.0, top_pick_id=pick,
                    top_pick_is_new=new, empty_message=message)


def _household_candidates_cards(session: Session, room: _Room, models: Models, mode: ModelMode,
                                cf_state: CFState | None, *, swiped: Callable[[int], bool],
                                ids: Iterable[int] | None = None,
                                everyone: dict[int, _Person] | None = None) -> tuple[list[SubletterCard], ModelMode]:
    """`everyone`: the subletters already loaded with `_people(session)`, to reuse across rooms."""
    people, eligibilities = [], []
    pool = everyone if everyone is not None and ids is None else _people(session, ids)
    for person in pool.values():
        if person.profile is None:
            continue
        e = _check(room, person, swiped(person.user.id))
        if e.ok:
            people.append(person)
            eligibilities.append(e)
    notes = _like_notes(session, room.listing.id)
    return _subletter_cards(session, room, people, eligibilities, notes, models, mode, cf_state)


def likes_you_listing(listing_id: int, *, session: Session | None = None, models: Models | None = None) -> list[SubletterCard]:
    """Subletters who liked this room and the household hasn't swiped yet (section 11.4)."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        room = _room(s, listing_id)
        if room is None or room.listing.status != ListingStatus.LIVE.value:
            return []
        seen = _household_swipes(s, room.listing)
        ids = [uid for uid in _like_notes(s, listing_id) if uid not in seen]
        if not ids:
            return []
        return _household_candidates_cards(s, room, models, mode, cf_state, swiped=lambda uid: False, ids=ids)[0]


# --- Single pairs (used by services for swipe snapshots and checks) ----------------------------


def eligibility_for(subletter_id: int, listing_id: int, side: Side, *, session: Session) -> Eligibility:
    """Section 11.1 for one pair. `side` says whose swipes count as "already swiped"."""
    person = _people(session, [subletter_id]).get(subletter_id)
    room = _room(session, listing_id)
    if person is None or room is None:
        return Eligibility(ok=False, failed=(elig.NO_ACTIVE_REQUEST,), date_overlap_frac=0.0, partial_overlap=False)
    if side == SUBLETTER:
        swiped = listing_id in _subletter_swipes(session, subletter_id)
    else:
        swiped = subletter_id in _household_swipes(session, room.listing)
    return _check(room, person, swiped)


def pair_score(subletter_id: int, listing_id: int, *, session: Session, models: Models | None = None) -> PairScore | None:
    """The match score both windows show for this pair (None without a complete profile)."""
    models, mode, cf_state = _mode_and_cf(session, models)
    person = _people(session, [subletter_id]).get(subletter_id)
    room = _room(session, listing_id)
    if person is None or room is None or person.profile is None:
        return None
    note = _like_notes(session, listing_id).get(subletter_id)
    return score_rows([_pair_input(room, person, note)], models, mode, cf_state)[0]


# --- Audience spotlight (section 11.4) --------------------------------------------------------

HOUSEHOLD_INELIGIBLE_TEXT = {
    elig.LISTING_NOT_LIVE: "your listing isn't live",
    elig.LANDLORD_NOT_VERIFIED: "your landlord account isn't verified",
    elig.SUBLETTER_NOT_VERIFIED: "their school email isn't verified yet",
    elig.NO_ACTIVE_REQUEST: "they have no active request",
    elig.SUBLETTER_HAS_DEAL: "they already have an active sublet",
    elig.DATES: "it doesn't fit their request (dates, budget or needs)",
    elig.BUDGET: "it doesn't fit their request (dates, budget or needs)",
    elig.STEP_FREE: "it doesn't fit their request (dates, budget or needs)",
    elig.ALREADY_SWIPED: "you already swiped on them",
}


@dataclass(frozen=True)
class Spotlight:
    """The pinned "Audience profile" card in the sublessor window (section 11.4)."""

    card: SubletterCard | None
    rank: int | None
    of: int
    eligible: bool
    message: str  # "Ranked #3 of 41 for this room", or why the profile can't be shown
    household_liked: bool | None  # the household's swipe on the profile, if any


def spotlight(listing_id: int, *, session: Session | None = None, models: Models | None = None) -> Spotlight | None:
    """The audience profile's match % and rank in this household's list (None without one)."""
    with _session(session) as s:
        raw = db.get_setting(s, SettingKey.AUDIENCE_USER_ID)
        if not raw:
            return None
        audience_id = int(raw)
        models, mode, cf_state = _mode_and_cf(s, models)
        room = _room(s, listing_id)
        person = _people(s, [audience_id]).get(audience_id)
        if room is None or person is None:
            return None
        seen = _household_swipes(s, room.listing)
        own = _check(room, person, already_swiped=False)
        if not own.ok or person.profile is None:
            why = HOUSEHOLD_INELIGIBLE_TEXT.get(own.failed[0] if own.failed else elig.NO_ACTIVE_REQUEST)
            return Spotlight(None, None, 0, False, f"Not shown for this room: {why}.", seen.get(audience_id))
        card, rank, of = _household_rank(s, room, audience_id, models, mode, cf_state)
        return Spotlight(card, rank, of, True, f"Ranked #{rank} of {of} for this room", seen.get(audience_id))


def _household_rank(session: Session, room: _Room, subletter_id: int, models: Models, mode: ModelMode,
                    cf_state: CFState | None, everyone: dict[int, _Person] | None = None,
                    ) -> tuple[SubletterCard, int, int]:
    """(card, rank, list length) of one subletter in this household's list: the household's
    eligible, not-yet-swiped subletters plus this one, best first (what the spotlight shows). The
    subletter must be eligible for the room from the household side, swipe aside."""
    seen = _household_swipes(session, room.listing)
    cards, _ = _household_candidates_cards(
        session, room, models, mode, cf_state, swiped=lambda uid: uid in seen and uid != subletter_id,
        everyone=everyone)
    rank = next(i for i, c in enumerate(cards, start=1) if c.user_id == subletter_id)
    return cards[rank - 1], rank, len(cards)


def in_bottom_half(rank: int, of: int) -> bool:
    """Rank below the middle of a list of `of` (8 or lower of 14, 9 or lower of 15; never 1 of 1)."""
    return 2 * rank > of + 1


# --- Admin: ranking before and after swipes (L6) ----------------------------------------------


@dataclass(frozen=True)
class RankRow:
    listing_id: int
    neighborhood: str
    match_pct: int
    rank: int  # 1 = top of this column
    other_rank: int  # the same room's rank in the other column


@dataclass(frozen=True)
class RankingBeforeAfter:
    before: tuple[RankRow, ...]  # top rooms at 0 swipes
    now: tuple[RankRow, ...]  # top rooms now
    left_out: int  # eligible rooms the profile already swiped (in neither column)


def ranking_before_after(user_id: int, top: int = 5, *, session: Session | None = None,
                         models: Models | None = None) -> RankingBeforeAfter:
    """L6: the rooms still in the deck, ranked as at 0 swipes (no history: content only) and as
    the deck ranks them now. Both columns rank the same rooms, so a room's move is its change of
    rank; rooms the profile has swiped are in neither (step 8 follow-up A, 2026-12-03)."""
    with _session(session) as s:
        models, mode, _ = _mode_and_cf(s, models)
        person = _people(s, [user_id]).get(user_id)
        if person is None or person.profile is None:
            return RankingBeforeAfter((), (), 0)
        now = subletter_deck(user_id, session=s, models=models).cards
        own = _subletter_swipes(s, user_id)
        rooms, eligibilities, _ = _listing_candidates(s, person, swiped=lambda r: r.listing.id in own)
        before, _ = _listing_cards(s, person, rooms, eligibilities, models, mode, None, use_history=False)
        swiped_ok = sum(1 for room in _rooms(s, ids=list(own)) if _check(room, person, False).ok)
        rank_before = {c.listing_id: i for i, c in enumerate(before, start=1)}
        rank_now = {c.listing_id: i for i, c in enumerate(now, start=1)}

        def rows(cards, mine, other):
            return tuple(RankRow(c.listing_id, c.neighborhood, c.match_pct, mine[c.listing_id],
                                 other.get(c.listing_id, 0)) for c in cards[:top])

        return RankingBeforeAfter(rows(before, rank_before, rank_now), rows(now, rank_now, rank_before),
                                  swiped_ok)


# --- Contrast pair (section 11.6) -------------------------------------------------------------


@dataclass(frozen=True)
class ContrastPair:
    a_listing_id: int
    b_listing_id: int
    a_score: float
    b_score: float
    a_sublessor_id: int
    b_sublessor_id: int
    a_landlord_user_id: int | None
    b_landlord_user_id: int | None
    summary: str  # "A: Maya, 84% · B: Sam, 31%"
    warning: str | None  # gap under CONTRAST_MIN_GAP
    b_rank: int | None = None  # the profile's rank in B's household list ...
    b_of: int | None = None  # ... of this many (what B's spotlight shows)

    @property
    def gap(self) -> float:
        return self.a_score - self.b_score


def _contrast_a(open_cards: list[ListingCard], cards: list[ListingCard],
                listings: dict[int, Listing]) -> ListingCard | None:
    """Section 11.6 A: the top room the subletter hasn't passed, unless that room is synthetic and
    a real room (source "scraped") scores within CONTRAST_REAL_A_WITHIN of it with the gap rule
    still holding for it (some other room at least CONTRAST_MIN_GAP below); then the best such
    real room (team decision B2, 2026-12-03). Cards are best first."""
    if not open_cards:
        return None
    top = open_cards[0]
    if listings[top.listing_id].source == ListingSource.SCRAPED.value:
        return top
    for c in open_cards:
        if top.match_score - c.match_score > config.CONTRAST_REAL_A_WITHIN:
            break
        if listings[c.listing_id].source != ListingSource.SCRAPED.value:
            continue
        lowest_other = min((o.match_score for o in cards if o.listing_id != c.listing_id), default=None)
        if lowest_other is not None and c.match_score - lowest_other >= config.CONTRAST_MIN_GAP:
            return c
    return top


def pick_contrast_pair(subletter_id: int, *, session: Session | None = None,
                       models: Models | None = None) -> ContrastPair | None:
    """A = the best-scoring room the subletter hasn't passed, or a real room within
    CONTRAST_REAL_A_WITHIN of it when that one is synthetic (`_contrast_a`). B (pre-step-7 Part 0 B, for L9's low
    rank): among the other rooms that give a gap of at least CONTRAST_MIN_GAP, the lowest-scoring
    one whose household list has the profile in its bottom half; if none does, the worst of the
    rest (section 11.6). Both are eligible from the household side (decision 9). Computes only;
    services.save_contrast_pair saves."""
    with _session(session) as s:
        models, mode, cf_state = _mode_and_cf(s, models)
        person = _people(s, [subletter_id]).get(subletter_id)
        if person is None or person.profile is None:
            return None
        hh_seen = _household_swiped_me(s, subletter_id)
        rooms, eligibilities, _ = _listing_candidates(s, person, swiped=lambda r: r.listing.id in hh_seen)
        cards, _ = _listing_cards(s, person, rooms, eligibilities, models, mode, cf_state)
        passed = {lid for lid, liked in _subletter_swipes(s, subletter_id).items() if not liked}
        listings = {r.listing.id: r.listing for r in rooms}
        a = _contrast_a([c for c in cards if c.listing_id not in passed], cards, listings)
        rest = [c for c in cards if a is not None and c.listing_id != a.listing_id]
        if a is None or not rest:
            return None
        by_id = {r.listing.id: r for r in rooms}
        everyone = _people(s)
        ranks: dict[int, tuple[int, int]] = {}

        def rank_of(card: ListingCard) -> tuple[int, int]:
            if card.listing_id not in ranks:
                _, rank, of = _household_rank(s, by_id[card.listing_id], subletter_id, models, mode,
                                              cf_state, everyone)
                ranks[card.listing_id] = (rank, of)
            return ranks[card.listing_id]

        gap_rooms = [c for c in reversed(rest) if a.match_score - c.match_score >= config.CONTRAST_MIN_GAP]
        b = next((c for c in gap_rooms if in_bottom_half(*rank_of(c))), rest[-1])  # lowest score first
        b_rank, b_of = rank_of(b)
        landlords = {l.id: l.user_id for l in s.exec(select(Landlord))}
        gap = a.match_score - b.match_score
        warning = None
        if gap < config.CONTRAST_MIN_GAP:
            warning = (f"The gap is only {round(100 * gap)} points (target {round(100 * config.CONTRAST_MIN_GAP)}); "
                       "this is the largest available for this profile.")
        return ContrastPair(
            a_listing_id=a.listing_id, b_listing_id=b.listing_id, a_score=a.match_score, b_score=b.match_score,
            a_sublessor_id=a.sublessor_id, b_sublessor_id=b.sublessor_id,
            a_landlord_user_id=landlords.get(listings[a.listing_id].landlord_id),
            b_landlord_user_id=landlords.get(listings[b.listing_id].landlord_id),
            summary=f"A: {a.sublessor_name}, {a.match_pct}% · B: {b.sublessor_name}, {b.match_pct}%",
            warning=warning, b_rank=b_rank, b_of=b_of,
        )
