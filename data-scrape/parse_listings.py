"""Parse raw portal JSON and Craigslist HTML into one flat row per capture.

Writes data/interim/portals.csv and data/interim/craigslist.csv (one row per raw file; the same
listing can appear several times across days or archive snapshots - build_dataset.py collapses them).
"""
from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime
from pathlib import Path

from bs4 import BeautifulSoup

from common import INTERIM, RAW, read_gz
from preferences import extract, extract_dates

PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
UNIT = re.compile(r"\s*(?:[-,]\s*)?(?:unit|apt\.?|apartment|suite|#|，\s*#)\s*[#]?\s*[\w-]+\b", re.I)


def scrub(text: str) -> str:
    """Remove phone numbers and emails from listing copy (R-PRIV)."""
    text = EMAIL.sub("[email removed]", text or "")
    return PHONE.sub("[phone removed]", text)


def clean_html(s: str) -> str:
    return BeautifulSoup(s or "", "lxml").get_text(" ", strip=True)


def street_no_unit(addr: str) -> str:
    return UNIT.sub("", addr or "").strip(" ,，-")


def iso(d) -> str:
    if not d:
        return ""
    if isinstance(d, (date, datetime)):
        return d.strftime("%Y-%m-%d")
    return str(d)[:10]


def months_between(a: str, b: str) -> float | str:
    try:
        da, db = date.fromisoformat(a), date.fromisoformat(b)
        return round((db - da).days / 30.44, 1)
    except (ValueError, TypeError):
        return ""


def kw_any(items: list[str], *pats: str, neg: str | None = None) -> bool | str:
    """True if an amenity matches; False only if one explicitly negates it (e.g. "No Laundry in
    Unit"); otherwise '' = not mentioned. Sublessors list amenities sparsely, so absence != no."""
    if neg and any(re.search(neg, i, re.I) for i in items):
        return False
    return True if any(re.search(p, i, re.I) for i in items for p in pats) else ""


# ---------------------------------------------------------------- portals
def amenity_items(listing: dict) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for g in listing.get("amenityGroups") or []:
        cat = g.get("categoryName") or g.get("categoryId") or "Other"
        for it in g.get("items") or []:
            name = it.get("name") if isinstance(it, dict) else it
            if name:
                groups.setdefault(cat, []).append(str(name))
    for key, cat in [("convenientFor", "Convenient For"), ("universityFeatures", "University Features"),
                     ("communityFeatures", "Community Features"), ("security", "Security"),
                     ("petAmenities", "Pet Amenities")]:
        for it in listing.get(key) or []:
            name = it.get("name") if isinstance(it, dict) else it
            if name:
                groups.setdefault(cat, [])
                if name not in groups[cat]:
                    groups[cat].append(str(name))
    return groups


def nearest_poi(listing: dict, kind: str) -> tuple[str, float | str, int | str]:
    pois = (listing.get("pointsOfInterest") or {}).get(kind) or []
    best = None
    for p in pois:
        w = p.get("walk") or {}
        if w.get("distance") is not None and (best is None or w["distance"] < best[1]):
            best = (p.get("name", ""), w["distance"], w.get("time", ""))
    return best or ("", "", "")


