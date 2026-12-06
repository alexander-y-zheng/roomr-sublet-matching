import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S8 (web/CLAUDE.md sections 6.5 and 11): the admin window through real clicks. L6 (ranking before /
// after swipes), L7 (Pick contrast pair moves the sublessor and landlord windows to A's people
// within 2 s), L13 (model card and a dashboard that counts the run), L14 (LIVE_BACKUP from the
// loader), F4, F5 (staff review), F10 (Add listing -> Taylor's alert), F11 (rules mode re-ranks the
// deck) and M1's move-in / move-out jumps. Screenshots of every state go to test-results/screens/S8.
const SHOTS = "test-results/screens/S8";
const LIVE_BACKUP_SWIPES = "LLPLPLLP"; // cast.LIVE_BACKUP_SWIPES, the root L5 sequence

type Result = { ok: boolean; message: string; next_step: string; data: Record<string, unknown> };
type Role = "admin" | "landlord" | "sublessor" | "subletter";

async function open(browser: Browser, role: Role, query = "", width = role === "admin" ? 1280 : 640): Promise<Page> {
  const context = await browser.newContext({ reducedMotion: "reduce", viewport: { width, height: 1000 } });
  const page = await context.newPage();
  const stream = page.waitForResponse((r) => r.url().endsWith("/api/stream"));
  await page.goto(`/?role=${role}${query}`);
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

type Row = { listing_id: number; rank: number; other_rank: number; neighborhood: string; match_pct: number };
type Top = { now: string; mode_label: string; audience_user_id: number | null; contrast: { a_listing_id: number; b_listing_id: number } | null };
const top = async (request: APIRequestContext) => (await json<{ top: Top }>(request, "/api/health")).top;

const status = (page: Page) => page.getByLabel("Demo status");
const actingAs = (page: Page) => page.getByRole("combobox", { name: "Acting as" });
const toasts = (page: Page) => page.getByRole("status", { name: "Notifications" });
const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name });
const live = (page: Page) => page.getByRole("region", { name: "Live controls" });
const clock = (page: Page) => page.getByRole("region", { name: "Demo clock" });

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** A live audience profile with the default answers (spring, $1,300, Kendall Square), as L3 makes. */
async function createAudience(request: APIRequestContext): Promise<number> {
  const options = await json<{ periods: { key: string }[]; default_answers: Record<string, string> }>(request, "/api/form-options");
  const created = await post(request, "/api/audience", {
    display_name: "Jamie",
    email: "audience.demo@bu.edu",
    period_key: options.periods[0]?.key,
    budget: 1300,
    work_area: "kendall_square",
    answers: options.default_answers,
  });
  expect(created.ok, created.message).toBe(true);
  const id = (await top(request)).audience_user_id;
  if (!id) throw new Error("no audience profile");
  return id;
}

