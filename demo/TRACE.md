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
- Steering (team writes this):
- Verification (team writes this):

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
- Steering (team writes this):
- Verification (team writes this):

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
- Steering (team writes this):
- Verification (team writes this):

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
- Steering (team writes this):
- Verification (team writes this):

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
- Steering (team writes this):
- Verification (team writes this):
