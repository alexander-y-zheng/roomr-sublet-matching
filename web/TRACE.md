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

### 2026-12-06 00:00 · S1: API layer and live sync
- Prompt (summary): unattended run of section S1 (API layer and live sync), start mode. Follow
  `web/CLAUDE.md` section 10 for S1 only; decide without asking and log decisions in section 14.
- Plan:
  - Routes for every query and service the four Streamlit windows call (found by listing every
    `queries.*`, `matching.*` and `services.*` call in `demo/views/` and `demo/app.py`), one module
    per area in `web/api/routes/`: session (health, form options, demo values, Acting as, the
    persona, notifications, matches, sign-up, school check, top pick), subletter, sublessor,
    matches (chat and deal steps), landlord, admin. Each POST calls exactly one service.
  - `schemas.py`: Pydantic models that mirror the core dataclasses (read by attribute, computed
    properties included), request bodies, `MIRRORS` for a mirror test; regenerate `types.gen.ts`.
  - `live.py`: `GET /api/stream` (SSE) fed by one 400 ms poller of `queries.change_signature()`,
    with the new events' kinds and notify lists (`queries.events_after`) and a 15 s heartbeat.
  - `server.py`: routers, global error handlers (404/405/422/500 in the refusal shape), startup
    model preload with the rules fallback; health reports an out-of-date database (S0 deferral).
  - Tests: a route table with a happy and a refusal case for every route plus a meta-test; SSE
    against a real uvicorn server; GET write guard with real ids; static route checks; every preset
    loaded twice through the API; error handlers and model fallback; schema mirrors.
- What was built or changed (files):
  - `web/api/`: `server.py`, `schemas.py`, `live.py` (new), `run.py` (graceful shutdown for open
    streams), `routes/` (new: `common`, `session`, `subletter`, `sublessor`, `matches`, `landlord`,
    `admin`), `tests/` (`conftest.py` preset copies and write guard; new `test_routes.py`,
    `test_stream.py`, `test_guard.py`, `test_errors.py`, `test_scenarios.py`, `test_schemas.py`;
    `test_health.py` follows the new health shape).
  - `web/client/`: `src/api/client.ts` (Health/ApiResult types, `postJson`, server messages on
    errors), `src/api/live.ts` and `src/api/useLiveSync.ts` (new: one shared stream per browser,
    refetch on change), `src/App.tsx`, `src/design/TopBar.tsx` (database problem with its next step),
    `src/api/types.gen.ts` (regenerated, with the schema hash), `scripts/gen-types.mjs`,
    `tests/api.test.ts`, `tests/live.test.ts`, `tests/App.test.tsx`, `e2e/helpers.ts`
    (`loadPreset`), `e2e/s1-api.spec.ts`.
  - `demo/core/queries.py` (`EventBrief`, `events_after`), `demo/core/services.py` (one load at a
    time, `scenario_loading`, sign up once), `demo/tests/test_flow.py`, `demo/tests/test_seed.py`.
  - `CLAUDE.md` section 22, `web/CLAUDE.md` section 14, `web/PROGRESS.md`, this entry.
