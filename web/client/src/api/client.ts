import type { components } from "./types.gen";

export type Schemas = components["schemas"];
export type Health = Schemas["HealthOut"];
export type TopBar = Schemas["TopBarOut"];
/** What every POST answers (web/CLAUDE.md section 4.1): `ok: false` is a business refusal with
 * HTTP 200; show `message` and `next_step` (R-UX-01). */
export type ApiResult = Schemas["ResultOut"];
export type Personas = Schemas["PersonasOut"];
export type PersonaOption = Schemas["PersonaOptionOut"];
export type User = Schemas["UserOut"];
export type Note = Schemas["NoteOut"];
export type FormOptions = Schemas["FormOptionsOut"];
export type PhotoCredits = Schemas["PhotoCreditsOut"];
export type Photo = Schemas["PhotoOut"];
export type TrustChain = Schemas["TrustChainOut"];
export type TrustStep = Schemas["TrustStepOut"];
export type TimelineStep = Schemas["StepOut"];
export type ContrastPeople = Schemas["ContrastPeopleOut"];
export type DemoValues = Schemas["DemoValuesOut"];
export type ListingCard = Schemas["ListingCardOut"];
export type ListingDeck = Schemas["ListingDeckOut"];
export type Reason = Schemas["ReasonOut"];
export type SubletterRequest = Schemas["RequestOut"];
export type Match = Schemas["MatchOut"];
export type Listing = Schemas["ListingOut"];
export type Message = Schemas["MessageOut"];
export type AroundBoston = Schemas["AroundBostonOut"];
export type ExternalMatch = Schemas["ExternalMatchOut"];
export type SignUpBody = Schemas["SignUpIn"];
export type AudienceBody = Schemas["AudienceIn"];
export type RequestBody = Schemas["RequestIn"];
export type ListingSwipeBody = Schemas["ListingSwipeIn"];
export type SubletterCard = Schemas["SubletterCardOut"];
export type SubletterDeck = Schemas["SubletterDeckOut"];
export type Spotlight = Schemas["SpotlightOut"];
export type LandlordOption = Schemas["LandlordOptionOut"];
export type ListingBody = Schemas["ListingIn"];
export type SubletterSwipeBody = Schemas["SubletterSwipeIn"];
export type LandlordAccount = Schemas["LandlordAccountOut"];
export type OwnershipDocument = Schemas["OwnershipDocumentOut"];
export type QueueItem = Schemas["QueueItemOut"];
export type Unit = Schemas["UnitOut"];
export type AudienceStatus = Schemas["AudienceStatusOut"];
export type ContrastSummary = Schemas["ContrastSummaryOut"];
export type Ranking = Schemas["RankingOut"];
export type RankRow = Schemas["RankRowOut"];
export type DealOption = Schemas["DealOptionOut"];
export type Switches = Schemas["SwitchesOut"];
export type AddListing = Schemas["AddListingOut"];
export type StaffItem = Schemas["StaffItemOut"];
export type Dashboard = Schemas["DashboardOut"];
export type DashboardRow = Schemas["DashboardRowOut"];
export type MarketCoverage = Schemas["MarketCoverageOut"];
export type ModelCard = Schemas["ModelCardOut"];
export type DataNotes = Schemas["DataNotesOut"];
export type WindowRole = "subletter" | "sublessor" | "landlord" | "admin";

/** A request the server couldn't answer (network down, or a non-2xx status). A 4xx or 500 from
 * the API carries the server's own `message` and `next_step` when it sent them. `loading` marks
 * the server's 503 while a scenario load rebuilds the database: not a failure, the read is retried
 * (`retryRead`). */
export class ApiError extends Error {
  readonly status: number | null;
  readonly nextStep: string;
  readonly loading: boolean;

  constructor(message: string, status: number | null, nextStep = "", loading = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.nextStep = nextStep;
    this.loading = loading;
  }
}

/** How often, and how quickly, a read held back by a scenario load is retried: every 250 ms for up
 * to 15 s (a load takes 1-3 s). Any other failed read is retried once, as before. */
export const LOAD_RETRY_MS = 250;
export const LOAD_RETRIES = 60;

