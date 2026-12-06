import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S6 (web/CLAUDE.md sections 6.3 and 11): the sublessor window through real clicks. L8, L9 (the
// spotlight as A and as B), L10 in both orders (the audience liked A first; A first, then the
// subletter's Likes you), L11, F7, F8 (Jordan's refusal), F9, M1's sublessor steps, the status card
// following the landlord in another window (F2, F6), the household deck's buttons and keys, and chat
// both ways across two contexts within 2 s. Screenshots of every state go to test-results/screens/S6.
const SHOTS = "test-results/screens/S6";

type Result = { ok: boolean; message: string; next_step: string; data: Record<string, unknown> };

async function open(browser: Browser, role: "sublessor" | "subletter", width = 640): Promise<Page> {
  const context = await browser.newContext({ reducedMotion: "reduce", viewport: { width, height: 1000 } });
  const page = await context.newPage();
  const stream = page.waitForResponse((r) => r.url().endsWith("/api/stream"));
  await page.goto(`/?role=${role}`);
  await stream;
  return page;
}

async function json<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(path);
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as T;
}

async function post(request: APIRequestContext, path: string, data: unknown = {}): Promise<Result> {
  const response = await request.post(path, { data });
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as Result;
}

async function personaId(request: APIRequestContext, window: string): Promise<number> {
  const body = await json<{ default: string }>(request, `/api/personas/${window}`);
  const match = /^user:(\d+)$/.exec(body.default);
  if (!match) throw new Error(`no user persona for ${window}: ${body.default}`);
  return Number(match[1]);
}

type Spot = { rank: number; of: number; message: string; card: { match_pct: number; first_name: string } };
type ListingRow = { id: number; neighborhood: string; status: string; roommates: string[]; landlord_company: string };
type MatchRow = { id: number; status: string; listing_id: number; roommates: { id: number; name: string }[]; landlord: { id: number } | null };

