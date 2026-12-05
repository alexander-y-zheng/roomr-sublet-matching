"""FastAPI app for the Roomr React client (web/CLAUDE.md section 4.1).

Routes only read through `core/queries.py` and write through `core/services.py` (root CLAUDE.md
section 19). The server also serves the built client (`web/client/dist/`) at `/`, with an SPA
fallback so `/?role=...` and any client path load `index.html`.

`demo/` must be on `sys.path` (the core imports as top-level `core`, `seed`, `ml`): `run.py` does
that for the server, and `web/api/pytest.ini` does it for the tests.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from core import db, matching, queries, services
from schemas import TopBarOut

log = logging.getLogger("roomr.api")

API_DIR = Path(__file__).resolve().parent
CLIENT_DIST = API_DIR.parent / "client" / "dist"

NO_CLIENT_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Roomr</title></head>
<body style="font-family: system-ui, sans-serif; background: #FBF6EF; color: #2B2320; padding: 2rem">
<h1>Roomr</h1><p>The client isn't built yet. From <code>web/client</code>, run
<code>npm run build</code>, then reload this page.</p></body></html>"""


def startup() -> None:
    """Create the database if it is missing, then load the models and the CF counts once, so the
    first window doesn't pay for them (section 4.1). If the models fail to load, the server still
    starts and ranking falls back to the rule score (R-ML-01)."""
    result = services.ensure_database()
    if not result.ok:
        log.warning("%s %s", result.message, result.next_step or "")
    try:
        models = matching.get_models()
        with db.session_scope() as s:
            matching.get_cf_state(s, models)
        if models.problem:
            log.warning("Models: %s", models.problem)
    except Exception:  # noqa: BLE001 - a failed preload must not stop the server (R-ML-01)
        log.exception("Model preload failed; ranking falls back to the rule score.")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    startup()
    yield


def create_app(client_dist: Path = CLIENT_DIST) -> FastAPI:
    # No /docs or /redoc: FastAPI's pages load scripts and fonts from CDNs, and the demo runs
    # offline (root section 3). /openapi.json stays for `npm run gen:types`. Telemetry is off so
    # no environment variable can make the server export anything (no network calls at runtime).
    app = FastAPI(title="Roomr demo API", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None,
                  telemetry={"auto_configure": False, "tracing": False, "metrics": False, "logs": False})

    @app.get("/api/health", response_model=TopBarOut, tags=["session"])
    def health() -> TopBarOut:
        """The top bar every window shows (section 6.1): scenario, demo clock, ranking mode."""
        return TopBarOut.from_core(queries.top_bar())

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_not_found(rest: str) -> None:
        raise HTTPException(status_code=404, detail=f"No API route /api/{rest}")

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def client(path: str) -> FileResponse | HTMLResponse:
        """The built client: a file in `dist/` if it exists there, otherwise `index.html` (SPA
        fallback). A path that resolves outside `dist/` is never served. A missing file (a path
        with an extension, such as an old build's `assets/index-<hash>.js`) is a 404, not the
        page, so a stale window fails clearly instead of parsing HTML as a script."""
        root = client_dist.resolve()
        index = root / "index.html"
        if not index.is_file():
            return HTMLResponse(NO_CLIENT_PAGE, status_code=503)
        if path:
            # Reject odd paths before resolving: a backslash, drive colon or `..` never names a
            # built file, and resolving a UNC path on Windows could start a network lookup.
            if "\\" in path or ":" in path or ".." in path.split("/") or path.startswith("/"):
                raise HTTPException(status_code=404, detail="File not found")
            candidate = (root / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
            if "." in path.rsplit("/", 1)[-1]:
                raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