def parse_portal(raw: dict) -> dict:
    L = raw["listing"]
    lid = raw["listing_id"]
    geo = L.get("geography") or {}
    fps = L.get("floorPlans") or []
    summ = L.get("floorPlanSummary") or {}
    groups = amenity_items(L)
    all_items = [i for v in groups.values() for i in v]
    sublet = L.get("sublet") or {}
    desc = scrub(clean_html(L.get("longDescription") or L.get("shortDescription") or ""))
    title = L.get("name") or ""
    snap = raw.get("snapshot_ts")
    seen_date = (f"{snap[:4]}-{snap[4:6]}-{snap[6:8]}" if snap else raw["fetched_at"][:10])

    prices = [p for fp in fps for p in (fp.get("priceLow"), fp.get("priceHigh")) if p]
    price_lo = min(prices) if prices else (summ.get("price") or {}).get("low")
    price_hi = max(prices) if prices else (summ.get("price") or {}).get("high")
    all_in = L.get("totalMonthlyPrice") or (fps[0].get("allInPriceRange") if fps else "") or ""
    all_in_nums = [int(x.replace(",", "")) for x in re.findall(r"\$([\d,]+)", all_in)]
    beds = [fp.get("beds") for fp in fps if fp.get("beds") is not None]
    baths = [fp.get("baths") for fp in fps if fp.get("baths") is not None]
    sqft = (summ.get("squareFeet") or {}).get("low") or next((fp.get("squareFeet") or fp.get("sqft") for fp in fps if fp.get("squareFeet") or fp.get("sqft")), "")
    max_occ = max([fp.get("maxOccupants") for fp in fps if fp.get("maxOccupants")] or [""] , key=lambda x: x or 0)
    per_bed = any(fp.get("perBedPricing") for fp in fps) or "/Bedroom" in (all_in or "") or "/ Bedroom" in str(summ)

    start = iso(sublet.get("start")) or iso(next((fp.get("availableDate") for fp in fps if fp.get("availableDate")), ""))
    end = iso(sublet.get("end"))
    t_start, t_end, t_ev = extract_dates(f"{title}. {desc}", date.fromisoformat(seen_date))

    ws = L.get("walkScoreInfo") or {}
    fees = []
    for pol in L.get("policies") or []:
        for grp in pol.get("list") or []:
            for f in grp.get("list") or []:
                fees.append(f"{f.get('label')}: {f.get('value')}")
    for u in (L.get("expenses") or {}).get("utilities") or []:
        fees.append(f"utility: {u.get('name') or u}")
    transit_name, transit_mi, transit_min = nearest_poi(L, "transit")
    lease = L.get("leaseTerms") or {}
    lease_terms = [t.get("name") if isinstance(t, dict) else t for t in lease.get("terms") or []]
    hosts = raw.get("hosts_seen") or []

    row = {
        "listing_id": f"portal:{lid}", "source": "portal", "source_hosts": "|".join(hosts),
        "origin": raw.get("origin", "live"), "url": raw["url"], "seen_date": seen_date,
        "fetched_at": raw["fetched_at"], "source_is_active": L.get("isActive"),
        "last_updated": iso(L.get("lastUpdated")), "posted_at": "",
        "title": title, "description": desc,
        "property_type": L.get("propertyType") or "", "property_style": L.get("propertyStyle") or "",
        "is_sublet": L.get("isSublet"), "is_shared_space": L.get("isSharedSpace"),
        "room_type": "private_room" if L.get("isSharedSpace") else "entire_unit",
        "independent_owner": L.get("isIndependentOwner"),
        "address_street": street_no_unit(geo.get("streetAddress") or ""),
        "city": geo.get("cityName") or "", "zip": (geo.get("zipCode") or "")[:5],
        "neighborhood": "|".join(n.get("name", "") for n in geo.get("neighborhoods") or []),
        "lat": geo.get("latitude") or "", "lon": geo.get("longitude") or "",
        "price_low": price_lo or "", "price_high": price_hi or "",
        "price_all_in_low": min(all_in_nums) if all_in_nums else "",
        "price_all_in_high": max(all_in_nums) if all_in_nums else "",
        "price_basis": "per_bedroom" if per_bed else "whole_listing",
        "fees": " ; ".join(fees),
        "available_from": start or iso(t_start), "available_to": end or iso(t_end),
        "dates_from_text": "" if (start and end) else t_ev,
        "lease_term_text": L.get("standardLeaseTerm") or "|".join(filter(None, lease_terms)),
        "lease_sublet_allowed": lease.get("isSubletAllowed"),
        "beds": max(beds) if beds else (summ.get("bedrooms") or {}).get("high", ""),
        "baths": max(baths) if baths else (summ.get("bathrooms") or {}).get("high", ""),
        "sqft": sqft or "", "max_occupants": max_occ,
        "private_bath": L.get("hasPrivateBath") if L.get("hasPrivateBath") is not None else "",
        "furnished": kw_any(all_items, r"(?<!un)furnished", neg=r"unfurnished"),
        "laundry_in_unit": kw_any(all_items, r"washer/dryer in unit|in[- ]unit laundry|washer.*dryer$",
                                  neg=r"no laundry in unit"),
        "laundry_in_building": kw_any(all_items, r"laundry (facilities|room|access|on site|in building)|laundry access"),
        "air_conditioning": kw_any(all_items, r"air condition|\bA/?C\b|central air"),
        "dishwasher": kw_any(all_items, r"dishwasher"),
        "parking": kw_any(all_items, r"parking|garage"),
        "gym": kw_any(all_items, r"fitness|gym"),
        "elevator": kw_any(all_items, r"elevator"),
        "wheelchair_accessible": kw_any(all_items, r"wheelchair|accessib"),
        "internet": kw_any(all_items, r"internet|wi-?fi"),
        "smoke_free": kw_any(all_items, r"smoke[- ]free|non[- ]smoking"),
        "pets_policy": L.get("petTolerance") or "|".join(p.get("name", "") if isinstance(p, dict) else str(p) for p in (L.get("petPolicies") or [])),
        "convenient_for": "|".join(groups.get("Convenient For", [])),
        "amenities": " ; ".join(f"{k}: {', '.join(v)}" for k, v in groups.items()),
        "walk_score": (ws.get("walk") or {}).get("score", ""),
        "transit_score": (ws.get("transit") or {}).get("score", ""),
        "bike_score": (ws.get("bike") or {}).get("score", ""),
        "sound_score": (ws.get("sound") or {}).get("score", ""),
        "nearest_transit_listed": transit_name, "nearest_transit_listed_mi": transit_mi,
        "nearest_transit_listed_walk_min": transit_min,
        "image_count": L.get("imageCount") or "",
    }
    row["term_months"] = months_between(row["available_from"], row["available_to"])
    return add_prefs(row)


