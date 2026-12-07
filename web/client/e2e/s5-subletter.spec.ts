import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S5 (web/CLAUDE.md sections 6.2 and 11): the subletter window through real clicks. L2, L3, L4,
// L5 (8 swipes), L5b, F1, F10 (the subletter half), the mouse-drag swipe, a match made here showing
// the overlay, a match made in the other window showing the banner (L10), chat across windows within
// 2 s, the deal steps of M1 on the subletter's side, and F3's "available again". Screenshots of every state go to test-results/screens/S5 for the visual
// review.
const SHOTS = "test-results/screens/S5";
const LIVE_BACKUP_SWIPES = "LLPLPLLP"; // cast.LIVE_BACKUP_SWIPES, the root L5 sequence

async function open(browser: Browser, width = 640, reducedMotion: "reduce" | "no-preference" = "reduce"): Promise<Page> {
  const context = await browser.newContext({ reducedMotion, viewport: { width, height: 1000 } });
  const page = await context.newPage();
  const stream = page.waitForResponse((r) => r.url().endsWith("/api/stream"));
  await page.goto("/?role=subletter");
  await stream;
  return page;
}

async function json<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(path);
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as T;
}

async function post(request: APIRequestContext, path: string, data: unknown = {}): Promise<{ ok: boolean; message: string; data: Record<string, unknown> }> {
  const response = await request.post(path, { data });
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as { ok: boolean; message: string; data: Record<string, unknown> };
}

async function personaId(request: APIRequestContext, window: string): Promise<number> {
  const body = await json<{ default: string }>(request, `/api/personas/${window}`);
  const match = /^user:(\d+)$/.exec(body.default);
  if (!match) throw new Error(`no user persona for ${window}: ${body.default}`);
  return Number(match[1]);
}

type DeckCard = { listing_id: number; neighborhood: string; reasons: { feature: string; text: string }[] };
const deckOf = (request: APIRequestContext, id: number) => json<{ cards: DeckCard[]; n_swipes: number }>(request, `/api/subletters/${id}/deck`);

const card = (page: Page) => page.getByTestId("swipe-card");
const learning = (page: Page) => page.getByRole("region", { name: "Learning from your swipes" });
const toasts = (page: Page) => page.getByRole("status", { name: "Notifications" });

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** The audience profile with the form's demo values (Quinn: spring, $1,300, Kendall Square). */
async function createAudience(page: Page) {
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await page.getByRole("button", { name: "Create profile" }).click();
  await expect(page.getByRole("tab", { name: /Swipe/ })).toBeVisible();
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("L2 a non-school email fails with 2 tries left; the school email passes", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const page = await open(browser);
  await expect(page.getByRole("heading", { name: "New audience profile" })).toBeVisible();
  await page.getByRole("button", { name: "Use a non-school email (shows the failed check)" }).click();
  await expect(page.getByRole("textbox", { name: "School email" })).toHaveValue("audience.demo@example.com");
  await page.getByRole("button", { name: "Create profile" }).click();
  await expect(page.getByText("Simulated check failed: use a school email. 2 tries left.")).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "is not a school email" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "School email" })).toHaveValue("audience.demo@bu.edu");
  await page.screenshot({ path: `${SHOTS}/l2-failed-check-640.png`, fullPage: true });
  await page.getByRole("button", { name: "Check my school email" }).click();
  await expect(page.getByText("School email verified")).toBeVisible();
  // At first view in a 640 x 1000 window, the card's match %, reasons and watch-outs are on screen,
  // above the sticky ✕ Pass / ♥ Like bar (L4, readable from the back row, web 5.2).
  const pct = card(page).getByLabel(/^\d{1,3}% match$/);
  await expect(pct).toBeVisible();
  const bar = await page.getByRole("button", { name: "♥ Like" }).boundingBox();
  const pctBox = await pct.boundingBox();
  expect(pctBox && bar && pctBox.y + pctBox.height <= bar.y).toBe(true);
  const why = await card(page).getByRole("list", { name: "Watch out" }).boundingBox(); // and the reasons above it
  expect(why && bar && why.y + why.height <= bar.y).toBe(true);
  await page.screenshot({ path: `${SHOTS}/l2-first-view-640.png` });
  await expect(page.getByText("Synthetic", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("tab", { name: /Swipe/ })).toBeVisible();
  await page.context().close();
});

