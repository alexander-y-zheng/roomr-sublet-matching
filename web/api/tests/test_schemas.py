"""S1 (web/CLAUDE.md section 4.1): the Pydantic models mirror the core dataclasses, and the
generated TypeScript types are current."""

import dataclasses
import json
from pathlib import Path

from schemas import MIRRORS

CLIENT = Path(__file__).resolve().parents[2] / "client"
TYPES = CLIENT / "src" / "api" / "types.gen.ts"


def test_S1_every_response_model_carries_its_dataclass_fields():
    for model, source in MIRRORS:
        missing = {f.name for f in dataclasses.fields(source)} - set(model.model_fields)
        assert not missing, f"{model.__name__} lacks {missing} from {source.__name__}"


def test_S1_no_response_model_names_a_private_field():
    """R-PRIV-01 / R-DATA-01: cards about people carry no email, budget or work area, and nothing
    carries a scraped identifier or coordinates."""
    from schemas import ListingCardOut, QueueItemOut, SubletterCardOut, SpotlightOut

    for model in (SubletterCardOut, QueueItemOut, SpotlightOut):
        assert not {"email", "budget", "work_area", "commute_label"} & set(model.model_fields), model.__name__
    for model, _ in MIRRORS:
        assert not {"address_street", "url", "title", "craigslist_post_id", "lat", "lon", "zip"} & set(
            model.model_fields), model.__name__
    assert "address" not in ListingCardOut.model_fields


def test_S1_generated_types_are_current():
    """`npm run gen:types` was run after the last API change: the file carries the hash of the
    current OpenAPI schema (so a changed field is caught too), and every path and schema is in it."""
    import hashlib

    from server import create_app

    text = TYPES.read_text(encoding="utf-8")
    schema = create_app().openapi()
    digest = hashlib.sha256(json.dumps(schema).encode("ascii")).hexdigest()
    assert f"// openapi-sha256: {digest}" in text, "run `npm run gen:types` in web/client"
    for path in schema["paths"]:
        assert json.dumps(path) in text or f'"{path}"' in text, path
    for name in schema["components"]["schemas"]:
        assert f"{name}:" in text, name