const toasts = (page: Page) => page.getByRole("status", { name: "Notifications" });
const spotlight = (page: Page) => page.getByRole("region", { name: "Audience profile" });
const statusCard = (page: Page) => page.getByRole("article", { name: /^Your listing in / });
// The card on top; a swiped card fading out is `inert` (DragCard) until it leaves the DOM.
const deckCard = (page: Page) => page.getByTestId("swipe-card").and(page.locator(":not([inert])"));
const anyCard = (page: Page) => page.getByTestId("swipe-card");

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** The landlord's queue item for a listing or a match, approved (or rejected) as that landlord. */
async function landlordDecides(request: APIRequestContext, landlordUserId: number, find: { listing?: number; match?: number }, approve = true, reason?: string) {
  type Item = { approval_id: number; kind: string; listing: { id: number }; match_id: number | null };
  const queue = await json<Item[]>(request, `/api/landlords/${landlordUserId}/queue`);
  const item = queue.find((i) => (find.match !== undefined ? i.match_id === find.match : i.kind === "listing" && i.listing.id === find.listing));
  if (!item) throw new Error(`no queue item for ${JSON.stringify(find)}`);
  const kind = item.kind === "listing" ? "listing" : "subletter";
  const result = await post(request, `/api/landlord-approvals/${item.approval_id}/${kind}`, { landlord_user_id: landlordUserId, approve, reason: reason ?? null });
  expect(result.ok, result.message).toBe(true);
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("L8 L9 the spotlight: A shows a high match % and top rank with reasons; B a low one with watch-outs under better fits", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const pair = await json<{ a_listing_id: number; b_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const a = await json<Spot>(request, `/api/listings/${pair.a_listing_id}/spotlight`);
  const b = await json<Spot>(request, `/api/listings/${pair.b_listing_id}/spotlight`);
  expect(a.card.match_pct - b.card.match_pct).toBeGreaterThanOrEqual(30);
  const page = await open(browser, "sublessor");
  // L8: the window opens as A's sublessor (the contrast pick's suggestion) on A's room.
  const aUser = await json<{ name: string }>(request, `/api/users/${pair.a_sublessor_id}`);
  await expect(page.getByRole("heading", { name: aUser.name, exact: true })).toBeVisible();
  await expect(spotlight(page).getByText(a.message)).toBeVisible();
  const pct = spotlight(page).getByLabel(`${a.card.match_pct}% match`);
  await expect(pct).toBeVisible();
  expect(Number.parseFloat(await pct.getByText(/^\d+%$/).evaluate((el) => getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(64);
  expect(a.rank).toBeLessThanOrEqual(Math.ceil(a.of / 2));
  // In view at first look in a 640 x 1000 window, with no scrolling: the rank line and the match %.
  for (const box of [await spotlight(page).getByText(a.message).boundingBox(), await pct.boundingBox()]) {
    expect(box).not.toBeNull();
    expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual(1000);
  }
  expect(await spotlight(page).getByRole("list", { name: "Why it fits" }).getByRole("listitem").count()).toBeGreaterThanOrEqual(2);
  await expect(spotlight(page).getByText("Audience profile", { exact: true }).last()).toBeVisible();
  await expect(spotlight(page).getByRole("button", { name: "Swipe on this profile" })).toBeVisible();
  // The status card: its chain of trust and the Synthetic badge (R-DATA-02).
  await expect(statusCard(page).getByRole("button", { name: /Chain of trust/ })).toBeVisible();
  await expect(statusCard(page).getByText(/^Synthetic/)).toBeVisible();
  await noHorizontalScroll(page);
  await page.screenshot({ path: `${SHOTS}/l8-spotlight-a-640.png`, fullPage: true });

  // L9: View as weak match (B): a low % and a low rank, with watch-outs; B's deck tops it.
  await page.getByRole("button", { name: "View as weak match (B)" }).click();
  await expect(spotlight(page).getByText(b.message)).toBeVisible({ timeout: 2_000 });
  await expect(spotlight(page).getByLabel(`${b.card.match_pct}% match`)).toBeVisible();
  expect(b.rank).toBeGreaterThan(Math.floor(b.of / 2));
  expect(await spotlight(page).getByRole("list", { name: "Watch out" }).getByRole("listitem").count()).toBeGreaterThanOrEqual(1);
  const top = deckCard(page).getByLabel(/^\d{1,3}% match$/);
  await expect(top).toBeVisible();
  expect(Number.parseInt((await top.getAttribute("aria-label")) ?? "0", 10)).toBeGreaterThan(b.card.match_pct);
  await page.screenshot({ path: `${SHOTS}/l9-spotlight-b-640.png`, fullPage: true });
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.screenshot({ path: `${SHOTS}/l9-spotlight-b-1280.png`, fullPage: true });
  await page.context().close();
});

test("L10 the audience liked A first: A's like makes the match, the overlay here, the banner there; chat both ways within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const likers = await json<{ is_audience: boolean }[]>(request, `/api/listings/${pair.a_listing_id}/likes`);
  expect(likers.some((c) => c.is_audience)).toBe(true); // the audience liked A's room in its 8 swipes
  const room = await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`);
  const aName = (await json<{ name: string }>(request, `/api/users/${pair.a_sublessor_id}`)).name;
  const sublessor = await open(browser, "sublessor");
  const subletter = await open(browser, "subletter");
  await expect(subletter.getByRole("heading", { name: "Quinn" })).toBeVisible();
  await expect(subletter.getByRole("tab", { name: /Swipe/ })).toBeVisible();
  await spotlight(sublessor).getByRole("button", { name: "Swipe on this profile" }).click();
  const review = sublessor.getByRole("region", { name: "Reviewing Quinn" });
  await expect(review.getByRole("article", { name: "Subletter Quinn" })).toBeVisible();
  // R-PRIV-01: no email address, budget, work area or commute before a match.
  await expect(review.getByText(/@/)).toHaveCount(0);
  await expect(review.getByText(/budget|work area|commute/i)).toHaveCount(0);
  // One set of ♥ Like / ✕ Pass on screen: the deck waits while a profile is held.
  await expect(sublessor.getByRole("button", { name: "♥ Like" })).toHaveCount(1);
  await expect(sublessor.getByText("Reviewing Quinn above. Your deck continues after that.")).toBeVisible();
  await sublessor.screenshot({ path: `${SHOTS}/l10-review-640.png`, fullPage: true });
  const at = Date.now();
  await review.getByRole("button", { name: "♥ Like" }).click();
  const overlay = sublessor.getByRole("dialog", { name: "It's a match!" });
  await expect(overlay).toBeVisible();
  await expect(overlay.getByText(`You and Quinn both said yes to the room in ${room.neighborhood}. Chat is open.`)).toBeVisible();
  const banner = subletter.getByRole("status").filter({ hasText: `It's a match! ${aName} liked you back for the room in ${room.neighborhood}.` });
  await expect(banner).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await sublessor.screenshot({ path: `${SHOTS}/l10-overlay-640.png` });
  await overlay.getByRole("button", { name: "Open chat" }).click();
  await expect(sublessor.getByRole("tab", { name: /Matches/, selected: true })).toBeVisible();
  await banner.getByRole("button", { name: "Open chat" }).click();

  // Chat both ways, each side within 2 s, with no reload.
  await sublessor.getByRole("textbox", { name: "Message" }).fill("Hi Quinn! Want to see the room on a call?");
  await sublessor.getByRole("button", { name: "Send" }).click();
  let sent = Date.now();
  await expect(subletter.getByRole("list", { name: "Messages" }).getByText("Hi Quinn! Want to see the room on a call?")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - sent).toBeLessThanOrEqual(2_000);
  await subletter.getByRole("textbox", { name: "Message" }).fill("Yes please, tomorrow works.");
  await subletter.getByRole("button", { name: "Send" }).click();
  sent = Date.now();
  await expect(sublessor.getByRole("list", { name: "Messages" }).getByText("Yes please, tomorrow works.")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - sent).toBeLessThanOrEqual(2_000);
  await sublessor.screenshot({ path: `${SHOTS}/l10-chat-640.png`, fullPage: true });
  await sublessor.context().close();
  await subletter.context().close();
});

test("L10 A likes first, then the audience likes back from Likes you: the overlay there, the banner and toast here", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const demo = await json<{ audience: Record<string, unknown> }>(request, "/api/demo-values");
  const made = await post(request, "/api/audience", demo.audience);
  expect(made.ok, made.message).toBe(true);
  const quinn = Number(made.data.user_id);
  const picked = await post(request, "/api/admin/contrast-pair", { subletter_id: quinn });
  expect(picked.ok, picked.message).toBe(true);
  const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const room = await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`);
  const aName = (await json<{ name: string }>(request, `/api/users/${pair.a_sublessor_id}`)).name;
  const sublessor = await open(browser, "sublessor");
  const subletter = await open(browser, "subletter");
  await expect(sublessor.getByRole("heading", { name: aName, exact: true })).toBeVisible();
  // A likes the profile first: no match yet, nothing in the subletter's window but Likes you.
  await spotlight(sublessor).getByRole("button", { name: "Swipe on this profile" }).click();
  await sublessor.getByRole("region", { name: "Reviewing Quinn" }).getByRole("button", { name: "♥ Like" }).click();
  await expect(spotlight(sublessor).getByText("You liked this profile.")).toBeVisible();
  // The deck below moved past Quinn: a swiped profile is never offered again.
  await expect(deckCard(sublessor)).toBeVisible();
  await expect(deckCard(sublessor)).not.toHaveAttribute("data-user-id", String(quinn));
  await expect(sublessor.getByRole("dialog", { name: "It's a match!" })).toHaveCount(0);
  await expect(anyCard(sublessor)).toHaveCount(1); // the deck's card on top, nothing fading
  await sublessor.screenshot({ path: `${SHOTS}/l10b-liked-first-640.png`, fullPage: true });
  await expect(subletter.getByRole("tab", { name: /Likes you\s*1/ })).toBeVisible({ timeout: 2_000 });
  await subletter.getByRole("tab", { name: /Likes you/ }).click();
  await subletter.getByRole("button", { name: /^Review / }).click();
  const at = Date.now();
  await subletter.getByRole("button", { name: "♥ Like" }).click();
  await expect(subletter.getByRole("dialog", { name: "It's a match!" })).toBeVisible();
  const banner = sublessor.getByRole("status").filter({ hasText: `It's a match! Quinn said yes to your room in ${room.neighborhood} too.` });
  await expect(banner).toBeVisible({ timeout: 2_000 });
  await expect(toasts(sublessor).getByText("It's a match! Chat is open.")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(sublessor.getByRole("dialog", { name: "It's a match!" })).toHaveCount(0);
  await expect(banner).toBeInViewport(); // sticky under the top bar, wherever the driver scrolled
  await sublessor.screenshot({ path: `${SHOTS}/l10b-banner-640.png` });
  await banner.getByRole("button", { name: "Open chat" }).click();
  await expect(sublessor.getByRole("region", { name: "Chat with Quinn" })).toBeVisible();
  await sublessor.context().close();
  await subletter.context().close();
});

test("L11 A proposes the sublet and every roommate approves: the request goes to the landlord", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const quinn = (await json<{ top: { audience_user_id: number } }>(request, "/api/health")).top.audience_user_id;
  const liked = await post(request, `/api/listings/${pair.a_listing_id}/swipes`, { sublessor_id: pair.a_sublessor_id, subletter_id: quinn, liked: true });
  expect(liked.ok && liked.data.matched, liked.message).toBe(true);
  const room = await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`);
  const page = await open(browser, "sublessor");
  await page.getByRole("tab", { name: /Matches/ }).click();
  const deal = page.getByRole("article", { name: /^Deal with Quinn/ });
  await deal.getByRole("button", { name: "Propose sublet" }).click();
  await expect(toasts(page).getByText("Proposed. Waiting for the roommates.")).toBeVisible();
  for (const name of room.roommates) await expect(deal.getByText(`${name}: waiting`)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/l11-proposed-640.png`, fullPage: true });
  for (const name of room.roommates) {
    await deal.getByRole("button", { name: `Approve ${name}` }).click();
    await expect(deal.getByText(`${name}: approved`)).toBeVisible(); // the chip turns green
  }
  await expect(deal.getByText(`Waiting for ${room.landlord_company} to approve Quinn for your room`)).toBeVisible();
  const match = (await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0];
  expect(match?.status).toBe("landlord_pending");
  await page.screenshot({ path: `${SHOTS}/l11-roommates-approved-640.png`, fullPage: true });
  await page.context().close();
});

