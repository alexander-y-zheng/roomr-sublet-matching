"""Train and evaluate the matching models, write models/ and the model card (CLAUDE.md 12.3-12.5).

Run from demo/:  python -m ml.train  [--data DIR] [--models DIR]

What it does, in order (fixed seeds and deterministic LightGBM: two runs give identical files):
1. Features for every generated swipe, from core.features.pair_features (the app's function).
2. Split by person (section 12.5): held-out subletters (20%) by subletter, held-out households
   (20%) by listing. Model A trains on the other subletters' swipes; model B on the other
   listings' household swipes, leaving out every pair with a held-out subletter (step 4
   decision 2), so neither model has seen a held-out subletter's pair. Early stopping uses a
   second by-person split of the training side only.
3. Model A (subletter side) and model B (household side): LightGBM with the monotone constraints
   of section 12.3; a logistic-regression baseline on the same features (model card only).
4. CF calibration (section 12.4): Platt scaling of raw CF scores, fitted on training subletters
   only (each fold scored with similarities from the other folds, first k swipes as history).
5. Evaluation on held-out subletters: comparison table (mutual likes) and learning curve
   (subletter likes). CF similarities come from training subletters only; a held-out user's
   history is their first k swipes by `seq`. Every method ranks the same cards (decision 4).
6. models/: content_a.txt, content_b.txt, baseline_lr.joblib, cf_calibration.json,
   model_card.json. The shipped boosters are the ones evaluated (decision 3).
7. Prints (never saves) learned effects next to ml/data/hidden_truth.json. That file is read
   only for this printout: nothing above reads it, and training with it deleted gives the same
   files (a test checks).

This module never imports ml.generator_config or ml.generate_training_data (section 12.2 step 8).
"""

import argparse
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupShuffleSplit, KFold
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler

from core import cf, commute, config, rules
from core.features import (
    FEATURES_A, FEATURES_ALL, FEATURES_B, HouseholdAnswers, ListingFacts, SubletterProfile,
    as_bool, monotone_constraints, pair_features,
)

DATA_FILES = ("listings.csv", "users.csv", "swipes.csv")
HIDDEN_TRUTH_NAME = "hidden_truth.json"
METHODS = ("random", "rule", "logistic", "lightgbm", "hybrid")
METHOD_LABELS = {
    "random": "Random order", "rule": "Rule score", "logistic": "Logistic regression",
    "lightgbm": "LightGBM content", "hybrid": f"Hybrid after {config.HYBRID_TABLE_K} swipes",
}


# --- 1. Data ---------------------------------------------------------------------------------


@dataclass
class Data:
    a: pd.DataFrame  # subletter swipes: user_id, listing_id, seq, liked, has_note, mutual, features
    b: pd.DataFrame  # household swipes: user_id (the subletter), listing_id, seq, liked, features
    listings: pd.DataFrame
    subletters: pd.DataFrame
    hashes: dict[str, str]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_data(data_dir: Path) -> Data:
    """Read the generated CSVs and compute the section 12.1 features for every swipe."""
    data_dir = Path(data_dir)
    listings = pd.read_csv(data_dir / "listings.csv", dtype={"zip": str})
    users = pd.read_csv(data_dir / "users.csv")
    swipes = pd.read_csv(data_dir / "swipes.csv", dtype={"note": str}, keep_default_na=False)
    subletters = users[users["role"] == "subletter"].copy()

    facts = {int(r["pool_id"]): ListingFacts.from_record(r) for r in listings.to_dict("records")}
    households = {int(r["pool_id"]): HouseholdAnswers.from_record(r) for r in listings.to_dict("records")}
    profiles = {int(r["user_id"]): SubletterProfile.from_record(r) for r in subletters.to_dict("records")}
    commute_cache: dict[tuple[int, str], int] = {}

    def features(pid: int, uid: int, note: bool) -> dict[str, float]:
        key = (pid, profiles[uid].work_area)
        if key not in commute_cache:
            f = facts[pid]
            commute_cache[key] = commute.commute_min(f.lat, f.lon, profiles[uid].work_area)
        return pair_features(facts[pid], households[pid], profiles[uid],
                             commute_min=commute_cache[key], note_present=note)

    sub = swipes[swipes["side"] == "subletter"]
    hh = swipes[swipes["side"] == "household"]
    household_said = {(int(r.listing_id), int(r.to_user_id)): as_bool(r.liked) for r in hh.itertuples()}
    note_on_like = {(int(r.listing_id), int(r.from_user_id)): bool(r.note) for r in sub.itertuples()}

    a_rows = []
    for r in sub.itertuples():
        pid, uid, liked = int(r.listing_id), int(r.from_user_id), as_bool(r.liked)
        if liked and (pid, uid) not in household_said:
            raise ValueError(f"Like of listing {pid} by subletter {uid} has no household decision.")
        a_rows.append({"user_id": uid, "listing_id": pid, "seq": int(r.seq), "liked": liked,
                       "has_note": bool(r.note), "mutual": liked and household_said[(pid, uid)],
                       **features(pid, uid, note=False)})  # note_present is household side only
    b_rows = []
    for r in hh.itertuples():
        pid, uid = int(r.listing_id), int(r.to_user_id)
        b_rows.append({"user_id": uid, "listing_id": pid, "seq": int(r.seq), "liked": as_bool(r.liked),
                       **features(pid, uid, note=note_on_like.get((pid, uid), False))})
    return Data(a=pd.DataFrame(a_rows), b=pd.DataFrame(b_rows), listings=listings,
                subletters=subletters, hashes={n: _sha256(data_dir / n) for n in DATA_FILES})


