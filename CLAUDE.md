# CLAUDE.md: VGP Sublet Matching Demo

> **React refactor (December 2026).** Work under `web/` follows `web/CLAUDE.md`. For that work
> only, it overrides sections 3 (no custom JavaScript), 5 (dependencies), 14 (the Streamlit UI),
> 18 (stop for review), 19 (ask first), 20 (trace file) and 22 (product name: Roomr). Everything
> else here still applies. The Streamlit app in `demo/` stays as the demo-day backup.

This file is the build spec for the demo app in `demo/`. Read it in full before writing code.
It summarizes the team's spec sheet (`VGP_Spec_Sheet_Template_v2.docx`). When this file and
the spec sheet disagree, follow this file and tell the team which spec section needs updating.

---

## 1. The product in one paragraph

A verified, swipe-based sublet matching platform for Northeastern students who leave Boston for
co-op. **Sublessors** (students leaving) list their room. **Subletters** (co-op students from
other schools, summer interns, Northeastern students returning from co-op) look for a room. Both
sides swipe on each other; a match happens only when both say yes. The ranking learns from each
user's swipes. **Landlords** approve the listing and then the specific subletter. The remaining
**roommates** also approve the subletter. Money is held on the platform until move-in. Listing is
free; the sublessor pays a flat fee (`FEE_USD = 49`, a placeholder) only when a sublet is confirmed.

The moat is the landlord side and co-op office distribution, not the app itself. The app must
make the three-sided trust flow visible.

## 2. What the demo must show (professor's requirements)

1. **Three sides:** sublessor, subletter and landlord views, run side by side.
2. **Matching:** a trained hybrid model ranks swipe decks for both sides, explains each card, and
   visibly re-ranks as the user swipes.
3. **Interaction:** an action in one window shows up in the other windows within about 2 seconds.
4. **Failure scenarios:** what happens when a check fails (student check, landlord, fraud, timeouts).

The headline demo is **live**: the audience's answers create a new subletter profile on the spot,
the audience swipes, and then the team views that profile from the side of a sublessor it fits
well and one it fits badly (section 16.1). The app must work for any answers the form allows.

Allowed to skip: real verification (city records, ID, real .edu lookups) and login.
Verification is replaced by **simulated checks** with visible pass or fail outcomes (section 10).

## 3. Hard constraints (never break these)

- **No LLM or AI API calls of any kind** at runtime (no Anthropic, OpenAI or other model APIs).
  All text the app shows comes from templates, data, or user input.
- **Runs fully offline** once installed. No network calls at runtime: no geocoding, MBTA,
  map tiles that need keys, or scraping.
- **No custom JavaScript components.** Swiping uses large buttons, not drag gestures.
- **No real people.** Every user is synthetic and carries `synthetic=True` plus a visible
  "Synthetic" badge (the live audience profile is synthetic too). Every demo listing also has
  `synthetic=True`, because its sublessor, household and offer are fictional; a listing built
  from a real scraped room (`source="scraped"`) shows the badge "Synthetic · real room facts"
  (team decision, 2026-12-02; the listing table refuses `synthetic=False`). Scraped listings
  provide room facts only (see R-DATA-01). The one exception is display-only: an "Around Boston"
  room (section 13.3, R-AGG-01) is a real post shown as room facts, with no person attached, and is
  labeled "Unverified · not on Roomr" and "Real listing · room facts only" instead of "Synthetic".
- **No protected traits** are stored, generated, used as model features, or shown: age,
  gender, race, ethnicity, religion, national origin, disability, familial status, sexual
  orientation. This includes the scraped columns `pref_gender`, `roommate_gender` and
  `lgbtq_friendly`: do not load them into the demo database. Accessibility is a property of
  the listing (elevator, step-free entry), never of the person.
- **No real money, no real email or SMS.** Payments and notifications are database records
  (a notification is an `event` whose payload carries `notify` user ids and a `message`; step 5
  decision 2, 2026-12-02).
- **No login.** Each window picks a role from the URL and a persona from an "Acting as" dropdown.
- **Read-only folders:** do not modify anything in `data/` or `data-scrape/` unless the team
  explicitly asks. The demo reads the frozen snapshot in `demo/data_frozen/` (section 6.1) and
  `data/reference/` only. Never read `data/processed/` directly, and never read `data/raw/`.

## 4. Repository layout

```
roomr-sublet-matching/
  CLAUDE.md                     this file
  VGP_Spec_Sheet_Template_v2.docx   spec sheet (for graders)
  docs/                         Business_Model_Team_Brief.pdf  Architecture_Brief.pdf  Demo_Brief.pdf
  data/                         scraped and reference data (read-only, see data/README.md)
  data-scrape/                  scrapers (read-only, owned by the data teammate)
  demo/                         the app (everything below is built by you, except data_frozen/)
    data_frozen/                frozen copy of the scraped table (read-only, see FROZEN.md)
    app.py                      entry point: reads ?role=, routes to a view
    .streamlit/config.toml      theme
    requirements.txt            pinned versions
    TRACE.md                    Part D trace log (section 20)
    RUNBOOK.md                  one-page demo runbook for the drivers (step 9)
    core/
      config.py                 all constants (fees, thresholds, weights, dates, form ranges)
      db.py                     engine, session helper, WAL mode, init/reset
      models.py                 SQLModel tables (section 8)
      clock.py                  demo clock: now(), advance()
      events.py                 log_event(); every state change calls this
      snapshot.py               loads the usable snapshot rows, fills neighborhoods (section 6.1);
                                shared by pricing and the generator
      verification.py           simulated checks (section 10), the ownership check (R-TRUST-04)
      trust.py                  the trust chain: owner -> tenant -> student steps (R-TRUST-04/05)
      rules.py                  business rules and red flags (section 9)
      pricing.py                price reference from scraped listings (section 13)
      aggregation.py            "Around Boston": rooms found elsewhere, their fit, market coverage
                                (section 13.3, R-AGG-01); pure reads
      commute.py                commute estimate (section 11.3)
      features.py               pair features for the models (section 12.1)
      eligibility.py            eligibility check (section 11.1), one pure function shared by
                                the generator and matching.py
      cf.py                     item-to-item collaborative filtering (section 12.4)
      matching.py               eligibility, hybrid scoring, ranking, reasons, watch-outs,
                                contrast-pair picker, rule fallback
      services.py               state transitions: swipe, match, propose, approve, sign, pay...
      queries.py                read-only questions the views ask (step 7 decision 1)
    ml/
      generator_config.py       hidden preferences (ONLY the generator imports this)
      generate_training_data.py listings pool + synthetic users + swipes (section 12.2)
      train.py                  trains and evaluates all models, writes the model card
      DATA_CARD.md              how the training data was made
      data/                     generated CSVs (synthetic)
    models/
      content_a.txt  content_b.txt   LightGBM boosters (subletter side, household side)
      baseline_lr.joblib        logistic regression baselines (for the model card only)
      cf_calibration.json       maps raw CF scores to probabilities
      model_card.json           metrics, curve, baselines, feature importance, data source
    seed/
      population.py             loads the shared listings pool and background users
      cast.py                   named personas for presets (section 15.1)
      scenarios.py              scenario presets (section 15.4)
      reset.py                  CLI: python -m seed.reset --scenario LIVE
    views/
      sublessor.py  subletter.py  landlord.py  admin.py
      components.py             shared UI: swipe card, badges, timeline, chat
    assets/
      work_areas.csv            co-op work locations (name, lat, lon), hand-made
      zip_names.csv             place name per ZIP for rooms with no neighborhood (section 6.1)
      property_records.csv      fictional stand-in for city property records (R-TRUST-04)
    tests/
      test_rules.py  test_matching.py  test_flow.py  test_ml.py  test_live.py  test_privacy.py
      test_seed.py              population, cast, every preset, the reset command (step 6)
      test_trust.py             ownership verification and tenant confirmation (R-TRUST-04/05)
      test_aggregation.py       Around Boston and market coverage (R-AGG-01, section 13.3)
      test_views.py             AppTest: views never write, every window in every preset,
                                every landlord and admin control, privacy (step 7 decision 1)
      test_checklist.py         one AppTest item per section 16 line (L1-L14, M1, F1-F11),
                                run as two passes over one database (step 9)
      windows.py                AppTest helpers shared by the two: Window, the write guard
  web/                          the React demo client and its API (React refactor; web/CLAUDE.md)
    CLAUDE.md  PROGRESS.md  TRACE.md   build spec, section board, trace for the React work
    DEMO_SCRIPT.md              the drivers' page for the React demo (the React demo/RUNBOOK.md)
    scripts/
      start-demo.ps1            one command: build the client if stale, reset to LIVE, serve on :8000
      run-refactor.ps1          the unattended section loop (team only)
      fetch_photos.py           build-time photo fetcher (R-IMG-01); never run by the app
    api/                        FastAPI over demo/core: run.py, server.py, routes/, schemas.py,
                                live.py (SSE), photos.py, uploads.py, static/photos/, tests/
    client/                     Vite + React + TypeScript: src/ (windows/, features/, design/),
                                tests/ (vitest), e2e/ (Playwright; checklist.spec.ts runs section 16
                                twice through four windows)
```

## 5. Stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.11+ (3.13 is installed on this machine) | |
| UI | Streamlit >= 1.40 | `st.query_params`, `st.fragment(run_every=...)`, `st.chat_message` |
| Database | SQLite via SQLModel | file `demo/demo.db`, WAL mode, `check_same_thread=False` |
| Content model | LightGBM (`lightgbm`) | gradient-boosted trees with monotone constraints; per-card contributions via `pred_contrib=True` |
| Collaborative filtering | numpy (+ scikit-learn utilities) | item-to-item cosine similarity; no extra package |
| Baseline | scikit-learn logistic regression | reported on the model card, not used to rank |
| Data loading | pandas | reading the CSVs (`dtype={"zip": str}`) |
| Fake data | Faker with a fixed seed (`SEED = 4604`) | |
| Tests | pytest | test names carry Part C IDs |

Pin exact versions in `requirements.txt` when you first install. If `lightgbm` will not install
on this machine, stop and tell the team; do not swap in another library on your own. Do not add
other dependencies without asking.

## 6. Data sources

### 6.1 Scraped listings (real room facts)
- **File: `demo/data_frozen/listings_2026-12-01.csv`**, a frozen, exact copy of
  `data/processed/listings.csv` (983 rows, SHA-256 in `demo/data_frozen/FROZEN.md`). Columns are
  explained in `demo/data_frozen/data_dictionary_2026-12-01.csv`. The scrapers were still running
  when it was frozen, so the live file will keep changing; the build uses only the snapshot, so
  training results are reproducible. Put the path in `config.py` (`LISTINGS_SNAPSHOT`). To use
  newer data, the team makes a new dated snapshot; never point the code at `data/processed/`.
- **The snapshot is not in git** (decided 2026-12-02: the repo is public and the file holds
  scraped addresses and post text). Teammates get it from the data teammate, put it in
  `demo/data_frozen/`, and check its SHA-256 against `FROZEN.md` (`config.LISTINGS_SNAPSHOT_SHA256`).
  The same applies to `data/interim/`, `data/processed/` and `data/reference/zcta_lookup_cache.json`.
- **The snapshot has 983 rows**: about 520 active (university-portal and Craigslist listings live
  on 2026-12-01) and about 460 past listings from Internet Archive snapshots, mostly 2023–2025.
  After the usable filter below: 905 rows, 443 of them active with a price. Code must still work
  with any row count.
- Read `zip` as a string (`dtype={"zip": str}`) so leading zeros are kept.
- **Fill missing neighborhoods.** 330 active rows, all from Craigslist, have a blank
  `neighborhood` (195 of the 352 pool candidates). Clean names first (step 2 decision,
  2026-12-02): trim whitespace (the snapshot has `"Coolidge Corner "`); merge names that differ
  only in case or spaces into their most common spelling (`"BACK BAY"`, `"BackBay"` -> `"Back
  Bay"`); reduce a pipe list (`"Brighton|Brighton|Chestnut Hill"`) to its most frequent part;
  treat a name containing a digit as blank, since it may hold a street address (R-DATA-01;
  `"21 BEACON ST. / DOWNTOWN"`). Fill a blank with the most common neighborhood among labeled
  usable rows with the same ZIP, otherwise `city`, otherwise the ZIP's name in
  `demo/assets/zip_names.csv`, and set `neighborhood_filled=True`. `city` is blank on every row
  whose neighborhood is blank, so the ZIP table names the 35 ZIPs that have no labeled row
  (72 of the blank candidates). Last resort, for a future snapshot: "ZIP {zip} area". Collaborative filtering
  reasons ("Because you liked the room in Brighton") and the generator's neighborhood clusters
  need a name on every room; the clusters match names, with a ZIP fallback for any name not in a
  cluster.
- **Blank room facts** (`furnished`, `laundry_in_unit`, `private_bath`, `elevator`,
  `wheelchair_accessible`) mean "not stated" and are stored as False, so a card never claims a
  feature the poster didn't state (R-ML-02).
- **Usable rows:** keep only `in_boston_area == True` (within 15 mi of downtown; Craigslist also
  returns NY / NH / far-suburb posts) and `price_outlier == False`. Rows with
  `dates_inconsistent == True` have an end date before the start date (poster typo): use
  `available_from` only, or drop them.
- Use these columns: `listing_id`, `price_low`, `price_basis`, `room_type`, `beds`, `baths`,
  `available_from`, `available_to`, `neighborhood`, `zip`, `lat`, `lon`, `furnished`,
  `laundry_in_unit`, `private_bath`, `elevator`, `wheelchair_accessible`, `parking`,
  `air_conditioning`, `pets_text`, `pref_no_smoking`, `pref_quiet`, `pref_clean`,
  `pref_no_parties`, `landlord_approval_required`, `nearest_mbta_station`,
  `nearest_mbta_walk_min_est`, `dist_northeastern_mi`, `seen_date`, `zori_zip_month`, `is_active`,
  `in_boston_area`, `price_outlier`, `dates_inconsistent`, `possible_duplicate_of`, and for market
  aggregation (section 13.3) `origin` and `source_hosts`.
- `price_low` is monthly. Craigslist weekly or daily prices have already been converted
  (`rent_period` and `price_listed` keep the original). Past listings carry past prices; use
  `seen_date` with `zori_zip_month` to adjust.
- Use stated sublessor preferences (`pref_no_smoking`, `pref_quiet`, `pref_clean`,
  `pref_no_parties`, `pets_text`) to seed that listing's household answers. Fill blanks from the
  synthetic distributions. Blank means "not stated", not "no".
- **Never show** `address_street`, `url`, `title`, `description` or `craigslist_post_id` in the
  app (R-DATA-01). Show neighborhood, facts, and a generated description instead.

### 6.2 Reference data
- `data/reference/mbta_stations.csv` (stop_id, name, lat, lon, municipality, modes)
- `data/reference/campuses.csv` (campus_key, name, lat, lon)
- `data/reference/zcta_centroids.csv` (zip, lat, lon)
- `data/reference/zori_boston.csv` (zip, month, zori): Zillow rent index, used to adjust old prices
- `demo/assets/work_areas.csv`: create it with about 10 co-op work areas and approximate
  coordinates: Kendall Square, Longwood Medical Area, Seaport, Back Bay, Downtown/Financial
  District, Fenway, Harvard Square, Davis Square, Northeastern campus, Waltham.
