"""Illustrative photos (web/CLAUDE.md section 3.4, R-IMG-01): the reviewed files and their credits.

Only files listed in the reviewed manifest are served; every other path is a 404, path traversal
included. Nothing is fetched at runtime: the files were fetched once at build time and committed.
Room views carry their photos (`photos` on listing, card, match, unit and Around Boston views);
these two routes serve the files and the Photo credits page."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

import photos
from schemas import PhotoCreditOut, PhotoCreditsOut

router = APIRouter(prefix="/api", tags=["photos"])

CREDITS_NOTE = ("Every photo is illustrative: it is never the listed room or its building. All are openly "
                "licensed (CC0, Public Domain Mark, CC BY or CC BY-SA), were fetched once from Wikimedia Commons "
                "and Openverse, reviewed by hand (no people, no readable numbers, signs or logos), and are "
                "served offline. People never get photos.")


@router.get("/photo-credits", response_model=PhotoCreditsOut)
def photo_credits() -> PhotoCreditsOut:
    """The Photo credits page: author, license and source page of every photo a card can show
    (CC BY and BY-SA attribution)."""
    return PhotoCreditsOut(note=CREDITS_NOTE, photos=[
        PhotoCreditOut(id=p.credit_id, src=p.src, kind=p.kind, neighborhood=p.neighborhood, title=p.title,
                       author=p.author, license=p.license, license_url=p.license_url, source_url=p.source_url,
                       origin=p.origin, fetched_at=p.fetched_at, changes=p.changes)
        for p in photos.photo_set().all])


@router.get("/photos/{path:path}", include_in_schema=False, response_model=None)
def photo_file(path: str) -> FileResponse:
    """One reviewed photo. The path must name a manifest entry exactly ("bedroom/0745edc27c5f68ce.jpg")."""
    found = photos.lookup(path)
    if found is None:
        raise HTTPException(status_code=404, detail="No such photo")
    return FileResponse(found, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})
