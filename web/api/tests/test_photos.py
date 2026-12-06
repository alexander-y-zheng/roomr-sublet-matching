"""S11 acceptance (web/CLAUDE.md sections 3.4 and 11): illustrative photos, rule R-IMG-01.

The committed photo set: every manifest entry has an allowed license, an author and a source page,
a file whose SHA-256 matches, and `reviewed: true`; the set is about 8 MB at most and has at least
20 bedroom, 8 common-space and 12 neighborhood photos. Only manifest files are served (path
traversal is a 404). The assignment is stable across server starts (SHA-256, never `hash()`) and a
room gets the same photos in every view; every photo is labeled "Illustrative"."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import photos
from conftest import needs_pool
from core import queries

API_DIR = Path(__file__).resolve().parent.parent
PHOTOS_DIR = photos.DEFAULT_PHOTOS_DIR
MANIFEST = PHOTOS_DIR / "manifest.json"
MAX_TOTAL_BYTES = 8 * 1024 * 1024  # "about 8 MB in total"
MAX_FILE_BYTES = 250 * 1024  # "at most about 250 KB" each
LICENSE_URL_HOSTS = ("https://creativecommons.org/",)
# The photo sources the fetcher uses (never a listing site; R-DATA-01).
SOURCE_HOSTS = ("https://commons.wikimedia.org/", "https://www.flickr.com/", "https://stocksnap.io/",
                "https://wordpress.org/photos/")
TRAVERSAL = ["../manifest.json", "manifest.json", "bedroom/../manifest.json", "%2e%2e/schemas.py",
             "..%2F..%2Fschemas.py", "bedroom/%2e%2e/%2e%2e/schemas.py", "..\\schemas.py", "bedroom\\..\\..\\schemas.py",
             "/etc/passwd", "C:/Windows/win.ini", "bedroom/", "bedroom", "bedroom/missing.jpg", "../static/photos/manifest.json",
             "../../photos.py", "BEDROOM/BED-ROOM.JPG"]


def _manifest() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@pytest.fixture
def no_cache():
    photos._load.cache_clear()
    yield
    photos._load.cache_clear()


# --- The committed set --------------------------------------------------------------------------


def test_RT_IMG_01_every_manifest_entry_is_credited_licensed_reviewed_and_intact():
    entries = _manifest()
    assert entries, "the photo set is committed (S11); the empty-manifest fallback is tested below"
    files = set()
    for e in entries:
        assert e["reviewed"] is True, e["file"]
        assert photos.license_allowed(e["license"]), (e["file"], e["license"])
        assert not any(bad in e["license"].upper() for bad in ("NC", "ND")), e["file"]
        assert e["author"].strip() and e["title"].strip(), e["file"]
        assert e["source_url"].startswith(SOURCE_HOSTS), (e["file"], e["source_url"])
        assert e["license_url"].startswith(LICENSE_URL_HOSTS), (e["file"], e["license_url"])
        assert e["kind"] in photos.KINDS and e["file"].startswith(e["kind"] + "/") and e["file"].endswith(".jpg")
        assert (e["kind"] == "neighborhood") == bool(e["neighborhood"]), e["file"]
        body = (PHOTOS_DIR / e["file"]).read_bytes()
        assert body.startswith(b"\xff\xd8"), e["file"]  # a JPEG
        assert hashlib.sha256(body).hexdigest() == e["sha256"], e["file"]
        assert len(body) <= MAX_FILE_BYTES, e["file"]
        assert e["fetched_at"], e["file"]
        files.add(e["file"])
    assert len(files) == len(entries), "one entry per file"
    on_disk = {p.relative_to(PHOTOS_DIR).as_posix() for p in PHOTOS_DIR.rglob("*") if p.is_file()}
    assert on_disk - files == {"manifest.json"}, "every file on disk is a reviewed manifest entry"
    hoods = [e["neighborhood"] for e in entries if e["kind"] == "neighborhood"]
    assert len(hoods) == len(set(hoods)), "one photo per neighborhood"


# A house's street address ("53 Chester Street", "2 Seymour Road") in a photo's title.
ADDRESS = re.compile(r"\d+[A-Za-z]?(-\d+)?\s+[A-Z][\w.]*(\s+[A-Z][\w.]*)?\s+"
                     r"(Street|St|Avenue|Ave|Road|Rd|Place|Pl|Terrace|Ter|Court|Ct|Way|Lane|Ln|Drive|Dr|Boulevard)")


def test_RT_IMG_01_file_names_and_titles_carry_no_address():
    """Review round 1 (R-DATA-01): a file name is part of every card's photo `src`, so it carries no
    title text (`<kind>/<sha256 prefix>.jpg`); no title gives a street address."""
    for e in _manifest():
        assert re.fullmatch(r"(bedroom|common|neighborhood)/[0-9a-f]{16}\.jpg", e["file"]), e["file"]
        assert e["file"].split("/")[1][:16] == e["sha256"][:16], e["file"]
        assert not ADDRESS.search(e["title"]), e["title"]


SUFFIXES = {"st": "street", "street": "street", "ave": "avenue", "av": "avenue", "avenue": "avenue", "rd": "road",
            "road": "road", "pl": "place", "place": "place", "ter": "terrace", "terr": "terrace", "terrace": "terrace",
            "ct": "court", "court": "court", "way": "way", "ln": "lane", "lane": "lane", "dr": "drive", "drive": "drive",
            "blvd": "boulevard", "boulevard": "boulevard", "pkwy": "parkway", "parkway": "parkway", "sq": "square",
            "square": "square", "cir": "circle", "circle": "circle", "row": "row"}


def _words(text: str) -> list[str]:
    return [SUFFIXES.get(w, w) for w in re.sub(r"[^a-z0-9 ]", " ", text.lower()).split()]


# "Allston Boston street scene I": "Boston street" is a street name elsewhere, but here the title
# means a street scene in Allston, Boston. The only phrase allowed through (checked by hand).
NOT_A_STREET = {("Allston Boston street scene I", "boston street")}


def _street_phrases(text: str) -> set[str]:
    """"<name> <suffix>" pairs ("elm street"), with the suffix spelled out ("St" -> "street")."""
    words = _words(text)
    return {f"{words[i - 1]} {w}" for i, w in enumerate(words)
            if i > 0 and w in SUFFIXES.values() and not words[i - 1].isdigit()}


@needs_pool
def test_RT_IMG_01_no_photo_names_a_street_where_a_scraped_post_sits():
    """Review rounds 1 and 2 (R-DATA-01): a neighborhood photo goes to every card of its
    neighborhood, Around Boston included, so its title must not point at a scraped post. No photo
    title names a street that appears in any snapshot row's address, title or description."""
    import pandas as pd

    from core import config

    raw = pd.read_csv(config.LISTINGS_SNAPSHOT, dtype=str, keep_default_na=False,
                      usecols=["address_street", "title", "description"])
    streets = {p for column in raw.columns for text in raw[column] for p in _street_phrases(text)}
    assert len(streets) > 100  # the snapshot's streets were read
    corpus = " " + " ".join(" ".join(_words(t)) for column in raw.columns for t in raw[column]) + " "
    for e in _manifest():
        for phrase in _street_phrases(e["title"]) - {p for t, p in NOT_A_STREET if t == e["title"]}:
            assert phrase not in streets and f" {phrase} " not in corpus, (e["title"], phrase)
    assert all(any(e["title"] == t for e in _manifest()) for t, _ in NOT_A_STREET), "stale allowance"


