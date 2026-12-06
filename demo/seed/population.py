"""The background population (CLAUDE.md section 15.2): the shared listings pool and about 60
background subletters with their swipes, loaded from the generator's CSVs (`ml/data/`).

What it loads, in one transaction:
- the pool rooms (200 real + 20 synthetic) with the status `demo_status` says, each with its
  generated sublessor and household, under one landlord (Harbor Gate, section 15.1);
- N_BACKGROUND_SUBLETTERS generated subletters (fixed-seed sample) with their answers, requests
  and swipes, and the pool households' swipes on them.

Every pool room has its lease on file, a lease end on the first Aug 31 on or after its sublet's end,
and, when its landlord has approved it (live or filled), its tenant confirmed at the demo start
(R-TRUST-05, web/CLAUDE.md 3.2): the starting state, so no event.

Every pool room goes through the same price check as any listing (R-FLAG-01, Part 0 A): the
reference the app computes (section 13.1, never the room itself as a comparable) is stored on the
listing, and a flagged room stops the load. Without the frozen snapshot there is no reference and
no check, as in services.create_listing.

The rows are bulk-inserted, not built through core/services.py: through services the ~3,000
background rows would take far longer than a preset may (section 15.4). They are the starting
state, logged as one `population_loaded` event with the counts (step 6 decision 2), so the
dashboard counts only what happens after it (R-LOG-01).

CF and the training swipes (section 12.4): the background subletters' swipes are also in
`ml/data/swipes.csv`, which matching already reads as training history. They are not counted
twice: matching keys a generated user by `persona_key` "gen:<id>" and a pool room by `pool_id`,
and keeps one value per (user, room) cell, so a loaded swipe and its training copy are one cell.
Household swipes are never CF input (R-ML-03).
"""

import json
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func, insert
from sqlmodel import Session, select

from core import config, db, events, pricing, rules, services
from core.events import EventKind
from core.features import as_bool, as_date
from core.models import (
    Household,
    Listing,
    ListingStatus,
    ProfileAnswer,
    Request,
    Role,
    Swipe,
    User,
    VerificationStatus,
)
from core.snapshot import SnapshotError
from seed import cast


# Pool rooms whose landlord has approved them, so the tenant is confirmed (R-TRUST-05).
TENANT_CONFIRMED_STATUSES = {ListingStatus.LIVE.value, ListingStatus.ON_HOLD.value, ListingStatus.FILLED.value}


class PopulationError(RuntimeError):
    """The generated data can't be loaded as it is (for example, a pool room fails the price check)."""


@dataclass(frozen=True)
class PopulationIds:
    landlord_user_id: int
    landlord_id: int
    listing_by_pool: dict[int, int]  # pool_id -> listing id
    background: dict[int, int]  # generated user id -> user id
    counts: dict[str, int]

    def __getitem__(self, key: str) -> Any:  # tests read it like the old loader's dict
        return getattr(self, key)


