"""Price reference from the scraped listings (CLAUDE.md section 13.1, R-PRICE-01).

The reference is advice only: the sublessor sets the rent (R-PRICE-01). It is also the median the
PRICE_LOW red flag compares against (R-FLAG-01, core/rules.py).

Comparables are all usable snapshot rows (active and past, not only the pool) with a price, the
same room type, and a price basis that is the room's own price (config.COMP_PRICE_BASIS).
Older captures are brought to today's level with the Zillow rent index:
price * zori(latest month for the ZIP) / zori(month the listing was seen), used unadjusted when
either value is missing. The group widens from neighborhood to ZIP to 1 mile to the whole Boston
area until it has at least MIN_COMPS rows. A listing is never its own comparable.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any, Literal

import numpy as np
import pandas as pd

from core import config, snapshot

Level = Literal["neighborhood", "zip", "radius", "boston_area"]

_NOUN = {"private_room": "rooms", "shared_room": "rooms", "entire_unit": "units"}


@dataclass(frozen=True)
class PriceReference:
    median: int
    n: int
    level: Level
    area: str  # display name of the group: a neighborhood, "ZIP 02134", ...
    room_type: str
    small_sample: bool

    @property
    def text(self) -> str:
        """For example "Similar rooms in Fenway: median $1,300 (from 12 listings)"."""
        noun = _NOUN.get(self.room_type, "listings")
        where = "within 1 mile" if self.level == "radius" else f"in {self.area}"
        line = f"Similar {noun} {where}: median ${self.median:,} (from {self.n} listings)"
        return line + (" (small sample)" if self.small_sample else "")

    @property
    def suggested_price(self) -> int:
        """Advice only (R-PRICE-01)."""
        return self.median

    def to_json(self) -> dict[str, Any]:
        """For the listing.price_reference column."""
        return {**asdict(self), "text": self.text}


# --- Comparables ------------------------------------------------------------------------------


def latest_zori_by_zip(zori: pd.DataFrame) -> dict[str, float]:
    """Each ZIP's value in its latest month of the Zillow rent index."""
    latest = zori.dropna(subset=["zori"]).sort_values("month").groupby("zip").tail(1)
    return dict(zip(latest["zip"], latest["zori"].astype(float)))


def prepare_comparables(usable: pd.DataFrame, latest_zori: Mapping[str, float]) -> pd.DataFrame:
    """Usable snapshot rows that can be comparables, with `price_adj` (pure, for tests)."""
    allowed = usable["room_type"].map(lambda t: config.COMP_PRICE_BASIS.get(t, ()))
    basis_ok = [b in ok for b, ok in zip(usable["price_basis"], allowed)]
    comps = usable[usable["price_low"].notna() & pd.Series(basis_ok, index=usable.index)].copy()

    latest = comps["zip"].map(latest_zori).astype(float)
    seen = pd.to_numeric(comps["zori_zip_month"], errors="coerce")
    ratio = latest / seen
    usable_ratio = ratio.notna() & np.isfinite(ratio) & (ratio > 0)
    comps["price_adj"] = comps["price_low"].where(~usable_ratio, comps["price_low"] * ratio)
    columns = ["listing_id", "room_type", "neighborhood", "zip", "lat", "lon", "price_low", "price_adj"]
    return comps[columns].reset_index(drop=True)


@lru_cache(maxsize=1)
def _comparables_cached() -> pd.DataFrame:
    zori = pd.read_csv(config.ZORI_CSV, dtype={"zip": str, "month": str})
    return prepare_comparables(snapshot.load_usable(), latest_zori_by_zip(zori))


def load_comparables() -> pd.DataFrame:
    """Comparables from the frozen snapshot (cached)."""
    return _comparables_cached()


# --- The reference ----------------------------------------------------------------------------


def _same_name(a: object, b: str | None) -> bool:
    return isinstance(a, str) and b is not None and "".join(a.split()).lower() == "".join(b.split()).lower()


def _distances_mi(comps: pd.DataFrame, lat: float, lon: float) -> np.ndarray:
    lat1, lon1 = np.radians(lat), np.radians(lon)
    lat2, lon2 = np.radians(comps["lat"].to_numpy(float)), np.radians(comps["lon"].to_numpy(float))
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * config.EARTH_RADIUS_MI * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def price_reference(
    room_type: str,
    neighborhood: str | None,
    zip_code: str | None,
    lat: float | None,
    lon: float | None,
    *,
    exclude_listing_id: str | None = None,
    comps: pd.DataFrame | None = None,
) -> PriceReference | None:
    """What similar rooms cost (section 13.1). None if there is no comparable of this room type."""
    comps = load_comparables() if comps is None else comps
    pool = comps[comps["room_type"] == room_type]
    if exclude_listing_id is not None:
        pool = pool[pool["listing_id"] != exclude_listing_id]
    if pool.empty:
        return None

    groups: list[tuple[Level, str, pd.Series]] = []
    if neighborhood:
        groups.append(("neighborhood", neighborhood.strip(), pool["neighborhood"].map(lambda n: _same_name(n, neighborhood))))
    if zip_code:
        groups.append(("zip", f"ZIP {zip_code}", pool["zip"] == zip_code))
    if lat is not None and lon is not None:
        near = _distances_mi(pool, lat, lon) <= config.COMP_RADIUS_MI
        groups.append(("radius", "within 1 mile", pd.Series(near, index=pool.index)))

    chosen: tuple[Level, str, pd.DataFrame] = ("boston_area", config.BOSTON_AREA_LABEL, pool)
    for level, area, mask in groups:
        group = pool[mask.to_numpy(bool)]
        if len(group) >= config.MIN_COMPS:
            chosen = (level, area, group)
            break

    level, area, group = chosen
    median = int(np.floor(float(group["price_adj"].median()) + 0.5))
    n = len(group)
    return PriceReference(
        median=median, n=n, level=level, area=area, room_type=room_type,
        small_sample=n < config.SMALL_SAMPLE_N,
    )


def price_reference_for(listing: Any, *, comps: pd.DataFrame | None = None) -> PriceReference | None:
    """Price reference for a Listing row (or anything with the same attributes)."""
    return price_reference(
        listing.room_type, listing.neighborhood, listing.zip, listing.lat, listing.lon,
        exclude_listing_id=getattr(listing, "source_listing_id", None), comps=comps,
    )