def test_RT_IMG_01_only_the_four_open_licenses_pass():
    for ok in ("CC0 1.0", "PDM 1.0", "CC BY 2.0", "CC BY 4.0", "CC BY-SA 3.0"):
        assert photos.license_allowed(ok), ok
    for bad in ("CC BY-NC 2.0", "CC BY NC 2.0", "CC BY ND 4.0", "CC BY-SA 2.0 NC", "CC BY-NC-SA 2.0", "Public domain",
                "CC BY", "", "All rights reserved"):
        assert not photos.license_allowed(bad), bad


def test_RT_IMG_01_counts_and_total_size():
    entries = _manifest()
    counts = {k: sum(1 for e in entries if e["kind"] == k) for k in photos.KINDS}
    assert counts["bedroom"] >= 20 and counts["common"] >= 8 and counts["neighborhood"] >= 12, counts
    total = sum((PHOTOS_DIR / e["file"]).stat().st_size for e in entries)
    assert total <= MAX_TOTAL_BYTES, total


def test_RT_IMG_01_an_adapted_photo_says_so_on_the_credits_page(client):
    """CC BY / BY-SA attribution states changes: the photos cropped (review round 3) or with a small
    area blurred (round 4) carry a `changes` note, and the credits page shows it."""
    changed = [e for e in _manifest() if e.get("changes")]
    assert len(changed) >= 4, "the round-3 crops and round-4 blurs are recorded"
    assert all(e["changes"].startswith(("Cropped by the Roomr team", "Edited by the Roomr team")) for e in changed)
    credits = {p["src"]: p["changes"] for p in client.get("/api/photo-credits").json()["photos"]}
    for e in _manifest():
        assert credits[photos.URL_PREFIX + e["file"]] == (e.get("changes") or "")