/** L5: swipe the top card eight times (like, like, pass, like, pass, like, like, pass). */
async function swipeEight(request: APIRequestContext, id: number) {
  for (const move of LIVE_BACKUP_SWIPES) {
    const deck = await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${id}/deck`);
    const card = deck.cards[0];
    if (!card) throw new Error("the audience deck ran out");
    const swiped = await post(request, `/api/subletters/${id}/swipes`, { listing_id: card.listing_id, liked: move === "L" });
    expect(swiped.ok, swiped.message).toBe(true);
  }
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("L6 L7 the ranking before/after swipes ranks the same rooms; Pick contrast pair moves the sublessor and landlord windows to A's people within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const admin = await open(browser, "admin");
  await expect(live(admin).getByText(/^No audience profile yet/)).toBeVisible();
  await expect(live(admin).getByRole("button", { name: "Pick contrast pair" })).toBeDisabled();
  await admin.screenshot({ path: `${SHOTS}/control-live-no-audience-1280.png`, fullPage: true });

  const audience = await createAudience(request);
  await swipeEight(request, audience);
  // Demo Control follows the subletter window's swipes through the live stream.
  await expect(live(admin).getByText("Audience profile: Jamie · 8 swipes")).toBeVisible({ timeout: 2_000 });

  // L6: both columns rank the rooms still in the deck, with each room's move.
  await live(admin).getByRole("button", { name: "Show ranking before/after swipes" }).click();
  const ranking = await json<{ before: Row[]; now: Row[]; left_out: number }>(request, `/api/admin/ranking?user_id=${audience}`);
  const before = live(admin).getByRole("list", { name: "At 0 swipes" }).getByRole("listitem");
  const now = live(admin).getByRole("list", { name: "Now, after 8 swipes" }).getByRole("listitem");
  await expect(before).toHaveCount(ranking.before.length);
  await expect(now).toHaveCount(ranking.now.length);
  for (const [i, r] of ranking.now.entries()) {
    const move = r.other_rank === r.rank ? "same place" : `${r.other_rank > r.rank ? "▲" : "▼"} was #${r.other_rank}`;
    await expect(now.nth(i)).toHaveAccessibleName(`#${r.rank} ${r.neighborhood}, ${r.match_pct}% match, ${move}`);
  }
  expect(ranking.now.some((r) => r.other_rank !== r.rank)).toBe(true); // the swipes re-ordered the deck
  await expect(live(admin).getByText(`Both columns rank the rooms still in the deck. ${ranking.left_out} rooms already swiped are left out.`)).toBeVisible();
  for (const row of await now.all()) await expect(row).toHaveCSS("opacity", "1"); // the open animation has settled
  await admin.screenshot({ path: `${SHOTS}/l6-ranking-1280.png`, fullPage: true });

  // L7: the role windows start on someone else, then follow the pick.
  const sublessor = await open(browser, "sublessor");
  const landlord = await open(browser, "landlord");
  const landlordBefore = await actingAs(landlord).inputValue();
  const sublessorBefore = await actingAs(sublessor).inputValue();
  const answered = admin.waitForResponse((r) => r.url().endsWith("/api/admin/contrast-pair") && r.request().method() === "POST");
  await live(admin).getByRole("button", { name: "Pick contrast pair" }).click();
  expect(((await (await answered).json()) as Result).ok).toBe(true);
  const at = Date.now();
  const people = await json<{ a_sublessor_id: number; a_listing_id: number }>(request, "/api/contrast-people");
  const aLandlord = await json<{ default: string }>(request, "/api/personas/landlord");
  const left = () => Math.max(1, 2_000 - (Date.now() - at));
  await expect(actingAs(sublessor)).toHaveValue(`user:${people.a_sublessor_id}`, { timeout: left() });
  await expect(actingAs(landlord)).toHaveValue(aLandlord.default, { timeout: left() });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  expect(`user:${people.a_sublessor_id}`).not.toBe(sublessorBefore);
  expect(aLandlord.default).not.toBe(landlordBefore); // Northline (the openers) -> A's landlord
  await expect(toasts(admin).getByText("Contrast pair picked. The sublessor and landlord windows switch to A's people within about 2 seconds.")).toBeVisible();
  const pair = live(admin).getByRole("group", { name: "Contrast pair" });
  const summary = await json<{ summary: string; gap_points: number }>(request, "/api/admin/contrast");
  expect(summary.gap_points).toBeGreaterThanOrEqual(30);
  await expect(pair.getByText(summary.summary)).toBeVisible();
  await expect(pair.getByText(`· gap ${summary.gap_points} points`)).toBeVisible();
  await expect(live(admin).getByRole("list", { name: "Now, after 8 swipes" }).getByRole("listitem", { name: / \(A\), / })).toHaveCount(
    ranking.now.some((r) => r.listing_id === people.a_listing_id) ? 1 : 0,
  );
  await admin.screenshot({ path: `${SHOTS}/l7-contrast-1280.png`, fullPage: true });
  await sublessor.screenshot({ path: `${SHOTS}/l7-sublessor-a-640.png`, fullPage: true });
  await landlord.screenshot({ path: `${SHOTS}/l7-landlord-a-640.png`, fullPage: true });

  // The same pick again still moves a window that wandered off (root 14.5).
  await sublessor.getByRole("button", { name: "View as weak match (B)" }).click();
  await expect(actingAs(sublessor)).not.toHaveValue(`user:${people.a_sublessor_id}`);
  await live(admin).getByRole("button", { name: "Pick contrast pair" }).click();
  await expect(actingAs(sublessor)).toHaveValue(`user:${people.a_sublessor_id}`, { timeout: 2_000 });

  // The admin window at 640 px: no sideways scroll.
  await admin.setViewportSize({ width: 640, height: 1000 });
  await noHorizontalScroll(admin);
  await admin.screenshot({ path: `${SHOTS}/control-640.png`, fullPage: true });
  for (const p of [admin, sublessor, landlord]) await p.context().close();
});

