"""Combine parsed captures into the training table data/processed/listings.csv.

Steps: collapse repeat captures of a listing -> active flag -> location enrichment (campus
distances, nearest MBTA station, ZIP for Craigslist, Zillow rent benchmark) -> cross-post flag
-> data dictionary.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date

import pandas as pd
import requests

from common import INTERIM, PROCESSED, RAW, REFERENCE, append_trace, now_iso
import parse_listings

WALK_MIN_PER_MI = 26          # 3 mph walking pace x 1.3 street-grid detour factor
BOSTON_CENTER = (42.3555, -71.0605)   # Downtown Crossing
BOSTON_RADIUS_MI = 15         # covers Cambridge, Somerville, Brookline, Newton, Medford, Waltham


def haversine_mi(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def census_zcta(lat: float, lon: float) -> str:
    """ZIP Code Tabulation Area containing the point, via the free Census geocoder ('' on failure)."""
    try:
        r = requests.get("https://geocoding.geo.census.gov/geocoder/geographies/coordinates",
                         params={"x": lon, "y": lat, "benchmark": "Public_AR_Current",
                                 "vintage": "Current_Current", "layers": "all", "format": "json"},
                         timeout=60)
        g = r.json()["result"]["geographies"].get("2020 Census ZIP Code Tabulation Areas") or []
        return g[0].get("ZCTA5", "") if g else ""
    except (requests.RequestException, ValueError, KeyError):
        return ""


def latest_index_ids(source_dir: str) -> tuple[set[str], str, bool]:
    """IDs seen on the most recent crawl day of a source's search pages."""
    idx = RAW / source_dir / "index"
    days = sorted(p for p in idx.glob("*") if p.is_dir()) if idx.exists() else []
    if not days:
        return set(), "", False
    ids, partial = set(), False
    for f in days[-1].glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        ids.update(d.get("listing_ids", []))
        partial = partial or d.get("partial", False)
    return ids, days[-1].name, partial


def collapse(df: pd.DataFrame) -> pd.DataFrame:
    """One row per listing: prefer the newest live capture, keep first/last seen dates."""
    df = df.copy()
    df["_live"] = (df["origin"] == "live").astype(int)
    df = df.sort_values(["listing_id", "_live", "seen_date"], ascending=[True, False, False])
    seen = df.groupby("listing_id").agg(
        first_seen=("seen_date", "min"), last_seen=("seen_date", "max"),
        n_captures=("seen_date", "size"),
        origins=("origin", lambda s: "|".join(sorted(set(s)))),
        hosts_all=("source_hosts", lambda s: "|".join(sorted({h for x in s.dropna() for h in str(x).split("|") if h}))))
    out = df.drop_duplicates("listing_id").drop(columns="_live").set_index("listing_id")
    out = out.join(seen)
    out["source_hosts"] = out.pop("hosts_all")
    posted = pd.to_datetime(out["posted_at"], errors="coerce")
    first = pd.to_datetime(out["first_seen"], errors="coerce")
    out["first_seen"] = pd.concat([posted, first], axis=1).min(axis=1).dt.strftime("%Y-%m-%d")
    return out.reset_index()