def test_RT_IMG_01_a_malformed_entry_is_skipped_not_a_server_error(tmp_path, monkeypatch, no_cache):
    folder = tmp_path / "photos"
    (folder / "bedroom").mkdir(parents=True)
    (folder / "bedroom" / "a.jpg").write_bytes(b"\xff\xd8 test")
    base = {"file": "bedroom/a.jpg", "kind": "bedroom", "neighborhood": None, "title": "t", "author": "a",
            "license_url": "https://creativecommons.org/", "source_url": "https://commons.wikimedia.org/x",
            "fetched_at": "2026-12-06", "sha256": "0" * 64, "reviewed": True}
    (folder / "manifest.json").write_text(json.dumps([{**base, "license": None}, {**base, "license": 4}]),
                                          encoding="utf-8")
    monkeypatch.setenv(photos.PHOTOS_DIR_ENV, str(folder))
    assert photos.for_room(1, "Back Bay") == []


def test_RT_IMG_01_every_entry_is_loaded_and_credited(client):
    """Nothing in the reviewed manifest is dropped at load, and the credits page lists each."""
    body = client.get("/api/photo-credits").json()
    assert {p["src"] for p in body["photos"]} == {photos.URL_PREFIX + e["file"] for e in _manifest()}
    for p in body["photos"]:
        assert p["id"] and p["author"] and p["license"] and p["source_url"]


# --- Serving ------------------------------------------------------------------------------------


def test_RT_IMG_01_serves_every_manifest_file(client):
    for e in _manifest():
        r = client.get(photos.URL_PREFIX + e["file"])
        assert r.status_code == 200, e["file"]
        assert r.headers["content-type"] == "image/jpeg"
        assert hashlib.sha256(r.content).hexdigest() == e["sha256"]


@pytest.mark.parametrize("path", TRAVERSAL)
def test_RT_IMG_01_nothing_outside_the_manifest_is_served(client, path):
    r = client.get(photos.URL_PREFIX + path)
    assert r.status_code == 404, (path, r.status_code)
    assert r.json()["ok"] is False


def test_RT_IMG_01_unreviewed_or_unlisted_files_are_never_served(tmp_path, monkeypatch, no_cache, dist):
    """A file on disk that the manifest doesn't list, or lists without `reviewed: true`, with a
    disallowed license or with bytes that no longer match its SHA-256, is neither served nor
    assigned."""
    from fastapi.testclient import TestClient

    from server import create_app

    folder = tmp_path / "photos"
    (folder / "bedroom").mkdir(parents=True)
    jpeg = b"\xff\xd8\xff\xe0 test image"
    for name in ("ok.jpg", "unreviewed.jpg", "noncommercial.jpg", "unlisted.jpg"):
        (folder / "bedroom" / name).write_bytes(jpeg)
    (folder / "bedroom" / "replaced.jpg").write_bytes(jpeg + b" swapped after review")
    base = {"kind": "bedroom", "neighborhood": None, "title": "t", "author": "a", "license": "CC0 1.0",
            "license_url": "https://creativecommons.org/publicdomain/zero/1.0/", "source_url": "https://example.org/x",
            "origin": "test", "fetched_at": "2026-12-06", "sha256": hashlib.sha256(jpeg).hexdigest()}
    manifest = [{**base, "file": "bedroom/ok.jpg", "reviewed": True},
                {**base, "file": "bedroom/unreviewed.jpg", "reviewed": False},
                {**base, "file": "bedroom/noncommercial.jpg", "reviewed": True, "license": "CC BY-NC 2.0"},
                {**base, "file": "bedroom/replaced.jpg", "reviewed": True}]  # its bytes no longer match
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setenv(photos.PHOTOS_DIR_ENV, str(folder))
    with TestClient(create_app(client_dist=dist)) as c:
        assert c.get("/api/photos/bedroom/ok.jpg").status_code == 200
        for name in ("unreviewed.jpg", "noncommercial.jpg", "unlisted.jpg", "replaced.jpg"):
            assert c.get(f"/api/photos/bedroom/{name}").status_code == 404, name
        assert [p["src"] for p in c.get("/api/photo-credits").json()["photos"]] == ["/api/photos/bedroom/ok.jpg"]
    assert {p.src for p in photos.for_room(1, None)} == {"/api/photos/bedroom/ok.jpg"}