test("L13 the model card shows the comparison table, the learning curve and its line word for word; the dashboard counts the run within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const admin = await open(browser, "admin");
  await tab(admin, /^Model card/).click();
  const card = await json<{ curve_line: string; comparison: { label: string }[]; top_factors: Record<string, unknown[]> }>(request, "/api/admin/model-card");
  await expect(admin.getByText("Data source: synthetic")).toBeVisible();
  const table = admin.getByRole("table", { name: "Comparison table" });
  await expect(table.getByRole("row")).toHaveCount(card.comparison.length + 1);
  for (const row of card.comparison) await expect(table.getByRole("row", { name: new RegExp(`^${row.label} `) })).toBeVisible();
  const curve = admin.getByRole("figure", { name: /^Learning curve chart/ });
  await expect(curve.locator("svg.recharts-surface").first()).toBeVisible();
  await expect(curve.locator(".recharts-line")).toHaveCount(4);
  expect(await admin.getByTestId("curve-line").textContent()).toBe(card.curve_line); // acceptance: exactly queries.curve_line
  await expect(admin.getByText(/hybrid (ranks|is) better/i)).toHaveCount(0);
  for (const title of Object.keys(card.top_factors)) {
    await expect(admin.getByRole("figure", { name: `Top factors: ${title}` }).locator("svg.recharts-surface").first()).toBeVisible();
  }
  await expect(admin.getByText(/synthetic rooms/).first()).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/l13-model-card-1280.png`, fullPage: true });

  await tab(admin, /^Dashboard/).click();
  const funnel = admin.getByRole("table", { name: "Funnel" });
  const signedUp = funnel.getByRole("row", { name: /^Signed up / });
  await expect(signedUp.getByRole("cell").nth(2)).toHaveText("0"); // This run
  await expect(admin.getByRole("figure", { name: "Funnel chart" }).locator("svg.recharts-surface").first()).toBeVisible();
  await createAudience(request);
  const at = Date.now();
  await expect(signedUp.getByRole("cell").nth(2)).toHaveText("1", { timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  const dash = await json<{ funnel: { label: string; run: number; total: number }[] }>(request, "/api/admin/dashboard");
  const verified = dash.funnel.find((r) => r.label === "Verified (school email)");
  await expect(funnel.getByRole("row", { name: /^Verified \(school email\) / }).getByRole("cell").nth(3)).toHaveText(String(verified?.total));

  // Market coverage (web 3.3): the snapshot's totals and the sources, live and planned.
  const coverage = admin.getByRole("region", { name: "Market coverage" });
  await expect(coverage.getByText("983", { exact: true })).toBeVisible();
  await expect(coverage.getByText("Scams caught by the price check")).toBeVisible();
  const sources = coverage.getByRole("table", { name: "Sources" });
  await expect(sources.getByRole("row", { name: /^Craigslist Boston/ }).getByText("Live")).toBeVisible();
  await expect(sources.getByRole("row", { name: /^Instagram/ }).getByText("Planned")).toBeVisible();
  await expect(coverage.getByText(/^Meta platforms don't allow scraping, so Facebook and Instagram/)).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/l13-dashboard-1280.png`, fullPage: true });
  await admin.setViewportSize({ width: 640, height: 1000 });
  await noHorizontalScroll(admin);
  await admin.screenshot({ path: `${SHOTS}/l13-dashboard-640.png`, fullPage: true });
  await admin.context().close();
});

