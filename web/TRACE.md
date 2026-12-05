# web/TRACE.md: Roomr React refactor trace (spec sheet Part D)

Same format as the root `CLAUDE.md` section 20, one entry per section of `web/CLAUDE.md`
section 11. Each entry is written by the unattended session that built the section. The
**Steering** and **Verification** lines are for the team: the agent never fills them in.

---

### 2026-12-04 19:30 · S0: Bootstrap
- Prompt (summary): unattended run of section S0 (Bootstrap), resume mode (the previous session
  stopped before committing anything). Follow `web/CLAUDE.md` section 10 for S0 only.
- Plan:
  - Commit the spec files carried in the working tree (`web/CLAUDE.md`, `web/PROGRESS.md` with
    S0 `IN_PROGRESS`, `web/scripts/run-refactor.ps1`, the root `CLAUDE.md` pointer note, the
    `.gitignore` additions) as the branch's first commit.
  - API: `web/api/requirements.txt` (fastapi, uvicorn, python-multipart, httpx, pinned) installed
    into `demo/.venv`; `server.py` (`create_app`, `GET /api/health` = `queries.top_bar()`, the
    built client at `/` with SPA fallback); `schemas.py` (`TopBarOut` mirrors `queries.TopBar`);
    `run.py` (puts `demo/` on `sys.path`, `services.ensure_database()`, preloads the models and
    CF counts, uvicorn on 127.0.0.1, one worker); `pytest.ini` + `tests/` with an isolated
    database per test.
  - Client: Vite + React 18 + TypeScript strict, eslint (zero warnings), vitest + Testing
    Library, Playwright with a `webServer` that builds the client and starts the API; tokens
    (section 5.1) and the bundled fonts; `App` renders the top bar from `/api/health`;
    `gen:types` from the OpenAPI schema.
  - Tests: API (health on a fresh and a loaded database, the GET write guard for health, client
    serving and path traversal, unknown API route, missing build); vitest (top bar states, role
    parsing, clock format); e2e (admin top bar shows `LIVE`, 640 px windows, the window picker).
- What was built or changed (files):
  - `web/api/`: `run.py`, `server.py`, `schemas.py`, `requirements.txt`, `pytest.ini`,
    `tests/conftest.py`, `tests/test_health.py`.
  - `web/client/`: `package.json` (+ lock), `tsconfig.json`, `vite.config.ts`, `eslint.config.js`,
    `playwright.config.ts`, `index.html`, `scripts/` (`paths.mjs`, `gen-types.mjs`,
    `e2e-server.mjs`), `src/` (`main.tsx`, `App.tsx`, `App.css`, `role.ts`, `format.ts`,
    `api/client.ts`, `api/types.gen.ts`, `design/tokens.css`, `design/TopBar.tsx`,
    `design/TopBar.css`), `tests/` (`setup.ts`, `App.test.tsx`, `role.test.ts`),
    `e2e/s0-bootstrap.spec.ts`.
  - `web/TRACE.md` (this file), `web/PROGRESS.md`, `web/CLAUDE.md` section 14 (decisions).
- Rule or threshold changes: none.
- Tests run and results (layer: passed/failed counts), final run after the last code change:
  - Python core + Streamlit (`demo/tests`): 591 passed, 3 xfailed (the accepted coverage cells),
    0 failed (run in two parts: everything but views/checklist 489 + 3 xfailed; views + checklist 102).
  - API (`web/api/tests`): 10 passed.
  - Client static: `tsc --noEmit` clean; eslint 0 warnings.
  - Client unit (vitest): 9 passed.
  - End to end (Playwright): 3 passed (admin top bar shows `LIVE`; the three role windows at
    640 px; the window picker). Screenshots in `web/client/test-results/screens/S0/`.
- Review rounds:
  - Round 1 (code + visual reviewer): 1 blocker / 0 major / 13 minor. Fixed: FastAPI's `/docs` and
    `/redoc` pages load CDN scripts and fonts (blocker; now off, with a test); quick minors: raw
    docstring in `run.py`, telemetry export off, a missing file under `dist/` is a 404 instead of
    `index.html` (test), starlette and pydantic pinned, darker `--link` token, role pill at 1rem
    and outlined, sticky top bar, bordered picker links, tests find the scenario by label.
    Rejected: none. (The session that ran round 1 ended before logging it; its counts and fixes
    come from that session's log and commit 02693c6.)
  - Round 2 (fresh code + visual reviewer): 0 blocker / 0 major / 9 minor (5 code, 4 visual):
    clean, so the loop ended. Fixed anyway (quick): the top bar's error text now depends on the
    HTTP status (vitest for a 500); odd paths (backslash, drive colon, UNC, `..`) are refused
    before resolving (API test); opentelemetry-api, pydantic_core, anyio, h11 and click pinned;
    top-bar facts at 1rem; this round log. Deferred to S1/S4 (PR body): health doesn't report an
    out-of-date database file (`ensure_database` refusal) to the client; the 640 px top bar will
    wrap to a third row with long scenario keys once S4 adds Acting as and the bell; terracotta is
    large-text only and the sky focus ring on surface-2 is at 3.0:1; picker buttons are
    driver-sized, not stage-sized.
- What broke and how it was fixed:
  - `jsdom@31` needs Node >= 22.22.2; this machine has Node 22.14.0. Pinned `jsdom@29.1.1`
    (Node ^22.13).
  - FastAPI refused `FileResponse | HTMLResponse` as a return annotation: the client route sets
    `response_model=None`.
  - A long shell heredoc failed to parse; the files were written with the editor instead.
- Open questions for the team:
  - Node 22.14 is below what the newest jsdom wants. Nothing needs it now; upgrading Node to
    22.22+ (or 24 LTS) before demo day would let the client use current versions.
- Steering (team writes this):
- Verification (team writes this):
