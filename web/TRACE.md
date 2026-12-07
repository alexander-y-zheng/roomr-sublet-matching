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
- Steering (team writes this): DRAFT: We wrote the spec for an unattended run and set its rules
  before it started: FastAPI over the tested Python core instead of porting logic to TypeScript,
  Streamlit kept as the backup, auto-merge only after a clean review round, and stop with BLOCKED.md
  after 5 rounds.
- Verification (team writes this): DRAFT: [fill in] e.g. We opened http://127.0.0.1:8000/?role=admin
  and saw the top bar.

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
- Steering (team writes this): DRAFT: Nobody steered during the run (unattended section). The
  upfront rule was ours: every POST calls exactly one existing service and GETs never write. [Note
  any decisions-log entry for S1 you disagree with.]
- Verification (team writes this): DRAFT: [fill in] e.g. We read the S1 decisions log and accepted
  "the API answers reads for any id" (no login).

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
- What was built or changed (files):
  - `demo/core/`: `models.py` (`ownership_document`; `landlord.verified_via` / `verified_at`;
    `listing.lease_on_file` / `lease_end` / `tenant_confirmed_at` with a CHECK that the sublet ends
    by the lease; staff item kind `ownership_review`, statuses `approved` / `rejected`), `config.py`,
    `events.py` (`ownership_checked`, `landlord_verified`, `ownership_reviewed`, `listing_unblocked`),
    `verification.py` (`check_landlord_ownership`, `property_records`, `normalize_owner`,
    `ownership_file_problem`, `blocked_next_step`), new `trust.py`, `services.py`
    (`submit_ownership_document`, `approve_ownership_review`, `reject_ownership_review`,
    `uploads_dir`, `clear_uploads`, the lease rule, `tenant_confirmed_at`), `queries.py` (account
    evidence, trust chains, `tenant_confirmation`, `subletter_trust`, ownership reviews in the staff
    queue), `matching.py` (trust chains on deck cards).
  - `demo/assets/property_records.csv` (12 fictional parcels); `demo/seed/cast.py` (ownership facts,
    Beacon Row Realty, Hana, leases, F12 demo values), `scenarios.py` (landlords verified through
    their documents, F12, uploads cleared on every load), `population.py` (pool leases).
  - Streamlit backup: `views/sublessor.py` ("Your lease ends", "Lease on file"), `views/admin.py`
    (Approve / Reject for ownership reviews).
  - `web/api/`: `uploads.py` (type sniffing, storage, never served), `routes/landlord.py`
    (`POST /api/landlords/{user_id}/ownership`), `routes/admin.py` (`approve-ownership`,
    `reject-ownership`), `routes/session.py` (form options, demo values, sample URLs),
    `schemas.py` (trust chain, account evidence, lease fields); `web/client/src/api/types.gen.ts`;
    `web/client/scripts/e2e-server.mjs` (temp uploads folder); `web/client/public/samples/`
    (`deed_SAMPLE.svg`, `management_agreement_SAMPLE.svg`, `lease_SAMPLE.svg`).
  - Tests: new `demo/tests/test_trust.py`, `web/api/tests/test_uploads.py`; F6 and F12 checks and the
    pool lease state in `test_seed.py`; route cases for the 3 new endpoints in `test_routes.py`;
    `test_flow.py`'s table list and `factories.submit_listing` (lease defaults) updated for the new
    schema and rule.
  - Docs: root `CLAUDE.md` (sections 4, 8, 9, 10, 15.1, 15.4, 16.2, 17, 22), `web/CLAUDE.md` section 14.
- Rule or threshold changes: R-TRUST-04 and R-TRUST-05 added to the root rule table; R-TRUST-01 now
  rests on R-TRUST-04. New reject reason "Not a current tenant of this unit". Upload limit 5 MB
  (PDF, PNG, JPEG, SVG). Preset F12_LANDLORD_OWNERSHIP and checklist line F12.
- Tests run and results (layer: passed/failed counts), final run after the last code change:
  - Python core + Streamlit (`demo/tests`, in two parts): 612 passed, 3 xfailed (the 3 accepted
    random-habit cells), 0 failed. F12 loads in about 0.2 s warm (`test_scenarios_load`).
  - API (`web/api/tests`): 201 passed, 1 skipped (pre-existing), 0 failed.
  - Client static: `tsc --noEmit` and eslint (zero warnings) clean.
  - Client unit (vitest): 18 passed.
  - End to end (Playwright): 6 passed.
- Review rounds:
  - Round 1: 0 blocker / 1 major / 7 minor. Fixed: the pool rooms' starting lease state had no test
    (major, now in `test_population_loads_the_pool_with_price_checks`); the command-line reset now
    clears the uploads too (moved into `seed.scenarios.load_scenario`); the API deletes a stored
    file if the service raises; "." and ".." are no file name; the ownership event is checked for
    pass and pending; the root layout lists the new files. Accepted as is: setup leaves
    "Northline Properties is verified" in the landlord's bell (preset setup already leaves the
    openers' notifications there, and setup never toasts). Deferred: Streamlit Approve / Reject not
    under AppTest; no request-size ceiling before Starlette spools an upload.
  - Round 2 (new reviewer): 0 blocker / 0 major / 8 minor: clean, the loop ended. Fixed anyway: one
    next step for a blocked listing from both `create_listing` and the status card (and its own text
    with no landlord); an empty upload says "That file is empty."; an owner name of only "LLC"/"Inc"
    is a refusal; the tenant step says why it is still open on a rejected or expired listing; a
    "subletter for unit" queue item carries that subletter's student step (`subletter_trust`).
    Deferred: a staff-approved account for a parcel outside the records still reads "deed + city
    record"; Streamlit ownership buttons not under AppTest; the upload size ceiling.
- What broke and how it was fixed:
  - Two Bash heredocs holding Python patch scripts failed to parse in the tool; the scripts went
    into the scratchpad as files instead.
  - `_log(..., kind=...)` collided with the event kind argument; the payload key is `document_kind`.
  - `test_db_init_creates_all_tables` listed the tables: the new `ownership_document` table was
    added to its expected set (the schema changed on purpose).
  - S1's form-options test asserted the new reject reason was absent ("S2 adds it"); it now asserts
    it is present.
  - One test asserted a 405 for `GET /api/landlords/{id}/ownership`; the API's catch-all answers
    unknown GETs with 404, which is the "never served" outcome the test wants.
- Open questions for the team:
  - Should a staff-approved ownership review (a parcel missing from the records) show its own badge
    ("verified by staff review") instead of "deed + city record"? No preset reaches it.
  - The listing form keeps only the lease's file name (no lease upload is stored). Enough for the
    demo story ("lease on file, the landlord's approval confirms the tenant")?
  - Spec sheet sections that need the same change: B5 (R-TRUST-04, R-TRUST-05), B2 (the property
    records as a fictional stand-in), B8 and Part C (F12, and F6 now says why Quick Keys fails).
- Steering (team writes this): DRAFT: This came from the professor's feedback (how do we know the
  landlord owns it, and the sublessor is the tenant?). We specified the two-part check and that
  nothing is parsed or sent online, labeled "Simulated check". Nobody steered during the run
  (unattended section). [Your answers to its two open questions.]
- Verification (team writes this): DRAFT: [fill in] e.g. We ran F12 in the landlord window: the deed
  failed with the mismatch reason, the management agreement passed.

### 2026-12-06 03:08 · S3: Aggregation backend
- Prompt (summary): unattended run of section S3 (Aggregation backend), start mode. Follow
  `web/CLAUDE.md` section 10 for S3 only; decide without asking and log decisions in section 14.
- Plan:
  - Core (`demo/core/`): `aggregation.py` (pure reads, web 3.3): `external_listings()` (usable
    active snapshot rows with a monthly price for what is offered, minus the Roomr pool; portal
    cross-posts already merged by `source_hosts`, data-teammate links in `possible_duplicate_of`
    and identical Craigslist reposts collapsed into one entry listing every source; generated
    description, price check, opaque `ext-` key; cached per process), `external_fit` (the rule
    score's date, price and commute parts re-weighted to sum to 1), `external_for` (hard filters
    that need no household or landlord, price-flagged entries last), `around_boston` (the tab's
    count and headline), `market_coverage()` (totals per origin and source, the sources registry,
    live and planned). `config.py` (the registry, labels, `source_hosts` and `origin` read from the
    snapshot), `events.py` (`external_invite_sent`), `services.py` (`invite_external_poster`,
    idempotent per subletter and entry; `describe_listing` without a roommate line when the
    household is unknown), `queries.py` (the dashboard counts the invites).
  - API (`web/api/`): `routes/market.py` with `GET /api/subletters/{user_id}/around-boston`,
    `POST /api/subletters/{user_id}/external-invites`, `GET /api/market/coverage`; schemas and
    their mirrors; the dashboard's invite row; regenerated TS types.
  - Tests: `demo/tests/test_aggregation.py` (RT_AGG_01-03, the S3 acceptance cell, coverage totals);
    API route cases (happy + refusal) and a scan of every Around Boston / coverage response for
    the R-DATA-01 column names, `http` and the scraped values.
  - Docs: root `CLAUDE.md` (R-AGG-01, an aggregation section, L5b, tests, layout, snapshot
    columns, decisions).
- What was built or changed (files):
  - `demo/core/aggregation.py` (new): `ExternalListing` (internal), `ExternalCard`, `ExternalMatch`,
    `AroundBoston`, `SourceInfo`, `MarketCoverage`; `build_entries` / `merge_groups` (pure),
    `all_entries` / `external_listings` / `find_external` (cached per process and pool file),
    `fit_of` / `external_fit` / `passes_hard_filters` / `external_for` / `around_boston`,
    `coverage_of` / `market_coverage`.
  - `demo/core/config.py`: snapshot columns `origin`, `source_hosts`; `SNAPSHOT_DATE`; the sources
    registry (live and planned) and the Around Boston labels. `events.py`: `external_invite_sent`.
    `services.py`: `invite_external_poster`; `describe_listing(n_roommates=None)` makes no roommate
    claim. `queries.py`: `Dashboard.market` (invites sent).
  - `web/api/routes/market.py` (new): `GET /api/subletters/{user_id}/around-boston`,
    `POST /api/subletters/{user_id}/external-invites`, `GET /api/market/coverage`; `schemas.py`
    (five new response models in `MIRRORS`, `ExternalInviteIn`, `DashboardOut.market`); `server.py`
    (router, entries warmed at startup); `web/client/src/api/types.gen.ts` regenerated.
  - Tests: `demo/tests/test_aggregation.py` (new, 10 tests), `web/api/tests/test_market.py` (new,
    2 tests), six route cases in `web/api/tests/test_routes.py` and a dashboard assertion.
  - Docs: root `CLAUDE.md` (section 3 and R-DATA-02 carve-out for Around Boston rooms, R-AGG-01,
    section 13.3, L5b, section 17 tests, layout, snapshot columns, section 22),
    `web/CLAUDE.md` (section 0 note, decisions), `web/PROGRESS.md` (notes for S4, S5, S8).