export function isLoading(error: unknown): boolean {
  return error instanceof ApiError && error.loading;
}

/** The QueryClient's `retry`: a read the server held back during a load is retried until the load
 * ends, so the window shows its loading state, never an error card. */
export function retryRead(failureCount: number, error: unknown): boolean {
  return isLoading(error) ? failureCount < LOAD_RETRIES : failureCount < 1;
}

/** The QueryClient's `retryDelay`: quick for a load, TanStack Query's own backoff otherwise. */
export function retryReadDelay(failureCount: number, error: unknown): number {
  return isLoading(error) ? LOAD_RETRY_MS : Math.min(1000 * 2 ** failureCount, 30000);
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers: { Accept: "application/json", ...init.headers } });
  } catch {
    throw new ApiError("Can't reach the Roomr server.", null);
  }
  if (!response.ok) {
    let message = `The server answered ${response.status}.`;
    let nextStep = "";
    let loading = false;
    try {
      const body = (await response.json()) as { message?: unknown; next_step?: unknown; detail?: unknown };
      if (typeof body.message === "string") message = body.message;
      if (typeof body.next_step === "string") nextStep = body.next_step;
      const detail = body.detail as { loading?: unknown } | null | undefined;
      loading = response.status === 503 && typeof detail === "object" && detail !== null && detail.loading === true;
    } catch {
      // not JSON: keep the status line
    }
    throw new ApiError(message, response.status, nextStep, loading);
  }
  return (await response.json()) as T;
}

export function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  return send<T>(path, { ...init, method: "GET" });
}

/** POST a JSON body. Resolves with the result, refusals included; rejects only on a malformed
 * request, a missing id or a server error. */
