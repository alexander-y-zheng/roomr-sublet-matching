"""The frozen scraped snapshot, cleaned the way CLAUDE.md section 6.1 says.

This is the only module that reads `demo/data_frozen/`. The price reference (section 13.1) and
the training-data generator (section 12.2) both start from `load_usable()`, so they agree on
which rows are usable and what each room's neighborhood is called.

What the loader does:
- reads only `config.SNAPSHOT_COLUMNS`, so protected-trait columns (`pref_gender`,
  `roommate_gender`, `lgbtq_friendly`) and identifying columns (street address, URL, title,
  description, `craigslist_post_id`) never enter the demo (section 3, R-FAIR-01, R-DATA-01).
  `listing_id` (`source:native_id`, so it contains the post's ID) is kept as internal
  provenance (`source_listing_id`) and is never displayed;
- keeps usable rows: inside the Boston area and not a price outlier;
- drops `available_to` where the dates are inconsistent (end before start, a poster typo);
- stores blank room facts as False ("not stated", R-ML-02) and keeps stated preferences
  nullable (blank means "not stated", not "no");
- cleans neighborhood names and fills blanks, setting `neighborhood_filled`.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

import pandas as pd

from core import config

_DIGIT = re.compile(r"\d")
_SPACES = re.compile(r"\s+")


class SnapshotError(RuntimeError):
    """The snapshot is missing or is not the frozen file named in FROZEN.md."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_raw(path: Path | None = None, *, verify: bool = True) -> pd.DataFrame:
    """Read the snapshot's allowed columns, after checking it is the frozen file."""
    path = Path(path or config.LISTINGS_SNAPSHOT)
    if not path.exists():
        raise SnapshotError(
            f"Snapshot not found at {path}. It is not in git: get it from the data teammate, put "
            "it in demo/data_frozen/, and check its SHA-256 against FROZEN.md."
        )
    if verify and file_sha256(path) != config.LISTINGS_SNAPSHOT_SHA256:
        raise SnapshotError(
            f"{path.name} does not match the SHA-256 in FROZEN.md. Use the frozen copy, or make a "
            "new dated snapshot and update config.LISTINGS_SNAPSHOT and its hash."
        )
    return pd.read_csv(path, dtype={"zip": str}, usecols=list(config.SNAPSHOT_COLUMNS))


def read_zip_names(path: Path | None = None) -> dict[str, str]:
    """ZIP -> place name for ZIPs with no labeled room (demo/assets/zip_names.csv)."""
    table = pd.read_csv(path or config.ZIP_NAMES_CSV, dtype={"zip": str})
    return dict(zip(table["zip"], table["name"].str.strip()))


# --- Neighborhood names (section 6.1) ---------------------------------------------------------


def _spelling_key(name: str) -> str:
    """Names that differ only in case or spaces share a key ("BACK BAY", "BackBay")."""
    return _SPACES.sub("", name).lower()


def _clean_one(raw: object) -> str | None:
    """Trim, reduce a pipe list to its most frequent part, and blank out digit-bearing names.

    Pipe parts are counted by spelling key, so "Back Bay|BACK BAY|BackBay|Fenway|Fenway" is
    Back Bay (3) rather than Fenway (2); ties go to the part that appears first. A name with a
    digit may be a street address ("21 BEACON ST. / DOWNTOWN"), which must never be shown
    (R-DATA-01), so it is treated as blank and filled like any other blank.
    """
    if not isinstance(raw, str):
        return None
    parts = [_SPACES.sub(" ", p).strip() for p in raw.split("|")]
    parts = [p for p in parts if p]
    if not parts:
        return None
    keys = [_spelling_key(p) for p in parts]
    counts = Counter(keys)
    winner = max(range(len(parts)), key=lambda i: (counts[keys[i]], -keys.index(keys[i])))
    name = parts[winner]  # one spelling of the winning key; clean_neighborhoods picks the canonical one
    return None if _DIGIT.search(name) else name