test("F7 a roommate rejects: the match is cancelled, Leo is back in his deck and Maya's room is live", async ({ browser, request }) => {
  await loadPreset(request, "F7_ROOMMATE_REJECTS");
  const maya = await personaId(request, "sublessor");
  const leo = await personaId(request, "subletter");
  const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
  expect((await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${leo}/deck`)).cards.some((c) => c.listing_id === listing.id)).toBe(false);
  const page = await open(browser, "sublessor");
  const leoWindow = await open(browser, "subletter");
  await leoWindow.getByRole("tab", { name: /Matches/ }).click();
  await expect(leoWindow.getByRole("article", { name: /^Deal with Maya/ })).toBeVisible();
  await page.getByRole("tab", { name: /Matches/ }).click();
  const deal = page.getByRole("article", { name: /^Deal with Leo/ });
  await expect(deal.getByRole("button", { name: "Approve Priya" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f7-proposed-640.png`, fullPage: true });
  await deal.getByRole("button", { name: "Reject Priya" }).click();
  await expect(toasts(page).getByText("Priya declined. The match is cancelled.")).toBeVisible();
  // Leo's window follows within 2 s, with no reload, and his Swipe tab has rooms again.
  const at = Date.now();
  // On Leo's deal card (the toast says it too, outside the card).
  await expect(leoWindow.getByRole("article", { name: /^Deal with Maya/ }).getByText(/The household declined this sublet\. Keep swiping/)).toBeVisible({
    timeout: 2_000,
  });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await leoWindow.getByRole("tab", { name: /Swipe/ }).click();
  await expect(deckCard(leoWindow)).toBeVisible();
  await leoWindow.context().close();
  await expect(deal.getByText("Cancelled", { exact: true })).toBeVisible();
  await expect(statusCard(page).getByText("Live", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Chat with Leo" }).getByText("This match was cancelled, so the chat is closed.")).toBeVisible();
  // Leo is back in his deck (a room he swiped never comes back to it, root 11.1), and Maya's room
  // is live for others: another subletter's deck holds it again.
  const deck = await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${leo}/deck`);
  expect(deck.cards.length).toBeGreaterThan(0);
  expect((await json<ListingRow>(request, `/api/listings/${listing.id}`)).status).toBe("live");
  const household = await json<{ cards: unknown[] }>(request, `/api/listings/${listing.id}/deck`);
  expect(household.cards.length).toBeGreaterThan(0); // the household can swipe subletters again
  await page.screenshot({ path: `${SHOTS}/f7-cancelled-640.png`, fullPage: true });
  await page.context().close();
});

test("F8 Jordan's proposal is refused: this room is on hold, with the next step", async ({ browser, request }) => {
  await loadPreset(request, "F8_DOUBLE_BOOKING");
  const page = await open(browser, "sublessor");
  await expect(statusCard(page).getByText("On hold", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Jordan · Mission Hill/ }).click();
  const deal = page.getByRole("article", { name: /^Deal with Jordan/ });
  await deal.getByRole("button", { name: "Propose sublet" }).click();
  const refusal = deal.getByRole("alert").filter({ hasText: "This room is on hold for another subletter." });
  await expect(refusal).toBeVisible();
  await expect(refusal.getByText(/It's reserved until that deal completes or is cancelled/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f8-on-hold-refusal-640.png`, fullPage: true });
  await page.context().close();
});