def test_RT_IMG_01_a_file_deleted_after_load_is_a_404_not_an_error(tmp_path, monkeypatch, no_cache, dist):
    """The manifest is read once per process; a listed file that disappears afterwards is a 404,
    and an entry without a license link is never loaded (the credits page needs it)."""
    from fastapi.testclient import TestClient

    from server import create_app

    folder = tmp_path / "photos"
    (folder / "bedroom").mkdir(parents=True)
    jpeg = b"\xff\xd8\xff\xe0 test image"
    for name in ("gone.jpg", "nolink.jpg"):
        (folder / "bedroom" / name).write_bytes(jpeg)
    base = {"kind": "bedroom", "neighborhood": None, "title": "t", "author": "a", "license": "CC BY 2.0",
            "license_url": "https://creativecommons.org/licenses/by/2.0/", "source_url": "https://example.org/x",
            "origin": "test", "fetched_at": "2026-12-06", "sha256": hashlib.sha256(jpeg).hexdigest(), "reviewed": True}
    manifest = [{**base, "file": "bedroom/gone.jpg"}, {**base, "file": "bedroom/nolink.jpg", "license_url": ""}]
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setenv(photos.PHOTOS_DIR_ENV, str(folder))
    with TestClient(create_app(client_dist=dist)) as c:
        assert [p["src"] for p in c.get("/api/photo-credits").json()["photos"]] == ["/api/photos/bedroom/gone.jpg"]
        assert c.get("/api/photos/bedroom/nolink.jpg").status_code == 404
        assert c.get("/api/photos/bedroom/gone.jpg").status_code == 200
        (folder / "bedroom" / "gone.jpg").unlink()
        r = c.get("/api/photos/bedroom/gone.jpg")
        assert r.status_code == 404 and r.json()["ok"] is False


def test_RT_IMG_01_people_never_get_photos():
    """Cards and views of people keep initials art (R-IMG-01, root section 3): no photo field."""
    import schemas

    for model in (schemas.SubletterCardOut, schemas.SpotlightOut, schemas.UserOut, schemas.PersonaOptionOut,
                  schemas.MessageOut):
        assert not {"photos", "photo_start"} & set(model.model_fields), model.__name__
    queue_people = {f for f in schemas.QueueItemOut.model_fields if f.startswith(("subletter", "sublessor"))}
    assert queue_people and not any("photo" in f for f in queue_people)
    assert "photos" not in schemas.QueueItemOut.model_fields  # the room's photos are on its `listing`


def test_RT_IMG_01_empty_manifest_falls_back_to_room_art(tmp_path, monkeypatch, no_cache, dist):
    """If the sources failed and nothing shipped, every card keeps its RoomArt placeholder: photos
    are empty lists, the credits page is empty, and no file is served."""
    from fastapi.testclient import TestClient

    from server import create_app

    monkeypatch.setenv(photos.PHOTOS_DIR_ENV, str(tmp_path / "nothing"))
    assert photos.for_room(7, "Mission Hill") == []
    with TestClient(create_app(client_dist=dist)) as c:
        assert c.get("/api/photo-credits").json()["photos"] == []
        assert c.get(photos.URL_PREFIX + _manifest()[0]["file"]).status_code == 404  # a shipped file