export function postJson<T = ApiResult>(path: string, body: unknown = {}): Promise<T> {
  return send<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

/** POST a multipart form (an upload). Resolves with the result, refusals included. */
export function postForm<T = ApiResult>(path: string, body: FormData): Promise<T> {
  return send<T>(path, { method: "POST", body });
}

export const api = {
  health: () => getJson<Health>("/api/health"),
  personas: (window: WindowRole) => getJson<Personas>(`/api/personas/${window}`),
  /** The acting persona only: its own email and status (R-PRIV-01, S1 decision). */
  user: (id: number) => getJson<User>(`/api/users/${id}`),
  notifications: (id: number) => getJson<Note[]>(`/api/users/${id}/notifications`),
  formOptions: () => getJson<FormOptions>("/api/form-options"),
  contrastPeople: () => getJson<ContrastPeople | null>("/api/contrast-people"),
  photoCredits: () => getJson<PhotoCredits>("/api/photo-credits"),
  loadScenario: (name: string, actorId: number | null) =>
    postJson("/api/admin/scenario", actorId === null ? { name } : { name, actor_id: actorId }),
  demoValues: () => getJson<DemoValues>("/api/demo-values"),

  // Subletter window (web/CLAUDE.md 6.2). Each POST is one service call; refusals resolve.
  createAudience: (body: AudienceBody) => postJson("/api/audience", body),
  signUp: (body: SignUpBody) => postJson("/api/signup", body),
  verify: (userId: number, email: string | null) => postJson(`/api/users/${userId}/verify`, email === null ? {} : { email }),
  answers: (userId: number) => getJson<Record<string, string>>(`/api/subletters/${userId}/answers`),
  saveAnswers: (userId: number, answers: Record<string, string>) => postJson(`/api/subletters/${userId}/answers`, { answers }),
  /** The subletter's own request (budget and work area are private: only their own window reads it). */
  request: (userId: number) => getJson<SubletterRequest | null>(`/api/subletters/${userId}/request`),
  createRequest: (userId: number, body: RequestBody) => postJson(`/api/subletters/${userId}/request`, body),
  deck: (userId: number) => getJson<ListingDeck>(`/api/subletters/${userId}/deck`),
  swipe: (userId: number, body: ListingSwipeBody) => postJson(`/api/subletters/${userId}/swipes`, body),
  likesYou: (userId: number) => getJson<ListingCard[]>(`/api/subletters/${userId}/likes`),
  joinWaitlist: (userId: number) => postJson(`/api/subletters/${userId}/waitlist`),
  topPick: (kind: "subletter" | "listing", ownerId: number, targetId: number) =>
    postJson("/api/top-pick", { kind, owner_id: ownerId, target_id: targetId }),
  aroundBoston: (userId: number) => getJson<AroundBoston>(`/api/subletters/${userId}/around-boston`),
  invite: (userId: number, externalKey: string) =>
    postJson(`/api/subletters/${userId}/external-invites`, { external_key: externalKey }),

  // Sublessor window (web/CLAUDE.md 6.3). Each POST is one service call; refusals resolve.
  listingsOf: (userId: number) => getJson<Listing[]>(`/api/sublessors/${userId}/listings`),
  createListing: (userId: number, body: ListingBody) => postJson(`/api/sublessors/${userId}/listings`, body),
  landlords: () => getJson<LandlordOption[]>("/api/landlords"),
  /** The price reference for the listing form (R-PRICE-01: advice only); `text` is null without one. */
  priceSuggestion: (roomType: string, neighborhood: string, zip: string) =>
    getJson<{ text: string | null }>(
      `/api/price-suggestion?${new URLSearchParams({ room_type: roomType, neighborhood, zip }).toString()}`,
    ),
  resendListing: (listingId: number, sublessorId: number) => postJson(`/api/listings/${listingId}/resend`, { sublessor_id: sublessorId }),
  householdDeck: (listingId: number) => getJson<SubletterDeck>(`/api/listings/${listingId}/deck`),
  listingLikes: (listingId: number) => getJson<SubletterCard[]>(`/api/listings/${listingId}/likes`),
  spotlight: (listingId: number) => getJson<Spotlight | null>(`/api/listings/${listingId}/spotlight`),
  swipeSubletter: (listingId: number, body: SubletterSwipeBody) => postJson(`/api/listings/${listingId}/swipes`, body),
  roommateDecide: (approvalId: number, approve: boolean, reason: string | null = null) =>
    postJson(`/api/roommate-approvals/${approvalId}`, { approve, reason }),

  // Landlord window (web/CLAUDE.md 6.4). Each POST is one service call; refusals resolve.
  landlordAccount: (userId: number) => getJson<LandlordAccount>(`/api/landlords/${userId}/account`),
  /** **Submit for verification** (R-TRUST-04): kind, owner_name, parcel_id and the file, multipart. */
  submitOwnership: (userId: number, form: FormData) => postForm(`/api/landlords/${userId}/ownership`, form),
  landlordQueue: (userId: number) => getJson<QueueItem[]>(`/api/landlords/${userId}/queue`),
  landlordUnits: (userId: number) => getJson<Unit[]>(`/api/landlords/${userId}/units`),
  landlordDecide: (approvalId: number, kind: "listing" | "subletter", landlordUserId: number, approve: boolean, reason: string | null = null) =>
    postJson(`/api/landlord-approvals/${approvalId}/${kind}`, { landlord_user_id: landlordUserId, approve, reason }),

  // Admin window, Demo Control (web/CLAUDE.md 6.5). Every POST acts as the staff persona when the
  // window has one (`actor`), and is one service call; refusals resolve.
  audience: () => getJson<AudienceStatus | null>("/api/admin/audience"),
  contrast: () => getJson<ContrastSummary | null>("/api/admin/contrast"),
  pickContrast: (subletterId: number, actor: number | null) =>
    postJson("/api/admin/contrast-pair", { subletter_id: subletterId, actor_id: actor }),
  ranking: (userId: number) => getJson<Ranking>(`/api/admin/ranking?user_id=${userId}`),
  clockDeals: () => getJson<DealOption[]>("/api/admin/clock-deals"),
  advanceClock: (days: number, hours: number, actor: number | null) =>
    postJson("/api/admin/clock/advance", { days, hours, actor_id: actor }),
  jumpClock: (matchId: number, to: "move_in" | "move_out", actor: number | null) =>
    postJson("/api/admin/clock/jump", { match_id: matchId, to, actor_id: actor }),
  switches: () => getJson<Switches>("/api/admin/switches"),
  setModelMode: (mode: string, actor: number | null) => postJson("/api/admin/model-mode", { mode, actor_id: actor }),
  setForceFail: (on: boolean, actor: number | null) => postJson("/api/admin/force-fail", { on, actor_id: actor }),
  addListingStatus: () => getJson<AddListing>("/api/admin/add-listing"),
  addListing: (actor: number | null) => postJson("/api/admin/add-listing", { actor_id: actor }),
  staffQueue: () => getJson<StaffItem[]>("/api/admin/staff-queue"),
  staffDecide: (itemId: number, action: "clear" | "confirm-fraud" | "approve-ownership" | "reject-ownership", actor: number | null) =>
    postJson(`/api/staff-items/${itemId}/${action}`, { actor_id: actor }),
  dashboard: () => getJson<Dashboard>("/api/admin/dashboard"),
  marketCoverage: () => getJson<MarketCoverage>("/api/market/coverage"),
  modelCard: () => getJson<ModelCard>("/api/admin/model-card"),
  dataNotes: () => getJson<DataNotes>("/api/admin/data-notes"),

  // Matches and the deal steps both student windows share.
  listing: (id: number) => getJson<Listing>(`/api/listings/${id}`),
  matches: (userId: number) => getJson<Match[]>(`/api/users/${userId}/matches`),
  messages: (matchId: number, viewerId: number) => getJson<Message[]>(`/api/matches/${matchId}/messages?viewer_id=${viewerId}`),
  sendMessage: (matchId: number, senderId: number, text: string) =>
    postJson(`/api/matches/${matchId}/messages`, { sender_id: senderId, text }),
  dealStep: (matchId: number, step: "sign" | "pay" | "move-in" | "room-checked" | "withdraw" | "propose", userId: number) =>
    postJson(`/api/matches/${matchId}/${step}`, { user_id: userId }),
  outcome: (matchId: number, userId: number, workedOut: boolean) =>
    postJson(`/api/matches/${matchId}/outcome`, { user_id: userId, worked_out: workedOut }),
};

/** Query keys shared by the shell and the windows, so a refetch reaches every reader. */
export const keys = {
  health: ["health"] as const,
  personas: (window: WindowRole) => ["personas", window] as const,
  user: (id: number) => ["user", id] as const,
  notifications: (id: number) => ["notifications", id] as const,
  formOptions: ["form-options"] as const,
  contrastPeople: ["contrast-people"] as const,
  photoCredits: ["photo-credits"] as const,
  demoValues: ["demo-values"] as const,
  request: (id: number) => ["request", id] as const,
  deck: (id: number) => ["deck", id] as const,
  likesYou: (id: number) => ["likes-you", id] as const,
  aroundBoston: (id: number) => ["around-boston", id] as const,
  matches: (id: number) => ["matches", id] as const,
  listing: (id: number) => ["listing", id] as const,
  listingsOf: (userId: number) => ["listings-of", userId] as const,
  landlords: ["landlords"] as const,
  priceSuggestion: (roomType: string, neighborhood: string, zip: string) => ["price-suggestion", roomType, neighborhood, zip] as const,
  householdDeck: (listingId: number) => ["household-deck", listingId] as const,
  listingLikes: (listingId: number) => ["listing-likes", listingId] as const,
  spotlight: (listingId: number) => ["spotlight", listingId] as const,
  messages: (matchId: number, viewerId: number) => ["messages", matchId, viewerId] as const,
  landlordAccount: (userId: number) => ["landlord-account", userId] as const,
  landlordQueue: (userId: number) => ["landlord-queue", userId] as const,
  landlordUnits: (userId: number) => ["landlord-units", userId] as const,
  audience: ["admin", "audience"] as const,
  contrast: ["admin", "contrast"] as const,
  ranking: (userId: number) => ["admin", "ranking", userId] as const,
  clockDeals: ["admin", "clock-deals"] as const,
  switches: ["admin", "switches"] as const,
  addListing: ["admin", "add-listing"] as const,
  staffQueue: ["admin", "staff-queue"] as const,
  dashboard: ["admin", "dashboard"] as const,
  marketCoverage: ["market-coverage"] as const,
  modelCard: ["model-card"] as const,
  dataNotes: ["data-notes"] as const,
};
