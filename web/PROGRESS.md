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
| S5 | 1 | Subletter window | DONE | web/s5-subletter | #18 | 3 | Client only, no API change. Shared for S6: features/deals/DealCard (subletter actions; add the sublessor's), features/chat/Chat, features/swipe (RoomCard, SwipeButtons, UpNext, LearningBar, MatchOverlay, threshold), holdBack("match_created") around a like that may match, PersonaCard compact. Deferred to S9: overlay focus trap, coral hover shade, slim Up next strip below 760 px |
| S6 | 1 | Sublessor window | DONE | web/s6-sublessor | #19 | 4 | Shared now: features/people/SubletterCard, DragCard (inert while leaving; decks overlay in a grid cell, no popLayout), UpNext stacked for people, Matches/MatchBanner/useMatchNews (fresh-read seeding), DealCard with both sides' actions. core/queries: a room in a deal shows its deal's next step. Deferred: listing/match URL params across loads, top bar height at 640 px |
| S7 | 1 | Landlord window | DONE | web/s7-landlord | #20 | 2 | Client: windows/Landlord (AccountPanel, OwnershipForm with Fill demo values -> sample File, Queue, Units); api.postForm for multipart. Core text: owner step names a management agreement (config.TRUST_OWNER_AGREEMENT_LABEL); landlord F8 next step (services.SUBLETTER_BUSY_LANDLORD). F3 e2e uses POST /api/admin/clock/advance until S8 builds the clock. Deferred: landlord notification wording, expired-request line on units |
| S8 | 1 | Admin window | DONE | web/s8-admin | #21 | 2 | Client: windows/Admin (Demo Control with LiveControls, DemoClock, Switches + AddListing; StaffReview; Dashboard + MarketCoverageCard; ModelCard with recharts, charts.ts palette); useAction (toast or refusal, busy until refetch). API: AddListingOut start/end dates. Deferred: rent on ranking rows, toast clock format, duplicate toasts (S4 stack), chart text under Presenter zoom |
| S9 | 2 | Motion and polish | DONE | web/s9-polish | #22 | 3 | Client only. Shared: design/Announcer (useAnnounce), design/NewRow (NewRows), design/Wordmark, LiveProvider REFRESH_WAIT_MS, threshold arrivals + rankMoves over common rooms, UpNextStrip below 760 px, --focus ring, skip link, data-swipe-like for the overlay's focus return. Swipe round trip medians 115-301 ms. One unexplained timing-test timeout (page showed no scenario), passed 4 later runs |
| S10 | 1 | Full checklist, demo script, handoff | DONE | web/s10-checklist | #23 | 3 | checklist.spec.ts (every line twice, four windows), start-demo.ps1, DEMO_SCRIPT.md. A load drops tab/match/listing and toasts; no default persona mid-load. Known limit (core, not changed): a read racing a scenario load can 500 for a moment (matches_for, household rank); it heals on the next refetch |
