"""Item-to-item collaborative filtering (CLAUDE.md section 12.4, R-ML-03).

The CF score for a (subletter, room) pair comes only from swipe history: no profile answer, no
room fact and no protected trait (R-FAIR-01). The household side never uses CF (R-ML-03).

Pieces, used by ml/train.py now and by core/matching.py in step 5:
- `build(swipes)`: the subletter x room matrix (like +1, pass -1, not shown 0) and the room-to-room
  cosine similarity, shrunk by co-swipe count: sim * n_co / (n_co + CF_SHRINK).
- `raw_scores(...)`: for each candidate room j, over the rooms the user has swiped,
      (sum of sim(j, liked) - CF_PASS_WEIGHT * sum of sim(j, passed)) / sum of |sim(j, swiped)|,
  a number in [-1, 1]; None when that denominator is 0 (no CF evidence for j).
- `Calibration.p(raw)`: raw score -> probability (Platt scaling fitted in ml/train.py on training
  users only, saved to models/cf_calibration.json).
- `cf_weight(n, has_evidence)`: w = n / (n + CF_K), and 0 without CF evidence (step 4 decision 1,
  2026-12-02: a room with no swipe history, or no similarity to any room the user swiped).
- `blend(p_content, p_cf, w)`: pA = (1 - w) * pA_content + w * p_cf (section 11.2).
"""

import csv
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core import config
from core.features import as_bool

Swipe = tuple[int, int, bool]  # (subletter user id, listing id, liked)


@dataclass(frozen=True)
class CFModel:
    """Room-to-room similarities learned from subletter swipes."""

    listing_ids: tuple[int, ...]
    index: Mapping[int, int]  # listing id -> row/column in `similarity`
    similarity: np.ndarray  # (n_rooms, n_rooms), shrunk cosine, zero diagonal
    swipe_counts: np.ndarray  # swipes per room (0 = no history, R-ML-03)
    n_users: int

    def has_history(self, listing_id: int) -> bool:
        i = self.index.get(listing_id)
        return i is not None and bool(self.swipe_counts[i] > 0)


class CFCounts:
    """The running sums behind the similarity: per room pair, the dot product of the two room
    columns (like +1, pass -1) and the co-swipe count, plus each user's row.

    `update(swipes)` changes only the pairs among the rooms of the users who swiped, so the app
    can follow new swipes without rebuilding from every training swipe (section 12.4: CF updates
    after each swipe). Every sum is a whole number, so an updated model is exactly the model
    `build` makes from all the swipes at once. A repeated (user, listing) swipe keeps the last one.
    """

    def __init__(self, swipes: Iterable[Swipe] = (), listing_ids: Iterable[int] = ()) -> None:
        rows: dict[int, dict[int, float]] = {}
        rooms = set(int(x) for x in listing_ids)
        for user, listing, liked in swipes:
            rows.setdefault(int(user), {})[int(listing)] = 1.0 if liked else -1.0
            rooms.add(int(listing))
        self.ids: list[int] = sorted(rooms)
        self.index: dict[int, int] = {lid: i for i, lid in enumerate(self.ids)}
        self.rows = rows  # user -> {listing: +1 / -1}, in first-swipe order
        matrix = np.zeros((len(rows), len(self.ids)))
        for r, row in enumerate(rows.values()):
            for lid, v in row.items():
                matrix[r, self.index[lid]] = v
        seen = (matrix != 0).astype(float)
        self.co = seen.T @ seen  # co-swipe counts
        self.dot = matrix.T @ matrix

    def copy(self) -> "CFCounts":
        out = CFCounts.__new__(CFCounts)
        out.ids, out.index = list(self.ids), dict(self.index)
        out.rows = {u: dict(row) for u, row in self.rows.items()}
        out.co, out.dot = self.co.copy(), self.dot.copy()
        return out

    def _add_room(self, listing: int) -> None:
        self.index[listing] = len(self.ids)
        self.ids.append(listing)
        self.co = np.pad(self.co, ((0, 1), (0, 1)))
        self.dot = np.pad(self.dot, ((0, 1), (0, 1)))

    def _apply_row(self, row: Mapping[int, float], sign: float) -> None:
        if not row:
            return
        idx = [self.index[lid] for lid in row]
        v = np.fromiter(row.values(), dtype=float, count=len(row))
        cells = np.ix_(idx, idx)
        self.dot[cells] += sign * np.outer(v, v)
        self.co[cells] += sign

    def update(self, swipes: Iterable[Swipe]) -> set[int]:
        """Apply swipes in order; returns the users whose row changed."""
        changed: dict[int, dict[int, float]] = {}
        for user, listing, liked in swipes:
            user, listing = int(user), int(listing)
            if listing not in self.index:
                self._add_room(listing)
            if user not in changed:
                changed[user] = dict(self.rows.get(user, {}))
            changed[user][listing] = 1.0 if liked else -1.0
        out = set()
        for user, new in changed.items():
            old = self.rows.get(user, {})
            if new == old:
                continue
            self._apply_row(old, -1.0)
            self._apply_row(new, 1.0)
            self.rows[user] = new
            out.add(user)
        return out

    def model(self) -> CFModel:
        dot, co = self.dot, self.co
        norms = np.sqrt(np.diag(dot))
        with np.errstate(divide="ignore", invalid="ignore"):
            cosine = np.where(np.outer(norms, norms) > 0, dot / np.outer(norms, norms), 0.0)
        similarity = cosine * co / (co + config.CF_SHRINK)
        np.fill_diagonal(similarity, 0.0)
        return CFModel(listing_ids=tuple(self.ids), index=dict(self.index), similarity=similarity,
                       swipe_counts=np.diag(co).copy(), n_users=sum(1 for row in self.rows.values() if row))


