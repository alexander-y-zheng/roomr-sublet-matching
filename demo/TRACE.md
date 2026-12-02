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
