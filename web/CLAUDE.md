# web/CLAUDE.md: Roomr React refactor (autonomous build spec)

This file drives an **unattended** rebuild of the demo UI in React. A loop script
(`web/scripts/run-refactor.ps1`) starts one headless Claude Code session per section. Each
session reads this file, does **one** section from start to finish, reviews its own work until it
is clean, merges it to `main`, and records the result in `web/PROGRESS.md`. Nobody is watching,
so read this file in full before you touch anything. The protocol in section 10 is
not optional.

Live demo: **Tuesday 2026-12-08**. Matching everything the demo needs comes first and polish
comes second (section 11).

---

## 0. How this file relates to the root `CLAUDE.md`

The root `CLAUDE.md` (`roomr-sublet-matching/CLAUDE.md`) is the product and domain spec. **It still
applies in full** (domain model, Rule IDs, matching pipeline, models, scenarios, acceptance
checklist), with exactly these overrides for work done under this file:

| Root section | Override for the React work |
|---|---|
| 3: "No custom JavaScript components. Swiping uses large buttons, not drag gestures." | Replaced. The React client is JavaScript/TypeScript. Swiping uses an animated drag gesture **plus** buttons **plus** arrow keys (section 6.3). |
| 5: Stack; "do not add dependencies without asking" | The dependencies in section 4.4 are pre-approved by the team. Anything not listed there: don't add it; find another way with what is listed. |
| 14: The app (Streamlit) | Section 6 of this file replaces root section 14 for the React client. Root 14 still describes the Streamlit backup, which must keep working. |
| 18: "stop for the team's review before starting the next step" | Replaced by the review loop in section 10. The team approved unattended merges to `main`. |
| 19: "wait for an OK if the plan changes anything in this file" / "ask instead of guessing" | No human is present. When something is ambiguous, pick the option that best serves the demo, write it in the Decisions log (section 14) with one line of reasoning, and keep going. If it blocks the section, use the stuck rule (section 10.6). |
| 20: Trace goes to `demo/TRACE.md` | React work logs to `web/TRACE.md` in the same format. |
| 22: "Use 'the app' in the UI" | The product name is **Roomr** (team decision, 2026-12-04). |
| 14.6: "No photos: use a neutral placeholder block" | Replaced for room cards by **illustrative, openly licensed photos**, always labeled as illustrative (section 3.4). People never get photos. |

Everything else in root section 3 stays a **hard constraint** for the React app too:
- No LLM or AI API calls at runtime.
- Fully offline once installed: no CDN fonts or scripts, no map tiles, no analytics. Everything is
  bundled or served by the local API.
- No real people; every user and listing is synthetic and labeled. (Around Boston rooms, R-AGG-01,
  are real posts shown as room facts with no person attached, labeled unverified; root 13.3.)
- No protected traits anywhere.
- No real money, email or SMS.
- No login.
- `data/` and `data-scrape/` are read-only. `demo/data_frozen/` is read-only.

New business rules from the professor's feedback are in section 3 (R-TRUST-04, R-TRUST-05,
R-AGG-01). Add them to the root `CLAUDE.md` rule table in the section that builds them.

---

## 1. Goal and non-goals

**Goal.** A React web app that runs the full demo: all four windows, every line of the root
checklist (section 16: L1–L14, M1, F1–F11), plus the new features in section 3 (F12, L1b, L5b).
It should be faster and much better-looking than the Streamlit version: an animated swipe card,
a visibly re-ranking "Up next" queue, a match celebration, live notices when another window acts,
and a visible chain of trust.

**Architecture (team decision).** A FastAPI server wraps the existing, tested Python code in
`demo/core/` (matching, LightGBM models, rules, services, SQLite). The React client is the only new
UI. The Python business logic stays the single source of truth.

**Non-goals.**
- Do not port matching, CF, LightGBM scoring or rules to TypeScript.
- Do not retrain the models or regenerate `ml/data/`. The features don't change, so the shipped
  models stay valid and the model card stays true.
- Do not delete or break the Streamlit app (`demo/app.py`, `demo/views/`). It is the demo-day
  backup. `demo/tests/` must stay green after every section.
- No deployment, no hosting, no auth. The server binds to `127.0.0.1` only.

---

## 2. Repository layout (new parts)

```
roomr-sublet-matching/
  CLAUDE.md                 root product spec (still applies, section 0)
  demo/                     Python core + Streamlit backup (existing)
    core/                   business logic; extended by S2 and S3 (sections 3.1–3.3)
    assets/
      property_records.csv  NEW (S2): fictional stand-in for city property records
    tests/                  existing pytest suite; extended by S2 and S3
  web/
    CLAUDE.md               this file
    PROGRESS.md             section status board the loop script reads (section 10.1)
    TRACE.md                Part D trace log for the React work (section 13)
    BLOCKED.md              exists only when a section is stuck (section 10.6)
    DEMO_SCRIPT.md          NEW (S10): React version of demo/RUNBOOK.md
    scripts/
      run-refactor.ps1      the unattended loop (section 12)
      start-demo.ps1        NEW (S10): one command to build the client and start the server
      fetch_photos.py       NEW (S11): build-time photo fetcher (section 3.4); never run by the app
    logs/                   per-section session logs (gitignored)
    api/
      requirements.txt      API-only Python deps (installed into demo/.venv)
      server.py             FastAPI app: routes, SSE stream, static client
      run.py                entry point: puts demo/ on sys.path, preloads models, runs uvicorn
      schemas.py            Pydantic response/request models (mirror core dataclasses)
      routes/               one module per area: session, subletter, sublessor, landlord, admin, market
      photos.py             NEW (S11): deterministic photo assignment
      static/photos/        NEW (S11): reviewed, openly licensed photos + manifest.json (committed)
      uploads/              uploaded documents at runtime (gitignored)
      tests/                pytest + FastAPI TestClient
    client/
      package.json  vite.config.ts  tsconfig.json  index.html
      public/samples/       synthetic sample documents (SVG), watermarked
      src/
        main.tsx  App.tsx
        api/                typed client, generated types, SSE hook
        design/             tokens.css, components (Badge, Button, Card, Toast, TrustChain...)
        windows/            Subletter/, Sublessor/, Landlord/, Admin/
        features/           swipe/, chat/, timeline/, market/, verification/
      tests/                vitest unit/component tests
      e2e/                  Playwright specs (four browser contexts)
```

Add to the root `.gitignore`: `web/logs/`, `web/api/uploads/`, `web/client/node_modules/`,
`web/client/test-results/`, `web/client/playwright-report/`. (`dist/` is already ignored; the
client is built locally on demo day.)

---

## 3. New product features (professor feedback, 2026-12-04)

The professor stressed **verification**: how do we know the landlord really owns the apartment,
and that the sublessor is really the current tenant? He also pointed out that the market is
crowded and **fragmented**: sublets are spread over Instagram, Facebook Marketplace and groups,
Reddit, Craigslist, university portals and many small student-built sites. The main product is
still the two-sided, swipe-based matching. These features strengthen the trust story and add a
supply story.

### 3.1 Landlord ownership verification (R-TRUST-04)

**Rule R-TRUST-04.** A landlord account is `verified` only after a simulated two-part ownership
check passes:
1. **Document on file:** a deed, or a management agreement signed by the record owner (for
   property managers), uploaded by the landlord; and
2. **Public-record match:** the owner name and parcel ID the landlord enters from the document
   match a row in the property-records table, which stands in for city assessing and registry
   records.

R-TRUST-01 (a listing goes live only after a verified landlord approves it) now rests on
R-TRUST-04.

**What is simulated, and how we say it.** Nothing is parsed (no OCR, no AI) and nothing goes online.
- The uploaded file is stored only so we can show "Document on file: `<name>`". It is never shown
  to any other role.
- The check compares the typed fields (document kind, owner name, parcel ID) against
  `demo/assets/property_records.csv`.
- Every result carries the "Simulated check" badge and this caption: *"In production: deed or
  management agreement, matched against city property records (assessing and registry of deeds).
  Simulated here, offline."*
- Do **not** use any real registry's name, seal or branding in the UI or the sample documents.

**Data.**
- `demo/assets/property_records.csv`: `parcel_id, address, record_owner, owner_type
  (individual|llc), units`. Hand-made, every value fictional, about 12 rows. The addresses use the
  same fictional style as `services.fictional_address`. It includes:
  - Northline's buildings (record owner "Northline Properties LLC");
  - Harbor Gate's (record owner "Harbor Gate Holdings LLC", managed by Harbor Gate Rentals, which
    passes with a management agreement);
  - one parcel whose record owner is a different fictional LLC from the one Quick Keys claims
    (this is why Quick Keys fails);
  - one parcel for the new F12 landlord.
- New table `ownership_document`: `id, landlord_id, kind (deed|management_agreement), file_name,
  stored_path (nullable), owner_name, parcel_id, uploaded_at, status (pass|fail|pending),
  reason, next_step`.
- `landlord` gains `verified_via` (nullable: `deed`, `management_agreement`) and `verified_at`.
- Bump the schema fingerprint so `reset_db` rebuilds old files (root section 22, step 6
  decision 6).

**Check (`verification.check_landlord_ownership(...)`, pure, root section 10 style).**

| Inputs | Result |
|---|---|
| No document attached | `fail`: "Attach your deed or a management agreement." Next: "Upload a PDF or image (max 5 MB)." |
| Parcel not in the records table | `pending`: "We couldn't find parcel {id} in city records." Next: "Staff will review it within one business day." Opens a staff item of the new kind `ownership_review`. |
| Kind `deed`, owner name matches `record_owner` (case- and punctuation-insensitive, ignoring "LLC"/"Inc") | `pass` |
| Kind `management_agreement`, parcel's `owner_type` is `llc` and the agreement names the record owner | `pass` |
| Name mismatch | `fail`: "The document names {doc_owner}, but city records list {record_owner} as the owner of parcel {id}." Next: "Upload a management agreement signed by {record_owner}, or contact support." |

`services.submit_ownership_document(landlord_user_id, kind, owner_name, parcel_id, file_name,
stored_path)` applies the check. On a pass it sets `account_verified=True` and re-runs the
landlord check on that landlord's `blocked` listings: they go to `pending_landlord` (R-TRUST-01;
reuse `_send_to_landlord`). Every outcome logs an event (`ownership_checked`, payload status and
reason). Staff can **Approve** or **Reject** an `ownership_review` item from the staff queue.
Approve verifies the account the same way a pass does.

**Seeds.**
- Northline and Harbor Gate start verified, with a seeded document row each, so their badge can
  show the evidence.
- Quick Keys starts unverified, with a seeded failed deed (name mismatch). F6 now explains *why* the
  account is unverified.
- New cast landlord for F12: **Beacon Row Realty** (fictional), unverified, no document, one
  listing (`blocked`) from a new fictional sublessor. Add the persona to `seed/cast.py` with
  **Fill demo values** for both attempts: a deed with the wrong owner name, then the management
  agreement.

**New preset `F12_LANDLORD_OWNERSHIP`.** Beacon Row is unverified and its listing is `blocked`.
In the landlord window:
1. Upload the sample deed with the demo values: it fails with the mismatch reason.
2. Upload the sample management agreement: it passes, the badge turns green, and the blocked
   listing moves to the approval queue.
3. **Approve**: it goes live.

Add F12 to `config.SCENARIOS`, to the root `CLAUDE.md` sections 15.4 and 16.2, and to the tests.
The Streamlit backup only needs to load F12 without errors. It doesn't need the upload UI.

**Sample documents.** `web/client/public/samples/deed_SAMPLE.svg` and
`management_agreement_SAMPLE.svg`: plain document layouts with a large diagonal watermark,
"SYNTHETIC SAMPLE · NOT A LEGAL DOCUMENT", fictional names and parcel IDs that match the F12
demo values. **Fill demo values** attaches them: the client fetches the SVG and uploads it as a
File.

**Upload endpoint rules.**
- Accept `application/pdf`, `image/png`, `image/jpeg` and `image/svg+xml`, at most 5 MB.
- Store files under `web/api/uploads/<uuid>.<ext>`, which is never served back to the browser.
- Never execute or render an uploaded SVG. Only the file name is shown.
- A reset (scenario load) deletes the uploads folder's contents.

### 3.2 Tenant confirmation (R-TRUST-05)

**Rule R-TRUST-05.** A sublessor must be the current tenant.
- A listing carries `lease_on_file` (simulated: a lease upload or the demo sample) and
  `lease_end`.
- The listing's sublet end date must be on or before `lease_end`. Otherwise `create_listing`
  refuses: "Your sublet can't run past your lease (ends {lease_end})." Next: "Shorten the
  sublet or update your lease date." (R-UX-01)
- The landlord's listing approval is also the landlord's confirmation that this person is the
  current tenant of the unit. On approval, set `listing.tenant_confirmed_at`.
- Add the reject reason "Not a current tenant of this unit" to the landlord's reason list.
- Pool listings (bulk-loaded, root section 15.2) and cast listings that start live get
  `lease_on_file=True`, a `lease_end` on or after their end date, and `tenant_confirmed_at` set at
  load. They are the starting state; no events are logged for them (root step 6 decision 2).

**The chain of trust (shown everywhere a listing or person is shown).** A compact three-step
`TrustChain` component:

> ✓ Owner verified (deed + city record) → ✓ Tenant confirmed by owner → ✓ Student verified

- On a subletter's room card it shows the landlord step and the tenant step. The sublessor's student
  check is implied by the listing existing.
- On a sublessor's subletter card it shows the student step.
- On the landlord's queue item it shows all three.
- Steps that haven't passed are grey, or red with the reason when they failed.
- Clicking the chain opens a small popover explaining each step and the "Simulated check" caption.

### 3.3 Market aggregation: "Around Boston" (R-AGG-01)

**Why it's in the product.** Supply is scattered over dozens of places. Roomr pulls listings from
those sources into one search and removes cross-post duplicates. It runs the same scam checks on
them and shows them clearly as **unverified**, then invites the poster to join, verify and get
matched. Aggregation solves the marketplace's cold start; verified two-sided matching is still the
product.