def _most_common(names: list[str]) -> str:
    """Most common name in `names` (ties: alphabetical)."""
    return sorted(Counter(names).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def clean_neighborhoods(
    frame: pd.DataFrame, zip_names: Mapping[str, str]
) -> tuple[pd.Series, pd.Series]:
    """Return (neighborhood, neighborhood_filled) for every row of `frame`.

    Fill order for a blank: most common name among labeled rows with the same ZIP (ties:
    alphabetical), then `city`, then `zip_names`, then "ZIP {zip} area".
    """
    cleaned = [_clean_one(n) for n in frame["neighborhood"]]

    by_key: dict[str, list[str]] = {}
    for name in cleaned:
        if name is not None:
            by_key.setdefault(_spelling_key(name), []).append(name)
    spelling = {key: _most_common(names) for key, names in by_key.items()}
    cleaned = [spelling[_spelling_key(n)] if n is not None else None for n in cleaned]

    zips = [z if isinstance(z, str) else None for z in frame["zip"]]
    labeled_by_zip: dict[str, list[str]] = {}
    for z, name in zip(zips, cleaned):
        if z is not None and name is not None:
            labeled_by_zip.setdefault(z, []).append(name)
    by_zip = {z: _most_common(names) for z, names in labeled_by_zip.items()}

    def fill(row_zip: str | None, city: object) -> str:
        if row_zip in by_zip:
            return by_zip[row_zip]
        if isinstance(city, str) and city.strip() and not _DIGIT.search(city):
            return city.strip()
        if row_zip in zip_names:
            return zip_names[row_zip]
        return f"ZIP {row_zip} area"

    names = [n if n is not None else fill(z, c) for n, z, c in zip(cleaned, zips, frame["city"])]
    filled = [n is None for n in cleaned]
    return pd.Series(names, index=frame.index, dtype=str), pd.Series(filled, index=frame.index)


# --- Usable rows ------------------------------------------------------------------------------


def _to_date(series: pd.Series) -> pd.Series:
    """Parse to `datetime.date`, with None (not NaT) for a blank or unreadable date."""
    parsed = pd.to_datetime(series, errors="coerce")
    return pd.Series([d.date() if pd.notna(d) else None for d in parsed], index=series.index, dtype=object)


def prepare_usable(raw: pd.DataFrame, zip_names: Mapping[str, str]) -> pd.DataFrame:
    """Apply section 6.1 to raw snapshot rows. Pure: tests pass hand-made frames."""
    frame = raw[(raw["in_boston_area"] == True) & (raw["price_outlier"] == False)].copy()  # noqa: E712
    frame = frame.reset_index(drop=True)

    for column in ("available_from", "available_to", "seen_date"):
        frame[column] = _to_date(frame[column])
    # End before start is a poster typo: keep available_from only (section 6.1).
    frame["dates_inconsistent"] = frame["dates_inconsistent"].fillna(False).astype(bool)
    frame.loc[frame["dates_inconsistent"], "available_to"] = None

    for column in config.BLANK_MEANS_FALSE:
        frame[column] = frame[column].fillna(False).astype(bool)
    for column in config.STATED_PREFERENCES:
        frame[column] = frame[column].astype("boolean")

    frame["neighborhood"], frame["neighborhood_filled"] = clean_neighborhoods(frame, zip_names)
    return frame


@lru_cache(maxsize=1)
def _load_usable_cached() -> pd.DataFrame:
    return prepare_usable(read_raw(), read_zip_names())


def load_usable() -> pd.DataFrame:
    """Usable rows of the frozen snapshot (cached; returns a copy the caller may change)."""
    return _load_usable_cached().copy()


def snapshot_available() -> bool:
    """True when the snapshot file is present (it is not in git, section 6.1)."""
    return Path(config.LISTINGS_SNAPSHOT).exists()