test("L14 LIVE_BACKUP loads from Demo Control straight into the state after L7", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const admin = await open(browser, "admin");
  const sublessor = await open(browser, "sublessor");
  await admin.getByRole("combobox", { name: "Scenario" }).selectOption("LIVE_BACKUP");
  await admin.getByRole("button", { name: "Load scenario" }).click();
  const answered = admin.waitForResponse((r) => r.url().endsWith("/api/admin/scenario") && r.request().method() === "POST", { timeout: 15_000 });
  await admin.getByRole("button", { name: "Yes, erase and load" }).click();
  expect(((await (await answered).json()) as Result).ok).toBe(true);
  await expect(status(admin).getByText("LIVE_BACKUP", { exact: true })).toBeVisible({ timeout: 2_000 });
  await expect(live(admin).getByText("Audience profile: Quinn · 8 swipes")).toBeVisible();
  const summary = await json<{ summary: string }>(request, "/api/admin/contrast");
  await expect(live(admin).getByRole("group", { name: "Contrast pair" }).getByText(summary.summary)).toBeVisible();
  const people = await json<{ a_sublessor_id: number }>(request, "/api/contrast-people");
  await expect(actingAs(sublessor)).toHaveValue(`user:${people.a_sublessor_id}`, { timeout: 2_000 });
  await expect(sublessor.getByRole("button", { name: "View as strong match (A)" })).toHaveAttribute("aria-pressed", "true");
  await admin.screenshot({ path: `${SHOTS}/l14-live-backup-1280.png`, fullPage: true });
  for (const p of [admin, sublessor]) await p.context().close();
});

test("F4 Riley's listing shows both flag reasons and is in no deck; Confirm fraud removes it and Riley sees it within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F4_SCAM_LISTING");
  const riley = await personaId(request, "sublessor");
  const leo = await personaId(request, "subletter");
  const listing = (await json<{ id: number; status: string }[]>(request, `/api/sublessors/${riley}/listings`))[0];
  if (!listing) throw new Error("Riley has no listing");
  expect(listing.status).toBe("flagged");
  const deck = await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${leo}/deck`);
  expect(deck.cards.some((c) => c.listing_id === listing.id)).toBe(false);

  const admin = await open(browser, "admin", "&tab=review");
  const sublessor = await open(browser, "sublessor");
  await expect(tab(admin, /^Staff review/)).toHaveAccessibleName("Staff review 1");
  const item = admin.getByRole("article", { name: /^Listing · item \d+$/ });
  await expect(item.getByText(/^Price is \d+% below the median/)).toBeVisible();
  await expect(item.getByText(/Asks for payment outside the platform \("Zelle"\)/)).toBeVisible();
  await expect(item.getByText("“Zelle the deposit to hold it”")).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/f4-staff-queue-1280.png`, fullPage: true });
  await item.getByRole("button", { name: "Confirm fraud" }).click();
  const at = Date.now();
  await expect(sublessor.getByText("Removed after a staff review.").first()).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(admin.getByRole("heading", { name: "Staff review (0 open)" })).toBeVisible();
  await admin.getByText("Resolved (1)").click();
  await expect(admin.getByRole("list", { name: "Resolved items" }).getByText("Fraud confirmed")).toBeVisible();
  expect((await json<{ status: string }>(request, `/api/listings/${listing.id}`)).status).toBe("removed");
  await admin.screenshot({ path: `${SHOTS}/f4-resolved-1280.png`, fullPage: true });
  await sublessor.screenshot({ path: `${SHOTS}/f4-riley-removed-640.png`, fullPage: true });
  for (const p of [admin, sublessor]) await p.context().close();
});