**What is real (say exactly this, never more).**
- The team's scrapers (`data-scrape/`) collected **983 listings** on 2026-12-01.
- Sources: **Craigslist Boston** (two searches), **six university off-campus housing portals**
  (Northeastern, BU, Tufts, Boston College, Suffolk, MassArt), and **past listings from the Internet
  Archive**.
- Portal listings are already merged across portals (`source_hosts`), and Craigslist/portal
  cross-posts are flagged (`possible_duplicate_of`).
- The app shows this frozen snapshot. Nothing is scraped at runtime (offline constraint).

**Planned sources (shown as "Planned", never with listings).**
- Reddit (r/boston-area housing communities, via its API)
- Facebook Marketplace and housing groups
- Instagram sublet accounts
- Student-built sublet sites

**Never invent a listing and attribute it to a source we did not scrape.** The Sources panel says
how each planned source would be connected: *"Meta platforms don't allow scraping, so Facebook
and Instagram would come from partnerships and from users pasting a link to their own post;
Reddit through its official API."* That's honest, and it is also a good answer if the professor
asks about scraping legality.

**Rule R-AGG-01.**
- An aggregated listing is shown only as an external, unverified listing.
- It never enters a swipe deck, never matches, and never gets a chat. It has no household and no
  landlord on Roomr.
- It shows room facts only (R-DATA-01): never a URL, title, original description, street address
  or post ID. The card says "Original post on {source} (link hidden in the demo)".
- It runs the R-FLAG-01 price check. A failing room shows a red "Price far below area median:
  possible scam" chip.
- It is ranked only on facts we have.

**Backend (`demo/core/aggregation.py`, pure reads; S3).**
- `external_listings()`:
  - **Which rows:** usable active rows of the frozen snapshot (via `core/snapshot.py`, root
    section 6.1) with a monthly price, minus rows that are in the Roomr pool (`source_listing_id`).
  - **Deduplication:** cross-posts collapse into one entry listing every source (portal host
    names from `source_hosts`; "Craigslist" for Craigslist rows).
  - **Each entry carries:** neighborhood (filled names), ZIP, room type, rent, dates, room facts,
    nearest T station and walk estimate, `seen_date`, its sources, and the price-check result
    (`core/pricing.py`).
  - **Description:** generated (`services.describe_listing`), never the scraped text.
  - Computed once per process (`functools.lru_cache`).
- `external_fit(subletter_id, entry)`: a 0–1 score from only the parts we know. It uses the rule
  score's date-overlap, price-fit and commute-fit parts (root section 11.2), re-weighted to sum
  to 1. Habits are unknown, so they are never scored or guessed (R-ML-02). Label it
  "Fit on dates, price and commute only" and never call it "match %".
- `external_for(subletter_id)`: entries that pass the subletter's hard filters (the eligibility
  rules that don't need a household or landlord: date overlap ≥ `MIN_OVERLAP_FRAC`,
  rent ≤ budget, step-free need), sorted by `external_fit`. Price-flagged entries are kept but
  sorted last.
- `market_coverage()`: rows scraped, active, usable, cross-posts merged, price-flagged, the
  count per source, and the sources registry (live and planned) with last crawl dates.
- `services.invite_external_poster(subletter_id, external_key)` logs `external_invite_sent`
  (R-LOG-01) and is idempotent per (subletter, entry). No contact details exist or are used. The
  card then shows "Invite sent: we'll let you know if they join".

**Where it shows up.**
- Subletter window, a third tab **Around Boston**: "{n} more rooms elsewhere fit your dates and
  budget". It shows cards (not a swipe deck), each with its source badges, an amber
  **"Unverified · not on Roomr"** badge, the fit label, facts, price-check result, "Seen Dec 1,
  2026" and **Ask them to join Roomr**.
- At the end of the swipe deck and in the no-match state (F10): "Nothing left on Roomr right now.
  {n} rooms elsewhere fit: see Around Boston." Section 6.3 covers both.
- Admin **Dashboard**: a **Market coverage** card showing the scraped totals, cross-posts merged,
  scams caught by the price check, and a Sources table (live and planned). It also counts
  `external_invite_sent`.
- Demo line **L5b** (about 15 seconds, after L5): open **Around Boston**. "Most sublets today are
  scattered over Craigslist, six university portals, Facebook, Instagram and Reddit. We pull
  them into one place, merge duplicates and run the same scam check, but they're unverified, so
  you can't match with them. We invite them in."
- Demo line **L1b** (about 10 seconds, after L1): in the landlord window, open Northline's
  verification panel. "The landlord itself is verified: deed on file, matched to city property
  records."

### 3.4 Illustrative photos (R-IMG-01)

Swipe cards look far better with photos, so room cards get them. Three sources were considered
and two rejected (team decision, 2026-12-04):

- **Rejected: scraping the listings' own photos.**
  - They belong to the posters and often show their belongings or people.
  - Craigslist's terms prohibit copying them.
  - The repo is public.
  - `data-scrape/` is read-only and belongs to the data teammate.
- **Rejected: Google Maps / Street View / Places photos.**
  - They need an API key, billing and internet at demo time, which breaks the offline rule.
  - Google's terms don't allow storing that imagery to show later.
  - A Street View image of the actual building would reveal the address that R-DATA-01 and
    R-PRIV-01 keep hidden.
- **Chosen: openly licensed photos, fetched once at build time and committed with their credits.**

**Rule R-IMG-01.**
- **Every photo is illustrative, never claimed to be the listing.** The image carries a
  small, always-visible label: "Illustrative photo · not this room" ("Illustrative photo of
  {neighborhood}" on a neighborhood photo). Its alt text says the same.
- **Licenses:** only CC0, Public Domain Mark, CC BY or CC BY-SA. Never NC, never ND, never
  unknown.
- **Credits:** each photo's author, license, license URL and source page are stored and shown on
  a **Photo credits** page (link in every window's footer, and from each photo's ⓘ). That
  satisfies BY / BY-SA attribution.
- **No people.** No photo shows a person, a face, a reflection of a person or a photo of a person.
  Users (subletters and sublessors) never get photos: cards for people keep initials art, because
  a stock face on a synthetic person would present a real person as our user (root section 3, no
  real people).
- **No identifying details:** no readable house numbers, street signs with numbers, license
  plates, logos, brand names or watermarks.
- **Offline:** the app serves the committed files. Nothing is fetched at runtime.

**Fetching (build time only): `web/scripts/fetch_photos.py`.** Use Python's standard library
(`urllib`, `json`) only; Pillow isn't needed.
- **Sources** (both work without an API key):
  - **Wikimedia Commons** API: search in a category or by keyword, and read `extmetadata` for
    `LicenseShortName`, `Artist`, `LicenseUrl`, `AttributionRequired`. Download the server-made
    thumbnail at 900 px wide (`iiurlwidth=900`), so no resizing library is needed.
  - **Openverse** API (`api.openverse.org/v1/images/`): filter `license=cc0,pdm,by,by-sa` and
    `extension=jpg`, then download at a similar size.
- **User-Agent:** a generic, descriptive one (`RoomrDemoPhotoFetcher/1.0 (student class
  project; offline demo)`). Never the user's name or email (privacy rule, section 8).
- **Pacing:** wait at least 1 s between requests. Retry a failure once, then skip that file.
- **Targets:**
  - about **30 bedrooms**: plain, residential, apartment-like rooms (no hotel rooms, no dorm
    bunk rows, no luxury penthouses);
  - about **12 common spaces** (kitchen or living room);
  - one street-level photo for each of the **20 most common neighborhoods in the pool** (for
    example Allston, Brighton, Mission Hill, Fenway, Back Bay, South End, Jamaica Plain,
    Somerville, Cambridge, Brookline). Use each place's Wikimedia Commons category; houses and
    streets, not landmarks.
  - Store each file as `web/api/static/photos/<kind>/<slug>.jpg`, at most about 250 KB, with
    about 8 MB in total.
- **Manifest: `web/api/static/photos/manifest.json`.** One entry per file with `file, kind
  (bedroom|common|neighborhood), neighborhood (for kind neighborhood), title, author, license,
  license_url, source_url, fetched_at, reviewed (bool), sha256`.
- **Human-style review:** the agent opens every downloaded image (Read tool on the file) and
  rejects any that break R-IMG-01 or look wrong for a Boston student sublet (people, text,
  hotel-like, palm trees, low quality, cluttered personal items). Delete rejected files and drop
  their manifest entries. Only `reviewed: true` entries ship. Log the rejected count and the
  reasons in TRACE.
- **If the network or the sources fail,** the cards keep the `RoomArt` placeholder (section
  5.2). Log it, and the section still completes; photos are an enhancement, not a demo line.

**Assigning photos (server side, `web/api/photos.py`).** The assignment is deterministic, so a
room looks the same in every window and after every reload:
- **Room photo:** `bedroom[stable_hash(listing_id) % n]`. The hash is a SHA-256 of the id, not
  Python's `hash()`, which changes between runs. When it lands on the same photo as the previous
  card in the deck, take the next one.
- **Common-space photo:** `common[stable_hash(listing_id, "common") % m]`.
- **Neighborhood photo:** the photo whose `neighborhood` matches the listing's filled
  neighborhood, if one exists.
- Every listing view and external-listing view returns `photos: [{url, kind, label, credit_id}]`,
  ordered room, common, neighborhood.
- `GET /api/photos/<path>` serves only files listed in the manifest. `GET /api/photo-credits`
  returns the manifest for the credits page.

**Showing photos (`PhotoGallery`, section 5.2).**
- The top of every room card (subletter deck, Likes you review, matches, landlord queue,
  sublessor status card, Around Boston) is a photo carousel.
- Tap the left or right half to move between photos. Small progress dots sit at the top. The
  illustrative label is always visible, bottom-left, on a translucent cream chip.
- Images lazy-load with a `RoomArt` placeholder underneath, so the layout never jumps, and a
  failed image falls back to `RoomArt`.
- Dragging the swipe card works anywhere on it. A tap (movement under 8 px) on the photo changes
  the photo; a drag swipes.

---

## 4. Architecture

### 4.1 Server (`web/api/`)
- **Entry point:**
  - `web/api/run.py` puts `demo/` on `sys.path` (the core imports as top-level `core`, `seed`,
    `ml`) and calls `services.ensure_database()`.
  - It **preloads the models and the CF counts once** at startup (the Streamlit version paid
    about 20 s on its first window), then runs uvicorn on `127.0.0.1:8000`.
  - Paths in `core/config.py` are absolute (`DEMO_DIR`), so the working directory doesn't matter.
    Confirm that before you rely on it.
- **Routes call only `core/queries.py` (reads) and `core/services.py` (writes),** the same split as
  root section 19:
  - GET handlers never write. Port the write guard idea from `demo/tests/windows.py` into an API
    test that calls every GET endpoint and asserts no INSERT/UPDATE/DELETE happened.
  - POST handlers each call exactly one service.
- **Result shape.**
  - Every POST returns `{ok: true, message, data?}` or `{ok: false, message, next_step}` (from
    `services.Result`, R-UX-01), with HTTP 200 for a business refusal.
  - Use 4xx only for malformed requests (bad ids, wrong types).
  - Never let a Python exception reach the client as a bare 500 without a message. A global
    handler returns `{ok:false, message:"Something went wrong on our side.", next_step:"Try
    again, or reload the window."}` and logs the traceback to the console.
  - While a scenario load rebuilds the database, an API read answers 503 `{ok:false, message:"A
    scenario is loading right now.", next_step, detail:{loading:true}}` with `Retry-After: 1`, and the
    client retries it quietly (`retryRead`); health, the live stream, its signature and the photos stay
    open. Writes keep their 200 refusal. (Added after S10; see the decisions log, 2026-12-07.)
- **Shared types.**
  - Pydantic models in `schemas.py` mirror the dataclasses in `core/queries.py`.
  - Generate TypeScript types from `/openapi.json` with `openapi-typescript`, into
    `web/client/src/api/types.gen.ts` (npm script `gen:types`, run in every section that changes
    the API).
- **Live sync (SSE).**
  - `GET /api/stream` is a `text/event-stream` response.
  - A background task polls `queries.change_signature()` every 400 ms and pushes the signature
    whenever it changes, plus a heartbeat every 15 s.
  - Each client reconnects automatically (EventSource) and invalidates its React Query cache when
    the signature changes, so other windows follow within about 1 s (requirement: under 2 s).
  - Event payloads may include the newest events' kinds and notify lists, so a client can show
    toasts for notifications addressed to its persona (`queries.notifications`).
- **Static client.** In production, the server serves `web/client/dist/` at `/`, with SPA fallback
  for `/?role=...`. In development, Vite runs on 5173 and proxies `/api` to 8000.
- **Concurrency.** Services already take SQLite's write lock (`session_scope(write=True)`). Run
  uvicorn with **one worker**. Run blocking core calls in the threadpool (plain `def` handlers do
  that in FastAPI).
- **Model fallback (R-ML-01).** If the models fail to load at startup, the server still starts. The
  ranking falls back to the rule score, and the top bar says "rules (model unavailable)".

### 4.2 Client (`web/client/`)
- Vite + React 18 + TypeScript (strict). TanStack Query handles server state; it has no other
  global store. Local UI state stays in components.
- **Role and persona.**
  - The role comes from the URL (`?role=subletter|sublessor|landlord|admin`). An optional `&as=<id>`
    pins a persona; the "Acting as" menu writes it to the URL.
  - With no `as`, the window follows the scenario's suggested persona (`queries.personas`,
    `option_for_suggestion`), as in root section 14.1, including `signup:<persona>` and
    `new_audience`.
  - Each window keeps its own persona. A reload returns to the same state, because everything
    lives in the database or the URL.
