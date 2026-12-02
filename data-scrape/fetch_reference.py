"""Download public reference data used to enrich listings (no scraping terms involved).

- campuses.csv        : main campus coordinates (approximate, hand-entered)
- mbta_stations.csv   : MBTA subway / light rail / commuter rail stations (MBTA V3 API)
- zcta_centroids.csv  : Massachusetts ZIP (ZCTA) centroids (Census 2020 Gazetteer)
- zori_boston.csv     : Zillow Observed Rent Index by ZIP, Boston metro (Zillow Research)
"""
from __future__ import annotations

import csv
import io
import zipfile

import requests

from common import REFERENCE, append_trace, ensure_dirs, now_iso

UA = {"User-Agent": "Mozilla/5.0 (compatible; mktg4604-student-research/1.0)"}

# Approximate main-campus centre points (+/- ~0.2 mi). Used only for distance features.
CAMPUSES = [
    ("northeastern", "Northeastern University", 42.3398, -71.0892),
    ("bu", "Boston University", 42.3505, -71.1054),
    ("bc", "Boston College", 42.3355, -71.1685),
    ("harvard", "Harvard University", 42.3770, -71.1167),
    ("mit", "MIT", 42.3601, -71.0942),
    ("berklee", "Berklee College of Music", 42.3467, -71.0870),
    ("tufts", "Tufts University (Medford)", 42.4075, -71.1190),
    ("suffolk", "Suffolk University", 42.3588, -71.0616),
    ("emerson", "Emerson College", 42.3522, -71.0661),
    ("massart", "MassArt", 42.3375, -71.0990),
    ("wentworth", "Wentworth Institute of Technology", 42.3370, -71.0950),
    ("simmons", "Simmons University", 42.3392, -71.0995),
    ("umass_boston", "UMass Boston", 42.3134, -71.0377),
    ("longwood", "Longwood Medical Area", 42.3376, -71.1053),
]


def campuses():
    with (REFERENCE / "campuses.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["campus_key", "name", "lat", "lon"])
        w.writerows(CAMPUSES)
    return len(CAMPUSES)


def mbta():
    types = {0: "light_rail", 1: "subway", 2: "commuter_rail"}
    # The route_type filter returns platform-level stops; group them under their parent station.
    rows, mode = {}, {}
    for rt, label in types.items():
        r = requests.get("https://api-v3.mbta.com/stops", params={"filter[route_type]": str(rt)},
                         headers=UA, timeout=60)
        r.raise_for_status()
        for s in r.json()["data"]:
            a = s["attributes"]
            parent = ((s.get("relationships") or {}).get("parent_station") or {}).get("data")
            sid = parent["id"] if parent else s["id"]
            rows.setdefault(sid, (sid, a["name"], a["latitude"], a["longitude"], a.get("municipality") or ""))
            mode.setdefault(sid, set()).add(label)
    with (REFERENCE / "mbta_stations.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["stop_id", "name", "lat", "lon", "municipality", "modes"])
        for sid, name, lat, lon, muni in rows.values():
            w.writerow([sid, name, lat, lon, muni, "|".join(sorted(mode[sid]))])
    return len(rows)


def zcta():
    url = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_zcta_national.zip"
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    txt = z.read(z.namelist()[0]).decode("utf-8")
    rdr = csv.reader(io.StringIO(txt), delimiter="\t")
    header = [h.strip() for h in next(rdr)]
    i_z, i_lat, i_lon = header.index("GEOID"), header.index("INTPTLAT"), header.index("INTPTLONG")
    n = 0
    with (REFERENCE / "zcta_centroids.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["zip", "lat", "lon"])
        for row in rdr:
            z5 = row[i_z].strip()
            if z5.startswith(("010", "011", "012", "013", "014", "015", "016", "017", "018", "019",
                              "020", "021", "022", "023", "024", "025", "026", "027")):
                w.writerow([z5, row[i_lat].strip(), row[i_lon].strip()])
                n += 1
    return n


def zori():
    url = "https://files.zillowstatic.com/research/public_csvs/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv"
    r = requests.get(url, headers=UA, timeout=180)
    r.raise_for_status()
    rdr = csv.reader(io.StringIO(r.text))
    header = next(rdr)
    i_zip, i_metro = header.index("RegionName"), header.index("Metro")
    date_cols = [i for i, h in enumerate(header) if h[:2] in ("19", "20")]
    n = 0
    with (REFERENCE / "zori_boston.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["zip", "month", "zori"])
        for row in rdr:
            if "Boston" not in (row[i_metro] or ""):
                continue
            z5 = row[i_zip].zfill(5)
            for i in date_cols:
                if row[i]:
                    w.writerow([z5, header[i][:7], round(float(row[i]), 1)])
            n += 1
    return n


if __name__ == "__main__":
    ensure_dirs()
    results = {}
    for name, fn in [("campuses", campuses), ("mbta_stations", mbta), ("zcta_centroids", zcta), ("zori_boston", zori)]:
        try:
            results[name] = fn()
        except Exception as e:      # one failed download should not block the others
            results[name] = f"FAILED: {e}"
        print(name, results[name])
    append_trace(f"### {now_iso()} fetch_reference\n- " + "\n- ".join(f"{k}: {v}" for k, v in results.items()))
