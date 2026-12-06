"""Illustrative room photos (web/CLAUDE.md section 3.4, rule R-IMG-01).

The photos are openly licensed files fetched once at build time (`web/scripts/fetch_photos.py`),
opened and reviewed, and committed under `web/api/static/photos/` with `manifest.json`. Nothing is
fetched at runtime. Only manifest entries marked `reviewed: true` are used or served.

Assignment is deterministic, so a room looks the same in every window and after every restart:
- room photo: `bedroom[stable_hash(key) % n]`;
- common-space photo: `common[stable_hash(key, "common") % m]`;
- neighborhood photo: the one whose neighborhood matches the listing's (filled) neighborhood.
`stable_hash` is SHA-256, never Python's `hash()`, which changes between runs. The key is the
listing id for a Roomr listing and the opaque `ext-...` key for an Around Boston room.

Every photo carries an always-visible label, "Illustrative photo · not this room" (or
"Illustrative photo of {neighborhood}"), which is also its alt text: a photo is never claimed to be
the listing. People never get photos (cards for people keep initials art).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PHOTOS_DIR_ENV = "ROOMR_PHOTOS_DIR"  # tests point this at a temporary folder
DEFAULT_PHOTOS_DIR = Path(__file__).resolve().parent / "static" / "photos"
URL_PREFIX = "/api/photos/"
KINDS = ("bedroom", "common", "neighborhood")
# Exactly these license names (the fetcher's canonical spelling); never NC, ND or unknown (R-IMG-01).
ALLOWED_LICENSE = re.compile(r"(CC0 1\.0|PDM 1\.0|CC BY(-SA)? \d\.\d)")
ROOM_LABEL = "Illustrative photo · not this room"
NEIGHBORHOOD_LABEL = "Illustrative photo of {neighborhood}"
# A listing's neighborhood name that the photo set knows under another name.
NEIGHBORHOOD_ALIASES = {"fenway": "fenway/kenmore", "kenmore": "fenway/kenmore"}


@dataclass(frozen=True)
class Photo:
    """One reviewed manifest entry."""

    file: str  # "<kind>/<sha256 prefix>.jpg", relative to the photos folder (no title text)
    kind: str
    neighborhood: str | None
    title: str
    author: str
    license: str
    license_url: str
    source_url: str
    origin: str
    fetched_at: str
    sha256: str
    changes: str = ""  # an adaptation, stated on the credits page ("Cropped by the Roomr team: ...")

    @property
    def credit_id(self) -> str:
        """A stable id for the Photo credits page ("bedroom-0745edc27c5f68ce")."""
        return self.file.rsplit(".", 1)[0].replace("/", "-")

    @property
    def src(self) -> str:
        return URL_PREFIX + self.file


@dataclass(frozen=True)
class PhotoSet:
    folder: Path
    bedroom: tuple[Photo, ...]
    common: tuple[Photo, ...]
    by_neighborhood: dict[str, Photo]
    by_file: dict[str, Photo]

    @property
    def all(self) -> tuple[Photo, ...]:
        return tuple(self.by_file.values())


def photos_dir() -> Path:
    override = os.environ.get(PHOTOS_DIR_ENV)
    return Path(override).resolve() if override else DEFAULT_PHOTOS_DIR


def _key(neighborhood: str) -> str:
    name = " ".join(neighborhood.split()).casefold()
    return NEIGHBORHOOD_ALIASES.get(name, name)


def license_allowed(name: str) -> bool:
    return ALLOWED_LICENSE.fullmatch(name) is not None


@lru_cache(maxsize=4)
def _load(folder: Path) -> PhotoSet:
    manifest = folder / "manifest.json"
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        entries = []  # no photos: every card keeps its RoomArt placeholder (section 3.4)
    by_file: dict[str, Photo] = {}
    for e in entries if isinstance(entries, list) else []:
        try:
            photo = Photo(file=e["file"], kind=e["kind"], neighborhood=e.get("neighborhood"), title=e["title"],
                          author=e["author"], license=e["license"], license_url=e["license_url"],
                          source_url=e["source_url"], origin=e.get("origin", ""), fetched_at=e["fetched_at"],
                          sha256=e["sha256"], changes=e.get("changes") or "")
        except (KeyError, TypeError):
            continue
        texts = (photo.file, photo.kind, photo.title, photo.author, photo.license, photo.license_url,
                 photo.source_url, photo.origin, photo.fetched_at, photo.sha256, photo.changes)
        if not all(isinstance(t, str) for t in texts) or not isinstance(photo.neighborhood, (str, type(None))):
            continue  # a malformed entry is skipped, never a server error
        # Only reviewed photos with an allowed license and a credit ship (R-IMG-01).
        if (e.get("reviewed") is not True or photo.kind not in KINDS or not license_allowed(photo.license)
                or not photo.author or not photo.source_url or not photo.license_url
                or not photo.file.endswith(".jpg")
                or photo.file.count("/") != 1 or photo.file.split("/")[0] != photo.kind
                or not (folder / photo.file).is_file() or _sha256(folder / photo.file) != photo.sha256):
            continue  # a file changed before the server read the manifest is never served
        by_file[photo.file] = photo
    ordered = sorted(by_file.values(), key=lambda p: p.file)
    by_neighborhood: dict[str, Photo] = {}
    for p in ordered:
        if p.kind == "neighborhood" and p.neighborhood:
            by_neighborhood.setdefault(_key(p.neighborhood), p)
    return PhotoSet(folder=folder, bedroom=tuple(p for p in ordered if p.kind == "bedroom"),
                    common=tuple(p for p in ordered if p.kind == "common"),
                    by_neighborhood=by_neighborhood, by_file={p.file: p for p in ordered})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def photo_set() -> PhotoSet:
    """The reviewed photos, read once per process (per folder)."""
    return _load(photos_dir())


def stable_hash(*parts: object) -> int:
    """SHA-256 of the parts, as an integer: the same on every run and machine."""
    text = "\x1f".join(str(p) for p in parts)
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


@dataclass(frozen=True)
class Assigned:
    """A photo as a card shows it: where to load it, what it is, its label (also the alt text),
    and the id of its entry on the Photo credits page."""

    src: str
    kind: str
    label: str
    credit_id: str


def for_room(key: int | str, neighborhood: str | None) -> list[Assigned]:
    """The photos for one room, ordered room, common, neighborhood (any may be missing)."""
    found = photo_set()
    out: list[Assigned] = []
    if found.bedroom:
        p = found.bedroom[stable_hash(key) % len(found.bedroom)]
        out.append(Assigned(p.src, "bedroom", ROOM_LABEL, p.credit_id))
    if found.common:
        p = found.common[stable_hash(key, "common") % len(found.common)]
        out.append(Assigned(p.src, "common", ROOM_LABEL, p.credit_id))
    if neighborhood:
        p = found.by_neighborhood.get(_key(neighborhood))
        if p is not None:
            out.append(Assigned(p.src, "neighborhood",
                                NEIGHBORHOOD_LABEL.format(neighborhood=" ".join(neighborhood.split())), p.credit_id))
    return out


def lookup(path: str) -> Path | None:
    """The file to serve for `/api/photos/<path>`, or None. Only manifest entries are served: the
    request path is a dictionary key, never joined onto the folder, so `..` and absolute paths
    can't reach anything else. A file deleted after the manifest was read is a 404, not an error."""
    found = photo_set()
    photo = found.by_file.get(path)
    if photo is None:
        return None
    file = found.folder / photo.file
    return file if file.is_file() else None