# --- 2. Split by person ----------------------------------------------------------------------


@dataclass(frozen=True)
class Split:
    test_subletters: frozenset[int]
    test_listings: frozenset[int]
    a_train: np.ndarray  # boolean masks over Data.a / Data.b rows
    a_test: np.ndarray
    b_train: np.ndarray
    b_test: np.ndarray


def _held_out_groups(groups: pd.Series, fraction: float, seed: int) -> frozenset[int]:
    gss = GroupShuffleSplit(n_splits=1, test_size=fraction, random_state=seed)
    _, test_idx = next(gss.split(np.zeros(len(groups)), groups=groups.to_numpy()))
    return frozenset(int(g) for g in groups.iloc[test_idx].unique())


def make_split(data: Data) -> Split:
    """Section 12.5: GroupShuffleSplit 80/20 by subletter (model A) and by listing (model B).
    Model B's training rows also exclude every held-out subletter (step 4 decision 2)."""
    test_subs = _held_out_groups(data.a["user_id"], config.TEST_FRACTION, config.SEED)
    test_listings = _held_out_groups(data.b["listing_id"], config.TEST_FRACTION, config.SEED + 1)
    a_test = data.a["user_id"].isin(test_subs).to_numpy()
    b_test = data.b["listing_id"].isin(test_listings).to_numpy()
    b_train = ~b_test & ~data.b["user_id"].isin(test_subs).to_numpy()
    return Split(test_subletters=test_subs, test_listings=test_listings,
                 a_train=~a_test, a_test=a_test, b_train=b_train, b_test=b_test)


# --- 3. Content models and baseline ----------------------------------------------------------


@dataclass
class ContentFit:
    booster: lgb.Booster
    best_iteration: int
    n_fit: int
    n_validation: int
    validation_groups: frozenset[int]


def fit_content(frame: pd.DataFrame, features: tuple[str, ...], group_column: str) -> ContentFit:
    """LightGBM with monotone constraints (section 12.3); early stopping on a by-person split of
    `frame` (the training side), so held-out people never choose the number of trees."""
    groups = frame[group_column]
    validation = _held_out_groups(groups, config.VALIDATION_FRACTION, config.SEED + 2)
    val = groups.isin(validation).to_numpy()
    X, y = frame[list(features)], frame["liked"].astype(int)
    model = lgb.LGBMClassifier(**config.LGBM_PARAMS, **config.LGBM_FIXED_PARAMS,
                               monotone_constraints=monotone_constraints(features))
    model.fit(X[~val], y[~val], eval_X=X[val], eval_y=y[val], eval_metric="binary_logloss",
              callbacks=[lgb.early_stopping(config.EARLY_STOPPING_ROUNDS, verbose=False)])
    best = int(model.best_iteration_ or config.LGBM_PARAMS["n_estimators"])
    return ContentFit(booster=model.booster_, best_iteration=best, n_fit=int((~val).sum()),
                      n_validation=int(val.sum()), validation_groups=validation)


def fit_baseline(frame: pd.DataFrame, features: tuple[str, ...]) -> Pipeline:
    """Logistic regression on standardized features: the model card's baseline, never ranks."""
    pipe = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    pipe.fit(frame[list(features)], frame["liked"].astype(int))
    return pipe


