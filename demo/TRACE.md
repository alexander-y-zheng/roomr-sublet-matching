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