test("F5 Riley's off-platform message warns Leo and reaches Staff review within 2 s; Confirm fraud removes the listing and cancels the deal", async ({ browser, request }) => {
  await loadPreset(request, "F5_SCAM_MESSAGE");
  const riley = await personaId(request, "sublessor");
  const leo = await personaId(request, "subletter");
  const match = (await json<{ id: number; listing_id: number }[]>(request, `/api/users/${leo}/matches`))[0];
  if (!match) throw new Error("Leo has no match");
  const admin = await open(browser, "admin", "&tab=review");
  const subletter = await open(browser, "subletter", `&tab=matches&match=${match.id}`);
  const before = await admin.getByRole("article", { name: /^Chat message · item/ }).count();
  expect(before).toBe(0);

  const sent = await post(request, `/api/matches/${match.id}/messages`, { sender_id: riley, text: "Zelle me the deposit to hold it" });
  expect(sent.ok, sent.message).toBe(true);
  const at = Date.now();
  const message = admin.getByRole("article", { name: /^Chat message · item \d+$/ });
  await expect(message).toBeVisible({ timeout: 2_000 });
  await expect(subletter.getByRole("tabpanel", { name: "Matches" }).getByText("Only deposits paid here are protected. Never pay outside the platform.")).toBeVisible({ timeout: Math.max(1, 2_000 - (Date.now() - at)) });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(message.getByText("“Zelle me the deposit to hold it”")).toBeVisible();
  await expect(message.locator("xpath=..")).toHaveCSS("opacity", "1"); // its fade-in has settled
  await admin.screenshot({ path: `${SHOTS}/f5-message-flag-1280.png`, fullPage: true });
  await subletter.screenshot({ path: `${SHOTS}/f5-leo-warning-640.png`, fullPage: true });

  await message.getByRole("button", { name: "Confirm fraud" }).click();
  await expect(admin.getByRole("article", { name: /^Chat message · item/ })).toHaveCount(0);
  await expect.poll(async () => (await json<{ status: string }>(request, `/api/listings/${match.listing_id}`)).status).toBe("removed");
  const after = (await json<{ id: number; status: string }[]>(request, `/api/users/${leo}/matches`)).find((m) => m.id === match.id);
  expect(after?.status).toBe("cancelled");
  for (const p of [admin, subletter]) await p.context().close();
});