# --- Assignment ---------------------------------------------------------------------------------

KEYS: list[int | str] = [*range(1, 400), "ext-0a1b2c3d4e", "ext-ffff", "ext-1234567890abcdef"]
HOODS = ["Mission Hill", "Fenway", "Back Bay", "Nowhere", None]
SCRIPT = """
import json, sys
sys.path[:0] = [{api!r}, {demo!r}]
import photos
from server import create_app
create_app()
print(json.dumps({{repr(k): [[p.src, p.kind, p.label, p.credit_id] for h in {hoods!r} for p in photos.for_room(k, h)]
                  for k in {keys!r}}}))
"""


def _assignment() -> dict[str, list]:
    return {repr(k): [[p.src, p.kind, p.label, p.credit_id] for h in HOODS for p in photos.for_room(k, h)] for k in KEYS}


@pytest.mark.parametrize("seed", ["1", "4604"])
def test_RT_IMG_01_assignment_is_stable_across_server_starts(seed, no_cache):
    """A fresh process (a new server start, with a different PYTHONHASHSEED) assigns exactly the
    same photos to the same rooms: the hash is SHA-256, never Python's `hash()`."""
    script = SCRIPT.format(api=str(API_DIR), demo=str(API_DIR.parent.parent / "demo"), hoods=HOODS, keys=KEYS)
    env = {**os.environ, "PYTHONHASHSEED": seed}
    env.pop(photos.PHOTOS_DIR_ENV, None)
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=True,
                         timeout=120)
    assert json.loads(out.stdout.strip().splitlines()[-1]) == _assignment()


def test_RT_IMG_01_assignment_rules():
    found = photos.photo_set()
    for key in KEYS:
        room = photos.for_room(key, "Back Bay")
        assert [p.kind for p in room] == ["bedroom", "common", "neighborhood"]
        assert room[0].src == found.bedroom[photos.stable_hash(key) % len(found.bedroom)].src
        assert room[1].src == found.common[photos.stable_hash(key, "common") % len(found.common)].src
        assert room[2].label == "Illustrative photo of Back Bay"
        assert room[0].label == room[1].label == "Illustrative photo · not this room"
    assert [p.kind for p in photos.for_room(3, "Nowhere")] == ["bedroom", "common"]  # no neighborhood photo
    for path in TRAVERSAL:  # straight to the lookup: a client may normalize `..` before sending
        assert photos.lookup(path) is None, path
    pool_places = ("Mission Hill", "Brighton", "Roxbury", "Jamaica Plain", "Symphony", "Coolidge Corner")
    without = next(h for h in pool_places if photos._key(h) not in found.by_neighborhood)
    assert [p.kind for p in photos.for_room(3, without)] == ["bedroom", "common"]
    assert photos.for_room(3, "Fenway")[2].src == photos.for_room(3, "Fenway/Kenmore")[2].src
    assert photos.for_room(3, "fenway/kenmore ")[2].label == "Illustrative photo of fenway/kenmore"
    spread = {photos.for_room(k, None)[0].src for k in range(1, 400)}
    assert len(spread) == len(found.bedroom), "every bedroom photo is used"


def _labels_ok(items: list[dict]) -> None:
    assert items, "a room view carries photos"
    for p in items:
        assert p["label"] and "Illustrative" in p["label"], p
        assert p["src"].startswith(photos.URL_PREFIX) and p["credit_id"]
        assert set(p) == {"src", "kind", "label", "credit_id"}


def _uid(persona: str) -> int:
    found = queries.user_by_persona(persona)
    assert found is not None, persona
    return found