- **Form drafts** live in component state. They survive live refreshes (cache invalidation
  re-renders but doesn't remount forms).
- **The card being acted on is held in place:** when the deck re-ranks under a refresh, the card on
  top doesn't change while a drag or detail-like is in progress. The "Up next" queue animates its
  new order around it.

### 4.3 Ports and URLs
- Demo day: `http://localhost:8000/?role=landlord` (and subletter, sublessor, admin).
- Dev: `http://localhost:5173/?role=...`.

### 4.4 Pre-approved dependencies (exactly these; pin exact versions on install)

**Python** (`web/api/requirements.txt`, installed into `demo/.venv`):
- `fastapi`
- `uvicorn`
- `python-multipart` (uploads)
- `httpx` (TestClient)

Leave `demo/requirements.txt` unchanged.

**npm** (`web/client/package.json`):
- runtime: `react`, `react-dom`, `@tanstack/react-query`, `framer-motion`, `lucide-react`,
  `recharts`, `canvas-confetti`, `@fontsource-variable/fraunces`, `@fontsource-variable/inter`
- dev: `vite`, `@vitejs/plugin-react`, `typescript`, `@types/react`, `@types/react-dom`,
  `@types/canvas-confetti`, `vitest`, `jsdom`, `@testing-library/react`,
  `@testing-library/user-event`, `@testing-library/jest-dom`, `@playwright/test`,
  `openapi-typescript`, `eslint`, `typescript-eslint`, `eslint-plugin-react-hooks`, `@eslint/js`,
  `globals`

Styling is plain CSS with custom properties (CSS modules or one global stylesheet plus component
files). No Tailwind, no component library.

Install Playwright's Chromium once (`npx playwright install chromium`); installing needs the
network, but running doesn't.

---

## 5. Design system: warm and friendly

### 5.1 Tokens (`src/design/tokens.css`)

| Token | Value | Use |
|---|---|---|
| `--bg` | `#FBF6EF` (cream) | page |
| `--surface` | `#FFFFFF` | cards |
| `--surface-2` | `#F4ECE2` | wells, chips |
| `--ink` | `#2B2320` | text |
| `--ink-muted` | `#7A6A62` | secondary text |
| `--coral` | `#E8735A` | primary actions, Like, brand |
| `--terracotta` | `#C4553B` | pressed/hover primary, headings accent |
| `--sage` | `#5E9B6E` | pass/verified/success (green) |
| `--amber` | `#E0A23A` | pending/warning/watch-outs |
| `--brick` | `#C8443A` | fail/refusal/flags (red) |
| `--sky` | `#5B8DB8` | the CF learning bar (the runbook calls it "the blue bar") and info |
| `--radius-card` | `24px` | |
| `--radius-pill` | `999px` | buttons, chips |
| `--shadow-card` | `0 10px 30px rgba(43,35,32,.10), 0 2px 6px rgba(43,35,32,.06)` | |

- **Type:** Fraunces (variable) for headings, the match % and the wordmark; Inter (variable) for
  everything else. Both come from `@fontsource`, so they work offline.
- **Contrast:** every text/background pair is at least WCAG AA. Test the coral button text: use
  `--ink` or white, whichever passes.
- **Status colors are the same in every window:** green = pass/verified, amber = pending/warning,
  red = fail/refused, sky = learning/info.

### 5.2 Components (`src/design/`)
- **Basics:** `Button` (primary/secondary/ghost/danger, pill, large variant for swipe actions),
  `Badge` (Synthetic, "Synthetic · real room facts", Simulated check, Verified, Unverified · not on
  Roomr, source badges, status), `Chip` (reasons in sage, watch-outs in amber, flags in brick),
  `Card`.
- **Feedback:** `Toast` (stack top-right, auto-dismiss 5 s), `Refusal` (red panel: what happened
  plus the next step, R-UX-01), `TrustChain` (section 3.2), `Timeline` (match status steps),
  `EmptyState`.
- **Layout:** `TopBar` (wordmark "Roomr", role pill, "Acting as" menu, Scenario, demo clock,
  "Ranked by: …"), `Tabs` (keyed; the open tab survives refreshes).
- **Photos (section 3.4).** `PhotoGallery`: the carousel on room cards, always labeled
  illustrative, with credits. Under it and as its fallback, `RoomArt`: a soft gradient picked from
  a hash of the neighborhood, a simple line-art house or door icon (lucide), and the neighborhood
  name in Fraunces. People cards use initials art only, never a photo.
- **Footer:** a slim footer in every window with **Photo credits** and "All users and listings
  are synthetic".
- **Readability from the back row (root 14.6):**
  - match % at least 64 px;
  - reasons at least 18 px;
  - swipe buttons at least 64 px tall;
  - the card at least 420 px wide on a third of a 1920 px screen.
  - A **Presenter zoom** toggle in the top bar scales the root font size by 1.25.
- **Narrow windows:** the three role windows sit side by side at about 640 px each. Design for
  that width first. Below 760 px the "Up next" queue moves under the card.

### 5.3 Motion (framer-motion)
Every animation respects `prefers-reduced-motion` (fades instead of movement) and never blocks
input for more than 400 ms.

- **Swipe card drag:**
  - The card follows the pointer and rotates up to ±15°.
  - A "LIKE" stamp (coral) or "PASS" stamp (ink) fades in with the drag distance.
  - Releasing past 120 px, or with a fast fling, commits the swipe. A shorter release springs back.
  - On commit the card flies off-screen (about 300 ms) and the next card scales up from 0.95.
  - The swipe request is sent on commit. If the server refuses, the card springs back and the
    `Refusal` shows.
- **Buttons and keys:** ✕ Pass / ♥ Like buttons and the ← / → keys animate the same fly-out.
- **Up next queue (the key "it's learning" visual):**
  - Beside the card, the next 5 cards sit in a compact list (neighborhood, rent, match %).
  - After every swipe the server re-ranks. The list re-orders with layout animations (FLIP), and
    each moved row briefly shows ▲/▼ and how many places it moved.
  - This is what the narrator points at for "watch the order change".
- **Learning bar:** "Learning from your swipes: n" and the CF weight `w = n/(n+10)` as a sky bar
  that animates its width. A "Because you liked the room in …" reason fades in with a sky accent
  the first time it appears.
- **It's a match:** a full-window overlay with the two parties' initials in circles sliding
  together, the "It's a match!" title in Fraunces, a short `canvas-confetti` burst in coral and
  sage, and the buttons **Open chat** and **Keep swiping**. It shows in the window that made the
  match. The other window gets a banner and toast (root step 7 decision 4).
- **Live notices:** when the SSE stream brings a notification for this persona, or a change in a
  panel this window shows (new queue item, new like, new message), a toast slides in ("Northline
  approved your listing", "Avery liked your room"). New rows in queues and chat animate in.
- **Trust chain:** on first view, the steps light up left to right (about 150 ms apart). A newly
  passed step pulses once.

---

## 6. Windows (replaces root section 14 for the React client)

Every behavior below already exists as a service or query in `demo/core/`. Find it and use it;
don't re-implement logic in the client or the API. Button labels match the root checklist and
`demo/RUNBOOK.md` exactly (drivers have rehearsed them). Every preset form has **Fill demo
values**.

### 6.1 Every window
- **Top bar** (section 5.2): Scenario name, demo-clock time, ranking mode label. While no
  scenario is recorded: "No scenario is loaded yet, or one is loading right now."
- **Acting as** menu per window, defaulting to the suggested persona (section 4.2). In the
  sublessor window, when a contrast pair exists: **View as strong match (A)** and **View as weak
  match (B)** buttons, always visible.
- **Synthetic badges** everywhere a user or listing appears (R-DATA-02).
- **Notifications:** toasts plus a bell with the latest 20 (`queries.notifications`).

### 6.2 Subletter window
- **New audience profile** (L2–L3, root section 7):
  - **Name** chips from `AUDIENCE_NAMES` (not typed). **Email**, prefilled `audience.demo@bu.edu`,
    with **Use a non-school email (shows the failed check)**.
  - **Period** as three large segmented options. **Budget** slider $1,000–$2,200 in $50 steps,
    with a big live number.
  - **Work area** select. **The six habits** as segmented controls. **Furnished**
    (yes/no/any) and **Private bath preferred**.
  - **Create profile**. A failed check shows a red badge, "Simulated check failed: use a school
    email. 2 tries left.", and **Check my school email**. A pass shows a green badge and the
    profile is labeled Synthetic.
- **Sign-up form** for cast personas (MAIN, F1) with **Fill demo values** → **Sign up**.
- **Tabs: Swipe · Likes you · Matches · Around Boston.**
- **Swipe** (L4, L5, root 11.4, section 5.3):
  - The card shows: the `PhotoGallery` (section 3.4), neighborhood, rent, dates (marked "dates set for the demo" when
    `dates_adjusted`), the big match %, 2–3 sage reasons, 1–2 amber watch-outs, and the partial
    overlap warning.
  - Also: the `TrustChain`, "Synthetic · real room facts", the top-pick highlight, and fact chips
    the user can like ("♥ this detail") with an optional note (≤ 140 chars).
  - Pass opens optional reason chips (too far / too expensive / wrong dates / roommates / other)
    that can be skipped.
  - Around the card: the learning bar, the ranking-mode label, and the Up next queue.
  - End of deck: an empty state linking to Around Boston (section 3.3).
- **Likes you:** sublessors who liked this profile → **Review** opens their card in a held area →
  **♥ Like** / **✕ Pass**.
- **Matches:** list → chat (`st.chat_message` equivalent: bubbles, sender initials, timestamps).
  - A flagged message shows the warning banner on the recipient's side: "Only deposits paid here
    are protected. Never pay outside the platform."
  - The match `Timeline`; agreement card with **Sign** and **Pay first month + deposit
    (simulated)** → "Held"; **Confirm move-in**; the outcome question.
  - The fictional address shows only on the signed agreement (R-PRIV-01).
- **No-match state (F10):** "No rooms match yet", with options to widen the budget or commute,
  **Join waitlist**, and the Around Boston count. A waitlist alert arrives as a toast and in the
  bell.
- **Around Boston** (section 3.3).
- F3: "This room is available again" where the room comes back.

### 6.3 Sublessor window
- **Sign-up**, then **create listing**:
  - facts, dates, rent with the suggested price (R-PRICE-01: advice only);
  - **lease on file** (upload or **Fill demo values** sample) and lease end date (R-TRUST-05);
  - household answers and roommate first names;
  - **Submit listing**.
- **Status card:** pending / live / blocked (with reason) / rejected (with reason) / no response
  with **Resend**, plus the `TrustChain` for this listing.
- **Tabs: Swipe subletters · Likes you · Matches.**
- **Audience spotlight** (L8–L9, root 11.4), pinned above the deck when an audience profile exists:
  - the profile's match %, its rank ("Ranked #3 of 52 for this room"), and its reasons or
    watch-outs (household-side only, R-PRIV-01);
  - **Swipe on this profile** moves it into the held area for **♥ Like** / **✕ Pass**.
- **Swipe subletters:** the same card style for subletters: initials art, first name, school,
  dates, the six answers as chips, the note if any, match %, reasons/watch-outs, the student
  verified step. Swipe and Up next animations as in 5.3.
- **Likes you:** sorted by match score; **Review** → **♥ Like** / **✕ Pass**.
- **Matches → chat** → **Propose sublet** → roommate approvals (one **Approve** / **Reject**
  per roommate, the chips turning green) → agreement **Sign** → **Room checked** at move-out → the
  outcome question.
- Refusals for F8 ("This room is on hold"), shown with the `Refusal` component.

### 6.4 Landlord window
- **Account panel** with the ownership-verification badge and its evidence (section 3.1):
  - verified: "Ownership verified · deed + city record (simulated)", document kind, file name,
    parcel, record owner, date;
  - not verified: the **Verify ownership** form (document kind, owner name as on the document,
    parcel ID, file upload, **Fill demo values**, **Submit for verification**) and the result
    with its reason and next step. Explain with the `TrustChain`.
- **Approval queue** with two kinds of item (root 14.4, step 8 decision 4):
  - **Listing**: room facts, the sublessor's first name, lease on file and lease end, and "Approving
    confirms {name} is your current tenant."
  - **Subletter for unit**: first name, school, badges, dates and coverage, the six answers,
    match date, the roommates who approved; no email, budget, work area, commute or note
    (R-PRIV-01).
  - **Approve**, or a reason select (lease doesn't allow subletting / unit not available /
    subletter doesn't meet requirements / not a current tenant of this unit / other) → **Reject**.
  - New items animate in.
- **Units** with their current deals. Harbor Gate's background units go in a collapsed section.

### 6.5 Admin window (Demo Control)
Tabs: **Demo Control · Staff review · Dashboard · Model card**.
- **Scenario loader:** select (from `config.SCENARIOS`, with descriptions) → **Load scenario** →
  confirm **Yes, erase and load**.
- **Live controls:**
  - **Pick contrast pair**: "A: {name}, {x}% · B: {name}, {y}%", plus a warning when the gap is
    small.
  - **Show ranking before/after swipes**: two columns, top 5 at 0 swipes (content only) vs. now,
    for the same rooms, with "▲ was #10" movement and the caption counting rooms already swiped.
    The rows animate from left-column order to right-column order on open.
- **Demo clock:** current time; **+1 day**, **+72 hours**, **Jump to move-in**, **Jump to
  move-out** for the deal picked in the Deal select. Move-out stays disabled, with the reason, until
  move-in is confirmed.
- **Switches:** ranking mode (hybrid / content / rules); force the student check to fail.
- **Add listing** (F10 helper, once per load).
- **Staff review:** flagged listings, messages, like notes, and **ownership reviews** (new). Each
  shows its reasons with **Clear** / **Confirm fraud** (or **Approve** / **Reject** for
  ownership).
- **Dashboard** (events only, R-LOG-01, `queries.dashboard`):
  - the existing metrics, the funnel as a horizontal bar chart, the drop-off reasons, and the two
    columns (preset setup / this run);
  - plus the **Market coverage** card (section 3.3).
- **Model card** (`queries.model_card`, `queries.data_notes`):
  - data source (synthetic), row counts, the comparison table, the learning curve (recharts line
    chart, content / CF / hybrid at k = 0, 5, 10, 15);
  - the one-line curve summary from `queries.curve_line` (**never** claim the hybrid ranks better,
    root 12.5), top factors (bar chart), and the data notes.

---

## 7. Testing

Every section ends with **all** of these green. Run them; never assume.

| Layer | Command (Windows, from repo root) | What |
|---|---|---|
| Python core + Streamlit | `cd demo; .venv\Scripts\python -m pytest -q` | the existing suite (including `test_TC_LIVE_01_coverage` and `test_checklist`) plus the new tests from S2/S3 |
| API | `cd demo; .venv\Scripts\python -m pytest -q ..\web\api\tests` | every endpoint, refusal shapes, the GET write guard, SSE delivers a change within 2 s, uploads (type/size limits, never served back) |
| Client static | `cd web\client; npm run typecheck; npm run lint` | `tsc --noEmit` strict, eslint with zero warnings |
| Client unit | `cd web\client; npm test -- --run` | vitest + Testing Library: components, hooks, the swipe threshold logic, reduced-motion paths |
| End to end | `cd web\client; npx playwright test` | Playwright starts the API (fresh database per spec file via the scenario loader) and the built client, opens up to four browser contexts (one per role) and walks checklist lines through real clicks |

**Rules for tests.**
- Test names carry the checklist or rule ID (`L5 swipe re-ranks the queue`,
  `RT_OWN_01 ownership mismatch fails with next step`), so the spec sheet can cite them.
- **Never** weaken, skip or delete an existing test to get green. If an existing test is truly
  wrong, fix it, and record why in TRACE and the Decisions log.
- **Cross-window timing:** at least one e2e test per window type asserts that an action in
  window X appears in window Y within 2 s, with no reload.
- **E2E stability:** use role/label/text locators, not CSS paths. No fixed sleeps; use `expect`
  with timeouts. Disable animations in e2e with `prefers-reduced-motion: reduce` emulation,
  **except** one test that drags the swipe card with the mouse.
- **Visual check:** each UI section's Playwright run saves full-page screenshots of every window
  state it touches to `web/client/test-results/screens/<section>/`. The reviewer reads them as
  images (section 10.4).

**New Python tests (S2/S3) in `demo/tests/`:**
- `test_RT_OWN_01_ownership_check`: every row of the check table in 3.1.
- `test_RT_OWN_02_ownership_unblocks`: a pass moves blocked listings to `pending_landlord`.
- `test_RT_OWN_03_staff_review`.
- `test_RT_TEN_01_lease_end`.
- `test_RT_TEN_02_tenant_confirmed_on_approval`.
- `test_RT_AGG_01_external_listings`: no identifiers (reuse the R-DATA-01 field list), no pool
  rooms, cross-posts merged, price flag present on the known scam-priced rows.
- `test_RT_AGG_02_external_fit_uses_known_facts_only`.
- `test_RT_AGG_03_invite_idempotent`.
- `test_scenarios_load` extended for F12.

---

## 8. Hard rules for the agent

- **Git:**
  - Never commit to `main` directly. Never force-push. Never rewrite published history. Never
    `git reset --hard` on a branch that has a PR.
  - Never commit `demo/demo.db*`, `ml/data/`, `demo/data_frozen/*`, `web/api/uploads/`,
    `web/logs/`, `node_modules/`, `.env*` or any secret.
  - Commit messages are conventional (`feat(web): …`, `fix(api): …`, `test(e2e): …`) and end with
    `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. PR bodies end with
    `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- **Don't touch:** `data/`, `data-scrape/`, `demo/data_frozen/`, `demo/ml/` (no retraining),
  `demo/models/`.
- **Privacy:** never put the user's name, email or other personal details into anything sent to
  an outside service. The repo is public: never commit scraped addresses, URLs or post text.
- **Logging:** never fill in the **Steering** or **Verification** lines in any TRACE entry. They
  are for the team.
- **Scope:** stay inside the current section. If you notice a bug outside it, note it in
  `PROGRESS.md` (Notes column) and the Decisions log. Fix it only if it blocks your section.
- **Foreground only (headless sessions).**
  - A `claude -p` session ends the moment you end your turn, and its background tasks are killed.
    S0's first session lost a test run and two reviewers this way (2026-12-04).
  - Never use `run_in_background` on Bash or Agent calls, and never end a turn to wait for one.
    Run tests in the foreground (timeout up to 600000 ms; split a longer suite into parts) and
    reviewers in the foreground. Two reviewers go in one message, so they run in parallel and you
    still wait for both.
- **Environment:**
  - Windows. Use PowerShell or Git Bash syntax correctly (no `&&` in PowerShell 5.1).
  - Long-running servers (uvicorn, vite) must run in the background or under Playwright's
    `webServer`, and must be stopped before the section ends. Never leave a stray process holding
    port 8000 or 5173. Check with `Get-NetTCPConnection -LocalPort 8000` and stop it.
  - If a command needs network (npm install, playwright install) and fails, retry once. If it
    still fails, that's a BLOCKED reason.

---

## 9. Definition of done (every section)

1. The section's acceptance criteria (section 11) are all met and tested.
2. All test layers in section 7 that exist so far are green, in one fresh run, after the last
   change.
3. A review round found nothing blocking (section 10.4).
4. `web/TRACE.md` has the section entry. The root `CLAUDE.md` is updated where the section
   changed product rules (new rules, presets, checklist lines). `web/CLAUDE.md` section 14 lists
   any decisions.
5. The PR is merged to `main`, the branch is deleted, local `main` is up to date, and
   `web/PROGRESS.md` on `main` shows the section `DONE` with the PR number and the review-round
   count.

---

## 10. The section protocol (follow it exactly)

### 10.1 Status board (`web/PROGRESS.md`)
A table with one row per section: `| ID | Tier | Section | Status | Branch | PR | Rounds | Notes |`.
- Status is one of `TODO`, `IN_PROGRESS`, `DONE`, `BLOCKED`, `SKIPPED`.
- The loop script reads this table, so keep its format exactly: one row per line, starting with
  `| S`.

### 10.2 Start
1. If `web/BLOCKED.md` exists, stop immediately and print `SECTION <ID>: BLOCKED`.
2. `git checkout main`, `git pull --ff-only`, then `git status`. Ignore `web/logs/`. Then:
   - **S0 only:** the spec files (`web/CLAUDE.md`, `web/PROGRESS.md`, `web/scripts/`, the root
     `CLAUDE.md` pointer note, the `.gitignore` additions) are expected to be uncommitted. Carry
     them onto your branch and commit them first.
   - Otherwise, if the tree is dirty and the changes belong to an interrupted run of this section,
     carry them onto the section's branch and continue. If they're anything else, stop as BLOCKED.
3. Find your section's row:
   - `TODO`, and no branch `web/<id>-*` exists locally or on origin (`git branch -a`): create
     branch `web/<id>-<slug>` (for example `web/s5-subletter`) and set the row to `IN_PROGRESS`.
     That status edit goes in the branch's first commit.
   - `IN_PROGRESS`, or `TODO` but such a branch exists (the row only reads `IN_PROGRESS` on the
     branch until it merges): a previous session was interrupted. Check out that branch, read its
     commits, `web/TRACE.md` and the open PR if any (`gh pr list --head <branch>`), and resume
     where it stopped.
4. Read the root `CLAUDE.md` sections your section touches, and the existing code you will wrap.
   Write a short plan (files, endpoints or components, tests) as the first part of the TRACE
   entry.

### 10.3 Build
- Work in small commits. Write the tests along with the code, not after.
- After each meaningful chunk, run the relevant test layer. Before review, run **all** layers
  (section 7) and fix until green.

### 10.4 Review loop (the "second agent")
Repeat up to **5 rounds**:

1. **Test gate:** run every test layer. Anything red gets fixed before the review starts.
2. **Fresh reviewer:** launch a subagent (Agent tool, `general-purpose`) with the prompt template
   below. Give it the code and the spec, **not** your own conclusions about the code. For UI
   sections, also launch a second reviewer at the same time, the **visual reviewer**, which
   reads the screenshots in `web/client/test-results/screens/<section>/`.
3. **Triage** each finding:
   - `blocker`: wrong behavior, a broken rule or demo line, a test gap on an acceptance criterion,
     a crash, a security or privacy issue, or a hard-constraint violation. Must fix.
   - `major`: a real bug off the demo path, a readability problem from the back row, broken
     narrow layout, or an inconsistency with the spec. Must fix.
   - `minor`: style or naming. Fix it if it takes under ~5 minutes; otherwise list it in the PR
     body under "Deferred minor findings".
   - If you think a finding is wrong, verify it (read the code, run it). If it's wrong, record it
     as `rejected: <evidence>` in the round log; don't fix it.
4. **Fix** every blocker and major, add a test for each behavioral one, and commit
   (`fix(<area>): review round N: …`).
5. **Stop condition:** a round is **clean** when the reviewer(s) report no blocker or major
   finding that you accepted, *and* the test gate before it was green. A clean round ends the
   loop. Otherwise start the next round, with a **new** reviewer every round. Never reuse a
   reviewer: a fresh one isn't anchored on the last round.

Log every round in the TRACE entry: findings count by severity, what was fixed, what was rejected
and why.

**Reviewer prompt template** (fill in the `<…>` parts):

```
You are reviewing one section of an unattended React refactor of a sublet-matching demo app.
Repo: <absolute path>. Branch: <branch>. Compare against main: run `git diff main...HEAD` and
read every changed file in full (not just the diff hunks) plus the code it calls.

Spec to check against:
- web/CLAUDE.md sections 0, 3, 4, 5, 6, 7, 8 and the acceptance criteria for section <ID> in
  section 11.
- Root CLAUDE.md sections <list>, especially section 3 (hard constraints) and section 9 (rules).

Check, and verify each claim by reading code or running commands (tests, the app, curl):
1. Every acceptance criterion for <ID> is implemented AND covered by a test that would fail
   without it.
2. Behavior matches the spec and the existing Python services (button labels, messages,
   refusals with next steps, privacy limits R-PRIV-01 and R-DATA-01, synthetic badges).
3. Hard constraints: no network calls at runtime, no CDN assets, no AI API calls, no protected
   traits, no writes outside core/services.py, uploads never served back.
4. Bugs: race conditions with the live SSE refresh, stale caches after a scenario reset, state
   lost on refresh, error paths, keyboard and reduced-motion paths, narrow (640 px) layout.
5. Tests: flaky patterns (fixed sleeps, CSS-path locators), tests that pass trivially, tests
   weakened or deleted compared with main.

Report a numbered list. Each finding: severity (blocker | major | minor), file:line, what is
wrong, how you verified it, suggested fix. Do not report style preferences as major. If you
find nothing blocking, say exactly: NO_BLOCKING_FINDINGS. Do not edit any files.
```

**Visual reviewer prompt** (UI sections): give it the screenshot folder, the section's UI spec
(sections 5 and 6) and the list of states captured. Ask it to report readability (sizes from
the back row), contrast, overlap or clipping at 640 px, missing badges or labels, and
inconsistent status colors, in the same severity format. Tell it not to edit files.

### 10.5 Ship
1. Update `web/TRACE.md` (section 13), `web/PROGRESS.md` (`DONE`, PR number, rounds), the root
   `CLAUDE.md` where needed, and the Decisions log (section 14). Commit.
2. Push and open the PR: `gh pr create --base main --head <branch> --title "<ID>: <title>"`. The
   body covers:
   - **Summary**
   - **Acceptance criteria** (checked)
   - **Tests run** (commands and counts)
   - **Review rounds** (per round: findings by severity, fixed, rejected)
   - **Deferred minor findings**
   - **Screenshots**: list the paths; don't commit the images
   - the attribution line
3. Wait for any GitHub checks (`gh pr checks <n> --watch`; the repo has none today, so that
   returns right away). Then `gh pr merge <n> --merge --delete-branch`.
4. `git checkout main`, `git pull --ff-only`. Confirm `PROGRESS.md` on `main` shows `DONE`.
5. Print exactly `SECTION <ID>: DONE` as the last line of your final message.

### 10.6 Stuck rule
If round 5 still has accepted blocker or major findings, or the section can't be finished (a
dependency won't install, a requirement contradicts another, tests can't be made green without
weakening them):
1. Commit what you have on the branch and push it. Open the PR if it isn't open yet, but **do not
   merge**.
2. Write `web/BLOCKED.md` on the branch and also copy it into the working tree on `main`
   (uncommitted, so the loop script sees it). Cover:
   - the section;
   - what is unresolved, with file:line references;
   - what you tried;
   - what decision a person needs to make;
   - how to resume: "fix X, delete web/BLOCKED.md, set the row back to IN_PROGRESS, rerun the
     script".
3. Set the row to `BLOCKED` on the branch.
4. Print exactly `SECTION <ID>: BLOCKED` as the last line.

---

## 11. Sections

Tier 1 is required for the demo. Tier 2 is polish: the loop script skips Tier 2 sections that
haven't started by the deadline it was given (default 2026-12-07 08:00) and goes straight to
S10. S10 always runs last.

Each section lists its acceptance criteria. "Checklist lines" refers to root section 16 plus
L1b, L5b and F12 (section 3).

### S0 · Bootstrap (Tier 1)
- Commit this spec, `web/PROGRESS.md`, `web/scripts/run-refactor.ps1`, the root `CLAUDE.md`
  pointer note and the `.gitignore` additions. They may already be in the working tree,
  uncommitted, in which case this section starts by committing them on its branch.
- Scaffold `web/api/` (`run.py`, `server.py` with `GET /api/health` returning the top bar from
  `queries.top_bar()`), `web/api/requirements.txt` installed into `demo/.venv`, and an API test.
- Scaffold `web/client/` (Vite React TS strict, eslint, vitest, Playwright config with `webServer`
  for the API and the built client), the tokens file and fonts, and an `App` that renders the top
  bar from `/api/health`.
- Create `web/TRACE.md` with its header.
- **Acceptance:**
  - every test layer runs, with at least one test each;
  - `python web/api/run.py` serves the built client at `http://127.0.0.1:8000/?role=admin` and
    shows the top bar;
  - Playwright opens it and asserts the scenario name.

### S1 · API layer and live sync (Tier 1)
- Endpoints for every query and service the four windows use (root section 14 / section 6 here),
  grouped by area, with Pydantic schemas and generated TS types.
- SSE stream (section 4.1), the global error handler, the GET write guard test, and model preload
  at startup with the fallback.
- **Acceptance:**
  - an API test covers every route (happy path plus one refusal each);
  - a change made through one endpoint reaches an SSE listener within 2 s;
  - loading every preset through the API works twice in a row;
  - the existing pytest suite is still green.

### S2 · Trust chain backend (Tier 1)
- Section 3.1 and 3.2 in `demo/core/`: schema, `property_records.csv`, the check, services,
  staff item kind, seeds (Northline, Harbor Gate, Quick Keys, Beacon Row), preset F12, lease
  fields and rule, and tenant confirmation. Also the matching API endpoints and the sample SVG
  documents.
- Update the root `CLAUDE.md`: rule table (R-TRUST-04, R-TRUST-05), schema (section 8), checks
  (section 10), cast (15.1), presets (15.4), checklist (16.2 F12), tests (17).
- The Streamlit backup must still pass all of `demo/tests/` and load F12. Minimal Streamlit
  changes only if needed: for example, showing F6's reason text, or adding the new reject reason
  to its list.
- **Acceptance:**
  - the new `RT_OWN_*` and `RT_TEN_*` tests pass;
  - `test_scenarios_load` covers F12, which loads in under 2 s;
  - F6's listing still says "Can't go live: landlord account not verified", and the landlord
    account now shows the mismatch reason;
  - the coverage test is still green.

### S3 · Aggregation backend (Tier 1)
- Section 3.3 in `demo/core/aggregation.py`, plus the invite service, market coverage, the API
  endpoints and the tests (`RT_AGG_*`).
- Update the root `CLAUDE.md` (rule R-AGG-01, a short section on aggregation, the checklist line
  L5b).
- **Acceptance:**
  - for the default LIVE audience (`DEFAULT_SUBLETTER_ANSWERS`, spring, $1,300, Kendall Square),
    `external_for` returns at least 5 entries;
  - no identifier fields appear in any API response (test it by scanning the JSON for the
    R-DATA-01 column names and for `http`);
  - `market_coverage` totals match the snapshot (983 rows; sources Craigslist + 6 portals +
    Internet Archive).

### S11 · Illustrative photos (Tier 1; runs after S3, before S4)
The id is S11 because it was added last. The loop script runs rows in table order, and
`PROGRESS.md` lists S11 between S3 and S4.
- Section 3.4 in full: `web/scripts/fetch_photos.py`, the reviewed photo set and manifest under
  `web/api/static/photos/`, `web/api/photos.py` (assignment), the `photos` field on every listing
  and external-listing response, and the photo and credits endpoints.
- Add rule R-IMG-01 to the root `CLAUDE.md` rule table, and note the section 14.6 override there.
- **Tests (API):**
  - every manifest entry has an allowed license, an author, a source URL, an existing file
    matching its `sha256`, and `reviewed: true`;
  - total size is at most about 8 MB;
  - no file outside the manifest is served (path traversal attempts get 404);
  - the assignment is stable across two server starts and gives the same photo to the same
    listing in every view;
  - every `photos` item has a non-empty label containing "Illustrative".
- **Acceptance:**
  - at least 20 bedroom photos, 8 common-space photos and 12 neighborhood photos reviewed and
    committed (or, if the sources failed, the fallback logged and the tests adapted to an empty
    manifest);
  - the visual reviewer looks at a contact sheet of every shipped photo and finds no R-IMG-01
    violation. Generate the contact sheet as an HTML page and screenshot it with Playwright, or
    have the reviewer open the files directly.

### S4 · Client foundation (Tier 1)
- Design tokens and every component in section 5.2 (with vitest tests), the top bar, role routing,
  Acting as with the suggested persona, the SSE hook with React Query invalidation, toasts and the
  bell, the Refusal component, Presenter zoom, the narrow layout, and the reduced-motion handling.
- An e2e test: four contexts open; the admin loads a preset; the other three show the new
  scenario and persona within 2 s.
- **Acceptance:** that e2e test passes, plus a visual review of the shell at 640 px and
  1280 px.

### S5 · Subletter window (Tier 1)
- Section 6.2 in full: audience form, sign-up form, the swipe deck with drag, buttons and keys,
  Up next with FLIP re-ordering, the learning bar and CF reason, detail likes and notes, pass
  reasons, the match overlay, Likes you, matches with chat, agreement/sign/pay, move-in, outcome,
  the no-match/waitlist state, and the Around Boston tab.
- **E2E:** L2, L3, L4, L5 (8 swipes; the counter and bar grow, the queue re-orders, a "Because you
  liked the room in …" reason appears by swipe 8, as in the root test), L5b, F1, F10 (the
  subletter half), and the mouse-drag swipe test.
- **Acceptance:** those tests pass; a match made from this window shows the overlay.

### S6 · Sublessor window (Tier 1)
- Section 6.3 in full: sign-up, create listing with the suggested price and the lease, household,
  status card with the TrustChain, the spotlight with A/B, swipe subletters, Likes you, matches →
  propose → roommates → sign → room checked → outcome.
- **E2E:** L8, L9, L10 (both orders: the audience liked A first, or A first then the subletter's
  Likes you), L11, F7, F8 (Jordan's refusal), F9, and M1's sublessor steps.
- **Acceptance:** those tests pass; chat works both ways across two contexts within 2 s.

### S7 · Landlord window (Tier 1)
- Section 6.4 in full: the account panel with evidence, the Verify ownership form with upload,
  the approval queue (both item kinds, the tenant confirmation line, every reject reason), and the
  units list.
- **E2E:** L1, L1b, L12 (approve the audience for A's unit → on hold → both sign → pay → "Held"),
  F2, F3 (with the admin clock), F6, F8 (Northline's refusal), F12 (fail then pass then approve →
  live, and the listing appears in a subletter's deck).
- **Acceptance:** those tests pass; an uploaded file is never retrievable over HTTP (API test).

### S8 · Admin window (Tier 1)
- Section 6.5 in full: scenario loader, contrast pair, before/after ranking, clock with the deal
  select, switches, Add listing, staff review (including ownership reviews), the dashboard with
  Market coverage, and the model card with charts.
- **E2E:** L6, L7 (the sublessor and landlord windows switch to A's people within 2 s), L13, L14
  (LIVE_BACKUP), F4, F5, F10 (Add listing → Taylor's alert), F11, and the move-in / move-out jumps
  of M1.
- **Acceptance:** those tests pass; the model card's curve line matches `queries.curve_line`
  exactly.

### S9 · Motion and polish (Tier 2)
- Finish and tune everything in section 5.3:
  - the trust-chain light-up;
  - queue arrows;
  - the before/after animation;
  - new-row animations;
  - empty states with friendly copy;
  - the favicon and wordmark;
  - focus states and keyboard navigation through every window;
  - an aria-live region announcing swipe results and toasts;
  - a check that every view is readable at Presenter zoom on a 640 px window.
- Performance: a swipe-to-next-card round trip under 500 ms on this machine (measure with
  Playwright timing; log the numbers in TRACE).
- **Acceptance:** a visual review with no major findings; all tests green; the measured numbers
  are logged.

### S10 · Full checklist, demo script, handoff (Tier 1, always last)
- `web/client/e2e/checklist.spec.ts`: every checklist line in order (L1, L1b, L2–L5, L5b, L6–L14,
  M1, F1–F12) through the four windows, run **twice in a row** against one server, each item
  loading its preset. This mirrors `demo/tests/test_checklist.py`.
- `web/scripts/start-demo.ps1` builds the client if `dist/` is stale, resets to `LIVE` and starts
  the server.
- `web/DEMO_SCRIPT.md` is the React version of `demo/RUNBOOK.md`:
  - same tables; new URLs (port 8000); L1b, L5b and F12 added;
  - new "say" lines for verification and aggregation;
  - the fallback "if React fails, run the Streamlit backup" with its commands.
- Add a "Docs that need the same change" list to `web/TRACE.md`. Don't edit the PDFs or the
  .docx; the team does. It covers:
  - Demo_Brief stages 1, 3 and 7 and Q&A (verification answer, competition answer);
  - Business_Model_Team_Brief (aggregation as a cold-start lever);
  - spec sheet B5 (R-TRUST-04, R-TRUST-05, R-AGG-01) and B8.
- Update the root `CLAUDE.md` sections 4 and 21 to point at `web/` and its commands.
- **Acceptance:**
  - the checklist spec passes twice in a row in one run;
  - the full pytest suite and all client tests are green;
  - `start-demo.ps1` works from a fresh shell;
  - `PROGRESS.md` shows every Tier 1 section `DONE`.
- After merging, print `ALL_SECTIONS_DONE` on the line before `SECTION S10: DONE`.

---

## 12. The loop script (`web/scripts/run-refactor.ps1`)

It is already written; the team runs it, not the agent. What it does, so you know what it
expects from you:
- For each row in `PROGRESS.md` (in order), it skips `DONE` / `SKIPPED` rows and stops at a
  `BLOCKED` row or when `web/BLOCKED.md` exists.
- It doesn't run a Tier 2 row that is still `TODO` after the deadline. It leaves the row as
  `TODO`; S10 records skipped sections in TRACE and sets their rows to `SKIPPED`.
- It runs `claude -p` with a prompt that names the section, with permission prompts skipped and a
  high turn limit, and logs to `web/logs/`.
- After the session it pulls `main` and checks that the row is `DONE`. If it isn't, and there's
  no BLOCKED file, it starts a new session that resumes the section. It keeps doing that while
  sessions make progress (new commits or working-tree changes). It stops after 2 sessions in a
  row with no progress, or 8 sessions for one section.
- When a session ends on the usage limit, it waits for the reset and resumes; that doesn't count
  as an attempt.
- **Your final line must be exactly `SECTION <ID>: DONE` or `SECTION <ID>: BLOCKED`.**

---

## 13. Trace (`web/TRACE.md`)

Same format as root section 20, one entry per section:

```
### <date and time> · <ID>: <title>
- Prompt (summary):
- Plan:
- What was built or changed (files):
- Rule or threshold changes:
- Tests run and results (layer: passed/failed counts):
- Review rounds: (round N: X blocker / Y major / Z minor; fixed: …; rejected: … because …)
- What broke and how it was fixed:
- Open questions for the team:
- Steering (team writes this):
- Verification (team writes this):
```

---

## 14. Decisions log

Append one line per decision made without a human (date, section, decision, reason). The team
reads this after the run.

- 2026-12-04 · spec · Architecture: FastAPI over `demo/core` plus React; Streamlit kept as the
  backup. (team)
- 2026-12-04 · spec · Brand "Roomr"; warm and friendly look; the demo is 2026-12-08, so Tier 2
  is skipped after the deadline. (team)
- 2026-12-04 · spec · Ownership verification (R-TRUST-04), tenant confirmation (R-TRUST-05) and
  market aggregation (R-AGG-01) added from the professor's feedback. (team)
- 2026-12-04 · spec · Room cards get illustrative, openly licensed photos (Wikimedia Commons and
  Openverse; CC0, PDM, BY, BY-SA), fetched once at build time, reviewed, credited and labeled
  "not this room". Scraped listing photos and Google imagery were rejected for copyright, terms,
  offline and address-privacy reasons. People never get photos. (team)
- 2026-12-04 · spec · Aggregated listings are display-only and unverified. Planned social sources
  are listed but never shown with listings, and Meta platforms are described as partnership or
  paste-a-link, not scraping. (team)
- 2026-12-04 · S0 · npm pins: React 18.3.1 (section 4.2 says React 18; npm's latest is 19),
  TypeScript 5.9.3 (typescript-eslint 8 and openapi-typescript 7 don't support TypeScript 7), and
  jsdom 29.1.1 (jsdom 30+ needs Node >= 22.22.2; this machine has 22.14.0). Every pre-approved npm
  package is installed and pinned now, so later sections don't re-resolve versions.
- 2026-12-04 · S0 · `@types/node` is not pre-approved, so the Node-side helpers
  (`web/client/scripts/*.mjs`: the e2e server launcher and `gen:types`) are plain JavaScript and
  the TypeScript configs use no Node APIs. The scripts are linted with Node globals.
- 2026-12-04 · S0 · Playwright's `webServer` (`scripts/e2e-server.mjs`) builds the client, then
  runs `web/api/run.py --port 8123 --db <temp>/roomr-e2e-8123.db --scenario LIVE`: port 8123 keeps
  e2e away from a running demo on 8000, and its own database file never touches `demo/demo.db`.
  `run.py` gained `--port`, `--db` (sets `DEMO_DB_PATH`) and `--scenario` (loads a preset through
  `services.load_scenario` before serving); S1's API loader will let specs reload presets.
- 2026-12-04 · S0 · `gen:types` reads the OpenAPI schema from `server.create_app()` in-process
  through the venv's Python, so no server has to run to regenerate `types.gen.ts`.
- 2026-12-04 · S0 · A URL with no or an unknown `?role=` shows a small window picker (links to the
  four windows) under the top bar, instead of a blank page.
- 2026-12-04 · S0 · Kept `httpx` for the TestClient although Starlette now warns that it prefers
  `httpx2`: `httpx` is the pre-approved package and the tests pass; the warning is harmless.
- 2026-12-04 · S0 · The client's server-error text depends on the status: a network failure says
  "Can't reach the Roomr server", an HTTP error says "Something went wrong on our side (status
  N)", matching section 4.1's global-handler wording. (Review round 2.)
- 2026-12-04 · S0 · `/api/health` does not yet report a database file built by an older schema
  (`services.ensure_database()` refusal; the server logs it). S1 owns the API's error shapes and
  should surface it in the top bar with its next step (R-UX-01) before S2 bumps the fingerprint.
- 2026-12-06 · S1 · Routes read through `core/queries.py` and also through `core/matching.py`'s
  pure deck reads (`subletter_deck`, `sublessor_deck`, `likes_you_*`, `spotlight`,
  `ranking_before_after`), exactly as the Streamlit views do; writes are one `core/services.py` call
  per POST (static test). Added `queries.events_after` (kinds and notify lists for the stream).
- 2026-12-06 · S1 · Error contract: a business refusal is HTTP 200 `{ok:false, message, next_step}`;
  a GET whose path id names nothing (or a user of the wrong role) is a 404, and so are a POST's
  staff actor, top-pick ids, a new listing's landlord and a non-student school check; other POST ids
  are left to the service, whose refusal says what to do (200). A malformed body or out-of-range
  value (ids beyond SQLite's integer, non-finite or backward clock amounts, oversized strings) a 422,
  both in the same shape; an unhandled exception is a 500 with "Something went wrong on our side."
  GETs that take no input can't refuse; their route-table "refusal" case only checks the 405 shape.
- 2026-12-06 · S1 · `/api/health` is `{ok, message, next_step, models_problem, top}`: a database
  built by an older schema is `ok:false` with the rebuild command (S0's deferral), and `top` is the
  former health body (the top bar).
- 2026-12-06 · S1 · A GET never writes, so a deck's new top pick is kept by the client calling
  `POST /api/top-pick` when the deck says `top_pick_is_new` (S5/S6 must do this).
- 2026-12-06 · S1 · Live sync: one poller per server, started by the first listener. A scenario
  load is reported as `reset` changes with no events from the erase until the scenario is recorded,
  so a preset's setup never toasts. Each listener's first message is the signature read at connect.
  `GET /api/signature` returns the same thing for a client whose stream is reconnecting.
- 2026-12-06 · S1 · One stream per browser, not per window (review round 2): Chrome allows 6
  connections per host for all tabs of a profile, and four windows each holding an EventSource left
  2 for every request (a sixth window froze all of them). The tabs elect a leader with Web Locks; it
  alone opens `/api/stream` and relays over a BroadcastChannel (`src/api/live.ts`); when it closes
  or its stream gives up, another tab takes over. `useLiveSync` (in `App`) refetches every cached
  read on each new signature. S4 builds toasts and persona following on top of it.
- 2026-12-06 · S1 · One scenario load at a time: `services.load_scenario` takes a process-wide lock
  and refuses a second load ("A scenario is loading right now."); the API refuses every other POST
  while a load runs. Two simultaneous loads used to merge two populations. Known limit: a POST that
  passed the check a few ms before a load starts can still commit into it; the lock doesn't cover
  the Streamlit backup running as another process on the same file. Both accepted for the demo.
- 2026-12-06 · S1 · A cast persona signs up once: `services.sign_up` refuses a second sign-up with
  the same persona key ("Leo has already signed up."), and the API only accepts the persona keys
  the window offers (422 otherwise). This also changes the Streamlit backup (a double submit now
  shows the refusal instead of creating a duplicate).
- 2026-12-06 · S1 · No login (root section 3), so the API answers reads for any id, including a
  persona's own email, budget and work area. The client reads those only for its acting persona and
  never shows another person's (R-PRIV-01); household-side cards drop the subletter's own scores.
- 2026-12-06 · S1 · Admin actions take the staff persona as `actor_id`; an id that names no staff
  user is a 404. The school-email check (`/api/users/{id}/verify`) runs for students only.
- 2026-12-06 · S1 · `npm run gen:types` stamps `types.gen.ts` with the OpenAPI schema's SHA-256;
  `test_S1_generated_types_are_current` fails until the types are regenerated.
- 2026-12-06 · S2 · The lease (R-TRUST-05) is "on file" by name only: the listing form sends the
  attached lease's file name (`lease_file_name`, the sample `lease_SAMPLE.svg` from Fill demo values)
  and the lease end; no lease upload is stored, since nothing checks it and the landlord's approval
  is the real confirmation. Both are required: a missing lease or lease end is a refusal with the
  next step. The Streamlit form gained "Your lease ends" and "Lease on file" (Fill demo values fills
  both), so the backup's M1 still passes.
- 2026-12-06 · S2 · Every preset verifies the cast landlords through
  `services.submit_ownership_document` (Northline's deed and Harbor Gate's management agreement
  pass, Quick Keys' deed fails on the owner name, Beacon Row has none), so the account panels show
  real evidence. Those events come before `population_loaded`, so the dashboard doesn't count them.
  `create_landlord(account_verified=True)` stays for hand-made test worlds.
- 2026-12-06 · S2 · F12's cast: Beacon Row Realty (a landlord, so in every preset like the others)
  and its sublessor Hana (only in F12), Jamaica Plain, $1,200, spring, Maya's quiet-and-tidy
  household. F12 also signs up Leo, so S7's e2e can show the approved room in a subletter's deck
  (it is Leo's top card). Story for the samples: Beacon Row sold the building to Elmwood Court
  Holdings LLC and now manages it, so its old deed fails and the owner's management agreement passes.
- 2026-12-06 · S2 · Parcel IDs look like `RP-<zip>-<nnn>`: plainly fictional, not any city's
  format. A management agreement for a parcel a private person owns fails ("Upload the deed for
  parcel ..."): web 3.1 accepts agreements for LLC-owned parcels only.
- 2026-12-06 · S2 · A blank document kind, owner name or parcel ID, and a file that breaks the
  upload rules, are refusals (`action_refused`, no document row); "no document attached" is the
  check's own recorded failure. A second document while one waits for staff review is refused, and
  a verified landlord's new submission changes nothing ("Ownership already verified").
- 2026-12-06 · S2 · Upload type comes from the file's first bytes (`web/api/uploads.py`), never from
  the browser's label. An accepted file is stored as `<uuid>.<ext>` (that name is `stored_path`);
  the API deletes it again when the service refused before recording a document. A scenario load
  deletes only files named like an upload. `ROOMR_UPLOADS_DIR` points tests and the e2e server at a
  temporary folder, never `web/api/uploads/`.
- 2026-12-06 · S2 · Ownership reviews are decided with **Approve** / **Reject** (statuses `approved` /
  `rejected`); **Clear** and **Confirm fraud** refuse them, and Approve / Reject refuse every other
  item kind. The staff queue's `decided_by` tells the client which two buttons to show.
- 2026-12-06 · S2 · A blocked listing's status card now says its landlord "has to verify ownership
  first; your listing goes to them as soon as they do" (a pass sends it automatically and notifies
  the sublessor with `listing_unblocked`); **Resend** still works.
- 2026-12-06 · S2 · The trust chain is computed in `core/trust.py` (pure): steps `pass` / `fail` /
  `pending` with a detail line. Listing views and queue items carry all three steps, the landlord
  account the owner step, room cards owner + tenant, subletter cards the student step. Pool rooms
  that start live, on hold or filled have the tenant confirmed at the demo start; their lease ends
  on the first Aug 31 on or after the sublet's end (Boston leases mostly run Sep 1 to Aug 31).
- 2026-12-06 · S3 · The snapshot loader also reads `origin` and `source_hosts` (where a row was
  found; no identifying content), so market coverage can count rows per source. Around Boston
  rooms are usable active rows with a monthly price for what is offered (root 13.1's price-basis
  rule: a private room priced for the whole unit, or a unit priced per bedroom, has no rent for
  what is offered), minus the pool's rooms by the pool file's `source_listing_id`; a merged entry
  with any pool row counts as on Roomr.
- 2026-12-06 · S3 · Deduplication: `possible_duplicate_of` links (none in this snapshot) and
  identical Craigslist reposts (same place to about 10 m, price, room type, dates, size and facts:
  6 merges) become one entry; portal rows are never merged on facts, since two identical rooms in
  one building are two rooms. Three of the reposts are pairs inside the Roomr pool (both rows are
  pool rooms); the pool is unchanged (no regeneration, section 1), so coverage counts 197 rooms on
  Roomr for 200 pool rows.
- 2026-12-06 · S3 · A post with no start date (64 of 222 Around Boston rooms) has no fit and never
  passes the date filter (R-ML-02: never guessed); an open-ended room covers through the end of the
  request. The fit percentage rounds half up like the match %, and the partial-overlap warning uses
  the Roomr card's wording.
- 2026-12-06 · S3 · Around Boston rooms are real posts shown as room facts, not synthetic: they
  carry "Unverified · not on Roomr" and "Real listing · room facts only", never the "Synthetic"
  badge. S4's footer should say Roomr's users and listings are synthetic and Around Boston shows
  real room facts. The API sends no ZIP field or coordinates for them (S1's rule for every
  response); a price reference at ZIP level still names its area ("Similar rooms in ZIP 02135"), as
  on every Roomr listing (root 13.1).
- 2026-12-06 · S3 · Routes also read through `core/aggregation.py` (pure reads, like matching's
  deck reads). The market routes answer 404 with the next step when the snapshot or pool is
  missing; the server warms the entries at startup (about 1 s).
- 2026-12-06 · S3 · **Ask them to join Roomr** needs a verified subletter (as swiping does,
  R-TRUST-02). A repeat is ok with `data.already_sent: true` and logs nothing; the event's ref is the
  subletter's user row and its payload carries the entry key, sources, neighborhood and rent only.
  The dashboard gains a `market` row ("Invites sent to posters outside Roomr").
- 2026-12-06 · S3 · Review round 1: the Around Boston headline counts every room and adds "(n flagged
  as possible scams)"; the end-of-deck and no-match text counts only rooms that pass the price check
  (in F10 all three of Taylor's rooms are flagged, so it says so instead of pointing at them).
  **Ask them to join Roomr** stays available on a flagged room: joining means passing Roomr's own
  checks, and the listing would be price-checked again. A merged repost is never its own comparable.
- 2026-12-06 · S11 · Photo items carry `src`, not `url` (section 3.4 says `{url, kind, label,
  credit_id}`): `url` is an R-DATA-01 column name, and S3's identifier scan rejects that key anywhere
  in an Around Boston response. The files are served at `/api/photos/<kind>/<file>.jpg`.
- 2026-12-06 · S11 · A room's photos are the same in every view (the acceptance test), so the deck's
  "same as the previous card, take the next one" rule doesn't change a card's photos: the deck sets
  `photo_start` (0 or 1) and the carousel opens on the next photo. The deck re-ranks after every
  swipe, so S5's swipe card must also open on the next photo when its first photo is the one the
  card it just swiped opened on.
- 2026-12-06 · S11 · `photos` is on every room view: `ListingOut` (sublessor status card, landlord
  queue items), `ListingCardOut` (deck, Likes you), `MatchOut`, `UnitOut` and `ExternalCardOut`
  (Around Boston, keyed on the opaque `ext-` key). A view with no reviewed photo, or a missing
  manifest, gets `[]` and keeps its `RoomArt` placeholder. Common-space photos use the room label
  ("Illustrative photo · not this room"); "Fenway" maps to the Fenway/Kenmore photo.
- 2026-12-06 · S11 · Photos stop short of the 30 / 12 / 20 targets, at the acceptance floor: 20
  bedrooms, 8 common spaces and 12 neighborhoods. Openly licensed bedroom photos are mostly museum
  rooms, hotel rooms or rooms with people or text, and street photos mostly show plates, house
  numbers, signs or people; more searching kept returning the same rejects. The fetcher's broad
  stock words ("room", "apartment", "home interior") were dropped after they returned offices,
  shops and toys.
- 2026-12-06 · S11 · The Photo credits route (`GET /api/photo-credits`) is exempt from S1's
  "no link in a GET response" scan, because attribution needs the license and source links; the
  guard instead requires every link in it to be a reviewed manifest link, and still scans its keys
  for scraped identifiers (all but `title`, the photo's own published title, which CC BY 2.0 / 3.0
  attribution includes).
- 2026-12-06 · S11 · Review round 1: photo file names carry no title text (`<kind>/<sha256
  prefix>.jpg`), because the name is in every card's `src`; no photo title may give a street address,
  and none may name a street that appears in the snapshot (a test reads the frozen snapshot),
  because a neighborhood photo goes to every card in its neighborhood. This replaces an earlier
  entry that called address-titled photos harmless.
- 2026-12-06 · S11 · The fetcher (build time only) uses Openverse's Flickr, StockSnap and WordPress
  Photo Directory results as well as Wikimedia Commons; the review file keeps every rejected source
  page so a later fetch never downloads it again.
- 2026-12-06 · S11 · Review round 3: two photos were cropped instead of dropped, because removing
  them would leave fewer than 12 neighborhood photos: Davis Square (a distant person and a parking
  sign at the right) and Salem (a banner with lettering at the right edge). Both licenses (CC BY 2.0,
  CC0) allow adaptations; the manifest's `changes` note ("Cropped by the Roomr team: ...") is shown
  on the credits page. The crop was a one-off edit with the Pillow already in `demo/.venv`
  (Streamlit's dependency); nothing in the app or the fetcher depends on it.
- 2026-12-06 · S11 · The admin's ranking table (`RankRowOut`) and the Add listing helper
  (`AddListingOut`) carry no photos: they are table rows and a button, not room cards (section 3.4
  lists the cards that get the carousel).
- 2026-12-06 · S11 · Review round 4: two more photos edited rather than dropped (the floors are 8
  common and 12 neighborhood photos): the Brookline storm-door glass and a Newton street-name sign
  are blurred, each with its `changes` note; a kitchen with a hand-shaped figurine was replaced. The
  photo loader also checks each file's SHA-256 against the reviewed manifest (3.7 MB read once per
  process).
- 2026-12-06 · S11 · The branch is squashed into one commit before its first push: its intermediate
  commits held the photos the review rejected (a logo, a person) and text tying street names to
  scraped posts, and the repo is public (section 8). It was never pushed, so no published history
  is rewritten; the merge itself is the usual `--merge`.
- 2026-12-06 · S4 · Window state that must survive a reload lives in the URL: `as` (the pinned
  persona, an option value such as `user:12`), `tab` (the open tab; a second tab set names its own
  parameter), `zoom=1` (Presenter zoom) and `page` (`credits`, `design`). Changes use
  `history.replaceState`, so they add no Back-button steps; links built from the URL re-render
  when it changes, so the Photo credits link and Back to the window keep the current persona.
- 2026-12-06 · S4 · Persona following mirrors the Streamlit `persona_picker` (root 14.1): with no
  pin the window acts as the server's `default`; a pin holds until the window's marker changes,
  and then a scenario load always drops it (a reset reuses ids), a new suggestion or a contrast
  pick drops it when the suggestion is one of the window's options, and otherwise it stays. A pin
  read from the URL on load takes the current marker as its baseline, so a reload keeps it, unless
  its `asg` (the first 8 characters of the reset generation it was made in) names another
  generation: a tab reloaded or reopened across a scenario load then follows the suggestion
  instead of acting as whoever now has that id (review round 2). A load's first reset message
  drops the cached reads (`resetQueries`, all but the top bar's, the forms' choices and the photo
  credits), so no window shows the previous preset's person under a reused id; its later reset
  messages (S1 sends one per change until the scenario is recorded) only refetch, or each would
  blank the windows again (review round 3).
- 2026-12-06 · S4 · Status colors as text use darker shades (`--sage-ink`, `--amber-ink`,
  `--brick-ink`, `--sky-ink`) on tints (`--*-tint`), because the spec's fills fail AA as text on
  white (sage 3.3:1, amber 2.2:1, sky 3.5:1); the fills stay for dots, bars and borders. Coral
  buttons carry ink text (white is 3.0:1), brick buttons white (4.8:1). `tests/tokens.test.ts`
  reads `tokens.css` and checks every pair.
- 2026-12-06 · S4 · Notification toasts come from the live stream's notify lists (S1): an event
  addressed to the acting persona is toasted with the server's own text once its notification is
  in the refetched list. A change that carries events reaches the listeners even when its
  signature was already seen (the baseline read and the stream's first message race). Scenario
  loads never toast. The toast stack starts below the top bar (`--topbar-h`, measured), so it never
  covers Acting as, the bell, Presenter zoom or the A/B buttons (review round 1).
- 2026-12-06 · S4 · The admin window has the scenario loader (**Load scenario** → **Yes, erase and
  load**) now, because S4's end-to-end test loads a preset from Demo Control; S8 builds the rest
  of Demo Control around it. The role windows show only the acting persona's card until S5–S7.
- 2026-12-06 · S4 · `?page=design` is an unlinked design sheet showing every shared component with
  synthetic sample data. It exists for the visual review of S4 and as a reference for S5–S9; no
  window links to it.
- 2026-12-06 · S4 · The footer reads "All Roomr users and listings are synthetic. Around Boston
  shows real room facts from public posts, unverified." (S3's note: Around Boston rooms are not
  synthetic).
- 2026-12-06 · S4 · On a trust chain, a step that hasn't passed says so on the chain itself
  ("· not yet", "· failed") and a failed step's reason shows under it, so a red "Owner verified"
  never reads as a pass from the back row (review round 1).
- 2026-12-06 · S4 · Below 760 px the top bar is not sticky, so three side-by-side windows keep
  their height for the card; at 1280 px it stays sticky. The tab panel renders only the open tab,
  so a section that needs a draft to survive switching tabs keeps it above the tabs.
- 2026-12-06 · S4 · Reduced motion: the app wraps everything in `MotionConfig reducedMotion="user"`
  and components ask `useReduceMotion()` (framer-motion's `useReducedMotionConfig`), so a test can
  force either mode; the CSS rule in `tokens.css` shortens CSS animations. Vitest sets
  `MotionGlobalConfig.skipAnimations` because jsdom never finishes framer-motion's exit animations.
- 2026-12-06 · S4 · Status colors follow the Streamlit backup's scheme (`views/components.py`
  LISTING_TONES, DEAL_TONES): a room on hold and a fresh match are green, a landlord who didn't
  answer (the sublessor can resend) is amber, refused or cancelled is red (review round 2).
- 2026-12-06 · S4 · The sublessor window's top bar stays sticky below 760 px while a contrast pair
  exists, so **View as strong match (A)** / **View as weak match (B)** are always visible (web
  6.1); the other narrow windows' bars scroll away (review round 2). Opening the bell clears the
  toasts, since they would cover its list.
- 2026-12-06 · S4 · Notification toasts are cleared when the window's persona changes and when a
  scenario loads (a toast for A's sublessor must not linger after **View as weak match (B)**);
  result toasts, such as Demo Control's "Loaded ...", stay their 5 s (review round 3).
- 2026-12-06 · S4 · An unverified student shows an amber "Not verified" badge with "Simulated
  check", red only when locked, as the Streamlit backup does (review round 3).
- 2026-12-06 · S4 · A persona pinned before the menu lists it (S5/S6 pin a cast member right after
  signing them up) is kept while the menu refetches, and dropped only if a menu read made after the
  pin still doesn't list it; pinning refetches the menu (review round 4). A stream that reconnects
  across a whole load never says `reset`, so a new generation counts as a load too.
- 2026-12-06 · S4 · Payment "Held" is green: money held on the platform until move-in is the good
  state after paying (L12), next to a green room on hold (review round 4).
- 2026-12-06 · S4 · Known limit (S1's stream, not changed here): an action taken within one poll
  (0.4 s) of a scenario load's end is folded into the load's last reset message, which never
  toasts; the windows still refetch and show it. On demo day nothing acts that fast after a load;
  the toast e2e test waits until the window shows a first clock move before acting.
- 2026-12-06 · S5 · The subletter window acts through the S1 endpoints only; no API change. A cast
  sign-up is four POSTs in a row (sign up, answers, request, school check), as the Streamlit form
  does; once the account exists the window moves to it whatever a later step says (a persona signs
  up once, S1), and a refused request shows as a toast and the request form comes back.
- 2026-12-06 · S5 · **✕ Pass** first opens the optional reason chips; a chip passes with that reason
  and a second **✕ Pass** passes without one. The ← key and a drag to the left pass with no reason
  (a gesture is a commit, web 5.3). A held key never repeats swipes.
- 2026-12-06 · S5 · The card on top is held in place under live refreshes (as the Streamlit `pinned`)
  and changes only when it is swiped or the ranking mode switches (F11). After a swipe the next card
  is the re-ranked deck's top: it shows once a deck read newer than the swipe and without the swiped
  room arrives (about 0.3 s, while the swiped card flies off), so the window never shows the old
  order's next room and then swaps it. A liked detail is dropped when the card changes.
- 2026-12-06 · S5 · Up next moves (▲ / ▼ n) are counted against the previous order with the swiped
  rooms taken out, so a room only "moves" when the re-rank moved it (root L5). They show for 3 s.
- 2026-12-06 · S5 · The window that makes a match shows the overlay and holds back its own
  `match_created` toast (`features/notifications/holdBack.ts`, per notification kind: the stream's
  events carry no match id). The other window shows a banner ("It's a match! Maya liked you back
  for the room in …", **Open chat** / **OK**) and the toast. Known limit: a match made elsewhere
  within 10 s of this window's own match gets its banner but no toast.
- 2026-12-06 · S5 · A cast persona's like note (Leo's "Quiet, tidy, on co-op at a biotech.") is
  prefilled in the note field for every like, as the Streamlit form does; it can be cleared.
- 2026-12-06 · S5 · Readability at 640 x 1000 (review rounds 1-2): the deck's persona card is compact,
  the learning bar is one row plus the bar, the deck photo is capped (about 20 vh at 640 px), and the
  card's reasons and watch-outs sit right under the name, rent and match %, above the dates. Only ✕
  Pass / ♥ Like stick to the bottom of the window. An e2e test checks the match %, reasons and
  watch-outs are above the bar at first view.
- 2026-12-06 · S5 · The deal card reads `GET /api/listings/{id}` for the room's badge and its owner
  and tenant trust steps (the student step is the sublessor's, left out). `MatchOut` carries neither.
- 2026-12-06 · S5 · The shared `DealCard` (features/deals) has the subletter's actions (Sign, Pay,
  Confirm move-in, the outcome); S6 adds the sublessor's (Propose sublet, roommate Approve / Reject,
  Room checked). `Button` forwards its ref (the overlay focuses **Open chat**); `PersonaCard` has a
  `compact` variant; demo values survive a scenario reset like the form options.
- 2026-12-06 · S5 · Deferred to S9: a focus trap in the match overlay, the coral button's lighter
  hover (it reads as disabled after a mouse click), a slim Up next strip above the card below 760 px.
- 2026-12-06 · S6 · The sublessor window acts through the S1 endpoints; one core change (review round
  3): `queries._deal_status` gives a room on hold or filled the headline and next step of the deal
  holding it (sign, the other side signs, pay, move-in, room checked, completed), because the fixed
  per-status text asked for steps already done. The Streamlit backup shows the same text.
- 2026-12-06 · S6 · Which room the window opens: the one in the URL (`listing`), else this sublessor's
  room in the contrast pair (so **View as strong match (A)** opens A's room), else a live or held one,
  else the first. **List another room** opens the listing form again; the lease keeps its file name
  only (S2).
- 2026-12-06 · S6 · A live listing shows the audience spotlight first, then a compact status card
  (photo beside the status; dates, landlord and lease under **Listing details**), so L8-L9 are in view
  at 640 x 1000 without scrolling (an e2e check). Other states show the full status card, which is
  the news then.
- 2026-12-06 · S6 · While a profile from the spotlight is held for ♥ Like / ✕ Pass, the Swipe tab shows
  "Reviewing {name} above" instead of the deck, so only one Pass / Like bar is on screen. A swipe from
  the held area writes the spotlight, deck and Likes you caches at once, so nothing offers that
  profile again while the refetch is on its way.
- 2026-12-06 · S6 · Swipe decks (both windows) overlay the leaving card and the next one in the stack's
  grid cell instead of AnimatePresence's `popLayout`, which measured the leaving card at its old width
  (a resize mid-exit scrolled sideways); DragCard marks a leaving card `inert` itself. E2e locates the
  card on top as the swipe card that is not inert.
- 2026-12-06 · S6 · The match banner is sticky under the top bar (top of the window when the bar
  scrolls away below 760 px), so it shows wherever the driver has scrolled. Below 760 px only the two
  newest toasts show, in a narrower stack (the bell keeps every notification).
- 2026-12-06 · S6 · Synthetic badges on every person row (Likes you, the Matches list); Up next carries
  one "All synthetic" badge for its rows (each card on top carries its own). Up next stacks a person's
  school under the first name.
- 2026-12-06 · S6 · Match news is seeded from the first matches read made since the window mounted,
  never a cached list: a match made while the window showed someone else (A -> B -> A) is old news (in
  the bell and Matches), and a stale list can't later raise a banner for an old match.
- 2026-12-06 · S6 · The sublessor's deal card has no Pay button (the subletter pays) and says what it
  waits on instead; roommate Approve / Reject use the default button size; a roommate's Reject sends
  "Roommate declined", as the Streamlit backup does.
- 2026-12-06 · S6 · Deferred: the `listing` and `match` URL parameters aren't tied to the reset
  generation (a persona's own rooms only, so low impact); the spotlight profile also appears as A's
  deck top card; price suggestions are requested per keystroke; the cancelled deal card has no pill;
  the top bar's four lines at 640 px (S4's shell).
- 2026-12-06 · S7 · The landlord window acts through the S1/S2 endpoints; one API client helper
  (`postForm`, multipart). Two core text changes (review round 1), which the Streamlit backup shows
  too: an owner step passed on a management agreement reads "Owner verified (management agreement +
  city record)" (`config.TRUST_OWNER_AGREEMENT_LABEL`), because web 3.2's deed wording contradicted
  the account's own badge on Harbor Gate and on Beacon Row after F12; and Northline's F8 refusal
  keeps its message but gets the landlord's own next step ("Reject this request with a reason; their
  other sublet is already approved.", `services.SUBLETTER_BUSY_LANDLORD`), since "Pick another match."
  is a subletter's step (R-UX-01). The sublessor's F8 refusal is unchanged.
- 2026-12-06 · S7 · **Fill demo values** in Verify ownership picks the attempt after the one the
  account's latest document came from (F12: the deed, then the management agreement), so a reload
  keeps the order; it fetches the sample SVG from `/samples/` and attaches it as a File (also in the
  file input). A line under it says "Demo attempt n of 2: the deed / the management agreement". A
  recorded check result (fail, or pending staff review) clears the form for the next attempt and
  shows on the account panel; a refusal that records nothing (a blank field, a bad file) stays on
  the form. A document waiting for staff review hides the form (a second one is refused).
- 2026-12-06 · S7 · The account badge is green when verified, red once a check has failed, and amber
  before any document or while staff review one (as an unverified student is amber, S4). On a
  verified account the evidence sits under **How this account was verified** (L1b), so the queue is
  in view at 640 px. The owner step's failure reason isn't repeated under the chain there
  (`TrustChain reasons={false}`): the check result states it.
- 2026-12-06 · S7 · Queue items: a Listing item carries the room's photos; a Subletter for unit item
  is a person card (initials art, never a photo) with the room named in its heading. Each item's
  chain shows all three steps: a subletter item's student step is the subletter's
  (`subletter_trust`), a listing item's the sublessor's. **Reject** with no reason is left to the
  service's refusal ("Pick a reason for the rejection."); after a decision the item's buttons stay
  off until the refetched queue drops it. Background units (Harbor Gate's ~200 generated rooms) are
  drawn only when their section is opened.
- 2026-12-06 · S7 · F3's e2e moves the clock through `POST /api/admin/clock/advance` (+48 h shows
  "Reminder sent", +24 h more expires the request); S8 builds the admin clock buttons.
- 2026-12-06 · S7 · Deferred (minor): the landlord's own notification texts are third person ("The
  landlord has been asked to approve the subletter."); a unit's deal line says "Waiting for the
  landlord" in the landlord's window; an expired request leaves no line on its unit; "Rejected by
  you" doesn't repeat the reason; at 1280 px the toast stack can cover the account badges for 5 s;
  Up next has no "New" marker for a room that just went live (S5's window).
- 2026-12-06 · S8 · The admin window acts through the S1 endpoints; one API change: the Add listing
  status carries the room's dates (`AddListingOut.start_date`, `end_date`), shown on a line above the
  **Add listing** button (the runbook label; review round 2 moved the room off the button). Every
  Demo Control action toasts the server's own message, keeps a refusal next to its control, and stays
  busy until Demo Control's reads have refetched, so a switch never flicks back. Live controls, the
  clock, the switches, Add listing and staff items are keyed by the reset generation, so a load drops
  their local state (the ranking toggle, the picked deal, a refusal), as the Streamlit loader does.
- 2026-12-06 · S8 · The model card, market coverage and data notes are kept (refetched, not dropped)
  when a load resets the cache: none of them changes with a scenario.
- 2026-12-06 · S8 · The comparison table counts mutual likes and the learning curve subletter likes
  (root 12.5); both said "Precision@5", so the table now says "Precision@5 (mutual likes)" and the curve
  "precision@5 of subletter likes" (review round 1). Factor importances are shown as a share of split
  gain (what `ml/train.py` writes). Chart colors were checked with the dataviz palette validator; the
  overlapping content and hybrid lines are blue and dashed terracotta, never the status green/red pair,
  and random order is a dotted gray baseline.
- 2026-12-06 · S8 · Demo Control is two columns at full width (loader and Live controls; clock,
  switches, Add listing) and one column below about 62 rem. The before/after ranking's "Now" rows start
  at their 0-swipe places and slide to the new ones on open (fade only under reduced motion). A jump
  to a time the clock already shows says "The clock is at this time now." The ranking mode is the
  shared `Segmented` control, off while a switch is saved.
- 2026-12-06 · S8 · Deferred (minor): rent on the ranking rows (needs a `RankRowOut` field); the toast
  clock text ("Clock: Wed Dec 09, 2026 09:00.") is the server's and differs from the top bar's format;
  identical toasts can stack after a repeated pick (S4's toast stack); chart text does not grow with
  Presenter zoom; the ranking's open animation has no motion-on test.
- 2026-12-06 · S9 · Live refresh (`LiveProvider`): a change no longer cancels and restarts reads already
  on their way. It waits until they land (at most `REFRESH_WAIT_MS` = 300 ms), then refetches every
  cached read, them included; a read from before the change that is still out after the wait is
  restarted. Restarting the deck read a swipe had just started held the next card back by a whole read,
  and the burst of other reads beside it slowed it on the one-process server. First measurement (swipes
  back to back, before the change): 136-2,370 ms, medians about 570 and 700. After, with the window quiet
  before each swipe: 101-457 ms, medians 137-202 over five runs (the pacing differs too, so not all
  of the gain is the change).
- 2026-12-06 · S9 · The round trip is measured in the page (key press to the next card standing on top),
  with motion on, at 640 px, eight swipes with the window quiet before each (a presenter swipes every
  couple of seconds). The test asserts the median under 500 ms and no round over 1 s; a single read on a
  busy machine can pass 500 ms. Server costs when quiet: about 25 ms per swipe and 65-85 ms per deck
  read (matching's ORM loading and LightGBM); core matching is not changed in S9.
- 2026-12-06 · S9 · Screen readers: one polite `role="log"` region per window ("Announcements",
  `design/Announcer`) gets the swipe results of both decks ("Liked the room in Allston.", "It's a match
  with Maya!") and then the re-ranked next card ("Next: Brighton, $1,150 a month, 82% match.") or the
  end of the deck. Toasts keep their own polite status region, so a notification is read once. The
  Likes you review areas already toast their result and the match overlay is a focused dialog, so they
  add nothing to the log.
- 2026-12-06 · S9 · Up next: a card new to the deck (a room that just went live) is marked "New" for 3 s
  (S7's deferral); moved rows flash green (up) or amber (down). Below 760 px a slim strip above the card
  shows the next three as whole chips with their moves (S5's deferral), because at 640 px the full queue
  is below the fold; it repeats the list, so it is `aria-hidden`. A scenario load drops the deck's
  previous order, so nothing reads as New after a load.
- 2026-12-06 · S9 · Focus: one ring everywhere, 3 px `--focus` (#36668f, sky's darker shade: 5.2-6.1:1 on
  every ground; sky itself is 3.0:1 on --surface-2); on a photo it sits inside with a white band. A
  "Skip to main content" link is every window's first Tab stop and moves focus without a `#main` hash
  (the window's state lives in its query string). The match overlay traps Tab and gives focus back to
  where it was (the Like button), or to the main area when Open chat switched the tab (S5's deferral).
- 2026-12-06 · S9 · The coral button's hover is a shade darker (#e46a50, ink 4.75:1) with a soft lift,
  not lighter (S5's deferral: the lighter shade read as disabled after a click); hover styles apply only
  on hover-capable pointers.
- 2026-12-06 · S9 · Favicon `public/favicon.svg` and the top bar's wordmark share one mark: a coral tile
  with a cream house whose door is a terracotta heart. No external reference; `theme-color` is the cream.
- 2026-12-06 · S9 · Empty states keep their titles (drivers and tests know them) and get warmer bodies
  and icons ("You're all caught up.", "All clear.", "Keep swiping!").
- 2026-12-06 · S9 · Chart text and axis widths scale with Presenter zoom (`useChartScale`, 14 -> 18 px;
  S8's deferral). The trust chain's light-up and the ranking's open animation were already built (S4,
  S8); S9 adds motion-on e2e tests. framer-motion animates opacity and transform through the Web
  Animations API, so the tests sample computed styles every frame rather than inline styles.
- 2026-12-06 · S9 · Presenter zoom in a 640 px window (review rounds 1-2): the card's match %, its photo
  label and its whole row of reasons stand above the sticky ✕ Pass / ♥ Like bar at first view (an e2e
  check). To get there, below 760 px with zoom on: the tabs stay on one row, the deck's persona card is
  one compact line plus badges, the learning panel keeps its count and bar but drops the mode line (the
  top bar shows it) and the weight caption (the bar shows it), the photo is at most 6 rem tall, and the
  panels sit closer. Without zoom the deck keeps its own mode label (root 11.2). The sublessor's
  compact status card stacks its photo above the status at zoom, so the photo label stays one line.
- 2026-12-06 · S9 · Up next moves are counted among the rooms in both the old and the new order, so a room
  that arrives (just went live, "New") or leaves (held or flagged in another window) shifts nobody; only
  re-ranked rooms show ▲ / ▼ (review round 2). The admin ranking's downward moves are amber like Up
  next's, since red means a failure.
- 2026-12-06 · S9 · The narrow Up next strip shows as many of the next three as fit whole (usually all
  three at 640 px, two with Presenter zoom); a chip that doesn't fit wraps out of view, never cut off.
  The full list is below the card.
- 2026-12-06 · S9 · A room photo's placeholder (`RoomArt`, shown while the image lazy-loads or when it
  fails) keeps the "Illustrative photo · not this room" label, so the label never jumps when the image
  arrives (web 3.4: the label is always visible). Rejected the review's suggestion to hide it until load.
- 2026-12-06 · S9 · At Presenter zoom in a 640 x 1000 window the card's watch-outs start right at the sticky
  ✕ Pass / ♥ Like bar and need a short scroll; the match %, the photo label and the reasons don't
  (review round 3). The subletter's Likes you rows carry the room's own badge ("Synthetic · real room
  facts" on a scraped room), which covers its fictional sublessor; tabs in a narrow, scrolling tab row
  draw their focus ring just inside the tab, so the row doesn't clip it.
- 2026-12-06 · S10 · The checklist spec keeps four windows open for both rounds (admin 1280 px, the
  role windows 640 px) and loads each item's preset from Demo Control with clicks, then waits for each
  window's top bar read with the new reset generation (a scenario name alone can't tell two LIVE loads
  apart); the windows follow without a reload, as on stage. The API sets up only what an earlier line
  covers through the windows, as `demo/tests/test_checklist.py` does. Round 1 saves screenshots.
- 2026-12-06 · S10 · A scenario load drops the window's `tab`, `match` and `listing` URL parameters once
  per load (`LOAD_SCOPED_PARAMS`; a reload inside a load keeps them): the checklist found Taylor's
  window opening F10 on the last preset's Matches tab, which hid "No rooms match yet". This also
  settles S6's deferred `listing` / `match` parameters across loads (ids are reused). The persona pin
  was already dropped on a load (S4); `zoom` and `page` stay.
- 2026-12-06 · S10 · L1b is now a line of root section 16.1, and root section 17 lists the React
  checklist spec next to `test_checklist`.
- 2026-12-06 · S10 · `start-demo.ps1` never installs anything (offline on demo day): a missing venv,
  npm or `node_modules` stops it with the command to run. It refuses a busy port and names the process.
  `-Check` (start, check `/api/health` and `/?role=admin`, stop) exists so the script can be tested in
  a foreground session; `-NoReset` restarts after a crash without erasing the database. The client is
  rebuilt when `dist/index.html` is older than any file in `src/`, `public/` or the build configs.
- 2026-12-06 · S10 · No section is SKIPPED: the only Tier 2 section (S9) was DONE before S10 started.
- 2026-12-06 · S10 · A scenario load clears every window's toast stack (review round 1): the previous
  preset's results ("Thanks for telling us.", "Priya declined.", a clock jump) showed over the new
  preset for up to 5 s. This replaces S4's round 3 choice to let result toasts run their 5 s; only
  Demo Control's own "Loaded ..." stays (`keepOnLoad`), and a new one replaces the last (`group`).
- 2026-12-06 · S10 · `start-demo.ps1` refuses to start while another Roomr server answers on 8000 or
  the chosen port, or the Streamlit backup answers on 8501, since all of them use `demo\demo.db` and a
  second start would reset it under the running demo (review round 1). `-Check` runs on its own
  temporary database and uploads folder. A failed build serves the previous `dist/` with a warning
  (the type check runs first, so a failed build leaves it intact); npm and `node_modules` are needed
  only when a build is.
- 2026-12-06 · S10 · Known limit, not changed (outside S10, core code): a read that lands while a
  scenario load erases the tables can fail with a 500 (`queries.matches_for` found a match whose user
  was already gone; SQLite reads aren't one transaction). The client refetches on the load's next
  live message, so it heals within about half a second (a panel may flash its error state). Noted on the board.
- 2026-12-06 · S10 · `/api/personas/{window}` offers the role windows no default while no scenario is
  recorded (review round 2): a personas read made mid-load fell back to the first existing person, and
  that answer could outlive the load, so a window acted as an opener's sublessor for about 1.5 s (the
  checklist caught a like sent as Ava instead of A, and a top-pick write for Ava's deck). Role windows
  already wait for the scenario through the top bar; now their persona waits too. Demo Control keeps
  its staff persona, so a load can always be started. The checklist's `load()` also waits until each
  role window acts as the server's suggestion before an item clicks anything.
- 2026-12-06 · S10 · `start-demo.ps1` finds a running Roomr server (`web\api\run.py` without `--db`) or
  Streamlit backup by its process command line, on any port and even while busy, instead of probing
  ports (review round 2); `-Check` restores `ROOMR_UPLOADS_DIR` when it ends.
- 2026-12-06 · S10 · Known limit, same class as the mid-load 500 above: matching's household rank
  (`next(...)` with no default) can raise during a read that races a load's erase ("coroutine raised
  StopIteration" in the server log); it heals on the next refetch. Not changed (core, outside S10).
- 2026-12-06 · S10 · Fixed an existing test (section 7: a test that is truly wrong): S7's F12 test found
  Hana's room as the card on top with `getByRole("article", { name: "Swipe card: ..." })`, but the swipe
  card is a `div` with that `aria-label` (the article inside is "Room in ..."), so the test could pass
  only when the room arrived in Up next. In a full e2e run it arrives on top and the test failed 3 of 3;
  it now uses `getByLabel`. Nothing is weakened: both arrival cases are checked as before.
- 2026-12-07 · fix after S10 · Reads during a scenario load (closes the two S10 known limits above: the
  mid-load 500 from `queries.matches_for` and the household rank's `next(...)`). The core is unchanged;
  the API holds reads back instead: `HoldWhileLoading` (`web/api/server.py`, replacing
  `RefuseWritesWhileLoading`) answers every API GET 503 `{message, next_step, detail: {"loading": true}}`
  with `Retry-After: 1` while a load runs, and also a read that overlapped one (it began before the
  load, or a whole load ran under it: an epoch moves at the start and end of each load request, and a
  count of load requests in flight covers the moments before the lock is taken and after it is freed),
  whatever that read computed, so no window sees a 500 or half-built rows. Open during a load: `/api/health`
  (the top bar shows the load), `/api/stream` and `/api/signature` (they announce its end), the photo
  files and credits (no database). Writes keep their 200 refusal (R-UX-01). The client treats that 503
  as "still loading", not an error: `retryRead` retries it every 250 ms for up to 15 s, so a panel shows
  its loading state, never its error card; any other failed read is retried once, as before. Only loads
  made through this server are seen (the lock is per process), so a Streamlit window loading against
  the same file is not covered. Rejected: building a preset in one transaction (the clean fix, but
  every service opens its own transaction; too large a core change before the demo).