- `demo/assets/zip_names.csv` (zip, name): hand-made, one well-known place name for each ZIP in
  the usable snapshot rows that has no labeled neighborhood (section 6.1). Team: spot-check it.

### 6.3 Synthetic data (Claude-generated, approved by the professor)
- Generated by **scripts** (`ml/generate_training_data.py`, `seed/population.py`), never typed
  by hand, so it can be regenerated and explained. Fixed seed.
- **One shared listings pool.** The generator builds a pool of 200 real, active scraped rooms
  (section 12.2, step 1), with synthetic listings only as a top-up if the coverage test needs
  them, and writes `ml/data/listings.csv`. The rooms are real; their sublessors, households and
  any adjusted dates are generated. The demo database loads **the same pool**, so
  collaborative filtering has swipe history on the rooms people actually see in the demo.
- Every synthetic row has `synthetic=True`, and so does every pool listing, real room or not
  (section 3). `ml/DATA_CARD.md` documents how it was made.

## 7. Domain model

**Sides:** sublessor (with a household of remaining roommates), subletter, landlord. Staff is
the admin persona that reviews flags and runs Demo Control.

**Profile questions** (fixed answers only; free text is display-only and never a model input):

| Key | Answers | Who answers |
|---|---|---|
| `bedtime` | `before_11`, `11_to_1`, `after_1` | subletter; household |
| `cleanliness` | `relaxed`, `average`, `very_tidy` | subletter; household |
| `guests` | `rarely`, `sometimes`, `often` | subletter; household |
| `noise` | `quiet`, `some_noise`, `lively` | subletter; household |
| `smoking` | `no`, `outside_only`, `yes` | subletter; household (`household_smoking_ok`: yes/no) |
| `pets` | subletter: `none`, `has_pet`; household: `no_pets`, `pets_ok` | both |

**Subletter request:** period, max monthly budget, work area, needs (furnished: yes/no/any;
private bath preferred; step-free or elevator needed), optional free text.

**Live audience profile** (section 14.3): created on stage through a constrained form so every
possible answer still has rooms to show:
- First name: picked from a fixed list (`AUDIENCE_NAMES = Jamie, Robin, Casey, Morgan, Avery,
  Quinn, Rowan, Skyler`), never typed.
- Email: prefilled `audience.demo@bu.edu`; the driver may first type a non-school address to show
  the failed check.
- Period: dropdown of `CO_OP_PERIODS` = Jan 4 to Jun 26, 2027; May 10 to Aug 20, 2027;
  Jul 6 to Dec 18, 2027.
- Budget: slider from `BUDGET_MIN = 1000` to `BUDGET_MAX = 2200` in steps of 50.
- Work area: dropdown from `work_areas.csv`. Habit answers: the fixed answers above.
- Needs: furnished (yes/no/any) and private bath preferred only. The step-free need is **not**
  offered on the live form: only 36 of the 352 pool candidates are step-free (2 at $1,000 or
  less), so a live answer could dead-end, and section 16.3 does not test needs. It stays on the
  regular request form and in the tests (decision B, 2026-12-02).
- The profile is stored with `is_audience=True` and `synthetic=True`.

**State machines** (every transition goes through `core/services.py` and writes an event):

- User verification: `unverified -> verified` or `failed` (retries counted) `-> locked` after 3 fails.
- Listing: `draft -> pending_landlord -> live -> on_hold -> filled`;
  side states `rejected` (landlord said no), `blocked` (landlord account not verified),
  `flagged` (red flag, hidden from decks), `removed` (staff confirmed fraud),
  `landlord_no_response` (listing approval timed out, sublessor can resend).
- Match (after a mutual like): `matched -> proposed -> roommates_approved -> landlord_pending
  -> landlord_approved -> signed -> paid -> moved_in -> completed`; or `cancelled` with
  `cancel_reason` in {`roommate_rejected`, `landlord_rejected`, `landlord_timeout`,
  `withdrawn`, `fraud`}.
- Payment (simulated): at signing the subletter pays first month + deposit -> `held`.
  Move-in confirmed -> first month `released_to_sublessor`. Move-out check passed -> deposit
  `returned_to_subletter`. A deal cancelled while money is still `held` (for example fraud
  confirmed after payment) returns it to the subletter (`returned_to_subletter`, event
  `payments_refunded`; PR #5 review, 2026-12-03). (A dispute path to staff is optional, only if
  time allows.)

## 8. Database schema (SQLModel)

