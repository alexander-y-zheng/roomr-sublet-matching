# TRACE.md: build log (spec sheet Part D)

Claude Code writes the automatic log after each build step. Each teammate adds their own
**Steering** and **Verification** lines; Claude never fills those in.

---

### 2026-12-01 16:05 EST · Step 0: Spec review (no code)
- Prompt (summary): Read CLAUDE.md and the spec sheet in full. Summarize the architecture in
  10 lines, list anything ambiguous, contradictory or missing that would block steps 1–3, and
  give the plan for build step 1 only. No code yet.
- What was built or changed (files): `demo/TRACE.md` (this file). No code.
- Rule or threshold changes: none. Proposed, waiting for team decisions:
  1. `note_present` comes from the like note (`swipe.note`), never from `request.free_text`,
     or RT-FAIR-01 fails by construction.
  2. Step-free need hidden on the live audience form only (36 of 352 pool candidates are step-free,
     2 at $1,000 or less, so a live answer could dead-end; §16.3 does not test needs).
  3. Feature definitions for `smoking_conflict`, `pets_conflict`, `furnished_match`,
     `private_bath_match`.
  4. Open-ended listings: mark `dates_adjusted=True` when the end date is invented, and only keep
     the real start if it is close to the period start (62 of 81 start in Nov 2026).
  5. Schema additions to §8: `agreement.address` (fictional, R-PRIV-01) and `swipe.synthetic`
     (spec R-DATA-02).
  6. Step 3 checkpoint checks only the eligibility half of the coverage test; the contrast-gap
     half needs the models (steps 4–5).
- Tests run and results: none (no code). Read-only data checks on the frozen snapshot:
  SHA-256 matches FROZEN.md; 983 rows, 905 usable, 443 active and priced, 352 candidates
  (0 duplicates among them; 195 Craigslist, 157 portal). Blank neighborhoods: 330 active rows
  (all Craigslist), 195 of the candidates. Real-date fit with a known end date: spring 153,
  summer 83, fall 1 (CLAUDE.md §12.2 says about 179 / 106 / 2). 3 candidate private rooms are
  priced `whole_listing`.
- What broke and how it was fixed: nothing.
- Open questions for the team: the six proposals above, plus doc fixes (repo root is
  `roomr-sublet-matching/`, not `final-project/`; briefs are in `docs/`; §6.1 and §12.2 counts).
- Steering (team writes this): DRAFT: We answered the six questions Claude raised before any code as
  decisions A-F (for example A: `note_present` comes only from the like note, never from request
  free text, so RT-FAIR-01 holds; B: no step-free need on the live form, so a live answer can't
  dead-end).
- Verification (team writes this): DRAFT: [confirm] We read the 10-line architecture summary against
  the spec sheet and checked the snapshot counts it reported (983 rows, SHA-256 matching FROZEN.md)
  before agreeing to A-F.

### 2026-12-02 10:52 EST · Step 1: Core infrastructure (config, schema, database, clock, events)
- Prompt (summary): The team agreed to A–F. First commit and push the existing data and docs to
  GitHub (`alexander-y-zheng/roomr-sublet-matching`) in small commits, then build step 1 with
  incremental conventional commits.
- What was built or changed (files):
  - Repo: `git init`, `.gitignore` (raw scrape, venvs, `demo.db`, `ml/data/`), `.gitattributes`
    (CSV and JSON stay byte-exact so the FROZEN.md hash holds after a clone; checked). Baseline
    of existing files pushed to `main` in 7 commits; step 1 is on branch `feat/step-1-core`.
  - `CLAUDE.md`: decisions A–F written into sections 7, 8, 11.1, 12.1, 12.2, 14.3, 18 and 22;
    repo paths, snapshot counts and data defaults corrected or recorded; `listing_text` and the
    `expired` approval decision added to section 8 (pending team OK).
  - `demo/requirements.txt` (pinned), `core/config.py`, `core/models.py`, `core/db.py`,
    `core/clock.py`, `core/events.py`, `assets/work_areas.csv`, `pytest.ini`,
    `tests/conftest.py`, `tests/test_flow.py`, `tests/test_privacy.py`, `tests/test_live.py`.
- Rule or threshold changes:
  - From A–F: `LIVE_FORM_OFFERS_STEP_FREE = False` (B), `REAL_START_MAX_LEAD_DAYS = 14` (D).
  - New constants: `LISTING_TEXT_MAX_CHARS = 500`; `DEFAULT_SUBLETTER_ANSWERS` (the middle
    answer of each question, non-smoker, no pet) for the coverage test and Fill demo values.
  - Schema: CHECK constraints on every status column, fixed-answer check on `profile_answer`,
    one swipe per (from, to, listing), notes only on likes, a cancelled match must have a reason,
    an approval targets exactly one match or listing. Timestamps are `NaiveDatetime`.
- Tests run and results: `pytest` 37 passed (`test_flow.py` 29, `test_privacy.py` 3,
  `test_live.py` 4, plus parametrized cases). Checkpoint on the real `demo/demo.db`: WAL and
  foreign keys on; clock +72 h -> 2026-12-11 09:00 with a `clock_advanced` event; reset in 5 ms
  clears all rows and restores the clock. "App starts" can't be checked until `app.py` (step 7).
- What broke and how it was fixed:
  1. I overwrote an existing root `.gitignore` (written by the interrupted first attempt of this
     step) without reading it. Restored it byte-identical from Claude Code's file-history backup
     before the first commit.
  2. SQLModel 0.0.50 maps `datetime` to `UTCDateTime` and rejects naive values. Annotated the
     timestamp fields `NaiveDatetime` (no `tzdata` dependency needed).
  3. Two CHECK constraints on `match` had the same name; renamed one.
  4. The wall-clock scan flagged a test comment that quoted the rule; reworded the comment.
- Open questions for the team:
  1. OK to keep `listing.listing_text` and the approval decision `expired` (CLAUDE.md section 8)?
  2. Listings built from real scraped rooms: should they carry `synthetic=True`? The sublessor,
     household and offer are synthetic, the room facts are real. The schema defaults to True;
     please decide before step 3.
  3. OK with the default habit answers above for the coverage test?
  4. The GitHub repo is public, and `data/processed/` and `data/interim/` include scraped street
     addresses (unit numbers removed) and post text. `data/README.md` calls processed data
     shareable; please confirm the team is fine with it being public.
  5. Review and merge `feat/step-1-core` into `main` (open a pull request on GitHub).
- Steering (team writes this): DRAFT: We had Claude commit the existing data and docs in small
  commits before writing new code, and keep step 1 on its own branch for review. Claude flagged that
  the public repo held scraped addresses; we decided to take all scraped data out of git (next
  entry).
- Verification (team writes this): DRAFT: [confirm] We reviewed the step 1 PR before merging: [what
  you looked at, e.g. that the overwritten `.gitignore` was restored and pytest showed 37 passed].

### 2026-12-02 · Step 1 follow-up: scraped data removed from git
- Prompt (summary): Gitignore the scraped data tables, then ignore all scraped data and rewrite
  the history.
- What was built or changed (files): `.gitignore` now excludes `data/interim/`,
  `data/processed/`, `demo/data_frozen/listings_*.csv` and `data/reference/zcta_lookup_cache.json`
  (keyed by scraped listing coordinates). The files stay on disk. History of `main` and
  `feat/step-1-core` rewritten with `git filter-branch` so no commit contains them; both
  branches force-pushed. CLAUDE.md section 6.1 says how teammates get the snapshot (outside git,
  checked against the SHA-256 in FROZEN.md). Answers open question 4 above.
- Rule or threshold changes: none.
- Tests run and results: see the step 1 entry; rerun after the rewrite.
- What broke and how it was fixed: nothing.
- Open questions for the team: anyone who cloned before the rewrite must re-clone. GitHub may keep
  old commits reachable by their SHA for a while; GitHub Support can purge them if needed.
- Steering (team writes this): DRAFT: Our call, beyond what Claude proposed: ignore all scraped data
  and rewrite history, not just gitignore the tables, because the repo is public. The snapshot is
  shared outside git and checked against its SHA-256.
- Verification (team writes this): DRAFT: [confirm] After the force-push we checked on GitHub that
  no commit holds `data/processed/` or the listings CSVs, and [re-cloned / told teammates to
  re-clone].

### 2026-12-02 11:56 EST · Step 2: Pricing, commute, features, rules, simulated checks
- Prompt (summary): Read the sections step 2 depends on and give a short plan (files, functions,
  tests, CLAUDE.md changes); then, after the team's OK on changes 1–5, build step 2.
- What was built or changed (files):
  - New: `core/snapshot.py` (usable rows, neighborhood cleaning and fill, blank facts as False,
    hash check), `core/commute.py`, `core/pricing.py`, `core/features.py`, `core/rules.py`,
    `core/verification.py`, `assets/zip_names.csv` (35 ZIPs), `tests/test_rules.py`,
    `tests/test_matching.py`.
  - Changed: `core/config.py` (constants below), `tests/test_privacy.py` (feature lists in
    RT-FAIR-01; loader columns), `CLAUDE.md` sections 4, 6.1, 6.2, 10, 11.2, 13.1, 17, 22.
  - All step 2 modules are pure: no database writes. `services.py` (step 5) applies results.
- Rule or threshold changes (team OK'd 1–5 from the plan; 6–7 picked by the team mid-step):
  1. `core/snapshot.py` added to the layout (section 4).
  2. Rule-score parts (section 11.2): `price_fit = clip((1 - price_ratio) / 0.3)`,
     `commute_fit = clip((90 - commute) / 85)`, `habit_match` = mean of six parts. Refinement
     while building: the bedtime part is `bedtime_match` (0/1), because section 12.1 has no
     bedtime distance feature. New config: `RULE_PRICE_FULL_CREDIT_UNDER`,
     `RULE_COMMUTE_BEST_MIN`, `RULE_COMMUTE_WORST_MIN`, `ORDINAL_MAX_DIFF`.
  3. Simulated checks are pure; services count tries and lock (section 10).
  4. Entire units priced `per_bedroom` are not comparables (`COMP_PRICE_BASIS`).
  5. ZORI: the ZIP's latest month over the snapshot's `zori_zip_month`; widest group is
     "the Boston area" (`BOSTON_AREA_LABEL`); a listing is never its own comparable.
  6. Neighborhood fallback: `city` is blank on all 661 rows with a blank neighborhood, so a
     hand-made `assets/zip_names.csv` names the 35 ZIPs with no labeled row (`ZIP_NAMES_CSV`).
  7. Light name cleanup: case/space variants merged, pipe lists reduced to the most frequent
     part, names containing a digit treated as blank (possible street address, R-DATA-01).
  - Also: `BLANK_MEANS_FALSE` adds `parking` and `air_conditioning` to section 6.1's list (same
    reasoning: never claim an unstated feature); `STATED_PREFERENCES` stay nullable.
  - Test table (section 17) gains `test_TC_PRICE_01_price_reference`. Part C IDs that differ from
    section 17 are listed in CLAUDE.md section 22.
- Tests run and results: `pytest` 129 passed (step 1's 37 plus 92 new, counting parametrized
  cases). With the snapshot hidden: 126 passed, 3 skipped (the real-snapshot tests skip, as
  intended for teammates who don't have the file yet). Real-data checks: 905 usable rows,
  662 neighborhoods filled, none fall through to "ZIP … area"; ZORI factors 0.93–1.45 (436 rows
  unchanged); Riley-style $650 Back Bay studio vs. $2,519 nearby median gets PRICE_LOW.
  "App starts" can't be checked until `app.py` (step 7).
- What broke and how it was fixed:
  1. pandas 3 turns `None` into `NaN` in string columns, which broke the name cleaning; it now
     works on plain lists.
  2. I first wrote spec-sheet section numbers into CLAUDE.md section 22 without checking; read
     the spec sheet and corrected them (B4b Module 2; Modules 5–6).
- Open questions for the team:
  1. **R-FLAG-01 vs. the pool (blocks step 3):** 20 of the 349 real pool candidates price under
     60% of their comparable median, mostly cheap rooms the $1,000 budget step needs. Options:
     leave them out of the pool, load them flagged (realistic; staff clear them), or don't run
     the price check on seeded rooms.
  2. **Scrape data quality (for the data teammate):** some Craigslist rows tagged
     `private_room` / `per_room` look like whole apartments (Quincy: $3,000–3,500 for 1–2 beds),
     which raises Quincy's room median to $3,000. Also 86 usable rows are named just "Boston"
     and 9 "BOSTON-North End/North Station area" (the ZIP fill spreads labels like that). Fine
     for step 2; worth a look before CF reasons say "the room in Boston".
  3. Spot-check `assets/zip_names.csv` (one place name per ZIP).
  4. Still open from step 1: `listing_text` and `expired`; `synthetic=True` on scraped rooms
     (needed before step 3); the default habit answers.
- Steering (team writes this): DRAFT: We OK'd plan changes 1-5 and picked 6-7 mid-step (the
  hand-made ZIP name table and the light neighborhood name cleanup). We answered the R-FLAG-01 vs.
  pool question in the team review below.
- Verification (team writes this): DRAFT: [fill in] e.g. We spot-checked `assets/zip_names.csv` as
  Claude asked (one place name per ZIP) and [what you found].

### 2026-12-02 · Step 2 follow-up: PR #2 review fixes
- Prompt (summary): Copilot reviewed PR #2; review its comments and fix them.
- What was built or changed (files): `core/snapshot.py` counts pipe-list parts by spelling key
  before picking the most frequent (`Back Bay|BACK BAY|BackBay|Fenway|Fenway` is Back Bay, not
  Fenway). `core/features.py`: `ListingFacts` keeps nullable coordinates (Listing.lat/lon are
  nullable), and `pair_features` refuses with a clear message only when it would have to
  estimate the commute without them. One regression test each.
- Rule or threshold changes: none.
- Tests run and results: `pytest` 131 passed. Real snapshot unchanged: 905 usable rows,
  662 filled names, 63 distinct names (its pipe lists use a single spelling each).
- What broke and how it was fixed: the two review findings above.
- Open questions for the team: for step 5, listings created from the sublessor form need
  coordinates; services.py should set them from the ZIP centroid (`zcta_centroids.csv`) when
  the form has none.
- Steering (team writes this): DRAFT: We had GitHub Copilot review PR #2 as a second opinion on
  Claude's code, and had Claude fix its comments instead of merging on Claude's own tests alone.
- Verification (team writes this): DRAFT: [confirm] We read both fixes and their regression tests in
  the PR (the `Back Bay|BACK BAY|...` pipe-list case) and saw 131 tests pass before merging.