@needs_pool
def test_RT_IMG_01_same_photos_for_a_room_in_every_view(client, preset):
    """The deck, Likes you, the sublessor's status card, matches (both sides), the landlord's queue
    and units, and the listing route all give one room the same photos, and every photo is labeled
    illustrative."""
    seen: dict[int, list[dict]] = {}

    def check(listing_id: int, items: list[dict]) -> None:
        _labels_ok(items)
        assert seen.setdefault(listing_id, items) == items, listing_id

    preset("AFTER_MATCH")
    leo, maya, northline = _uid("leo"), _uid("maya"), _uid("northline")
    [listing] = client.get(f"/api/sublessors/{maya}/listings").json()
    check(listing["id"], listing["photos"])
    check(listing["id"], client.get(f"/api/listings/{listing['id']}").json()["photos"])
    for user in (leo, maya):
        for m in client.get(f"/api/users/{user}/matches").json():
            check(m["listing_id"], m["photos"])
    units = client.get(f"/api/landlords/{northline}/units").json()
    for u in units:
        check(u["listing_id"], u["photos"])
    deck = client.get(f"/api/subletters/{leo}/deck").json()["cards"]
    assert deck
    for c in deck[:15]:
        check(c["listing_id"], c["photos"])
        check(c["listing_id"], client.get(f"/api/listings/{c['listing_id']}").json()["photos"])
    assert listing["id"] in {u["listing_id"] for u in units}

    # Another database (ids are only meaningful within one): Maya's room waits in Northline's queue.
    preset("F2_LANDLORD_REJECTS_LISTING")
    seen.clear()
    [mine] = client.get(f"/api/sublessors/{_uid('maya')}/listings").json()
    check(mine["id"], mine["photos"])
    queue = client.get(f"/api/landlords/{_uid('northline')}/queue").json()
    assert mine["id"] in {item["listing"]["id"] for item in queue}
    for item in queue:
        check(item["listing"]["id"], item["listing"]["photos"])
    for u in client.get(f"/api/landlords/{_uid('northline')}/units").json():
        check(u["listing_id"], u["photos"])


@needs_pool
def test_RT_IMG_01_likes_you_and_around_boston_carry_labeled_photos(client, preset):
    preset("LIVE_BACKUP")
    quinn = queries.top_bar().audience_user_id
    around = client.get(f"/api/subletters/{quinn}/around-boston").json()["entries"]
    assert around
    for e in around:
        _labels_ok(e["card"]["photos"])
        assert e["card"]["photos"] == client.get(f"/api/subletters/{quinn}/around-boston").json()["entries"][
            around.index(e)]["card"]["photos"]
    keys = [e["card"]["key"] for e in around]
    assert [[p.src for p in photos.for_room(k, e["card"]["neighborhood"])] for k, e in zip(keys, around)] == [
        [p["src"] for p in e["card"]["photos"]] for e in around]

    # Likes you: B's household likes the audience profile (a one-sided like, so it shows there).
    people = queries.contrast_people()
    liked = client.post(f"/api/listings/{people.b_listing_id}/swipes",
                        json={"sublessor_id": people.b_sublessor_id, "subletter_id": quinn, "liked": True}).json()
    assert liked["ok"] and not liked["data"].get("matched"), liked
    likes = client.get(f"/api/subletters/{quinn}/likes").json()
    assert people.b_listing_id in {c["listing_id"] for c in likes}
    for card in likes:
        _labels_ok(card["photos"])
        assert [p["src"] for p in card["photos"]] == [
            p.src for p in photos.for_room(card["listing_id"], card["neighborhood"])]


@needs_pool
def test_RT_IMG_01_no_two_deck_cards_in_a_row_open_on_the_same_photo(client, preset):
    """When a card's room photo is the one the previous card opens on, it opens on its next photo
    (`photo_start`); its photos themselves don't change."""
    from schemas import ListingDeckOut

    preset("LIVE_BACKUP")
    quinn = queries.top_bar().audience_user_id
    body = client.get(f"/api/subletters/{quinn}/deck").json()
    cards = body["cards"]
    assert len(cards) > 10
    opens = [c["photos"][c["photo_start"]]["src"] for c in cards]
    assert all(a != b for a, b in zip(opens, opens[1:]))
    assert cards[0]["photo_start"] == 0

    # Force a repeat: give the second card an id whose room photo is the first card's.
    first = photos.for_room(cards[0]["listing_id"], cards[0]["neighborhood"])[0].src
    twin = next(k for k in range(10_000, 20_000) if photos.for_room(k, None)[0].src == first)
    staged = {**body, "cards": [cards[0], {**cards[1], "listing_id": twin}, *cards[2:]]}
    deck = ListingDeckOut.model_validate(staged)
    assert deck.cards[1].photo_start == 1
    assert deck.cards[1].photos[0].src == first  # the same photos as in every other view
    assert deck.cards[0].photo_start == 0
