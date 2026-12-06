# React refactor progress

Read by `web/scripts/run-refactor.ps1`. Keep one row per line, each starting with `| S`.
Status: TODO, IN_PROGRESS, DONE, BLOCKED, SKIPPED. Spec: `web/CLAUDE.md` section 11.

| ID | Tier | Section | Status | Branch | PR | Rounds | Notes |
|---|---|---|---|---|---|---|---|
| S0 | 1 | Bootstrap | DONE | web/s0-bootstrap | #12 | 2 | |
| S1 | 1 | API layer and live sync | DONE | web/s1-api | #13 | 5 | |
| S2 | 1 | Trust chain backend | IN_PROGRESS | web/s2-trust | | | |
| S3 | 1 | Aggregation backend | TODO | | | | |
| S11 | 1 | Illustrative photos | TODO | | | | runs before S4 (table order) |
| S4 | 1 | Client foundation | TODO | | | | S1: build on src/api/live.ts + useLiveSync (one stream per browser); read private fields for the acting persona only |
| S5 | 1 | Subletter window | TODO | | | | S1: POST /api/top-pick when a deck says top_pick_is_new (S6 too) |
| S6 | 1 | Sublessor window | TODO | | | | |
| S7 | 1 | Landlord window | TODO | | | | |
| S8 | 1 | Admin window | TODO | | | | |
| S9 | 2 | Motion and polish | TODO | | | | |
| S10 | 1 | Full checklist, demo script, handoff | TODO | | | | |