# ---------------------------------------------------------------- craigslist
CL_DATE = re.compile(r"available\s+(now|[a-z]{3}\s+\d{1,2})(?:,?\s*(\d{4}))?", re.I)


def parse_craigslist(html: str, meta: dict) -> dict | None:
    s = BeautifulSoup(html, "lxml")
    body_el = s.select_one("#postingbody")
    if not body_el:
        return None
    for qr in body_el.select(".print-qrcode-container, .print-information"):
        qr.decompose()
    desc = scrub(body_el.get_text(" ", strip=True).replace("QR Code Link to This Post", "").strip())
    title_el = s.select_one("#titletextonly")
    title = title_el.get_text(strip=True) if title_el else ""
    price_el = s.select_one(".price")
    price = int(re.sub(r"[^\d]", "", price_el.get_text())) if price_el and re.search(r"\d", price_el.get_text()) else ""
    mp = s.select_one("#map")
    lat = mp.get("data-latitude", "") if mp else ""
    lon = mp.get("data-longitude", "") if mp else ""
    addr_el = s.select_one(".mapaddress")
    addr = addr_el.get_text(" ", strip=True) if addr_el and "google map" not in addr_el.get_text() else ""
    hood_el = s.select_one(".postingtitletext small")
    hood = hood_el.get_text(strip=True).strip("() ") if hood_el else ""

    # Current layout: <div class="attr"><span class="valu">..</span></div>; older (archived)
    # layout: <p class="attrgroup"><span>..</span></p>. Take each attribute's value text once.
    attrs = []
    for g in s.select(".attrgroup"):
        items = g.select(".attr") or g.find_all("span", recursive=False)
        for a in items:
            v = a.select_one(".valu")
            txt = (v or a).get_text(" ", strip=True)
            if txt:
                attrs.append(txt)
    attrs = list(dict.fromkeys(attrs))
    a_low = [a.lower() for a in attrs]
    joined = " | ".join(a_low)

    br = re.search(r"(\d+)\s*BR\s*/\s*([\d.]+)\s*Ba", " ".join(attrs), re.I)
    sq = re.search(r"(\d{2,5})\s*ft", " ".join(attrs))
    times = {}
    for t in s.select(".postinginfos time, .postinginfo time"):
        lbl = t.parent.get_text(" ", strip=True).lower()
        if "posted" in lbl and "posted" not in times:
            times["posted"] = t.get("datetime", "")
        elif "updated" in lbl:
            times["updated"] = t.get("datetime", "")
    pid_el = next((p for p in s.select(".postinginfo") if "post id" in p.get_text()), None)
    post_id = re.sub(r"\D", "", pid_el.get_text()) if pid_el else ""

    snap = meta.get("snapshot_ts")
    seen_date = (f"{snap[:4]}-{snap[4:6]}-{snap[6:8]}" if snap else meta["fetched_at"][:10])
    ref = date.fromisoformat(iso(times.get("posted")) or seen_date)
    avail_from = ""
    m = CL_DATE.search(joined)
    if m:
        if m.group(1).lower() == "now":
            avail_from = iso(times.get("posted")) or seen_date
        else:
            try:
                d = datetime.strptime(f"{m.group(1)} {m.group(2) or ref.year}", "%b %d %Y").date()
                if not m.group(2) and d < ref and (ref - d).days > 60:
                    d = d.replace(year=ref.year + 1)   # "available jan 1" posted in Nov = next Jan
                avail_from = iso(d)
            except ValueError:
                pass
    t_start, t_end, t_ev = extract_dates(f"{title}. {desc}", ref)

    room = ("shared_room" if "room" in joined and "shared" in joined and "private room" not in joined
            else "private_room" if "private room" in joined else "entire_unit")
    housing = next((a for a in a_low if a in {"apartment", "condo", "house", "townhouse", "duplex", "flat",
                                               "loft", "in-law", "cottage/cabin", "manufactured", "assisted living", "land"}), "")

    def has(*pats):
        return any(re.search(p, joined) for p in pats)

    row = {
        "listing_id": f"craigslist:{meta['listing_id']}", "source": "craigslist",
        "source_hosts": "|".join(meta.get("searches") or ["wayback"]),
        "origin": meta.get("origin", "live"), "url": meta["url"], "seen_date": seen_date,
        "fetched_at": meta["fetched_at"], "source_is_active": "", "craigslist_post_id": post_id,
        "last_updated": iso(times.get("updated")), "posted_at": iso(times.get("posted")),
        "title": title, "description": desc, "property_type": housing, "property_style": housing,
        "is_sublet": True, "is_shared_space": room != "entire_unit", "room_type": room,
        "independent_owner": "", "address_street": street_no_unit(addr), "city": "", "zip": "",
        "neighborhood": hood, "lat": lat, "lon": lon,
        "price_low": price, "price_high": price, "price_all_in_low": "", "price_all_in_high": "",
        "price_basis": "per_room" if room != "entire_unit" else "whole_listing", "fees": "",
        "available_from": avail_from or iso(t_start), "available_to": iso(t_end),
        "dates_from_text": t_ev, "lease_term_text": next((a for a in attrs if "rent period" in a.lower()), ""),
        "lease_sublet_allowed": "",
        "beds": int(br.group(1)) if br else "", "baths": float(br.group(2)) if br else "",
        "sqft": int(sq.group(1)) if sq else "", "max_occupants": "",
        "private_bath": (False if "no private bath" in joined else True if "private bath" in joined else ""),
        "furnished": True if has(r"\bfurnished\b") else "",
        "laundry_in_unit": True if has(r"w/d in unit") else (False if has(r"no laundry") else ""),
        "laundry_in_building": True if has(r"laundry in bldg|laundry on site|w/d hookups") else "",
        "air_conditioning": True if has(r"air conditioning") else "",
        "dishwasher": "", "parking": (False if has(r"no parking") else True if has(r"parking|garage|carport") else ""),
        "gym": "", "elevator": "", "wheelchair_accessible": True if has(r"wheelchair") else "",
        "internet": "", "smoke_free": True if has(r"no smoking") else "",
        "pets_policy": "|".join(a for a in a_low if "ok -" in a) or "",
        "convenient_for": "", "amenities": " ; ".join(attrs),
        "walk_score": "", "transit_score": "", "bike_score": "", "sound_score": "",
        "nearest_transit_listed": "", "nearest_transit_listed_mi": "", "nearest_transit_listed_walk_min": "",
        "image_count": len(s.select("#thumbs a, .gallery .slide, .swipe img")) or "",
    }
    # Craigslist prices can be weekly or daily: keep the listed price, normalise to monthly
    period = next((a for a in a_low if a in {"daily", "weekly", "monthly"}), "monthly")
    row["rent_period"] = period
    row["price_listed"] = price
    if price != "" and period != "monthly":
        row["price_low"] = row["price_high"] = round(price * (30.44 if period == "daily" else 4.35))
    row["term_months"] = months_between(row["available_from"], row["available_to"])
    return add_prefs(row)