test("F9 Maya passes on Jordan: no match, no chat, and Jordan sees nothing", async ({ browser, request }) => {
  await loadPreset(request, "F9_ONE_SIDED");
  const maya = await personaId(request, "sublessor");
  const jordan = await personaId(request, "subletter");
  const page = await open(browser, "sublessor");
  await page.getByRole("tab", { name: /Likes you\s*1/ }).click();
  const row = page.getByRole("list", { name: "Subletters who liked your room" }).getByRole("listitem").filter({ hasText: "Jordan" });
  await expect(row).toBeVisible();
  await expect(row.getByText("Synthetic", { exact: true })).toBeVisible(); // R-DATA-02 on every person
  await page.screenshot({ path: `${SHOTS}/f9-likes-you-640.png`, fullPage: true });
  await page.getByRole("button", { name: "Review Jordan" }).click();
  const review = page.getByRole("region", { name: "Reviewing Jordan" });
  await review.getByRole("button", { name: "✕ Pass" }).click();
  await review.getByRole("button", { name: "✕ Pass" }).click(); // the reason is optional
  await expect(toasts(page).getByText(/Passed/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "No likes yet" })).toBeVisible();
  expect(await json<unknown[]>(request, `/api/users/${maya}/matches`)).toHaveLength(0);
  expect(await json<unknown[]>(request, `/api/users/${jordan}/matches`)).toHaveLength(0);
  expect(await json<unknown[]>(request, `/api/subletters/${jordan}/likes`)).toHaveLength(0); // Jordan sees nothing
  await page.getByRole("tab", { name: /Matches/ }).click();
  await expect(page.getByRole("heading", { name: "No matches yet" })).toBeVisible();
  await page.context().close();
});