### 2026-12-02 12:32 EST · Step 2 follow-up: team review fixes
- Prompt (summary): Team decisions after reviewing steps 1–2, to land in PR #2 without a
  separate OK: commute transfer allowance, wider off-platform patterns, the four step 3
  blockers (R-FLAG-01 vs. the pool, synthetic flag, default answers, listing_text/expired).
  Do not start step 3.
- What was built or changed (files):
  - `core/config.py`: `TRANSIT_TRANSFER_MIN = 8`; three widened or new `OFF_PLATFORM_PATTERNS`;
    `SYNTHETIC_BADGE`, `SYNTHETIC_REAL_FACTS_BADGE`.
  - `core/commute.py`: the allowance is added to every trip that uses the T.
  - `core/models.py`: CHECK `synthetic = 1` on `listing`. The local `demo.db` was rebuilt
    (gitignored, no seeded data yet).
  - `core/snapshot.py`: missing dates are stored as None instead of pandas NaT (NaT passes an
    `isinstance(date)` check and breaks date comparisons; found while counting for 3a).
  - Tests: `test_rules.py` (transfer allowance, new pattern cases, None dates),
    `test_flow.py` (every listing synthetic).
  - `CLAUDE.md`: sections 3, 6.3, 8, 9 (R-FLAG-01, R-DATA-02), 11.3, 12.2, 13.2, 14.6, 15.2,
    16.3 and 22.
- Rule or threshold changes:
  1. Commute (section 11.3): +8 min transfer allowance on every transit trip; walk-only trips
     unchanged; 5–90 min clamp kept. Mission Hill -> Kendall Square: 20 -> 28 min (via Fenwood
     Road). Quincy -> Kendall Square: 52 -> 60 min (via Wollaston). Points are the median
     coordinates of the usable rows in each neighborhood (42.3311, -71.1034 and 42.2581, -71.0153).
  2. Off-platform (section 13.2): now flags "send me the deposit", "send us a deposit",
     e-transfer / etransfer / e transfer, "pay the deposit before you see it" (and "pay before
     seeing / viewing"). "pay the deposit on the platform" and "I study cryptography" are not
     flagged.
  3a. R-FLAG-01 vs. the pool: **the team's first option did not work, so the fallback is used.**
     Count, using section 12.2's date rules (fixed period when real dates cover >= 60% of a
     period, open-ended rooms to any period they are available by, all others re-datable):
     with all 349 candidates, 48 rooms at <= $1,000 (21 fixed to spring, 27 flexible): every
     period can reach 12, with 3 rooms to spare. Without the 20 flagged rooms: 33 rooms (21
     fixed to spring, 12 flexible), short of the 36 needed; summer and fall together get at
     most 12 of the 24 they need. ($1,000–1,400 is fine either way: 140 rooms without them.)
     So the flagged rooms stay, seeded pool rooms skip the price check, and the data card
     (step 3) must say so. Listings created through services.py are still checked.
  3b. Every demo listing has `synthetic=True`; scraped rooms show "Synthetic · real room facts".
  3c. Coverage-test default habit answers kept (middle answer, non-smoker, no pet).
  3d. `listing.listing_text` and the approval decision `expired` kept; "pending team OK" removed.
- Tests run and results: `pytest` 144 passed (131 before; +1 transfer allowance, +6 flagged
  and +4 clean pattern cases, +1 None dates, +1 synthetic listings).
- What broke and how it was fixed:
  1. The NaT dates above (`fix(core): store missing snapshot dates as None`).
  2. A scripted edit of the regex patterns garbled the backslashes; nothing was written to
     `config.py` (the edit checks failed first) and the patterns were edited by hand instead.
  3. The new transfer test first failed on its own fixture (1/69 of a degree is not exactly a
     mile); loosened that tolerance.
- Open questions for the team:
  1. The four opener listings (section 15.3) are seeded but go through landlord approval on
     stage. Under 3a they are created through services.py and so are price-checked: pick
     openers that pass it (step 6), or say if they should skip it like the pool.
  2. Spec sheet sections that need the same changes: B5 R-FLAG-01 and B2 Scraped Boston
     Listings (3a: the seeded pool is not price-checked); B5 R-DATA-02 and B2 Synthetic Data
     (3b: the "Synthetic · real room facts" label); optionally B5 R-FLAG-01's example list
     (e-transfer, 2). Decisions 1, 3c and 3d are below the spec sheet's level of detail.
