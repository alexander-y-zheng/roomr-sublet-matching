"""Shared helpers: paths, polite delays, the raw-data manifest, and portal state decoding."""
from __future__ import annotations

import base64
import binascii
import csv
import gzip
import json
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # final-project/
DATA = ROOT / "data"
RAW = DATA / "raw"
INTERIM = DATA / "interim"
PROCESSED = DATA / "processed"
REFERENCE = DATA / "reference"
MANIFEST = RAW / "manifest.csv"
TRACE = ROOT / "data-scrape" / "TRACE.md"

# University off-campus portals (all on the same vendor platform). Verified reachable 2026-12-01.
PORTAL_HOSTS = [
    "aptsearch.northeastern.edu",
    "offcampus.bu.edu",
    "offcampus.tufts.edu",
    "offcampushousing.bc.edu",
    "offcampushousing.suffolk.edu",
    "offcampus.massart.edu",
]
PORTAL_SUBLET_PATH = "/housing/extras-Sublets+Only"

# Craigslist Boston: "sublets & temporary" category, plus "rooms & shares" searched for "sublet".
CRAIGSLIST_SEARCHES = {
    "sub": "https://www.craigslist.org/search/area/boston?cat=sub",
    "roo_sublet": "https://www.craigslist.org/search/area/boston?cat=roo&query=sublet",
}

MANIFEST_FIELDS = ["fetched_at", "source", "origin", "host", "listing_id", "url",
                   "snapshot_ts", "status", "path"]


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def polite_sleep(lo: float, hi: float) -> None:
    time.sleep(random.uniform(lo, hi))


def ensure_dirs() -> None:
    for d in (RAW, INTERIM, PROCESSED, REFERENCE):
        d.mkdir(parents=True, exist_ok=True)


def log_manifest(**row) -> None:
    ensure_dirs()
    new = not MANIFEST.exists()
    with MANIFEST.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in MANIFEST_FIELDS})


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def write_gz(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(text)


def read_gz(path: Path) -> str:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- portal state decoding
PORTAL_ID_RE = re.compile(r"/housing/property/[^/\"'?#]+/([a-z0-9]{6,12})")

# Contact details we never keep, even in raw files (R-PRIV).
PORTAL_PII_KEYS = {"pmcInfo", "displayPhone", "residentialListingAgent", "leads",
                   "guestCardProducts", "guestCardRequiredFields", "guestCardOptionalFields"}


def _unescape_state(t: str) -> str:
    return (t.replace("&q;", '"').replace("&s;", "'").replace("&l;", "<")
             .replace("&g;", ">").replace("&a;", "&"))


def decode_portal_state(raw_state: str) -> dict:
    """Decode the server-rendered <script id="ocp-state"> blob into {request_url: response}.

    Two encodings exist: 2021-era pages escape the whole blob; current pages keep the outer
    JSON plain, base64-encode the keys and escape each response body string.
    """
    if raw_state.lstrip().startswith("{&q;"):
        d = json.loads(_unescape_state(raw_state))
    else:
        d = json.loads(raw_state)
    out = {}
    for k, v in d.items():
        key = k
        if not k.startswith("G.") and len(k) > 20:
            try:
                key = base64.b64decode(k, validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError):
                pass
        if isinstance(v, dict) and "body" in v:
            body = v["body"]
            if isinstance(body, str):
                try:
                    body = json.loads(_unescape_state(body))
                except json.JSONDecodeError:
                    body = None
            v = body
        out[key] = v
    return out


def extract_portal_listing(raw_state: str, listing_id: str) -> dict | None:
    """Return the listing JSON (the portal's own /bff/listing/<id> response), contact fields removed.

    Returns None if the state blob is missing or truncated (happens in some archived captures).
    """
    try:
        st = decode_portal_state(raw_state)
    except (json.JSONDecodeError, ValueError):
        return None
    for k, v in st.items():
        if f"/bff/listing/{listing_id}" in k and "/nearby" not in k and isinstance(v, dict):
            listing = v.get("data", v)
            if isinstance(listing, dict) and listing.get("name") is not None:
                return {kk: vv for kk, vv in listing.items() if kk not in PORTAL_PII_KEYS}
    return None


def append_trace(text: str) -> None:
    TRACE.parent.mkdir(parents=True, exist_ok=True)
    with TRACE.open("a", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n\n")