test("F10 Add listing puts Elena's room live and Taylor gets the waitlist alert within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F10_NO_MATCHES");
  const taylor = await personaId(request, "subletter");
  expect((await post(request, `/api/subletters/${taylor}/waitlist`)).ok).toBe(true);
  const admin = await open(browser, "admin");
  const subletter = await open(browser, "subletter");
  await expect(subletter.getByRole("heading", { name: "No rooms match yet." })).toBeVisible();
  const add = admin.getByRole("button", { name: "Add listing", exact: true });
  await expect(admin.getByText(/^Elena's West Medford room · \$700 · /)).toBeVisible();
  await expect(add).toBeEnabled();
  await add.click();
  const at = Date.now();
  await expect(toasts(subletter).getByText(/West Medford/)).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(add).toBeDisabled();
  await expect(admin.getByText("Elena's room is already listed. Load a scenario to start over.")).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/f10-added-1280.png`, fullPage: true });
  await subletter.screenshot({ path: `${SHOTS}/f10-taylor-alert-640.png`, fullPage: true });
  for (const p of [admin, subletter]) await p.context().close();
});

test("F11 the ranking mode switched to rules re-ranks Leo's deck within 2 s with the rules label, and the deck still works", async ({ browser, request }) => {
  await loadPreset(request, "F11_MODEL_OFF");
  const leo = await personaId(request, "subletter");
  const admin = await open(browser, "admin");
  const subletter = await open(browser, "subletter");
  const card = subletter.getByTestId("swipe-card").and(subletter.locator(":not([inert])"));
  await expect(status(subletter).getByText("Ranked by: hybrid model")).toBeVisible();
  await expect(card).toBeVisible();
  const switches = admin.getByRole("region", { name: "Switches" });
  await expect(switches.getByRole("radio", { name: "hybrid model" })).toBeChecked();
  await switches.getByText("rules (model unavailable)").click();
  const at = Date.now();
  await expect(status(subletter).getByText("Ranked by: rules (model unavailable)")).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(switches.getByRole("radio", { name: "rules (model unavailable)" })).toBeChecked();
  const rules = await json<{ cards: { neighborhood: string }[] }>(request, `/api/subletters/${leo}/deck`);
  await expect(card).toHaveAccessibleName(`Swipe card: ${rules.cards[0]?.neighborhood}`, { timeout: 2_000 });
  await subletter.getByRole("button", { name: "♥ Like" }).click();
  await expect.poll(async () => (await json<{ n_swipes: number }>(request, `/api/subletters/${leo}/deck`)).n_swipes).toBe(1);
  await expect(card).toBeVisible(); // the next card, ranked by rules
  await expect(subletter.getByRole("button", { name: "♥ Like" })).toBeEnabled();
  await admin.screenshot({ path: `${SHOTS}/f11-rules-1280.png`, fullPage: true });
  await subletter.screenshot({ path: `${SHOTS}/f11-leo-rules-640.png`, fullPage: true });
  // The force-fail switch: Alex's school check fails even for a school email (root section 10).
  const force = switches.getByRole("switch", { name: "Force the student check to fail" });
  await switches.getByText("Force the student check to fail").click();
  await expect(force).toBeChecked();
  await expect.poll(async () => (await json<{ force_fail: boolean }>(request, "/api/admin/switches")).force_fail).toBe(true);
  for (const p of [admin, subletter]) await p.context().close();
});

test("M1 the Deal select drives Jump to move-in; move-out waits for move-in, then jumps; +1 day moves the clock", async ({ browser, request }) => {
  await loadPreset(request, "AFTER_MATCH");
  const leo = await personaId(request, "subletter");
  const maya = await personaId(request, "sublessor");
  const landlord = await personaId(request, "landlord");
  type M = { id: number; roommates: { id: number }[]; landlord: { id: number } | null };
  const match = async () => (await json<M[]>(request, `/api/users/${maya}/matches`))[0] as M;
  const m0 = await match();
  const admin = await open(browser, "admin");
  await expect(clock(admin).getByText(/Jump to move-in and move-out need a deal with an agreement/)).toBeVisible();
  await expect(clock(admin).getByRole("button", { name: "Jump to move-in" })).toBeDisabled();

  await clock(admin).getByRole("button", { name: "+1 day" }).click();
  await expect(status(admin).getByText("Wed, Dec 9, 9:00 AM")).toBeVisible();
  await expect(clock(admin).getByText("Wed, Dec 9, 9:00 AM")).toBeVisible();

  expect((await post(request, `/api/matches/${m0.id}/propose`, { user_id: maya })).ok).toBe(true);
  for (const r of (await match()).roommates) expect((await post(request, `/api/roommate-approvals/${r.id}`, { approve: true })).ok).toBe(true);
  const approved = await post(request, `/api/landlord-approvals/${(await match()).landlord?.id}/subletter`, { landlord_user_id: landlord, approve: true });
  expect(approved.ok, approved.message).toBe(true);
  for (const who of [leo, maya]) expect((await post(request, `/api/matches/${m0.id}/sign`, { user_id: who })).ok).toBe(true);
  expect((await post(request, `/api/matches/${m0.id}/pay`, { user_id: leo })).ok).toBe(true);

  const deal = clock(admin).getByRole("combobox", { name: "Deal" });
  await expect(deal).toBeVisible({ timeout: 2_000 }); // the deal appears through the live stream
  await expect(deal).toHaveValue(String(m0.id));
  const moveOut = clock(admin).getByRole("button", { name: "Jump to move-out" });
  await expect(moveOut).toBeDisabled();
  await expect(clock(admin).getByText("Move-in isn't confirmed for this deal yet.", { exact: false })).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/m1-clock-deal-1280.png`, fullPage: true });

  await clock(admin).getByRole("button", { name: "Jump to move-in" }).click();
  await expect(status(admin).getByText("Sun, Jan 3, 9:00 AM")).toBeVisible();
  await expect(clock(admin).getByRole("button", { name: "Jump to move-in" })).toBeDisabled();
  await expect(clock(admin).getByText("The clock is at this time now.")).toBeVisible();
  expect((await post(request, `/api/matches/${m0.id}/move-in`, { user_id: leo })).ok).toBe(true);
  await expect(moveOut).toBeEnabled({ timeout: 2_000 });
  await moveOut.click();
  await expect.poll(async () => (await top(request)).now).toBe("2027-06-30T09:00:00");
  await expect(status(admin).getByText("Wed, Jun 30, 9:00 AM")).toBeVisible();
  await admin.screenshot({ path: `${SHOTS}/m1-moved-out-1280.png`, fullPage: true });
  await admin.context().close();
});