test("S6 Swipe subletters: the household's deck by buttons and keys, with Up next", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const pair = await json<{ a_listing_id: number }>(request, "/api/contrast-people");
  const page = await open(browser, "sublessor", 1280);
  type Deck = { cards: { user_id: number; first_name: string }[]; mode_label: string };
  const before = await json<Deck>(request, `/api/listings/${pair.a_listing_id}/deck`);
  await expect(deckCard(page)).toHaveAttribute("data-user-id", String(before.cards[0]?.user_id));
  await expect(page.getByText(`${before.mode_label} · ${before.cards.length} subletters in your deck`)).toBeVisible();
  await expect(page.getByRole("list", { name: "Up next" }).getByRole("listitem").first()).toBeVisible();
  await expect(deckCard(page).getByRole("button", { name: /Chain of trust/ })).toBeVisible(); // the student step
  await expect(deckCard(page).getByRole("img")).toHaveCount(0); // people never get photos (R-IMG-01)
  await page.screenshot({ path: `${SHOTS}/deck-1280.png`, fullPage: true });
  await page.getByRole("button", { name: "✕ Pass" }).click();
  await page.getByRole("button", { name: "Roommates" }).click();
  await expect(deckCard(page)).toHaveAttribute("data-user-id", String(before.cards[1]?.user_id));
  await expect(anyCard(page)).toHaveCount(1); // the swiped card has left (none is left behind)
  await page.keyboard.press("ArrowLeft");
  await expect(page.getByText(`${before.cards.length - 2} subletters in your deck`)).toBeVisible();
  await expect
    .poll(async () => (await json<Deck>(request, `/api/listings/${pair.a_listing_id}/deck`)).cards.length)
    .toBe(before.cards.length - 2);
  await expect(anyCard(page)).toHaveCount(1);
  await expect(deckCard(page)).toHaveCSS("opacity", "1"); // the next card has finished coming in
  await page.setViewportSize({ width: 640, height: 1000 });
  await noHorizontalScroll(page);
  await page.screenshot({ path: `${SHOTS}/deck-640.png`, fullPage: true });
  await page.context().close();
});