- Rule or threshold changes: new rule R-AGG-01 (root section 9) and section 13.3. No threshold
  changed; the fit reuses `RULE_WEIGHTS`' date, price and commute weights, re-weighted to sum to 1.
- Tests run and results (layer: passed/failed counts), final run after the last code change:
  - Python core + Streamlit (`demo/tests`, in two parts): 518 passed + 3 xfailed (the accepted
    random-habit cells), and 104 passed (`test_checklist.py`, `test_views.py`); 0 failed.
  - API (`web/api/tests`): 209 passed, 1 skipped (pre-existing), 0 failed.
  - Client static: `tsc --noEmit` and eslint (zero warnings) clean.
  - Client unit (vitest): 18 passed.
  - End to end (Playwright): 6 passed.
  - Numbers from the snapshot: 983 rows (Craigslist 330, portals 191, Internet Archive 462); 520
    active, 448 usable, 425 priced for what is offered; 23 duplicates merged (17 portal cross-posts,
    6 Craigslist reposts); 419 rooms, 197 on Roomr, 222 in Around Boston, 21 of them flagged as
    possible scams (the pool generator's 20 scam-priced candidates among them). The default LIVE
    audience (Quinn) sees 44 rooms elsewhere, 9 flagged; F10's Taylor sees 3, all flagged.
- Review rounds:
  - Round 1: 0 blocker / 0 major / 8 minor (clean). Fixed: a merged repost was its own comparable
    (now every merged row is left out of the comparables); the headline and the no-match text
    counted possible scams as fits (the headline now says how many are flagged, the end-of-deck and
    F10 text count only rooms that pass the price check); the invite raised a server error without
    the snapshot or pool (now a refusal with the next step); the coverage test now checks every
    source's row count against the snapshot; the hard-constraint text (root 3, R-DATA-02, web 0)
    now names the Around Boston exception; the "no ZIP" decision now says the price reference text
    may still name a ZIP area, as on every listing; this TRACE entry completed. Noted, not fixed
    here: three Craigslist repost pairs are both in the Roomr pool (the same room twice in the
    decks); the pool is not regenerated (web section 1), so it is in PROGRESS and the decisions.
- What broke and how it was fixed: a dataclass field named `commute` shadowed the `commute` module
  inside the class body (renamed `trip`); a test expected the singular "link hidden" on an entry
  from several portals ("links hidden"); one long test run was started without a foreground timeout
  and finished in the background before the next step (no result lost).
- Open questions for the team:
  - Is it right to keep **Ask them to join Roomr** on a room flagged as a possible scam? (Kept:
    joining means passing Roomr's checks; easy to hide in S5 if the team prefers.)
  - Three pool rooms are Craigslist reposts of another pool room. Regenerate the pool with reposts
    merged after the demo?
  - Spec sheet sections that need the same change: B5 (R-AGG-01; R-DATA-02's Around Boston
    exception), B2 (scraped sources as a supply story: real room facts, unverified, display-only),
    B8 and Part C (L5b).
- Steering (team writes this): DRAFT: We set the honesty limits up front: say only what we scraped
  (983 posts: Craigslist, six portals, the Internet Archive), never show Facebook, Instagram or
  Reddit listings, and describe Meta sources as partnership or paste-a-link. [Your answer: keep "Ask
  them to join Roomr" on flagged rooms?]
- Verification (team writes this): DRAFT: [fill in] e.g. We opened Around Boston as the LIVE
  audience and checked the source badges and the "Unverified · not on Roomr" label.

### 2026-12-06 05:15 · S11: Illustrative photos
- Prompt (summary): unattended run, Resume mode: do S11 (web/CLAUDE.md 3.4 and 11) end to end under
  the section protocol (section 10): photo fetcher, reviewed photo set and manifest, deterministic
  assignment, `photos` on every listing and Around Boston view, photo and credits endpoints, rule
  R-IMG-01 in the root CLAUDE.md, review loop, PR, merge.
- Plan:
  - Resume: the interrupted session left `web/scripts/fetch_photos.py`, 271 downloaded candidates
    and `web/scripts/photo_review.json` (246 decisions) uncommitted on `web/s11-photos`. Carry them
    on, review the 25 undecided candidates, fetch more bedrooms (16 accepted, 20 needed) and
    neighborhoods, finalize, commit the set.
  - `web/api/photos.py`: read the reviewed manifest once per process; `for_room(key, neighborhood)`
    gives room `bedroom[sha256(key) % n]`, common `common[sha256(key, "common") % m]` and the
    matching neighborhood photo, each with its label and credit id; `lookup(path)` serves manifest
    entries only (a dictionary lookup, never a path join).
  - `web/api/schemas.py`: `PhotoOut {src, kind, label, credit_id}` and a computed `photos` field on
    `ListingOut` (status card, landlord queue), `ListingCardOut` (deck, Likes you), `MatchOut`,
    `UnitOut` and `ExternalCardOut` (Around Boston); the deck sets `photo_start` so two cards in a
    row never open on the same photo.
  - `web/api/routes/photos.py`: `GET /api/photo-credits` and `GET /api/photos/<path>`.
  - Tests: `web/api/tests/test_photos.py` (manifest integrity, counts, size, serving, traversal,
    stability across processes, same photos in every view, labels, empty-manifest fallback, deck
    repeats), route cases, the GET guard; e2e `s11-photos.spec.ts` (every photo loads through the
    real server; contact sheets per kind for the visual reviewer).
- What was built or changed (files):
  - `web/scripts/fetch_photos.py` (build time only, standard library): `list` / `fetch [--kinds]` /
    `finalize`; Wikimedia Commons API and Openverse (Flickr, StockSnap, WordPress Photo Directory);
    licenses CC0 / PDM / CC BY / CC BY-SA only; generic User-Agent; 2 s between requests; one retry;
    files at most 250 KB (a smaller standard rendition when needed); `finalize` deletes rejected
    files and now keeps their source pages in the review file, so a later fetch never downloads a
    rejected photo again (the first resumed fetch re-downloaded 22 rejected ones; fixed).
  - `web/scripts/photo_review.json`: the decision and reason for every candidate (about 515; some
    appear twice, under the old title-based name and the new hash name).
  - `web/api/static/photos/` (committed): 40 reviewed photos, 20 bedrooms, 8 common spaces, 12
    neighborhoods (Allston, Back Bay, Beacon Hill, Brookline, Cambridge, Davis Square,
    Fenway/Kenmore, Lynn, Newton, Salem, Somerville, South End), 3.8 MB, and `manifest.json`
    (file, kind, neighborhood, title, author, license, license_url, source_url, origin, fetched_at,
    reviewed, sha256). File names are `<kind>/<sha256 prefix>.jpg` (review round 1).
  - `web/api/photos.py`, `web/api/routes/photos.py`, `web/api/server.py` (router),
    `web/api/schemas.py` (`PhotoOut`, `PhotoCreditOut`, `PhotoCreditsOut`, `photos` and
    `photo_start`), `web/client/src/api/types.gen.ts` (regenerated).
  - Tests: `web/api/tests/test_photos.py` (new), `web/api/tests/test_routes.py` (the credits
    route's two cases), `web/api/tests/test_guard.py` (see "What broke"),
    `web/client/e2e/s11-photos.spec.ts` (new).
  - Root `CLAUDE.md`: rule R-IMG-01, the section 14.6 override note, a section 22 entry.
    `web/CLAUDE.md` section 14: decisions.
- Rule or threshold changes: new rule R-IMG-01 (root section 9). No threshold changed.
- Review of the photos: about 515 candidates; every shipped photo was opened at full size (and
  zoomed where a plate, number, sign or figure might be), most rejects through contact sheets of 6
  to 12, and 66 obvious rejects (named landmark houses, schools, historic archive photos, other
  cities) by their title alone; they were deleted unopened. 40 shipped: two cropped (round 3) and two
  with a small area blurred (round 4), each stated on the credits page. Before review round 1 the
  set was 49; the round's visual reviewer, opening every file at full size, found 6 blockers (an
  Apple logo on a computer, a numbered route sign, a gym brand banner, framed engravings and a
  calendar showing people, a "Melrose" photo that is in Newton) and 3 majors (an office view as
  Kendall Square, a cluttered living room with a cat), all removed with the teddy-bear bedroom, and
  the code reviewer showed that street names and addresses in photo titles and file names can
  point at scraped posts; photos whose titles name a street or give an address went too. Round 2's visual reviewer found a readable route number on the West Medford
  photo (a river and bridge, not houses; replaced by a Newton residential street) and an object
  that might be a head at the edge of a loft photo (removed). First reasons over all rejects: people or pictures of people; the wrong thing or
  place; readable text, numbers, signs, plates, logos or brands; landmarks, museum or historic
  houses, hotel-like or luxury rooms; dark, cluttered or mid-renovation; a street address or a
  street with scraped posts in the title. Relabeled: the "Boston backbay brownstones" photo came
  from the South End search (it is Back Bay's), and the "Beacon Hill, Boston" photo from the
  Boston Downtown search (Beacon Hill is a pool neighborhood). Not reached: Brighton (20 pool
  rooms), West Medford (14), Mission Hill, Roxbury, Coolidge Corner, Symphony, Packard's Corner,
  Jamaica Plain, East Cambridge, Kendall Square and Melrose (every candidate had people, plates, house numbers, signs,
  a landmark, or no known location); those cards show the room and common photos only.
- Tests run and results (layer: passed/failed counts), final fresh run after the round 5 fixes:
  - Python core + Streamlit (`demo`, `pytest -q`): 622 passed, 3 xfailed (the accepted coverage
    cells), 0 failed.
  - API (`pytest -q ..\web\api\tests`): 246 passed, 1 skipped (the SSE route case, covered by
    `test_stream.py`; skipped on main too), 0 failed.
  - Client static: `npm run typecheck` and `npm run lint` clean (zero warnings).
  - Client unit (`npm test -- --run`): 18 passed in 4 files.
  - End to end (`npx playwright test`): 8 passed, including `s11-photos.spec.ts` (every shipped
    photo loads through the real server; contact sheets in `web/client/test-results/screens/S11/`).
- Review rounds (a fresh code reviewer and a fresh visual reviewer each round; the visual reviewer
  opens every shipped file at full size and zooms on anything suspect):
  - Round 1: code 0 blocker / 1 major / 4 minor; visual 6 blocker / 3 major / 9 minor. Fixed: every
    visual blocker and major (photos removed, see "Review of the photos"); the code major (address-
    and street-bearing titles and file names: files renamed to content hashes, address-titled
    photos removed, two new tests: no address in a title, no title naming a street of a snapshot
    row); minors: the credits route keeps the guard's key scan, the Likes you test now has a like
    to check, the Beacon Hill photo is labeled Beacon Hill, the e2e sheet uses role locators and
    3 x 3 sheets the reviewer can open, and the teddy-bear bedroom and a kitchen with a building
    address in its title went too. Kept as minor: parks and elevated views as neighborhood photos,
    small personal items, close-up bedroom shots, appliance badges readable only when zoomed.
  - Round 2: code 0 blocker / 0 major / 9 minor; visual 1 blocker / 1 major / 9 minor. Fixed: the
    West Medford photo (a readable route number; a river and bridge, not houses) replaced by a
    Newton street; a loft photo with a possible head at its edge removed;
    the license check is an exact pattern; photo sources must be Commons, Flickr, StockSnap or the
    WordPress photo directory; the street test checks every snapshot street and post text, with one
    explicit allowance; the deck test compares each card with the listing route; review reasons
    and docs no longer say which streets hold scraped posts; stale file-name examples; the S4 and
    S5 notes in PROGRESS. Kept as minor: a 4 x 12 px shape at the far end of the Davis Square
    street and a smudge in a Brookline storm door (neither identifiable as a person), close-up and
    staged bedroom shots, a speaker product shot as a kitchen photo, rooms whose window views look
    European.
  - Round 3: code 0 blocker / 0 major / 5 minor; visual 1 blocker / 0 major / 12 minor. Fixed: the
    Davis Square photo showed a distant standing person (round 2 had called it a 4 x 12 px shape;
    zoomed again, it is a person), so it was cropped to leave out the lot, the person and a parking
    sign, and the Salem photo was cropped to leave out a banner with lettering; both crops are
    stated on the credits page (`changes`, CC BY attribution); a malformed manifest entry is
    skipped, never a server error; the no-photo test picks a neighborhood without a photo instead
    of naming one; the root CLAUDE.md test table lists the photo tests; the trace no longer ties a
    rejected photo to scraped posts. Kept as minor: elevated views and small parks as neighborhood
    photos, a Lynn mansion, a storm-door smudge in Brookline, a street-name sign in Newton that
    can't be read, staged or close-up bedroom shots, European-looking rooms; and the admin ranking
    table and Add listing helper carry no photos (not room cards; decision logged).
  - Round 4: code 0 blocker / 1 major / 4 minor; visual 1 blocker / 1 major / 7 minor. Fixed: the
    branch's intermediate commits held the rejected photos (the logo, the person) and text tying
    street names to scraped posts; the branch was never pushed, so it is squashed into one commit
    before the first push (unpublished local history; decision logged); a kitchen photo with a
    hand-shaped figurine on its sill replaced by a kitchen-drawer photo; the Brookline storm-door
    glass (a pink upright shape in its reflection) and the Newton street-name sign blurred; the
    loader drops a file whose bytes no longer match its reviewed SHA-256; traversal paths also go
    straight to `lookup()` (a client may normalize `..`); test docstrings no longer name a street;
    the fetcher docstring matches its sources. Kept as minor: elevated views, pocket parks, staged
    bedrooms, close-ups, European-looking rooms (as in rounds 2 and 3).
  - Round 5 (resumed session; clean): code 0 blocker / 0 major / 7 minor; visual 0 blocker /
    0 major / 9 minor (the visual reviewer made its own 2 x 2 sheets at 600 px and zoomed on
    windows, mirrors, screens, frames, badges, door glass, plates and signs). Fixed (minors): a file
    deleted after the manifest was read is a 404, not a 500; an entry without a license link is
    never loaded and the manifest test requires one on every entry; the Openverse author
    "Jaros%u0142aw%20Ceborski" is now "Jarosław Ceborski" and the fetcher decodes such names; a test
    that people models (subletter cards, spotlight, users, personas, messages, queue people fields)
    carry no photos; the two e2e traversal paths the HTTP client normalized away were replaced by
    paths that reach the photo route (traversal through `..` stays tested on `lookup()`); the root
    R-AGG-01 row mentions the illustrative photos; one review reason no longer hints which street
    holds a scraped post. Deferred (in the PR body): personal items in two bedrooms, a busy loft
    bedroom, the speaker close-up as a kitchen photo, unreadable appliance badges, six 500 px
    neighborhood photos, a graffiti tag on an Allston chimney, the grand Lynn Victorian, and the
    sha256 check running once per process (a file swapped while the server runs is served).
- What broke and how it was fixed:
  - The S1 GET guard scans every GET response for `url` / `title` keys and `http` links (R-DATA-01).
    The Photo credits page must carry each photo's license and source links (CC BY / BY-SA
    attribution), so the guard now checks that route differently: it still never writes, and every
    link in it must be one of the reviewed manifest's own license or source links. The scan is
    unchanged for every other route. Not a weakening: the credits are not scraped data, and the new
    check is stricter about what they may contain.
  - The S3 identifier scan rejects a `url` key anywhere in an Around Boston response, so the photo
    item carries `src` (as in `<img src>`) where 3.4 says `url`.
- Open questions for the team:
  - Brighton has the second most pool rooms but no neighborhood photo yet. A teammate's own photo
    of a Brighton street (no people, no numbers), released CC0, would fill it.
  - Spec sheet: B4b or B8 may add "room cards show illustrative, labeled photos with credits";
    B5 may add R-IMG-01.
- Steering (team writes this): DRAFT: We rejected scraping the posters' own photos and Google Street
  View (copyright, terms, offline, and Street View would reveal addresses) and chose openly licensed
  photos labeled "Illustrative photo · not this room". People never get photos.
- Verification (team writes this): DRAFT: [fill in] e.g. We looked through all 40 photos on the
  Photo credits page ourselves for people, signs and plates.

---

### 2026-12-06 10:00 · S4: Client foundation
- Prompt (summary): unattended run of section S4 (Client foundation), start mode. Follow
  `web/CLAUDE.md` section 10 for S4 only; decide without asking and log decisions in section 14.
- Plan:
  - Design system (`web/client/src/design/`): tokens (darker text shades of the status colors so
    every text pair passes WCAG AA, tested from `tokens.css`), `Button`, `Badge` (+ Synthetic,
    Simulated check, Verified, Unverified · not on Roomr, Real listing, source and status badges),
    `Chip`, `Card`, `Toast` (provider, stack top-right, 5 s), `Refusal`, `TrustChain` (popover,
    light-up, pulse), `Timeline`, `EmptyState`, `Tabs` (open tab kept in the URL), `TopBar`
    (Acting as, bell, Presenter zoom), `PhotoGallery` + `RoomArt`, `Avatar` (initials art),
    `Footer` (Photo credits) and the notification bell. Each with vitest tests.
  - Shell: URL state (`role`, `as`, `tab`, `zoom`, `page`), `SessionProvider` (personas, the
    suggested persona and the marker it follows, R-PRIV-01: private reads for the acting persona
    only), `LiveProvider` (one stream per browser from S1, cache invalidation, change listeners),
    notification toasts for the acting persona, the A/B buttons in the sublessor window, the Photo
    credits page, a minimal scenario loader in the admin window (the S4 e2e needs one; S8 builds
    the rest of Demo Control), placeholder bodies for the role windows, `MotionConfig` for reduced
    motion, the 640 px layout.
  - E2E (`e2e/s4-shell.spec.ts`): four contexts, the admin loads a preset, the other three show
    the new scenario and persona within 2 s; a pinned persona survives a reload and follows the
    next load; a notification toast within 2 s; Presenter zoom; screenshots at 640 and 1280 px.
- What was built or changed (files):
  - Design system, `web/client/src/design/`: `tokens.css` (status-ink shades and tints, coral
    hover, Presenter zoom rule), `Button` (4 variants, `lg` 64 px swipe size, busy spinner),
    `Badge` (+ `SyntheticBadge`, `SimulatedBadge`, `VerifiedBadge`, `NotVerifiedBadge` (Locked),
    `UnverifiedExternalBadge`, `RealFactsBadge`, `SourceBadge`, `StatusBadge`/`statusTone` with the
    Streamlit tones), `Chip` (reason / watch-out / flag / cf / fact, 18 px `lg`, likeable toggle),
    `Card`, `Refusal`, `EmptyState`, `Avatar` (initials art), `RoomArt`, `PhotoGallery` (tap halves,
    8 px tap slop, keyboard taps, failed photos skipped, always-visible label, ⓘ credit link in a new
    tab, 40vh cap below 760 px), `Toast` (provider, 5 s, below the top bar, `clear`), `TrustChain`
    (popover with title and close, light-up, pulse, "· not yet" / "· failed" and the failed reason
    inline), `Timeline`, `Tabs` (open tab in the URL, arrow keys), `Popover` (focus in and back,
    Escape, outside press), `TopBar` (Acting as with groups, A/B buttons, Presenter zoom, bell,
    measured height), `Footer` (Photo credits, synthetic note), `motion.ts`, `hash.ts`.
  - Shell: `session/url.ts` (URL state and live links), `session/persona.ts` (pure persona
    following), `session/SessionProvider.tsx` (`useSession`), `api/LiveProvider.tsx` (replaces
    `useLiveSync`: one cache reset per load, change listeners), `api/client.ts` (shell reads and
    query keys), `features/notifications/NotificationCenter.tsx` (bell and toasts),
    `features/credits/PhotoCredits.tsx`, `features/design-sheet/DesignSheet.tsx` (`?page=design`),
    `windows/RoleWindow.tsx`, `windows/PersonaCard.tsx`, `windows/Admin/AdminWindow.tsx` (scenario
    loader), `App.tsx` (MotionConfig, providers, pages), `App.css` (`.split` for S5/S6), `role.ts`.
  - Tests: `tests/components.test.tsx`, `tests/persona.test.ts`, `tests/session.test.tsx`,
    `tests/tokens.test.ts` (WCAG pairs read from `tokens.css`), `tests/fakeApi.ts`, `tests/App.test.tsx`
    (rewritten on a URL-routing fake; every S0 test kept), `tests/setup.ts` (framer-motion animations
    skipped in jsdom); `e2e/s4-shell.spec.ts` (6 tests, screenshots in
    `test-results/screens/S4/`); `vite.config.ts` (vitest reads `tokens.css` as text).
  - Docs: `web/CLAUDE.md` section 14 (S4 decisions), this entry, `web/PROGRESS.md`.
- Rule or threshold changes: none to the product rules. Client-side: status tones follow the
  Streamlit backup (on hold and matched green, no-response amber, Held green); notification toasts
  only for the acting persona's events; one known limit of S1's stream logged (an action within one
  0.4 s poll of a load's end never toasts).
- Tests run and results (final fresh run after the last change):
  - Python core + Streamlit (`demo`, in four parts): 622 passed, 3 xfailed (the accepted coverage
    cells), 0 failed.
  - API (`pytest -q ..\web\api\tests`): 246 passed, 1 skipped (pre-existing), 0 failed.
  - Client static: `tsc --noEmit` clean, eslint zero warnings.
  - Client unit (`vitest --run`): 101 passed in 8 files.
  - End to end (`playwright test`): 14 passed (S0 3, S1 3, S11 2, S4 6); the whole suite also
    passed twice in a row (`--repeat-each 2`, 28 passed) and the toast test 15 times in a row.
- Review rounds:
  - Round 1: code 0 blocker / 3 major / 8 minor; visual 0 / 2 / 6. Fixed: toasts covered the top
    bar (both reviewers), stale Photo credits links (lost or revived pins), failed / pending trust
    steps read as passed, and the decisions log; minors fixed: a failed photo hid the others,
    popover focus and touch dismissal, busy-button contrast, pill edges, dot shade, the e2e 2 s
    clock now starts at the load's POST answer, the reset-toast test now carries an addressed event,
    a change seen as the baseline still toasts its events, the design sheet's label, the sticky bar
    in full-page captures. Deferred: an old URL pin across a reload (fixed in round 2).
  - Round 2: code 0 / 1 / 5; visual 0 / 1 / 7. Fixed: a URL pin from an older generation (now
    `asg`), the toast over the open bell list (the bell clears toasts); minors fixed: stale cached
    person after a reset, CSS locators in the toast check, Streamlit status tones, A/B always visible
    at 640 px (sticky sublessor bar), the loader's server next step, persona subtitle, trust-chain
    arrows ending a step, captions on the sheet's timelines, the bell's reserved space. Deferred:
    the landlord verified badge (S7), the admin toast over a card corner, the raw scenario key
    (drivers use it).
  - Round 3: code 0 / 0 / 7; visual 0 / 2 / 8 (one cause). Fixed: round 2's reset made several
    reset messages per load blank the windows again (now one cache reset per generation, top-bar
    reads kept; a unit test fails without it); minors fixed: notification toasts cleared on a
    persona switch and a load, a failed personas read says so, amber Not verified with Simulated
    check, keyboard photo taps, popover title and close, photo cap at 640 px, warm-neutral avatars,
    liked-detail chip, credit thumbnail labels, 16 px trust steps, the sheet's Synthetic badge.
    Rejected: the toast top when the narrow bar has scrolled away (covering the bar's controls is
    worse); the arrow leading a wrapped line (contradicts round 2). Deferred: the landlord trivially
    keeping Nadia in the e2e (its scenario check still applies), the toast over a 640 px card (S5).
  - Round 4: code 0 / 1 / 4; visual 0 / 0 / 11. Fixed: a persona pinned before the menu lists it
    (a sign-up in S5/S6) was dropped for good (a session test fails without the fix); minors fixed:
    a new generation counts as a load without a reset flag, the credit thumbnails' R-IMG-01 wording,
    Held green, the red badge defaults to Locked, the bell edge, the zoom title, Pat's Synthetic
    badge, photo dots, a neutral liked-detail chip, the toast's 2 s clock from the POST. The full
    e2e then showed the toast test failing about 1 in 8: S1's stream folds an action taken within one
    poll of a load's end into the load's last reset message; the test now waits until the window
    shows a first clock move (logged as a known limit).
  - Round 5: code 0 / 0 / 7; visual 0 / 0 / 9: clean. Fixed: toasts cleared on a switch to a
    sign-up option, the photo credit opens in a new tab (a swipe card keeps its state), dimmer
    inactive dots, one back-link style. Deferred: see the PR's list.
- What broke and how it was fixed:
  - A dropped pin was re-pinned before the URL cleared (found by a unit test while building):
    the pin state now records that it was dropped.
  - `?raw` CSS imports are empty under vitest: `test.css.include` lets it read `tokens.css`.
  - jsdom never finishes framer-motion's exit animations, so dismissed toasts stayed mounted:
    vitest sets `MotionGlobalConfig.skipAnimations`; reduced-motion branches use
    `useReducedMotionConfig`, so tests can force them with `MotionConfig`.
  - Large heredocs failed to parse in the Bash tool twice; the edits were written as scripts in the
    scratchpad instead.
- Open questions for the team:
  - S1's stream drops toasts for actions within 0.4 s of a load's end (setup events and news fall
    in one poll). If that ever matters, the stream could report events after the `scenario_loaded`
    event on the load's last message.
  - The design sheet (`?page=design`) ships unlinked; delete it after S9 if unwanted.
- Steering (team writes this): DRAFT: The look (cream and coral, rounded cards, the name Roomr) was
  our decision before the run. Nobody steered during the run (unattended section). [Your answer:
  keep or delete the unlinked design sheet?]
- Verification (team writes this): DRAFT: [fill in] e.g. We tiled three windows at about 640 px and
  checked they read from [distance].


### 2026-12-06 · S5: Subletter window
- Prompt (summary): unattended run of section S5 (web/CLAUDE.md 6.2 and 11): the subletter window in
  full, with its e2e lines (L2, L3, L4, L5, L5b, F1, F10's subletter half, the mouse drag) and the
  match overlay; follow section 10 (branch, plan, build, review loop, PR, merge, logs).
- Plan:
  - Client only; the S1 endpoints already cover every query and service (no API or core change).
  - `src/windows/Subletter/`: `SubletterWindow` (routes the persona: New audience profile form, a
    cast sign-up, the school-email retry, a missing request, then Swipe · Likes you · Matches ·
    Around Boston), `AudienceForm`, `SignUpForm`, `RequestForm`, `VerifyPanel`, `NoMatch` (F10:
    widen, Join waitlist, the Around Boston count), `LikesYou`, `Matches`, `fields` (segmented
    radios).
  - `src/features/swipe/`: `SwipeDeck` (drag, buttons, ← / →, fly-out, held card, top-pick POST),
    `RoomCard`, `UpNext` (FLIP layout animation with ▲ / ▼ moves), `LearningBar`, `SwipeButtons`
    (pass-reason tray), `MatchOverlay` (confetti), `threshold` (pure swipe, tilt, stamp, move and
    opening-photo logic). `features/chat/Chat`, `features/deals/DealCard`, `features/market/AroundBoston`,
    `features/notifications/holdBack` (the overlay window's own match toast).
  - Tests: vitest for the pure logic and every component; Playwright `e2e/s5-subletter.spec.ts` for
    the checklist lines, cross-window timing (Likes you, chat, the F10 alert, the L10 banner, F3), M1's
    subletter steps, and screenshots to `test-results/screens/S5/`.
- What was built or changed (files): the files above; `src/api/client.ts` (subletter, match, chat,
  market and listing calls and keys), `src/format.ts` (money, dates, plurals), `src/windows/RoleWindow.tsx`,
  `src/windows/PersonaCard.tsx` (`compact`), `src/design/Button.tsx` (forwards its ref),
  `src/api/LiveProvider.tsx` (demo values kept on a reset), `NotificationCenter.tsx` (held-back
  kinds), `tests/subletter.test.tsx`, `e2e/s5-subletter.spec.ts`. Decisions in web/CLAUDE.md 14.
- Rule or threshold changes: none. Swipe thresholds from web 5.3 (120 px, a fling, ±15°) live in
  `features/swipe/threshold.ts`.
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/.venv ... pytest -q`): 622 passed, 3 xfailed (the accepted
    coverage cells), 0 failed.
  - API (`pytest -q ../web/api/tests`): 246 passed, 1 skipped (the stream test needs a real server;
    tests/test_stream.py covers it), 0 failed.
  - Client static: typecheck clean; eslint 0 warnings.
  - Client unit (vitest): 129 passed in 9 files.
  - End to end (Playwright, all specs): 25 passed (11 of them S5's).
- Review rounds:
  - Round 1: code 0 / 2 / 7; visual 1 / 1 / 9. Fixed: the sticky Pass / Like bar (with the note and
    hint) covered the card's name, rent and match % at first view (now buttons only, compact persona
    card and learning bar, smaller photo; an e2e check); no banner when the other window made the
    match (now a banner with Open chat / OK, plus the toast; e2e L10); the deal card had no Synthetic
    badges or trust chain (now both, the chain from `GET /api/listings/{id}`); minors fixed: a stale
    deck read could pin the old order's next card, a liked detail outlived its card, Likes you's
    review now holds a copy, keys paused under the overlay, a refused request after sign-up, role
    and text locators instead of CSS classes, Up next contrast and wrapping, smaller Around Boston
    photos and fit number, the non-school-email button style. Rejected: "Held" should be amber
    (S4 decided green, web 14); "This room is available again" belongs in the swipe deck (a swiped
    room never returns to the subletter's own deck: eligibility excludes it, root 11.1; the text is
    on the cancelled deal). Deferred: a toast cap at 640 px, the label over RoomArt while loading,
    the top bar's gap without a bell (S4's shell), Around Boston flagged-room filter.
  - Round 2: code 0 / 0 / 9; visual 0 / 1 / 7. Fixed: at first view the reasons and watch-outs were
    still under the bar (the card now shows them right under the match %, above the dates; the
    deck count moved into the learning bar; the e2e check covers the watch-outs); minors fixed: a
    late like-note default, key repeat, the opening photo frozen per held card, the top-pick POST
    retried after a refusal, a sign-up step that throws still moves the window to the account, the
    paused-deck panel no longer points at Around Boston, one badge per person and room, the busy
    Like button keeps its color, a motion-on confetti test, L5 checks the card on screen, L5b checks
    a source badge. Deferred: the overlay's focus trap (S9), a slim Up next strip below 760 px.
  - Round 3: code 0 / 0 / 5; visual 0 / 0 / 6: clean. Fixed after: the pass tray reset per card,
    the 1280 hint hidden on short windows, a wider Up next column without mid-word breaks, the banner
    baseline kept apart from this window's own matches, `data-listing-id` on the card for L5, ink
    instead of ink-muted on surface-2, the M1 and CF screenshots wait for their state. Deferred:
    hold-back per match id (needs a match id on the stream's events), the coral hover shade.
- What broke and how it was fixed:
  - After a swipe the window pinned the old deck's second room instead of the re-ranked top (found
    by a unit test): the next card now waits for a deck read newer than the swipe and without the
    swiped room.
  - The mouse-drag e2e grabbed a point outside the viewport, then under the sticky top bar: it now
    grabs the photo centered in the window (a drag starts on the photo's tap buttons too).
  - A one-off `timeout` wrapper sent a pytest run to the background; it was rerun in the foreground.
  - React Compiler lint rules rejected a `useCallback` around the commit and a conditional state
    update in an effect; both rewritten.
- Open questions for the team:
  - The stream's events carry no match id, so the overlay window holds back every `match_created`
    toast for 10 s after its own match. Adding the match id to `EventBrief` would make it exact.
  - The Pass reason tray costs a second click per pass on stage; the ← key and a drag skip it.
- Steering (team writes this): DRAFT: We asked for the animated drag-to-swipe card and an Up next
  queue that visibly re-orders, so the audience sees the learning. Nobody steered during the run
  (unattended section).
- Verification (team writes this): DRAFT: [fill in] e.g. We made an audience profile in LIVE, swiped
  8 cards and saw the queue re-order and a "Because you liked..." reason.

### 2026-12-06 · S6: Sublessor window
- Prompt (summary): unattended run of section S6 (web/CLAUDE.md 6.3 and 11): the sublessor window in
  full (sign-up, listing form with the suggested price and the lease, household, status card with the
  trust chain, the audience spotlight with A/B, Swipe subletters, Likes you, matches -> propose ->
  roommates -> sign -> room checked -> outcome), with its e2e lines (L8, L9, L10 both orders, L11,
  F7, F8 Jordan's refusal, F9, M1's sublessor steps) and chat both ways across two contexts within 2 s;
  follow section 10 (branch, plan, build, review loop, PR, merge, logs).
- Plan:
  - Client only; the S1 endpoints cover every query and service the window needs (listings, the
    listing form's landlords and price suggestion, the household deck, Likes you, the spotlight,
    swipes, resend, propose, roommate decisions, sign, room checked, outcome). No core change
    planned (round 3 added one: the status card's text for a room in a deal).
  - `src/windows/Sublessor/`: `SublessorWindow` (routes the persona: a cast sign-up, the school-email
    retry, no listing yet -> the listing form, then the status card, the spotlight, a held review area
    and **Swipe subletters · Likes you · Matches**), `SignUpForm`, `ListingForm` (facts, dates, rent
    with the suggested price, lease on file + lease end, household answers, roommates, landlord,
    **Fill demo values**, **Submit listing**), `StatusCard` (photos, status, headline and next step,
    **Resend**, the three-step `TrustChain`, the listing's details), `Spotlight` (L8-L9, **Swipe on
    this profile**), `ReviewPanel` (the held card with ♥ Like / ✕ Pass), `SubletterDeck` (drag,
    buttons, keys, Up next, top pick), `LikesYou`, a listing picker for a sublessor with several rooms.
  - Shared pieces: `features/people/SubletterCard` (initials art, first name, school, dates, the six
    answers, note, match %, reasons / watch-outs, student step); `features/swipe/DragCard` and a
    generic `UpNext` (extracted from S5's deck); `features/deals/MatchBanner` + `useMatchNews` (the
    banner for a match made in the other window, extracted from the subletter window);
    `features/deals/Matches` (moved from the subletter window; both windows use it); `DealCard` gains
    the sublessor's actions (**Propose sublet**, one **Approve** / **Reject** per roommate, **Sign**,
    **Room checked**, the outcome) and side-aware wording; shared form / list CSS in
    `windows/shared.css`.
  - Tests: vitest `tests/sublessor.test.tsx` for the new components; Playwright
    `e2e/s6-sublessor.spec.ts` for the checklist lines, cross-window timing (the status card after a
    landlord decision, chat both ways, the L10 banners), M1's sublessor steps, screenshots to
    `test-results/screens/S6/`.
  - Changed during review: one core change after all (round 3): `core/queries.py` gives a room in a
    deal the deal's own headline and next step (see below).
- What was built or changed (files): the files above; `src/api/client.ts` (sublessor calls and keys),
  `src/features/swipe/SwipeDeck.{tsx,css}` (grid-cell overlay instead of AnimatePresence popLayout),
  `src/features/swipe/DragCard.tsx` (inert while leaving), `src/features/swipe/UpNext.{tsx,css}`
  (stacked rows for people, an "All synthetic" badge), `src/features/deals/{DealCard,Matches,MatchBanner}`,
  `src/design/{Toast,Badge}.css`, `src/windows/{VerifyPanel.tsx,shared.css}`,
  `src/windows/Subletter/SubletterWindow.tsx` (match news seeded from a fresh read),
  `tests/sublessor.test.tsx` (22 tests), `e2e/s6-sublessor.spec.ts` (10 tests), `demo/core/queries.py`
  (`_deal_status`), `demo/tests/test_seed.py` (`test_S6_status_card_follows_the_deal`). Decisions in
  web/CLAUDE.md 14.
- Rule or threshold changes: none. A room on hold or filled now says the deal's own stage on its
  status card (Streamlit backup too); no rule changed.
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/.venv ... pytest -q`): 623 passed, 3 xfailed (the accepted
    coverage cells), 0 failed.
  - API (`pytest -q ../web/api/tests`): 246 passed, 1 skipped, 0 failed.
  - Client static: typecheck clean; eslint 0 warnings.
  - Client unit (vitest): 151 passed in 10 files.
  - End to end (Playwright, all specs): 35 passed (10 of them S6's); the S6 spec also passed 3 and 2
    times in a row (`--repeat-each`) and its deck test 12 times in a row.
- Review rounds:
  - Round 1: code 0 / 1 / 8; visual 0 / 5 / 11. Fixed: the audience spotlight started below the fold at
    640 px (now above a compact live status card, with an e2e check that the rank and match % are in
    the first 1000 px); Up next names overlapped long school names at 1280 px (stacked rows for people);
    a held review left the deck's own Pass / Like bar on screen (the Swipe tab waits with a note); the
    match banner was off screen (sticky under the top bar; e2e `toBeInViewport`); toasts buried the card
    at 640 px (the two newest only, narrower); Likes you and Matches rows had no Synthetic badge.
    Minors fixed: Acting as refreshes after a listing and a sublessor's school check, "once it's live"
    only for a pending listing, match news seeded from a fresh read, L10 timing from the click, the
    lease upload as a styled button, roommate buttons at the default size, a screenshot after the fade.
    Rejected: "On hold" / "Held" should be amber (S4 decided green, web 14); the Top pick chip is
    brick (it is coral, `--coral`). Deferred: the `listing` URL parameter across loads, the top bar's
    four lines at 640 px (S4's shell), Simulated check badges beside the school badge.
  - Round 2: code 1 / 0 / 6; visual 0 / 1 / 9. Fixed: the F7 e2e locator matched both the deal card and
    the toast (strict mode, 2 of 5 runs); after a swipe from the spotlight the cached deck could still
    show that profile (the review now writes the spotlight, deck and Likes you caches at once; a unit
    test holds the refetch back to prove it); the agreement's 14rem-tall empty hint; Submit listing stays
    busy until the card replaces the form; deck keys pause only under the overlay; school checks keyed
    by generation; Up next "All synthetic". Deferred: the spotlight profile is also the deck's top card
    (the spec pins it above the deck), the gap above Up next at 640 px.
  - Round 3: code 0 / 0 / 6; visual 0 / 1 / 10. Fixed: the status card's next step was a fixed string
    per listing status ("Sign the agreement" after both signed and paid; "Check the room" after the room
    was checked): `core/queries.py` now follows the deal's stage (Python test + M1 e2e); badges keep the
    body font inside headings; a spotlight load error shows a refusal; the match-news comment. Deferred:
    price-suggestion requests per keystroke, the cancelled card's pill, "You liked this profile." after a
    match.
  - Round 4: code 0 / 0 / 4; visual 0 / 0 / 12: clean. Fixed after: the status card follows the deal
    holding the room, not a newer match still waiting (test extended with Jordan's match); the 640 px
    deck screenshot waits for the next card. Deferred: see the PR's list.
- What broke and how it was fixed:
  - The resumed session's F7 e2e expected Maya's room back in Leo's deck; a room he swiped never
    returns to his deck (root 11.1). The test now checks his deck has rooms, his window shows the
    household's decline within 2 s, and the room is live with a household deck again.
  - The deck test failed about half the time: AnimatePresence's popLayout measured the leaving card at
    the 1280 px width, so a resize mid-exit scrolled sideways, and the test read the swipe count from
    the API before the POST returned and matched a count the leaving card alone satisfied. The decks
    now overlay the leaving card in the stack's grid cell (DragCard marks it inert); the test waits for
    the card that isn't leaving and polls the API. 12 runs in a row passed after.
  - Text-mode Python edits on Windows wrote CRLF line endings into four files; they were normalized
    to LF before the next commit.
- Open questions for the team:
  - The spotlight profile is also the top card of A's deck in LIVE_BACKUP (the same person twice on
    screen). The spec pins the spotlight above the deck; hiding it from the deck would change root 11.4.
  - At 640 px B's own deck (L9's second half) is about one screen below the spotlight; the driver
    scrolls once.
- Steering (team writes this): DRAFT: Nobody steered during the run (unattended section). [Your
  answer: is the spotlight profile also being A's top deck card OK?]
- Verification (team writes this): DRAFT: [fill in] e.g. We ran L8-L10 as A and B and chatted both
  ways.

### 2026-12-06 · S7: Landlord window
- Prompt (summary): unattended run of section S7 (web/CLAUDE.md 6.4 and 11): the landlord window in
  full (the account panel with its ownership evidence, the Verify ownership form with upload and
  Fill demo values, the approval queue with both item kinds, the tenant confirmation line and every
  reject reason, the units list), with its e2e lines (L1, L1b, L12, F2, F3 with the clock, F6, F8
  Northline's refusal, F12 fail -> pass -> approve -> in a subletter's deck) and an API test that an
  uploaded file is never retrievable over HTTP; follow section 10 (branch, plan, build, review loop,
  PR, merge, logs).
- Plan:
  - Client mostly; the S1/S2 endpoints cover the window (`/api/landlords/{id}/account`, `/queue`,
    `/units`, the multipart `/ownership`, `/api/landlord-approvals/{id}/listing|subletter`,
    `/api/demo-values` with `ownership` and `samples`). No core change planned.
  - `src/windows/Landlord/`: `LandlordWindow` (persona card, account panel, queue, units),
    `AccountPanel` (verified: the badge and its evidence: document kind, file name, parcel, record
    owner, date, the owner step of the `TrustChain` and the "Simulated check" caption; not verified:
    the reason and next step and the **Verify ownership** form), `OwnershipForm` (document kind,
    owner name as on the document, parcel ID, file upload, **Fill demo values** that fetches the
    sample SVG for the next attempt and attaches it as a File, **Submit for verification**, the
    check result with its badge, reason and next step), `Queue` + `QueueItem` (Listing: photos, facts,
    dates, sublessor, lease on file and lease end, household, the sublessor's own text, the three-step
    chain, "Approving confirms {name} is your current tenant."; Subletter for unit: first name,
    school, badges, their dates and the sublet's with coverage, the six answers, match date, the
    roommates who approved, the chain with the subletter's student step; **Approve**, a reason select
    with every reject reason, **Reject**, a `Refusal` on a refusal; new items animate in), `Units`
    (rows with status pill and deal; background units in a collapsed section).
  - API: `api.landlordAccount/queue/units/submitOwnership/decideListing/decideSubletter` in
    `src/api/client.ts`; an S7 API test that uploads the sample SVG through the endpoint and checks
    that no GET (every route the windows read, the static client, the SPA fallback, traversal paths)
    returns its bytes or names its stored file.
  - Tests: vitest `tests/landlord.test.tsx`; Playwright `e2e/s7-landlord.spec.ts` (L1, L1b, L12, F2,
    F3, F6, F8, F12, cross-window timing within 2 s), screenshots to `test-results/screens/S7/`.
- What was built or changed (files):
  - `web/client/src/windows/Landlord/`: `LandlordWindow.tsx`, `AccountPanel.tsx`, `OwnershipForm.tsx`,
    `Queue.tsx`, `Units.tsx`, `Landlord.css`; `src/windows/RoleWindow.tsx` (routes the landlord role);
    `src/api/client.ts` (landlord calls and keys, `postForm` for the multipart upload);
    `src/design/TrustChain.tsx` (`reasons` prop: the account panel doesn't repeat a failed step's reason).
  - Tests: `web/client/tests/landlord.test.tsx` (14 tests), `web/client/e2e/s7-landlord.spec.ts`
    (7 tests), `web/api/tests/test_landlord_window.py` (the upload is never retrievable over HTTP),
    assertions added to `demo/tests/test_trust.py` and `demo/tests/test_seed.py`.
  - Core (review round 1): `demo/core/config.py` (`TRUST_OWNER_AGREEMENT_LABEL`), `demo/core/trust.py`
    (the owner step names the management agreement), `demo/core/services.py`
    (`SUBLETTER_BUSY_LANDLORD`: the landlord's own next step for F8).
  - Docs: `web/CLAUDE.md` section 14, root `CLAUDE.md` section 22, this entry, `web/PROGRESS.md`.
- Rule or threshold changes: none. Two texts changed (also in the Streamlit backup): the owner step's
  label after a management agreement, and the next step of the landlord's F8 refusal.
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/.venv ... pytest -q`): 623 passed, 3 xfailed (the accepted coverage
    cells), 0 failed.
  - API (`pytest -q ../web/api/tests`): 247 passed, 1 skipped, 0 failed.
  - Client static: typecheck clean; eslint 0 warnings.
  - Client unit (vitest): 165 passed in 11 files.
  - End to end (Playwright, all specs): 42 passed (7 of them S7's: L1 + L1b, L12, F2, F3, F6, F8, F12).
    Cross-window within 2 s: sublessor -> landlord (L12, the request arrives), landlord -> sublessor
    (F2, the rejection), landlord -> subletter (F12, the room in Leo's deck), clock -> landlord (F3).
- Review rounds:
  - Round 1: code 0 blocker / 0 major / 8 minor; visual 0 / 1 / 7. Fixed: the owner step said "deed +
    city record" on accounts verified by a management agreement, contradicting the badge (major: core
    label from `verified_via`, tests in Python and e2e); F8's next step was a subletter's ("Pick
    another match.") -> the landlord's own; Synthetic badge on the sublessor row; Fill demo values off
    while submitting; a "Demo attempt n of 2" line; F3 now shows the 48 h reminder before the expiry;
    the API scan requires 200s; a CSS locator replaced by text; the ownership toast shortened; both
    item kinds styled alike; the refusal full width; two test names. Deferred: toasts that outlive
    their item, a "New" marker in S5's Up next.
  - Round 2: code 0 / 0 / 6; visual 0 / 0 / 12. Clean round (no accepted blocker or major). Fixed
    anyway: the form starts over after a recorded check; a decided item keeps its buttons off until
    the refetch drops it; Submit off while the sample loads; a refusal when the reject reasons can't
    load; the badge amber before any document (red only after a failed check); "(this one fails on
    purpose)" dropped; the due line in ink at 16 px; decisions logged. Deferred (PR body): the
    landlord's third-person notification texts, "Waiting for the landlord" on the landlord's own unit
    row, no line for an expired request, the reject reason not on the unit row, toasts over the 1280 px
    badges, the evidence line's wrap, S5's Up next "New" marker.
- What broke and how it was fixed: a getByText regex missed text after an inline icon (wrapped the
  text in spans); the account panel showed a failed check's reason twice (chain and result box); a
  vitest Response built from a jsdom Blob failed in undici (built it from the string).
- Open questions for the team: should Northline's F3 expiry be announced in the landlord window (today
  it only disappears; Maya and Leo are told)? Should web 3.2's chain label say "ownership document"
  rather than naming the deed?
- Steering (team writes this): DRAFT: Nobody steered during the run (unattended section). [Your
  answers on the F3 expiry notice and the chain label.]
- Verification (team writes this): DRAFT: [fill in] e.g. We ran L1, L1b and F12 in the landlord
  window.

### 2026-12-06 18:15 · S8: Admin window
- Prompt (summary): unattended run of section S8 (web/CLAUDE.md 6.5 and 11): build the admin window
  (Demo Control) on the S1 admin endpoints, with tests, the review loop, the PR and the merge.
- Plan: client only, on the existing `/api/admin/*`, `/api/staff-items/*` and `/api/market/coverage`
  routes. `windows/Admin/`: tabs Demo Control · Staff review · Dashboard · Model card; Demo Control
  = scenario loader (S4) + Live controls (Pick contrast pair, Show ranking before/after swipes with the
  open animation) + Demo clock (+1 day, +72 hours, Deal select, Jump to move-in / move-out with the
  disabled reason) + Switches (ranking mode, force-fail) + Add listing; Staff review with Clear /
  Confirm fraud and Approve / Reject for ownership reviews; Dashboard (metrics, funnel bar chart, the
  setup / this-run / total columns, drop-offs, Market coverage); Model card (comparison table,
  learning-curve line chart, `curve_line` word for word, top-factor bar charts, data notes). One API
  change: the Add listing status carries the room's dates. Vitest per control; e2e L6, L7, L13, L14,
  F4, F5, F10, F11 and M1's jumps.
- What was built or changed (files):
  - Client: `web/client/src/windows/Admin/` (`AdminWindow.tsx`, `LiveControls.tsx`, `DemoClock.tsx`,
    `Switches.tsx` with Add listing, `StaffReview.tsx`, `Dashboard.tsx` with Market coverage,
    `ModelCard.tsx`, `charts.ts`, `useAction.ts`, `DemoControl.css`); `src/api/client.ts` (admin calls
    and keys); `src/api/LiveProvider.tsx` (the model card, market coverage and data notes survive a
    reset's cache drop); `src/windows/fields.tsx` (`Segmented` takes `disabled`); `types.gen.ts`.
  - API: `web/api/schemas.py` / `routes/admin.py` (`AddListingOut.start_date`, `end_date`).
  - Tests: `web/client/tests/admin.test.tsx` (24), `web/client/e2e/s8-admin.spec.ts` (8),
    `web/api/tests/test_routes.py` (the dates); `tests/App.test.tsx` and `e2e/s0-bootstrap.spec.ts`
    now expect "Demo Control" twice (role pill and tab) and the clock text twice (top bar and Demo
    clock): adjusted for the new content, not weakened.
  - Docs: `web/CLAUDE.md` section 14, this entry, `web/PROGRESS.md`.
- Rule or threshold changes: none.
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/.venv ... pytest -q`, in two parts): 623 passed, 3 xfailed (the
    accepted coverage cells), 0 failed.
  - API (`pytest -q ../web/api/tests`): 247 passed, 1 skipped, 0 failed.
  - Client static: typecheck clean; eslint 0 warnings.
  - Client unit (vitest): 189 passed in 12 files.
  - End to end (Playwright, all specs): 50 passed (8 of them S8's). Cross-window within 2 s: admin ->
    sublessor and landlord (L7), subletter -> admin (Demo Control follows the audience's swipes; the
    dashboard's "This run" column, L13), admin -> sublessor (F4 removal), sublessor -> admin and
    subletter (F5 flag and banner), admin -> subletter (F10 alert, F11 rules label), loader ->
    sublessor (L14).
- Review rounds:
  - Round 1: code 0 blocker / 0 major / 7 minor; visual 0 / 1 / 9. Fixed: the comparison table and the
    learning curve both said "Precision@5" but count different likes (major: the table now says
    "Precision@5 (mutual likes)", the curve "precision@5 of subletter likes", with a y-axis title;
    tests). Also: the hybrid line dashed, 14 px chart text, a darker preset-setup bar, round share ticks
    on the factor charts ("share of split gain"), Synthetic badges on the contrast panel, ranking and
    staff review, the contrast facts in ink, the Deal select full width, "The clock is at this time
    now." instead of "Already past" at the exact time, one mode switch at a time, staff items keyed by
    load, e2e waits before screenshots, polling after a jump, the force-fail switch clicked by its label.
  - Round 2: code 0 / 0 / 5; visual 0 / 0 / 13. Clean round. Fixed anyway: two independent Demo Control
    columns (a tall Live controls card no longer pushes the clock down), **Add listing** as the button
    with the room on a line above it, curve colors off the red/green status pair (content blue, hybrid
    terracotta dashed, CF green), move labels at 16 px bold, the switches and Add listing keyed by load,
    "Counted in" for the unit column, the last-crawl date unwrapped, the redated-period note with
    semicolons, the on-Roomr count's wording.
  - Rejected: none.
- What broke and how it was fixed: the loader remounted when the first health read made the scenario
  "ready" (an early click on Load scenario lost its confirm step; it now keeps one place in the tree);
  recharts legend icons are `svg.recharts-surface` too (e2e takes the first); a flagged message's text
  shows in the chat and in a toast (e2e scopes to the Matches panel).
- Open questions for the team: should the ranking rows carry the rent (two Somerville rooms read alike
  from the back row)? It needs one more field on `RankRowOut`.
- Steering (team writes this): DRAFT: Nobody steered during the run (unattended section). [Your
  answer: should the ranking rows show rent?]
- Verification (team writes this): DRAFT: [fill in] e.g. We loaded presets from Demo Control and
  checked the model card never says the hybrid ranks better.

### 2026-12-06 18:30 · S9: Motion and polish
- Prompt (summary): unattended run of section S9 (web/CLAUDE.md 5.3 and 11): finish and tune the
  motion, empty states, favicon and wordmark, focus and keyboard paths, an aria-live region, Presenter
  zoom at 640 px, and measure the swipe-to-next-card round trip; tests, review loop, PR, merge.
- Plan: client only, no API change.
  - Brand: `public/favicon.svg` (the Roomr mark: a house with a heart door on coral) linked from
    `index.html` with a theme color; `design/Wordmark.tsx` (the mark plus "Roomr" in Fraunces) in the
    top bar.
  - Motion: Up next marks rooms new to the queue ("New", S7's deferral) and tints moved rows; a slim
    Up next strip above the card below 760 px, so the re-rank is in view at 640 px (S5's deferral);
    a shared `design/NewRow` enter animation for Likes you (both windows), the Matches list and the
    bell list (queues, staff items and chat already animate); trust chain light-up kept, with a
    motion-on test; the before/after ranking gets a motion-on test (S8's deferral).
  - Copy: friendlier empty-state bodies (titles unchanged: drivers and tests know them), icons where
    missing.
  - Focus and keyboard: a darker focus ring (`--focus`), a "Skip to main content" link, a focus trap in
    the match overlay that returns focus when it closes (S5's deferral), the coral button's hover darker
    instead of lighter (S5's deferral: it read as disabled), hover only on hover-capable pointers.
  - Screen readers: `design/Announcer` (one polite live region per window) announces swipe results in
    both decks ("Liked the room in Allston. Next: ..."), matches included; toasts keep their own polite
    status region. (As built: the two Likes you review areas toast their result and the match overlay
    is a focused dialog, so they add nothing to the log.)
  - Presenter zoom: chart text scales with it (S8's deferral).
  - Tests: vitest for each piece; Playwright `e2e/s9-polish.spec.ts`: every window at 640 px with
    Presenter zoom has no horizontal scroll (screenshots to `test-results/screens/S9/`), keyboard-only
    walks with a visible focus ring on every stop, the announcer after a swipe, and the swipe
    round-trip timing with motion on (numbers logged here).
- What was built or changed (files): client only, no API or core change.
  - Brand: `public/favicon.svg`, `index.html` (favicon, theme color), `design/Wordmark.tsx`, `TopBar`.
  - Motion: `design/NewRow.tsx` (new rows in Likes you, Matches, the bell, staff items, the landlord
    queue), `features/swipe/UpNext.tsx` + `.css` ("New" for 3 s, moved rows flash, ▲ / ▼, the slim
    strip below 760 px), `threshold.ts` (`arrivals`; `rankMoves` counts places among rooms in both
    orders), `SwipeDeck.tsx` and `Sublessor/SubletterDeck.tsx`.
  - Live refresh: `api/LiveProvider.tsx` waits up to `REFRESH_WAIT_MS` for reads on their way.
  - Focus and keyboard: `tokens.css` (`--focus`, one ring, scroll margins under the sticky bars), the
    skip link in `App.tsx`, `MatchOverlay.tsx` (Tab trap on the document, focus back to the Like
    button or the next card's), `Button.css` (darker coral hover, hover-capable pointers only).
  - Screen readers: `design/Announcer.tsx`, `features/swipe/announce.ts`.
  - Copy: empty states in Matches, Likes you (both), Around Boston, Staff review, the landlord queue.
  - Presenter zoom at 640 px: `Tabs.css` (one row), `PersonaCard.css` (compact header), `LearningBar.css`,
    `SwipeDeck.css` (shorter photo, closer panels), `Sublessor.css` (status card stacks), chart text
    (`Admin/charts.ts` `useChartScale`).
  - Badges: a Synthetic badge on the room card's sublessor line and on the subletter's Likes you rows.
  - Tests: `tests/polish.test.tsx`, `tests/refresh.test.tsx`, `tests/tokens.test.ts` (focus ring and
    hover contrast), `tests/subletter.test.tsx` (`rankMoves`), `e2e/s9-polish.spec.ts`; S5's card check
    now counts two Synthetic badges (the room's and its sublessor's).
- Rule or threshold changes: none. `REFRESH_WAIT_MS = 300` (client constant).
- Measured swipe-to-next-card round trip (key press to the next card on top, in the page, 640 px,
  motion on, 8 swipes with the window quiet before each; `S9-swipe.json`):
  - run 1: 143, 127, 115, 114, 140, 255, 138, 103 ms (median 138, max 255); server: swipe POST 13-30 ms,
    deck GET 66-221 ms;
  - run 2: 200, 137, 129, 128, 142, 106, 106, 107 ms (median 129, max 200); swipe 14-25 ms, deck 68-144 ms;
  - run 3 (busier machine): 394, 430, 178, 141, 301, 146, 242, 400 ms (median 301, max 430); deck 76-421 ms;
  - run 4: 124, 107, 115, 115, 136, 102, 95, 89 ms (median 115, max 136); deck 59-145 ms.
  - Before the live-refresh change (swipes back to back): 136-2,370 ms, medians about 570 and 700.
  - Run 5 (final gate): 119, 120, 120, 122, 534, 276, 104, 90 ms (median 120, max 534; one swipe POST
    took 194 ms on the server while the deck reads beside it took up to 554 ms).
  - The claim tested: median of 8 under 500 ms and no round over 1 s (Decisions log).
- Tests run and results (layer: passed/failed counts), final run after the last change:
  - Python core + Streamlit (`demo/.venv ... pytest -q`, in parts): 623 passed, 3 xfailed (the accepted
    coverage cells), 0 failed.
  - API (`pytest -q ../web/api/tests`): 247 passed, 1 skipped, 0 failed.
  - Client static: typecheck clean; eslint 0 warnings.
  - Client unit (vitest): 213 passed in 14 files.
  - End to end (Playwright, all specs, in two parts): 55 passed (5 of them S9's).
- Review rounds:
  - Round 1: code 0 blocker / 3 major / 6 minor; visual 0 / 2 / 11. Fixed: a change arriving while a
    live refresh waited was dropped, so a read that began in between could keep stale data (major; now a
    later change restarts it, the pending timer is cleared on unmount; `tests/refresh.test.tsx` covers
    the three cases); the measured numbers and the S9 decisions were not logged yet (two majors; done);
    at 640 px with Presenter zoom the photo label sat under the sticky swipe bar and the first screen
    showed no match % (two visual majors; tabs on one row, a compact persona header, a shorter photo,
    and an e2e check). Minors fixed: the overlay's Tab trap moved to the document, focus returns to the
    next card's ♥ Like when the deck remounted its buttons, the NewRow test checks the enter animation,
    a fixed sleep and a CSS chart locator replaced, scroll margins under the sticky bar, the sublessor
    line's Synthetic badge, the ranking capture scrolled into view, a focus capture and a strip capture.
  - Round 2: code 0 / 0 / 7; visual 0 / 2 / 5. Fixed: at zoom the card's reasons still sat under the
    swipe bar (major; the panels above sit closer, the learning panel drops its copy at zoom, the photo
    is at most 6 rem; e2e asserts the reasons are above the bar); the sublessor swipe capture was taken
    while the deck loaded (major; the test waits for the spotlight and the deck). Minors fixed: Up next
    moves counted among rooms in both orders (a room that arrives or leaves shifts nobody), ▲ / ▼ glyphs,
    amber downward moves on the admin ranking, the deck's own mode label kept without zoom, the
    sublessor status card stacks at zoom, the overlay finds the Like button by a data attribute, the
    strip captured after the card faded in, Likes you rows badged.
  - Round 3: code 0 / 0 / 7; visual 0 / 0 / 7. Clean round. Fixed anyway: the Likes you row carries the
    room's own badge, the tab focus ring sits inside a scrolling tab row, the trust chain located by its
    role. Logged: watch-outs need a short scroll at zoom.
  - Rejected: hiding the illustrative label on the `RoomArt` placeholder until the photo loads (round 2,
    visual 7): the label stays put so it never jumps, and web 3.4 says it is always visible.
- What broke and how it was fixed: the previous session ran its round 1 reviewers in the background and
  hit the usage limit; this session recovered their reports from the session log. Two of its new refresh
  tests failed: TanStack never cancels a first load with no data (it shares it), so the "still out"
  case now uses a refetch; and a never-settled `act()` scope stalled the next test. S5's card check
  matched two Synthetic badges once the sublessor line got its own (it now counts both). One e2e run of
  the timing test timed out waiting for a quiet window while its page said "No scenario is loaded yet";
  it passed in four later runs and the cause wasn't found (noted for S10's checklist run).
- Open questions for the team: at Presenter zoom on a 640 x 1000 window the watch-outs need a short
  scroll; is that acceptable, or should zoom be used only on wider windows? The sublessor window puts its
  tabs below the spotlight and the status card, so at zoom Swipe subletters / Likes you / Matches are
  about 1,500 px down.
- Deferred minor findings: tests for the empty-state copy and for NewRow inside each list; the sublessor
  deck's announcements and "New" marker untested; `fitsWidth` skips text clipped inside a box that fits;
  real-time sleeps in the refresh tests; CSS selectors inside the motion-sampling script; the landlord's
  keyboard walk runs on an empty queue; the overlay's trap stays on during its 200 ms exit; a long gap
  between the card and the full Up next list; landlord queue items are tall at zoom; ranking rows of
  different heights across the two columns; the Demo clock's jump buttons spread apart; the dashboard's
  "none signed yet" at the big-number size; rent on the ranking rows (S8).
- Steering (team writes this): DRAFT: Nobody steered during the run (unattended section). [Your
  answer: is the short scroll at Presenter zoom on a 640 px window OK?]
- Verification (team writes this): DRAFT: [fill in]

### 2026-12-06 21:00 · S10: Full checklist, demo script, handoff
- Prompt (summary): unattended run of section S10 (Full checklist, demo script, handoff), start mode.
  Follow `web/CLAUDE.md` section 10 for S10 only; decide without asking and log decisions in
  section 14.
- Plan:
  - `web/client/e2e/checklist.spec.ts`: every checklist line in order (L1, L1b, L2-L5, L5b, L6-L14,
    M1, F1-F12) as one test each, the list run twice (round 1, then round 2) against the one e2e
    server, mirroring `demo/tests/test_checklist.py`. Four windows (admin at 1280 px, the three role
    windows at 640 px) stay open for both rounds, as on demo day; each item loads its preset from Demo
    Control's loader with clicks and waits until every window has drawn the new load (a top bar read
    with the new reset generation), with no reload. The API sets up only what an earlier line covers
    through the windows (the Streamlit checklist's rule). Round 1 saves screenshots to
    `test-results/screens/S10`.
  - `web/scripts/start-demo.ps1`: checks the venv, npm and `node_modules` (no installs: offline),
    refuses a busy port with the owning process, builds the client when `dist/index.html` is missing
    or older than any client source, resets to `LIVE` (or `-Scenario`) and starts `web/api/run.py` on
    port 8000; `-Check` starts the server, checks `/api/health` and `/?role=admin`, and stops it, so
    the script can be tested in the foreground.
  - `web/DEMO_SCRIPT.md`: the runbook's tables with the React labels and port 8000, L1b, L5b and F12,
    "say" lines for verification and aggregation, a short Q&A, and the Streamlit fallback.
  - Root `CLAUDE.md`: section 4 (the `web/` layout), 16.1 (L1b as a line), 17 (the checklist spec),
    21 (the React commands); "Docs that need the same change" below.
- What was built or changed (files): `web/client/e2e/checklist.spec.ts` (new);
  `web/client/src/session/url.ts` (`LOAD_SCOPED_PARAMS`, `dropLoadScopedParams`) and
  `web/client/src/api/LiveProvider.tsx` (a load drops them); `web/client/tests/loadScoped.test.tsx`
  (new); `web/scripts/start-demo.ps1` (new); `web/DEMO_SCRIPT.md` (new); root `CLAUDE.md`;
  `web/CLAUDE.md` section 14; `web/PROGRESS.md`; this entry.
- Rule or threshold changes: none. Checklist line L1b is now in root section 16.1 (it was only in
  `web/CLAUDE.md` 3.3).
- Tests run and results (layer: passed/failed counts), the final gate after the last change:
  - Python core + Streamlit (`demo`, `pytest -q`): 623 passed, 3 xfailed (the accepted coverage
    cells), 0 failed.
  - API (`pytest -q ..\web\api\tests`): 248 passed, 1 skipped (the stream route, covered by
    `test_stream.py`), 0 failed.
  - Client static: `npm run typecheck` clean; `npm run lint` 0 warnings.
  - Client unit (`npm test -- --run`): 216 passed in 15 files.
  - End to end: the whole suite in one run (`npx playwright test`), 114 passed in 6.2 min, the
    checklist spec's 59 (both rounds, one server) included. `checklist.spec.ts` alone passed 59 of 59
    in six of its eight full runs on this branch; the other two failed on L12's tab race (under "What
    broke") and on two wrong checks of my own in L6 and F5 (review round 2 log).
  - `start-demo.ps1 -Check` from a fresh `powershell -NoProfile`: passed on a temporary database
    (demo\demo.db untouched), again after touching `src/main.tsx` (rebuilt) and with
    `-Scenario F3_LANDLORD_TIMEOUT`; with a Roomr server already running on demo\demo.db, a normal
    start is refused with the process id. No port was left held.
- Review rounds:
  - Round 1: code 0 blocker / 2 major / 8 minor; visual 0 / 1 / 9. Fixed: `start-demo.ps1 -Check`
    reset the real `demo\demo.db`, and the "port in use" advice (`-Port 8001`) would have started a
    second server that erases the running demo (major; `-Check` runs on a temporary database and
    uploads folder, and a second server is refused); the "Docs that need the same change" list put
    the trust chain in Demo_Brief stage 7, which is the failure presets (major; stage 6 now, F12 added
    to stage 7 and to "Backup presets for Q&A", and the brief's Q&A, setup and troubleshooting lines
    listed); the previous preset's result toasts showed over the next preset for up to 5 s (visual
    major; a load clears the stack except Demo Control's own "Loaded ...", with a unit test and an e2e
    check after every load). Minors fixed: L7 checks A's actual landlord, L5's loop waits for the next
    card, F10 checks the options line, screenshots wait for animations, the spec comment says four
    contexts, a stray space, the Streamlit fallback without `activate`, npm's update check off, a
    failed build serves the previous `dist/`, npm needed only to build. Deferred: the toast stack
    covering content at 640 px, the sticky match banner after the deal moves on, notification toast
    tones by event kind, texts on completed or rejected rooms ("Keep swiping!"), the compact card's
    two-line photo label, sticky bars over the card at 640 x 1000.
  - Round 2: code 2 blocker / 1 major / 6 minor; visual 0 / 0 / 8. The code reviewer's two full runs
    each failed 2 of 59 (mine had passed). Fixed: F5's banner locator also matched Leo's notification
    toast (blocker; scoped to the Matches tab); `load()` didn't wait for each window to act as its new
    persona, and a personas read made mid-load fell back to the first existing person, so in round 2
    L10 the sublessor window liked Quinn as Ava, an opener (blocker, and the major behind it:
    `/api/personas` offers the role windows no default while no scenario is recorded, with an API test
    that fails without it, and `load()` waits for every window's suggested persona). Minors fixed:
    start-demo finds running Roomr and Streamlit servers by command line (any port, even busy) and
    restores `ROOMR_UPLOADS_DIR`; screenshots scroll to the top first; the board notes the known
    mid-load read limit. Two of my own new checks were wrong and were corrected after a failed run:
    L6's columns are each ranking's own top 5 (not one set), and F5's banner sits in the chat, outside
    the deal card. Deferred: an old "Loaded ..." surviving a load started elsewhere; the matching
    `next(...)` mid-load (logged as a known limit); visual minors as in round 1 plus the duplicate
    agreement address across presets (core) and the F6 singular/plural line.
  - Round 3: code 0 / 0 / 9; visual 0 / 0 / 6. Clean round. Fixed anyway: the admin's "Loaded ..."
    checked right after the POST, L3 checks the name list, F12's capture after Approve (the units list
    had not refetched), "**Review** (Leo)" in the script, `npx playwright install chromium` in root
    section 21, `-LiteralPath` in the staleness scan, a Roomr server started with
    `--db demo\demo.db` counts as running. Deferred: an "Acting as" placeholder while no scenario is
    recorded, CSS locators kept from S6/S8 (`:not([inert])`, `.recharts-line`), the same photo on
    neighbouring Around Boston cards, L13's own dashboard capture shows only its item.
  - Rejected: none.
- What broke and how it was fixed: round 1 of the new checklist failed 3 of 29 items for one cause: a
  window kept the previous preset's `tab` (and `match`, `listing`) in its URL after a scenario load,
  so Taylor's window opened F10 on Matches (no "No rooms match yet"), Quinn's opened L14 on another
  tab, and F8's step waited for a tab that a room on hold doesn't have (the spec's own mistake). A
  load now drops those parameters once per load (a reload inside a load keeps them), which also
  settles S6's deferred finding that `listing` and `match` weren't tied to the reset generation. The
  new unit test failed at first only inside `refresh.test.tsx`: S9's never-settled `act()` scope there
  stalls the next test's effects, so it lives in its own file. Later: a checklist run failed L12 once
  (the sublessor's room goes on hold and its window drops its tabs, so the spec now waits for "On
  hold"), and the round 2 reviewer's runs failed F5 and L10 (both fixed in round 2). After round 2,
  the whole e2e suite in one run failed S7's own F12 three times in a row, while S7 alone passed 21 of
  21: Hana's room arrived as the card on top (the full run's timing), and S7's locator for that case
  looked for an `article` named "Swipe card: ...", but the swipe card is a labeled `div`, so only the
  Up next case could ever pass. Fixed in S7's spec and in the checklist (`getByLabel`), recorded in the
  decisions log; then the full suite passed. Two single timing failures in runs of the S0-S9 specs (S9's
  quiet-window wait, S8 L13's 2 s dashboard check) passed on rerun, as S9 recorded before.
- Open questions for the team: none blocking. The scripted rehearsal (M1) and the failure presets work
  from either client; the Streamlit backup has no F12 upload, Around Boston tab or photos.
- Steering (team writes this): DRAFT: We told the run to put demo parity first and polish second
  because the demo is 12-08. Nobody steered during the run (unattended section).
- Verification (team writes this): DRAFT: [fill in] e.g. We ran `start-demo.ps1` from a fresh shell
  and rehearsed [these lines] from `web/DEMO_SCRIPT.md`.

#### Docs that need the same change (the team edits these; S10 does not touch the PDFs or the .docx)
- `docs/Demo_Brief.pdf` (stage numbers as in its "Flow at a glance"):
  - The setup boxes and "30 minutes before": the windows are on port 8000
    (`localhost:8000/?role=...`), started with `web\scripts\start-demo.ps1`; the Streamlit app on
    8501 is the fallback. "If something goes wrong": "Acting as" and the A/B buttons are in the top
    bar, not a sidebar; "The app crashes": restart with `start-demo.ps1 -Scenario LIVE_BACKUP`.
  - Stage 1 (landlord opener): add a row after 1c for L1b, about 10 s: open Northline's verification
    panel ("How this account was verified"). Say: "The landlord itself is verified: deed on file,
    matched to city property records" (R-TRUST-04). Add to 1b's line that approving a listing also
    confirms the sublessor is the current tenant (R-TRUST-05).
  - Stage 3 (swiping): add a row after 3c for L5b, about 15 s: the **Around Boston** tab. Say: "Most
    sublets today are scattered over Craigslist, six university portals, Facebook, Instagram and
    Reddit. We pull them into one place, merge duplicates and run the same scam check, but they're
    unverified, so you can't match with them. We invite them in."
  - Stage 6 (the landlord approves the person), optional: point at the chain of trust on the queue
    item (owner verified, tenant confirmed by owner, student verified).
  - Stage 7 (failure presets): add 7c, `F12_LANDLORD_OWNERSHIP`: Beacon Row's old deed fails (the
    city record lists another owner), the owner's management agreement passes, the badge turns green
    and the blocked listing goes to the queue; **Approve** puts it live. Say: "How do we know the
    landlord owns the apartment? A deed, or the owner's management agreement, matched to city
    property records. A mismatch says exactly why." Also add F12 to "Backup presets for Q&A".
  - "Backup presets for Q&A", F8 row: now "a held room can't be proposed on; the landlord can't
    approve a subletter who already has an approved sublet" (root step 6 decision 1).
  - Stage 8 and the learning-curve line: already listed in root section 22 (the hybrid stays within
    noise of the content model; never "pulls ahead").
  - Q&A, "How would you verify landlords for real?": replace "In the demo it's a verified flag" with
    the two-part check (a deed, or a management agreement signed by the record owner, matched by
    owner name and parcel to city assessing and registry records; simulated offline against a
    fictional table) plus the tenant check (the landlord's listing approval confirms the current
    tenant; a sublet can't run past the lease).
  - Q&A, add the competition question ("The market is crowded; why would anyone list here?"): supply
    is fragmented over Craigslist, university portals, Facebook, Instagram, Reddit and student
    sites; Roomr aggregates its snapshot (983 posts: Craigslist, six portals, the Internet Archive),
    merges cross-posts, flags scam prices, keeps them unverified and invites the posters; Meta
    sources only through partnerships and users pasting a link to their own post, Reddit through its
    official API. Verified two-sided matching stays the product.
  - Room photos are illustrative and labeled "Illustrative photo · not this room" (R-IMG-01), in case
    someone asks whether they are the real rooms.
- `docs/Business_Model_Team_Brief.pdf`: aggregation as a cold-start lever (supply from scattered
  sources shown as unverified listings, with an invite to join and verify); verified two-sided
  matching stays the product and the landlord side stays the moat; the ownership check strengthens
  the trust story.
- Spec sheet (`VGP_Spec_Sheet_Template_v2.docx`):
  - B5: add R-TRUST-04 (ownership verification), R-TRUST-05 (current tenant, lease end) and R-AGG-01
    (Around Boston, display-only and unverified); R-IMG-01 optional (illustrative photos).
  - B8: the React client is the demo (four windows on port 8000, the Streamlit app as the backup); the
    checklist adds L1b, L5b and F12; the property records are a fictional stand-in; the market
    snapshot is frozen (nothing is scraped at runtime).
  - Part C: the checklist test cites `web/client/e2e/checklist.spec.ts` (every line, twice) next to
    `demo/tests/test_checklist.py`; F12 and the RT_OWN / RT_TEN / RT_AGG tests (root section 17).
