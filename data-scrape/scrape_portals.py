"""Scrape live sublet listings from Boston university off-campus housing portals.

The portals block headless browsers, so this opens a visible Edge window and browses at human
pace (6-10 s between pages). Each listing's own JSON (embedded in the page) is saved raw.

Usage:
    python scrape_portals.py                 # all hosts, all listings
    python scrape_portals.py --limit 5       # test pull: first 5 listings per host
    python scrape_portals.py --hosts offcampus.bu.edu
"""
from __future__ import annotations

import argparse
import asyncio
import math
import random
import re

from playwright.async_api import async_playwright

from common import (PORTAL_HOSTS, PORTAL_ID_RE, PORTAL_SUBLET_PATH, RAW, append_trace,
                    extract_portal_listing, log_manifest, now_iso, today, write_json)

PER_PAGE = 40
DELAY = (6, 10)


async def sleep_polite():
    await asyncio.sleep(random.uniform(*DELAY))


async def goto(page, url: str) -> bool:
    """Navigate; on a bot block wait 90 s and retry once. Returns False if still blocked."""
    for attempt in range(2):
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(2500)
        title = await page.title()
        if resp and resp.status == 200 and "Access Denied" not in title:
            return True
        print(f"  blocked ({resp.status if resp else '?'}) on {url}; waiting 90 s")
        await asyncio.sleep(90)
    return False


async def collect_index(page, host: str, limit: int | None) -> dict[str, str]:
    """Return {listing_id: url} for every sublet card on the host's search pages."""
    found: dict[str, str] = {}
    base = f"https://{host}{PORTAL_SUBLET_PATH}"
    if not await goto(page, base):
        return found
    body = await page.inner_text("body")
    m = re.search(r"([\d,]+)\s+Rentals? Available", body)
    total = int(m.group(1).replace(",", "")) if m else 0
    pages = max(1, math.ceil(total / PER_PAGE))
    print(f"{host}: {total} sublets over {pages} page(s)")
    for p in range(1, pages + 1):
        if p > 1:
            await sleep_polite()
            if not await goto(page, f"{base}/page-{p}"):
                break
        hrefs = await page.eval_on_selector_all(
            "a[href*='/housing/property/']", "els => els.map(e => e.href)")
        for h in hrefs:
            mm = PORTAL_ID_RE.search(h)
            if mm and mm.group(1) not in found:
                found[mm.group(1)] = h.split("?")[0]
        if limit and len(found) >= limit:
            break
    write_json(RAW / "portals" / "index" / today() / f"{host}.json",
               {"host": host, "fetched_at": now_iso(), "reported_total": total,
                "partial": bool(limit), "listing_ids": sorted(found)})
    return found


async def main(hosts: list[str], limit: int | None):
    day = today()
    out_dir = RAW / "portals" / "live" / day
    seen_hosts: dict[str, set[str]] = {}
    urls: dict[str, str] = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, channel="msedge")
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        for host in hosts:
            idx = await collect_index(page, host, limit)
            ids = list(idx)[:limit] if limit else list(idx)
            for lid in ids:
                seen_hosts.setdefault(lid, set()).add(host)
                urls.setdefault(lid, idx[lid])
            await sleep_polite()

        ok = skipped = failed = 0
        for i, (lid, url) in enumerate(urls.items(), 1):
            path = out_dir / f"{lid}.json"
            if path.exists():                       # resume support
                skipped += 1
                continue
            if not await goto(page, url):
                print("  giving up: portal is blocking us; re-run later to resume")
                break
            raw_state = await page.evaluate(
                "() => (document.getElementById('ocp-state') || {}).textContent || ''")
            listing = extract_portal_listing(raw_state, lid) if raw_state else None
            status = "ok" if listing else "no_listing_json"
            if listing:
                write_json(path, {"listing_id": lid, "url": url, "origin": "live",
                                  "hosts_seen": sorted(seen_hosts[lid]), "fetched_at": now_iso(),
                                  "listing": listing})
                ok += 1
            else:
                failed += 1
            log_manifest(fetched_at=now_iso(), source="portal", origin="live",
                         host=",".join(sorted(seen_hosts[lid])), listing_id=lid, url=url,
                         status=status, path=str(path.relative_to(RAW)) if listing else "")
            print(f"[{i}/{len(urls)}] {status} {lid}")
            await sleep_polite()
        await browser.close()

    msg = (f"### {now_iso()} scrape_portals\n- hosts: {', '.join(hosts)} (limit={limit})\n"
           f"- unique listings indexed: {len(urls)}; saved {ok}, already had {skipped}, failed {failed}")
    print(msg)
    append_trace(msg)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hosts", nargs="*", default=PORTAL_HOSTS)
    ap.add_argument("--limit", type=int, default=None, help="max listings per host (for test pulls)")
    a = ap.parse_args()
    asyncio.run(main(a.hosts, a.limit))