def build(swipes: Iterable[Swipe], listing_ids: Iterable[int] = ()) -> CFModel:
    """Build the similarity model from (user, listing, liked) triples.

    `listing_ids` adds rooms nobody has swiped yet (they get no similarity, so w = 0 for them).
    A repeated (user, listing) swipe keeps the last one.
    """
    return CFCounts(swipes, listing_ids).model()


def raw_scores(model: CFModel, liked: Iterable[int], passed: Iterable[int],
               candidates: Iterable[int]) -> dict[int, float | None]:
    """Raw CF score per candidate room (module docstring); None means no CF evidence."""
    liked_i = [model.index[x] for x in liked if x in model.index]
    passed_i = [model.index[x] for x in passed if x in model.index]
    out: dict[int, float | None] = {}
    for j in candidates:
        if j not in model.index:
            out[j] = None
            continue
        row = model.similarity[model.index[j]]
        s_like = float(row[liked_i].sum()) if liked_i else 0.0
        s_pass = float(row[passed_i].sum()) if passed_i else 0.0
        denom = float(np.abs(row[liked_i + passed_i]).sum()) if liked_i or passed_i else 0.0
        out[j] = (s_like - config.CF_PASS_WEIGHT * s_pass) / denom if denom > 0 else None
    return out


@dataclass(frozen=True)
class Calibration:
    """p_cf = sigmoid(a * raw + b), fitted in ml/train.py on training users only."""

    a: float
    b: float

    def p(self, raw: float) -> float:
        return 1.0 / (1.0 + math.exp(-(self.a * raw + self.b)))

    def to_json(self) -> dict[str, float]:
        return {"a": self.a, "b": self.b}


def load_calibration(path: Path | None = None) -> Calibration | None:
    """The saved calibration, or None if it is missing or unreadable (CF off: content mode, R-ML-01)."""
    try:
        data = json.loads(Path(path or config.CF_CALIBRATION).read_text(encoding="utf-8"))
        return Calibration(a=float(data["a"]), b=float(data["b"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def probabilities(model: CFModel, calibration: Calibration, liked: Iterable[int],
                  passed: Iterable[int], candidates: Iterable[int]) -> dict[int, float | None]:
    """Calibrated p_cf per candidate; None where there is no CF evidence."""
    raw = raw_scores(model, list(liked), list(passed), candidates)
    return {j: (None if r is None else calibration.p(r)) for j, r in raw.items()}


def cf_weight(n_swipes: int, has_evidence: bool = True) -> float:
    """R-ML-03: w = n / (n + CF_K) for a user with n swipes; 0 without CF evidence for the room."""
    if not has_evidence or n_swipes <= 0:
        return 0.0
    return n_swipes / (n_swipes + config.CF_K)


def blend(p_content: float, p_cf: float | None, w: float) -> float:
    """Section 11.2: pA = (1 - w) * pA_content + w * p_cf; content only when p_cf is None."""
    if p_cf is None or w <= 0:
        return p_content
    return (1 - w) * p_content + w * p_cf


def most_similar_liked(model: CFModel, liked: Iterable[int], listing_id: int) -> int | None:
    """The liked room most similar to `listing_id` (for "Because you liked the room in ...",
    section 11.5), or None when no liked room is positively similar."""
    if listing_id not in model.index:
        return None
    row = model.similarity[model.index[listing_id]]
    best, best_sim = None, 0.0
    for lid in liked:
        if lid in model.index and lid != listing_id and row[model.index[lid]] > best_sim:
            best, best_sim = lid, float(row[model.index[lid]])
    return best


def load_training_swipes(path: Path | None = None) -> list[Swipe]:
    """Subletter-side swipes from ml/data/swipes.csv (section 12.4: the app's CF matrix is built
    from these plus every swipe in the demo database). Household swipes are not CF input."""
    out: list[Swipe] = []
    with open(Path(path or config.ML_DATA_DIR / "swipes.csv"), newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["side"] == "subletter":
                out.append((int(row["from_user_id"]), int(row["listing_id"]), as_bool(row["liked"])))
    return out
