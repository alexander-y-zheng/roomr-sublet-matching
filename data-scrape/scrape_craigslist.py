"""Scrape live Craigslist Boston sublet postings.

Searches "sublets & temporary" plus "rooms & shares" filtered to the word "sublet", then saves
each posting page (gzip HTML) at 4-8 s intervals. Headless is fine here.

Usage:
    python scrape_craigslist.py              # everything
    python scrape_craigslist.py --limit 5    # test pull: 5 postings per search
"""
from __future__ import annotations

import argparse
import asyncio
import random
import re

from playwright.async_api import async_playwright

from common import (CRAIGSLIST_SEARCHES, RAW, append_trace, log_manifest, now_iso, today,
                    write_gz, write_json)

DELAY = (4, 8)
POST_RE = re.compile(r"https://www\.craigslist\.org/view/d/[^/\"']+/([A-Za-z0-9]+)")


async def main(limit: int | None):
    day = today()
    out_dir = RAW / "craigslist" / "live" / day
    posts: dict[str, dict] = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="msedge")
        page = await browser.new_page()
        for name, url in CRAIGSLIST_SEARCHES.items():
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(4000)
            # The server-rendered static list holds every result; the JS gallery shows only a page
            # of them, so read links from the full HTML rather than the rendered DOM.
            html = await page.content()
            ids = []
            for m in POST_RE.finditer(html):
                if m.group(1) not in ids:
                    ids.append(m.group(1))
                    posts.setdefault(m.group(1), {"url": m.group(0), "searches": set()})["searches"].add(name)
            print(f"{name}: {len(ids)} postings")
            write_json(RAW / "craigslist" / "index" / day / f"{name}.json",
                       {"search": name, "url": url, "fetched_at": now_iso(),
                        "partial": bool(limit), "listing_ids": ids})
            if limit:   # keep only the first N of this search for test pulls
                for extra in ids[limit:]:
                    if posts.get(extra, {}).get("searches") == {name}:
                        posts.pop(extra, None)
            await asyncio.sleep(random.uniform(*DELAY))

        ok = skipped = failed = 0
        for i, (pid, info) in enumerate(posts.items(), 1):
            path = out_dir / f"{pid}.html.gz"
            if path.exists():
                skipped += 1
                continue
            try:
                resp = await page.goto(info["url"], wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_timeout(1500)
                html = await page.content()
                status = "ok" if resp and resp.status == 200 and "postingbody" in html else f"http_{resp.status if resp else '?'}"
            except Exception as e:   # network hiccup: log and keep going
                html, status = "", f"error:{type(e).__name__}"
            if status == "ok":
                write_gz(path, html)
                write_json(out_dir / f"{pid}.meta.json",
                           {"listing_id": pid, "url": info["url"], "origin": "live",
                            "searches": sorted(info["searches"]), "fetched_at": now_iso()})
                ok += 1
            else:
                failed += 1
            log_manifest(fetched_at=now_iso(), source="craigslist", origin="live",
                         host="craigslist.org", listing_id=pid, url=info["url"], status=status,
                         path=str(path.relative_to(RAW)) if status == "ok" else "")
            print(f"[{i}/{len(posts)}] {status} {pid}")
            await asyncio.sleep(random.uniform(*DELAY))
        await browser.close()

    msg = (f"### {now_iso()} scrape_craigslist\n- searches: {', '.join(CRAIGSLIST_SEARCHES)} (limit={limit})\n"
           f"- postings: {len(posts)}; saved {ok}, already had {skipped}, failed {failed}")
    print(msg)
    append_trace(msg)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    asyncio.run(main(ap.parse_args().limit))