def add_active(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    today = date.today().isoformat()
    portal_ids, portal_day, p_partial = latest_index_ids("portals")
    cl_ids, cl_day, c_partial = latest_index_ids("craigslist")
    raw_id = df["listing_id"].str.split(":", n=1).str[1]
    in_index = ((df["source"] == "portal") & raw_id.isin(portal_ids)) | \
               ((df["source"] == "craigslist") & raw_id.isin(cl_ids))
    crawl_day = df["source"].map({"portal": portal_day, "craigslist": cl_day})
    live_now = df["origins"].str.contains("live") & in_index & (df["last_seen"] >= crawl_day.fillna(""))
    frm, to = df["available_from"].fillna("").astype(str), df["available_to"].fillna("").astype(str)
    # end before start = sublessor typo (usually the year): don't trust that end date for is_active
    df["dates_inconsistent"] = (frm != "") & (to != "") & (to < frm)
    ended = to.between("0001", today, inclusive="left") & ~df["dates_inconsistent"]
    df["is_active"] = live_now & ~ended
    df["active_reason"] = "listed_on_latest_crawl"
    df.loc[~live_now, "active_reason"] = "not_on_latest_crawl"
    df.loc[df["origins"] == "wayback", "active_reason"] = "archived_only"
    df.loc[live_now & ended, "active_reason"] = "still_posted_but_end_date_passed"
    meta = {"portal_crawl_day": portal_day, "craigslist_crawl_day": cl_day,
            "partial_crawl": p_partial or c_partial}
    return df, meta


def add_location(df: pd.DataFrame) -> pd.DataFrame:
    camp = pd.read_csv(REFERENCE / "campuses.csv")
    mbta = pd.read_csv(REFERENCE / "mbta_stations.csv")
    zc = pd.read_csv(REFERENCE / "zcta_centroids.csv", dtype={"zip": str})
    lat = pd.to_numeric(df["lat"], errors="coerce")
    lon = pd.to_numeric(df["lon"], errors="coerce")
    # Craigslist's Boston search also returns New York and far-suburb posts. Keep their real
    # coordinates, but flag them and skip Boston-specific enrichment for them.
    dist_dt = [haversine_mi(a, b, *BOSTON_CENTER) if pd.notna(a) and pd.notna(b) else None
               for a, b in zip(lat, lon)]
    df["dist_downtown_boston_mi"] = [round(x, 1) if x is not None else None for x in dist_dt]
    df["in_boston_area"] = [None if x is None else x <= BOSTON_RADIUS_MI for x in dist_dt]
    ok = lat.between(41, 43.5) & lon.between(-72.5, -69.5)

    for _, c in camp.iterrows():
        df[f"dist_{c.campus_key}_mi"] = [round(haversine_mi(a, b, c.lat, c.lon), 2) if g else None
                                         for a, b, g in zip(lat, lon, ok)]
    near_name, near_mi, near_mode = [], [], []
    for a, b, g in zip(lat, lon, ok):
        if not g:
            near_name.append(None); near_mi.append(None); near_mode.append(None)
            continue
        d = mbta.apply(lambda s: haversine_mi(a, b, s.lat, s.lon), axis=1)
        i = d.idxmin()
        near_name.append(mbta.at[i, "name"]); near_mi.append(round(d[i], 2)); near_mode.append(mbta.at[i, "modes"])
    df["nearest_mbta_station"] = near_name
    df["nearest_mbta_mi"] = near_mi
    df["nearest_mbta_modes"] = near_mode
    df["nearest_mbta_walk_min_est"] = [round(x * WALK_MIN_PER_MI) if x is not None else None for x in near_mi]

    # Craigslist has no ZIP: look up the ZIP area (ZCTA) containing the point with the Census
    # geocoder (cached); if that fails, fall back to the nearest ZIP centroid.
    df["zip_method"] = ""
    df.loc[df["zip"].fillna("").astype(str).str.len() == 5, "zip_method"] = "source"
    cache_path = REFERENCE / "zcta_lookup_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    need = df["zip"].fillna("").astype(str).str.len().lt(5) & ok
    for i in df.index[need]:
        k = f"{lat[i]:.5f},{lon[i]:.5f}"
        if k not in cache:
            cache[k] = census_zcta(lat[i], lon[i])
            time.sleep(1)
        if cache[k]:
            df.at[i, "zip"], df.at[i, "zip_method"] = cache[k], "census_zcta"
        else:
            d = zc.apply(lambda s: haversine_mi(lat[i], lon[i], s.lat, s.lon), axis=1)
            df.at[i, "zip"], df.at[i, "zip_method"] = zc.at[d.idxmin(), "zip"], "nearest_centroid"
    cache_path.write_text(json.dumps(cache, indent=0), encoding="utf-8")
    df["zip"] = df["zip"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(5).replace("00000", "")
    return df


def add_zori(df: pd.DataFrame) -> pd.DataFrame:
    z = pd.read_csv(REFERENCE / "zori_boston.csv", dtype={"zip": str}).sort_values("month")
    vals = []
    for zp, seen in zip(df["zip"], df["seen_date"].fillna("").astype(str)):
        sub = z[(z["zip"] == zp) & (z["month"] <= seen[:7])]
        vals.append(sub["zori"].iloc[-1] if len(sub) else None)
    df["zori_zip_month"] = vals
    price = pd.to_numeric(df["price_low"], errors="coerce")
    df["price_to_zori"] = (price / pd.to_numeric(df["zori_zip_month"], errors="coerce")).round(2)
    return df


def flag_crossposts(df: pd.DataFrame) -> pd.DataFrame:
    """Same room posted on several sites: ~110 m apart, price within 5%, same room type."""
    df["possible_duplicate_of"] = ""
    key = df.assign(k_lat=pd.to_numeric(df["lat"], errors="coerce").round(3),
                    k_lon=pd.to_numeric(df["lon"], errors="coerce").round(3),
                    k_p=pd.to_numeric(df["price_low"], errors="coerce"))
    key = key.dropna(subset=["k_lat", "k_lon", "k_p"]).sort_values("first_seen")
    for _, g in key.groupby(["k_lat", "k_lon", "room_type"]):
        if len(g) < 2 or g["source"].nunique() < 2:
            continue
        rows = list(g.itertuples())
        for j, r in enumerate(rows[1:], 1):
            for q in rows[:j]:
                if q.source != r.source and abs(q.k_p - r.k_p) <= 0.05 * max(q.k_p, r.k_p):
                    df.loc[df["listing_id"] == r.listing_id, "possible_duplicate_of"] = q.listing_id
                    break
    return df


DICTIONARY = {
    "listing_id": "source:native_id (portal listings are shared across university portals; one row each)",
    "source": "portal (university off-campus housing site) or craigslist",
    "source_hosts": "portal sites / Craigslist searches the listing appeared on",
    "origin": "origin of the kept capture: live (scraped now) or wayback (Internet Archive snapshot)",
    "origins": "all origins seen for this listing", "url": "listing URL",
    "seen_date": "date of the kept capture", "first_seen": "earliest of posted date / any capture date",
    "last_seen": "latest capture date", "n_captures": "number of raw captures merged",
    "is_active": "True = on the latest live crawl AND sublet end date not passed",
    "active_reason": "why is_active is what it is",
    "source_is_active": "portal's own isActive flag at capture time",
    "posted_at": "Craigslist posting date", "last_updated": "date the poster last edited the listing",
    "title": "listing title", "description": "listing text, phone numbers and emails removed",
    "property_type": "property type as given by the source", "property_style": "building style",
    "is_sublet": "source marks it as a sublet", "is_shared_space": "room in a shared unit",
    "room_type": "private_room / shared_room / entire_unit",
    "independent_owner": "portal: posted by an individual rather than a property manager",
    "address_street": "street address with unit number removed",
    "city": "city", "zip": "5-digit ZIP",
    "zip_method": "source (given by listing) / census_zcta (Census ZIP area containing the point) / nearest_centroid (fallback)",
    "neighborhood": "neighbourhood name(s) from the source", "lat": "latitude", "lon": "longitude",
    "in_boston_area": f"True if within {BOSTON_RADIUS_MI} mi of downtown Boston; False = elsewhere (Craigslist search returns some NY / far-suburb posts); blank = no coordinates",
    "dist_downtown_boston_mi": "straight-line miles to Downtown Crossing",
    "price_low": "monthly rent (USD), low end of listed range (weekly/daily Craigslist prices converted)",
    "price_high": "monthly rent, high end",
    "rent_period": "Craigslist rent period as listed: monthly / weekly / daily",
    "price_listed": "Craigslist price exactly as listed, before conversion to monthly",
    "price_all_in_low": "portal 'total monthly price' incl. required monthly fees, low",
    "price_all_in_high": "portal total monthly price, high",
    "price_basis": "per_bedroom / per_room (price for the room) or whole_listing",
    "fees": "listed fees and utilities (label: value)",
    "available_from": "sublet start date (structured field, else parsed from text)",
    "available_to": "sublet end date (structured field, else parsed from text)",
    "dates_from_text": "text snippet the dates were parsed from, when not structured",
    "term_months": "sublet length in months", "lease_term_text": "lease term as written",
    "lease_sublet_allowed": "portal flag: lease allows subletting",
    "beds": "bedrooms (portal: per floor plan; Craigslist: unit BR)", "baths": "bathrooms",
    "sqft": "square feet", "max_occupants": "portal: maximum occupants of the unit",
    "private_bath": "True/False/blank(unknown)",
    "furnished": "True / False / blank = not mentioned (structured amenities, else text)",
    "laundry_in_unit": "True / False / blank", "laundry_in_building": "True / blank",
    "air_conditioning": "True / blank", "dishwasher": "True / blank", "parking": "True / False / blank",
    "gym": "True / blank", "elevator": "True / blank", "wheelchair_accessible": "True / blank",
    "internet": "True / blank", "smoke_free": "True / blank",
    "pets_policy": "source pet policy text", "convenient_for": "portal: Undergraduates / Graduate Students / Faculty/Staff",
    "amenities": "all amenity / attribute strings, grouped 'Category: a, b'",
    "walk_score": "Walk Score (portal)", "transit_score": "Transit Score (portal)",
    "bike_score": "Bike Score (portal)", "sound_score": "HowLoud sound score (portal)",
    "nearest_transit_listed": "portal's nearest transit stop", "nearest_transit_listed_mi": "walking miles",
    "nearest_transit_listed_walk_min": "walking minutes",
    "image_count": "number of photos (photos themselves are not downloaded)",
    "pref_gender": "SUBLESSOR PREFERENCE (text): gender wanted for the subletter: female / male / any",
    "roommate_gender": "gender of the existing roommates (text): female / male / mixed",
    "num_roommates": "number of roommates the subletter would live with (text)",
    "occupant_types_mentioned": "occupant types mentioned (student, grad_student, intern_coop, professional...) - mentions, not strict requirements",
    "pref_no_smoking": "SUBLESSOR PREFERENCE: no smoking", "pref_quiet": "mentions quiet",
    "pref_clean": "mentions clean / tidy", "pref_responsible": "asks for responsible / respectful tenant",
    "pref_no_parties": "no parties", "lgbtq_friendly": "says LGBTQ-friendly",
    "landlord_approval_required": "landlord / management must approve the subletter",
    "price_negotiable": "rent negotiable / OBO", "dates_flexible": "dates flexible or extendable",
    "lease_takeover": "lease takeover rather than a sublet",
    "pets_text": "pet rule from text: allowed / not_allowed",
    "utilities_included_text": "utilities included per text: True / False",
    "furnished_text": "furnished per text", "private_bath_text": "private bath per text",
    "pref_evidence": "JSON: field -> text snippet that triggered each text-derived value (for auditing)",
    "craigslist_post_id": "Craigslist numeric post id",
    "nearest_mbta_station": "nearest MBTA subway / light rail / commuter rail station (straight line)",
    "nearest_mbta_mi": "straight-line miles to it", "nearest_mbta_modes": "modes at that station",
    "nearest_mbta_walk_min_est": f"estimated walk minutes ({WALK_MIN_PER_MI} min per straight-line mile)",
    "zori_zip_month": "Zillow Observed Rent Index for the ZIP, month of capture (whole-unit typical rent)",
    "price_to_zori": "price_low / zori_zip_month (per-room prices will sit well below 1)",
    "possible_duplicate_of": "listing_id of a likely cross-post of the same room on another source",
    "dates_inconsistent": "True if available_to is before available_from (poster typo, usually the year); that end date is ignored for is_active",
    "price_outlier": "True if monthly price_low < $300 or > $8,000 (e.g. a wrong rent-period dropdown, or a nightly short-term rental); check before training",
}


def main():
    parse_listings.main()
    frames = [pd.read_csv(INTERIM / f, dtype=str) for f in ("portals.csv", "craigslist.csv")
              if (INTERIM / f).exists() and (INTERIM / f).stat().st_size > 0]
    df = pd.concat(frames, ignore_index=True)
    df = collapse(df)
    df, meta = add_active(df)
    df = add_location(df)
    df = add_zori(df)
    df = flag_crossposts(df)
    p = pd.to_numeric(df["price_low"], errors="coerce")
    df["price_outlier"] = (p < 300) | (p > 8000)

    for c in [c for c in df.columns if c.startswith("dist_")]:
        DICTIONARY.setdefault(c, f"straight-line miles to {c[5:-3]} campus")
    front = ["listing_id", "source", "is_active", "active_reason", "in_boston_area", "title", "price_low", "price_high",
             "price_basis", "available_from", "available_to", "term_months", "room_type", "beds", "baths",
             "address_street", "neighborhood", "city", "zip", "lat", "lon"]
    df = df[front + [c for c in df.columns if c not in front]]
    PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED / "listings.csv", index=False)
    pd.DataFrame([{"column": c, "description": DICTIONARY.get(c, "")} for c in df.columns]) \
        .to_csv(PROCESSED / "data_dictionary.csv", index=False)

    summary = {
        "rows": len(df), "active": int(df["is_active"].sum()),
        "in_boston_area": int((df["in_boston_area"] == True).sum()),  # noqa: E712
        "active_in_boston_area": int((df["is_active"] & (df["in_boston_area"] == True)).sum()),  # noqa: E712
        "by_source": df["source"].value_counts().to_dict(),
        "by_origin": df["origins"].value_counts().to_dict(),
        "with_price": int(pd.to_numeric(df["price_low"], errors="coerce").notna().sum()),
        "with_dates": int((df["available_from"].fillna("") != "").sum()),
        "with_gender_pref": int((df["pref_gender"].fillna("") != "").sum()),
        "possible_crossposts": int((df["possible_duplicate_of"] != "").sum()),
        **meta,
    }
    print(json.dumps(summary, indent=1))
    append_trace(f"### {now_iso()} build_dataset\n- " + "\n- ".join(f"{k}: {v}" for k, v in summary.items()))


if __name__ == "__main__":
    main()