test("F2 F6 the status card follows the landlord: a rejection with its reason within 2 s; an unverified landlord blocks with Resend", async ({ browser, request }) => {
  await loadPreset(request, "F2_LANDLORD_REJECTS_LISTING");
  const maya = await personaId(request, "sublessor");
  const northline = await personaId(request, "landlord");
  const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
  const page = await open(browser, "sublessor");
  await expect(statusCard(page).getByText("Waiting for Northline Properties to approve your listing.")).toBeVisible();
  await expect(page.getByRole("tab", { name: /Swipe subletters/ })).toHaveCount(0); // not live: no deck
  await page.screenshot({ path: `${SHOTS}/f2-pending-640.png`, fullPage: true });
  await landlordDecides(request, northline, { listing: listing.id }, false, "Lease doesn't allow subletting");
  const at = Date.now();
  await expect(statusCard(page).getByText("Northline Properties rejected your listing: Lease doesn't allow subletting.")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(statusCard(page).getByText("Rejected", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f2-rejected-640.png`, fullPage: true });
  await page.context().close();

  await loadPreset(request, "F6_UNVERIFIED_LANDLORD");
  const chris = await open(browser, "sublessor");
  await expect(chris.getByRole("heading", { name: "Chris" })).toBeVisible();
  await expect(statusCard(chris).getByText("Can't go live: landlord account not verified.")).toBeVisible();
  await expect(statusCard(chris).getByRole("button", { name: "Resend" })).toBeVisible();
  await expect(statusCard(chris).getByText("Not verified", { exact: true })).toBeVisible();
  await chris.screenshot({ path: `${SHOTS}/f6-blocked-640.png`, fullPage: true });
  await chris.context().close();
});

test("M1 the sublessor's steps: sign up, list (suggested price, lease), live on approval, match, propose, sign, room checked, outcome", async ({ browser, request }) => {
  await loadPreset(request, "MAIN");
  const northline = await personaId(request, "landlord");
  const page = await open(browser, "sublessor");
  await expect(page.getByRole("heading", { name: "Sign up as a sublessor (Maya)" })).toBeVisible();
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await expect(page.getByRole("textbox", { name: "School email" })).toHaveValue("maya.demo@northeastern.edu");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByText("School email verified")).toBeVisible();
  await expect(page.getByRole("heading", { name: "List your room" })).toBeVisible();
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await expect(page.getByRole("textbox", { name: "Neighborhood" })).toHaveValue("Mission Hill");
  await expect(page.getByText(/^Suggested price \(advice only, you set the rent\):/)).toBeVisible();
  await expect(page.getByText("Similar rooms in Mission Hill", { exact: false })).toBeVisible();
  await expect(page.getByRole("spinbutton", { name: "Monthly rent ($)" })).toHaveValue("1150"); // R-PRICE-01: advice only
  await expect(page.getByText("Lease on file: lease_SAMPLE.svg")).toBeVisible();
  await expect(page.getByLabel("Your lease ends")).toHaveValue("2027-08-31");
  await page.screenshot({ path: `${SHOTS}/m1-listing-form-640.png`, fullPage: true });
  await page.getByRole("button", { name: "Submit listing" }).click();
  await expect(statusCard(page).getByText("Waiting for Northline Properties to approve your listing.")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/m1-pending-640.png`, fullPage: true });
  const maya = await personaId(request, "sublessor");
  const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
  await landlordDecides(request, northline, { listing: listing.id });
  let at = Date.now();
  await expect(statusCard(page).getByText("Live", { exact: true })).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(statusCard(page).getByText(/Tenant confirmed by owner/)).toBeVisible();

  // Leo signs up in his window (through the API here) and likes Maya's room.
  const demo = await json<{ signup: Record<string, { name: string; email: string }>; request: Record<string, unknown>; answers: Record<string, Record<string, string>> }>(request, "/api/demo-values");
  const leoSignup = await post(request, "/api/signup", { role: "subletter", display_name: demo.signup.leo?.name, email: demo.signup.leo?.email, persona_key: "leo" });
  const leo = Number(leoSignup.data.user_id);
  expect((await post(request, `/api/subletters/${leo}/answers`, { answers: demo.answers.leo })).ok).toBe(true);
  expect((await post(request, `/api/subletters/${leo}/request`, demo.request.leo)).ok).toBe(true);
  expect((await post(request, `/api/users/${leo}/verify`, {})).ok).toBe(true);
  const likedRoom = await post(request, `/api/subletters/${leo}/swipes`, { listing_id: listing.id, liked: true, note: "Quiet, tidy, on co-op at a biotech." });
  expect(likedRoom.ok, likedRoom.message).toBe(true);
  at = Date.now();
  await expect(page.getByRole("tab", { name: /Likes you\s*1/ })).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await page.getByRole("tab", { name: /Likes you/ }).click();
  await page.getByRole("button", { name: "Review Leo" }).click();
  const review = page.getByRole("region", { name: "Reviewing Leo" });
  await expect(review.getByText("Note with their like: “Quiet, tidy, on co-op at a biotech.”")).toBeVisible();
  await review.getByRole("button", { name: "♥ Like" }).click();
  const overlay = page.getByRole("dialog", { name: "It's a match!" });
  await expect(overlay).toBeVisible();
  await overlay.getByRole("button", { name: "Open chat" }).click();
  const deal = page.getByRole("article", { name: /^Deal with Leo/ });
  await deal.getByRole("button", { name: "Propose sublet" }).click();
  for (const name of ["Priya", "Sam"]) {
    await deal.getByRole("button", { name: `Approve ${name}` }).click();
    await expect(deal.getByText(`${name}: approved`)).toBeVisible();
  }
  const match = (await json<MatchRow[]>(request, `/api/users/${maya}/matches`))[0] as MatchRow;
  await landlordDecides(request, northline, { match: match.id });
  // The room is on hold now, so the window shows the deal under Matches (no deck).
  await expect(statusCard(page).getByText("On hold", { exact: true })).toBeVisible({ timeout: 2_000 });
  await expect(deal.getByText(/Address/)).toHaveCount(0); // R-PRIV-01: only on the signed agreement
  await deal.getByRole("button", { name: "Sign" }).click();
  await expect(toasts(page).getByText("Signed. Waiting for the other side.")).toBeVisible();
  expect((await post(request, `/api/matches/${match.id}/sign`, { user_id: leo })).ok).toBe(true);
  await expect(deal.getByText("Address (fictional)")).toBeVisible({ timeout: 2_000 });
  expect((await post(request, `/api/matches/${match.id}/pay`, { user_id: leo })).ok).toBe(true);
  await expect(deal.getByRole("list", { name: "Payments (simulated)" }).getByText("Held", { exact: true })).toHaveCount(2, { timeout: 2_000 });
  await expect(deal.getByRole("button", { name: "Pay first month + deposit (simulated)" })).toHaveCount(0); // the subletter pays
  await expect(statusCard(page).getByText("Next: Waiting for Leo to confirm move-in.")).toBeVisible(); // follows the deal
  await page.screenshot({ path: `${SHOTS}/m1-paid-held-640.png`, fullPage: true });
  expect((await post(request, "/api/admin/clock/jump", { match_id: match.id, to: "move_in" })).ok).toBe(true);
  expect((await post(request, `/api/matches/${match.id}/move-in`, { user_id: leo })).ok).toBe(true);
  expect((await post(request, "/api/admin/clock/jump", { match_id: match.id, to: "move_out" })).ok).toBe(true);
  await deal.getByRole("button", { name: "Room checked" }).click();
  await expect(toasts(page).getByText("Room checked. The deposit went back to the subletter.")).toBeVisible();
  await expect(deal.getByText("Returned to the subletter")).toBeVisible();
  await deal.getByRole("group", { name: "Did it work out?" }).getByRole("button", { name: "Yes" }).click();
  await expect(toasts(page).getByText("Thanks for telling us.")).toBeVisible();
  await expect(deal.getByRole("group", { name: "Did it work out?" })).toHaveCount(0);
  await expect(statusCard(page).getByText("Sublet completed: the deposit went back to Leo.")).toBeVisible();
  expect(((await json<MatchRow[]>(request, `/api/users/${maya}/matches`))[0] as MatchRow).status).toBe("completed");
  await page.screenshot({ path: `${SHOTS}/m1-completed-640.png`, fullPage: true });
  await page.context().close();
});