# --- 4. CF calibration -----------------------------------------------------------------------


def swipe_triples(frame: pd.DataFrame) -> list[cf.Swipe]:
    return list(zip(frame["user_id"].astype(int), frame["listing_id"].astype(int), frame["liked"].astype(bool)))


@dataclass(frozen=True)
class History:
    """One subletter's swipes in `seq` order."""

    listing_ids: np.ndarray
    liked: np.ndarray

    @classmethod
    def of(cls, swipes: pd.DataFrame) -> "History":
        ordered = swipes.sort_values("seq", kind="stable")
        return cls(ordered["listing_id"].to_numpy(dtype=int), ordered["liked"].to_numpy(dtype=bool))

    def first_k(self, k: int) -> tuple[list[int], list[int]]:
        """(liked, passed) listing ids among the first k swipes by seq."""
        ids, liked = self.listing_ids[:k], self.liked[:k]
        return ids[liked].tolist(), ids[~liked].tolist()


def fit_cf_calibration(a_train: pd.DataFrame, listing_ids: list[int]) -> tuple[cf.Calibration, int]:
    """Platt scaling of raw CF scores on training subletters only (section 12.4).

    Training subletters are split into folds; each fold is scored with similarities built from
    the other folds, revealing each user's first k swipes (every k > 0 of the learning curve)
    and scoring the rest. Pairs with no CF evidence are skipped (they get w = 0 anyway).
    """
    users = np.array(sorted(a_train["user_id"].unique()))
    folds = KFold(n_splits=config.CF_CALIBRATION_FOLDS, shuffle=True, random_state=config.SEED)
    xs: list[float] = []
    ys: list[int] = []
    for _, fold_idx in folds.split(users):
        in_fold = a_train["user_id"].isin(set(users[fold_idx]))
        model = cf.build(swipe_triples(a_train[~in_fold]), listing_ids)
        for _, swipes in a_train[in_fold].groupby("user_id", sort=True):
            history = History.of(swipes)
            for k in (k for k in config.LEARNING_CURVE_K if k > 0):
                if len(history.listing_ids) <= k:
                    continue
                liked, passed = history.first_k(k)
                rest = history.listing_ids[k:].tolist()
                raw = cf.raw_scores(model, liked, passed, rest)
                for lid, label in zip(rest, history.liked[k:]):
                    if raw[lid] is not None:
                        xs.append(raw[lid])
                        ys.append(int(label))
    lr = LogisticRegression(C=1e4, max_iter=1000)
    lr.fit(np.array(xs).reshape(-1, 1), np.array(ys))
    return cf.Calibration(a=float(lr.coef_[0][0]), b=float(lr.intercept_[0])), len(xs)


# --- 5. Evaluation ---------------------------------------------------------------------------


def precision_at(cards: pd.DataFrame, score: str, label: str) -> np.ndarray:
    """Per-user precision@PRECISION_AT: share of the top cards (highest `score`) with `label`.
    Missing scores rank last; ties break by the fixed `tiebreak` column (same for every method)."""
    out = []
    for _, g in cards.groupby("user_id", sort=True):
        s = g[score].to_numpy(dtype=float)
        s = np.where(np.isnan(s), -np.inf, s)
        order = np.lexsort((g["tiebreak"].to_numpy(), -s))
        out.append(g[label].to_numpy()[order[: config.PRECISION_AT]].mean())
    return np.array(out, dtype=float)


def expected_random_precision(cards: pd.DataFrame, label: str) -> np.ndarray:
    """Expected precision@k of a random order: the user's label rate among their cards."""
    return cards.groupby("user_id", sort=True)[label].mean().to_numpy(dtype=float)


