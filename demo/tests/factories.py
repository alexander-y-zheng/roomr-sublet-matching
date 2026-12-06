"""Hand-made test worlds, built through core/services.py so every row comes with its events.

The people echo the section 15.1 cast (Maya, Leo, Jordan...), but this is test data, not the seed
(the presets use seed/cast.py). Comparables are a small fixed table, so the price check does not
need the frozen snapshot, and CF starts with no training swipes.
"""

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from core import services
from core.models import LandlordResponse, Role
from seed import cast

SPRING = (date(2027, 1, 3), date(2027, 6, 30))
MAYA_DATES = (date(2027, 1, 2), date(2027, 6, 30))

QUIET_TIDY_HOUSEHOLD = dict(bedtime="11_to_1", cleanliness="very_tidy", guests="sometimes", noise="quiet",
                            smoking_ok=False, pets_ok=False)
LIVELY_HOUSEHOLD = dict(bedtime="after_1", cleanliness="relaxed", guests="often", noise="lively",
                        smoking_ok=True, pets_ok=True)
LEO_ANSWERS = dict(bedtime="11_to_1", cleanliness="very_tidy", guests="sometimes", noise="quiet",
                   smoking="no", pets="none")
JORDAN_ANSWERS = dict(bedtime="before_11", cleanliness="average", guests="sometimes", noise="some_noise",
                      smoking="no", pets="none")

# Rooms: (neighborhood, zip, lat, lon). Coordinates are approximate neighborhood centers.
PLACES = {
    "Mission Hill": ("02120", 42.3325, -71.1030),
    "Fenway": ("02215", 42.3429, -71.1003),
    "Allston": ("02134", 42.3539, -71.1337),
    "Back Bay": ("02116", 42.3503, -71.0810),
    "Cambridgeport": ("02139", 42.3597, -71.1047),
    "Somerville": ("02144", 42.3995, -71.1220),
}


def fake_comparables() -> pd.DataFrame:
    """Ten private-room comparables, median $1,250, so rent under $750 is PRICE_LOW (R-FLAG-01)."""
    prices = [1100, 1150, 1200, 1200, 1250, 1250, 1300, 1300, 1350, 1400]
    rows = []
    for i, price in enumerate(prices):
        name = list(PLACES)[i % len(PLACES)]
        z, lat, lon = PLACES[name]
        rows.append({"listing_id": f"test:{i}", "room_type": "private_room", "neighborhood": name, "zip": z,
                     "lat": lat, "lon": lon, "price_low": float(price), "price_adj": float(price)})
    return pd.DataFrame(rows)


def ok(result: services.Result) -> services.Result:
    assert result.ok, (result.message, result.next_step, result.data)
    return result


def make_landlord(name: str, company: str, *, verified: bool = True,
                  response: LandlordResponse = LandlordResponse.APPROVE) -> tuple[int, int]:
    """(landlord user id, landlord id)."""
    r = ok(services.create_landlord(name, company, account_verified=verified, demo_response=response))
    return r.data["user_id"], r.data["landlord_id"]


def make_sublessor(name: str, email: str | None = None) -> int:
    uid = ok(services.sign_up(Role.SUBLESSOR, name, email or f"{name.lower()}.demo@northeastern.edu")).data["user_id"]
    ok(services.verify_school_email(uid))
    return uid


def make_subletter(name: str, *, dates: tuple[date, date] = SPRING, budget: int = 1300,
                   work_area: str = "kendall_square", answers: dict | None = None, email: str | None = None,
                   needs_furnished: str = "any", wants_private_bath: bool = False,
                   needs_step_free: bool = False, verify: bool = True) -> int:
    uid = ok(services.sign_up(Role.SUBLETTER, name, email or f"{name.lower()}.demo@bu.edu")).data["user_id"]
    if verify:
        ok(services.verify_school_email(uid))
    ok(services.save_answers(uid, answers or LEO_ANSWERS))
    ok(services.create_request(uid, start_date=dates[0], end_date=dates[1], budget=budget, work_area=work_area,
                               needs_furnished=needs_furnished, wants_private_bath=wants_private_bath,
                               needs_step_free=needs_step_free))
    return uid


def submit_listing(sublessor: int, landlord_id: int | None, *, place: str = "Mission Hill", rent: int = 1150,
                   dates: tuple[date, date] = MAYA_DATES, household: dict | None = None,
                   roommates: tuple[str, ...] = ("Priya", "Sam"), **facts) -> services.Result:
    z, lat, lon = PLACES[place]
    facts.setdefault("lease_end", cast.lease_end_for(dates[1]))  # R-TRUST-05: the lease backs the sublet
    facts.setdefault("lease_file_name", cast.LEASE_SAMPLE_FILE)
    return services.create_listing(
        sublessor, landlord_id, neighborhood=place, rent=rent, start_date=dates[0], end_date=dates[1],
        household=household or QUIET_TIDY_HOUSEHOLD, roommate_names=list(roommates), zip_code=z, lat=lat,
        lon=lon, beds=len(roommates) + 1, **facts)


def make_live_listing(sublessor: int, landlord: tuple[int, int], **kwargs) -> int:
    """Submit and have the landlord approve: returns the live listing's id."""
    r = ok(submit_listing(sublessor, landlord[1], **kwargs))
    ok(services.landlord_decide_listing(r.data["approval_id"], landlord[0], approve=True))
    return r.data["listing_id"]


@dataclass
class World:
    northline: tuple[int, int]  # (user id, landlord id), verified
    quick_keys: tuple[int, int]  # not verified
    maya: int
    maya_listing: int
    leo: int
    jordan: int
    others: dict[str, int] = field(default_factory=dict)  # more live listings by name


def make_world() -> World:
    """Maya's Mission Hill room (live under Northline), Leo (fits it) and Jordan (fits it less)."""
    northline = make_landlord("Nadia", "Northline Properties")
    quick_keys = make_landlord("Quincy", "Quick Keys Management", verified=False)
    maya = make_sublessor("Maya")
    maya_listing = make_live_listing(maya, northline, furnished=True, laundry_in_unit=True)
    leo = make_subletter("Leo", email="leo.demo@drexel.edu")
    jordan = make_subletter("Jordan", answers=JORDAN_ANSWERS)
    return World(northline, quick_keys, maya, maya_listing, leo, jordan)