test("L3 the form offers only the allowed values and creates an audience profile", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const options = await json<{
    audience_names: string[];
    periods: { label: string }[];
    budget: { min: number; max: number; step: number };
    work_areas: { label: string }[];
    subletter_questions: Record<string, unknown[]>;
  }>(request, "/api/form-options");
  const page = await open(browser);
  const names = page.getByRole("group", { name: "First name" }).getByRole("radio");
  await expect(names).toHaveCount(options.audience_names.length);
  for (const name of options.audience_names) await expect(page.getByRole("radio", { name, exact: true })).toBeVisible();
  const periods = page.getByRole("group", { name: "Co-op period" }).getByRole("radio");
  await expect(periods).toHaveCount(3);
  for (const p of options.periods) await expect(page.getByRole("radio", { name: p.label })).toBeAttached();
  const slider = page.getByRole("slider", { name: "Max monthly budget" });
  await expect(slider).toHaveAttribute("min", String(options.budget.min));
  await expect(slider).toHaveAttribute("max", String(options.budget.max));
  await expect(slider).toHaveAttribute("step", String(options.budget.step));
  const areas = page.getByRole("combobox", { name: "Work area" }).locator("option");
  await expect(areas).toHaveText(options.work_areas.map((w) => w.label));
  for (const [question, title] of [["bedtime", "Bedtime"], ["cleanliness", "Tidiness"], ["guests", "Guests"], ["noise", "Noise at home"], ["smoking", "Smoking"], ["pets", "Pets"]] as const) {
    await expect(page.getByRole("group", { name: title }).getByRole("radio")).toHaveCount(options.subletter_questions[question]?.length ?? -1);
  }
  await expect(page.getByText(/step-free/i)).toHaveCount(0); // decision B: no step-free need on the live form
  await expect(page.getByRole("textbox", { name: "First name" })).toHaveCount(0); // picked, never typed
  // The big live budget number follows the slider.
  await slider.fill("1500");
  await expect(page.getByText("$1,500", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/l3-audience-form-640.png`, fullPage: true });
  await createAudience(page);
  const top = await json<{ top: { audience_user_id: number } }>(request, "/api/health");
  const user = await json<{ is_audience: boolean; name: string }>(request, `/api/users/${top.top.audience_user_id}`);
  expect(user).toMatchObject({ is_audience: true, name: "Quinn" });
  await expect(page.getByText("Audience profile", { exact: true })).toBeVisible();
  await page.context().close();
});

test("L4 L5 the deck explains each card, and 8 swipes grow the counter and bar and re-order the queue", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const page = await open(browser, 1280);
  await createAudience(page);
  // L4: match %, 2-3 true reasons, 1-2 watch-outs, "Ranked by: hybrid model".
  await expect(card(page)).toBeVisible();
  const pct = card(page).getByLabel(/^\d{1,3}% match$/).getByText(/^\d{1,3}%$/);
  await expect(pct).toBeVisible();
  expect(Number.parseFloat(await pct.evaluate((el) => getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(64);
  const reasons = card(page).getByRole("list", { name: "Why it fits" }).getByRole("listitem");
  const watchouts = card(page).getByRole("list", { name: "Watch out" }).getByRole("listitem");
  expect(await reasons.count()).toBeGreaterThanOrEqual(2);
  expect(await reasons.count()).toBeLessThanOrEqual(3);
  expect(await watchouts.count()).toBeGreaterThanOrEqual(1);
  expect(await watchouts.count()).toBeLessThanOrEqual(2);
  await expect(learning(page).getByText("Ranked by: hybrid model")).toBeVisible();
  await expect(card(page).getByRole("button", { name: /Chain of trust/ })).toBeVisible();
  await expect(card(page).getByText(/^Synthetic/)).toHaveCount(2); // the room and its sublessor (R-DATA-02; S9)
  await expect(card(page).getByText(/^Synthetic/).first()).toBeVisible();
  await expect(card(page).getByRole("img", { name: "Illustrative photo · not this room" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/l4-deck-1280.png`, fullPage: true });

  // L5: the root sequence, by button (the passes skip their reason, one picks "Too far").
  const uid = (await json<{ top: { audience_user_id: number } }>(request, "/api/health")).top.audience_user_id;
  const weights: number[] = [];
  let reordered = 0;
  let arrows = 0;
  for (const [i, move] of [...LIVE_BACKUP_SWIPES].entries()) {
    const deckBefore = (await deckOf(request, uid)).cards;
    const before = deckBefore.map((c) => c.listing_id);
    // The card on screen is the deck's best room (the one this swipe takes out).
    await expect(card(page)).toHaveAttribute("data-listing-id", String(deckBefore[0]?.listing_id));
    if (move === "L") {
      await page.getByRole("button", { name: "♥ Like" }).click();
    } else {
      await page.getByRole("button", { name: "✕ Pass" }).click();
      if (i === 2) await page.getByRole("button", { name: "Too far" }).click();
      else await page.getByRole("button", { name: "✕ Pass" }).click();
    }
    await expect(learning(page).getByText(`Learning from your swipes: ${i + 1}`)).toBeVisible();
    const bar = learning(page).getByRole("progressbar", { name: "Weight of your swipe history" });
    await expect.poll(async () => Number(await bar.getAttribute("aria-valuenow"))).toBeGreaterThan(weights.at(-1) ?? 0);
    weights.push(Number(await bar.getAttribute("aria-valuenow")));
    const after = (await deckOf(request, uid)).cards.map((c) => c.listing_id);
    const swiped = before[0];
    if (JSON.stringify(before.filter((id) => id !== swiped)) !== JSON.stringify(after)) {
      reordered += 1;
      // The Up next rows show the move (▲ / ▼), as the narrator points at "watch the order change".
      if ((await page.getByRole("list", { name: "Up next" }).getByRole("listitem", { name: /moved (up|down)/ }).count()) > 0) arrows += 1;
    }
    if (i === 3) await page.screenshot({ path: `${SHOTS}/l5-after-4-swipes-1280.png`, fullPage: true });
  }
  expect(weights).toHaveLength(8);
  expect(reordered).toBeGreaterThanOrEqual(1);
  expect(arrows).toBeGreaterThanOrEqual(1);
  // By swipe 8 a card shows "Because you liked the room in ..." (the root L5 check, over the deck).
  const deck = await deckOf(request, uid);
  const cf = deck.cards.findIndex((c) => c.reasons.some((r) => r.feature === "cf" && r.text.startsWith("Because you liked the room in")));
  expect(cf).toBeGreaterThanOrEqual(0);
  // Swipe on until a card with it is on top (passes re-rank the deck too): the sky CF reason shows.
  const cfReason = card(page).getByText(/^Because you liked the room in /);
  for (let i = 0; i < 12 && (await cfReason.count()) === 0; i += 1) {
    await page.getByRole("button", { name: "✕ Pass" }).click();
    await page.getByRole("button", { name: "✕ Pass" }).click();
    await expect(learning(page).getByText(`Learning from your swipes: ${9 + i}`)).toBeVisible();
    await expect(card(page)).toHaveCount(1);
  }
  await expect(cfReason).toBeVisible();
  await expect.poll(() => cfReason.evaluate((el) => Number(getComputedStyle(el.closest(".room__cf") ?? el).opacity))).toBe(1); // faded in
  await cfReason.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await card(page).screenshot({ path: `${SHOTS}/l5-cf-reason-card-1280.png` });
  await page.setViewportSize({ width: 640, height: 1000 });
  await noHorizontalScroll(page);
  await page.screenshot({ path: `${SHOTS}/l5-deck-640.png`, fullPage: true });
  await page.context().close();
});