def add_prefs(row: dict) -> dict:
    prefs, ev = extract(f"{row['title']}. {row['description']}")
    for k in ["pref_gender", "roommate_gender", "num_roommates", "occupant_types_mentioned", "pref_no_smoking",
              "pref_quiet", "pref_clean", "pref_responsible", "pref_no_parties", "lgbtq_friendly",
              "landlord_approval_required", "price_negotiable", "dates_flexible", "lease_takeover",
              "pets_text", "utilities_included_text", "furnished_text", "private_bath_text"]:
        row[k] = prefs.get(k, "")
    # fill unit facts from text where the structured fields are silent
    if row["furnished"] in ("", None) and "furnished_text" in prefs:
        row["furnished"] = prefs["furnished_text"]
    if row["private_bath"] in ("", None) and "private_bath_text" in prefs:
        row["private_bath"] = prefs["private_bath_text"]
    if row["smoke_free"] in ("", None) and prefs.get("pref_no_smoking"):
        row["smoke_free"] = True
    row["pref_evidence"] = json.dumps(ev, ensure_ascii=False) if ev else ""
    return row


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main():
    portal_rows, cl_rows, errors = [], [], []
    for p in sorted((RAW / "portals").glob("*/**/*.json")):
        if p.parent.name == "index" or p.parent.parent.name == "index":
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if "listing" in raw:
                if raw["listing"].get("isSublet") is False:
                    continue
                portal_rows.append(parse_portal(raw))
        except Exception as e:
            errors.append(f"{p.name}: {type(e).__name__}: {e}")
    for p in sorted((RAW / "craigslist").glob("*/**/*.html.gz")):
        try:
            if p.parent.parent.name == "wayback" or p.parent.name == "wayback":
                lid, ts = p.name.replace(".html.gz", "").split("_")
                meta = {"listing_id": lid, "url": "", "origin": "wayback", "snapshot_ts": ts,
                        "fetched_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat()}
                m = re.search(r'<link rel="canonical" href="([^"]+)"', read_gz(p))
                meta["url"] = m.group(1) if m else ""
            else:
                meta = json.loads(p.with_name(p.name.replace(".html.gz", ".meta.json")).read_text(encoding="utf-8"))
            row = parse_craigslist(read_gz(p), meta)
            if row:
                cl_rows.append(row)
        except Exception as e:
            errors.append(f"{p.name}: {type(e).__name__}: {e}")
    write_csv(portal_rows, INTERIM / "portals.csv")
    write_csv(cl_rows, INTERIM / "craigslist.csv")
    print(f"portal rows: {len(portal_rows)}  craigslist rows: {len(cl_rows)}  errors: {len(errors)}")
    for e in errors[:20]:
        print("  ", e)
    return len(portal_rows), len(cl_rows), errors


if __name__ == "__main__":
    main()
