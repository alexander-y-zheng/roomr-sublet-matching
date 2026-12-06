r"""Build-time photo fetcher for Roomr's illustrative room photos (web/CLAUDE.md section 3.4,
rule R-IMG-01). The app never runs this: it serves the committed files only (offline).

    demo\.venv\Scripts\python web\scripts\fetch_photos.py list                 # print candidates, download nothing
    demo\.venv\Scripts\python web\scripts\fetch_photos.py fetch                # download candidates (reviewed: false)
    demo\.venv\Scripts\python web\scripts\fetch_photos.py fetch --kinds bedroom  # search one kind only
    demo\.venv\Scripts\python web\scripts\fetch_photos.py finalize decisions.json

`fetch` downloads more candidates than the targets, so the review can reject freely. Every file is
written to `web/api/static/photos/<kind>/<sha256 prefix>.jpg` with a manifest entry marked
`reviewed: false`. A person (or the agent) then opens every image and writes a decisions file:

    {"bedroom/foo.jpg": {"accept": true},
     "bedroom/bar.jpg": {"accept": false, "reason": "a person in the mirror"}}

`finalize` deletes every rejected file, marks the accepted ones `reviewed: true`, keeps at most
the target count per kind (one photo per neighborhood), and refuses to run while any candidate has
no decision. Only reviewed entries ship (the API serves nothing else).

Sources (no API key): the Wikimedia Commons API and the Openverse API. Licenses: CC0, the Public
Domain Mark, CC BY and CC BY-SA only; never NC, ND or unknown. Standard library only; a generic
User-Agent; at least 1 s between requests; one retry, then the file is skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHOTOS_DIR = ROOT / "web" / "api" / "static" / "photos"
MANIFEST = PHOTOS_DIR / "manifest.json"
REVIEW_FILE = Path(__file__).resolve().parent / "photo_review.json"  # the review's decisions, kept as a record

USER_AGENT = "RoomrDemoPhotoFetcher/1.0 (student class project; offline demo)"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
OPENVERSE_API = "https://api.openverse.org/v1/images/"
PAUSE_SECONDS = 2.0  # at least 1 s between requests (Commons throttles faster clients)
THROTTLED_WAIT_SECONDS = 30  # after an HTTP 429, wait this long before the one retry
THUMB_WIDTH = 900  # Commons answers with its nearest standard thumbnail (960 px)
SMALLER_WIDTHS = (500,)  # a smaller standard Commons thumbnail (Flickr: 640 px), when a file is over MAX_FILE_BYTES
MAX_FILE_BYTES = 250 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MIN_SOURCE_WIDTH = 900  # skip originals too small to look sharp on a card

TARGETS = {"bedroom": 30, "common": 12}  # neighborhoods: one each
CANDIDATES = {"bedroom": 50, "common": 12, "neighborhood": 6}  # candidates kept per kind (per neighborhood)

# Words that mark the wrong kind of room or a photo built around something other than the room.
EXCLUDE_WORDS = ("hotel", "hostel", "museum", "palace", "castle", "dormitory", "dorm", "bunk", "penthouse",
                 "suite", "resort", "historic", "mansion", "exhibit", "manor", "abbey", "church", "villa",
                 "prison", "ship", "train", "cabin", "motel", "hospital", "shop", "store", "showroom",
                 "girl", "boy", "woman", "man ", "people", "portrait", "selfie", "child", "baby", "cat",
                 "dog", "party", "wedding", "logo", "sign", "advert", "1800", "1900", "19th", "18th", " inn",
                 "plantation", "taliesin", "experimental", "studio", "kids", "clutter", "hoard", "museet", "wine",
                 "contractor", "memorial", "bus ", "theater", "theatre", "mile", "marathon", "construction",
                 "demolish", "storage", "closet", "panoramio", "aalto", "frank lloyd", "rudolph", "ruldolph", "couple",
                 "family", "mother", "daughter", "father", "boyfriend", "girlfriend", "young", "breakfast",
                 "sunglasses", "wapuu", "mascot", "flower", "colonial")

EXCLUDE_QUERY = " ".join(f"-{w}" for w in ("hotel", "museum", "palace", "castle", "hostel", "historic",
                                            "people", "woman", "man"))

BEDROOM_COMMONS = [
    f'incategory:"Student bedrooms in the United States" {EXCLUDE_QUERY}',
    f"apartment bedroom {EXCLUDE_QUERY}",
    f"bedroom interior apartment {EXCLUDE_QUERY}",
    f"small bedroom bed desk {EXCLUDE_QUERY}",
    f'incategory:"Bedrooms in the United States" {EXCLUDE_QUERY}',
    f"guest bedroom house {EXCLUDE_QUERY}",
]
STOCK_SOURCES = "stocksnap,wordpress"  # CC0 stock photo sites indexed by Openverse
STOCK_PAGES = 4
# Broad words ("room", "apartment", "home interior") were tried and returned offices, shops and toys.
BEDROOM_STOCK = ["bedroom", "bed", "apartment bed", "bedroom interior", "cozy bedroom", "window curtains",
                 "white bedroom", "bedroom window", "minimal bedroom", "bed pillows", "bedroom lamp", "bedroom plants",
                 "made bed", "bed linen"]
COMMON_STOCK = ["kitchen interior", "living room", "apartment kitchen", "small kitchen", "kitchen cabinets",
                "living room sofa"]
BEDROOM_OPENVERSE = ["guest bedroom", "bedroom makeover", "bedroom after", "master bedroom", "bedroom", "my bedroom", "new bedroom", "apartment bedroom", "small bedroom", "bedroom desk window", "spare bedroom", "bedroom bed window",
                     "guest room bed", "bedroom interior", "apartment bedroom window", "rental bedroom",
                     "empty bedroom apartment", "bedroom hardwood floor", "furnished bedroom"]
COMMON_COMMONS = [
    f"apartment kitchen interior {EXCLUDE_QUERY}",
    f"apartment living room interior {EXCLUDE_QUERY}",
    f'incategory:"Kitchens in the United States" {EXCLUDE_QUERY}',
    f'incategory:"Living rooms in the United States" {EXCLUDE_QUERY}',
]
COMMON_OPENVERSE = ["apartment kitchen", "apartment living room", "kitchen interior", "living room couch",
                    "rental apartment kitchen", "apartment living room window", "kitchen renovation after"]

# The 20 most common neighborhoods in the Roomr pool (ml/data/listings.csv, 2026-12-06) plus the
# cast's Back Bay. Commons searches: houses and streets, not landmarks.
NEIGHBORHOODS: dict[str, list[str]] = {
    "Cambridge": ['incategory:"Houses in Cambridge, Massachusetts"', 'incategory:"Streets in Cambridge, Massachusetts"',
                  "openverse:Cambridgeport houses", "openverse:Inman Square Cambridge houses","openverse:Cambridge MA street houses", '"Cambridge Massachusetts" triple decker houses street', 'incategory:"Triple-decker houses in Massachusetts" Cambridge', 'deepcat:"Cambridge, Massachusetts" house street -church -university -college -school',
                  "openverse:Cambridge Massachusetts houses street"],
    "Brighton": ["openverse:Allston Brighton houses", "openverse:Brighton Massachusetts street", "openverse:Brighton Boston house", "openverse:Brighton triple decker", 'incategory:"Streets in Brighton, Boston"', 'incategory:"Houses in Brighton, Boston"',
                 "openverse:Oak Square Brighton", "openverse:Brighton Center Boston street","openverse:Brighton MA street", '"Brighton, Boston" residential street houses', 'deepcat:"Brighton, Boston" street houses', 'deepcat:"Brighton, Boston" -church -school -station -police',
                 "openverse:Brighton Boston houses"],
    "Somerville": ["openverse:Somerville house porch", "openverse:Somerville victorian house", 'incategory:"Streets in Somerville, Massachusetts"', "openverse:Somerville triple decker", 'incategory:"Houses in Somerville, Massachusetts"', "Somerville Massachusetts street houses"],
    "Davis Square": ["openverse:Somerville MA houses", "openverse:Somerville triple decker house", "openverse:Davis Square triple decker", 'deepcat:"Davis Square (Somerville, Massachusetts)" -station -theatre -diner', "Davis Square Somerville houses",
                     "openverse:Davis Square Somerville street"],
    "West Medford": ['incategory:"West Medford, Massachusetts"', "West Medford Massachusetts street"],
    "Roxbury": ["openverse:Roxbury Boston triple decker", "openverse:Roxbury Boston house porch", "openverse:Roxbury street houses", '"Fort Hill" Roxbury houses', 'deepcat:"Roxbury, Boston" house -church -school -college', "Roxbury Highlands Boston houses",
                "openverse:Roxbury Boston houses"],
    "Mission Hill": ["openverse:Mission Hill Boston house", "openverse:Mission Hill triple decker", 'incategory:"Mission Hill, Boston" street', "Mission Hill Boston street houses"],
    "Fenway/Kenmore": ["openverse:Fenway Boston brownstones", '"Peterborough Street" Boston', 'deepcat:"Fenway-Kenmore, Boston" street -park -stadium -baseball -station', "Fenway Boston apartment buildings street",
                       "openverse:Fenway Boston street apartments"],
    "Brookline": ["openverse:Brookline house porch", 'incategory:"Streets in Brookline, Massachusetts"', "openverse:Brookline brownstones street", 'incategory:"Houses in Brookline, Massachusetts"', "Brookline Massachusetts street houses"],
    "Allston": ['incategory:"Allston, Boston" street', "Allston Boston street houses"],
    "Coolidge Corner": ["openverse:Brookline apartment building", "openverse:Brookline street houses", '"Beacon Street" Brookline apartment buildings', 'deepcat:"Coolidge Corner (Brookline, Massachusetts)" -marathon -theatre -station', "Coolidge Corner Brookline apartment buildings",
                        "openverse:Coolidge Corner Brookline"],
    "South End": ["openverse:South End Boston row houses", "openverse:South End Boston bow front", 'incategory:"South End, Boston"', "openverse:South End Boston street", '"Union Park" Boston row houses', 'deepcat:"South End, Boston" row houses', "South End Boston brownstones street", "openverse:South End Boston brownstones"],
    "Symphony": ["openverse:Back Bay Fens houses", "openverse:Symphony Boston street brownstones", '"Westland Avenue" Boston', '"St. Stephen Street" Boston', '"Symphony Road" Boston', "Gainsborough Street Boston", "openverse:St Botolph Street Boston"],
    "Packard's Corner": ['"Packards Corner" Boston', "Commonwealth Avenue Allston street"],
    "Salem": ['incategory:"Houses in Salem, Massachusetts"', "Salem Massachusetts street houses"],
    "Jamaica Plain": ["openverse:Jamaica Plain Boston houses", "openverse:Jamaica Plain house porch", "openverse:Jamaica Plain triple decker", "openverse:Jamaica Plain street", '"Jamaica Plain" triple decker', 'deepcat:"Jamaica Plain, Boston" house -church -school -cemetery', "Jamaica Plain Boston street houses",
                      "openverse:Jamaica Plain houses"],
    "East Cambridge": ["openverse:Cambridge triple decker", '"East Cambridge" Cambridge houses street', 'deepcat:"East Cambridge, Massachusetts" house street', "East Cambridge Massachusetts houses Thorndike",
                       "openverse:East Cambridge Massachusetts houses"],
    "Boston Downtown": ["openverse:Beacon Hill Boston street", '"Downtown Crossing" Boston Washington Street buildings', 'deepcat:"Downtown Crossing" street -people', "Downtown Boston narrow street buildings", "openverse:downtown Boston street buildings"],
    "Kendall Square": ["openverse:Cambridge Massachusetts row houses", 'incategory:"Kendall Square" street', "Kendall Square Cambridge street"],
    "Melrose": ["openverse:Melrose Massachusetts house", "openverse:Melrose MA street", '"Melrose, Massachusetts" street houses', 'deepcat:"Melrose, Massachusetts" house -school -library -church -station', "Melrose Massachusetts street houses",
                "openverse:Melrose Massachusetts houses"],
    # Pool places with a few rooms each, added in review round 1 when photos were removed.
    "Cambridgeport": ['incategory:"Cambridgeport"', "openverse:Cambridgeport Cambridge street"],
    "Belmont": ['incategory:"Streets in Belmont, Massachusetts"', "openverse:Belmont Massachusetts street houses"],
    "Watertown": ['incategory:"Streets in Watertown, Massachusetts"', "openverse:Watertown Massachusetts street houses"],
    "Dorchester": ['incategory:"Triple-decker houses in Massachusetts" Dorchester', "openverse:Dorchester Boston triple decker",
                   "openverse:Dorchester Boston houses"],
    "Newton": ['incategory:"Houses in Newton, Massachusetts"', "openverse:Newton Massachusetts house"],
    "Medford": ["openverse:Medford Massachusetts house", "openverse:Medford MA street houses"],
    "Malden": ["openverse:Malden Massachusetts house", 'incategory:"Houses in Malden, Massachusetts"'],
    "West Roxbury": ["openverse:West Roxbury Boston house", 'incategory:"Houses in West Roxbury, Boston"'],
    "Roslindale": ["openverse:Roslindale Boston house", 'incategory:"Houses in Roslindale, Boston"'],
    "Chestnut Hill": ['incategory:"Houses in Chestnut Hill, Massachusetts"', 'incategory:"Chestnut Hill, Massachusetts"',
                      "openverse:Chestnut Hill Massachusetts house"],
    "Lynn": ['incategory:"Houses in Lynn, Massachusetts"', "openverse:Lynn Massachusetts houses"],
    "Dedham": ['incategory:"Houses in Dedham, Massachusetts"', "openverse:Dedham Massachusetts house"],
    "Back Bay": ['deepcat:"Back Bay, Boston" houses -church -library -station', "Marlborough Street Boston houses",
                 "Commonwealth Avenue Back Bay brownstones", "openverse:Back Bay Boston brownstones"],
}



# --- HTTP -----------------------------------------------------------------------------------------

_last_request = 0.0


def _get(url: str) -> bytes | None:
    """One paced GET with a single retry; None when both tries fail."""
    global _last_request
    for attempt in (1, 2):
        wait = PAUSE_SECONDS - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"  request failed (try {attempt}): {exc}", file=sys.stderr)
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429 and attempt == 1:
                time.sleep(THROTTLED_WAIT_SECONDS)
    return None


def _json(url: str) -> dict:
    body = _get(url)
    if body is None:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {}


# --- Normalizing a candidate ----------------------------------------------------------------------


def _plain(text: str) -> str:
    """Strip HTML tags and entities from a Commons metadata value."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def normalize_license(name: str) -> str | None:
    """'CC BY-SA 4.0' (Commons), 'by-sa 2.0' (Openverse), 'CC0', 'pdm' -> a canonical short name,
    or None when it isn't one we allow (never NC, ND, unknown or a bare "Public domain")."""
    n = re.sub(r"[\s_-]+", " ", name.strip().upper())
    if re.search(r"\b(NC|ND)\b", n):
        return None
    if n in ("CC0", "CC0 1.0", "CC ZERO", "CC ZERO 1.0"):
        return "CC0 1.0"
    if n in ("PDM", "PDM 1.0", "PUBLIC DOMAIN MARK", "PUBLIC DOMAIN MARK 1.0"):
        return "PDM 1.0"
    m = re.match(r"^(?:CC )?BY( SA)? (\d\.\d)\b", n)
    if m is None:
        return None
    return f"CC BY{'-SA' if m.group(1) else ''} {m.group(2)}"


