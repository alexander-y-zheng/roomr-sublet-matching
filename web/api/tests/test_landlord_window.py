"""S7 (web/CLAUDE.md 3.1 and 11): an ownership document uploaded the way the landlord window uploads
it (multipart, the watermarked sample from Fill demo values) is never retrievable over HTTP. No GET
route returns its bytes or names its stored file, and no path to it (the uploads folder by any
spelling, the static client, the SPA fallback, the photo route with traversal) serves it. The
landlord's own account shows only the name the file was uploaded with."""

from pathlib import Path

from conftest import needs_pool
from core import queries, services
from test_guard import _get_paths, _url

SAMPLES = Path(__file__).resolve().parents[2] / "client" / "public" / "samples"


def _f12_ids() -> dict[str, object]:
    hana = queries.user_by_persona("hana")
    return {"window": "landlord", "user_id": queries.user_by_persona("leo"), "listing_id": queries.listings_of(hana)[0].id,
            "match_id": None, "sublessor": hana, "landlord": queries.user_by_persona("beacon_row")}


@needs_pool
def test_S7_uploaded_document_is_never_retrievable_over_http(client, preset):
    preset("F12_LANDLORD_OWNERSHIP")
    beacon = queries.user_by_persona("beacon_row")
    content = (SAMPLES / "management_agreement_SAMPLE.svg").read_bytes()
    r = client.post(f"/api/landlords/{beacon}/ownership",
                    data={"kind": "management_agreement", "owner_name": "Elmwood Court Holdings LLC",
                          "parcel_id": "RP-02130-031"},
                    files={"file": ("management_agreement_SAMPLE.svg", content, "image/svg+xml")})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    [stored] = sorted(services.uploads_dir().iterdir())
    assert stored.read_bytes() == content and stored.name != "management_agreement_SAMPLE.svg"
    head = content[:200]  # the file's own bytes (its owner name also appears in the account, by design)

    # Every GET route the windows read, with this preset's ids (the landlord's own account included).
    ids = _f12_ids()
    seen = 0
    for path in _get_paths():
        url = _url(path, ids)
        if url is None:
            continue
        response = client.get(url)
        assert response.status_code == 200, (url, response.text)  # a 404 would pass the scan trivially
        seen += 1
        assert stored.name not in response.text, url
        assert stored.stem not in response.text, url
        assert head not in response.content, url
    assert seen >= 20
    account = client.get(f"/api/landlords/{beacon}/account").json()
    assert account["document"]["file_name"] == "management_agreement_SAMPLE.svg"
    assert "stored_path" not in account["document"]

    # No path serves the stored file: not the uploads folder, the client, the SPA fallback or traversal.
    for url in (f"/api/uploads/{stored.name}", f"/uploads/{stored.name}", f"/web/api/uploads/{stored.name}",
                f"/api/{stored.name}", f"/{stored.name}", f"/?role=landlord&file={stored.name}",
                f"/api/photos/../uploads/{stored.name}", f"/api/photos/..%2Fuploads%2F{stored.name}",
                f"/api/photos/%2e%2e/%2e%2e/uploads/{stored.name}", f"/assets/../../api/uploads/{stored.name}",
                f"/samples/../../api/uploads/{stored.name}"):
        response = client.get(url)
        assert head not in response.content, url
        assert response.headers.get("content-type", "").split(";")[0] != "image/svg+xml", url