test("L5b Around Boston shows rooms elsewhere, unverified, with the fit label, the price check and the invite", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const page = await open(browser);
  await createAudience(page);
  await page.getByRole("tab", { name: /Around Boston/ }).click();
  const headline = page.getByText(/^(\d+) more rooms elsewhere fit your dates and budget/);
  await expect(headline).toBeVisible();
  expect(Number(/^(\d+)/.exec((await headline.textContent()) ?? "")?.[1])).toBeGreaterThanOrEqual(5);
  const first = page.getByRole("article", { name: /^Room elsewhere in / }).first();
  await expect(first.getByText("Unverified · not on Roomr")).toBeVisible();
  await expect(first.getByText("Real listing · room facts only")).toBeVisible();
  await expect(first.getByText(/^(Craigslist|.+ portal)$/).first()).toBeVisible(); // its source badge
  await expect(first.getByText("Fit on dates, price and commute only")).toBeVisible();
  await expect(first.getByText(/Price check passed|possible scam|Price check: not enough/)).toBeVisible();
  await expect(first.getByText(/Original post on .+ \(link hidden in the demo\)/)).toBeVisible();
  await expect(first.getByText(/% match/)).toHaveCount(0); // never a match %
  await expect(first.getByRole("link", { name: /http/ })).toHaveCount(0);
  await page.screenshot({ path: `${SHOTS}/l5b-around-boston-640.png`, fullPage: true });
  await first.getByRole("button", { name: "Ask them to join Roomr" }).click();
  await expect(first.getByText("Invite sent: we'll let you know if they join")).toBeVisible();
  // A flagged room shows the red possible-scam chip and sorts last.
  const flagged = page.getByRole("article", { name: /^Room elsewhere in / }).filter({ hasText: "possible scam" });
  if ((await flagged.count()) > 0) {
    await flagged.last().scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/l5b-flagged-640.png` });
  }
  await page.context().close();
});

test("F1 Alex's email fails with 2 tries left and locks on the third failure", async ({ browser, request }) => {
  await loadPreset(request, "F1_STUDENT_FAIL");
  const page = await open(browser);
  await expect(page.getByRole("heading", { name: "Sign up as a subletter (Alex)" })).toBeVisible();
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await expect(page.getByRole("textbox", { name: "School email" })).toHaveValue("alex@example.com");
  await page.screenshot({ path: `${SHOTS}/f1-signup-640.png`, fullPage: true });
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByText("Simulated check failed: use a school email. 2 tries left.")).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "alex@example.com is not a school email" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Alex" })).toBeVisible();
  for (const left of ["1 try left", null]) {
    await expect(page.getByRole("textbox", { name: "School email" })).toHaveValue("alex@example.com"); // the box keeps his address
    await page.getByRole("button", { name: "Check my school email" }).click();
    if (left) await expect(page.getByText(`Simulated check failed: use a school email. ${left}.`)).toBeVisible();
  }
  await expect(page.getByRole("alert").filter({ hasText: /locked/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Check my school email" })).toHaveCount(0);
  await page.screenshot({ path: `${SHOTS}/f1-locked-640.png`, fullPage: true });
  await page.context().close();
});

test("F10 Taylor sees no rooms, joins the waitlist, and gets the alert within 2 s when a room goes live", async ({ browser, request }) => {
  await loadPreset(request, "F10_NO_MATCHES");
  const page = await open(browser);
  await expect(page.getByRole("heading", { name: "Taylor" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No rooms match yet." })).toBeVisible();
  await expect(page.getByText("You can: Widen your budget · Pick a different work area or dates · Join the waitlist")).toBeVisible();
  await expect(page.getByRole("button", { name: "Update my search" })).toBeVisible();
  await expect(page.getByText(/Nothing left on Roomr right now|rooms elsewhere/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f10-no-match-640.png`, fullPage: true });
  await page.getByRole("button", { name: "Join waitlist" }).click();
  await expect(page.getByText("You're on the waitlist: we'll alert you here when a new room fits.")).toBeVisible();
  // Demo Control's Add listing (S8 builds its button) puts Elena's West Medford room live.
  const added = await post(request, "/api/admin/add-listing");
  expect(added.ok, added.message).toBe(true);
  const at = Date.now();
  await expect(toasts(page).getByText(/West Medford/)).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(card(page).getByRole("heading", { name: "West Medford" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f10-alert-640.png`, fullPage: true });
  await page.context().close();
});

test("S5 a mouse drag past the threshold swipes; a short drag springs back", async ({ browser, request }) => {
  await loadPreset(request, "F11_MODEL_OFF");
  const page = await open(browser, 1280, "no-preference"); // animations on for this one (web 7)
  const leo = await personaId(request, "subletter");
  await expect(card(page)).toBeVisible();
  const first = (await deckOf(request, leo)).cards[0];
  if (!first) throw new Error("Leo's deck is empty");
  await expect(card(page)).toHaveAccessibleName(`Swipe card: ${first.neighborhood}`);
  // Grab the card by its photo (a drag works anywhere on the card; a tap there changes the photo).
  // Centered in the window, clear of the sticky top bar and the sticky ✕ Pass / ♥ Like bar.
  const photo = card(page).getByRole("img", { name: "Illustrative photo · not this room" });
  await photo.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const box = await photo.boundingBox();
  if (!box) throw new Error("no card");
  const y = box.y + box.height / 2;
  const x = box.x + box.width / 2;
  // A short drag (60 px) springs back: no swipe.
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 30, y, { steps: 5 });
  await page.mouse.move(x + 60, y, { steps: 5 });
  await page.mouse.up();
  await expect.poll(async () => (await photo.boundingBox())?.x ?? 0).toBeCloseTo(box.x, 0);
  expect((await deckOf(request, leo)).n_swipes).toBe(0);
  // A long drag to the right: the LIKE stamp shows, and the release likes the room.
  await page.mouse.move(x, y);
  await page.mouse.down();
  for (let dx = 20; dx <= 300; dx += 20) await page.mouse.move(x + dx, y);
  const stamp = card(page).getByText("LIKE", { exact: true });
  await expect.poll(() => stamp.evaluate((el) => Number(getComputedStyle(el).opacity))).toBeGreaterThan(0.9);
  await page.screenshot({ path: `${SHOTS}/drag-like-stamp-1280.png` });
  await page.mouse.up();
  await expect(learning(page).getByText("Learning from your swipes: 1")).toBeVisible();
  await expect(card(page)).toHaveCount(1); // the liked card has flown off
  expect((await deckOf(request, leo)).cards.some((c) => c.listing_id === first.listing_id)).toBe(false);
  // Keys swipe too: ← passes.
  await page.keyboard.press("ArrowLeft");
  await expect(learning(page).getByText("Learning from your swipes: 2")).toBeVisible();
  await page.context().close();
});

test("S5 a like from Likes you makes the match: the overlay here, chat both ways within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F11_MODEL_OFF");
  const leo = await personaId(request, "subletter");
  const maya = await personaId(request, "sublessor");
  const listing = (await json<{ id: number }[]>(request, `/api/sublessors/${maya}/listings`))[0];
  if (!listing) throw new Error("no listing for Maya");
  const page = await open(browser);
  await expect(page.getByRole("heading", { name: "Leo" })).toBeVisible();
  await expect(card(page)).toBeVisible();
  // Maya's household likes Leo in another window: Likes you follows within 2 s, with no reload.
  const liked = await post(request, `/api/listings/${listing.id}/swipes`, { sublessor_id: maya, subletter_id: leo, liked: true });
  expect(liked.ok, liked.message).toBe(true);
  const at = Date.now();
  await expect(page.getByRole("tab", { name: /Likes you\s*1/ })).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await page.getByRole("tab", { name: /Likes you/ }).click();
  await page.getByRole("button", { name: /Review/ }).click();
  await expect(page.getByRole("article", { name: "Room in Mission Hill" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/likes-you-review-640.png`, fullPage: true });
  // The overlay is the news in this window: its own match notification (sent to both people)
  // reaches the bell but doesn't toast.
  const noted = page.waitForResponse(
    async (r) => r.url().endsWith(`/api/users/${leo}/notifications`) && (await r.text()).includes("It's a match! Chat is open."),
  );
  await page.getByRole("button", { name: "♥ Like" }).click();
  const overlay = page.getByRole("dialog", { name: "It's a match!" });
  await expect(overlay).toBeVisible();
  await expect(overlay.getByText("You and Maya both said yes to the room in Mission Hill. Chat is open.")).toBeVisible();
  await expect.poll(() => overlay.evaluate((el) => Number(getComputedStyle(el).opacity))).toBe(1);
  await page.screenshot({ path: `${SHOTS}/match-overlay-640.png` });
  await noted;
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  await expect(toasts(page).getByText("It's a match! Chat is open.")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Notifications", exact: true })).toBeVisible();
  await overlay.getByRole("button", { name: "Open chat" }).click();
  await expect(overlay).toHaveCount(0);
  await expect(page.getByRole("tab", { name: /Matches/, selected: true })).toBeVisible();
  const demo = await json<{ chat: Record<string, string> }>(request, "/api/demo-values");
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveValue(demo.chat.leo ?? "");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("list", { name: "Messages" }).getByText(demo.chat.leo ?? "")).toBeVisible();
  // Maya answers from her window: Leo's chat shows it within 2 s.
  const matchId = (await json<{ id: number }[]>(request, `/api/users/${leo}/matches`))[0]?.id;
  const sent = await post(request, `/api/matches/${matchId}/messages`, { sender_id: maya, text: demo.chat.maya });
  expect(sent.ok, sent.message).toBe(true);
  const sentAt = Date.now();
  await expect(page.getByRole("list", { name: "Messages" }).getByText(demo.chat.maya ?? "")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - sentAt).toBeLessThanOrEqual(2_000);
  await page.screenshot({ path: `${SHOTS}/chat-640.png`, fullPage: true });
  await page.context().close();
});