- Rule or threshold changes: no rule IDs change. Two service refusals are new (one scenario load at
  a time; a cast persona signs up once), noted in root section 22. Live poll 400 ms, heartbeat 15 s,
  EventSource retry 1 s, stream re-take 2 s.
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/tests`): 593 passed, 3 xfailed (the accepted coverage cells),
    0 failed (run in two parts: everything but views/checklist 491 + 3 xfailed; views + checklist 102).
  - API (`web/api/tests`): 187 passed, 1 skipped (the stream's happy case in the route table,
    covered by `test_stream.py` against a real server), 0 failed.
  - Client static: `tsc --noEmit` clean; eslint 0 warnings.
  - Client unit (vitest): 18 passed.
  - End to end (Playwright): 6 passed (S0's 3; S1: a preset loaded through the API, the browser
    receives the stream, six windows in one browser share one stream and follow a load within 2 s).
- Review rounds:
  - Round 1 (fresh reviewer): 0 blocker / 2 major / 7 minor. Fixed: setup events of a scenario load
    reached listeners as ordinary changes (major; a load is now one reset with no events, tracker unit
    test + stream test); two concurrent loads merged two populations (major; process-wide load lock,
    other POSTs refused during a load, test); `events_after` bounded by the reported id; the poller
    marks itself ready even when the database fails and logs once per failing streak; ids, clock
    amounts bounded (422 not 500); unknown top-pick owner/target and landlord ids are 404s; household
    cards drop the subletter's own scores (R-PRIV-01). Deferred to S4 (noted): one stream per window
    vs the browser's connection limit (taken up as a major in round 2).
  - Round 2 (fresh reviewer): 0 blocker / 2 major / 8 minor. Fixed: four windows' EventSources
    starve the browser's 6 connections per host (major; one stream per browser via Web Locks leader +
    BroadcastChannel, unit tests, six-window e2e with leader hand-off); duplicate cast sign-ups
    (major; service refusal + 422 for persona keys the window doesn't offer, core and API tests);
    `GET /api/subletters/{id}/answers`; money, counts and coordinates bounded; a fresh database
    without a scenario reports its events; the static check's session exemption limited to
    `server.py`; route-table docstring says the input-less GET refusals only check the 405 shape.
    Not fixed, logged: the mid-load POST window (decisions log); TopBar keeps S0's generic 500 line.
  - Round 3 (fresh reviewer): 0 blocker / 1 major / 7 minor. Fixed: an unknown staff `actor_id` gave
    a 500 from the event's foreign key (major; 404, test); the school check runs for students only;
    request strings have a ceiling; `types.gen.ts` carries the OpenAPI hash and the test compares it;
    the client refetches on its first signature too; `demo/tests` cover the two new core refusals.
    Logged: no-login reads of a persona's own data (decisions log).
  - Round 4 (fresh reviewer): 0 blocker / 1 major / 7 minor. Fixed: a new listener's first message
    came from the poller's last reading, a poll stale right after a load, which made "S1 the browser
    receives the live stream's first change message" fail intermittently (major; read at connect,
    test); household answers typed so the form-options "true"/"false" values work; a leader whose
    stream closes for good releases the lead and retries; the six-window e2e checks every window
    against one start time; privacy notes in the route docstrings; this TRACE entry and the decisions.
    Not fixed: after a failed load the tracker keeps reporting resets until the next good load
    (rejected: a failed load leaves no usable personas, so there is nothing to toast).
  - Round 5 (fresh reviewer): 0 blocker / 0 major / 8 minor: clean, so the loop ended. Fixed anyway
    (quick): one wording for "a scenario is loading" (a second load said "already loading");
    `days` has its own 366-day ceiling; a change carries up to 200 events; the decisions log says
    which POST ids are 404s and which are left to the service. Deferred (PR body): the tracker stays
    in "loading" after a failed load, or reports setup events if its very first reading lands
    mid-load; Pick contrast pair accepts any subletter, not only the audience profile; responses about
    people carry no `synthetic` flag (every user is synthetic, so S4-S7 show the badge always); a POST
    to an unknown `/api/...` path is a 405, not a 404.
- What broke and how it was fixed:
  - FastAPI 0.165 nests included routers (`_IncludedRouter`), so the route-coverage test reads the
    OpenAPI paths instead of `app.routes`.
  - One e2e run failed once after round 3 and passed 42 reruns; round 4's reviewer traced it to the
    stale first stream message (fixed above).
- Open questions for the team:
  - The API answers reads for any id (no login, by design). Fine offline; a hosted version would
    need sessions.
- Steering (team writes this):
- Verification (team writes this):

### 2026-12-06 02:07 · S2: Trust chain backend
- Prompt (summary): unattended run of section S2 (Trust chain backend), start mode. Follow
  `web/CLAUDE.md` section 10 for S2 only; decide without asking and log decisions in section 14.
- Plan:
  - Core (`demo/core/`): `models.py` (`ownership_document` table; `landlord.verified_via`,
    `verified_at`; `listing.lease_on_file`, `lease_end`, `tenant_confirmed_at`; staff item kind
    `ownership_review` with statuses `approved` / `rejected`); `config.py` (property records path,
    uploads folder, document kinds, upload limits, the simulated-check caption, the new reject
    reason, F12); `verification.py` (`check_landlord_ownership`, pure, every row of web 3.1's table;
    `ownership_file_problem`); `trust.py` (the three-step chain, pure); `services.py`
    (`submit_ownership_document`, `approve_ownership_review`, `reject_ownership_review`, the lease
    rule in `create_listing`, `tenant_confirmed_at` on listing approval, uploads cleared on a
    scenario load); `queries.py` (landlord account with its evidence, trust chains on listing views
    and queue items, ownership reviews in the staff queue); `matching.py` (trust chain on room cards).
  - Data and seeds: `demo/assets/property_records.csv` (12 fictional parcels); `seed/cast.py`
    (ownership facts per landlord, Beacon Row Realty and its sublessor, lease facts, F12 demo
    values); `seed/scenarios.py` (landlords verified through their documents, F12 preset);
    `seed/population.py` (pool rooms: lease on file, lease end, tenant confirmed at load).
  - Streamlit backup: the listing form gets the lease fields; the landlord window already shows
    the account reason; ownership reviews get Approve / Reject in the staff queue.
  - API (`web/api/`): `POST /api/landlords/{user_id}/ownership` (multipart upload, type sniffing,
    5 MB limit, stored under `uploads/`, never served), `POST /api/staff-items/{id}/approve-ownership`
    and `/reject-ownership`, the lease fields on the listing form, trust chains and evidence in the
    responses, form options and demo values for F12; regenerated TS types.
  - Samples: `web/client/public/samples/deed_SAMPLE.svg`, `management_agreement_SAMPLE.svg`,
    `lease_SAMPLE.svg` (watermarked, fictional, matching the demo values).
  - Tests: `demo/tests/test_trust.py` (RT_OWN_01-03, RT_TEN_01-02), F12 and F6 checks in
    `test_seed.py`; API route cases for the new endpoints and upload tests (type and size limits,
    never served back).
  - Docs: root `CLAUDE.md` (rules, schema, checks, cast, presets, checklist, tests).