def _decode_creator(name: str) -> str:
    """Openverse sometimes returns a creator escaped JavaScript-style ("Jaros%u0142aw%20Ceborski")."""
    name = re.sub(r"%u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), name)
    return urllib.parse.unquote(name) if re.search(r"%[0-9a-fA-F]{2}", name) else name


def _excluded(*texts: str) -> bool:
    """A title, description or tag names something we never show; words match at their start, so
    "dorm" also catches "dormitory" but "sign" never catches "design"."""
    blob = " ".join(texts).lower()
    return any(re.search(r"\b" + re.escape(w.strip()), blob) for w in EXCLUDE_WORDS)


def neutral_name(kind: str, body: bytes) -> str:
    """`<kind>/<sha256 prefix>.jpg`: a file name that carries no title text, because a photo's
    title can name a street or a house's address, and the name is part of every card's photo
    `src` (R-DATA-01; review round 1). The title stays in the manifest for the credits page."""
    return f"{kind}/{hashlib.sha256(body).hexdigest()[:16]}.jpg"


# --- Sources --------------------------------------------------------------------------------------


def commons_candidates(query: str, limit: int = 30) -> list[dict]:
    params = {
        "action": "query", "format": "json", "formatversion": "2", "generator": "search",
        "gsrnamespace": "6", "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": str(limit),
        "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": str(THUMB_WIDTH),
        "iiextmetadatafilter": "LicenseShortName|Artist|LicenseUrl|ImageDescription",
    }
    data = _json(f"{COMMONS_API}?{urllib.parse.urlencode(params)}")
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    out = []
    for page in pages:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        if info.get("mime") != "image/jpeg" or info.get("width", 0) < MIN_SOURCE_WIDTH:
            continue
        if info.get("width", 0) < info.get("height", 1):  # landscape only: the card is wider than tall
            continue
        license_name = normalize_license(_plain(meta.get("LicenseShortName", {}).get("value", "")))
        author = _plain(meta.get("Artist", {}).get("value", ""))
        license_url = meta.get("LicenseUrl", {}).get("value", "")
        if license_url.startswith("//"):
            license_url = "https:" + license_url
        license_url = license_url.replace("http://", "https://")
        title = page.get("title", "").removeprefix("File:").rsplit(".", 1)[0]
        description = _plain(meta.get("ImageDescription", {}).get("value", ""))
        if not (license_name and author and license_url and info.get("thumburl")):
            continue
        if _excluded(title, description):
            continue
        out.append({"title": title, "author": author[:120], "license": license_name, "license_url": license_url,
                    "source_url": info.get("descriptionurl", ""), "download": info["thumburl"].split("?")[0],
                    "origin": "Wikimedia Commons"})
    return out


def openverse_candidates(query: str, limit: int = 20, sources: str | None = None, page: int = 1) -> list[dict]:
    """Openverse results from Flickr (downloaded at 800 px), or from the CC0 stock sites StockSnap
    and the WordPress Photo Directory (`STOCK_SOURCES`; about 1,000 px wide); `sources` limits the
    search to some. rawpixel results are handled the same way if a query asks for them."""
    params = {"q": query, "license": "cc0,pdm,by,by-sa", "extension": "jpg", "aspect_ratio": "wide",
              "page_size": str(limit), "mature": "false", "page": str(page)}
    if sources:
        params["source"] = sources
    data = _json(f"{OPENVERSE_API}?{urllib.parse.urlencode(params)}")
    out = []
    for r in data.get("results", []):
        url = r.get("url") or ""
        provider = r.get("provider")
        if provider == "flickr" and re.search(r"staticflickr\.com/.+_[a-z]\.jpg$", url):
            download_url, origin = re.sub(r"_[a-z]\.jpg$", "_c.jpg", url), "Openverse (Flickr)"
        elif provider in ("stocksnap", "rawpixel", "wordpress") and url.startswith("https://"):
            download_url = url
            if provider == "wordpress":  # the WordPress Photo Directory serves 1024 px renditions
                download_url = _wordpress_size(url, r.get("width") or 0, r.get("height") or 0, 1024) or url
            name = {"stocksnap": "StockSnap", "rawpixel": "rawpixel", "wordpress": "WordPress Photo Directory"}[provider]
            download_url, origin = download_url, f"Openverse ({name})"
        else:
            continue
        width, height = r.get("width") or 0, r.get("height") or 0
        if width and height and width < 1.2 * height:  # landscape only: the card is wider than tall
            continue
        version = r.get("license_version") or ""
        license_name = normalize_license(f"{r.get('license', '')} {version}".strip())
        if r.get("license") in ("cc0", "pdm"):
            license_name = normalize_license(r["license"])
        author = _decode_creator((r.get("creator") or "").strip())
        title = (r.get("title") or "").strip()
        tags = " ".join(t.get("name", "") for t in r.get("tags") or [])
        if not (license_name and author and r.get("license_url") and r.get("foreign_landing_url")):
            continue
        if _excluded(title, tags):
            continue
        out.append({"title": title or "Untitled", "author": author[:120], "license": license_name,
                    "license_url": r["license_url"], "source_url": r["foreign_landing_url"],
                    "download": download_url, "origin": origin})
    return out


def _wordpress_size(url: str, width: int, height: int, target: int) -> str | None:
    """'...-2048x1536.jpg' -> '...-1024x768.jpg' (the directory's own smaller rendition)."""
    m = re.search(r"-(\d+)x(\d+)\.(jpe?g)$", url)
    if not (m and width and height):
        return None
    return url[:m.start()] + f"-{target}x{round(height * target / width)}.{m.group(3)}"


def _smaller(url: str, width: int) -> str | None:
    if "upload.wikimedia.org" in url or "thumb.wikimedia.org" in url:
        return re.sub(r"/\d+px-", f"/{width}px-", url)
    if "pd.w.org" in url:
        m = re.search(r"-(\d+)x(\d+)\.(jpe?g)$", url)
        return _wordpress_size(url, int(m.group(1)), int(m.group(2)), 768) if m else None
    if "staticflickr.com" in url:
        return re.sub(r"_[a-z]\.jpg$", "_z.jpg" if width >= 600 else "_n.jpg", url)
    return None


def download(url: str) -> bytes | None:
    """The image at `url`, or a smaller rendition when it is over MAX_FILE_BYTES; None if none fits."""
    body = _get(url)
    for width in SMALLER_WIDTHS:
        if body is None or len(body) <= MAX_FILE_BYTES:
            break
        smaller = _smaller(url, width)
        body = _get(smaller) if smaller else None
    if body is None or len(body) > MAX_FILE_BYTES or not body.startswith(b"\xff\xd8"):
        return None
    return body


# --- Commands -------------------------------------------------------------------------------------


def gather(entries: list[dict], decisions: dict[str, dict],
           kinds: tuple[str, ...] = ("bedroom", "common", "neighborhood"),
           pages: int = 1) -> list[tuple[str, str | None, dict]]:
    """New candidates as (kind, neighborhood, record), deduplicated by source page. Candidates
    already in the manifest count toward each cap unless the review rejected them, and a rejected
    source is never fetched again; a neighborhood whose photo was accepted gets no new candidates."""
    rejected = {e["source_url"] for e in entries if not decisions.get(e["file"], {"accept": True}).get("accept")}
    # finalize removes rejected and surplus files from the manifest but keeps their source pages in the
    # decisions file, so a later fetch never downloads them again.
    rejected |= {d["source_url"] for d in decisions.values() if d.get("source_url") and not d.get("accept")}
    seen = {e["source_url"] for e in entries} | {d["source_url"] for d in decisions.values() if d.get("source_url")}
    have: dict[tuple[str, str | None], int] = {}
    done_hoods = set()
    for e in entries:
        if e["source_url"] not in rejected:
            have[(e["kind"], e["neighborhood"])] = have.get((e["kind"], e["neighborhood"]), 0) + 1
        if e["kind"] == "neighborhood" and decisions.get(e["file"], {}).get("accept"):
            done_hoods.add(decisions[e["file"]].get("neighborhood", e["neighborhood"]))
    plan: list[tuple[str, str | None, dict]] = []

    def add(kind: str, hood: str | None, records: list[dict], cap: int) -> None:
        for rec in records:
            if have.get((kind, hood), 0) >= cap:
                return
            if rec["source_url"] in seen or rec["source_url"] in rejected:
                continue
            seen.add(rec["source_url"])
            plan.append((kind, hood, rec))
            have[(kind, hood)] = have.get((kind, hood), 0) + 1

    for kind, stock_q, commons_q, openverse_q in (
            ("bedroom", BEDROOM_STOCK, BEDROOM_COMMONS, BEDROOM_OPENVERSE),
            ("common", COMMON_STOCK, COMMON_COMMONS, COMMON_OPENVERSE)):
        if kind not in kinds:
            continue
        cap = CANDIDATES[kind]
        for q in stock_q:
            for page in range(1, STOCK_PAGES + 1):
                add(kind, None, openverse_candidates(q, sources=STOCK_SOURCES, page=page), cap)
        per_query = max(4, cap // (len(commons_q) + len(openverse_q)) + 2)
        for q in commons_q:
            add(kind, None, commons_candidates(q)[:per_query], cap)
        for q in openverse_q:
            for page in (1, 2):
                add(kind, None, openverse_candidates(q, page=page)[:per_query], cap)
    for hood, queries in NEIGHBORHOODS.items():
        if "neighborhood" not in kinds or hood in done_hoods:
            continue
        for q in queries:
            if q.startswith("openverse:"):
                for page in range(1, pages + 1):  # deeper pages when the first ones were all rejected
                    add("neighborhood", hood, openverse_candidates(q.removeprefix("openverse:"), page=page),
                        CANDIDATES["neighborhood"])
            else:
                add("neighborhood", hood, commons_candidates(q, limit=20), CANDIDATES["neighborhood"])
    return plan


def _load_decisions() -> dict[str, dict]:
    if REVIEW_FILE.is_file():
        return json.loads(REVIEW_FILE.read_text(encoding="utf-8"))
    return {}


def _load_manifest() -> list[dict]:
    if MANIFEST.is_file():
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    return []


def _save_manifest(entries: list[dict]) -> None:
    order = {"bedroom": 0, "common": 1, "neighborhood": 2}
    entries = sorted(entries, key=lambda e: (order[e["kind"]], e.get("neighborhood") or "", e["file"]))
    MANIFEST.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_list(kinds: tuple[str, ...], pages: int = 1) -> int:
    for kind, hood, rec in gather(_load_manifest(), _load_decisions(), kinds, pages):
        print(f"{kind:12} {hood or '':16} {rec['license']:12} {rec['origin']:20} {rec['title'][:70]}")
    return 0


def cmd_fetch(kinds: tuple[str, ...], pages: int = 1) -> int:
    entries = _load_manifest()
    known = {e["source_url"] for e in entries}
    files = {e["file"] for e in entries}
    today = date.today().isoformat()
    added = 0
    for kind, hood, rec in gather(entries, _load_decisions(), kinds, pages):
        if rec["source_url"] in known:
            continue
        body = download(rec["download"])
        if body is None:
            print(f"  skipped (download failed or too large): {rec['title'][:60]}", file=sys.stderr)
            continue
        rel = neutral_name(kind, body)
        if rel in files:  # the same image from another source page
            continue
        files.add(rel)
        path = PHOTOS_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        entries.append({"file": rel, "kind": kind, "neighborhood": hood, "title": rec["title"],
                        "author": rec["author"], "license": rec["license"], "license_url": rec["license_url"],
                        "source_url": rec["source_url"], "origin": rec["origin"], "fetched_at": today,
                        "reviewed": False, "sha256": hashlib.sha256(body).hexdigest()})
        known.add(rec["source_url"])
        added += 1
        print(f"  {rel} ({len(body) // 1024} KB, {rec['license']})")
        _save_manifest(entries)
    _save_manifest(entries)
    print(f"Downloaded {added} candidates; {len(entries)} in the manifest. Review every image, then finalize.")
    return 0


def cmd_finalize(decisions_path: Path) -> int:
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
    entries = _load_manifest()
    missing = [e["file"] for e in entries if e["file"] not in decisions and not e.get("reviewed")]
    if missing:
        print(f"No decision for {len(missing)} candidates, e.g. {missing[:3]}. Review every image first.")
        return 1
    kept: list[dict] = []
    rejected: dict[str, str] = {}
    for e in entries:
        d = decisions.get(e["file"], {"accept": bool(e.get("reviewed"))})
        if d.get("accept"):
            kept.append({**e, "reviewed": True})
        else:
            rejected[e["file"]] = d.get("reason", "rejected")
    # At most the target count per kind, and one photo per neighborhood (the first accepted).
    final: list[dict] = []
    per_kind: dict[str, int] = {}
    hoods: set[str] = set()
    for e in kept:
        if e["kind"] == "neighborhood":
            if e["neighborhood"] in hoods:
                rejected[e["file"]] = "surplus: the neighborhood already has a photo"
                continue
            hoods.add(e["neighborhood"])
        else:
            per_kind[e["kind"]] = per_kind.get(e["kind"], 0) + 1
            if per_kind[e["kind"]] > TARGETS[e["kind"]]:
                rejected[e["file"]] = f"surplus: over the {TARGETS[e['kind']]}-photo target"
                continue
        final.append(e)
    by_file = {e["file"]: e for e in entries}
    for rel, reason in rejected.items():
        (PHOTOS_DIR / rel).unlink(missing_ok=True)
        decisions[rel] = {**decisions.get(rel, {}), "accept": False, "reason": reason,
                          "source_url": by_file[rel]["source_url"]}
    decisions_path.write_text(json.dumps(decisions, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum((PHOTOS_DIR / e["file"]).stat().st_size for e in final)
    _save_manifest(final)
    counts = {k: sum(1 for e in final if e["kind"] == k) for k in ("bedroom", "common", "neighborhood")}
    print(f"Kept {len(final)} ({counts}), {total / 1024 / 1024:.1f} MB; removed {len(rejected)}.")
    reasons: dict[str, int] = {}
    for r in rejected.values():
        reasons[r] = reasons.get(r, 0) + 1
    for r, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
        print(f"  {n:3} {r}")
    if total > MAX_TOTAL_BYTES:
        print(f"Over the {MAX_TOTAL_BYTES // 1024 // 1024} MB budget: reject more photos.")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("list", "fetch"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--kinds", default="bedroom,common,neighborhood",
                         help="comma-separated kinds to search (default: all three)")
        cmd.add_argument("--pages", type=int, default=1, help="Openverse result pages per neighborhood query")
    fin = sub.add_parser("finalize")
    fin.add_argument("decisions", type=Path)
    args = parser.parse_args(argv)
    if args.cmd in ("list", "fetch"):
        kinds = tuple(k.strip() for k in args.kinds.split(",") if k.strip())
        unknown = set(kinds) - {"bedroom", "common", "neighborhood"}
        if unknown:
            parser.error(f"unknown kinds: {', '.join(sorted(unknown))}")
        return cmd_list(kinds, args.pages) if args.cmd == "list" else cmd_fetch(kinds, args.pages)
    return cmd_finalize(args.decisions)


if __name__ == "__main__":
    sys.exit(main())
