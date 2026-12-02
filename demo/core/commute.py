"""Commute estimate from a room to a co-op work area (CLAUDE.md section 11.3).

Straight-line based, offline, and always shown as an estimate:
- within WALK_ONLY_MAX_MI of the work area: walk at WALK_MIN_PER_MI;
- otherwise: walk to the room's nearest MBTA station (STATION_WALK_MIN_PER_MI, the scraped data's
  constant) + TRANSIT_WAIT_MIN + TRANSIT_TRANSFER_MIN (an allowance for line changes, added to
  every trip that uses the T) + TRANSIT_MIN_PER_MI per straight-line mile from that station to
  the work area.
Clamped to COMMUTE_MIN_MINUTES..COMMUTE_MAX_MINUTES. Every station in mbta_stations.csv counts,
commuter rail included (the scraped walk estimate uses them too, and Waltham has only rail).
"""

import csv
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from core import config


@dataclass(frozen=True)
class Place:
    key: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class Commute:
    minutes: int
    mode: Literal["walk", "transit"]
    work_area: str  # display name
    station: str | None = None  # nearest station, for transit

    @property
    def label(self) -> str:
        """For example "18 min to Kendall Square (estimate)"."""
        return f"{self.minutes} min to {self.work_area} (estimate)"


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line (great-circle) distance in miles."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * config.EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, h)))


def _read_places(path, key_column: str) -> tuple[Place, ...]:
    with open(path, newline="", encoding="utf-8") as f:
        return tuple(
            Place(row[key_column], row["name"], float(row["lat"]), float(row["lon"]))
            for row in csv.DictReader(f)
        )


@lru_cache(maxsize=1)
def stations() -> tuple[Place, ...]:
    """Every MBTA station in data/reference/mbta_stations.csv."""
    return _read_places(config.MBTA_STATIONS_CSV, "stop_id")


@lru_cache(maxsize=1)
def work_areas() -> dict[str, Place]:
    """Co-op work areas by key, from assets/work_areas.csv (the live form's dropdown)."""
    return {p.key: p for p in _read_places(config.WORK_AREAS_CSV, "key")}


def work_area(key_or_place: str | Place) -> Place:
    if isinstance(key_or_place, Place):
        return key_or_place
    try:
        return work_areas()[key_or_place]
    except KeyError:
        raise ValueError(f"Unknown work area {key_or_place!r}; see assets/work_areas.csv.") from None


@lru_cache(maxsize=4096)
def _nearest(lat: float, lon: float, candidates: tuple[Place, ...]) -> tuple[Place, float]:
    best = min(candidates, key=lambda s: haversine_mi(lat, lon, s.lat, s.lon))
    return best, haversine_mi(lat, lon, best.lat, best.lon)


def nearest_station(
    lat: float, lon: float, candidates: tuple[Place, ...] | None = None
) -> tuple[Place, float]:
    """The station closest to (lat, lon) in a straight line, and its distance in miles."""
    return _nearest(lat, lon, candidates if candidates is not None else stations())


def commute_minutes_raw(
    lat: float, lon: float, area: Place, candidates: tuple[Place, ...] | None = None
) -> tuple[float, Literal["walk", "transit"], str | None]:
    """Unclamped, unrounded minutes and how they were estimated."""
    direct = haversine_mi(lat, lon, area.lat, area.lon)
    if direct <= config.WALK_ONLY_MAX_MI:
        return direct * config.WALK_MIN_PER_MI, "walk", None
    station, walk_mi = nearest_station(lat, lon, candidates)
    ride_mi = haversine_mi(station.lat, station.lon, area.lat, area.lon)
    minutes = (
        walk_mi * config.STATION_WALK_MIN_PER_MI
        + config.TRANSIT_WAIT_MIN
        + config.TRANSIT_TRANSFER_MIN
        + ride_mi * config.TRANSIT_MIN_PER_MI
    )
    return minutes, "transit", station.name


def estimate(
    lat: float, lon: float, work_area_key: str | Place, *, candidates: tuple[Place, ...] | None = None
) -> Commute:
    """Commute estimate from a room at (lat, lon) to a work area (section 11.3)."""
    area = work_area(work_area_key)
    minutes, mode, station = commute_minutes_raw(lat, lon, area, candidates)
    rounded = math.floor(minutes + 0.5)  # half up, so 12.5 min shows as 13 (not banker's rounding)
    clamped = min(config.COMMUTE_MAX_MINUTES, max(config.COMMUTE_MIN_MINUTES, rounded))
    return Commute(minutes=int(clamped), mode=mode, work_area=area.name, station=station)


def commute_min(lat: float, lon: float, work_area_key: str | Place) -> int:
    """Just the minutes (the `commute_min` feature, section 12.1)."""
    return estimate(lat, lon, work_area_key).minutes
