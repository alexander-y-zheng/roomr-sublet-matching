"""Load the generated listings pool into a test database (CLAUDE.md sections 12.2 and 15.2).

A test helper, not the seed: step 6's seed/population.py replaces it. It loads what section 15.2
describes, enough for decks, CF and the coverage tests:
- one verified landlord (fictional) managing every pool room;
- the pool rooms with their households and sublessors, with the status `demo_status` says
  (seeded pool rooms skip the price check, section 12.2);
- N_BACKGROUND_SUBLETTERS generated subletters (fixed-seed sample) with their answers, requests
  and swipes. Generated users carry persona_key "gen:<id>", so CF treats their demo swipes and
  their training swipes as one user (section 12.4).
"""

import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from core import config, db
from core.features import as_bool, as_date
from core.models import (
    Household,
    Landlord,
    Listing,
    ProfileAnswer,
    Request,
    Role,
    Swipe,
    User,
    VerificationStatus,
)


def load_pool(data_dir: Path, n_background: int = config.N_BACKGROUND_SUBLETTERS) -> dict:
    """Fill the current (empty, initialized) database. Returns id maps for the tests."""
    listings = pd.read_csv(data_dir / "listings.csv", dtype=str, keep_default_na=False)
    users = pd.read_csv(data_dir / "users.csv", dtype=str, keep_default_na=False).set_index("user_id")
    swipes = pd.read_csv(data_dir / "swipes.csv", dtype=str, keep_default_na=False)
    rng = np.random.default_rng(config.SEED)
    subletter_ids = sorted(users.index[users["role"] == "subletter"], key=int)
    background = sorted(rng.choice(subletter_ids, size=min(n_background, len(subletter_ids)), replace=False), key=int)

    def person(gen_id: str, role: Role) -> User:
        row = users.loc[gen_id]
        return User(role=role.value, display_name=row["display_name"], email=row["email"], school=row["school"],
                    verification_status=VerificationStatus.VERIFIED.value, synthetic=True,
                    persona_key=f"{config.GENERATED_PERSONA_PREFIX}{gen_id}")

    with db.session_scope() as s:
        owner = User(role=Role.LANDLORD.value, display_name="Dana", email="dana@example.com", synthetic=True,
                     verification_status=VerificationStatus.VERIFIED.value, persona_key="harbor_gate")
        s.add(owner)
        s.flush()
        landlord = Landlord(user_id=owner.id, company="Harbor Gate Rentals", account_verified=True)
        s.add(landlord)
        s.flush()

        sublessors: dict[str, User] = {}
        for gen_id in sorted(set(listings["sublessor_id"]), key=int):
            sublessors[gen_id] = person(gen_id, Role.SUBLESSOR)
        s.add_all(sublessors.values())
        s.flush()

        by_pool: dict[str, Listing] = {}
        for row in listings.to_dict("records"):
            listing = Listing(
                sublessor_id=sublessors[row["sublessor_id"]].id, landlord_id=landlord.id, pool_id=int(row["pool_id"]),
                source=row["source"], source_listing_id=row["source_listing_id"] or None,
                dates_adjusted=as_bool(row["dates_adjusted"]), neighborhood_filled=as_bool(row["neighborhood_filled"]),
                neighborhood=row["neighborhood"], zip=row["zip"] or None, lat=float(row["lat"]), lon=float(row["lon"]),
                room_type=row["room_type"], beds=int(float(row["beds"])) if row["beds"] else None,
                baths=float(row["baths"]) if row["baths"] else None, rent=int(row["rent"]),
                start_date=as_date(row["start_date"]), end_date=as_date(row["end_date"]),
                furnished=as_bool(row["furnished"]), laundry_in_unit=as_bool(row["laundry_in_unit"]),
                private_bath=as_bool(row["private_bath"]), step_free=as_bool(row["step_free"]),
                elevator=as_bool(row["elevator"]), generated_description=row["generated_description"],
                status=row["demo_status"], synthetic=True,
            )
            by_pool[row["pool_id"]] = listing
        s.add_all(by_pool.values())
        s.flush()
        s.add_all(Household(
            listing_id=by_pool[row["pool_id"]].id, roommate_names=json.loads(row["roommate_names"]),
            bedtime=row["household_bedtime"], cleanliness=row["household_cleanliness"],
            guests=row["household_guests"], noise=row["household_noise"],
            smoking_ok=as_bool(row["household_smoking_ok"]), pets_ok=as_bool(row["household_pets_ok"]),
        ) for row in listings.to_dict("records"))

        subletters: dict[str, User] = {gen_id: person(gen_id, Role.SUBLETTER) for gen_id in background}
        s.add_all(subletters.values())
        s.flush()
        for gen_id, user in subletters.items():
            row = users.loc[gen_id]
            s.add_all(ProfileAnswer(user_id=user.id, question=q, answer=row[q]) for q in config.SUBLETTER_QUESTIONS)
            s.add(Request(subletter_id=user.id, start_date=as_date(row["start_date"]), end_date=as_date(row["end_date"]),
                          budget=int(row["budget"]), work_area=row["work_area"], needs_furnished=row["needs_furnished"],
                          wants_private_bath=as_bool(row["wants_private_bath"]),
                          needs_step_free=as_bool(row["needs_step_free"])))

        start = config.DEMO_START - timedelta(days=7)
        pool_sublessor = {pid: l.sublessor_id for pid, l in by_pool.items()}
        for i, row in enumerate(swipes.to_dict("records")):
            if row["side"] == "subletter" and row["from_user_id"] in subletters:
                frm, to = subletters[row["from_user_id"]].id, pool_sublessor[row["listing_id"]]
            elif row["side"] == "household" and row["to_user_id"] in subletters:
                frm, to = pool_sublessor[row["listing_id"]], subletters[row["to_user_id"]].id
            else:
                continue
            liked = as_bool(row["liked"])
            s.add(Swipe(from_user_id=frm, to_user_id=to, listing_id=by_pool[row["listing_id"]].id, liked=liked,
                        note=(row["note"] or None) if liked else None, synthetic=True,
                        created_at=start + timedelta(minutes=i)))
        return {
            "landlord_user_id": owner.id,
            "listing_by_pool": {int(k): v.id for k, v in by_pool.items()},
            "background": {int(k): v.id for k, v in subletters.items()},
        }