- Steering (team writes this): DRAFT: After reviewing steps 1-2 ourselves we changed four things: +8
  min transfer allowance on T trips (straight-line riding ignores line changes), wider scam phrases
  ("send me the deposit", e-transfer), every listing labeled synthetic ("Synthetic · real room
  facts" on real rooms), and kept `listing_text` / `expired`. Our first choice for scam-priced pool
  rooms (leave them out) left too few cheap rooms, so we accepted the fallback for now (reversed in
  step 5 Part 0).
- Verification (team writes this): DRAFT: [confirm] We checked the commute examples (Mission Hill ->
  Kendall 20 -> 28 min) against [a trip planner / our own experience] and [what else].

### 2026-12-02 14:30 EST · Step 3: Training data generator (pool, users, swipes, data card)
- Prompt (summary): Pull main and branch `feat/step-3-generator`. Phase 1: read sections 6.1,
  6.3, 11.1, 12.2, 15.2, 16.3, 18 and 22 and give a plan (files and functions, where eligibility
  lives, hidden preferences with numbers, how catch-all names like "Boston" get a cluster, tests,
  CLAUDE.md changes); stop for an OK. The team OK'd the plan. Phase 2: build the pool exactly as
  in section 12.2 (decision 3a on low-price rooms), about 300 subletters, households, about 9,000
  subletter swipes plus household swipes, outcomes, CSVs and the data card; tests; report;
  commits; this entry. Don't tune hidden preferences on model results; don't start step 4.
- What was built or changed (files):
  - New: `core/eligibility.py` (section 11.1 as one pure function, `check_eligibility`, which
    reports every failed check by name; shared with step 5's `matching.py`), `ml/__init__.py`,
    `ml/generator_config.py` (hidden preferences, imported only by the generator),
    `ml/generate_training_data.py`, `ml/DATA_CARD.md` (written by the generator), `tests/test_ml.py`.
  - Changed: `tests/test_matching.py` (eligibility tests), `tests/test_live.py` (coverage,
    eligibility half), `tests/conftest.py` (session fixture that runs the generator once),
    `core/rules.py` (docstring points to `eligibility.py`), `CLAUDE.md` sections 4, 11.1,
    12.2, 15.2 and 22.
  - Generated (gitignored): `ml/data/listings.csv` (200), `users.csv` (300 subletters +
    200 sublessors), `swipes.csv` (12,013), `outcomes.csv` (1,407).
- Rule or threshold changes (team OK'd the plan):
  1. Eligibility lives in `core/eligibility.py` (sections 4, 11.1).
  2. The generator picks the 15 not-live rooms (`demo_status`: 9 filled, 6 pending_landlord;
     5 per period, all over $1,400); step 6 loads them as they are (sections 12.2, 15.2).
  3. `outcomes.csv`, household columns in `listings.csv`, `seq` on swipes (section 12.2 step 7).
  - Hidden preferences as in the plan. The two base-rate offsets were set once by bisection,
    before any model existed: `SUBLETTER_OFFSET = 3.1` (target ~35%), `HOUSEHOLD_OFFSET = 2.0`
    (target ~45%). Nothing else was adjusted after seeing output.
  - Clusters: four named clusters. Names not listed fall back to the ZIP's majority cluster
    (across all usable rows), then the nearest cluster centre. "Boston" in 02116 -> Back Bay /
    South End / Downtown / JP; "Boston" in 02135 -> Allston / Brighton / Brookline; far
    suburbs (Lynn, Salem, Quincy, Dedham, ...) by nearest centre.
- Tests run and results: `pytest` 187 passed (144 before; +24 eligibility cases, +1 coverage,
  +18 generator). With the snapshot path missing: 166 passed, 21 skipped. Generator run: about
  5 s; two runs are byte-identical. The synthetic top-up path was smoke-tested by raising
  `MIN_ELIGIBLE` to 14 in-process (4 top-ups, then coverage passed); not used at 8.
- Report:
  - Pool: 349 candidates, 200 real rooms, **0 synthetic top-ups**, **no target missed**.
    Spring 67 rooms (0 dates adjusted, 12 at <= $1,000, 25 at $1,000–1,400); summer 67 (49
    adjusted: 35 open-ended, 14 re-dated; 12; 27); fall 66 (all 66 adjusted: 50 open-ended, 16
    re-dated; 12; 24). Sources: Craigslist 120, portal 80. Largest neighborhood: Cambridge,
    24 rooms (12.0%). 15 pool rooms are under 60% of their comparable median (8 summer, 7 fall),
    kept under decision 3a.
  - Coverage (eligibility half): lowest count **12** (minimum 8), at spring $1,000, fall $1,000
    and fall $1,050; no cell below 8.
  - Like rates: subletters 34.8% over 8,475 swipes (budget-focused 41.1%, commute-focused
    36.3%, lifestyle-focused 24.6%); households 45.9% over 3,538 swipes. All between 10% and 70%.
  - Mutual likes: 1,407 (76.8% worked out). 788 likes carry a note. 39 subletters had fewer
    than 30 eligible rooms (none had zero).
- What broke and how it was fixed:
  1. A long shell heredoc with nested quotes failed to parse; nothing was written. The test
     files were written with the file tools instead.
  2. Integer columns (`budget`, `beds`) printed as `1200.0` because of blanks in mixed rows;
     they are now written as nullable integers.
  3. The data card named one lowest-coverage cell where three tie at 12; it now lists all.
- Open questions for the team:
  1. Step 4: section 12.5 asks to print learned effects next to the hidden preferences, but
     `train.py` may not import `generator_config`. Option: the generator also writes
     `ml/data/hidden_truth.json`, which `train.py` reads only for that printout (never for
     training). Decide before step 4.
  2. Lifestyle-focused subletters like fewer rooms (24.6%), because their habit weight is
     2.0. That is the data as specified, not a bug; say if you want different persona weights
     before step 4 trains on it.
  3. Spot-check the fallback clusters in `ml/DATA_CARD.md` (for example Dedham and Norwood go
     to Allston / Brighton / Brookline by nearest centre).
  4. Review and merge `feat/step-3-generator`.
- Steering (team writes this): DRAFT: We made Claude plan first and OK'd the plan, and set two
  limits: don't tune the hidden preferences on model results, and don't start step 4.
- Verification (team writes this): DRAFT: [fill in] e.g. We read `ml/DATA_CARD.md`: rooms per
  period, 0 synthetic top-ups, largest neighborhood 12%.

### 2026-12-02 · Step 3 follow-up: PR #3 review fixes (Copilot)
- Prompt (summary): view Copilot's review comments on PR #3 and fix them.
- What was built or changed (files):
  1. Comment "the data card says the CSVs hold no post ID, but `source_listing_id` is the
     snapshot's `listing_id` (`source:native_id`)": correct. `ml/generate_training_data.py`
     (data-card text and module docstring) now says the one internal identifier is kept for
     provenance only (tracing a room to its snapshot row, excluding it from its own price
     comparables), is never a model feature and is never displayed. `ml/DATA_CARD.md`
     regenerated. `core/snapshot.py` docstring had the same overclaim and now names
     `craigslist_post_id` as the dropped column and `listing_id` as kept.
  2. Comment "the synthetic top-up fallback has no automated test": correct (the real pool needs
     none). `tests/test_ml.py` adds five snapshot-free tests on hand-made pools with forced
     deficits: every period x budget cell reaches `MIN_ELIGIBLE`; the number added equals the
     lower bound (each period's largest deficit, since a room serves one period); with and
     without a candidate priced under the budget; real rows kept unchanged and the input not
     modified; top-ups are synthetic, live, on their period's dates, with no scraped ID and the
     next pool_ids; no-op when coverage passes; deterministic.
- Rule or threshold changes: none.
- Tests run and results: `pytest -q`: 193 passed (6 new test cases).
- What broke and how it was fixed: two first-draft assertions were too strict (a numpy bool
  compared with `is False`; rent assumed at least `BUDGET_MIN`, but a candidate at $900 is a
  valid top-up rent); fixed before the run.
- Open questions for the team: none new.
- Steering (team writes this): DRAFT: Copilot reviewed PR #3; we had Claude fix both comments,
  including the data card's overclaim that no post ID is kept (`source_listing_id` is kept for
  provenance only).
- Verification (team writes this): DRAFT: [confirm] We read the corrected data card wording and
  [what else].

### 2026-12-02 17:42 EST · Step 3 follow-up: unit size from `beds`, step 3 answers
- Prompt (summary): `beds` for a scraped private room is usually the room on offer (data
  dictionary: "Craigslist: unit BR"), so 126 pool rooms read "1-bedroom apartment ... 1
  roommate staying" and 11 read "0-bedroom". Say "shared apartment" with 1–2 roommates from the
  distribution when beds <= 1 or blank; "N-bedroom apartment" and beds - 1 roommates only when
  beds >= 2. Team answers to the step 3 open questions: (1) yes, write
  `ml/data/hidden_truth.json`, read by `train.py` only for the printed comparison; (2) keep the
  persona weights; (3) accept the fallback clusters. Regenerate, test, report data card
  changes, commit, push, log. PR #3 will then be merged.
- What was built or changed (files):
  - `ml/generator_config.py`: `ROOMMATES_IF_BEDS_UNKNOWN` renamed `ROOMMATES_IF_SHARED`
    (1 or 2, equal odds), with the reason in a comment.
  - `ml/generate_training_data.py`: new `unit_bedrooms(row)` (beds >= 2, else None);
    `describe` and `add_households` use it. The shared-apartment roommate count has its own
    seeded stream (`roommates`), like every other step. New `hidden_truth()` writes
    `ml/data/hidden_truth.json` (gitignored): every `generator_config` constant except the note
    templates, each pool room's cluster, and each subletter's hidden draws by `user_id`.
    Data card text updated for both.
  - `tests/test_ml.py`: `test_unit_size_and_roommates_follow_beds`,
    `test_hidden_truth_file`; the byte-identity test now covers `hidden_truth.json`.
  - `CLAUDE.md` sections 12.2 step 8 and 22.
  - The same fix also covers the 26 rooms with blank `beds`, which used to read "Private room
    in a apartment".
- Rule or threshold changes: the three answers above, recorded in CLAUDE.md section 22.
  Below the spec sheet's level of detail.
- Tests run and results: `pytest -q`: 195 passed (193 before, +2).
- Data card changes after regenerating:
  - Unchanged: the pool (349 candidates, 200 real rooms, 0 top-ups, per-period counts, dates
    adjusted, price bands, sources, largest neighborhood), coverage (lowest 12, none below 8),
    the 15 not-live rooms, 15 low-price rooms kept, and the 8,475 subletter swipes.
  - Descriptions: 163 "shared apartment", 18 2-bedroom, 14 3-bedroom, 4 4-bedroom, 1
    5-bedroom. Roommates: 91 rooms with 1, 104 with 2, 5 with 3.
  - Changed because household answers were redrawn: the old code took the blank-beds roommate
    draw from the `households` stream, so moving it shifts every later room's answers
    (smoking_ok, pets_ok, habits). Subletter like rate 34.8% -> 36.1% (commute-focused 36.3%
    -> 36.7%, budget-focused 41.1% -> 43.2%, lifestyle-focused 24.6% -> 26.0%); notes 788 ->
    799; household swipes 3,538 -> 3,642, like rate 45.9% -> 47.0%; mutual likes 1,407 ->
    1,509; worked out 76.8% -> 77.6%. Nothing in the hidden preferences changed. The team's own
    CF check (41% vs. 36% later likes in the favourite early cluster) was run on the old data
    and may move slightly.
- What broke and how it was fixed: the shell's default `python` lacks Faker; the generator and
  tests were run with `.venv\Scripts\python.exe`.
- Open questions for the team: none new. Step 4 plan follows separately.
- Steering (team writes this): DRAFT: We caught a bug in the generated descriptions: a scraped
  private room's `beds` is the room, not the unit, so 126 rooms read "1-bedroom apartment ... 1
  roommate" and 11 "0-bedroom". We gave Claude the rule to use. We also answered the step 3
  questions: `hidden_truth.json` for the printout only, keep the persona weights, accept the
  fallback clusters.
- Verification (team writes this): DRAFT: We ran our own CF check on the generated swipes (41% of
  later likes in a subletter's favourite early cluster vs. 36% elsewhere) to confirm the clusters
  are learnable. [confirm: anything checked on the new descriptions]

### 2026-12-02 18:09 EST · Step 4: Content models, collaborative filtering, model card
- Prompt (summary): Part 1: plan step 4 from sections 11.2, 11.5, 12 and 17 (functions in
  `ml/train.py` and `core/cf.py`; split by subletter for model A and by listing for model B, with
  early stopping and CF calibration on the training side only; CF without leakage in the learning
  curve; exact precision@5 definitions and candidate sets; model card contents; tests; whether
  `models/` is committed) and stop. The team OK'd the plan, including decisions 1–5 below. Part
  2: build on `feat/step-4-models`; features only from `pair_features`, monotone constraints from
  `features.monotone_constraints`, deterministic runs; the comparison table and the learning
  curve; print (not save) learned effects next to `hidden_truth.json`; the six named tests,
  under about 30 s; report the results as they are, without changing the generator or the
  hidden preferences; commit, push, log, stop.
- What was built or changed (files):
  - New: `core/cf.py` (similarity model, raw score, calibration loader, CF weight, blend, most
    similar liked room, training-swipe loader), `ml/train.py`, `models/` (`content_a.txt`,
    `content_b.txt`, `baseline_lr.joblib`, `cf_calibration.json`, `model_card.json`; committed).
  - Changed: `core/features.py` (`as_bool`, `as_date`, `from_record` on the three input classes,
    moved from the generator: output byte-identical), `ml/generate_training_data.py` (uses
    them), `core/config.py` (deterministic LightGBM settings, validation fraction, early stopping
    rounds, calibration folds, `HYBRID_TABLE_K`, `EVAL_FROM_SEQ`, `EVAL_MIN_SWIPES`),
    `tests/conftest.py` (`trained` fixture), `tests/test_ml.py`, `CLAUDE.md` sections 11.2,
    12.5 and 22.
  - Branch: PR #3 was merged before the step 3 follow-up commits were pushed, so main does not
    have them (`hidden_truth.json`, the `beds` fix). `feat/step-4-models` is based on
    `feat/step-3-generator` (main + those 4 commits); merging step 4 brings them in.
- Rule or threshold changes (team OK'd): 1 `w = 0` without CF evidence (no swiped room similar
  to this one; in practice rooms in another period); 2 model B also leaves out every pair with a
  held-out subletter; 3 the shipped boosters are the evaluated ones; 4 every method ranks the
  same cards (held-out subletters' swipes 16–30, users with at least 20 swipes); 5 these details
  in section 12.5. Spec sheet: B5 R-ML-03 may add "zero when no swiped room is similar".
- Tests run and results: `pytest -q`: 207 passed, 1 xfailed, 22.6 s (195 before; +13). The
  xfail is `test_ML_hybrid_curve` (below), marked `strict=True` so it flags as soon as it passes.
  Training run: about 5 s; two runs (one with `hidden_truth.json` deleted) give byte-identical
  boosters, calibration and model card.
- Results (held-out: 60 subletters, 40 listings; evaluation set 55 subletters, 816 cards):
  - Comparison table (mutual likes; ROC AUC, precision@5 ± se): random 0.500, 0.181 ± 0.020;
    rule score 0.721, 0.276 ± 0.030; logistic regression 0.868, 0.356 ± 0.034; LightGBM content
    0.871, 0.345 ± 0.034; hybrid after 10 swipes 0.863, 0.349 ± 0.035. Models clearly beat the
    rule score and random. LightGBM and logistic regression are tied within noise.
  - AUC on each side's held-out people: model A (subletter likes) LightGBM 0.866, logistic 0.848,
    rule 0.714; model B (household likes, held-out listings) LightGBM 0.737, logistic 0.749, rule
    0.576. Model B has little data (1,810 fit rows after leaving out held-out subletters).
  - Learning curve (precision@5 of subletter likes, k = 0 / 5 / 10 / 15): random 0.401 at every
    k; content-only 0.669 at every k (flat, as expected); CF-only 0.404 / 0.520 / 0.560 / 0.560
    (starts at random and rises, as expected); hybrid 0.669 / 0.673 / 0.665 / 0.655. Hybrid
    minus content: 0.000 / +0.004 / −0.004 / −0.015, each with se about 0.015.
  - **Hybrid does not beat content-only.** It equals content at k = 0 (by construction) and stays
    within noise of it after that; at k = 10 it is 0.004 below, so the section 12.5 sanity test
    fails (xfail above). Not a bug, as far as I can tell: CF is calibrated (mean p_cf 0.36 vs. a
    0.40 like rate) and has real signal on its own (AUC 0.735 at k = 10), but it mostly repeats
    what content already knows. Even the best blend fitted on the test cards themselves lifts AUC
    only from 0.861 to 0.864. The spec's fixed weight (w = 0.5 at k = 10) gives CF more say than
    that. Not tuned: generator, hidden preferences and the weight rule are unchanged.
  - CF recovers the hidden clusters unevenly (rooms are co-swiped only within a period): a
    room's 5 most similar rooms share its cluster 50% of the time in spring (chance 27%), 36%
    in summer (chance 28%), 37% in fall (chance 32%). Favourite-cluster like rate over all
    subletter swipes: 45% vs. 33% elsewhere.
  - Learned vs. hidden (model A, logit scale): commute is flat to about 25 min then falls
    steeply (shape recovered; size smaller, −4.9 at 75+ min vs. −13 to −21 hidden). Price is
    mild to 0.85 then steeper from 0.9 (cliff recovered; −2.0 at 1.0 vs. −4.7). Smoking conflict
    −1.6 vs. −5.0 and pets conflict −4.2 vs. −6.0 (right sign, shrunk). The bedtime × lively
    interaction is not recovered (−0.32 lively vs. −0.38 other; hidden −1.74 vs. −0.69): model A
    has no household-noise feature. Top features: A commute, pets conflict, price ratio, smoking
    conflict; B cleanliness, coverage, bedtime, noise, note present.
- What broke and how it was fixed:
  1. A long shell heredoc for the tests failed to parse (as in step 3); nothing was written. The
     tests were written to a file with the file tool and appended.
  2. `test_TC_CF_01_weight`'s first fixture gave two rooms cosine 0; fixed the fixture.
  3. Choosing the 3 most-liked rooms of a cluster for the CF test measured popularity, not
     cluster taste; the data test now compares liking 3 rooms in the cluster with liking 3 in
     another cluster of the same period. The printed "chance" baseline first counted rooms in
     other periods; it is now within the period.
  4. The test run took 33 s; pre-sorting each user's history cut training from 8 s to 5 s
     (model card byte-identical) and the suite to 22.6 s.
  5. LightGBM 4.7 deprecates `eval_set`; switched to `eval_X` / `eval_y`.
- Open questions for the team:
  1. Hybrid vs. content (above): accept the result as it is and keep the xfail; or change the
     test to "not worse than content by more than its standard error"; or revisit the CF weight
     rule (for example a smaller weight or a larger `CF_K`). The last is a model change: it would
     need to be decided without looking at more held-out results.
  2. Live demo (L5) shows CF on stage: "Because you liked the room in ..." still works (CF has
     signal), but the deck re-ordering after swipes will mostly be CF moving cards within what
     content already ranks well. Fine for the story, but don't claim on stage that hybrid ranks
     better than content.
  3. Model B uses 1,810 fit rows; logistic regression edges it on household AUC (0.749 vs. 0.737).
  4. Merge `feat/step-4-models` (it also carries the step 3 follow-up commits).
- Steering (team writes this): DRAFT: We set the guardrails before building: split by person, no
  leakage, report results as they come out, no generator changes. When the hybrid didn't beat the
  content model, we didn't tune toward it: we accepted the result, made the test non-inferiority,
  and decided never to claim on stage that the hybrid ranks better.
- Verification (team writes this): DRAFT: [confirm] We read the comparison table and learning curve
  in `models/model_card.json` ourselves before deciding (hybrid 0.665 vs. content 0.669 at k = 10).

### 2026-12-02 19:25 EST · Step 5: Matching, services, flow tests
- Prompt (summary): record the step 4 decisions (accept the hybrid result, non-inferiority test,
  `CF_K = 10` stays, model B stays LightGBM) as the first commit on `feat/step-5-matching`; plan
  step 5 and stop; after the OK ("those look good, please start building") build
  `core/matching.py`, `core/services.py` and the section 17 tests for step 5, the full
  TC_LIVE_01 and an L5 test; report failing contrast-gap cells and stop rather than lower
  `CONTRAST_MIN_GAP` or change the pool (decision F); report the re-score time after a swipe.
- What was built or changed (files):
  - `CLAUDE.md`: step 4 decisions (sections 12.3, 12.5, 17, 22, with the list of documents that
    claim hybrid "pulls ahead"); step 5 decisions 1–10 (sections 3, 8, 10, 11.4, 11.5 with the
    full reason / watch-out template table, 11.6, 13.2, 16.3, 22).
  - `core/config.py`: `HYBRID_NONINFERIORITY_SES`, `SCHOOL_NAMES`, `MESSAGE_MAX_CHARS`, watch-out
    thresholds, answer labels, `TOP_PICK_SETTING`, `GENERATED_PERSONA_PREFIX`, `RESCORE_TARGET_MS`.
  - `core/models.py`: staff item kind `note_flag` (the CHECK constraint changes, so an existing
    `demo.db` must be recreated; step 6's reset will do it).
  - `core/events.py`: the full event-kind list, `log_event(at=...)` for due-time events,
    `notifications_for` / `notification_text` (notifications are events, decision 2).
  - `core/matching.py` (new): model loading with the hybrid -> content -> rules fallback and its
    label; CF state rebuilt from training swipes plus demo swipes (cached on the swipe count);
    batched scoring; reasons and watch-outs from `pred_contrib` with the fill rules; card data
    (`ListingCard`, `SubletterCard`, first name, school, dates, answers, note and badge only on the
    household side); subletter deck, sublessor deck, both Likes you lists, top pick, audience
    spotlight, ranking before/after, contrast-pair picker.
  - `core/services.py` (new): every section 7 transition (sign-up and school check, audience
    profile, listing creation with price reference and red flags, landlord decisions, resend,
    staff Clear / Confirm fraud, swipes and matches, chat with flagging, propose, roommates,
    landlord approval of the subletter, fictional address, signing, payments, move-in, room
    checked, outcome, withdraw, 48 h reminder and 72 h expiry, clock, switches, contrast pair,
    top pick). Every refusal returns what happened and what to do next (R-UX-01) and logs
    `action_refused`.
  - Tests: `tests/factories.py`, `tests/pool_loader.py` (loads the real pool into a temp
    database, no `seed/` yet), fixtures `world` and `pool` in `tests/conftest.py`; new tests in
    `test_flow.py`, `test_matching.py`, `test_rules.py`, `test_live.py`, `test_privacy.py`;
    `test_ML_hybrid_curve` is now the non-inferiority test.
- Rule or threshold changes: step 5 decisions 1–10 as recorded in CLAUDE.md section 22. No
  threshold changed. `CONTRAST_MIN_GAP` and the pool are unchanged (decision F).
- Tests run and results: `pytest -q`: 240 passed, 1 xfailed (strict) in 56 s.
  - **TC_LIVE_01 eligibility half: passes** (950 cells, at least 12 eligible live rooms each).
  - **TC_LIVE_01 contrast gap, default-answer grid (750 cells): passes.**
  - **TC_LIVE_01 contrast gap, 200 random habit cells: fails, 29 cells under 0.30** (smallest gap
    0.071, median gap over all 950 cells 0.745). Recorded as
    `test_TC_LIVE_01_coverage_random_habits`, strict xfail, pending the team. In every failing
    cell the worst match is about 0.01, and no room scores above 0.32, so there is no strong match
    to contrast with. 24 of the 29 are smokers (24 of the 61 random smokers fail; 0 of the 70
    non-smokers fail). 27 are pet owners (27 of 112). The pool explains it: of 185 live
    households, 12 allow smoking and 3 allow smoking and pets (spring: 0). 13 of the 29 are at
    $1,150 or less. Failing cells (period, budget, work area: gap; smoking / pets):
    summer $1,000 Seaport 0.071 (yes/pet); summer $1,000 Davis 0.103 (yes/pet); spring $1,000
    Back Bay 0.107 (yes/pet); spring $1,000 Fenway 0.123 (yes/pet); summer $1,000 Davis 0.140
    (outside/pet); spring $1,100 Downtown 0.141 (yes/pet); summer $1,150 Waltham 0.153
    (yes/pet); summer $1,000 Northeastern 0.159 (outside/pet); summer $1,050 Davis 0.163
    (yes/pet); spring $1,000 Waltham 0.189 (outside/none); fall $1,550 Davis 0.209 (yes/pet);
    summer $1,000 Northeastern 0.209 (outside/pet); spring $1,150 Seaport 0.211 (yes/pet);
    summer $1,300 Back Bay 0.223 (yes/pet); summer $1,350 Waltham 0.223 (yes/pet); fall $1,250
    Downtown 0.235 (yes/pet); spring $1,800 Seaport 0.236 (yes/pet); summer $1,550 Longwood
    0.240 (yes/pet); summer $1,050 Seaport 0.242 (outside/pet); spring $1,600 Back Bay 0.248
    (yes/pet); spring $1,700 Seaport 0.255 (yes/pet); spring $2,100 Fenway 0.255 (yes/pet); fall
    $1,550 Harvard Sq 0.256 (yes/pet); spring $2,100 Downtown 0.262 (yes/pet); spring $2,100
    Seaport 0.273 (yes/pet); spring $1,800 Harvard Sq 0.274 (yes/pet); spring $2,100 Downtown
    0.293 (yes/none); summer $1,550 Longwood 0.294 (yes/pet); fall $1,250 Kendall 0.296
    (yes/pet).
  - Re-score after a swipe (full subletter deck rebuild with CF): **median 60 ms, max 74 ms**
    (target 300 ms).
  - L5: in each period a fresh audience profile's deck re-ordered after 8 of 8 swipes; the first
    "Because you liked the room in ..." reason appeared at swipe 3; counter and CF weight bar rise
    every swipe.
  - TC_LIVE_02 example: "A: Jeanette, 74% · B: Roger, 14%"; A ranks 1 of 28 in its household's
    list, B ranks 6 of 11.
  - TC_EXPL_01/02: 689 subletter cards per mode; every reason and watch-out recomputed from the
    facts. Cards with fewer than 2 reasons: 3 (hybrid), 6 (content), 6 (rules), each with no
    other true favorable fact; 1 card with no watch-out.
  - TC_CF_02 (deck): after 3 likes, rooms CF rates similar move up in every period (+3.7 to
    +5.4%). Hidden-cluster rooms move less and not always up (-0.5, +3.8, +3.1, -1.9%).
- What broke and how it was fixed:
  1. PR #4 (step 4) was not merged, so `feat/step-5-matching` starts from `feat/step-4-models`,
     not `main`.
  2. Long shell heredocs failed to parse again; scripts were written with the file tool.
  3. A cancelled match first wrote two `match_cancelled` events; it now writes one with a
     message per side.
  4. A test's `monkeypatch.undo()` also undid the temp database path, so one deck read
     `demo/demo.db` (reads only). Replaced with explicit restores.
  5. Some cards have only one true favorable fact; the test allows one reason only when no
     other favorable fact holds (R-ML-02 wins over "2–3 reasons").
  6. The privacy test flagged "Fenwood Road": it is an MBTA station name used in the generated
     descriptions (and one room's scraped street). Station names are excluded from the leak check.
- Open questions for the team:
  1. **Contrast gap (decision F, blocking L7 for some live answers):** 29 of 200 random habit
     cells fail, almost all smokers and/or pet owners. Options: (a) let the generator give more
     pool households `smoking_ok` and `pets_ok` where the scrape doesn't state a preference
     (a pool change, so a data card change too); (b) state in 16.3 that the gap is required for
     non-smoking profiles only, and the picker warns otherwise (already does); (c) lower
     `CONTRAST_MIN_GAP` for those cells; (d) accept and rehearse with non-smoking answers. Not
     changed without your decision.
  2. L9 says B should rank low in its own household's list; in the example B ranks 6 of 11, the
     middle. The picker chooses B by lowest match score, not by rank. Should the picker prefer a
     B where the profile ranks in the bottom half?
  3. A few cards show 1 reason instead of 2–3 because only one true favorable fact exists. Keep
     (R-ML-02) or change the L4 wording?
  4. Hidden neighborhood clusters barely move the deck (CF finds swipe similarity, which only
     partly follows the clusters). Fine for L5's story; don't claim CF learns neighborhoods on stage.
  5. "Fenwood Road" is a station name and also one scraped street: is showing station names OK?
  6. Merge PR #4 before this branch; recreate `demo.db` at step 6 (new `note_flag` constraint).
- Steering (team writes this): DRAFT: We told Claude to stop and report failing contrast-gap cells
  instead of lowering `CONTRAST_MIN_GAP` or changing the pool itself (decision F). We kept model B
  as LightGBM (monotone constraints, per-card reasons) even though logistic regression edged it.
- Verification (team writes this): DRAFT: [fill in]

### 2026-12-03 · Step 5 follow-up: contrast gap, option (a)
- Prompt (summary): "go with option (a), more smoking and pets households."
- What was built or changed (files):
  - `ml/generator_config.py`: `SMOKING_PETS_HOUSEHOLDS_PER_BAND = 3`.
  - `ml/generate_training_data.py`: `ensure_smoking_pets_households` runs after the household
    draws. Each period x price band (<= $1,000, $1,000–1,400, above) gets at least 3 live rooms
    whose household allows both smoking and pets. Only drawn households change, never one whose
    scrape states "no smoking" or "no pets", picked with its own seeded stream, so no other draw
    shifts. The data card and the printed report say how many changed.
  - Data regenerated (24 households changed: spring 9, summer 7, fall 8; now 36 of 200 allow
    smoking, 77 pets, 28 both) and models retrained (`models/`, `ml/DATA_CARD.md`).
  - `CLAUDE.md`: sections 12.2 step 2, 12.3, 12.5, 16.3, 17 and 22.
  - `tests/test_live.py`: the strict xfail's reason now gives the new count.
- How it was chosen (all in memory with the step 4 models, before changing the generator):
  - Raising the draw rates (smoking OK 10% -> 20–30%, pets OK 30% -> 45–60%) left 6–25 failing
    cells and one default-grid cell at 0.286. Random draws rarely land on the rooms that are
    otherwise good fits at low budgets.
  - Making every household smoking-and-pets-OK broke the default grid (223 failures), because
    non-smokers then conflict everywhere.
  - A quota per period x price band of 2–5 left 3–9 failures, with no gain past 3. K = 3 was
    chosen as the smallest that worked in every trial. The generator's own seed was used as is,
    not picked to pass the test.
- Rule or threshold changes: no threshold changed (`CONTRAST_MIN_GAP` is still 0.30). Pool rooms,
  dates and prices are unchanged; only 24 drawn household answers changed.
- Tests run and results: `pytest -q`: 240 passed, 1 xfailed (strict).
  - Model card after retraining: content AUC 0.853, hybrid after 10 swipes 0.842. Learning curve
    at k = 10: hybrid 0.658 vs. content 0.669, paired difference -0.011 ± 0.017 se (non-inferiority
    holds). Household AUC: LightGBM 0.745, logistic 0.754 (1,609 fit rows). Smoking conflict
    learned -1.96 (was -1.6), pets conflict -3.87 (was -4.2).
  - TC_LIVE_01: eligibility passes in all 950 cells (minimum 12 eligible rooms). Default-answer
    grid gaps all pass, but the smallest is now 0.308 (was 0.354). **Random habit cells under
    0.30: 7 of 200 (was 29)**, all at $1,150 or less, 6 in spring:
    - spring $1,000 Waltham 0.197 (outside only, no pet, wants a private bath);
    - summer $1,000 Davis 0.254 (outside only, pet);
    - spring $1,050 Kendall 0.261 (smoker, no pet);
    - spring $1,050 Longwood 0.271 (smoker, no pet);
    - spring $1,000 Fenway 0.277 (smoker, pet);
    - spring $1,150 Seaport 0.291 (non-smoker, no pet);
    - spring $1,000 Back Bay 0.292 (smoker, pet).
  - The best room in these cells scores 0.28–0.38. Spring's low-price rooms keep their real dates
    (several cover only 79–85% of the period), and the rooms are far from these work areas.
  - L5 unchanged: re-ordered after 8 of 8 swipes, first CF reason at swipe 3 in every period.
    Re-score median 56 ms, max 104 ms.
  - TC_LIVE_02 example: "A: Ellen, 71% · B: Roger, 20%"; A ranks 1 of 15, B ranks 9 of 13.
- What broke and how it was fixed: the data card first printed the counts as "…2027 9"; it now
  reads "Jan 4 to Jun 26, 2027: 9".
- Open questions for the team:
  1. **The 7 remaining cells (decision F):** more of option (a) won't fix them; they are
     low-budget spring rooms that fit poorly. Options:
     - (i) accept them: the picker already returns the widest pair with a warning, and the
       driver can rehearse with a budget above $1,150;
     - (ii) let the generator re-date a few spring low-price rooms to cover the full period;
     - (iii) a synthetic top-up of a few low-price spring rooms (section 12.2 allows top-ups only
       for the coverage test, which this is);
     - (iv) set the live form's budget floor above $1,150.
  2. The default grid's smallest gap is now 0.308, close to the bound. Any later pool or model
     change could push it under.
- Steering (team writes this): DRAFT: Of the four options for the 29 failing cells, we picked (a),
  more smoking-and-pets households, over lowering the gap or rehearsing only with non-smokers, so
  any audience answer gets a real contrast.
- Verification (team writes this): DRAFT: [confirm] We checked the regenerated data card (24
  households changed) and the failing cells dropping from 29 to 7.

### 2026-12-03 · Step 5 follow-up: gap top-ups for the best demo
- Prompt (summary): "go with whatever gives the best demo and then create a pr."
- Choice: (iii) synthetic top-ups, then (i) for what remains.
  - (iii) is what section 12.2 prescribes when the coverage test fails. It keeps the full budget
    slider and leaves the real rooms' dates alone.
  - Not chosen: (ii) re-dating real rooms (it would show invented dates on real rooms that
    already fit) and (iv) raising `BUDGET_MIN` (it removes a realistic student budget from the
    live form).
- What was built or changed (files):
  - `ml/generator_config.py`: `GAP_TOP_UP_ROOMS = {spring 8, summer 4, fall 2}`.
  - `ml/generate_training_data.py`: `gap_top_up` adds that many synthetic rooms per period at or
    below $1,000, covering the whole period. Place and room facts come from a random scraped
    candidate, the rent from a random low-price candidate (own seeded stream). The synthetic-room
    builder is shared with the eligibility `top_up` (`_synthetic_room`). The data card reports the
    top-ups and how their counts were chosen.
  - Data regenerated (pool 214 = 200 real + 14 synthetic) and models retrained.
  - `tests/test_ml.py`: the step 3 pool checks now apply to the 200 real rooms. The new
    `test_gap_top_ups_are_synthetic_full_period` checks the top-ups (synthetic, live,
    <= $1,000, whole period, no scraped id, a real candidate's place).
  - `tests/test_live.py`: the strict xfail now names the 2 accepted cells.
  - `CLAUDE.md`: sections 12.2, 12.3, 12.5, 15.2 and 22.
- How the counts were chosen (search script in the scratchpad, temp folders only):
  - Each configuration was regenerated, retrained and scored on the 950 coverage cells plus 2,000
    fresh random answer sets (seed 20261203).
  - Results (Spring / Summer / Fall: seeded cells under the gap, fresh share under the gap,
    smallest default-grid gap):
    - 0/0/0: 7, 3.1%, 0.308
    - 2/0/0: 2, 1.9%, 0.348
    - 4/0/0: 2, 1.9%, 0.302
    - 4/2/0: 3, 1.4%, 0.277 (breaks the default grid)
    - 6/3/0: 3, 0.9%, 0.293 (breaks the default grid)
    - 6/3/2: 3, 0.6%, 0.325
    - 8/4/0: 2, 0.9%, 0.342
    - **8/4/2: 2, 0.7%, 0.380**
    - 10/5/3: 1, 1.6%, 0.502
    - 8/6/4: 1, 1.8%, 0.346
  - The numbers move by retraining noise as much as by the counts. No configuration passes all
    200 seeded cells, so tuning further would fit noise in those 200. 8/4/2 was chosen: one of
    the lowest fresh rates, with a wide default-grid margin.
- Rule or threshold changes: no threshold changed. 14 synthetic rooms added to the pool; no real
  room removed. Section 12.2's "fewest that make it pass" could not be met (no count passes), and
  CLAUDE.md now says so.
- Tests run and results: `pytest -q`: 241 passed, 1 xfailed (strict).
  - TC_LIVE_01:
    - eligible rooms at least 14 in every cell (was 12);
    - default grid smallest gap 0.380, median 0.840;
    - random habit cells under 0.30: **2 of 200**: summer $1,000 Davis Square 0.179 and spring
      $1,000 Back Bay 0.263, both smokers with a pet.
  - TC_LIVE_02 example: "A: Ellen, 74% · B: Steven, 12%". A ranks 2 of 19 in its household's
    list and B ranks 19 of 21, so L9's "low rank" now shows.
  - L5 unchanged (re-ordered after 8 of 8 swipes, first CF reason at swipe 3). Re-score median
    64 ms, max 174 ms.
  - Model card:
    - content AUC 0.874; hybrid after 10 swipes 0.870;
    - learning curve at k = 10: hybrid 0.641 vs. content 0.652, difference -0.010 ± 0.010 se
      (non-inferiority holds);
    - household AUC: LightGBM 0.706, logistic 0.721.
- What broke and how it was fixed: three step 3 pool tests assumed every pool room is scraped.
  They now check the real rooms, and the top-ups have their own test. Tests read the top-up counts
  from the generator's report, because only the generator may import `generator_config`.
- Open questions for the team:
  1. The 2 accepted cells: the admin view (step 8) should show the picker's warning clearly, so
     the driver knows when the contrast is weaker than 30 points.
  2. Household AUC dropped to 0.706 (logistic 0.721). Model B stays LightGBM (step 5 decision 2),
     but the gap to logistic regression grew slightly.
  3. The 14 synthetic rooms show the "Synthetic" badge, not "Synthetic · real room facts".
     Spec sheet B2 should say the pool is 200 real rooms plus 14 synthetic top-ups.
- Steering (team writes this): DRAFT: We delegated this one ("go with whatever gives the best
  demo"). Claude picked synthetic top-ups and accepting the rest; we revisited the side effect
  (synthetic #1 cards) before step 7.
- Verification (team writes this): DRAFT: [fill in]

### 2026-12-03 · Step 5 follow-up: PR #5 review fixes (Copilot)
- Prompt (summary): "please check the comments made on the pr and fix it to the best of your
  ability." Copilot left 11 inline comments on PR #5. All 11 were valid, and all are fixed.
- What was built or changed (files), comment by comment:
  1. **Flagged sublessor note cancelled unrelated matches** (`core/services.py` `confirm_fraud`).
     It now cancels only the match whose two people are the flagged swipe's sender and recipient.
  2. **Held money stranded on a cancelled deal** (`_cancel_match`). Payments still `held` go back
     to the subletter (`returned_to_subletter`), with a new `payments_refunded` event and a notice
     (`core/events.py`).
  3. **Approval checks not atomic** (`core/db.py`). `session_scope(write=True)` issues `BEGIN
     IMMEDIATE`, and every service session uses it (31 sessions). A second window waits for the
     first, then reads its result. No service nests sessions, so this can't deadlock.
  4. **Stale request dates at landlord approval** (`landlord_decide_match`). The approval is now
     refused before anything changes when the subletter's current request overlaps the room by
     less than `MIN_OVERLAP_FRAC` of their dates. The old fallback silently used the listing's
     dates.
  5. **Second signing allowed while the first deal was unsigned** (`sign_agreement`). Signing now
     uses the same check as landlord approval: any other deal at landlord approval or later. The
     old helper, which only counted signed deals, was removed.
  6. **Concurrent signatures** (`sign_agreement`). Fixed by the write lock (3), plus a re-read of
     the agreement after saving this side's signature.
  7. **CF cache reused after a reset** (`core/matching.py`). `reset_db` writes a new
     `reset_generation` setting (`core/models.py`, `core/db.py`), and the CF cache keys on it.
  8. **Contrast picker dropped the audience's like notes** (`_listing_cards`). It now passes the
     subletter's own like notes (model B reads `note_present`), so the picker's numbers equal
     `pair_score` and the spotlight. Scoring at 0 swipes (`use_history=False`) is unchanged.
  9. **Refusal for an unknown persona raised a foreign-key error** (`_refuse`). It is now logged
     with no actor (`unknown_actor_id` in the payload) and returns its explanation.
  10. **Descriptions always said "Private room"** (`describe_listing`). The wording now follows
      the room type: private room, shared room or entire unit (no roommates line for an entire
      unit with none).
  11. **One expected failure covered all 200 random cells** (`tests/test_live.py`). Now one test
      per cell; only the 2 accepted cells (`ACCEPTED_GAP_CELLS`) are strict xfails. A new failing
      cell now fails the suite.
- Tests added:
  - `tests/test_flow.py`: refund on a cancelled paid deal; note flag cancels only that pair;
    stale dates refused; second signing refused while the first is unsigned; unknown persona;
    write sessions run one at a time (two threads); descriptions by room type (4 cases); the
    reset generation changes on every reset.
  - `tests/test_matching.py`: the picker counts like notes; the CF state is rebuilt after a reset.
  - The two matching tests fail on the old `core/matching.py` and pass on the fix (checked).
- Rule or threshold changes:
  - Section 7: the new payment transition (cancel while held -> returned to the subletter).
  - Section 8: `reset_generation` setting.
  - Section 22: decision entry for all 10 code changes.
  - No threshold changed.
- Tests run and results: `pytest -q`: 452 passed, 2 xfailed. The count grew from 241 because
  the random-habit test is now 200 tests. Re-score after a swipe: median 63 ms, max 144 ms.
- What broke and how it was fixed:
  - Removing the old signing helper also cut the three refusal-text constants defined after it.
    The flow tests caught it (`NameError`), and the constants were restored.
  - The step 1 reset test counted only the default settings; it now expects the reset
    generation too.
- Open questions for the team: none new. Spec sheet B5 R-PAY-01 may add "a cancelled deal's held
  money is returned".
- Steering (team writes this): DRAFT: We had Copilot review PR #5 and Claude fix its 11 comments,
  which included real bugs: money stranded on a cancelled deal and two windows able to pass the same
  guard at once.
- Verification (team writes this): DRAFT: [fill in]

### 2026-12-03 · Step 5 follow-up: Part 0 (scam-priced rooms, fraud on a sublessor's message, double pay)
- Prompt (summary): Part 0 before PR #5 is merged. A: every room in the demo passes R-FLAG-01
  (reverse decision 3a; leave scam-priced candidates out; price synthetic top-ups at or above 60%
  of their place's median, rounded up to $25, inside their band; re-choose the top-up counts the
  same way; regenerate, retrain and report). B: confirming fraud on a chat message the sublessor
  sent also removes the listing. C: `pay()` on a paid deal is refused with "Already paid: the
  first month and deposit are held until move-in." and no next step. One regression test each;
  update the data card, CLAUDE.md and the other tests.
- What was built or changed (files):
  - `ml/generate_training_data.py`: `place_reference` / `rent_floor`. `load_candidates` drops
    candidates priced under 60% of their comparable median, using the app's reference (section
    13.1), with a room never its own comparable. `priced_synthetic` draws a top-up's rent from the
    candidates in its band and raises it to the place's floor, skipping places where that leaves
    the band. Both `top_up` and `gap_top_up` use it. `generate()` checks every pool room and
    stops if any is flagged. Data card: "Synthetic" column; the low-price paragraph is now
    "Every room passes the price check".
  - `ml/generator_config.py`: `GAP_TOP_UP_ROOMS` 8 / 4 / 2 -> 8 / 6 / 4.
  - `core/config.py`: `SYNTHETIC_RENT_STEP = 25`, `SYNTHETIC_PLACE_TRIES = 2000`.
  - `core/services.py`: `_remove_listing` (shared by listing flags and sublessor messages).
    `confirm_fraud` on a message the sublessor sent removes the listing and cancels every open
    match on it (`fraud`, held money returned); on a message the subletter sent it still cancels
    only that match. `pay()`: `ALREADY_PAID` when paid; "Already paid: the first month went to
    the sublessor at move-in." after move-in. No next step on either.
  - `ml/DATA_CARD.md` and `models/*` regenerated; CLAUDE.md sections 9, 12.2, 12.3, 12.5, 13.2,
    15.2 and 22.
- How the top-up counts were re-chosen (same method as before: regenerate, retrain, then score
  the 950 default-grid cells, the 200 seeded random cells and 2,000 fresh random answer sets,
  seed 20261203):

  | Gap top-ups (spring / summer / fall) | Fresh sets under the gap | Smallest default-grid gap | Seeded random cells under | Synthetic #1 cards (search) |
  |---|---|---|---|---|
  | 0 / 0 / 0 | 2.5% | 0.227 | 18 | 1 |
  | 2 / 1 / 1 | 4.2% | 0.248 | 11 | 5 |
  | 4 / 2 / 2 | 2.1% | 0.280 | 4 | 13 |
  | 6 / 3 / 2 | 3.4% | 0.320 | 4 | 20 |
  | 8 / 4 / 2 | 1.4% | 0.358 | 3 | 22 |
  | **8 / 6 / 4 (chosen)** | **1.1%** | **0.386** | **3** | 20 |
  | 10 / 6 / 6 | 1.1% | 0.391 | 3 | 18 |

  8 / 6 / 4 is the smallest count with the best fresh-set rate; 10 / 6 / 6 adds 4 rooms for no gain.
- Pool: 329 candidates (349 minus 20 price-flagged, 15 of them at $1,000 or less). 220 rooms =
  200 real + 2 eligibility top-ups (fall, $1,000) + 18 gap top-ups (8 / 6 / 4). Synthetic per
  period: spring 8, summer 6, fall 6. Live: 205. Real rooms miss the <= $1,000 minimum in summer
  and fall (6 each, reported as missed targets); the full pool has 20 / 12 / 12. Every pool room
  passes the price check.
- TC_LIVE_01: at least 12 eligible live rooms in every cell (fall, $1,000). Default-answer grid:
  smallest gap 0.386, median 0.823. Random-habit cells: 197 of 200 pass. The 2 previously accepted
  cells now pass, so their strict xfails would XPASS. 3 different cells fall under the gap:
  random 192 (spring, Waltham, $1,000) at 0.188, random 99 (summer, Northeastern, $1,000) at
  0.283, and random 78 (summer, Waltham, $1,150) at 0.298. Under standing decision (i) they
  replace the old pair in `ACCEPTED_GAP_CELLS`. Median gap over all cells: 0.814.
- Model card (old -> new): content ROC AUC 0.874 -> 0.825; hybrid after 10 swipes 0.870 ->
  0.819; logistic 0.875 -> 0.832; rule score 0.710 -> 0.684. Precision@5 of mutual likes:
  LightGBM 0.390 -> 0.352, hybrid 0.403 -> 0.334, logistic 0.407 -> 0.362. Learning curve at
  k = 10: content 0.652 -> 0.569, hybrid 0.641 -> 0.572 (hybrid - content -0.010 ± 0.010 ->
  +0.003 ± 0.012). At k = 15 it is -0.021 ± 0.013, inside the 2-se bound. Household AUC:
  LightGBM 0.706 -> 0.692, logistic 0.721 -> 0.737. Everything drops because the 20 cheapest-for-
  their-area rooms, the easiest likes, are gone.
- 40 random live-form profiles (seed `config.SEED`): #1 card under 60% of its median **0** of 40
  (was 13). #1 card synthetic **16** of 40, while synthetic rooms are 9% of the pool.
- Tests added: `test_fraud_on_a_sublessor_message_removes_the_listing`,
  `test_fraud_on_a_subletter_message_cancels_only_that_match`,
  `test_paying_twice_is_refused_as_already_paid` (`test_flow.py`);
  `test_every_pool_room_passes_the_price_check`,
  `test_top_cards_for_live_form_profiles_pass_the_price_check`,
  `test_load_candidates_leaves_out_scam_priced_rooms`,
  `test_priced_synthetic_rent_passes_the_price_check_inside_the_band`, and the renamed
  `test_synthetic_rooms_are_live_full_period_and_priced` (`test_ml.py`). The earlier refund test
  now expects the listing `removed` (Maya sent the message).
- Rule or threshold changes: decision 3a reversed (sections 9 R-FLAG-01, 12.2, 13.2, 15.2, 22);
  `GAP_TOP_UP_ROOMS` 8 / 6 / 4; accepted gap cells re-picked. No threshold changed
  (`CONTRAST_MIN_GAP`, `MIN_ELIGIBLE`, `PRICE_LOW_FRAC` unchanged).
- Tests run and results: `pytest -q`: 458 passed, 3 xfailed (the 3 accepted gap cells), 75 s.
- What broke and how it was fixed:
  - The fixture medians in the new `priced_synthetic` test first made one place impossible
    (floor $1,025 above the $1,000 band). Fixed by changing the fixture median.
  - Wrong `PriceReference` fields in the test stub; fixed.
- Open questions for the team:
  1. **Synthetic rooms are 40% of #1 cards but 9% of the pool.** They sit near 60% of their
     place's median and cover the whole period, so they are unusually good deals for low budgets.
     Options: price them nearer their place's median (clipped to the band; fewer low-band places
     qualify), or keep them as they are. Not changed without the team's say.
  2. Confirm the 3 re-picked accepted cells (decision (i) named the cells, not the rule).
  3. Spec sheet: B5 R-FLAG-01 and B2 Scraped Boston Listings (scam-priced rooms left out, no
     unchecked seeded pool), B2 Synthetic Data (200 real + 20 synthetic), B5 R-FLAG-01 or B4b (a
     sublessor's confirmed scam message removes the listing).
- Steering (team writes this): DRAFT: We reversed decision 3a: every room in the demo must pass our
  own scam-price check (before, 13 of 40 live-form profiles got a scam-priced room as their #1
  card), because [your reason]. We also decided a confirmed scam message from a sublessor removes
  the listing, and paying twice is refused with a clear message.
- Verification (team writes this): DRAFT: [fill in]

### 2026-12-03 · Step 6: Seed (cast, population, scenario presets, reset command)
- Prompt (summary): Part 1: plan step 6 (cast, population, scenarios, reset; one loader for the
  tests; how CF avoids counting background swipes twice; every preset through services at a
  fixed clock time, deterministic, under 2 s warm; LIVE, LIVE_BACKUP, F3 and F8 details; tests).
  Stop for OK. The team answered: "the plan looks good, lets go with your recommendations".
  Part 2: build on feat/step-6-seed, rebuild demo.db as LIVE, test, commit, push, log.
- The plan (Part 1), as OK'd:
  - TC_MATCH_02 holds from the section 15.1 facts, so no cast change was needed. On the real
    pool, Maya's room is #1 of 44 in Leo's deck (92.4%, next 82.2%), and Leo tops Maya's Likes
    you (95%) above Jordan (47%).
  - Decisions 1-7 (CLAUDE.md section 22):
    1. F8 shows the landlord's refusal, not a second signing.
    2. The population is bulk-loaded with one `population_loaded` event.
    3. Suggested-persona values: a user id, `signup:<persona>` or `new_audience`.
    4. Cast facts beyond section 15.1.
    5. Each preset holds only the cast it needs.
    6. A schema fingerprint in `PRAGMA user_version`.
    7. New `tests/test_seed.py`.
- Branch: PR #5 (step 5) is not merged yet, so `feat/step-6-seed` branches from
  `feat/step-5-matching`. Once #5 merges into main, step 6's PR shows only its own commits.
- What was built or changed (files):
  - `seed/cast.py`: every cast member's facts and the Fill demo values:
    - landlords, staff (Pat), Maya, Leo, Jordan, Taylor, Alex, Riley's two listings, Chris,
      Noor (F8), Elena (F10 Add listing);
    - the four openers: Ava (Allston $1,050 spring), Ben (Jamaica Plain $1,300 summer), Carmen
      (Somerville $1,550 fall), Dev (South End $1,450, "Lease requires owner consent; not
      confirmed");
    - Quinn's form and swipe pattern; chat lines.
  - `seed/population.py` (replaces `tests/pool_loader.py`):
    - bulk-inserts the 220 pool rooms, households, sublessors and 60 background subletters with
      2,328 swipes;
    - every room is price-checked, with its reference stored; a flagged room stops the load;
    - one `population_loaded` event; parsed CSVs and price references are cached per process.
  - `seed/scenarios.py`:
    - `load_scenario(name)` and the 15 presets, built through services at 2026-12-08 09:00;
    - the `Build` helper (sign up, submit, match, propose, roommates, landlord);
    - `ScenarioError` when a step is refused.
  - `seed/reset.py`: `python -m seed.reset --scenario NAME` and `--list`. It prints whether the
    schema was rebuilt, row counts, the background, the suggested personas and both times.
  - `core/db.py`:
    - `schema_fingerprint`, `schema_is_current`;
    - `init_db` stamps a new file;
    - `reset_db` rebuilds a file made by an older models.py and returns whether it did.
  - `core/events.py`: `population_loaded`, `scenario_loaded`.
  - `core/services.py`: `record_scenario` (scenario setting, suggested personas, event).
  - `core/config.py`: `SCENARIO_LOAD_MAX_SECONDS`, `BACKGROUND_SWIPES_BEFORE_START`,
    `SUGGEST_SIGNUP_PREFIX`, `SUGGEST_NEW_AUDIENCE`.
  - Tests: `tests/conftest.py` (`pool` uses the population); `tests/pool_loader.py` deleted; new
    `tests/test_seed.py`; comments in `tests/factories.py` and `tests/test_flow.py`.
  - CLAUDE.md sections 4, 8, 14.1, 15.1-15.4, 16.2 F8, 17 and 22.
  - `demo/demo.db` rebuilt with `python -m seed.reset --scenario LIVE`. Its Dec 2 schema
    predated `note_flag` and was rebuilt.
- Results:
  - **Loads (warm, in a test process):** every preset loads in 0.40-0.76 s, except
    LIVE_BACKUP at about 1.24 s.
  - **Cold command (`python -m seed.reset`):** LIVE takes 2.8 s in all (1.1 s load), and
    LIVE_BACKUP 5.1 s (3.6 s load, mostly the first model load).
  - **LIVE_BACKUP:**
    - A is Stephanie's Mission Hill room at $950 (78.9%), ranked #1 of 14 in A's spotlight;
    - B is Ava's Allston opener (18.9%), so the gap is 0.60;
    - Quinn's deck after 8 swipes: CF weight 0.44, 21 of 36 cards with "Because you liked...".
  - **Determinism:** two loads of each preset give identical tables, except `reset_generation`.
  - **CF:** the 1,641 database swipes from background subletters fall into the 8,569 training
    cells (8,569 before and after).
- Rule or threshold changes: no threshold changed. F8's second refusal is now the landlord's
  (sections 15.4, 16.2, 17). New event kinds and setting values (sections 8, 15.2).
- Tests run and results: `pytest -q`: 482 passed, 3 xfailed (the 3 accepted gap cells), 96 s.
  New tests:
  - `test_scenarios_load` (15 presets, each loaded twice and checked against its section 16 line);
  - `test_TC_MATCH_02_seed_ranking`, `test_M1_main_end_to_end`;
  - population, price-check refusal, CF single-count, cast price checks, old-schema rebuild, and
    the reset command.
- What broke and how it was fixed:
  - A dataclass field named `population` shadowed the module; the two names are now imported
    directly.
  - A heredoc edit put a literal newline in a string in `db.py`; fixed.
  - The planning probe used a wrong work-area key for Jordan (`longwood_medical_area`); the key
    is `longwood`.
- Open questions for the team:
  1. Spec sheet Part C RT-HOLD-01 and B8 need F8's new second refusal.
  2. Step 7 reads `cast.DEMO_VALUES` for the Fill demo values buttons. Say if any prefilled
     value should change.
- Steering (team writes this): DRAFT: We accepted Claude's seven plan recommendations ("the plan
  looks good, lets go with your recommendations"), including F8 showing the landlord's refusal,
  since no path reaches a second signing.
- Verification (team writes this): DRAFT: [fill in] e.g. We loaded LIVE and LIVE_BACKUP and checked
  [what].

### 2026-12-03 · Pre-step-7 Part 0: synthetic room pricing (not kept) and the contrast picker's B
- Prompt (summary): Part 0 before step 7, on `fix/pre-step-7`. A: synthetic rooms are too good to
  be true (team check in LIVE: synthetic #1 card in 7 of 11 profiles at $1,300 or less, 8 of 29
  above, with 24 of 224 rooms synthetic). Price each synthetic room at the median rent of real
  candidates in its band and place (ZIP, then Boston area), keep the 60% floor and the band, date
  it like a re-dated room, re-choose the gap top-ups the same way, report the 40-profile check by
  band; one pass only, keep the current data unless both synthetic #1 cards and fresh-set gap
  failures improve. B: the contrast picker prefers a B whose household ranks the audience profile
  in its bottom half; report LIVE_BACKUP's ranks before and after.
- Branch: PR #6 (step 6) is not merged yet, and Part 0 needs its LIVE and LIVE_BACKUP presets, so
  `fix/pre-step-7` branches from `feat/step-6-seed` (not main). Rebase it onto main after #6 merges.
- A, what was tried (in temp folders; reverted, see below):
  - `band_median_rent`: median `price_low` of the candidates priced in the band, at the
    template's neighborhood if it has at least `MIN_COMPS` of them, else its ZIP, else the whole
    Boston area; rounded to $25. Rent = max(that median, the place's 60% floor), inside the band.
    The eligibility top-up's band is the failing budget's band, capped at the budget.
  - `synthetic_dates`: period start up to 7 days early, end up to 7 days late (seeded).
  - Effect on rents: almost every synthetic room came out at $975, the low band's Boston-area
    median (few places have 5 low-band candidates), instead of $890-1,000 drawn at random.
- A, how the counts were re-chosen (same method as before: regenerate, retrain, score the 950
  default-grid cells, the 200 seeded random cells and 2,000 fresh random answer sets, seed
  20261203; plus the 40-profile check, test_ml's draw with seed `config.SEED`):

  | Gap top-ups (spring / summer / fall) | Fresh sets under the gap | Smallest default-grid gap | Seeded cells under | 40 profiles: synthetic #1 (<= $1,300 / above) | Fresh sets with a synthetic #1 |
  |---|---|---|---|---|---|
  | **Current data (old pricing, 8 / 6 / 4)** | **1.1%** | **0.386** | **3** | **6 of 9 / 10 of 31 (16)** | **38.4%** |
  | 0 / 0 / 0 | 3.65% | 0.182 | 10 | 0 of 9 / 0 of 31 (0) | 6.7% |
  | 2 / 1 / 1 | 4.25% | 0.235 | 6 | 0 of 9 / 2 of 31 (2) | 8.4% |
  | 4 / 2 / 2 | 3.4% | 0.315 | 6 | 1 of 9 / 3 of 31 (4) | 12.9% |
  | 6 / 3 / 2 | 2.95% | 0.346 | 3 | 4 of 9 / 7 of 31 (11) | 20.2% |
  | 8 / 4 / 2 | 2.35% | 0.330 | 6 | 2 of 9 / 9 of 31 (11) | 29.4% |
  | 8 / 6 / 4 | 2.0% | 0.297 | 5 | 3 of 9 / 9 of 31 (12) | 32.3% |
  | 10 / 6 / 6 (best fresh rate) | 1.3% | 0.328 | 5 | 5 of 9 / 7 of 31 (12) | 41.1% |

  - The scorer reproduces the current data's numbers from the step 5 Part 0 entry (1.1%, 0.386, the
    same 3 seeded cells). Scoring the 40 profiles on the pool gives the same split as scoring them in
    a loaded LIVE database (6 of 9 / 10 of 31).
  - The team's own check (7 of 11 / 8 of 29) used a different draw; with test_ml's draw the low band
    has 9 profiles, not 11. Same total, 15 to 16 of 40.
- A, outcome: **current data kept** (stopping rule). The count picked the same way as before (best
  fresh-set rate) is 10 / 6 / 6: fewer synthetic #1 cards on the 40 profiles (12 vs. 16), but more
  fresh-set gap failures (1.3% vs. 1.1%, 26 vs. 22 of 2,000) and more fresh sets topped by a
  synthetic room (41.1% vs. 38.4%). Every count that cuts synthetic #1 cards sharply raises gap
  failures: the cheap full-period rooms are what close the gap at low budgets. The generator and
  its tests were reverted, so the generator still reproduces the committed data and models. The
  attempt is kept as a patch outside the repo (not committed).
- B, what was built or changed (files):
  - `core/matching.py`: `pick_contrast_pair` scans the rooms that give the gap from the lowest score
    up and takes the first whose household list has the profile in its bottom half; otherwise the
    lowest-scoring room, as before. `_household_rank` (shared with `spotlight`, so the picker and
    B's spotlight show the same rank), `in_bottom_half` (rank below the middle: 8 or lower of 14,
    never 1 of 1). `ContrastPair` gains `b_rank` and `b_of`. Picking takes about 0.1 s.
  - `tests/test_live.py`: `test_TC_LIVE_02_b_ranks_the_profile_low` (one fresh profile per
    period: the pair's rank equals B's spotlight; with a bottom-half B the gap holds and no
    lower-scoring room has the profile in its bottom half; otherwise B is the lowest room) and
    `test_in_bottom_half`.
  - CLAUDE.md sections 11.6 and 22.
- B, LIVE_BACKUP before and after (same data):
  - A: Stephanie's Mission Hill room ($950, synthetic), 79%, **#1 of 14**, unchanged.
  - B before: Ava's Allston opener, 19%, **#8 of 23** (not a low rank for L9).
  - B after: Frank's Salem room ($975, synthetic), 21%, **#21 of 23**; gap 0.58.
  - LIVE_BACKUP warm load: 1.39 s (was about 1.24 s; under the 2 s limit).
- Rule or threshold changes: section 11.6's B rule. No threshold changed.
- Tests run and results: `pytest -q`: 484 passed, 3 xfailed (the 3 accepted gap cells), 97 s.
- What broke and how it was fixed: in the Part 0 A attempt, the "no candidate under the budget"
  top-up test would have raised, because a band with no candidate has no median. The old fallback
  (the band's top) was kept in the attempt. The attempt was then reverted.
- Open questions for the team:
  1. Synthetic rooms stay common as #1 cards (16 of 40). Options: accept it (they are labeled
     "Synthetic"); trade some contrast coverage for fewer of them (for example 6 / 3 / 2: 11 of 40,
     2.95% fresh-set gap failures); or another fix outside this pass. Not changed without your say.
  2. LIVE_BACKUP's A and B are both synthetic rooms. Fine for the demo, or should the picker
     prefer a real room for A?
- Steering (team writes this): DRAFT: Our own check found synthetic rooms too good to be true, so we
  had Claude try repricing them, with a stopping rule (keep the current data unless both numbers
  improve); they didn't, so the data stayed. We also asked the contrast picker for a B that ranks
  the profile low, since L9 showed B mid-list (#8 of 23).
- Verification (team writes this): DRAFT: We counted synthetic #1 cards in a loaded LIVE ourselves:
  7 of 11 profiles at $1,300 or less, 8 of 29 above, with 24 of 224 rooms synthetic. [confirm: did
  we look at LIVE_BACKUP's new B, #21 of 23?]

### 2026-12-03 · Step 7: app, swipe card, subletter and sublessor views, live refresh
- Prompt (summary): after the team OK'd the step 7 plan ("Looks good please start coding"), build
  step 7 on `feat/step-7-views`: the app router, the swipe card, the subletter and sublessor views,
  live refresh, the audience form and spotlight; landlord and admin pages may be placeholders
  until step 8. Start the app, check all four role URLs, report the swipe-to-next-card time and
  how long a like in one window takes to show in another (target about 2 s). Run pytest, commit,
  push, add this entry, stop for review.
- What was built or changed (files):
  - `app.py`: role from `?role=` (an unknown role lists the four windows); `services.ensure_database()`
    (says how to rebuild a database made by an older schema); `st.cache_resource` warm-up (models,
    comparables, commute tables); sidebar "Acting as"; slim top bar (scenario, demo clock, ranking
    mode); then the view.
  - `core/queries.py`: read-only questions for the views (personas, top bar, the user, request,
    listings and their status text, landlords, price suggestion, deals with timelines, chat,
    notifications, contrast people). No other person's email; an agreement's address only once
    both have signed (R-PRIV-01).
  - `views/components.py`: persona picker (follows the suggested persona whenever a scenario loads
    or the contrast pair is picked, otherwise keeps the driver's choice; a reset never keeps a
    stale persona), top bar fragment, result messages (R-UX-01), listing and subletter cards
    (big match %, reason and watch-out chips, badges), the learning bar, Pass/Like forms (detail
    chip, note <= 140, pass-reason chips), deal cards with timeline and actions, chat,
    notifications (toasts), the "It's a match!" banner, Fill demo values. One CSS block, no
    JavaScript; every piece of person-written text is HTML-escaped.
  - `views/subletter.py`: New audience profile form (allowed values only, no step-free need),
    the cast sign-up and request forms, the school-email retry, Swipe (top pick kept for the
    day, card pinned until swiped), the no-match state (widen the search, Join waitlist), Likes
    you (refreshing list, Review), Matches with chat, My request.
  - `views/sublessor.py`: sign-up, the listing form (live price suggestion marked advice only,
    household answers, roommates, landlord), A/B sidebar buttons, listing picker, status card
    (refreshing, with Resend), audience spotlight (refreshing, "Swipe on this profile"), the
    review area outside any refreshing panel, Swipe subletters (with "Next in your deck"), Likes
    you, Matches, My listing.
  - `views/landlord.py`, `views/admin.py`: placeholders for step 8 (account badge; how to load a
    scenario from the command line).
  - `.streamlit/config.toml`: light theme, headless, no usage stats.
  - `core/models.py` `request.waitlisted`; `core/events.py` `waitlist_joined`, `waitlist_alert`;
    `core/services.py` `join_waitlist`, `_alert_waitlist` (on landlord approval, staff clear and a
    released listing), `ensure_database`.
  - `tests/test_views.py` (new), `tests/test_seed.py` (two waitlist tests). CLAUDE.md sections
    4, 8 and 22.
- Rule or threshold changes: none. Schema: `request.waitlisted` (the schema fingerprint changed, so
  `python -m seed.reset --scenario LIVE` rebuilds an older `demo.db`).
- Measured on this machine (`streamlit run app.py`, two tabs of the VS Code browser side by side):
  - All four role URLs load (and the bare URL lists them); cold start of the first window about
    7 s (imports and models, once per server process), later windows 0.2-0.3 s.
  - Swipe to next card (Like or Pass, click to the new card drawn): 1.6 s for the first swipe of a
    new profile, then 0.48, 0.49, 0.51 and 0.80 s.
  - A one-sided like (B likes the audience) showing in the subletter's Likes you: 1.06 s.
  - A chat message in the other window: 0.66, 1.07, 1.42, 1.47, 2.34 s (mean 1.4 s); in the
    sender's own window 0.46-0.88 s.
  - A like that makes a match, to the "It's a match!" banner in the other window: 3.9 s (one
    sample). It is slower because the other window redraws the whole page (the Matches tab and the
    chat picker change), on top of the 0-2 s wait for the next refresh.
  - A scenario load from the command line: both open windows switched to the suggested personas
    within 0.8 s of the command finishing, without a reload.
- Tests run and results: `pytest -q`: 507 passed, 3 xfailed (the 3 accepted gap cells), 210 s (484 before step 7; 21 new in `test_views.py`, 2 in `test_seed.py`).
- What broke and how it was fixed:
  - The top bar said "Ranked by: Ranked by: hybrid model" (the label already has the prefix).
  - After A made a match and the driver switched to B, B's page showed A's "It's a match!" banner,
    and the window that made the match could show it again from its own notification. The banner
    is now per persona, and a window skips the notifications its own like caused. The L8-L10 test
    checks both.
  - With no suggested persona (the sublessor window in LIVE), the window opened on a "Sign up:
    Maya" form; it now opens on an existing persona.
  - A browser tab in the background stops Streamlit's 2 s refresh (browsers throttle hidden
    tabs). Not a bug in the app, but on stage every window must stay visible (tiled), as CLAUDE.md
    section 21 already says.
- Open questions for the team: none new. The two raised at the end of this step were settled as
  "do what's best for a basic demo" (follow-up below).
- Follow-up (same day, team: "do what you think would be best for a basic demo"):
  1. Match notice: a window now shows a new notification's toast at once and redraws the page on
     the next refresh, instead of redrawing at once (which dropped the toast). Re-measured: A's
     like to "It's a match!" (toast and banner) in the subletter window 0.85 s (one sample; with
     the 2 s refresh, expect about 0.5-2.5 s).
  2. "Acting as" leaves out background users (about 280), except the suggested persona and the
     contrast pair's sublessors, so the list holds the cast, audience profiles, A and B.
     `test_acting_as_hides_background_users_except_the_contrast_pair`.
  Tests: `pytest -q`: 508 passed, 3 xfailed (the 3 accepted gap cells), 152 s.
- Steering (team writes this): DRAFT: We OK'd the plan, then settled the two open issues with "do
  what you think would be best for a basic demo" (the match toast, hiding background users from
  Acting as).
- Verification (team writes this): DRAFT: [fill in] e.g. We opened two windows side by side and
  checked [a like / chat / match] showed up in the other within about 2 s.

### 2026-12-03 · Step 7 follow-up Part 0: LIVE_BACKUP load time, real room for A
- Prompt (summary): on `feat/step-8-admin` from main (after the step 7 PR was merged).
  A. `test_scenarios_load[LIVE_BACKUP]` failed on a teammate's machine (2.43 s and 6.52 s; limit
  2 s): profile it and make it reliably fast without raising `SCENARIO_LOAD_MAX_SECONDS`; report
  5 warm load times. B. Team decisions: 1 synthetic #1 cards are accepted (they are labeled);
  2 the contrast picker prefers a real room for A (within 0.05 of the top room, gap rule still
  holding), B unchanged; report LIVE_BACKUP's A and B. Run pytest, commit, add this entry.
- What was built or changed (files):
  - Profile (warm, this machine, before): LIVE_BACKUP 1.0-1.4 s. Quinn's 8 swipes each built a
    full deck with every card's reasons (about 0.55 s for the 8); the CF state was rebuilt from
    all ~10,000 training swipes after every swipe (about 0.25 s); turning the swipes CSV into
    dicts on every load (about 0.2 s of the population's 0.35 s, in every preset).
  - `core/cf.py`: `CFCounts`, the running co-swipe and dot-product counts behind the similarity,
    with `update(swipes)` (only the pairs among a swiping user's rooms change). `build` uses it.
    The counts are whole numbers, so an updated model equals a full build exactly.
  - `core/matching.py`: `get_cf_state` applies only the swipes newer than its cached state (same
    database, same reset generation, nothing removed; anything else rebuilds from cached
    training counts), under a lock because Streamlit sessions share the cache. `DeckOrder` /
    `deck_order`: one deck build (eligible rooms, content scores) re-ranked by the CF part only,
    as the deck does after every swipe. `_blend_a` is the one place the CF blend is computed.
    `_contrast_a` (decision B2). This also makes every swipe in the app cheaper (no full CF rebuild).
  - `seed/scenarios.py`: Quinn's 8 swipes take `DeckOrder.top()`. `seed/population.py`: the
    CSV rows are turned into dicts once per process (`_records`).
  - `core/config.py` `CONTRAST_REAL_A_WITHIN = 0.05`. CLAUDE.md sections 11.6, 12.4 and 22.
  - Tests: `test_cf_counts_update_equals_a_full_build` (test_ml), `test_deck_order_follows_the_deck_and_the_cf_state_stays_exact`
    (test_seed: the top card equals the deck's after each of 6 swipes, and the updated CF state
    equals a fresh build bit for bit), `test_contrast_a_prefers_a_real_room_within_005`
    (test_matching), LIVE_BACKUP's check now asserts A is a real room, and
    `test_TC_LIVE_02_b_ranks_the_profile_low` accepts a real A within 0.05 of a synthetic top room.
- Checked: Quinn swipes the same 8 cards as before, with identical stored `score_at_time`,
  `cf_score` and `cf_weight` (compared against the old code, digit for digit).
- Measured (warm, this machine, `scenarios.load_scenario("LIVE_BACKUP")` after one warm-up load):
  0.55, 0.42, 0.43, 0.46, 1.10 s; a second run of 12: median 0.49 s, max 0.71 s. LIVE 0.33-0.45 s,
  MAIN 0.31-0.36 s before; the population speed-up helps every preset. The occasional spike
  falls on whichever phase is writing to the database at that moment (once the swipes, once the
  population), so it looks like Windows disk I/O (SQLite's WAL checkpoint), not computation.
- LIVE_BACKUP's pair: before, A = room 209 (synthetic, Mission Hill, $950, 79%). After, A = room
  122 (real, Davis Square, $950, Ashley, 75%: 4.1 points below, and Quinn liked it on swipe 2);
  B unchanged = room 205 (synthetic, Salem, $975, Frank, 21%, ranked 21 of 23). Gap 54 points, no
  warning. In `test_TC_LIVE_02_b_ranks_the_profile_low` the summer profile's A also moved to a
  real room (Steven, 72%).
- Rule or threshold changes: `CONTRAST_REAL_A_WITHIN = 0.05` (section 11.6). No other threshold.
- Tests run and results: `pytest -q`: 511 passed, 3 xfailed (the 3 accepted gap cells), 127 s (508 before; 3 new tests).
- What broke and how it was fixed: `test_TC_LIVE_02_b_ranks_the_profile_low` asserted A is always
  the deck's top card; decision B2 changes that, so it now checks the B2 rule instead.
- Open questions for the team: none. If LIVE_BACKUP still runs over 2 s on your machine, send
  the timings: the remaining cost is mostly database writes, and the next step would be fewer
  commits per load.
- Steering (team writes this): DRAFT: We told Claude to make LIVE_BACKUP reliably fast without
  raising the 2 s limit. We accepted synthetic #1 cards (they are labeled) and asked the picker to
  prefer a real room for A.
- Verification (team writes this): DRAFT: A teammate ran the suite on their own machine and caught
  `test_scenarios_load[LIVE_BACKUP]` at 2.43 s and 6.52 s. [confirm: re-ran after the fix, with what
  times]

### 2026-12-03 · Step 8: landlord window and admin Demo Control
- Prompt (summary): Part 1, plan the landlord window (section 14.4) and the admin window
  (section 14.5) and their AppTest tests, then stop for an OK. Part 2, after the OK: build it,
  start the app and check all four windows, report how long each admin action takes to show in
  the other windows (scenario load, contrast pair, clock jump, mode switch), run pytest, commit,
  push, and log this entry.
- Plan decisions (team OK'd all five recommendations; recorded in CLAUDE.md section 22):
  1. Two new services: `services.load_scenario(name, actor_id)` (imports seed.scenarios inside
     the function, since views may not import it) and `services.jump_clock(match_id, to)`.
  2. Jump to move-in / move-out act on the deal picked in a "Deal" dropdown (deals with an
     agreement that aren't finished, most recently updated first; the first is the default),
     landing on the agreement's start or end date at 09:00 (`config.CLOCK_JUMP_TIME`).
  3. A ranking-mode switch redraws the other windows and lets go of the held card (F11).
  4. "Subletter for unit" shows first name, school, badges, their dates and the sublet's dates
     with the share covered, the six answers, the match date and the roommates who approved.
     No email, budget, work area, commute or note (R-PRIV-01). Harbor Gate's ~220 background
     units are folded into an expander.
  5. Every admin and landlord control is tested in every preset.
- What was built or changed (files):
  - `views/landlord.py`: account badge (simulated check; Quick Keys gets a red chip and a
    "what next" banner), one approval queue (oldest first) with "Listing" and "Subletter for unit"
    items, each with its request, reminder and expiry times, **Approve** or a reason from
    `LANDLORD_REJECT_REASONS` + **Reject** (both work whatever `demo_response` is), and the units
    with each one's current deal. The queue redraws when another window changes it (a 2 s
    signature check, as step 7's deal cards do); the buttons are never inside a refreshing panel.
  - `views/admin.py`: tabs Demo Control, Staff review, Dashboard and Model card (the last two
    placeholders until step 9). Scenario loader with a confirm step; live controls (pick contrast
    pair with the summary, gap, both rooms, B's rank, the warning if any; ranking before/after
    as two top-5 tables, rooms A and B tagged); demo clock (+1 day, +72 hours, the deal picker,
    jump to move-in / move-out, disabled with the reason when there is no deal or the date has
    passed); switches (ranking mode, force the student check to fail); staff review (open items
    with their reasons, context and flagged text, **Clear** / **Confirm fraud**; resolved ones folded).
  - `views/components.py`: the top bar reruns a window when the ranking mode changes and lets
    go of the held cards; `redraw_on_change` (the signature check); `waiting_for_scenario`;
    `md()` escapes data for plain markdown (the ranking table showed "Packard&#x27;s Corner").
    The persona marker includes the latest contrast pick for the sublessor and landlord windows.
  - `app.py`: the role windows wait while no scenario is recorded.
  - `core/services.py`: `load_scenario`, `jump_clock`, clock messages that say what fell due
    ("Fell due: 1 reminder sent, 1 request expired."), and the contrast-pick event now carries the
    summary and B's rank. `core/events.py`: `clock_jumped`.
  - `core/queries.py`: landlord account, queue, units and signature; staff queue and signature;
    switches; audience status; the saved contrast pair; deals for the clock; `TopBar.contrast_pick`.
  - `core/db.py`: `reset_db` empties the tables and restores the defaults in one transaction;
    `init_db` writes only when a default is missing.
  - `core/config.py`: `SCENARIOS` (one line per preset) and `CLOCK_JUMP_TIME`.
  - `tests/test_views.py`: 33 new tests. L1, L6, L7, L11-L12, F1-F7 through the windows; a
    scenario load from the admin window with the other three open (with a Cancel first); the mode
    switch reaching the subletter's deck; a second pick moving the sublessor window back to A;
    the windows waiting with no scenario; `jump_clock` and `load_scenario` refusals; and every
    landlord and admin control in every preset (15 cases: approve, reject without and with a
    reason, clear / confirm fraud, each enabled admin button, all three modes, the force-fail
    switch, load then Cancel), each with a message after every action.
  - CLAUDE.md sections 14.5 and 22.
- Checked in the running app (four windows in the integrated browser, LIVE then LIVE_BACKUP,
  nothing else running): the landlord queue, units and account badge; the admin controls, pair
  panel and ranking tables. How long each admin action took to show in the other windows,
  measured from the click to the change on the page (one run each):
  - Scenario load (LIVE -> LIVE_BACKUP; the load itself 0.48 s, admin message after 0.77 s):
    sublessor 2.31 s, subletter 2.28 s, landlord 2.28 s, each on its new persona (Ashley as A's
    sublessor, Quinn, Harbor Gate). A warm load of LIVE: 1.18 s, message after 1.96 s.
  - Contrast pair (picked again after the sublessor window switched to B): admin message after
    0.77 s; sublessor window back on A after 2.33 s.
  - Clock +1 day: 1.60 s in the sublessor and subletter windows, 1.62 s in the landlord's.
  - Mode switch to rules: 1.23 s in all three; the subletter's deck re-ranked with the rules label.
  The other windows follow through their 2 s top-bar check, so the delay is up to about 2 s plus
  the action's own time.
- Rule or threshold changes: none. New constants `CLOCK_JUMP_TIME = 09:00` and `SCENARIOS`.
- Tests run and results: `pytest -q`: 544 passed, 3 xfailed (the 3 accepted gap cells), 164 s
  (511 before; 33 new tests).
- What broke and how it was fixed:
  - First scenario load from the admin window with the other windows open: the landlord window
    crashed with `UNIQUE constraint failed: setting.key`. `reset_db` deleted every row (settings
    included) and committed, then restored the defaults in a second transaction; the landlord
    window's own `init_db` (run on every page run) saw them missing and raced to insert them.
    Fixed in `db.py` as above. That load also took 13 s while a full pytest run shared the
    machine; with nothing else running, loads took 0.48-1.18 s.
  - During a load the role windows could draw a half-built state (the load commits in many
    steps). They now wait until the scenario name is recorded, which `load_scenario` does last.
  - Picking the same contrast pair again didn't move a window the driver had switched to B (the
    suggested persona hadn't changed, so the window had nothing to follow). Each pick is now part
    of the sublessor and landlord windows' persona marker.
  - The ranking table escaped names as HTML in plain markdown ("Packard&#x27;s Corner"); plain
    markdown now uses `components.md`.
- Open questions for the team:
  1. Moving a deal's clock to move-out also expires every other request that was pending on the
     way (in F8, Leo's second deal times out). That follows section 8's due-time rule; say if the
     jumps should skip other deals' timeouts instead.
  2. The admin's scenario dropdown lists the presets with a one-line description each
     (`config.SCENARIOS`); please check the wording.
- Steering (team writes this): DRAFT: We OK'd the five plan decisions, including what the landlord
  sees about a subletter (no email, budget, work area, commute or note: R-PRIV-01).
- Verification (team writes this): DRAFT: [fill in] e.g. We read the scenario descriptions in
  `config.SCENARIOS` (Claude asked us to check the wording) and kept them.

### 2026-12-03 · Step 8 follow-up Part 0: L6 table, team answers, move-out after move-in
- Prompt (summary): on `feat/step-9-finish` from main (after the step 8 PR was merged).
  A. The L6 table ranked different rooms in its two columns ("At 0 swipes" included rooms swiped
  since), so every number seemed to drop and A showed 79% next to the pair's 75%: rank the same
  rooms in both, show each room's move, add a caption for the swiped rooms left out, report
  LIVE_BACKUP's columns. B. Team answers to the step 8 open questions: 1 keep the due-time rule
  (a clock jump expires every request that fell due on the way); 2 the `config.SCENARIOS`
  descriptions stay. C. Jump to move-out stays disabled until move-in is confirmed for that deal,
  with the reason under the button, and `services.jump_clock` refuses it with a next step.
- What was built or changed (files):
  - `core/matching.py`: `ranking_before_after` returns `RankingBeforeAfter(before, now,
    left_out)`. Both columns rank the rooms still in the deck: "before" with no history (content
    only, as at 0 swipes), "now" as the deck ranks them. Each `RankRow` carries its rank and the
    same room's rank in the other column; `left_out` counts the eligible rooms already swiped.
  - `views/admin.py`: "Now" has a Move column ("▲ was #2", "▼ was #1", "same place"), and the
    caption reads "Both columns rank the rooms still in the deck. {n} rooms already swiped are
    left out." Jump to move-out is disabled until the deal is moved in, with the reason under it.
  - `core/services.py`: `jump_clock` refuses move-out before move-in (`MOVE_OUT_BEFORE_MOVE_IN`:
    "Move-in isn't confirmed for this deal yet." / "Jump to move-in, then confirm move-in in the
    subletter window, then jump to move-out."). `core/queries.py`: `DealOption.moved_in`.
  - `tests/test_views.py`: the L6 test checks both columns against the deck, that no swiped room
    appears, each move and the caption; `test_jump_clock_service` now refuses move-out first,
    jumps to move-in (expiring Leo's second deal on the way, B1), signs, pays, confirms move-in,
    then jumps to move-out; new `test_move_out_button_waits_for_move_in`.
  - CLAUDE.md sections 14.5, 16.1 (L6 wording) and 22.
- LIVE_BACKUP's L6 table after (36 rooms in the deck, 8 swiped left out; A = room 122, which
  Quinn liked, so it is in neither column; B = room 205, #35 of 36):
  - At 0 swipes: 1 Somerville 62%, 2 West Medford 59%, 3 Davis Square 59%, 4 Davis Square 59%,
    5 Somerville 56%.
  - Now, after 8 swipes: 1 West Medford 59% (▲ was #2), 2 Somerville 57% (▼ was #1),
    3 Mission Hill 56% (▲ was #10), 4 Packard's Corner 56% (▲ was #8), 5 Somerville 56% (same place).
  Some numbers still drop (Somerville 62 -> 57%): CF moves each room's score up or down from what
  the profile liked and passed. That is the real effect of 8 swipes, not a mismatch of rooms.
- Rule or threshold changes: none (B keeps the due-time rule and the descriptions).
- Tests run and results: `pytest -q`: 545 passed, 3 xfailed (the 3 accepted gap cells), 173 s
  (544 before; 1 new test).
- What broke and how it was fixed: nothing broke.
- Open questions for the team: none.
- Steering (team writes this): DRAFT: We noticed the L6 before/after table compared different rooms
  in its two columns, so every number seemed to drop (A showed 79% next to the pair's 75%), and had
  it rank the same rooms. We kept the due-time rule and had move-out wait for move-in.
- Verification (team writes this): DRAFT: [confirm] We looked at LIVE_BACKUP's L6 table after the
  fix and [what you saw].

### 2026-12-03 · Step 9: F8-F11, dashboard, model card, styling, the checklist twice
- Prompt (summary): plan step 9 (F8-F11 through the windows, a dashboard computed only from
  events, a model card tab, retrain or not, styling for the back of a room and three tiled
  windows, a checklist that passes twice in a row, a one-page runbook), stop for the team's OK,
  then build it: pytest, small conventional commits, push, this entry, and a report of the two
  checklist passes item by item. The team OK'd the plan with the recommendations (section 22).
- What was built or changed (files):
  - `core/services.py`: `add_demo_listing` (F10's **Add listing**: Elena's room through
    services, approved by Harbor Gate, alerts the waitlist; refused once it exists);
    `match_created` carries `subletter_id`, `agreement_signed` carries `listing_id` and
    `listing_start`; `create_audience_profile` makes the profile the subletter window's suggested
    persona. `seed/scenarios.py`: `add_listing()`.
  - `core/queries.py`: `dashboard()` (funnel, drop-offs, filled before move-out, median days,
    each split into preset setup / this run / total at `scenario_loaded`, counting only events
    after `population_loaded`), `model_card()`, `curve_line()`, `data_notes()`,
    `demo_control_signature()`. `core/config.py`: `MODEL_CARD_TOP_FACTORS`, `MODEL_CARD_MODELS`,
    `FEATURE_LABELS` (short enough for the chart axes).
  - `views/admin.py`: Dashboard tab (refreshing fragment, two tables with the setup and run
    columns), Model card tab (comparison table, `st.line_chart` learning curve, one plain line on
    what it shows, factor bar charts, data-card notes), **Add listing** button, Demo Control
    redraws when another window changes the audience profile or a deal.
  - `views/components.py`: one status scheme (`OK`, `WARN`, `FAIL`, `chip`, `check_chip`,
    `banner`, `synthetic_chip`, listing and deal tones) used by all four windows; a narrow-window
    CSS rule (the swipe card's header stacks below 760 px); keyed tabs (`tabs`); `count`.
    `views/landlord.py`, `views/sublessor.py`, `views/subletter.py` use them.
  - `seed/cast.py`: Alex has no `.edu` retry prefill (F1). `core/verification.py`: the lock's next
    step matches the window's ("Ask staff to unlock it, or start a new profile.").
  - Tests: `tests/windows.py` (the AppTest `Window`, the write guard and helpers, moved out of
    `test_views.py`), `tests/test_checklist.py` (one item per section 16 line, L1-L14, M1,
    F1-F11; `test_checklist[round-item]` runs round 1 over all 26, then round 2, on one shared
    database, each item loading its own preset), `tests/test_views.py` (dashboard from events,
    the curve line never claims hybrid ranks better, data notes 220/200/20, Add listing once per
    load, the audience profile as the suggested persona, the Demo Control signature).
  - `demo/RUNBOOK.md` (new, OK'd): windows, presets, the clicks and lines for every section 16
    item, what to do when a step fails.
  - CLAUDE.md sections 4, 14.5, 17 and 22.
- Decisions (OK'd with the plan): Add listing goes live in one click as Harbor Gate; "filled
  before move-out" = n of m live listings signed on or before the start date; median days from
  `listing_created` (or `population_loaded` for pool rooms); the preset's setup events count, in
  their own column; retrain not built.
- Rule or threshold changes: none.
- Tests run and results:
  - `pytest -q`: 590 passed, 3 xfailed (the 3 accepted gap cells), 310 s (545 before step 9; the checklist adds 53).
  - The checklist, two passes in one session (`pytest tests/test_checklist.py -v`): 53 passed in 125 s (26 items x 2 rounds, plus the check that every line has an item).
    Item by item, round 1 / round 2: L1-L14, M1 and F1-F11 each passed in round 1 and in round 2 (52 of 52).
- The browser pass (four windows of the integrated browser, http://localhost:8501): every
  section 16 line was run by hand once: L1-L14 on LIVE and LIVE_BACKUP, M1 on MAIN, F1-F11 on
  their presets. All passed after the fixes below. In AppTest only, never by hand: the second
  pass. Notes from the browser:
  - L5: at 8 swipes the top card had no "Because you liked…" reason; the third card did. The
    runbook now says to keep swiping or point at the next card.
  - L11: Ashley's (A's) household has one roommate, so "both roommates" applies to Maya's room.
  - Hidden browser tabs refresh slowly (Chromium throttles their timers to about once a minute
    after a while): the visible window followed within 2 s; hidden ones caught up in 10-60 s or
    on reload. The runbook already says to keep the three role windows visible.
- What broke and how it was fixed (found in the browser pass):
  - Sending a chat message (or any banner coming or going above the tabs) sent the window back
    to its first tab: tabs are now keyed (`st.tabs(key=..., on_change="rerun")`).
  - A reloaded subletter window opened the blank New audience form instead of the profile: the
    profile is now the suggested persona.
  - Admin **Pick contrast pair** stayed disabled after the profile was made in another window:
    Demo Control now redraws on `demo_control_signature` (seen enabled 2 s after the profile).
  - F1: the retry box held `alex.demo@bu.edu`, so the first retry passed instead of counting
    toward the lock: the prefill is gone; two clicks now lock.
  - Model card factor names were cut off at a narrow width ("Share of the subl…"): shorter labels.
  - "1 rooms in your deck", "(1 events)": `count()`. The two waitlist messages now say the same.
  - Editing `core/config.py` while the server ran crashed the page (Streamlit re-imported
    `core.models`, and SQLModel refuses to define the tables twice). Development only: no one
    edits code during a demo; a restart fixes it.
- Open questions for the team:
  1. The swipe deck stays paused after a deal is completed (section 11.1: "no deal in
     `landlord_approved` or later"; `completed` is later). Leo's window says "You have an active
     sublet, so your deck is paused." after move-out. Keep it, or let a completed subletter swipe
     again?
- Steering (team writes this): DRAFT: We OK'd the plan, including not building Retrain, since it
  would replace the shipped, evaluated models. [Your answer to the open question: should a completed
  subletter be able to swipe again?]
- Verification (team writes this): DRAFT: [fill in] e.g. We ran [these checklist lines] by hand in
  the four windows.

### 2026-12-04 · Performance pass: one watcher per window, one run per click

- Prompt (summary): "Why is the demo so slow, and why does it sometimes show a blank page?", then
  "everything is slow, is there a way to make it faster? is it a limitation of streamlit?", then
  (after FastAPI + React was weighed and not recommended this late) "go ahead with your
  recommendations in streamlit in a new branch".
- Diagnosis (measured on this machine, a throwaway database, four windows of the integrated browser):
  - Idle with four windows open, the ten 2 s panels took about 110 s of server time per minute
    (logged per script run) and 55-112% of a CPU core. The sublessor window ran its six panels
    back to back in 2-4.5 s, so a click there waited up to 4.5 s before it started. Each panel
    re-ran its own queries and scoring (spotlight 70-115 ms, Likes you 55 ms alone).
  - A swipe took 0.9-1.7 s from click to settled page: the page ran twice (the `if st.button():`
    handler, then st.rerun()).
  - The admin page went blank: the browser threw "Cannot set a node at a delta path" (Streamlit's
    frontend, `applyDelta`) when a refreshing panel nested in st.tabs sent an update during a full
    redraw. Seen in the team's own admin tab and reproduced with 12 scenario loads in a row.
  - Cold start: about 19 s before the first window draws after `streamlit run`, mostly imports
    (lightgbm imports scikit-learn and SciPy: 8 s; pandas and SQLAlchemy: 4.5 s). Once per server.
  - Admin page run: 60% of it was Altair validating the three model card charts.
- What was built or changed (files):
  - `views/components.py`: `live_watch()` (the window's one 2 s fragment; draws nothing) and
    `queries.change_signature()`; the top bar, notifications, deal cards and chat are drawn with
    the page; `on_click()` (a service in a button callback); the swipe forms take an `on_choice`
    callback; `set_state` / `pop_state`; `review_button` and the old `redraw_on_change` are gone.
  - `app.py`: calls `live_watch()` once, before the waiting screen.
  - `views/sublessor.py`, `views/subletter.py`, `views/landlord.py`, `views/admin.py`: no
    fragments; buttons use callbacks; the spotlight and Likes you are scored once per run; the
    model card charts are Vega-Lite specs (`curve_spec`, `factors_spec`).
  - `core/queries.py`: `change_signature()` added; `matches_signature`, `landlord_signature`,
    `staff_signature`, `demo_control_signature` removed (unused).
  - `tests/test_views.py`: `test_change_signature_follows_the_other_windows` (replaces the
    `demo_control_signature` test) and `test_one_refreshing_panel_per_window`.
  - `RUNBOOK.md`: open the admin window first and wait for it; F5 on a blank window.
  - `CLAUDE.md`: sections 14.1 and 14.5, and a section 22 entry.
- Rule or threshold changes: none. `LIVE_REFRESH` stays 2 s.
- Tried and reverted: `predict(num_threads=1)`. An early run looked 3x faster under load, but it
  didn't reproduce: on repeated runs one thread was 10% slower to load `LIVE_BACKUP` (median 2.15 s
  vs 1.95 s) and slower for a single call (130-150 ms vs 80-90 ms). `core/matching.py` and
  `core/config.py` are unchanged from main.
- After (same setup as the diagnosis):
  - Idle: 11 s of server time per minute, 7% of a core. Each check 70-370 ms of wall time.
  - A swipe: 0.27-0.49 s from click to settled page, one page run per click (run log).
  - Another window's change shows in a visible window within one check (0.3 s measured for a
    clock move made from outside); hidden tabs catch up when the browser wakes them (about once a
    minute), as before.
  - `LIVE_BACKUP` loads in 0.5-0.8 s with the four windows open (2.3-3.0 s before).
  - 24 scenario loads in a row with four windows open: no console error, no blank window, every
    window followed the load.
  - Text typed in a form (the like note) survives a redraw caused by another window.
- Tests run and results:
  - `pytest tests/test_views.py`: 49 passed (305 s).
  - `pytest -q`, final code: 591 passed, 3 xfailed (the 3 accepted gap cells) in 224 s,
    including the two-pass checklist (`tests/test_checklist.py`) and every preset's load time.
- What broke and how it was fixed:
  - An earlier full run (with the reverted one-thread change still in) had
    `test_scenarios_load[LIVE_BACKUP]` fail once at 2.44 s (limit 2.0 s). Not caused by this
    change: main loads `LIVE_BACKUP` in the same 1.7-2.2 s on this machine today (12 loads each,
    side by side); this branch doesn't touch seeding. The machine ran slower than at step 9 (the
    whole suite took 16 min, 5 min at step 9).
  - An edit through Python wrote `core/queries.py` with CRLF line endings; restored to LF
    (`.gitattributes`).
- Open questions for the team:
  1. The `LIVE_BACKUP` load sits right at the 2.0 s limit on this machine today, on main too.
     Keep the limit and the test as they are, or give the test some headroom?
  2. The admin buttons (clock, staff review, add listing, contrast pick) still run the page twice
     per click; only the windows the audience watches were changed. Convert them too?
- Steering (team writes this): DRAFT: We reported the demo was slow and sometimes went blank. Claude
  weighed moving to FastAPI + React and advised against it this late; we took its Streamlit fixes on
  a new branch first, then decided on 12-04 to do the React refactor anyway with Streamlit as the
  backup.
- Verification (team writes this): DRAFT: We first saw the blank admin page in our own admin tab.
  [confirm: what we checked before merging `perf/streamlit-speed`, e.g. clicked through the four
  windows and swipes felt fast]
