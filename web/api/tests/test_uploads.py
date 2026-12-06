"""S2 (web/CLAUDE.md 3.1): ownership-document uploads. A PDF, PNG, JPEG or SVG of at most 5 MB, typed
by its bytes; stored under the uploads folder as `<uuid>.<ext>`; never served back over HTTP; kept
only when the service recorded a document; and emptied by a scenario load."""

from pathlib import Path

import pytest

from conftest import needs_pool
from core import config, queries, services
from uploads import display_name, sniff

SAMPLES = Path(__file__).resolve().parents[2] / "client" / "public" / "samples"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n%sample\n"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def test_RT_OWN_upload_sniffs_the_type_from_the_bytes():
    assert sniff(PDF) == "application/pdf"
    assert sniff(PNG) == "image/png"
    assert sniff(JPEG) == "image/jpeg"
    for name in ("deed_SAMPLE.svg", "management_agreement_SAMPLE.svg", "lease_SAMPLE.svg"):
        assert sniff((SAMPLES / name).read_bytes()[:2048]) == "image/svg+xml", name
    assert sniff(b'<?xml version="1.0"?>\n<svg xmlns="x"></svg>') == "image/svg+xml"
    assert sniff(b"<html><script>alert(1)</script></html>") == "application/octet-stream"
    assert sniff(b"MZ\x90\x00") == "application/octet-stream"
    assert display_name("C:\\fakepath\\deed.pdf") == "deed.pdf"
    assert display_name("../../etc/passwd") == "passwd"
    assert display_name("") is None
    assert display_name("../../") is None and display_name("..") is None and display_name(".") is None


def test_RT_OWN_samples_are_watermarked_and_fictional():
    for name in ("deed_SAMPLE.svg", "management_agreement_SAMPLE.svg", "lease_SAMPLE.svg"):
        text = (SAMPLES / name).read_text(encoding="utf-8")
        assert "SYNTHETIC SAMPLE" in text and "NOT A LEGAL DOCUMENT" in text, name
        assert "<script" not in text.lower() and "href" not in text.lower(), name
    assert "RP-02130-031" in (SAMPLES / "deed_SAMPLE.svg").read_text(encoding="utf-8")
    assert "Elmwood Court Holdings LLC" in (SAMPLES / "management_agreement_SAMPLE.svg").read_text(encoding="utf-8")


def _post(api, user_id: int, content: bytes, name: str, **fields):
    form = {"kind": "management_agreement", "owner_name": "Elmwood Court Holdings LLC", "parcel_id": "RP-02130-031",
            **fields}
    return api.post(f"/api/landlords/{user_id}/ownership", data=form,
                    files={"file": (name, content, "application/pdf")})


def _uploads() -> list[Path]:
    folder = services.uploads_dir()
    return sorted(folder.iterdir()) if folder.is_dir() else []


@needs_pool
@pytest.mark.parametrize("content,ext", [(PDF, "pdf"), (PNG, "png"), (JPEG, "jpg")])
def test_RT_OWN_upload_types_are_accepted_and_stored_never_served(content, ext, client, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    beacon = queries.user_by_persona("beacon_row")
    r = _post(client, beacon, content, f"agreement.{ext}")
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    [stored] = _uploads()
    assert services.is_upload_name(stored.name) and stored.suffix == f".{ext}" and stored.read_bytes() == content
    assert queries.landlord_account(beacon).document.file_name == f"agreement.{ext}"
    # Never served back: not under /api, not as a client file, not by its folder path.
    for url in (f"/api/uploads/{stored.name}", f"/uploads/{stored.name}", f"/web/api/uploads/{stored.name}",
                f"/{stored.name}", f"/api/landlords/{beacon}/ownership/{stored.name}"):
        response = client.get(url)
        assert response.status_code == 404, url
        assert response.content != content
    assert client.get(f"/api/landlords/{beacon}/ownership").status_code == 404  # POST only


@needs_pool
def test_RT_OWN_upload_limits_and_refusals_keep_no_file(client, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    beacon = queries.user_by_persona("beacon_row")
    too_big = PDF + b"0" * config.OWNERSHIP_MAX_BYTES
    r = _post(client, beacon, too_big, "huge.pdf").json()
    assert r["ok"] is False and r["message"] == "That file is larger than 5 MB."
    assert r["next_step"] == "Upload a PDF or image (max 5 MB)."
    r = _post(client, beacon, b"<html><body>hi</body></html>", "deed.pdf").json()
    assert r["ok"] is False and r["next_step"] == "Upload a PDF or image (max 5 MB)."
    # A good file with a blank owner name is refused by the service: the stored copy is removed.
    r = _post(client, beacon, PDF, "deed.pdf", owner_name=" ").json()
    assert r["ok"] is False and r["next_step"]
    assert _uploads() == [] and queries.landlord_account(beacon).document is None
    # No file at all: the check's own failure, recorded.
    r = client.post(f"/api/landlords/{beacon}/ownership",
                    data={"kind": "deed", "owner_name": "Beacon Row Realty", "parcel_id": "RP-02130-031"}).json()
    assert r["ok"] is False and r["message"] == "Attach your deed or a management agreement."
    assert queries.landlord_account(beacon).document.status == "fail"
    # A malformed form (a missing field) is a 422 of the refusal shape.
    bad = client.post(f"/api/landlords/{beacon}/ownership", data={"kind": "deed"})
    assert bad.status_code == 422 and bad.json()["ok"] is False


@needs_pool
def test_RT_OWN_scenario_load_empties_the_uploads(client, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    beacon = queries.user_by_persona("beacon_row")
    assert _post(client, beacon, PDF, "agreement.pdf").json()["ok"] is True
    assert len(_uploads()) == 1
    r = client.post("/api/admin/scenario", json={"name": "F12_LANDLORD_OWNERSHIP"}).json()
    assert r["ok"] is True, r
    assert _uploads() == []
