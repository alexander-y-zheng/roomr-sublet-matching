"""Collect past (expired) sublet listings from Internet Archive Wayback Machine snapshots.

Portals and Craigslist only show current listings, so history comes from archived copies of
listing pages. Uses the public CDX index, then fetches each capture's original HTML (`id_` mode)
at 3-5 s intervals.

Usage:
    python scrape_wayback.py                          # all sources, captures from 2019 on
    python scrape_wayback.py --limit 5                # test pull: 5 captures per prefix
    python scrape_wayback.py --min-year 2022 --sources portals
"""
from __future__ import annotations

import argparse
import json
import re
import time

import requests
from bs4 import BeautifulSoup

from common import (PORTAL_HOSTS, PORTAL_ID_RE, RAW, append_trace, extract_portal_listing,
                    log_manifest, now_iso, polite_sleep, write_gz, write_json)

UA = {"User-Agent": "Mozilla/5.0 (compatible; mktg4604-student-research/1.0)"}
CDX = "https://web.archive.org/cdx/search/cdx"
CL_AREAS = ["gbs", "bmw", "nos", "sob", "nwb"]      # Craigslist Boston sub-areas
CL_ID_RE = re.compile(r"/(\d{9,11})\.html")


def get(url: str, params=None, tries: int = 4, timeout: int = 90) -> requests.Response | None:
    for t in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 502, 503, 504):
                wait = 30 * (t + 1)
                print(f"  {r.status_code}, backing off {wait}s")
                time.sleep(wait)
                continue
            return r
        except requests.RequestException as e:
            print(f"  {type(e).__name__}, retrying")
            time.sleep(20 * (t + 1))
    return None


def cdx(prefix: str, min_year: int) -> list[tuple[str, str]]:
    """[(original_url, timestamp)] - one capture per unique URL, 200s only. Cached per prefix."""
    cache = RAW / "wayback_cdx" / (re.sub(r"[^A-Za-z0-9]+", "_", prefix).strip("_") + f"_{min_year}.json")
    if cache.exists():
        rows = json.loads(cache.read_text(encoding="utf-8"))
    else:
        r = get(CDX, params={"url": prefix, "matchType": "prefix", "output": "json",
                             "fl": "original,timestamp", "filter": "statuscode:200",
                             "collapse": "urlkey", "from": str(min_year)})
        if r is None or r.status_code != 200 or not r.text.strip():
            print(f"  CDX failed for {prefix} (re-run later to retry)")
            return []
        rows = r.json()[1:]
        write_json(cache, rows)
    return [(u, ts) for u, ts in rows if int(ts[:4]) >= min_year]


def portal_targets(min_year: int) -> list[dict]:
    out = []
    for host in PORTAL_HOSTS:
        rows = cdx(f"{host}/housing/property/", min_year)
        for u, ts in rows:
            m = PORTAL_ID_RE.search(u)
            if m:
                out.append({"source": "portal", "host": host, "listing_id": m.group(1), "url": u, "ts": ts})
        print(f"{host}: {len(rows)} archived listing pages")
        polite_sleep(3, 5)
    return out


def craigslist_targets(min_year: int) -> list[dict]:
    out = []
    for area in CL_AREAS:
        rows = cdx(f"boston.craigslist.org/{area}/sub/", min_year)
        for u, ts in rows:
            m = CL_ID_RE.search(u)
            if m:
                out.append({"source": "craigslist", "host": "boston.craigslist.org",
                            "listing_id": m.group(1), "url": u.split("?")[0], "ts": ts})
        print(f"craigslist/{area}: {len(rows)} archived pages")
        polite_sleep(3, 5)
    return out


def fetch(t: dict) -> str:
    snap = f"https://web.archive.org/web/{t['ts']}id_/{t['url']}"
    if t["source"] == "portal":
        path = RAW / "portals" / "wayback" / f"{t['listing_id']}_{t['ts']}.json"
    else:
        path = RAW / "craigslist" / "wayback" / f"{t['listing_id']}_{t['ts']}.html.gz"
    if path.exists() or path.with_suffix(".skip").exists():
        return "skipped"
    r = get(snap)
    status = "error" if r is None else ("ok" if r.status_code == 200 else f"http_{r.status_code}")
    if status == "ok":
        if t["source"] == "portal":
            tag = BeautifulSoup(r.text, "lxml").find("script", id="ocp-state")
            listing = extract_portal_listing(tag.string or "", t["listing_id"]) if tag else None
            if listing and listing.get("isSublet"):
                write_json(path, {"listing_id": t["listing_id"], "url": t["url"], "origin": "wayback",
                                  "hosts_seen": [t["host"]], "snapshot_ts": t["ts"],
                                  "fetched_at": now_iso(), "listing": listing})
            else:
                status = "not_sublet" if listing else "no_listing_json"
                path.with_suffix(".skip").write_text(status)     # remember, so resume skips it
        else:
            if "postingbody" in r.text:
                write_gz(path, r.text)
            else:
                status = "no_posting"
                path.with_suffix(".skip").write_text(status)
    log_manifest(fetched_at=now_iso(), source=t["source"], origin="wayback", host=t["host"],
                 listing_id=t["listing_id"], url=t["url"], snapshot_ts=t["ts"], status=status,
                 path=str(path.relative_to(RAW)) if status == "ok" else "")
    return status


def main(sources: list[str], min_year: int, limit: int | None):
    (RAW / "portals" / "wayback").mkdir(parents=True, exist_ok=True)
    (RAW / "craigslist" / "wayback").mkdir(parents=True, exist_ok=True)
    targets = []
    if "portals" in sources:
        targets += portal_targets(min_year)
    if "craigslist" in sources:
        targets += craigslist_targets(min_year)
    if limit:
        # test pulls: try URLs whose slug looks like a sublet first, so the sample is useful
        sublet_slug = re.compile(r"sublet|sublease|summer-\d|spring-semester|semester", re.I)
        targets.sort(key=lambda t: not sublet_slug.search(t["url"]))
        by_src: dict[str, list] = {}
        for t in targets:
            by_src.setdefault(t["host"], []).append(t)
        targets = [t for lst in by_src.values() for t in lst[:limit]]
    write_json(RAW / "wayback_targets.json", targets)
    counts: dict[str, int] = {}
    for i, t in enumerate(targets, 1):
        s = fetch(t)
        counts[s] = counts.get(s, 0) + 1
        print(f"[{i}/{len(targets)}] {s} {t['source']} {t['listing_id']} {t['ts'][:8]}")
        if s != "skipped":
            polite_sleep(3, 5)
    msg = (f"### {now_iso()} scrape_wayback\n- sources: {sources}, min_year={min_year}, limit={limit}\n"
           f"- captures: {len(targets)}; results: {counts}")
    print(msg)
    append_trace(msg)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", default=["portals", "craigslist"])
    ap.add_argument("--min-year", type=int, default=2019)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    main(a.sources, a.min_year, a.limit)
