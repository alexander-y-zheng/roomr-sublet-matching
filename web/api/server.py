"""FastAPI app for the Roomr React client (web/CLAUDE.md section 4.1).

Routes only read through `core/queries.py` (and the pure deck reads in `core/matching.py`, as the
Streamlit views do) and write through `core/services.py`, one service per POST (root CLAUDE.md
section 19). Every POST answers `{ok, message, next_step, data}` with HTTP 200, a refusal
included (R-UX-01); 4xx is only for a malformed request or an id that names nothing; a Python
exception becomes a 500 with the same shape and a plain message, never a bare error.

The server also serves the built client (`web/client/dist/`) at `/`, with an SPA fallback so
`/?role=...` and any client path load `index.html`.

`demo/` must be on `sys.path` (the core imports as top-level `core`, `seed`, `ml`): `run.py` does
that for the server, and `web/api/pytest.ini` does it for the tests.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from core import aggregation, db, matching, services
from live import HEARTBEAT_SECONDS, Broadcaster
from live import router as live_router
from routes import admin, landlord, market, matches, photos, session, sublessor, subletter
from routes.common import ApiNotFound
from schemas import ErrorOut, ResultOut

log = logging.getLogger("roomr.api")

API_DIR = Path(__file__).resolve().parent
CLIENT_DIST = API_DIR.parent / "client" / "dist"

NO_CLIENT_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Roomr</title></head>
<body style="font-family: system-ui, sans-serif; background: #FBF6EF; color: #2B2320; padding: 2rem">
<h1>Roomr</h1><p>The client isn't built yet. From <code>web/client</code>, run
<code>npm run build</code>, then reload this page.</p></body></html>"""

SERVER_ERROR = ("Something went wrong on our side.", "Try again, or reload the window.")
MALFORMED = ("The request was malformed.", "Reload the window and try again.")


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
    try:
        aggregation.all_entries()  # Around Boston's rooms and price checks: about 1 s, once per process
    except Exception:  # noqa: BLE001 - without the snapshot or pool, the market routes answer 404
        log.warning("Around Boston is unavailable: the frozen snapshot or the generated pool is missing.")


class RefuseWritesWhileLoading:
    """While a scenario load rebuilds the database, every other POST is refused (HTTP 200, the
    refusal shape) instead of writing into a half-built database whose ids the load reuses. Pure
    ASGI, so the live stream is never wrapped."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if (scope["type"] == "http" and scope["method"] == "POST" and scope["path"].startswith("/api/")
                and scope["path"] != "/api/admin/scenario" and services.scenario_loading()):
            message, next_step = services.SCENARIO_LOADING
            response = JSONResponse(ResultOut(ok=False, message=message, next_step=next_step).model_dump(mode="json"))
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _error(status: int, message: str, next_step: str = "", detail: object = None) -> JSONResponse:
    return JSONResponse(ErrorOut(message=message, next_step=next_step, detail=detail).model_dump(mode="json"),
                        status_code=status)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiNotFound)
    async def not_found(_request: Request, exc: ApiNotFound) -> JSONResponse:
        return _error(404, exc.message, exc.next_step)

    @app.exception_handler(RequestValidationError)
    async def malformed(_request: Request, exc: RequestValidationError) -> JSONResponse:
        detail = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", "")} for e in exc.errors()]
        return _error(422, *MALFORMED, detail=detail)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "That request can't be answered."
        return _error(exc.status_code, message, "Check the address, or reload the window.")

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception) -> JSONResponse:
        log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _error(500, *SERVER_ERROR)


def create_app(client_dist: Path = CLIENT_DIST, *, heartbeat_seconds: float = HEARTBEAT_SECONDS) -> FastAPI:
    broadcaster = Broadcaster()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        startup()
        yield
        await broadcaster.stop()

    # No /docs or /redoc: FastAPI's pages load scripts and fonts from CDNs, and the demo runs
    # offline (root section 3). /openapi.json stays for `npm run gen:types`. Telemetry is off so
    # no environment variable can make the server export anything (no network calls at runtime).
    app = FastAPI(title="Roomr demo API", version="0.2.0", lifespan=lifespan, docs_url=None, redoc_url=None,
                  telemetry={"auto_configure": False, "tracing": False, "metrics": False, "logs": False})
    app.state.broadcaster = broadcaster
    app.state.heartbeat_seconds = heartbeat_seconds
    app.add_middleware(RefuseWritesWhileLoading)
    add_error_handlers(app)
    for router in (session.router, live_router, subletter.router, sublessor.router, matches.router,
                   landlord.router, admin.router, market.router, photos.router):
        app.include_router(router)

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