| Table | Key columns |
|---|---|
| `user` | id, role (`sublessor`/`subletter`/`landlord`/`staff`), display_name (first name only), email, school, verification_status, verify_tries, synthetic, is_audience, persona_key |
| `landlord` | id, user_id, company (fictional), account_verified, demo_response (`approve`/`reject`/`none`), verified_via (nullable: `deed`/`management_agreement`, R-TRUST-04), verified_at |
| `listing` | id, sublessor_id, landlord_id, pool_id (row in the shared pool), source (`scraped`/`synthetic`), source_listing_id (nullable, from scrape), dates_adjusted, neighborhood_filled, neighborhood, zip, lat, lon, room_type, beds, baths, rent, start_date, end_date, furnished, laundry_in_unit, private_bath, step_free, elevator, generated_description, listing_text (nullable, sublessor-written, display-only, scanned by R-FLAG-01), status, flag_reasons (JSON), price_reference (JSON), synthetic, lease_on_file, lease_end (CHECK end_date <= lease_end), tenant_confirmed_at (R-TRUST-05) |
| `household` | listing_id, roommate_names (JSON, fictional first names), bedtime, cleanliness, guests, noise, smoking_ok, pets_ok |
| `request` | id, subletter_id, start_date, end_date, budget, work_area, needs_furnished, wants_private_bath, needs_step_free, free_text, active, waitlisted (F10; carried to a widened request; step 7 decision 2) |
| `profile_answer` | id, user_id, question, answer |
| `swipe` | id, from_user_id, to_user_id, listing_id, target_detail (nullable), note (<= 140 chars), liked (bool), pass_reason (nullable), score_at_time, content_score, cf_score, cf_weight, model_mode (`hybrid`/`content`/`rules`), synthetic, created_at |
| `match` | id, listing_id, sublessor_id, subletter_id, status, cancel_reason, created_at, updated_at |
| `approval` | id, match_id or listing_id, approver_kind (`roommate`/`landlord`), approver_name, decision (`pending`/`approved`/`rejected`/`expired`), reason, requested_at, reminded_at, decided_at |
| `agreement` | match_id, rent, deposit, fee, start_date, end_date, address (fictional, generated when the agreement is created; shown only on the signed agreement, R-PRIV-01), landlord_approval_id, signed_by_sublessor_at, signed_by_subletter_at |
| `payment` | id, match_id, kind (`first_month`/`deposit`/`fee`), amount, status |
| `message` | id, match_id, sender_id, text, flagged, flag_reason, created_at |
| `staff_item` | id, kind (`listing_flag`/`message_flag`/`note_flag`/`ownership_review`; a `note_flag` refers to a swipe whose like note was flagged, an `ownership_review` to an `ownership_document` whose parcel the records don't hold), ref_id, reasons, status (`open`/`cleared`/`fraud_confirmed`; an ownership review `approved`/`rejected`) |
| `ownership_document` | id, landlord_id, kind (`deed`/`management_agreement`), file_name, stored_path (nullable; the stored upload's name, never served), owner_name, parcel_id, uploaded_at, status (`pass`/`fail`/`pending`), reason, next_step (R-TRUST-04) |
| `outcome` | id, match_id, worked_out (bool), answered_by |
| `event` | id, at (demo clock), actor_id, kind, ref_table, ref_id, payload (JSON) |
| `setting` | key, value: `demo_now`, `model_mode` (`hybrid`/`content`/`rules`), `force_fail_student_check`, `scenario`, `suggested_persona_<role>` (a user id, `signup:<persona>` for a cast member not signed up yet, or `new_audience`; step 6 decision 3), `audience_user_id`, `contrast_a_listing`, `contrast_b_listing`, `reset_generation` (new on every reset; a cache key, no event) |

All timestamps come from `clock.now()`. Never call `datetime.now()` outside `clock.py`.
A due-time event (the 48 h reminder, the 72 h expiry) is stamped with its due time, not the
time the clock jump found it, so one +72 h jump logs the reminder at +48 h (`log_event(at=...)`,
step 5 decision 3).
Timestamps are naive datetimes in Boston local time (the demo runs in one place).

Added in S2 of the React refactor (2026-12-06, `web/CLAUDE.md` 3.1-3.2): the `ownership_document`
table, `landlord.verified_via` and `verified_at`, `listing.lease_on_file`, `lease_end` and
`tenant_confirmed_at`, and the staff item kind `ownership_review` with the statuses `approved` and
`rejected`. The schema fingerprint changed, so `reset_db` rebuilds an older file.

Schema decision E (2026-12-02): `agreement.address` and `swipe.synthetic` were added (R-PRIV-01,
R-DATA-02), `payment`, `outcome` and `profile_answer` got their own `id`, and `user.role` includes
`staff` for the admin persona.

Added in step 1 (2026-12-02, team OK'd 2026-12-02): `listing.listing_text`, because R-FLAG-01
scans "listing text" and section 15 needs sublessor-written text (Riley's "Zelle the deposit to
hold it", the opener's "Lease requires owner consent; not confirmed"), but no column held it; and
the approval decision `expired`, so a timed-out request (R-TRUST-03) leaves the landlord's queue.
Status columns carry CHECK constraints, so the database rejects values outside section 7.

## 9. Business rules (Rule IDs)

These IDs match spec sheet section B5 and Part C (the spec's older IDs R-AI-01 and R-PERF-02
are retired: their content now lives in R-ML-01). Put the logic in `core/rules.py`,
`core/matching.py` or `core/services.py`; reference the ID in a comment next to the code that
enforces it.

| ID | Rule |
|---|---|
| R-TRUST-01 | A listing goes live only after a **verified** landlord account approves it. Unverified landlord means status `blocked` with a reason. "Verified" rests on R-TRUST-04. |
| R-TRUST-02 | Both students pass the simulated school-email check before they can list, swipe or like. 3 failed tries locks the account. |
| R-TRUST-03 | The landlord approves the **specific subletter** before the agreement can be signed. Reminder at `LANDLORD_REMINDER_HOURS = 48`, expiry at `LANDLORD_TIMEOUT_HOURS = 72`: the match is cancelled (`landlord_timeout`) and the listing returns to `live`. The same timings apply to listing approval (expiry sets `landlord_no_response`). |
| R-TRUST-04 | A landlord account is verified only after the simulated two-part ownership check passes: a document on file (a deed, or a management agreement signed by the record owner of a company-owned parcel) and the owner name and parcel ID typed from it matching a row of `demo/assets/property_records.csv` (fictional stand-in for city assessing and registry records). Nothing is parsed or sent online. A parcel the records don't hold goes to staff review (`ownership_review`: **Approve** / **Reject**). A pass, or a staff approval, verifies the account and sends its `blocked` listings to the landlord's queue. Uploads (PDF, PNG, JPEG or SVG, at most 5 MB) are stored only to say "Document on file" and are never served back; a scenario load deletes them. |
| R-TRUST-05 | A sublessor must be the current tenant: a listing needs a lease on file (simulated) and a lease end, and its sublet may not end after the lease ("Your sublet can't run past your lease (ends {date})."). The landlord's listing approval confirms the tenant (`tenant_confirmed_at`); "Not a current tenant of this unit" is a reject reason. Pool rooms and live cast rooms start with the lease on file and the tenant confirmed (no event). |
| R-ROOM-01 | All remaining roommates approve the subletter before the request goes to the landlord. Any rejection cancels the match (`roommate_rejected`). |
| R-PAY-01 | Deposits and rent are paid only on the platform. Text asking for off-platform payment is flagged (section 13.2). |
| R-FLAG-01 | A listing priced under 60% of the neighborhood median, or any listing text, like note or chat message asking for off-platform payment, is flagged and goes to staff review. A flagged listing is hidden from every deck until staff clear it (section 13.2). Every room in the demo passes the price check, seeded pool rooms included (Part 0 A, 2026-12-03, section 12.2). |
| R-HOLD-01 | One active deal per listing and per subletter. A listing is `on_hold` from landlord approval of a subletter until the deal completes or is cancelled. Proposing on a held listing, or signing a second deal, is refused with a clear message. |
| R-MATCH-01 | A match exists only after a mutual like (in either order). A one-sided like never opens a chat and the liker never sees a rejection. |
| R-FAIR-01 | Matching uses only the fixed answers, dates, price, commute, listing features and swipe history. No protected traits anywhere (section 3). |
| R-PRIV-01 | Before a match: first name, school, dates, answers, note and a verified badge only. No last name, email or address. Exact address (generated, fictional) appears only on the signed agreement. |
| R-ML-01 | Models rank only pairs that passed eligibility (section 11.1). If a model is off or fails to load, fall back (hybrid -> content -> rules) and show a label saying which mode is ranking. |
| R-ML-02 | Every reason and watch-out on a card is built only from facts in the data (commute minutes, answers, prices, dates, the user's own likes). Never invent one. |
| R-ML-03 | Collaborative filtering uses only swipe history. Its weight grows with the user's own swipes (`w = n / (n + CF_K)`, `CF_K = 10`) and is zero for a room with no swipe history. The household side uses the content model only. |
| R-PRICE-01 | The suggested price is advice only; the sublessor sets the rent. |
| R-DATA-01 | Scraped data supplies room facts only. Never display street address, URL, title, original description or post ID. |
| R-DATA-02 | Synthetic users and listings are labeled synthetic in the database and in the UI. Every demo listing is synthetic; one built from a real scraped room is labeled "Synthetic · real room facts". Around Boston rooms (R-AGG-01) are not Roomr listings: real posts shown as room facts, labeled "Unverified · not on Roomr" and "Real listing · room facts only". |
| R-LOG-01 | Every state change writes an `event`. Dashboard metrics are computed only from events. |
| R-UX-01 | Every failed check or refusal tells the user what happened and what they can do next. |
| R-AGG-01 | A room the scrapers found elsewhere ("Around Boston", section 13.3) is shown only as an external, unverified listing: it never enters a swipe deck, never matches and never gets a chat, and it has no household or landlord on Roomr. It shows room facts only (R-DATA-01; "Original post on {source} (link hidden in the demo)"), plus illustrative photos that are never the poster's own (R-IMG-01), runs the R-FLAG-01 price check (a failing room shows "Price far below area median: possible scam" and sorts last), and is ranked only on facts we have (dates, price, commute), labeled "Fit on dates, price and commute only", never "match %". |
| R-IMG-01 | Room cards in the React client show illustrative, openly licensed photos (web/CLAUDE.md 3.4), never the listing's own: each photo carries the always-visible label and alt text "Illustrative photo · not this room" ("Illustrative photo of {neighborhood}" on a neighborhood photo). Licenses CC0, Public Domain Mark, CC BY or CC BY-SA only; author, license and source page on the **Photo credits** page. No people, faces or photos of people, no readable numbers, signs, plates, logos or watermarks. No title giving a street address or naming a street where a scraped post sits; file names are content hashes. Fetched once at build time (`web/scripts/fetch_photos.py`), every shipped file opened and reviewed, committed with `web/api/static/photos/manifest.json`; only reviewed entries are served, nothing is fetched at runtime. Assigned by SHA-256 of the listing id (or Around Boston key), so a room looks the same in every view. People never get photos (initials art). The Streamlit backup keeps its placeholder block (section 14.6). |

## 10. Simulated checks (`core/verification.py`)

Each check returns `CheckResult(status: "pass" | "fail" | "pending", reason: str, next_step: str)`
and is shown in the UI with a "Simulated check" badge. Outcomes are deterministic: driven by data
and Demo Control switches, never random.

| Check | Pass | Fail |
|---|---|---|
| `check_student_email(email)` | ends with `.edu` and `force_fail_student_check` is off | otherwise. Increments `verify_tries`; locks at 3 |
| `check_landlord_account(landlord)` | `account_verified` is True | False -> listing `blocked` |
| `check_landlord_ownership(kind, owner_name, parcel_id, file_name, records)` (R-TRUST-04) | a deed naming the parcel's record owner, or a management agreement naming the record owner of an `llc` parcel (names compared case- and punctuation-insensitively, ignoring "LLC"/"Inc") | no document: "Attach your deed or a management agreement."; a name mismatch: "The document names {doc_owner}, but city records list {record_owner} as the owner of parcel {id}."; a parcel not in the records is `pending` (staff review). Every result shows the "Simulated check" badge and caption |
| `landlord_decision(landlord)` | `demo_response` is `approve` (the landlord window can still click either button) | `reject` -> rejected with reason; `none` -> stays pending until timeout |

Non-school demo emails use the reserved domain `example.com`.

`demo_response` never fires by itself: only the landlord window's **Approve** / **Reject** buttons
decide. `services.simulate_landlord(approval_id)` applies `landlord_decision` for tests and
scenario presets; `none` simply means nobody clicks, so the request times out (step 5 decision 5).

The checks are pure functions: they read their inputs (the email, the `force_fail_student_check`
switch, the tries already used) and return a `CheckResult`; they never write to the database.
`core/services.py` applies the result (increments `verify_tries`, sets `failed` or `locked`) and
logs the event, as every transition in section 7 does (step 2, 2026-12-02).

## 11. Matching pipeline (`core/matching.py`)

### 11.1 Eligibility (rules, before any model)
Written once, as the pure function `check_eligibility` in `core/eligibility.py`, which the
training-data generator and `core/matching.py` both call (step 3 decision, 2026-12-02).
A (listing, subletter) pair is eligible only if all of these hold:
- listing `status == live` (not flagged, held, rejected or blocked) and its landlord is verified;
- subletter is verified, has an active request, and has no deal in `landlord_approved` or later;
- date overlap covers at least `MIN_OVERLAP_FRAC = 0.6` of the subletter's requested days
  (below 1.0 shows a yellow "partial date overlap" warning on the card);
- `rent <= budget`;
- step-free or elevator need, if set, is met by the listing (`listing.step_free` comes from the
  scraped `wheelchair_accessible`, `listing.elevator` from `elevator`; blank means not met);
- the subletter has not already swiped on that listing (for the subletter deck) and the household
  has not already swiped on that subletter (for the sublessor deck).

### 11.2 Scoring
- **Subletter side (does the subletter like this room?):**
  `pA = (1 - w) * pA_content + w * p_cf`, with `w = n / (n + CF_K)` where `n` is the number of
  swipes this subletter has made, and `w = 0` for a listing with no swipe history (R-ML-03).
  Also `w = 0` when there is no CF evidence for the pair: none of the rooms the subletter swiped
  has any similarity to this one (step 4 decision 1, 2026-12-02; in practice rooms in another
  co-op period, which are never co-swiped).
- **Household side (does the household like this subletter?):** `pB = pB_content`.
- `match_score = sqrt(pA * pB)`. Displayed as "{round(100 * match_score)}% match".
- **Fallbacks (R-ML-01):** if CF is unavailable, `w = 0` (mode `content`). If the LightGBM models
  are missing or fail, use the rule score (mode `rules`). The current mode is shown on every deck:
  "Ranked by: hybrid model", "content model", or "rules (model unavailable)".
- **Rule score:** `0.35 * date_overlap_frac + 0.25 * price_fit + 0.20 * commute_fit +
  0.20 * habit_match`, each scaled 0 to 1 (weights live in `config.py`). The parts (step 2,
  2026-12-02; constants in `config.py`):
  - `price_fit = clip((1 - price_ratio) / 0.3, 0, 1)`: full credit at 30% or more under budget;
  - `commute_fit = clip((90 - commute_min) / (90 - 5), 0, 1)`: 1 at 5 min, 0 at 90 min;
  - `habit_match` = mean of six 0–1 parts: `bedtime_match`, `1 - diff / 2` for cleanliness,
    guests and noise (ordinal distance), `1 - smoking_conflict` and `1 - pets_conflict`. It uses
    only the section 12.1 features, so training can compute it from the feature table.

### 11.3 Commute estimate (`core/commute.py`)
Straight-line based and always labeled "estimate":
- distance from listing to work area <= 1.0 mi: walking, 20 min per mile;
- otherwise: walk to the nearest MBTA station (26 min per straight-line mile, the same constant
  the scraped data uses) + 5 min wait + `TRANSIT_TRANSFER_MIN = 8` min transfer allowance + 4 min
  per straight-line mile from that station to the work area. The transfer allowance is added to
  every trip that uses the T, since straight-line riding ignores line changes (team decision,
  2026-12-02). Walk-only trips get no allowance. Clamp to 5–90 minutes.

### 11.4 Decks
- **Subletter deck:** one large card at a time, best `match_score` first, with **✕ Pass** and
  **♥ Like** buttons. Like can target the whole card or one detail chip (for example "In-unit
  laundry") with an optional note. Pass shows optional reason chips (too far / too expensive /
  wrong dates / roommates / other) and can be skipped. **After every swipe, the remaining cards
  are re-scored and re-ordered.** A counter shows "Learning from your swipes: n" and the current
  CF weight as a small bar.
- **Sublessor deck:** the same card style for subletters, ranked by `match_score` for that
  listing, plus a **Likes you** tab sorted the same way.
- **Top pick:** the highest-scoring eligible card per user per demo-clock day, highlighted.
  Remembered in the setting `top_pick_subletter_<user_id>` (or `top_pick_listing_<listing_id>`
  for a household) as `<day>:<id>`, so it stays fixed for that day; once swiped, there is no new
  top pick until the next demo day (step 5 decision 7).
- **Audience spotlight (demo mode):** when `audience_user_id` is set, the sublessor window shows a
  pinned "Audience profile" card above its deck with that profile's match % and its rank in this
  household's list ("Ranked #37 of 52 for this room"), so the audience can find it whatever its rank.

### 11.5 Reasons and watch-outs (R-ML-02)
- **Content contributions:** LightGBM `pred_contrib=True` gives each feature's contribution to
  the card's score. Take the top 2–3 positive contributions whose **favorable** template's fact
  holds (table below). If fewer than 2 have a positive contribution, fill up to 2 with the
  remaining favorable facts in contribution order: every one is still a true fact, never an
  invented one (step 5 decision 10).
- **CF reason:** when `w >= 0.2` and the CF contribution `w * (p_cf - pA_content)` is positive,
  add "Because you liked the room in {neighborhood}" using the liked listing with the highest
  similarity to this card.
- **Watch-outs:** the 1–2 most negative contributions, shown as amber chips:
  "Different bedtimes ({theirs} vs {yours})", "{n} min commute", "Smoking conflict",
  "No pets allowed", "Only covers {pct}% of your dates", "Near the top of your budget".
- **Watch-outs** are filled the same way from the **unfavorable** templates (at least 1, at most 2).
  A feature's two templates never both hold, so a fact is never both a reason and a watch-out.
- In rule mode, use the largest and smallest rule-score components instead (each component
  centered at 0.5 and weighted; habit parts at a sixth of the habit weight each).
- Join reasons with " · ". On the subletter deck commute always appears as a fact, either as a
  reason or a watch-out (it replaces the last reason or watch-out when the list is full).
- **Household side (sublessor deck):** reasons come from model B and use only the profile's
  answers, dates and whether the like carried a note. Budget, work area and commute never appear,
  because R-PRIV-01 allows only first name, school, dates, answers, note and badge before a match
  (step 5 decision 6).
- **Templates** (S = subletter deck, theirs = the household's answer; H = sublessor deck, theirs =
  the subletter's answer). `WATCHOUT_COMMUTE_MIN = 30`, `PARTIAL_DATES_WATCHOUT_BELOW = 0.9`,
  `BUDGET_WATCHOUT_RATIO = 0.9`; percentages are rounded down:

  | Feature | Favorable (reason) | Unfavorable (watch-out) |
  |---|---|---|
  | `date_overlap_frac` | S: "Covers your dates" (100%), "Covers {pct}% of your dates" (>= 90%) | S: "Only covers {pct}% of your dates" (< 90%); H: "Your room covers {pct}% of their dates" (< 90%) |
  | `coverage_frac` | H: "Takes your whole sublet period" (100%), "Takes {pct}% of your sublet period" (>= 90%) | H: "Only takes {pct}% of your sublet period" (< 90%) |
  | `price_ratio` | S: "${budget - rent} under budget" (ratio < 0.9) | S: "Near the top of your budget" (ratio >= 0.9) |
  | `commute_min` | S: "{n} min to {work_area}" (< 30 min) | S: "{n} min commute" (>= 30 min) |
  | `bedtime_match` | "Same bedtime" | "Different bedtimes ({theirs} vs {yours})" |
  | `cleanliness_diff` | "Both {answer}" (e.g. "Both very tidy") | "Different tidiness ({theirs} vs {yours})" |
  | `guests_diff` | "Both have guests {answer}" | "Different guest habits ({theirs} vs {yours})" |
  | `noise_diff` | "Both prefer quiet" / "Both fine with some noise" / "Both like a lively home" | "Different noise levels ({theirs} vs {yours})" |
  | `smoking_conflict` | S: "Smoke-free home" (non-smoker, no-smoking home), "Smoking OK here"; H: "Non-smoker", "Smokes outside only", "Smoker (your household allows smoking)" | "Smoking conflict" |
  | `pets_conflict` | S: "Pets allowed" (has a pet); H: "No pets", "Has a pet (you allow pets)" | S: "No pets allowed"; H: "Has a pet (your household: no pets)" |
  | `furnished_match` | S: "Furnished" (asked for furnished) | S: "Furnished not listed", "Comes furnished (you asked for unfurnished)" |
  | `private_bath_match` | S: "Private bathroom" (asked for one) | S: "Private bathroom not listed" |
  | `laundry_in_unit` | S: "In-unit laundry" | S: "In-unit laundry not listed" |
  | `note_present` | H: "Left a note with their like" | (none) |

  "Not listed" is used because a blank room fact means "not stated", not "no" (section 6.1).

### 11.6 Contrast-pair picker (`pick_contrast_pair(subletter_id)`)
Used after the live audience profile is created. Among listings eligible for that subletter:
- **A (strong match):** highest `match_score` among listings the subletter has not **passed**
  (a passed room can never match, and L10 needs A to be able to match). If that room is
  synthetic, a real room (`source = "scraped"`) within `CONTRAST_REAL_A_WITHIN = 0.05` of its
  score is A instead (the best such room), provided the gap rule still holds for it (some other
  eligible room at least `CONTRAST_MIN_GAP` below it); otherwise A is the top room (step 7
  follow-up decision B2, 2026-12-03).
- **B (weak match):** among the rest that give a gap of at least `CONTRAST_MIN_GAP`, the lowest
  `match_score` whose household list has the profile in its bottom half (rank below the middle,
  as B's spotlight shows it), so L9 shows a low rank; if none does, the lowest `match_score` among
  the rest. Still eligible (so the profile appears on B's side). (Pre-step-7 Part 0 B, 2026-12-03.)
- Eligibility here is the household side's: "already swiped" means the household has swiped this
  subletter, so a room the audience already liked can still be A (step 5 decision 9).
- `matching.pick_contrast_pair` only computes; `services.save_contrast_pair` saves the settings.
- Require `score(A) - score(B) >= CONTRAST_MIN_GAP = 0.30`; if no pair reaches it, return the
  pair with the largest gap and a warning.
- Saves `contrast_a_listing` and `contrast_b_listing`, sets the sublessor window's suggested
  persona to A's sublessor, and sets the landlord window's suggested persona to A's landlord.

## 12. The models

### 12.1 Features (`core/features.py`, one function used by training AND the app)
`date_overlap_frac`, `coverage_frac` (share of the listing's dates covered),
`price_ratio` (rent / budget), `commute_min`, `bedtime_match`, `cleanliness_diff`,
`guests_diff`, `noise_diff` (ordinal distance 0–2), `smoking_conflict`, `pets_conflict`,
`furnished_match`, `private_bath_match`, `laundry_in_unit`, `note_present` (household side only).
Assert in a test that no protected attribute appears in any feature list (RT-FAIR-01).

Definitions (decisions A and C, 2026-12-02):
- `note_present` = 1 when the subletter attached a note to their like of this listing
  (`swipe.note`). It is never read from `request.free_text`: free-text content is never a model
  input (R-FAIR-01), so RT-FAIR-01's scores are identical with and without request notes.
- `smoking_conflict` = 1 when the subletter answers `yes` and the household's `smoking_ok` is no,
  or the subletter answers `no` and `smoking_ok` is yes. `outside_only` never conflicts.
- `pets_conflict` = 1 when the subletter `has_pet` and the household is `no_pets`.
- `furnished_match` = 1 when the need is `any` or the listing's furnished fact equals the need;
  `private_bath_match` = 1 when the subletter doesn't want a private bath or the listing has one.
  Both mean "need met".

Neighborhood is **not** a content feature; it only enters through collaborative filtering
(see the limitation in section 12.6).

### 12.2 Training data generator (`ml/generate_training_data.py`)
1. **Listings pool: 200 active scraped rooms** (team decision, 2026-12-01). `POOL_SIZE = 200`.
   - **Candidates:** usable rows (section 6.1) with `is_active == True`,
     `room_type == "private_room"`, a `price_low`, and `price_low <= BUDGET_MAX` (a room above the
     highest budget can never be eligible). Drop rows whose `possible_duplicate_of` points at
     another candidate (none do in the snapshot). Also drop private rooms priced for the whole
     unit (`price_basis == "whole_listing"`, 3 rows), since their price isn't the room's rent.
     That leaves 349 rows (352 before that drop).
   - **Scam-priced rooms are left out** (Part 0 A, 2026-12-03, reversing decision 3a of
     2026-12-02). Drop candidates priced under 60% of their comparable median (R-FLAG-01, with
     the reference the app computes, section 13.1; a room is never its own comparable): 20 rows,
     15 of them at $1,000 or less, leaving **329 candidates**. Every room in the demo passes the
     price check; seeded rooms are checked like any other listing. The cost: only 33 candidates
     at $1,000 or less, so the real rooms miss the 12-per-period minimum in summer and fall (6
     each; reported as missed targets). The synthetic top-ups below bring every period back to 12.
   - **Dates: keep real dates where they fit, re-date the rest.** For each candidate, measure
     how much of each `CO_OP_PERIOD` its real dates cover (ignore `available_to` when
     `dates_inconsistent` is True; a blank `available_to` means open-ended).
     - Covers at least `MIN_OVERLAP_FRAC` of one or more periods, with a known end date: keep
       the real dates and assign the period it covers best.
     - Open-ended (no end date) and available by a period's start: assign the period that needs
       rooms most and set the end to that period's end. Keep the real start only if it is at most
       `REAL_START_MAX_LEAD_DAYS = 14` days before the period start; otherwise move the start to
       the period start (up to 7 days earlier, from the seed). Either way set
       `dates_adjusted=True`, because the end date is invented (decision D, 2026-12-02: 62 of the
       81 open-ended candidates start in Nov 2026, which would otherwise make 9–13 month sublets).
     - Otherwise: assign the period that needs rooms most and set the dates to that period
       (start up to 7 days earlier, end up to 7 days later, from the seed), with
       `dates_adjusted=True`. A blank `available_from` counts as unknown and falls here.
     - `dates_adjusted=True` whenever any date shown is not the poster's own.
     In the snapshot, of the 352 candidates, 153 rooms with a known end date fit spring (Jan to
     Jun 2027), 83 fit summer, and only 1 fits fall, so most fall rooms will be re-dated. That is expected.
     Say so in the data card and on the model card. Never show adjusted dates as the poster's own.
   - **Sample 200 with the fixed seed, stratified so that:** each period gets 65 to 70 rooms;
     each period has at least 12 rooms at $1,000 or less and at least 15 between $1,000 and
     $1,400 (the bottom of the budget slider is where the coverage test is tightest); both sources
     (Craigslist and portals) are represented; and no neighborhood is more than 15% of the pool.
     If a constraint can't be met from real rows, meet as many as possible and report which.
   - **Keep real facts:** price, location, room facts and stated preferences come from the row.
     Each pool listing stores `source = "scraped"`, `source_listing_id`, `dates_adjusted` and
     `neighborhood_filled`, and gets a generated description, never the scraped text (R-DATA-01).
   - **Synthetic top-up only if needed:** if the coverage test (section 16.3) fails with the 200
     real rooms, add the fewest synthetic listings that make it pass (sampled from the scraped
     distributions, `source = "synthetic"`, `synthetic=True`). Do not remove real rooms to make
     room for them. **Every synthetic top-up passes the price check** (Part 0 A2): its rent is
     at least 60% of its place's price-reference median, rounded up to $25
     (`SYNTHETIC_RENT_STEP`), and inside the band it fills; a place where that is impossible is
     skipped. The eligibility half now needs 2 (fall, at $1,000). For the contrast-gap half
     (2026-12-03, option (iii)) the generator adds `GAP_TOP_UP_ROOMS` = 8 spring, 6 summer, 4
     fall synthetic rooms at or below $1,000 covering their whole period (place and facts from a
     candidate, rent drawn from the low-price candidates and raised to the place's floor), so the
     pool is 200 real + 20 synthetic rooms. "Fewest that make it pass" could not be met: every
     regeneration retrains the models, which moves the gaps, and no count made all 200 seeded
     cells pass. The counts were re-chosen after Part 0 A on 2,000 fresh random answer sets
     (2.5% -> 1.1% under the gap; default grid 0.23 -> 0.386).
   - **Data card reports:** snapshot file and hash, candidate count, real rooms in the pool,
     rooms per period, how many dates were adjusted per period, synthetic top-ups, and how many
     pool rooms are priced under 60% of their comparable median and were kept without the price
     check (and why).
   - The price reference (section 13.1) uses **all** usable rows in the snapshot, active and
     past, not only the pool.
2. **Households:** seeded from scraped stated preferences (section 6.1), blanks filled from
   distributions (for example, more `11_to_1` and `after_1` bedtimes than `before_11`).
   Mapping: `pref_quiet` -> `noise = quiet`; `pref_clean` -> `cleanliness = very_tidy`;
   `pref_no_smoking` -> `smoking_ok = no`; `pref_no_parties` -> `guests = rarely`;
   `pets_text` `allowed` / `not_allowed` -> `pets_ok` / `no_pets`.
   Then each co-op period x price band (<= $1,000, $1,000–1,400, above) gets at least
   `SMOKING_PETS_HOUSEHOLDS_PER_BAND = 3` live rooms whose household allows both smoking and pets,
   changing only drawn households (never one whose scrape states no smoking or no pets), so a
   smoker or pet owner on the live form still has a strong match (section 16.3; step 5 option (a),
   2026-12-03). In the snapshot this changes 24 households: 36 of 200 allow smoking, 77 pets, 28 both.
3. **Subletters (about 300):** periods from `CO_OP_PERIODS` with a few days of jitter; budgets
   around the rent distribution; weighted work areas; answers from the same distributions.
4. **Hidden preferences** (in `ml/generator_config.py`, realistic and non-linear, so trees and
   CF have something real to learn):
   - persona types (`commute_focused`, `budget_focused`, `lifestyle_focused`) with different weights;
   - a commute tolerance per person (utility flat until 20–40 minutes, then dropping steeply);
   - a price cliff above about 90% of budget;
   - dealbreakers (a smoking conflict is a hard no for most non-smokers; some people avoid pets);
   - an interaction (bedtime mismatch hurts more when the household is `lively`);
   - **neighborhood taste clusters**: each person leans toward one cluster of neighborhoods
     built from the pool's actual neighborhoods (for example Allston/Brighton/Brookline,
     Cambridge/Somerville/Medford, Fenway/Mission Hill/Symphony/Roxbury, Back Bay/South End/
     Downtown/Jamaica Plain). List the clusters in `generator_config.py` and the data card.
     The content model cannot see this; only swipe history reveals it. This stands in for real
     tastes our questions don't capture (feel of the area, building style, photos).
   - plus per-person jitter and logistic noise.
5. **Swipes:** each subletter sees up to 30 eligible listings and likes or passes. Each household
   reviews the subletters who liked it, plus a few others, and likes or passes.
6. **Outcomes:** for mutual likes, decide `worked_out` from habit match plus noise.
7. Write `ml/data/listings.csv`, `ml/data/users.csv`, `ml/data/swipes.csv` (about 9,000 subletter
   swipes plus household swipes) and `ml/data/outcomes.csv`, all with `synthetic=True`
   (step 3 decision, 2026-12-02). Each household is stored as columns of its row in
   `listings.csv`; each swipe carries `seq`, its order among that person's swipes (the learning
   curve in section 12.5 reveals the first k). `listings.csv` also carries `demo_status`
   (`live`, `filled` or `pending_landlord`): the generator, not the seed, picks the ~15 rooms that
   section 15.2 shows as not live, so the coverage test and the seed agree. `users.csv` never
   carries a hidden preference (persona type, tolerances, clusters).
8. **Only the generator imports `generator_config.py`.** The models must recover the preferences
   without seeing them. The generator also writes `ml/data/hidden_truth.json` (constants, each
   room's cluster, each subletter's draws); `ml/train.py` reads it only for the printed
   comparison in section 12.5, never for fitting, early stopping or calibration (team decision,
   2026-12-02).

### 12.3 Content models (`ml/train.py`)
- Model A (subletter side) and Model B (household side): `lightgbm.LGBMClassifier`, small trees
  (`num_leaves=15`, `min_child_samples=30`, `learning_rate=0.05`, up to 400 trees with early
  stopping on a validation split).
- **Monotone constraints** so the model can never prefer a worse fact: +1 for `date_overlap_frac`,
  `coverage_frac`, `bedtime_match`, `furnished_match`, `private_bath_match`, `laundry_in_unit`,
  `note_present`; -1 for `price_ratio`, `commute_min`, `cleanliness_diff`, `guests_diff`,
  `noise_diff`, `smoking_conflict`, `pets_conflict`.
- Also train logistic regression on the same features as a **baseline** for the model card.
  Model B stays LightGBM even though logistic regression edges it on household AUC (step 4:
  0.749 vs. 0.737 on 1,810 fit rows; with the step 5 pool changes and Part 0 A, 0.737 vs.
  0.692): LightGBM keeps the monotone constraints and
  the per-card contributions the reasons need (step 5 decision 2, 2026-12-02). Logistic
  regression stays a baseline and never ranks.
- Save boosters with `booster_.save_model()` to `models/content_a.txt` and `models/content_b.txt`.

### 12.4 Collaborative filtering (`core/cf.py`)
- Build a subletter-by-listing matrix from swipes: like = 1, pass = -1, not shown = 0.
- Item-to-item similarity: cosine similarity between listing columns, shrunk by co-swipe count
  (`sim * n_co / (n_co + CF_SHRINK)`, `CF_SHRINK = 5`).
- Raw CF score for user u and listing j: similarity-weighted average of u's likes minus
  `CF_PASS_WEIGHT = 0.5` times the same for u's passes, over listings u has swiped.
- Convert raw scores to `p_cf` with the calibration fitted in training (`models/cf_calibration.json`).
- The app builds the matrix from the training swipes plus every swipe in the demo database, and
  updates it after each swipe: only the new swipes are applied to the running co-swipe and
  dot-product counts (`cf.CFCounts`), which gives exactly the numbers of a full rebuild (step 7
  follow-up, 2026-12-03). New swipes therefore affect the next card immediately.

### 12.5 Evaluation and the model card
- Split by person: `GroupShuffleSplit` 80/20 by subletter (and by listing for model B), so test
  people are never seen in training.
- **Comparison table** on held-out users: ROC AUC and precision@5 (of mutual likes) for random
  order, rule score, logistic regression, LightGBM content model, and hybrid after 10 swipes.
- **Learning curve:** for each held-out subletter, reveal their first k swipes (k = 0, 5, 10, 15)
  as history and rank the rest. Report precision@5 of subletter likes for content-only, CF-only
  and hybrid at each k. Expected shape: CF-only starts near random and rises, content-only stays
  flat, and hybrid starts equal to content (w = 0 at k = 0). Whether hybrid then pulls ahead
  depends on how much CF adds beyond what content already knows. On the step 4 data it does not:
  hybrid stays within noise of content-only (k = 10: 0.665 vs. 0.669, paired difference
  -0.004 ± 0.015 se), and the team accepted that result as it is (step 5 decision 1,
  2026-12-02). With the step 5 pool changes (section 12.2: smoking-and-pets households, gap
  top-ups, Part 0 A's price check) it is 0.572 vs. 0.569, +0.003 ± 0.012 se: still within the
  non-inferiority bound.
  The model card reports the curve as it comes out; never claim that hybrid ranks
  better than content. Do not tune the generator or the hidden preferences to change the shape.
- Write everything to `models/model_card.json`: row counts, data source "synthetic", the table,
  the curve, LightGBM feature importance. Print (do not save to the app) a comparison of learned
  effects against the hidden preferences.
- Sanity tests: content model AUC at least random + 0.1; hybrid at k = 10 **not worse** than
  content-only at k = 10 by more than `HYBRID_NONINFERIORITY_SES = 2` standard errors of the
  paired per-user difference (non-inferiority: mean(hybrid - content) >= -2 * se(hybrid -
  content), step 5 decision 1). `CF_K = 10` stays: L5 needs a visible CF weight bar and a CF
  reason by swipe 8.
- **Evaluation details** (step 4 decisions 2–4, 2026-12-02):
  - Held-out subletters (by subletter) and held-out listings (by listing) are drawn separately.
    Model B's training rows also leave out every pair with a held-out subletter, so neither
    model has seen a held-out subletter's pair. Early stopping and CF calibration (Platt scaling,
    folds of training subletters) use the training side only.
  - The shipped boosters in `models/` are the evaluated ones (no refit on all data), so the
    model card describes exactly what the app runs. `models/` is committed.
  - Every method ranks the same cards: each held-out subletter's swipes from swipe 16 on
    (`EVAL_FROM_SEQ`), for held-out subletters with at least 20 swipes. A user's history is
    their first k swipes by `seq`; CF similarities come from training subletters only.
    Household scores use `note_present = 0` when ranking (a note exists only on a like).
    Random order is reported as its expected precision. Precision@5 is reported with standard
    errors over users.

### 12.6 Known limitation (say this if asked)
Collaborative filtering learns neighborhood tastes from swipes. In a real launch, neighborhood
preference can act as a proxy for protected traits, so a real product would monitor CF effects
by neighborhood and cap CF's weight. In the demo all data is synthetic, and the content model has
no neighborhood feature.

### 12.7 Retrain (optional, scenario S14)
An admin button retrains the content models on the generated swipes plus demo swipes, then
updates the model card. CF already updates after every swipe without retraining.

## 13. Price reference and red flags

### 13.1 Price reference (`core/pricing.py`)
- Comparables: all usable rows in the frozen snapshot (active and past, not only the pool) with
  a price and the same `room_type` (per-room prices for
  rooms, whole-listing prices for entire units, using `price_basis`). A private room priced
  `whole_listing` is not a comparable, and neither is an entire unit priced `per_bedroom`
  (23 rows, median $1,250 against $2,525 for whole-unit prices).
- Adjust older captures to today's level: `price * zori(latest month, zip) / zori(seen month, zip)`
  when both values exist. The latest month is that ZIP's latest month in `zori_boston.csv`
  (2026-10 in the reference file); the seen-month value is the snapshot's `zori_zip_month`.
  Missing either: the price is used unadjusted.
- Group by neighborhood (filled names, section 6.1), then ZIP, then within 1 mile. Need at least
  `MIN_COMPS = 5`, otherwise widen to all of Boston for that room type: every usable row (the
  15-mile area), labeled "the Boston area". A listing is never its own comparable. Show "Similar
  rooms in {area}: median ${x} (from {n} listings)" and add "(small sample)" when n < 10.

### 13.2 Red flags (`core/rules.py`, R-FLAG-01)
- `PRICE_LOW`: rent < `0.6 * median` -> "Price is {pct}% below the neighborhood median."
  Every room in the demo passes it: scam-priced candidates are left out of the pool and synthetic
  top-ups are priced to pass (section 12.2, Part 0 A).
- `OFF_PLATFORM`: case-insensitive patterns in listing text, like notes and chat messages:
  venmo, zelle, cash app / cashapp, wire transfer, e-transfer / etransfer / e transfer,
  western union, gift card, paypal friends, bitcoin / crypto (whole words: "cryptography" is not
  flagged), "send (me / us) (the / a) deposit", "deposit first", "pay (the / a / your)
  (deposit) before (the) tour / you see / seeing / viewing". Widened 2026-12-02 (team decision)
  to catch "send me the deposit", "send us a deposit", "e-transfer" and "pay the deposit before
  you see it"; "pay the deposit on the platform" is not flagged.
- A flagged listing goes to `flagged`, disappears from all decks, and opens a `staff_item`.
  Staff can **Clear** or **Confirm fraud** (`removed`, its open matches cancelled with `fraud`,
  events logged). **Clear** returns the listing to `live` only if its landlord already approved it;
  otherwise it goes on to the landlord check (`pending_landlord`, or `blocked` under an unverified
  landlord), because R-TRUST-01 lets a listing go live only after landlord approval (step 5
  decision 4).
- A flagged like note opens a `note_flag` staff item; the like still counts (step 5 decision 1).
- A flagged message is still shown, with a warning banner on the recipient's side:
  "Only deposits paid here are protected. Never pay outside the platform." A `staff_item` opens.
  **Confirm fraud** on a message the **sublessor** sent removes that match's listing (`removed`,
  events logged), cancels every open match on it with `fraud` and returns held money; the listing
  never goes back to `live`. On a message the **subletter** sent it cancels only that match
  (Part 0 B, 2026-12-03).

### 13.3 Market aggregation: "Around Boston" (`core/aggregation.py`, R-AGG-01)
Added in S3 of the React refactor (`web/CLAUDE.md` 3.3). Supply is scattered over Craigslist,
university portals and social media; Roomr pulls what the scrapers found into one search, merges
duplicates, runs the same price check, and invites the posters to join. Verified two-sided matching
is still the product: these rooms are display-only.
- **What is real:** the frozen snapshot (983 rows of 2026-12-01): Craigslist Boston (two
  searches), six university off-campus housing portals, past listings from the Internet Archive.
  Nothing is scraped at runtime. Planned sources (Reddit through its API; Facebook and Instagram
  through partnerships and users pasting a link to their own post, since Meta platforms don't
  allow scraping; student-built sites) are listed as "Planned", never with a listing.
- **Which rooms:** usable active rows (section 6.1) with a monthly price for what is offered
  (the price-basis rule of section 13.1), minus the Roomr pool's rooms (`source_listing_id`).
  Portal cross-posts are already one row (`source_hosts` lists every portal); rows linked by
  `possible_duplicate_of`, and identical Craigslist reposts (same place to about 10 m, price, room
  type, dates, size and facts), are merged into one entry listing every source. Portal rows are
  never merged on facts (two identical rooms in one building are two rooms). Each entry has an
  opaque key (`ext-` + a hash of its scraped ids), a generated description with no roommate claim,
  the nearest T stop with the scraped walk estimate, `seen_date`, and the price check.
- **Fit:** the rule score's `date_overlap_frac`, `price_fit` and `commute_fit` parts (section
  11.2) re-weighted to sum to 1. Habits are unknown and never scored. A post with no start date is
  never guessed: it has no fit and fails the date filter; an open-ended room covers through the
  request's end.
- **Hard filters** (`external_for`): the eligibility rules that need no household or landlord:
  date overlap >= `MIN_OVERLAP_FRAC`, rent <= budget, a step-free need met by a step-free entry or
  an elevator. Sorted by fit; price-flagged rooms are kept but sorted last. The tab's headline
  counts every room and says how many are flagged as possible scams; the text at the end of the
  deck and in the no-match state counts only rooms that pass the price check.
- **Invite:** `services.invite_external_poster` logs `external_invite_sent` (ref: the subletter;
  payload: the key), once per (subletter, room); a repeat answers ok and logs nothing. No contact
  details exist or are used. The dashboard counts the invites (`Dashboard.market`).
- **Market coverage** (`market_coverage`): rows scraped, by origin (Craigslist, portals, Internet
  Archive), active, usable, priced, duplicates merged (portal cross-posts and reposts), rooms on
  Roomr vs. Around Boston, price-flagged rooms, and the sources registry with last crawl dates.
- Entries are real posts shown as room facts, not synthetic: they carry "Unverified · not on
  Roomr" and "Real listing · room facts only" instead of the "Synthetic" badge (R-DATA-02 covers
  Roomr's own users and listings).

## 14. The app

### 14.1 Windows and live refresh
- One app; the role comes from the URL: `?role=sublessor`, `?role=subletter`, `?role=landlord`,
  `?role=admin`. A sidebar "Acting as" dropdown picks the persona for that role. After a scenario
  loads, or the contrast pair is picked, it defaults to the suggested persona. A suggestion of
  `signup:<persona>` opens that window's sign-up form with the persona's **Fill demo values**
  (MAIN, F1); `new_audience` opens the **New audience profile** form (LIVE).
- In the sublessor window, when a contrast pair exists, two sidebar buttons switch instantly:
  **View as strong match (A)** and **View as weak match (B)**.
- Shared state lives only in SQLite. `st.session_state` holds form drafts only.
- Each window has one refreshing panel, a watcher that draws nothing (`components.live_watch`,
  `@st.fragment(run_every="2s")`, at the top of the page, outside any tab). It compares
  `queries.change_signature()` (reset generation, scenario, newest event id) with the one the page
  was drawn with and redraws the whole page when it changed. Every state change writes an event
  (R-LOG-01), so the panels that show other people's actions (queues, likes, matches, chat,
  status timelines, the audience spotlight, the dashboard) follow within about 2 s, and their work
  runs only when something changed. The card being acted on is held in place across redraws, and
  forms keep what was typed (performance pass, 2026-12-04; before, each panel was its own
  refreshing fragment).
- Buttons that call a service do it in the button's callback (`components.on_click`), so a click
  runs the page once.
- Every preset form has a **Fill demo values** button so drivers don't type during the demo.
- Every screen shows the current scenario name, demo-clock time and ranking mode in a slim top bar.

### 14.2 Sublessor view
Sign-up (school email check) -> create listing (facts, dates, rent with suggested price) ->
household answers and roommate first names -> status card (pending, live, blocked, rejected,
no response with **Resend**) -> **Swipe subletters** deck (with the audience spotlight in demo
mode) -> **Likes you** -> matches with chat -> **Propose sublet** -> roommate approvals (simulated
buttons, one per roommate) -> agreement (**Sign**) -> **Room checked** at move-out -> outcome question.

### 14.3 Subletter view
- **New audience profile** form (section 7): name from the list, email, period, budget slider,
  work area, habit answers, needs (furnished and private bath only; no step-free need on the live
  form, section 7). Submitting runs the school-email check.
- **Swipe** deck (section 11.4) with match %, reasons, watch-outs, partial-overlap warning, the
  learning counter and the ranking-mode label.
- **Likes you** (sublessors who liked this profile) -> matches with chat -> agreement (**Sign**,
  **Pay first month + deposit (simulated)**) -> **Confirm move-in** -> outcome question.
- No-match state: widen budget or commute, or **Join waitlist**, with an alert when a new eligible
  listing goes live.

### 14.4 Landlord view
Account badge (verified or not) -> approval queue with two kinds of item: **listing** and
**subletter for unit**. **Approve**, or **Reject** with a reason picked from a list
(lease doesn't allow subletting / unit not available / subletter doesn't meet requirements /
other). List of units and their current deals.

### 14.5 Admin view (Demo Control)
- **Scenario loader**: dropdown + **Load**, then a confirm step (it resets the database, section
  15.4). Open windows follow the new suggested personas within about 2 s; while a load runs they
  show "No scenario is loaded yet, or one is loading right now" (step 8).
- **Live controls**: **Pick contrast pair** for the audience profile (shows "A: {name}, {x}% ·
  B: {name}, {y}%" and a warning if the gap is small); **Show ranking before/after swipes**
  (side by side: the rooms still in the deck, top 5 as ranked at 0 swipes, content only, and top 5
  now, each with its move, "▲ was #10"; a caption counts the rooms already swiped, which are in
  neither column). Every pick moves the sublessor and landlord windows to A's people, even when
  it picks the same pair again.
- **Demo clock**: current time, buttons for +1 day, +72 hours, jump to move-in, jump to move-out.
  The jumps act on the deal picked in a "Deal" dropdown (deals with an agreement that aren't
  finished, most recently updated first; the first is the default): move-in is the agreement's
  start date, move-out its end date, both at `CLOCK_JUMP_TIME` (09:00). Jump to move-out stays
  disabled, with the reason under it, until move-in is confirmed for that deal, and
  `services.jump_clock` refuses it with a next step. Every clock move runs the reminders and
  expiries that fell due (section 8), other deals' included.
- **Switches**: ranking mode (hybrid / content / rules); force the student check to fail. A mode
  switch redraws the other windows' decks within about 2 s.
- **Staff review queue**: flagged listings, chat messages and like notes, each with its reasons,
  **Clear** / **Confirm fraud**.
- **Dashboard** (events only, R-LOG-01; redraws within about 2 s of each event): listings filled before move-out
  ("n of m live listings": signed on or before the listing's start date), median days from
  listing to signed agreement (from `listing_created`, or from `population_loaded` for pool
  rooms), funnel (signed up -> verified -> listing live -> swiped -> matched -> proposed ->
  approved -> signed), drop-off reasons (failed checks, landlord rejections, timeouts, roommate
  rejections, one-sided likes). It counts events after `population_loaded` (the starting
  state), in two columns split at `scenario_loaded`: the preset's own setup, which went through
  services like any run, and this run (step 9).
- **Model card** (from `models/model_card.json`): data source (synthetic), row counts, the
  comparison table, the learning-curve chart (`st.line_chart`), one line saying what the curve
  shows at k = 10 (never that the hybrid ranks better, section 12.5), top factors
  (`st.bar_chart`, `MODEL_CARD_TOP_FACTORS`), and notes from the data card (the 20 synthetic
  rooms, the dates set for the demo per period). **Retrain content model** is not built (step 9:
  a retrain would replace the shipped, evaluated models).
- **Add listing** helper (F10): one click lists Elena's West Medford room through services and
  Harbor Gate approves it, so it goes live and alerts the waitlist; once per load (step 9).

### 14.6 Look and feel
Clean and simple. Streamlit theme in `.streamlit/config.toml`. The swipe card should be large and
readable from the back of a room (big match %, short reasons, big buttons). Consistent badges:
"Synthetic" (or "Synthetic · real room facts" on a listing with `source="scraped"`),
"Simulated check", "Verified", status colors (green pass, amber pending or
warning, red fail). No photos: use a neutral placeholder block with the neighborhood name.
(The React client overrides this for room cards: illustrative, openly licensed photos, always
labeled "Illustrative photo · not this room", rule R-IMG-01 and web/CLAUDE.md 3.4. The Streamlit
backup keeps the placeholder, and people never get photos in either.)

## 15. Demo data and scenarios

### 15.1 Named cast for presets (`seed/cast.py`, all fictional, all synthetic)
| Persona | Role | Facts |
|---|---|---|
| Maya | sublessor | maya.demo@northeastern.edu; private room in a 3BR in Mission Hill, $1,150, 2027-01-02 to 2027-06-30; roommates Priya and Sam; household `11_to_1`, `very_tidy`, `sometimes`, `quiet`, no smoking, no pets |
| Leo | subletter | leo.demo@drexel.edu; Kendall Square, 2027-01-03 to 2027-06-30; budget $1,300; answers match Maya's household; note "Quiet, tidy, on co-op at a biotech." |
| Jordan | subletter | jordan.demo@bu.edu; also fits Maya's room but scores lower than Leo |
| Taylor | subletter | taylor.demo@tufts.edu; Back Bay work area, $700 budget (no matches) |
| Alex | subletter | alex@example.com (fails the student check) |
| Riley | sublessor | riley.demo@suffolk.edu; the planted scam: Back Bay studio at $650 with "Zelle the deposit to hold it" |
| Chris | sublessor | chris.demo@bc.edu; listing under an unverified landlord |
| Northline Properties | landlord | verified by its deed (record owner Northline Properties LLC, parcel RP-02120-014); manages Maya's unit and the four opener listings |
| Harbor Gate Rentals | landlord | verified by a management agreement signed by the record owner, Harbor Gate Holdings LLC (RP-02116-003); manages the background units and Riley's two listings |
| Quick Keys Management | landlord | **not** verified: its seeded deed names Quick Keys Holdings LLC, but the records list Larkmoor Realty Trust LLC for RP-02134-022; manages Chris's unit |
| Beacon Row Realty | landlord | **not** verified, no document yet (F12); manages Hana's Jamaica Plain unit (RP-02130-031, record owner Elmwood Court Holdings LLC) |
| Hana | sublessor | hana.demo@northeastern.edu; private room in Jamaica Plain, $1,200, 2027-01-02 to 2027-06-30, under Beacon Row (F12) |

Every fact lives in `seed/cast.py`, with the **Fill demo values** data for the forms. Facts this
table doesn't state (step 6 decision 4, 2026-12-03): Maya's room is furnished, without in-unit
laundry; Leo needs nothing ("any" furnished, no private bath); Jordan works in Longwood, Jan 4 to
Jun 26, $1,250, bedtime before 11, average tidiness, guests sometimes, some noise; Taylor and Alex
use the spring dates and default answers; Riley's second listing is a Fenway room at $1,150; Chris's
is an Allston room at $1,100; Noor's Brighton room at $1,200 (Northline) is Leo's second match in
F8; Elena's West Medford room at $700 is the F10 **Add listing** room; the staff persona is Pat.
Every cast listing carries the sample lease (`lease_SAMPLE.svg`) and a lease end on the first Aug 31
on or after its sublet's end (R-TRUST-05). F12's **Fill demo values** are two attempts: Beacon
Row's old deed naming itself (fails), then the management agreement signed by Elmwood Court
Holdings LLC (passes); the samples are in `web/client/public/samples/`.
Cast listings take their coordinates from their ZIP. Every cast listing passes the price check
except Riley's studio, which fails it for both reasons (74% under the median, and "Zelle").

### 15.2 Background population (`seed/population.py`)
Loads the shared listings pool (200 real rooms + 20 synthetic top-ups), all live except about 15 shown as filled or pending for
realism (picked by the generator from periods and price bands with rooms to spare, and loaded
as `listings.csv`'s `demo_status` says; the coverage test counts live rooms only), through the same price check as any listing (every pool room passes it, Part 0 A), each with a generated sublessor and household, and about 60 background subletters
taken from the generated users, with their swipes, so decks look real and CF has history.
These rows are bulk-inserted (not through services, which would take far longer than a preset
may) and logged as one `population_loaded` event with the counts: they are the starting state, so
the dashboard counts only what happens after it (step 6 decision 2). CF doesn't count a background
swipe twice: matching keys generated users by `persona_key` `gen:<id>` and rooms by `pool_id`, and
keeps one value per (user, room) cell, so a loaded swipe and its copy in the training swipes are
one cell. Demo clock starts at `2026-12-08 09:00`.

### 15.3 Live opener listings
Four listings managed by Northline Properties start as `pending_landlord`, spread across
neighborhoods, prices and household habits. One of them has the note "Lease requires owner
consent; not confirmed" so the landlord can reject it on stage. In `seed/cast.py`: Ava (Allston,
$1,050, spring, lively, smoking and pets OK), Ben (Jamaica Plain, $1,300, summer, early and quiet,
pets OK), Carmen (Somerville, $1,550, fall, middle answers) and Dev (South End, $1,450, spring, the
note). All four pass the price check.

### 15.4 Scenario presets (`seed/scenarios.py`)
`load_scenario(name)` resets the database to the base seed, applies the preset state, sets
`setting.scenario` and the suggested personas. Each preset must load in under 2 seconds
(`SCENARIO_LOAD_MAX_SECONDS`, from a warm process). Every preset step goes through
`core/services.py` (so it writes its events) at `2026-12-08 09:00`; the clock never moves during a
load. Loads are deterministic: the same ids and rows every time (only `reset_generation` differs).
Every load verifies the cast landlords by submitting their ownership documents through services
(R-TRUST-04): Northline and Harbor Gate pass, Quick Keys fails, Beacon Row has none.
Each preset holds only the cast its section 16 line needs, plus the landlords and staff; the
openers appear only in `LIVE` and `LIVE_BACKUP` (step 6 decision 5). `LIVE_BACKUP`'s Quinn has the
default answers in a cell of the default grid (spring, $1,300, Kendall Square) and swipes the top
card 8 times (like, like, pass, like, pass, like, like, pass).

| Name | Starting state | Suggested personas (sublessor / subletter / landlord) |
|---|---|---|
| `LIVE` | Base pool live, the four opener listings pending, no audience profile yet | — / New audience profile / Northline |
| `LIVE_BACKUP` | Like `LIVE` after the opener, with a ready audience profile ("Quinn"), 8 swipes made, and the contrast pair picked | A's sublessor / Quinn / A's landlord |
| `MAIN` | Maya and Leo not signed up yet; forms prefilled by **Fill demo values** (scripted rehearsal and backup) | Maya / Leo / Northline |
| `AFTER_MATCH` | Maya and Leo matched, chat open (for jumping ahead) | Maya / Leo / Northline |
| `F1_STUDENT_FAIL` | Alex not signed up | — / Alex / — |
| `F2_LANDLORD_REJECTS_LISTING` | Maya's listing `pending_landlord` | Maya / — / Northline |
| `F3_LANDLORD_TIMEOUT` | Maya and Leo at `landlord_pending`, requested at clock time | Maya / Leo / Northline (`demo_response = none`) |
| `F4_SCAM_LISTING` | Riley's listing flagged, staff item open | Riley / Leo / — |
| `F5_SCAM_MESSAGE` | Leo matched with Riley's second (unflagged) listing, chat open | Riley / Leo / — |
| `F6_UNVERIFIED_LANDLORD` | Chris's listing submitted under Quick Keys | Chris / — / Quick Keys |
| `F7_ROOMMATE_REJECTS` | Maya and Leo `proposed`, roommate approvals pending | Maya / Leo / — |
| `F8_DOUBLE_BOOKING` | Maya's listing `on_hold` for Leo; Jordan matched with Maya earlier; Leo also matched with a second listing (Noor's), waiting for Northline (`landlord_pending`) | Maya / Jordan, then Leo / Northline |
| `F9_ONE_SIDED` | Jordan has liked Maya's room | Maya / Jordan / — |
| `F10_NO_MATCHES` | Taylor signed up with the $700 Back Bay request | — / Taylor / — |
| `F11_MODEL_OFF` | Same as `MAIN` after Leo's request, deck populated | Maya / Leo / — |
| `F12_LANDLORD_OWNERSHIP` | Beacon Row Realty unverified with no document; Hana's listing `blocked` under it; Leo signed up | Hana / Leo / Beacon Row |

## 16. Acceptance checklist (the demo script)

The build is done when every item below works, run through the four windows with no errors.

### 16.1 Live run (`LIVE`), the headline demo
- [ ] L1. Landlord: four pending listings appear; approve three, reject the fourth with "Lease doesn't allow subletting"; the approved ones go live, the rejected one never appears in any deck.
- [ ] L1b. Landlord (React window): open Northline's verification panel (**How this account was verified**): "Ownership verified · deed + city record (simulated)", the deed's file name, the parcel and the record owner (R-TRUST-04).
- [ ] L2. Subletter: **New audience profile**. A non-school email fails with "2 tries left"; the school email passes.
- [ ] L3. Subletter: the form only offers allowed values (name list, period dropdown, budget slider, work-area list, fixed answers); submitting creates the profile with `is_audience=True`.
- [ ] L4. Subletter: the deck shows cards with match %, 2–3 true reasons, 1–2 watch-outs, and "Ranked by: hybrid model".
- [ ] L5. Subletter: after each swipe the counter increases, the CF weight bar grows, and the remaining cards re-order. By swipe 8, at least one card shows "Because you liked the room in ...".
- [ ] L5b. Subletter (React window): open **Around Boston**: "{n} more rooms elsewhere fit your dates and budget" (at least 5 for the default answers), each card with its source badges, "Unverified · not on Roomr", "Fit on dates, price and commute only", the price check and **Ask them to join Roomr** (section 13.3).
- [ ] L6. Admin: **Show ranking before/after swipes** shows the top 5 at 0 swipes next to the top 5 now (the same rooms, the ones still in the deck, with each room's move).
- [ ] L7. Admin: **Pick contrast pair** returns A and B with a gap of at least 30 points and switches the sublessor and landlord windows to A's people.
- [ ] L8. Sublessor as A: the audience spotlight shows a high match % and a top rank, with reasons.
- [ ] L9. Sublessor as B: the spotlight shows a low match % and a low rank, with watch-outs; B's own deck top shows other subletters who fit B better.
- [ ] L10. Back as A: A likes the audience profile. If the audience had liked A's room, "It's a match!" appears in both windows; otherwise A appears in the subletter's **Likes you** and a like there makes the match. Chat works both ways.
- [ ] L11. Sublessor A: **Propose sublet**; both roommates approve.
- [ ] L12. Landlord (A's landlord): approves the audience profile for the unit; the room goes on hold; agreement created; both sign; payment shows "Held".
- [ ] L13. Admin: model card shows the comparison table and the learning curve; the dashboard counts the run.
- [ ] L14. `LIVE_BACKUP` loads straight into the state after L7.

### 16.2 Scripted rehearsal (`MAIN`) and failure presets
- [ ] M1. `MAIN` runs end to end: listing -> landlord approval -> Leo's deck with Maya's room as top pick -> mutual like -> chat -> roommates -> landlord approves Leo -> sign -> pay -> move-in -> move-out -> outcome; dashboard updates.
- [ ] F1: Alex's email fails with "2 tries left"; locked on the third failure.
- [ ] F2: landlord rejects with a reason; Maya sees it; the room is in no deck.
- [ ] F3: +72 h -> reminder event at 48 h, then cancelled at 72 h; Maya is notified; Leo sees "This room is available again".
- [ ] F4: Riley's listing shows both flag reasons in the staff queue and is in no deck; **Confirm fraud** removes it.
- [ ] F5: Riley sends "Zelle me the deposit to hold it" -> Leo's window shows the warning banner; staff item opened.
- [ ] F6: Chris's listing shows "Can't go live: landlord account not verified"; Quick Keys' account shows why (its deed names another owner than the records).
- [ ] F7: a roommate rejects -> match cancelled; Leo is back in his deck; Maya's room is live for others.
- [ ] F8: Jordan's proposal is refused ("This room is on hold"); Northline's approval of Leo for his second room is refused ("This subletter already has an active sublet"). (Step 6 decision 1: no service path reaches a second signing, so the signing guard, "You already have an active sublet", is covered by `test_RT_HOLD_01_double_booking` only.)
- [ ] F9: Maya passes on Jordan -> no match, no chat, Jordan sees nothing.
- [ ] F10: Taylor sees "No rooms match yet" with options; **Join waitlist**; admin **Add listing** -> Taylor gets an alert.
- [ ] F11: ranking mode switched to rules -> the deck re-ranks with the "rules (model unavailable)" label and still works.
- [ ] F12: Beacon Row's sample deed fails with the mismatch reason; the sample management agreement passes, the badge turns green and Hana's blocked listing moves to the queue; **Approve** puts it live, in Leo's deck. (React landlord window; the Streamlit backup only loads F12.)

### 16.3 Coverage guarantee (why the live demo can't dead-end)
For every combination of `CO_OP_PERIODS` x budget steps x work areas (with the default habit answers
`config.DEFAULT_SUBLETTER_ANSWERS`: the middle answer of each question, non-smoker, no pet; team
decision, 2026-12-02),
and for 200 random combinations of habit answers (fixed seed; each drawn with a random period,
budget step, work area and live-form needs, step 5 decision 8, since the full cross would be 150,000
cells): at least `MIN_ELIGIBLE = 8` eligible live listings, and a contrast pair with a gap of at
least `CONTRAST_MIN_GAP`. Scored with no swipe history (w = 0), as a fresh live profile is.
This is a test (`test_TC_LIVE_01_coverage`, with the random-habit gap half in
`test_TC_LIVE_01_coverage_random_habits`). If it fails, fix the listings pool, not the test.

## 17. Tests (`demo/tests/`, pytest)

Test names carry the Part C IDs so the spec sheet can point to them.

| Test | Checks |
|---|---|
| `test_TC_MATCH_01_eligibility` | ineligible pairs (dates, budget, status, hold, step-free, already swiped) never reach ranking |
| `test_TC_MATCH_02_seed_ranking` | in `MAIN`, Maya's room is Leo's top pick; Leo tops Maya's Likes you |
| `test_TC_EXPL_01_reasons_are_true` | every reason's numbers equal the computed facts |
| `test_TC_EXPL_02_watchouts_are_true` | every watch-out matches a real negative fact |
| `test_TC_CF_01_weight` | `w = 0` at 0 swipes, rises with swipes, and is 0 for a listing with no history |
| `test_TC_CF_02_reranks` | after liking 3 rooms in one neighborhood cluster, similar rooms move up the deck |
| `test_TC_LIVE_01_coverage` | section 16.3: eligible rooms in every cell, contrast gap on the default-answer grid |
| `test_TC_LIVE_01_coverage_random_habits` | section 16.3: contrast gap for the 200 random habit combinations |
| `test_TC_LIVE_02_contrast_pair` | picker returns two eligible listings, A above B, gap rule respected |
| `test_TC_FLOW_01_happy_path` | `MAIN` flow reaches `completed` and writes the expected events |
| `test_RT_TRUST_01_student_check` | non-.edu fails; third failure locks |
| `test_RT_TRUST_02_unverified_landlord` | listing becomes `blocked` |
| `test_RT_TRUST_03_landlord_reject` | rejected listing is in no deck |
| `test_RT_TRUST_04_timeout` | reminder at 48 h, cancel and reopen at 72 h |
| `test_RT_ROOM_01_roommate_reject` | match cancelled, listing live |
| `test_RT_OWN_01_ownership_check` | every row of the ownership check table (R-TRUST-04), the upload rules, a document row and event per outcome |
| `test_RT_OWN_02_ownership_unblocks` | a pass verifies the account and moves its blocked listings to `pending_landlord`; the account shows its evidence |
| `test_RT_OWN_03_staff_review` | an unknown parcel opens an `ownership_review`; **Approve** verifies like a pass, **Reject** fails the document |
| `test_RT_TEN_01_lease_end` | a sublet past the lease end, or without a lease, is refused with the next step |
| `test_RT_TEN_02_tenant_confirmed_on_approval` | the landlord's approval sets `tenant_confirmed_at`; the trust chain shows it |
| `test_TC_PRICE_01_price_reference` | the reference shows the median and listing count; it is advice only (the saved rent is the one entered, checked at step 5) |
| `test_RT_FRAUD_01_low_price` | price under 60% of median is flagged |
| `test_RT_FRAUD_02_off_platform` | patterns flagged in listing text, notes and messages |
| `test_RT_HOLD_01_double_booking` | the proposal refusal in F8, and the signing guard (staged directly; unreachable through services) |
| `test_RT_MATCH_01_one_sided` | no match and no chat without a mutual like |
| `test_RT_FAIR_01_no_protected_traits` | feature lists and tables contain no protected attributes |
| `test_RT_ML_01_fallback` | CF off -> content mode; models missing -> rules mode; label shown in each |
| `test_RT_ML_02_monotone` | sweeping commute up (or price ratio up) never raises the content score |
| `test_RT_DATA_01_no_scraped_identifiers` | rendered card data never includes address, URL, title, original description |
| `test_RT_AGG_01_external_listings` | Around Boston rooms: active, priced, never a pool room, cross-posts and reposts merged, the price check on each (the known scam-priced rows flagged), generated descriptions, no identifier (R-AGG-01, R-DATA-01) |
| `test_RT_AGG_02_external_fit_uses_known_facts_only` | the fit is the date, price and commute parts re-weighted; habits never change it; unknown dates are never guessed; the hard filters |
| `test_RT_AGG_03_invite_idempotent` | one `external_invite_sent` per (subletter, room); refusals with a next step; the dashboard counts it |
| `test_S3_default_live_audience_sees_rooms_elsewhere` | the default LIVE audience sees at least 5 rooms in Around Boston |
| `test_S3_market_coverage_matches_the_snapshot` | 983 rows; Craigslist, 6 portals and the Internet Archive live; planned sources with no listings |
| `test_RT_IMG_01_*` (`web/api/tests/test_photos.py`) | the reviewed photo set (R-IMG-01): allowed licenses, credits, files matching their SHA-256, at least 20 / 8 / 12 photos, about 8 MB at most; only manifest files served (traversal is a 404); assignment stable across processes and the same in every view; every photo labeled "Illustrative"; no address or snapshot street in a title; content-hash file names; adaptations stated on the credits page; the empty-manifest fallback |
| `test_ML_beats_random` | content model AUC at least random + 0.1 on held-out users |
| `test_ML_hybrid_curve` | hybrid at k = 10 is not worse than content-only at k = 10 by more than 2 standard errors of the paired difference (section 12.5) |
| `test_scenarios_load` | every preset in section 15.4 (F12 included) loads twice with identical tables, the second load in under 2 s, with its scenario setting, suggested personas, and one check that follows its section 16 line |
| `test_M1_main_end_to_end` | `MAIN` through services to `completed`, with the dashboard's events present |
| `test_checklist` | every section 16 line (L1-L14, M1, F1-F11) through the windows in AppTest, two passes in one session over one database, each item loading its preset (step 9 checkpoint) |
| `web/client/e2e/checklist.spec.ts` | the React checklist: every section 16 line in order (L1, L1b, L2-L5, L5b, L6-L14, M1, F1-F12) through four browser windows that stay open, each item loading its preset from Demo Control, run twice in a row against one server (React S10) |

## 18. Build order and checkpoints

Work one step at a time. At the end of each step: run `pytest`, check the app starts, summarize
what changed, log to `TRACE.md`, and **stop for the team's review** before starting the next step.

| Step | Build | Checkpoint |
|---|---|---|
| 1 | `requirements.txt`, `core/config.py`, `core/db.py`, `core/models.py`, `core/clock.py`, `core/events.py`, `assets/work_areas.csv` | Database creates and resets; clock advances |
| 2 | `core/pricing.py`, `core/commute.py`, `core/features.py`, `core/rules.py`, `core/verification.py` + tests | Rule tests pass on hand-made fixtures |
| 3 | `ml/generator_config.py`, `ml/generate_training_data.py`, `ml/DATA_CARD.md` | Eligibility half of the coverage test: at least `MIN_ELIGIBLE` eligible live rooms for every period and budget step (work area doesn't affect eligibility); data card written. The contrast-gap half needs the models and runs at step 5; if it fails there, go back to the pool (decision F) |
| 4 | `ml/train.py` (LightGBM A and B, logistic baseline), `core/cf.py`, calibration, model card + `test_ml.py` | Comparison table and learning curve exist; tell the team what they show |
| 5 | `core/matching.py` (eligibility, hybrid scoring, reasons, watch-outs, contrast picker, fallbacks), `core/services.py` + flow tests | `test_TC_FLOW_01` and the CF and coverage tests pass headless |
| 6 | `seed/cast.py`, `seed/population.py`, `seed/scenarios.py`, `seed/reset.py` | Every scenario loads; TC-MATCH-02 passes |
| 7 | `app.py`, `views/components.py` (swipe card), subletter and sublessor views, live refresh, audience form, spotlight | L2–L5 and L8–L10 work across two windows |
| 8 | Landlord and admin views (scenario loader, live controls, clock, switches, staff queue) | L1, L6, L7, L11–L12 and F1–F7 work |
| 9 | F8–F11, dashboard, model card page, styling, optional retrain | The whole checklist passes twice in a row |

## 19. How to work in this repo

- Before coding a step, state a short plan (files, functions, tests) and wait for an OK if the
  plan changes anything in this file.
- Keep business logic in `core/` as plain functions. Views only read state and call
  `core/services.py`. Nothing in `views/` writes to the database directly.
- Put constants in `core/config.py`; no magic numbers in views or services.
- Type hints on public functions. Short docstrings that cite the Rule ID they enforce.
- Don't add features, pages or dependencies that aren't in this file. Ask first.
- If a rule here is ambiguous or conflicts with another, ask instead of guessing.
- When a rule or threshold changes, update this file and note which spec sheet section
  (B2–B8, Part C) needs the same change.
- Never edit `data/` or `data-scrape/`. If the demo needs data the scrape lacks, ask.
- Do not commit `data/raw/` (see `data/README.md`). `demo/demo.db` and `ml/data/` can be
  regenerated, so keep them out of git as well.

## 20. Trace (spec sheet Part D)

Automatically log every user prompt, system response, rule update and test result in
`demo/TRACE.md` for future reference and debugging. One entry per work session or step:

```
### <date and time> · Step <n>: <title>
- Prompt (summary):
- What was built or changed (files):
- Rule or threshold changes:
- Tests run and results:
- What broke and how it was fixed:
- Open questions for the team:
- Steering (team writes this): what we rejected or changed in the AI's output, and why
- Verification (team writes this): what we checked ourselves before accepting it, and how
```

Leave the **Steering** and **Verification** lines for the team. Never fill them in on their
behalf. After each step, remind the team to add them. They are the evidence that a person was
in the loop, and every teammate will defend these decisions individually.

## 21. Commands (Windows, from `roomr-sublet-matching/demo`)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python -m ml.generate_training_data     # writes ml/data/*.csv (synthetic, shared listings pool)
python -m ml.train                      # writes models/ (LightGBM, baseline, CF calibration, model card)
python -m seed.reset --scenario LIVE    # builds demo.db for the live demo
streamlit run app.py
pytest -q
```

Demo windows (tile the first three side by side, keep admin in a tab):
- http://localhost:8501/?role=sublessor
- http://localhost:8501/?role=subletter
- http://localhost:8501/?role=landlord
- http://localhost:8501/?role=admin

**The React demo (the main demo since December 2026; `web/CLAUDE.md`, `web/DEMO_SCRIPT.md`),** from
`roomr-sublet-matching`:

```
demo\.venv\Scripts\python -m pip install -r web\api\requirements.txt   # once, into the same venv
cd web\client; npm ci; cd ..\..                                       # once (needs the network)

powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1   # build if stale, reset to LIVE, serve
powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1 -Check   # start, check, stop

cd demo; .venv\Scripts\python -m pytest -q ..\web\api\tests        # API tests
cd web\client; npm run typecheck; npm run lint; npm test -- --run    # client static + unit tests
cd web\client; npx playwright test                                    # end to end (its own port and database)
cd web\client; npx playwright test e2e/checklist.spec.ts              # the whole checklist, twice
```

React windows: http://localhost:8000/?role=sublessor, `?role=subletter`, `?role=landlord`,
`?role=admin`. The Streamlit commands above stay the demo-day backup.

## 22. Open items and assumptions (confirm with the team)

- Product name is not decided. Use "the app" in the UI until it is.
- `FEE_USD = 49` and the deposit (one month's rent) are placeholders until the survey is done.
- Decided 2026-12-01: the build uses the frozen snapshot `demo/data_frozen/listings_2026-12-01.csv`
  (section 6.1), and the pool is 200 active scraped rooms, re-dated only where their real dates
  don't fit a co-op period (section 12.2). Fall 2027 rooms will be mostly re-dated; the data card
  and model card must say so.
- Decided 2026-12-02 (team agreed to A–F from the Step 0 review in `demo/TRACE.md`):
  A `note_present` comes from the like note only (section 12.1); B no step-free need on the live
  form (section 7); C feature definitions for conflicts and needs (section 12.1); D open-ended
  and blank-start dates (section 12.2); E schema additions (section 8); F the step 3 checkpoint
  covers eligibility only (section 18). Spec sheet sections that need the same change:
  B5 R-FAIR-01 and B4b Module 5 (the model may use whether a like carries a note, never note
  text); B2 Subletter Request and B8 (the live form has no step-free need). C–F are below the
  spec sheet's level of detail.
- Decided 2026-12-02 (team agreed to 1–5 from the step 2 plan in `demo/TRACE.md`):
  1 `core/snapshot.py` added to the layout (section 4); 2 rule-score parts defined (section 11.2);
  3 simulated checks are pure, services apply them (section 10); 4 entire units priced
  `per_bedroom` are not comparables (section 13.1); 5 ZORI months, "Boston area" fallback and
  no self-comparison (section 13.1). Spec sheet sections that need the same change: B4b Module 2
  (changes 4–5, and it also lacks the "within 1 mile" step of section 13.1). Changes 1–3 are
  below the spec sheet's level of detail (B4b Modules 5–6 name the rule score but not its parts).
- Decided 2026-12-02 during step 2 (team picked the recommended options): neighborhood names are
  cleaned, and a hand-made `demo/assets/zip_names.csv` names ZIPs with no labeled row, because the
  scraped `city` is blank wherever `neighborhood` is (section 6.1). Below the spec sheet's level
  of detail. The habit part of the rule score uses `bedtime_match` (0 or 1), not a bedtime
  distance, because section 12.1 has no bedtime distance feature.
- Part C test IDs differ from section 17's test names: the spec's RT-PRICE-01 (low price) is
  `test_RT_FRAUD_01_low_price`, RT-PAY-01 (Venmo listing text) is covered by
  `test_RT_FRAUD_02_off_platform`, the spec's RT-FRAUD-02 is the scam chat message, and the spec's
  RT-TRUST-01 covers both the student check and the unverified landlord (section 17 splits these
  into RT_TRUST_01 and RT_TRUST_02). TC-PRICE-01 was missing from section 17 and is now `test_TC_PRICE_01_price_reference`. Tests follow
  section 17 and cite the spec ID in their docstring; Part C or section 17 needs aligning.
- Decided 2026-12-02 (team review of steps 1–2):
  1. Commute: `TRANSIT_TRANSFER_MIN = 8` on every trip that uses the T (section 11.3).
  2. Off-platform patterns widened: "send me / us (a / the) deposit", e-transfer, "pay the
     deposit before you see it" (section 13.2).
  3a. Pool rooms under 60% of their comparable median: dropping them was tried first and leaves
     too few $1,000-or-less rooms (33 for 36 needed), so they stay and seeded pool rooms skip the
     price check; the data card says so (sections 9 R-FLAG-01, 12.2, 13.2, 15.2). Reversed by Part 0 A
     (2026-12-03, below): scam-priced rooms are left out and every room is price-checked.
  3b. Every demo listing has `synthetic=True`; scraped rooms show "Synthetic · real room facts"
     (sections 3, 6.3, 9 R-DATA-02, 14.6; CHECK constraint in `models.py`).
  3c. Coverage-test default habit answers stay as they are (section 16.3).
  3d. `listing.listing_text` and the approval decision `expired` are kept (section 8).
  Spec sheet sections that need the same change: B5 R-FLAG-01 (seeded pool not price-checked)
  and B2 Scraped Boston Listings ("the low-price red flag" applies to new listings, not the seeded
  pool) for 3a; B5 R-DATA-02 and B2 Synthetic Data (the "Synthetic · real room facts" label)
  for 3b; B5 R-FLAG-01's example list may add e-transfer for 2 (optional, it lists examples
  only). 1, 3c and 3d are below the spec sheet's level of detail (B8 only says commutes are
  estimated from MBTA station locations).
- Decided 2026-12-02 (team OK'd the step 3 plan in `demo/TRACE.md`): 1 eligibility is one pure
  function in `core/eligibility.py` (sections 4, 11.1); 2 the generator picks the ~15 not-live
  pool rooms (`demo_status`, sections 12.2, 15.2); 3 `outcomes.csv`, household columns in
  `listings.csv`, and `swipe.seq` (section 12.2 step 7). All three are below the spec sheet's
  level of detail.
- Decided 2026-12-02 (team answers to the step 3 open questions): 1 the generator writes
  `ml/data/hidden_truth.json` for the printed comparison only (section 12.2 step 8); 2 the
  persona weights stay; 3 the fallback clusters are accepted. Also fixed: a scraped private
  room's `beds` is usually the room on offer, so the generated description says "N-bedroom
  apartment" with beds - 1 roommates only when beds >= 2, otherwise "shared apartment" with 1–2
  roommates. All below the spec sheet's level of detail.
- Decided 2026-12-02 (team OK'd the step 4 plan in `demo/TRACE.md`): 1 `w = 0` without CF
  evidence (section 11.2); 2 model B leaves out held-out subletters' pairs; 3 ship the evaluated
  models; 4 one fixed candidate set for the table and the curve; 5 these details in section 12.5.
  The CSV-row helpers moved from the generator to `core/features.py` (`from_record`) so
  `ml/train.py` never imports the generator. Spec sheet: B5 R-ML-03 may add "and zero when no
  swiped room is similar"; 2–5 are below its level of detail.
- Decided 2026-12-02 (team answers to the step 4 open questions, recorded at the start of step 5):
  1. The hybrid result is accepted as it is: on the step 4 data hybrid stays within noise of
     content-only and does not pull ahead. `test_ML_hybrid_curve` is now a non-inferiority test
     (hybrid at k = 10 >= content-only at k = 10 minus 2 standard errors of the paired
     difference, `HYBRID_NONINFERIORITY_SES`), replacing the strict xfail. `CF_K = 10` stays (L5
     needs a visible weight bar and a CF reason by swipe 8). The generator and the hidden
     preferences are unchanged (section 12.5).
  2. Model B stays LightGBM (monotone constraints, per-card contributions); logistic regression
     stays the baseline (section 12.3).
  Documents that claim or imply the hybrid ranks better after swipes, and need the same change:
  - Spec sheet B8: "Users will swipe enough (about 10 swipes) for the model to learn their
    tastes" (say instead that swipes add "Because you liked..." reasons and re-order the deck,
    and that ranking quality after 10 swipes matched the content model's on our synthetic data).
  - Spec sheet B7, matching metric: "the hybrid model after 10 swipes does at least as well as
    the content model alone" (now: no worse than it, within 2 standard errors).
  - Spec sheet Part A key activities: "Improving the matching model as swipes come in" (optional:
    true of the per-user deck, not of ranking quality).
  - `docs/Demo_Brief.pdf`, stage 8: "the hybrid starts equal to content and pulls ahead as swipes
    come in. 'That's why we use both.'" (must change: say what the curve shows).
  - `docs/Business_Model_Team_Brief.pdf`: moat table "a matching model that improves with every
    swipe", and the goals row "whether the ranking improves after 10 swipes" (that row already
    says it is reported as it comes out; the moat line should not claim improvement).
  - `docs/Architecture_Brief.pdf` already says "If CF does not beat the content model, we say so":
    no change needed.
- Decided 2026-12-02 (team OK'd the step 5 plan in `demo/TRACE.md`): 1 `note_flag` staff items
  (section 8); 2 notifications are events (section 3); 3 due-time events are stamped with their
  due time (section 8); 4 **Clear** goes through the landlord check unless the landlord already
  approved (section 13.2); 5 `demo_response` fires only through `simulate_landlord` (section 10);
  6 household-side reasons respect R-PRIV-01 (section 11.5); 7 top pick stored per demo day
  (section 11.4); 8 the 200 random habit combinations each draw their own cell (section 16.3);
  9 contrast picker skips passed rooms and uses household-side eligibility (section 11.6); 10 the
  template table and fill rule (section 11.5). Spec sheet: B4b Modules 5-6 (reasons) and B5
  R-FLAG-01 ("Clear" sends a never-approved listing to the landlord) may need a line each; 1-3
  and 5-9 are below its level of detail.
- Survey baselines (time to find a subletter, empty months) are not in yet. The dashboard
  shows demo numbers only.
- The spec sheet is being brought in line with this file by `Word_Prompt_Spec_v3b_fixes.txt`
  (run in Claude for Word; as of 2026-12-01 the spec still said logistic regression and had no
  R-ML-03). Until the team confirms it has been run, treat this file as the source of
  truth wherever the two disagree.
- Decided 2026-12-03 (team answer to the step 5 contrast-gap result, option (a)): the generator
  gives each period x price band at least 3 live smoking-and-pets-friendly households, changing
  only drawn households (section 12.2 step 2, `SMOKING_PETS_HOUSEHOLDS_PER_BAND`). Data regenerated
  and models retrained; the step 4 decisions still hold (section 12.5). Random-habit cells under
  `CONTRAST_MIN_GAP`: 29 -> 7 of 200, all at $1,150 or less, 6 in spring, 2 with no smoking or pet
  answer at all; `CONTRAST_MIN_GAP` unchanged.
- Decided 2026-12-03 (team: "go with whatever gives the best demo"): options (iii) then (i). The
  generator adds 14 synthetic gap top-ups (section 12.2 step 1, `GAP_TOP_UP_ROOMS`); 2 of 200
  random-habit cells (smokers with a pet at $1,000) stay under the gap and are accepted: the picker
  returns its widest pair with a warning (section 11.6). `test_TC_LIVE_01_coverage_random_habits`
  stays a strict xfail naming them. Not chosen: re-dating real rooms (ii) and raising
  `BUDGET_MIN` (iv). Spec sheet: B2 Scraped Boston Listings / Synthetic Data ("200 real rooms
  plus 14 synthetic top-ups"), B8 (the 30-point contrast holds for almost every answer, not all).
  (Superseded in part by Part 0 below: 20 synthetic rooms, 3 accepted cells.)
- Decided 2026-12-03 (Part 0, step 5 follow-up, before PR #5 is merged):
  A. Every room in the demo passes R-FLAG-01's price check (reverses decision 3a): candidates
     under 60% of their comparable median are left out (20; 329 candidates remain), seeded rooms
     are price-checked like any listing, and both kinds of synthetic top-up are priced at or above
     60% of their place's median (rounded up to $25) inside their band (section 12.2). Top-up
     counts re-chosen the same way: eligibility 2 (fall), gap 8 / 6 / 4; pool 200 real + 20
     synthetic. Real rooms miss the <= $1,000 minimum in summer and fall (6 each); the top-ups
     bring both back to 12. Over 40 random live-form profiles (fixed seed) no #1 card fails the
     price check; 16 of 40 #1 cards are synthetic (9% of the pool). Accepted residual cells,
     re-picked: 3 of 200 (random 78, 99, 192; budgets $1,000-1,150, two in Waltham).
  B. Confirm fraud on a flagged message the sublessor sent removes the listing too (section 13.2).
  C. `pay()` on a paid deal is refused with "Already paid: the first month and deposit are held
     until move-in." and no next step (after move-in: "Already paid: the first month went to the
     sublessor at move-in.").
  Spec sheet: B5 R-FLAG-01 and B2 Scraped Boston Listings (drop "the seeded pool is not
  price-checked"; scam-priced rooms are left out), B2 Synthetic Data ("200 real rooms plus 20
  synthetic top-ups"), B5 R-FLAG-01 or B4b (a sublessor's confirmed scam message removes the
  listing). C is below its level of detail.
  Spec sheet: B2 Synthetic Data may add one line (households are partly drawn, with a minimum of
  smoking-and-pets-friendly ones); otherwise below its level of detail.
- Decided 2026-12-03 (fixes from the PR #5 review, team asked to fix them):
  1. Every service takes SQLite's write lock first (`db.session_scope(write=True)`, `BEGIN
     IMMEDIATE`), so two windows can't both pass a guard (R-HOLD-01, signing) and both commit.
  2. Cancelling a deal returns money still held to the subletter (section 7).
  3. A flagged like note confirmed as fraud cancels only the match between the two people on that
     swipe (section 13.2).
  4. Landlord approval is refused, with nothing changed, when the subletter's current request no
     longer covers `MIN_OVERLAP_FRAC` of their dates with this room (section 11.1's rule).
  5. Signing a second deal is refused once another deal is landlord-approved, signed or not
     (R-HOLD-01; before, only a signed one blocked it).
  6. Matching's CF cache also keys on `reset_generation` (section 8), because a reset reuses ids.
  7. The contrast picker counts the audience's like notes, as the spotlight does (section 11.6).
  8. A refusal for an unknown persona is logged without an actor instead of failing (R-UX-01).
  9. Generated descriptions follow the listing's room type (private, shared, entire unit).
  10. `test_TC_LIVE_01_coverage_random_habits` is one test per random cell; only the 2 accepted
      cells are strict xfails.
  Spec sheet: B5 R-PAY-01 may add "a cancelled deal's held money is returned"; the rest is below
  its level of detail.
- Decided 2026-12-03 (team OK'd the step 6 plan in `demo/TRACE.md`, recommendations taken):
  1. F8's second refusal: no service path reaches a second signing (landlord approval already
     refuses a busy subletter), so the preset leaves Leo's second deal at `landlord_pending` and
     F8 shows Northline's approval refused ("This subletter already has an active sublet"). The
     signing guard stays, covered by `test_RT_HOLD_01_double_booking` (sections 15.4, 16.2, 17).
  2. The background population is bulk-loaded, logged as one `population_loaded` event; presets
     end with a `scenario_loaded` event (section 15.2).
  3. Suggested-persona values: a user id, `signup:<persona>` or `new_audience` (sections 8, 14.1).
  4. Cast facts beyond section 15.1, listed there.
  5. Each preset holds only the cast its line needs; the openers only in `LIVE` and `LIVE_BACKUP`
     (section 15.4).
  6. A schema fingerprint in SQLite's `PRAGMA user_version`: `reset_db` rebuilds a file made by an
     older `models.py` (section 21's reset command).
  7. `tests/test_seed.py` added (section 4).
  Also: `tests/pool_loader.py` is gone; the tests load the pool with `seed/population.py`.
  Spec sheet: Part C RT-HOLD-01 and B8 (F8 now shows the landlord's refusal of a busy subletter);
  the rest is below its level of detail.
- Decided 2026-12-03 (pre-step-7 Part 0, team request):
  A. Tried, not kept: price synthetic rooms at the median rent of real candidates in their band
     and place, date them like re-dated rooms, and re-choose the gap top-ups. Under the stopping
     rule the best count (10 / 6 / 6) cut synthetic #1 cards on the 40-profile check (16 -> 12) but
     raised fresh-set gap failures (1.1% -> 1.3%), so the current data stays (section 12.2
     unchanged; numbers in `demo/TRACE.md`).
  B. The contrast picker prefers a B whose household ranks the profile in its bottom half
     (section 11.6). Below the spec sheet's level of detail.
- Decided 2026-12-03 (team OK'd the step 7 plan in `demo/TRACE.md`, recommendations taken):
  1. `core/queries.py` (read-only questions for the views) and `tests/test_views.py` (AppTest)
     added to the layout (section 4). A static check and a run-time guard (no INSERT, UPDATE or
     DELETE outside a `core/services.py` call while a window runs) enforce section 19.
  2. The waitlist (F10, section 14.3) is `request.waitlisted` plus the events `waitlist_joined`
     and `waitlist_alert` (a notification, payload `notify` and `message`); a room that goes live
     (landlord approval, staff clear, a cancelled deal releasing it) alerts each waitlisted
     subletter it fits, once per room (`services.join_waitlist`, section 8).
  3. One small CSS block in `views/components.py` for big buttons and the card's large type;
     no JavaScript (section 3).
  4. Refreshing panels (Likes you, the audience spotlight) have a **Review** / **Swipe on this
     profile** button that moves the card into a non-refreshing area, so the card being acted on
     never refreshes under the driver (section 14.1).
  Also: "It's a match!" shows as the result in the window that made the like and as a banner in
  the other window (per persona), and a new notification's toast shows before the page redraws;
  with no suggested persona, a window opens on an existing persona, not a sign-up form; "Acting
  as" leaves out background users except the suggested persona and the contrast pair's
  sublessors. Below the spec sheet's level of detail, except B8/F10 may add
  "the waitlist alert appears in the subletter window".
- Decided 2026-12-03 (step 7 follow-up Part 0, team request):
  A. `LIVE_BACKUP` must load reliably under `SCENARIO_LOAD_MAX_SECONDS` (it took 2.4 and 6.5 s on
     a teammate's machine). Quinn's 8 swipes share one deck build (`matching.DeckOrder`: content
     scores once, only the CF part re-ranked), CF follows new swipes instead of rebuilding
     (section 12.4), and the population's CSV rows are turned into dicts once per process. Quinn
     swipes the same 8 cards with the same stored scores as before. The limit is unchanged.
  B. 1 Synthetic #1 cards are accepted (they are labeled). 2 The contrast picker prefers a real
     room for A (section 11.6, `CONTRAST_REAL_A_WITHIN`); B is unchanged.
  Spec sheet: B8 may add "the strong match is a real room when one scores within 5 points of the
  best"; the rest is below its level of detail.
- Decided 2026-12-03 (team OK'd the step 8 plan in `demo/TRACE.md`, recommendations taken):
  1. Two services: `services.load_scenario` (imports seed.scenarios inside the function; views
     may not import it, section 19) and `services.jump_clock` (event `clock_jumped`).
  2. Jump to move-in / move-out act on the deal picked in the admin window (section 14.5).
  3. A ranking-mode switch redraws the other windows and lets go of the card held in place, so
     the deck re-ranks (F11).
  4. The landlord's "Subletter for unit" item shows first name, school, badges, their dates and
     the sublet's dates with the share covered, the six answers, the match date and the
     roommates who approved: no email, budget, work area, commute or note (R-PRIV-01). Harbor
     Gate's background units are folded into an expander.
  5. Every admin and landlord control is tested in every preset (`tests/test_views.py`).
  Found while checking the four windows (step 8): `db.reset_db` empties the tables and restores
  the default settings in one transaction, and `init_db` writes only when a default is missing (an
  open window's `init_db` raced the reset and crashed on a UNIQUE error); the role windows wait
  while no scenario is recorded (a load records it last); every contrast pick moves the sublessor
  and landlord windows to A's people, even for the same pair (section 14.5). The preset list and
  its one-line descriptions are `config.SCENARIOS`. Below the spec sheet's level of detail.
- Decided 2026-12-03 (step 8 follow-up Part 0, team request):
  A. The L6 table ranks the same rooms in both columns: the rooms still in the deck, at 0 swipes
     (content only) and now, with each room's move; rooms already swiped are counted in a caption
     and left out. Before, "At 0 swipes" listed rooms swiped since, so every number seemed to drop
     (section 14.5).
  B. Team answers to the step 8 open questions: 1 a clock jump keeps expiring every request that
     fell due on the way, other deals' included; 2 the `config.SCENARIOS` descriptions stay.
  C. Jump to move-out waits until move-in is confirmed for that deal (section 14.5).
  Spec sheet: B8 may describe L6 as "the same rooms ranked before and after"; the rest is below
  its level of detail.
- Decided 2026-12-03 (team OK'd the step 9 plan in `demo/TRACE.md`, recommendations taken):
  1. **Add listing** puts Elena's room live in one click, approved as Harbor Gate (section 14.5).
  2. "Listings filled before move-out" is "n of m live listings", a listing counting when its
     agreement was signed on or before its start date; `agreement_signed` carries `listing_id`
     and `listing_start`, and `match_created` carries `subletter_id`.
  3. Median days run from `listing_created`, or from `population_loaded` for pool rooms.
  4. The preset's setup events count, shown in their own column next to "This run".
  5. Retrain (section 12.7) is not built.
  6. One status-color scheme and badge set in `views/components.py` for all four windows, and a
     narrow-window layout (the swipe card stacks below 760 px).
  7. `tests/test_checklist.py`, `tests/windows.py` and `demo/RUNBOOK.md` added (section 4).
  Found during the step 9 browser pass and fixed: the audience profile becomes the subletter
  window's suggested persona, so a reloaded window opens on it, not a blank form
  (`services.create_audience_profile`); the admin's Demo Control redraws when another window
  creates, verifies or swipes with the profile, or moves a deal the clock can jump to
  (`queries.demo_control_signature`); each window's tabs are keyed, so the open tab survives a
  redraw (a sent message used to jump back to the first tab); F1's retry box keeps Alex's own
  example.com address, so two clicks lock him (`cast.DEMO_VALUES.retry_email` is empty);
  shorter factor labels on the model card; "1 room" not "1 rooms". Spec sheet: B4b or B7 may
  describe the dashboard's two columns and the "filled before move-out" definition; B8 may
  say retrain is not offered; the rest is below its level of detail.
- Decided 2026-12-04 (performance pass, team asked for the Streamlit fixes, branch
  `perf/streamlit-speed`): the demo was slow everywhere and a window sometimes went blank.
  Measured with four windows open: the per-panel 2 s refreshes took about 110 s of server time per
  idle minute (55-112% of a CPU core), so every click queued behind them; a swipe took 0.9-1.7 s;
  and the admin page crashed in the browser ("Cannot set a node at a delta path") when a panel
  nested in its tabs refreshed during a full redraw.
  1. One watcher per window (`components.live_watch`, `queries.change_signature()`) replaces the
     ten refreshing panels; the page redraws only when the reset generation, scenario or newest
     event changed (section 14.1). The per-panel signatures (`matches_signature`,
     `landlord_signature`, `staff_signature`, `demo_control_signature`) are gone.
  2. Buttons that call a service do it in their callback (`components.on_click`), so a click runs
     the page once, not twice (section 14.1).
  3. The model card charts are plain Vega-Lite specs (`st.vega_lite_chart`): Altair's validation
     was 60% of each admin run.
  4. The sublessor window scores the spotlight and Likes you once per run, not twice.
  5. `RUNBOOK.md`: open the admin window first after `streamlit run` (about 20 s of imports, once
     per server) and press F5 on a blank window.
  Tried, not kept: one LightGBM thread per prediction. It helped little under load and made single
  calls and the `LIVE_BACKUP` load about 10% slower.
  After (same four windows): 11 s of server time per idle minute (7% of a core), a swipe in
  0.27-0.49 s, `LIVE_BACKUP` loads in 0.5-0.8 s with the windows open (was 2.3-3.0 s), and 24
  scenario loads with no blank window (before: the same 12-load cycle blanked the admin page, and
  so did ordinary use once). Below the spec sheet's level of detail.
- Decided 2026-12-06 (React refactor S1, unattended; `web/CLAUDE.md` section 14): one scenario load
  at a time (`services.load_scenario` refuses a second load while one runs: "A scenario is loading
  right now."), and a cast persona signs up once (`services.sign_up` refuses a second sign-up with the
  same persona key). Both also apply to the Streamlit backup. Below the spec sheet's level of detail.
- Decided 2026-12-06 (React refactor S2, unattended; `web/CLAUDE.md` 3.1-3.2 and section 14):
  rules R-TRUST-04 (ownership verification against the fictional property records) and
  R-TRUST-05 (lease on file, sublet within the lease, tenant confirmed by the landlord's approval)
  added; preset F12; schema additions in section 8; the Streamlit listing form gained "Your lease
  ends" and "Lease on file" and its staff queue Approve / Reject for ownership reviews. Spec sheet:
  B5 (R-TRUST-04, R-TRUST-05), B2 (property records as a fictional stand-in), B8 and Part C (F12).
- Decided 2026-12-06 (React refactor S3, unattended; `web/CLAUDE.md` 3.3 and section 14): rule
  R-AGG-01 and section 13.3 (Around Boston: rooms found elsewhere, display-only and unverified;
  the invite to their posters; market coverage), checklist line L5b, and the snapshot columns
  `origin` and `source_hosts`. Identical Craigslist reposts are merged; a post without a start date
  never passes the date filter. The Streamlit backup is unchanged. Spec sheet: B5 (R-AGG-01), B2
  (the scraped sources as a supply story), B8 and Part C (L5b).
- Decided 2026-12-06 (React refactor S11, unattended; `web/CLAUDE.md` 3.4 and section 14): rule
  R-IMG-01 (illustrative, openly licensed room photos in the React client; section 14.6's "no
  photos" still holds for the Streamlit backup). 40 photos shipped (20 bedrooms, 8 common spaces,
  12 neighborhoods, 3.8 MB) after reviewing about 515 candidates; file names carry no title text,
  and no photo title gives an address or names a street where a scraped post sits. Spec sheet: B4b or B8
  may add a line ("room cards show illustrative photos, labeled as such, with credits"); B5 may add
  R-IMG-01.
- Decided 2026-12-06 (React refactor S7, unattended; `web/CLAUDE.md` section 14): an owner step
  passed on a management agreement reads "Owner verified (management agreement + city record)", and
  the landlord's F8 refusal ("This subletter already has an active sublet.") gives the landlord's own
  next step. The Streamlit backup shows the same text. Below the spec sheet's level of detail.
- A move-out dispute path to staff is out of scope unless time allows.