test("L10 a match made in the other window shows a banner and a toast here within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F11_MODEL_OFF");
  const leo = await personaId(request, "subletter");
  const maya = await personaId(request, "sublessor");
  const listing = (await json<{ id: number; neighborhood: string }[]>(request, `/api/sublessors/${maya}/listings`))[0];
  if (!listing) throw new Error("no listing for Maya");
  const page = await open(browser);
  // Leo likes Maya's room (his top pick) by the button; nothing shows yet (R-MATCH-01).
  await expect(card(page)).toHaveAccessibleName(`Swipe card: ${listing.neighborhood}`);
  expect((await deckOf(request, leo)).cards[0]?.listing_id).toBe(listing.id);
  await page.getByRole("button", { name: "♥ Like" }).click();
  await expect(learning(page).getByText("Learning from your swipes: 1")).toBeVisible();
  await expect(page.getByRole("dialog", { name: "It's a match!" })).toHaveCount(0);
  // Maya likes Leo back in her window: the match is made there, so here it's a banner and a toast.
  const liked = await post(request, `/api/listings/${listing.id}/swipes`, { sublessor_id: maya, subletter_id: leo, liked: true });
  expect(liked.ok && liked.data.matched, liked.message).toBe(true);
  const at = Date.now();
  const banner = page.getByRole("status").filter({ hasText: "It's a match! Maya liked you back for the room in Mission Hill." });
  await expect(banner).toBeVisible({ timeout: 2_000 });
  await expect(toasts(page).getByText("It's a match! Chat is open.")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(page.getByRole("dialog", { name: "It's a match!" })).toHaveCount(0);
  await page.screenshot({ path: `${SHOTS}/l10-banner-640.png` });
  await banner.getByRole("button", { name: "Open chat" }).click();
  await expect(page.getByRole("tab", { name: /Matches/, selected: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Chat with Maya" })).toBeVisible();
  const deal = page.getByRole("article", { name: /^Deal with Maya/ });
  await expect(deal.getByText("Synthetic", { exact: true })).toHaveCount(2); // Maya and her room (R-DATA-02)
  await expect(deal.getByRole("button", { name: /Chain of trust/ })).toBeVisible();
  await page.context().close();
});

test("M1 the subletter signs, pays (Held), confirms move-in and answers the outcome question", async ({ browser, request }) => {
  await loadPreset(request, "AFTER_MATCH");
  const leo = await personaId(request, "subletter");
  const maya = await personaId(request, "sublessor");
  const landlord = await personaId(request, "landlord");
  type M = { id: number; status: string; roommates: { id: number }[]; landlord: { id: number } | null };
  const match = async () => (await json<M[]>(request, `/api/users/${maya}/matches`))[0] as M;
  const m0 = await match();
  expect((await post(request, `/api/matches/${m0.id}/propose`, { user_id: maya })).ok).toBe(true);
  for (const r of (await match()).roommates) expect((await post(request, `/api/roommate-approvals/${r.id}`, { approve: true })).ok).toBe(true);
  const approval = (await match()).landlord?.id;
  const approved = await post(request, `/api/landlord-approvals/${approval}/subletter`, { landlord_user_id: landlord, approve: true });
  expect(approved.ok, approved.message).toBe(true);

  const page = await open(browser);
  await page.getByRole("tab", { name: /Matches/ }).click();
  const deal = page.getByRole("article", { name: /^Deal with Maya/ });
  await expect(deal.getByText("Landlord approved: ready to sign")).toBeVisible();
  await expect(deal.getByText(/Address/)).toHaveCount(0); // R-PRIV-01: only on the signed agreement
  await deal.getByRole("button", { name: "Sign" }).click();
  await expect(toasts(page).getByText("Signed. Waiting for the other side.")).toBeVisible();
  expect((await post(request, `/api/matches/${m0.id}/sign`, { user_id: maya })).ok).toBe(true);
  await expect(deal.getByRole("button", { name: "Pay first month + deposit (simulated)" })).toBeVisible();
  await expect(deal.getByText("Address (fictional)")).toBeVisible();
  await deal.getByRole("button", { name: "Pay first month + deposit (simulated)" }).click();
  await expect(deal.getByRole("list", { name: "Payments (simulated)" }).getByText("Held", { exact: true })).toHaveCount(2);
  await page.screenshot({ path: `${SHOTS}/m1-paid-held-640.png`, fullPage: true });
  expect((await post(request, "/api/admin/clock/jump", { match_id: m0.id, to: "move_in" })).ok).toBe(true);
  await expect(page.getByLabel("Demo status").getByText("Sun, Jan 3, 9:00 AM")).toBeVisible(); // the bar follows the jump
  await deal.getByRole("button", { name: "Confirm move-in" }).click();
  await expect(toasts(page).getByText("Welcome home. The first month went to the sublessor.")).toBeVisible();
  await deal.getByRole("group", { name: "Did it work out?" }).getByRole("button", { name: "Yes" }).click();
  await expect(toasts(page).getByText("Thanks for telling us.")).toBeVisible();
  await expect(deal.getByRole("group", { name: "Did it work out?" })).toHaveCount(0);
  expect((await match()).status).toBe("moved_in");
  await page.screenshot({ path: `${SHOTS}/m1-moved-in-640.png`, fullPage: true });
  expect(leo).toBeGreaterThan(0);
  await page.context().close();
});

test("F3 after the landlord timeout Leo sees that the room is available again", async ({ browser, request }) => {
  await loadPreset(request, "F3_LANDLORD_TIMEOUT");
  const page = await open(browser);
  await page.getByRole("tab", { name: /Matches/ }).click();
  await expect(page.getByText(/Waiting for Northline Properties to approve you/)).toBeVisible();
  expect((await post(request, "/api/admin/clock/advance", { hours: 72 })).ok).toBe(true);
  const deal = page.getByRole("article", { name: /^Deal with Maya/ });
  await expect(deal.getByText(/This room is available again/)).toBeVisible({ timeout: 2_000 });
  await expect(deal.getByText("Cancelled", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f3-available-again-640.png`, fullPage: true });
  await page.context().close();
});
