# React refactor progress

Read by `web/scripts/run-refactor.ps1`. Keep one row per line, each starting with `| S`.
Status: TODO, IN_PROGRESS, DONE, BLOCKED, SKIPPED. Spec: `web/CLAUDE.md` section 11.

| ID | Tier | Section | Status | Branch | PR | Rounds | Notes |
|---|---|---|---|---|---|---|---|
| S0 | 1 | Bootstrap | DONE | web/s0-bootstrap | #12 | 2 | |
| S1 | 1 | API layer and live sync | DONE | web/s1-api | #13 | 5 | |
| S2 | 1 | Trust chain backend | DONE | web/s2-trust | #14 | 2 | |
| S3 | 1 | Aggregation backend | DONE | web/s3-aggregation | #15 | 1 | pool has 3 Craigslist repost pairs (same room twice in decks); pool not regenerated |
| S11 | 1 | Illustrative photos | DONE | web/s11-photos | #16 | 5 | 40 photos at the floor (20/8/12); no Brighton or Mission Hill neighborhood photo yet |
| S4 | 1 | Client foundation | DONE | web/s4-client | #17 | 5 | Shell for S5–S8: useSession (persona, userId, setPersona after a sign-up), Tabs (URL param), useToast, Refusal, TrustChain, PhotoGallery start=photo_start, .split layout; design sheet at ?page=design |
| S5 | 1 | Subletter window | IN_PROGRESS | web/s5-subletter | | | S11: PhotoGallery opens on card.photos[card.photo_start], and on the next photo when that is the photo the card just swiped opened on; S1: POST /api/top-pick when a deck says top_pick_is_new (S6 too); S3: Around Boston = GET /api/subletters/{id}/around-boston (deck end + F10 use its deck_end_text), invite = POST .../external-invites {external_key}; S4: match_created notifies both people, so hold back its toast in the window that shows the overlay (EventBrief has no actor); use .split for Up next |
| S6 | 1 | Sublessor window | TODO | | | | S2: listing form must send lease_end + lease_file_name (Fill demo values: lease_SAMPLE.svg); status card shows listing.trust |
| S7 | 1 | Landlord window | TODO | | | | S2: Verify ownership = multipart POST /api/landlords/{id}/ownership; Fill demo values fetches demo-values.samples (/samples/*.svg) in ownership.beacon_row order; queue items: tenant_confirmation, subletter_trust |
| S8 | 1 | Admin window | TODO | | | | S2: staff item decided_by=approve_reject -> POST approve-ownership / reject-ownership; S3: Market coverage card = GET /api/market/coverage (label on_roomr as scraped rooms now on Roomr), dashboard.market row |
| S9 | 2 | Motion and polish | TODO | | | | |
| S10 | 1 | Full checklist, demo script, handoff | TODO | | | | |