def _summary(values: np.ndarray) -> dict[str, float]:
    n = len(values)
    se = float(values.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    return {"mean": float(values.mean()), "se": se}


def eval_cards(data: Data, split: Split) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(cards, histories): held-out subletters with at least EVAL_MIN_SWIPES swipes; cards are
    their swipes from EVAL_FROM_SEQ on, histories all their swipes (first k are revealed)."""
    test = data.a[split.a_test]
    counts = test.groupby("user_id")["seq"].count()
    keep = counts[counts >= config.EVAL_MIN_SWIPES].index
    histories = test[test["user_id"].isin(keep)]
    cards = histories[histories["seq"] >= config.EVAL_FROM_SEQ].copy()
    rng = np.random.default_rng(config.SEED)
    cards["tiebreak"] = rng.permutation(len(cards))
    return cards.reset_index(drop=True), histories


def score_cards(cards: pd.DataFrame, histories: pd.DataFrame, booster_a: lgb.Booster,
                booster_b: lgb.Booster, baseline: dict[str, Pipeline], cf_model: cf.CFModel,
                calibration: cf.Calibration) -> pd.DataFrame:
    """Every method's score for every card. pB uses note_present = 0: a note exists only on a
    like, so the ranking may not see it (it would give the answer away)."""
    cards = cards.copy()
    xa = cards[list(FEATURES_A)]
    xb = cards[list(FEATURES_B)].assign(note_present=0.0)
    cards["p_a"] = booster_a.predict(xa)
    cards["p_b"] = booster_b.predict(xb)
    cards["lr_a"] = baseline["a"].predict_proba(xa)[:, 1]
    cards["lr_b"] = baseline["b"].predict_proba(xb)[:, 1]
    cards["rule"] = [rules.rule_score(f).total for f in cards[list(FEATURES_ALL)].to_dict("records")]
    by_user = {int(u): History.of(g) for u, g in histories.groupby("user_id", sort=True)}
    groups = {int(u): np.asarray(idx) for u, idx in cards.groupby("user_id", sort=True).indices.items()}
    listing = cards["listing_id"].to_numpy(dtype=int)
    p_a = cards["p_a"].to_numpy()
    for k in config.LEARNING_CURVE_K:
        p_cf = np.full(len(cards), np.nan)
        hybrid = p_a.copy()
        for user, idx in groups.items():
            liked, passed = by_user[user].first_k(k)
            probs = cf.probabilities(cf_model, calibration, liked, passed, listing[idx].tolist())
            for i in idx:
                p = probs[int(listing[i])]
                w = cf.cf_weight(k, has_evidence=p is not None)
                hybrid[i] = cf.blend(float(p_a[i]), p, w)
                p_cf[i] = np.nan if p is None else p
        cards[f"cf_k{k}"] = p_cf
        cards[f"hybrid_k{k}"] = hybrid
    cards["match_lightgbm"] = np.sqrt(cards["p_a"] * cards["p_b"])
    cards["match_logistic"] = np.sqrt(cards["lr_a"] * cards["lr_b"])
    cards["match_hybrid"] = np.sqrt(cards[f"hybrid_k{config.HYBRID_TABLE_K}"] * cards["p_b"])
    return cards


def comparison_table(cards: pd.DataFrame) -> list[dict[str, Any]]:
    """Section 12.5: ROC AUC and precision@5 of mutual likes on the held-out cards."""
    columns = {"rule": "rule", "logistic": "match_logistic", "lightgbm": "match_lightgbm",
               "hybrid": "match_hybrid"}
    y = cards["mutual"].astype(int)
    rows = [{"method": "random", "label": METHOD_LABELS["random"], "roc_auc": 0.5,
             "precision_at_5": _summary(expected_random_precision(cards, "mutual"))}]
    for method in METHODS[1:]:
        col = columns[method]
        rows.append({"method": method, "label": METHOD_LABELS[method],
                     "roc_auc": float(roc_auc_score(y, cards[col])),
                     "precision_at_5": _summary(precision_at(cards, col, "mutual"))})
    return rows


def learning_curve(cards: pd.DataFrame) -> dict[str, Any]:
    """Section 12.5: precision@5 of subletter likes after revealing the first k swipes."""
    curve: dict[str, Any] = {"k": list(config.LEARNING_CURVE_K), "random": [], "content": [],
                             "cf_only": [], "hybrid": [], "hybrid_minus_content": []}
    random = _summary(expected_random_precision(cards, "liked"))
    content = precision_at(cards, "p_a", "liked")
    for k in config.LEARNING_CURVE_K:
        hybrid = precision_at(cards, f"hybrid_k{k}", "liked")
        curve["random"].append(random)
        curve["content"].append(_summary(content))
        curve["cf_only"].append(_summary(precision_at(cards, f"cf_k{k}", "liked")))
        curve["hybrid"].append(_summary(hybrid))
        curve["hybrid_minus_content"].append(_summary(hybrid - content))
    return curve


def model_aucs(data: Data, split: Split, booster_a: lgb.Booster, booster_b: lgb.Booster,
               baseline: dict[str, Pipeline]) -> dict[str, dict[str, float]]:
    """Each side's AUC on its own held-out people (all their swipes)."""
    a, b = data.a[split.a_test], data.b[split.b_test]
    out = {}
    for side, frame, booster, feats in (("subletter_likes", a, booster_a, FEATURES_A),
                                        ("household_likes", b, booster_b, FEATURES_B)):
        X, y = frame[list(feats)], frame["liked"].astype(int)
        out[side] = {
            "lightgbm": float(roc_auc_score(y, booster.predict(X))),
            "logistic": float(roc_auc_score(y, baseline["a" if side == "subletter_likes" else "b"].predict_proba(X)[:, 1])),
            "rule": float(roc_auc_score(y, [rules.rule_score(f).total for f in frame[list(FEATURES_ALL)].to_dict("records")])),
            "n_rows": int(len(frame)),
        }
    return out


def feature_importance(booster: lgb.Booster) -> dict[str, float]:
    """Share of total split gain per feature."""
    gain = booster.feature_importance(importance_type="gain")
    total = float(gain.sum()) or 1.0
    return {name: float(g) / total for name, g in zip(booster.feature_name(), gain)}


# --- 6. Artifacts ----------------------------------------------------------------------------


def _rounded(value: Any, digits: int = 6) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, dict):
        return {k: _rounded(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(v, digits) for v in value]
    return value


@dataclass
class TrainResult:
    data: Data
    split: Split
    fit_a: ContentFit
    fit_b: ContentFit
    booster_a: lgb.Booster  # the saved boosters, reloaded from models/
    booster_b: lgb.Booster
    baseline: dict[str, Pipeline]
    cf_model: cf.CFModel
    calibration: cf.Calibration
    cards: pd.DataFrame
    card: dict[str, Any]


def train(data_dir: Path | None = None, models_dir: Path | None = None, compare: bool = True) -> TrainResult:
    """Fit, save, reload and evaluate everything; write the model card. Prints the learned-vs-
    hidden comparison when `compare` is set and hidden_truth.json exists (never saved)."""
    data_dir = Path(data_dir or config.ML_DATA_DIR)
    models_dir = Path(models_dir or config.MODELS_DIR)
    models_dir.mkdir(parents=True, exist_ok=True)
    data = load_data(data_dir)
    split = make_split(data)
    a_train, b_train = data.a[split.a_train], data.b[split.b_train]
    listing_ids = sorted(int(x) for x in data.listings["pool_id"])

    fit_a = fit_content(a_train, FEATURES_A, "user_id")
    fit_b = fit_content(b_train, FEATURES_B, "listing_id")
    paths = {"a": models_dir / config.CONTENT_A_MODEL.name, "b": models_dir / config.CONTENT_B_MODEL.name}
    fit_a.booster.save_model(str(paths["a"]), num_iteration=fit_a.best_iteration)
    fit_b.booster.save_model(str(paths["b"]), num_iteration=fit_b.best_iteration)
    booster_a = lgb.Booster(model_file=str(paths["a"]))
    booster_b = lgb.Booster(model_file=str(paths["b"]))
    baseline = {"a": fit_baseline(a_train, FEATURES_A), "b": fit_baseline(b_train, FEATURES_B)}
    joblib.dump({**baseline, "features_a": list(FEATURES_A), "features_b": list(FEATURES_B)},
                models_dir / config.BASELINE_LR_MODEL.name)

    calibration, n_calibration = fit_cf_calibration(a_train, listing_ids)
    (models_dir / config.CF_CALIBRATION.name).write_text(
        json.dumps(_rounded({**calibration.to_json(), "rows": n_calibration,
                             "fitted_on": "training subletters only"}, 9), indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    calibration = cf.load_calibration(models_dir / config.CF_CALIBRATION.name)

    cf_model = cf.build(swipe_triples(a_train), listing_ids)  # training subletters only
    cards, histories = eval_cards(data, split)
    cards = score_cards(cards, histories, booster_a, booster_b, baseline, cf_model, calibration)

    card = model_card(data, split, fit_a, fit_b, booster_a, booster_b, baseline, calibration,
                      n_calibration, cards)
    (models_dir / config.MODEL_CARD.name).write_text(json.dumps(card, indent=1, sort_keys=True) + "\n",
                                                     encoding="utf-8", newline="\n")
    result = TrainResult(data=data, split=split, fit_a=fit_a, fit_b=fit_b, booster_a=booster_a,
                         booster_b=booster_b, baseline=baseline, cf_model=cf_model,
                         calibration=calibration, cards=cards, card=card)
    if compare:
        print_learned_vs_hidden(result, data_dir / HIDDEN_TRUTH_NAME)
    return result


def model_card(data: Data, split: Split, fit_a: ContentFit, fit_b: ContentFit, booster_a: lgb.Booster,
               booster_b: lgb.Booster, baseline: dict[str, Pipeline], calibration: cf.Calibration,
               n_calibration: int, cards: pd.DataFrame) -> dict[str, Any]:
    a, b = data.a, data.b
    card = {
        "data_source": "synthetic",
        "data_note": (
            "All training data is synthetic (ml/DATA_CARD.md). Room facts are real, from the frozen "
            "scrape snapshot; sublessors, households, subletters, swipes and outcomes are generated. "
            "Most summer and all fall pool rooms have adjusted dates (dates_adjusted=True)."
        ),
        "snapshot_sha256": config.LISTINGS_SNAPSHOT_SHA256,
        "training_data_sha256": data.hashes,
        "rows": {
            "subletter_swipes": int(len(a)), "household_swipes": int(len(b)),
            "subletters": int(a["user_id"].nunique()), "listings": int(len(data.listings)),
            "subletter_like_rate": float(a["liked"].mean()), "household_like_rate": float(b["liked"].mean()),
            "mutual_likes": int(a["mutual"].sum()),
        },
        "split": {
            "method": "GroupShuffleSplit 80/20 by person; early stopping and CF calibration use the training side only",
            "test_subletters": len(split.test_subletters), "test_listings": len(split.test_listings),
            "model_a": {"train_rows": int(split.a_train.sum()), "test_rows": int(split.a_test.sum()),
                        "fit_rows": fit_a.n_fit, "early_stopping_rows": fit_a.n_validation},
            "model_b": {"train_rows": int(split.b_train.sum()), "test_rows": int(split.b_test.sum()),
                        "fit_rows": fit_b.n_fit, "early_stopping_rows": fit_b.n_validation,
                        "note": "training rows exclude every pair with a held-out subletter"},
        },
        "models": {
            name: {"features": list(feats), "monotone_constraints": monotone_constraints(feats),
                   "trees": fit.best_iteration, "params": {**config.LGBM_PARAMS, **config.LGBM_FIXED_PARAMS}}
            for name, feats, fit in (("content_a", FEATURES_A, fit_a), ("content_b", FEATURES_B, fit_b))
        },
        "cf": {"cf_k": config.CF_K, "shrink": config.CF_SHRINK, "pass_weight": config.CF_PASS_WEIGHT,
               "calibration": calibration.to_json(), "calibration_rows": n_calibration},
        "evaluation": {
            "candidates": (
                f"Each held-out subletter's cards from swipe {config.EVAL_FROM_SEQ} on, for held-out "
                f"subletters with at least {config.EVAL_MIN_SWIPES} swipes. Every method ranks the same "
                "cards; CF similarities come from training subletters only and a user's history is "
                "their first k swipes by seq. Household scores use note_present = 0."
            ),
            "users": int(cards["user_id"].nunique()), "cards": int(len(cards)),
            "precision_at": config.PRECISION_AT,
        },
        "comparison": comparison_table(cards),
        "model_auc": model_aucs(data, split, booster_a, booster_b, baseline),
        "learning_curve": learning_curve(cards),
        "feature_importance": {"content_a": feature_importance(booster_a), "content_b": feature_importance(booster_b)},
        "limitations": [
            "Synthetic data: the metrics show the models recover the generator's preferences, not real students' tastes.",
            "CF learns neighborhood tastes from swipes. In a real launch, neighborhood preference can act as a proxy "
            "for protected traits, so a real product would monitor CF effects by neighborhood and cap CF's weight "
            "(section 12.6). The content model has no neighborhood feature.",
            "Held-out precision@5 is averaged over a few dozen subletters: read differences against their standard errors.",
        ],
        "versions": {"lightgbm": lgb.__version__, "scikit-learn": sklearn.__version__, "numpy": np.__version__},
    }
    return _rounded(card)


# --- 7. Learned effects vs. the hidden preferences (printed, never saved) ----------------------


def _effect(booster: lgb.Booster, X: pd.DataFrame, column: str, low: float, high: float) -> float:
    """Mean change in logit when `column` goes from `low` to `high` on the rows X."""
    hi = booster.predict(X.assign(**{column: high}), raw_score=True)
    lo = booster.predict(X.assign(**{column: low}), raw_score=True)
    return float((hi - lo).mean())


def _curve(booster: lgb.Booster, X: pd.DataFrame, column: str, grid: list[float]) -> list[float]:
    """Partial dependence in logit, relative to the first grid point."""
    values = [float(booster.predict(X.assign(**{column: v}), raw_score=True).mean()) for v in grid]
    return [v - values[0] for v in values]


def print_learned_vs_hidden(result: TrainResult, truth_path: Path) -> None:
    """Section 12.5: print learned effects next to the hidden preferences (logit scale)."""
    if not truth_path.exists():
        print(f"\n{truth_path.name} not found: skipping the learned-vs-hidden comparison.")
        return
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    c, people = truth["constants"], truth["subletters"]
    train_a = result.data.a[result.split.a_train]
    X = train_a[list(FEATURES_A)]
    users = result.data.subletters.set_index("user_id")
    train_people = [people[str(u)] for u in sorted(train_a["user_id"].unique())]
    print("\nLearned effects (model A, logit scale) vs. hidden preferences (training subletters).")

    grid = [5, 15, 25, 35, 45, 60, 75, 90]
    learned = _curve(result.booster_a, X, "commute_min", grid)
    hidden = []
    for m in grid:
        u = np.mean([-p["w_commute"] * (max(0.0, m - p["tolerance"]) / c["COMMUTE_SCALE_MIN"]) ** c["COMMUTE_EXPONENT"]
                     for p in train_people])
        hidden.append(float(u))
    hidden = [h - hidden[0] for h in hidden]
    print("  Commute (min):   " + "  ".join(f"{m:>6}" for m in grid))
    print("    learned:       " + "  ".join(f"{v:6.2f}" for v in learned))
    print("    hidden (mean): " + "  ".join(f"{v:6.2f}" for v in hidden)
          + f"   [tolerance ~ U{tuple(c['COMMUTE_TOLERANCE_MIN'])}]")

    grid_r = [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0]
    learned = _curve(result.booster_a, X, "price_ratio", grid_r)
    hidden = []
    for r in grid_r:
        u = np.mean([p["w_price"] * (-c["PRICE_SLOPE"] * (r - c["PRICE_PIVOT"]) - c["PRICE_CLIFF_DROP"]
                                     * min(1.0, max(0.0, (r - p["cliff"]) / c["PRICE_CLIFF_WIDTH"])))
                     for p in train_people])
        hidden.append(float(u))
    hidden = [h - hidden[0] for h in hidden]
    print("  Price ratio:     " + "  ".join(f"{r:>6}" for r in grid_r))
    print("    learned:       " + "  ".join(f"{v:6.2f}" for v in learned))
    print("    hidden (mean): " + "  ".join(f"{v:6.2f}" for v in hidden)
          + f"   [cliff starts ~ U{tuple(c['PRICE_CLIFF_START'])}]")

    smoking = []
    for u in train_a["user_id"].unique():
        answer, p = users.at[u, "smoking"], people[str(u)]
        if answer == "no":
            smoking.append(c["NONSMOKER_HARD_NO"] if p["nonsmoker_hard_no"] else c["NONSMOKER_SOFT"])
        elif answer == "yes":
            smoking.append(c["SMOKER_IN_NO_SMOKING_HOUSE"])
    print(f"  Smoking conflict: learned {_effect(result.booster_a, X, 'smoking_conflict', 0, 1):+.2f}; "
          f"hidden {-np.mean(smoking):+.2f} (mean over subletters who can conflict: "
          f"{c['NONSMOKER_HARD_NO_P']:.0%} of non-smokers -{c['NONSMOKER_HARD_NO']}, the rest -{c['NONSMOKER_SOFT']}; "
          f"smokers -{c['SMOKER_IN_NO_SMOKING_HOUSE']})")
    print(f"  Pets conflict:    learned {_effect(result.booster_a, X, 'pets_conflict', 0, 1):+.2f}; "
          f"hidden {-c['PET_IN_NO_PETS_HOUSE']:+.2f}")

    noise = result.data.listings.set_index("pool_id")["household_noise"]
    lively = train_a["listing_id"].map(noise).eq("lively").to_numpy()
    for name, mask in (("lively households", lively), ("other households", ~lively)):
        rows = train_a[mask]
        mult = c["LIVELY_BEDTIME_MULTIPLIER"] if name.startswith("lively") else 1.0
        hidden_v = -np.mean([people[str(u)]["w_habits"] * c["BEDTIME_MISMATCH"] * mult for u in rows["user_id"]])
        learned_v = -_effect(result.booster_a, rows[list(FEATURES_A)], "bedtime_match", 0, 1)
        print(f"  Bedtime mismatch, {name:17}: learned {learned_v:+.2f}; hidden {hidden_v:+.2f}")
    print("    (model A has no household-noise feature; it can pick the interaction up only through noise_diff)")

    # CF: rooms are co-swiped only within a co-op period (eligibility), so compare within periods.
    clusters = {int(k): v for k, v in truth["room_clusters"].items()}
    period = {int(k): v for k, v in result.data.listings.set_index("pool_id")["period"].items()}
    model = result.cf_model
    ids = list(model.listing_ids)
    by_period: dict[str, list[tuple[float, float, float, float]]] = {}
    for i, lid in enumerate(ids):
        sims = model.similarity[i]
        others = [j for j in range(len(ids)) if j != i and period[ids[j]] == period[lid]]
        top = sorted(others, key=lambda j: (-sims[j], ids[j]))[: config.PRECISION_AT]
        same_cluster = [j for j in others if clusters[ids[j]] == clusters[lid]]
        other_cluster = [j for j in others if clusters[ids[j]] != clusters[lid]]
        by_period.setdefault(period[lid], []).append((
            float(np.mean([clusters[ids[j]] == clusters[lid] for j in top])),
            len(same_cluster) / len(others),
            float(np.mean(sims[same_cluster])) if same_cluster else float("nan"),
            float(np.mean(sims[other_cluster])) if other_cluster else float("nan"),
        ))
    print(f"  CF clusters (similarities from training subletters; within each period):")
    for p, rows in sorted(by_period.items()):
        top, chance, within, across = (float(np.nanmean(col)) for col in zip(*rows))
        print(f"    {p}: {top:.0%} of each room's {config.PRECISION_AT} most similar rooms share its hidden "
              f"cluster (chance {chance:.0%}); mean similarity within cluster {within:+.3f}, across {across:+.3f}")
    a = result.data.a
    fav = np.array([clusters[int(l)] == people[str(int(u))]["favourite"] for u, l in zip(a["user_id"], a["listing_id"])])
    print(f"  Favourite-cluster like rate (all subletter swipes): {a.loc[fav, 'liked'].mean():.0%} "
          f"vs. {a.loc[~fav, 'liked'].mean():.0%} elsewhere.")


# --- CLI -------------------------------------------------------------------------------------


def print_report(result: TrainResult) -> None:
    card = result.card
    ev = card["evaluation"]
    print(f"Model A: {card['models']['content_a']['trees']} trees; model B: {card['models']['content_b']['trees']} trees.")
    print(f"Held-out evaluation: {ev['users']} subletters, {ev['cards']} cards (swipe {config.EVAL_FROM_SEQ} on).")
    print("\nComparison (mutual likes):          ROC AUC   precision@5 (se)")
    for row in card["comparison"]:
        p = row["precision_at_5"]
        print(f"  {row['label']:32} {row['roc_auc']:.3f}     {p['mean']:.3f} ({p['se']:.3f})")
    for side, v in card["model_auc"].items():
        print(f"AUC on held-out {side}: LightGBM {v['lightgbm']:.3f}, logistic {v['logistic']:.3f}, rule {v['rule']:.3f}")
    lc = card["learning_curve"]
    print("\nLearning curve (precision@5 of subletter likes):")
    print("  k        " + "  ".join(f"{k:>13}" for k in lc["k"]))
    for name in ("random", "content", "cf_only", "hybrid", "hybrid_minus_content"):
        print(f"  {name:8} " + "  ".join(f"{s['mean']:6.3f} ({s['se']:.3f})" for s in lc[name]))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=None, help="folder with the generated CSVs")
    parser.add_argument("--models", type=Path, default=None, help="output folder (default demo/models)")
    args = parser.parse_args(argv)
    result = train(args.data, args.models, compare=False)
    print_report(result)
    print_learned_vs_hidden(result, Path(args.data or config.ML_DATA_DIR) / HIDDEN_TRUTH_NAME)


if __name__ == "__main__":
    main()