def _file_key(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return str(path.resolve()), stat.st_mtime_ns, stat.st_size


@lru_cache(maxsize=8)
def _read(key: tuple[str, int, int]) -> pd.DataFrame:
    """A generated CSV, parsed once per process (the key changes when the file is regenerated).
    Callers must not modify the frame."""
    return pd.read_csv(key[0], dtype=str, keep_default_na=False)


@lru_cache(maxsize=8)
def _records(key: tuple[str, int, int]) -> tuple[dict[str, str], ...]:
    """A generated CSV's rows as dicts, made once per process (turning the 11,000 swipes into
    dicts took about a fifth of every scenario load). Callers must not modify them."""
    return tuple(_read(key).to_dict("records"))


@lru_cache(maxsize=4)
def _price_references(listings_key: tuple[str, int, int]) -> tuple[dict[str, dict | None], dict[str, str]]:
    """Each pool room's price reference (JSON for the listing) and any R-FLAG-01 flag, by pool_id.
    Computed once per process: about 2 ms a room."""
    listings = _read(listings_key)
    references: dict[str, dict | None] = {}
    flags: dict[str, str] = {}
    try:
        comps = pricing.load_comparables()
    except (SnapshotError, OSError):
        return {pid: None for pid in listings["pool_id"]}, {}  # no snapshot: no reference, no check
    for row in listings.to_dict("records"):
        ref = pricing.price_reference(row["room_type"], row["neighborhood"], row["zip"] or None, float(row["lat"]),
                                      float(row["lon"]), exclude_listing_id=row["source_listing_id"] or None,
                                      comps=comps)
        references[row["pool_id"]] = ref.to_json() if ref else None
        flag = rules.price_low_flag(int(row["rent"]), ref)
        if flag is not None:
            flags[row["pool_id"]] = flag.message
    return references, flags


def _background_ids(users: pd.DataFrame, n_background: int) -> list[str]:
    rng = np.random.default_rng(config.SEED)
    subletter_ids = sorted(users.index[users["role"] == "subletter"], key=int)
    return sorted(rng.choice(subletter_ids, size=min(n_background, len(subletter_ids)), replace=False), key=int)


def _next_id(s: Session, model: type) -> int:
    return int(s.exec(select(func.coalesce(func.max(model.id), 0))).one()) + 1


def load_population(landlord_user_id: int | None = None, landlord_id: int | None = None, *,
                    data_dir: Path | None = None,
                    n_background: int = config.N_BACKGROUND_SUBLETTERS) -> PopulationIds:
    """Load the background into the current database (after reset_db). Without a landlord, Harbor
    Gate Rentals is created first through services (section 15.1)."""
    data_dir = Path(data_dir or config.ML_DATA_DIR)
    paths = [data_dir / n for n in ("listings.csv", "users.csv", "swipes.csv")]
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        raise PopulationError(f"Missing {', '.join(missing)} in {data_dir}: run python -m ml.generate_training_data.")
    keys = [_file_key(p) for p in paths]
    listings, users = _read(keys[0]), _read(keys[1]).set_index("user_id")
    references, flags = _price_references(keys[0])
    if flags:
        raise PopulationError(f"Pool rooms fail the price check (R-FLAG-01): {flags}")

    if landlord_id is None:
        made = services.create_landlord(cast.HARBOR_GATE.person, cast.HARBOR_GATE.company,
                                        account_verified=cast.HARBOR_GATE.verified, persona_key=cast.HARBOR_GATE.key)
        if not made.ok:
            raise PopulationError(made.message)
        landlord_user_id, landlord_id = made.data["user_id"], made.data["landlord_id"]

    background = _background_ids(users, n_background)
    with db.session_scope(write=True) as s:
        user_id = _next_id(s, User)
        listing_id = _next_id(s, Listing)

        def person(gen_id: str, role: Role) -> dict[str, Any]:
            nonlocal user_id
            row = users.loc[gen_id]
            out = dict(id=user_id, role=role.value, display_name=row["display_name"], email=row["email"],
                       school=row["school"] or None, verification_status=VerificationStatus.VERIFIED.value,
                       verify_tries=0, synthetic=True, is_audience=False,
                       persona_key=f"{config.GENERATED_PERSONA_PREFIX}{gen_id}")
            user_id += 1
            return out

        sublessor_rows = {g: person(g, Role.SUBLESSOR) for g in sorted(set(listings["sublessor_id"]), key=int)}
        subletter_rows = {g: person(g, Role.SUBLETTER) for g in background}
        s.execute(insert(User), [*sublessor_rows.values(), *subletter_rows.values()])

        listing_rows, household_rows, by_pool = [], [], {}
        for row in _records(keys[0]):
            by_pool[row["pool_id"]] = listing_id
            listing_rows.append(dict(
                id=listing_id, sublessor_id=sublessor_rows[row["sublessor_id"]]["id"], landlord_id=landlord_id,
                pool_id=int(row["pool_id"]), source=row["source"], source_listing_id=row["source_listing_id"] or None,
                dates_adjusted=as_bool(row["dates_adjusted"]), neighborhood_filled=as_bool(row["neighborhood_filled"]),
                neighborhood=row["neighborhood"], zip=row["zip"] or None, lat=float(row["lat"]), lon=float(row["lon"]),
                room_type=row["room_type"], beds=int(float(row["beds"])) if row["beds"] else None,
                baths=float(row["baths"]) if row["baths"] else None, rent=int(row["rent"]),
                start_date=as_date(row["start_date"]), end_date=as_date(row["end_date"]),
                furnished=as_bool(row["furnished"]), laundry_in_unit=as_bool(row["laundry_in_unit"]),
                private_bath=as_bool(row["private_bath"]), step_free=as_bool(row["step_free"]),
                elevator=as_bool(row["elevator"]), generated_description=row["generated_description"],
                listing_text=None, status=row["demo_status"], flag_reasons=[],
                price_reference=references.get(row["pool_id"]), synthetic=True,
                lease_on_file=True, lease_end=cast.lease_end_for(as_date(row["end_date"])),
                tenant_confirmed_at=config.DEMO_START if row["demo_status"] in TENANT_CONFIRMED_STATUSES else None,
            ))
            household_rows.append(dict(
                listing_id=listing_id, roommate_names=json.loads(row["roommate_names"]),
                bedtime=row["household_bedtime"], cleanliness=row["household_cleanliness"],
                guests=row["household_guests"], noise=row["household_noise"],
                smoking_ok=as_bool(row["household_smoking_ok"]), pets_ok=as_bool(row["household_pets_ok"]),
            ))
            listing_id += 1
        s.execute(insert(Listing), listing_rows)
        s.execute(insert(Household), household_rows)

        answer_id, request_id = _next_id(s, ProfileAnswer), _next_id(s, Request)
        answers, requests = [], []
        for gen_id, user in subletter_rows.items():
            row = users.loc[gen_id]
            for q in config.SUBLETTER_QUESTIONS:
                answers.append(dict(id=answer_id, user_id=user["id"], question=q, answer=row[q]))
                answer_id += 1
            requests.append(dict(
                id=request_id, subletter_id=user["id"], start_date=as_date(row["start_date"]),
                end_date=as_date(row["end_date"]), budget=int(row["budget"]), work_area=row["work_area"],
                needs_furnished=row["needs_furnished"], wants_private_bath=as_bool(row["wants_private_bath"]),
                needs_step_free=as_bool(row["needs_step_free"]), free_text=None, active=True))
            request_id += 1
        s.execute(insert(ProfileAnswer), answers)
        s.execute(insert(Request), requests)

        start = config.DEMO_START - config.BACKGROUND_SWIPES_BEFORE_START
        pool_sublessor = {r["pool_id"]: sublessor_rows[r["sublessor_id"]]["id"] for r in _records(keys[0])}
        swipe_id, swipe_rows = _next_id(s, Swipe), []
        for i, row in enumerate(_records(keys[2])):
            if row["side"] == "subletter" and row["from_user_id"] in subletter_rows:
                frm, to = subletter_rows[row["from_user_id"]]["id"], pool_sublessor[row["listing_id"]]
            elif row["side"] == "household" and row["to_user_id"] in subletter_rows:
                frm, to = pool_sublessor[row["listing_id"]], subletter_rows[row["to_user_id"]]["id"]
            else:
                continue
            liked = as_bool(row["liked"])
            swipe_rows.append(dict(
                id=swipe_id, from_user_id=frm, to_user_id=to, listing_id=by_pool[row["listing_id"]],
                target_detail=None, note=(row["note"] or None) if liked else None, liked=liked, pass_reason=None,
                score_at_time=None, content_score=None, cf_score=None, cf_weight=None, model_mode=None,
                synthetic=True, created_at=start + timedelta(minutes=i)))
            swipe_id += 1
        if swipe_rows:
            s.execute(insert(Swipe), swipe_rows)

        counts = {
            "listings": len(listing_rows),
            "live_listings": sum(r["status"] == "live" for r in listing_rows),
            "sublessors": len(sublessor_rows),
            "background_subletters": len(subletter_rows),
            "swipes": len(swipe_rows),
            "price_checked": sum(references.get(pid) is not None for pid in by_pool),
        }
        events.log_event(s, EventKind.POPULATION_LOADED, actor_id=None, payload=counts)
        return PopulationIds(landlord_user_id, landlord_id, {int(k): v for k, v in by_pool.items()},
                             {int(k): v["id"] for k, v in subletter_rows.items()}, counts)
