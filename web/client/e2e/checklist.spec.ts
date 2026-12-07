import { expect, test, type APIRequestContext, type Browser, type Locator, type Page } from "@playwright/test";

// S10 (web/CLAUDE.md section 11): the whole acceptance checklist, every line in order (root section
// 16 plus L1b, L5b and F12: L1, L1b, L2-L5, L5b, L6-L14, M1, F1-F12), run twice in a row against one
// server. It mirrors demo/tests/test_checklist.py, the Streamlit backup's checklist.
//
// Demo day's four windows, each in its own browser context (admin 1280 px wide, the three role windows
// 640 px; one browser's shared stream relay is S1's test), stay open for both rounds, and every item loads its preset from Demo Control's loader with real clicks
// (**Load scenario** -> **Yes, erase and load**). The role windows follow the load without a reload,
// as they do on stage, so round 2 also checks that nothing from round 1 lingers, and each window
// starts the new preset on its first tab with no deal or room picked (S10). The API is
// called directly only to set up what an earlier line already covers through the windows (said where
// it happens), as the Streamlit checklist does. Screenshots of round 1 go to test-results/screens/S10.
const SHOTS = "test-results/screens/S10";
const LIVE_BACKUP_SWIPES = "LLPLPLLP"; // cast.LIVE_BACKUP_SWIPES, the root L5 sequence
const ROUNDS = [1, 2] as const;
const ROLES = ["admin", "sublessor", "subletter", "landlord"] as const;
type Role = (typeof ROLES)[number];
type Windows = Record<Role, Page>;
type Result = { ok: boolean; message: string; next_step: string; data: Record<string, unknown> };
type Top = { scenario: string | null; generation: string | null; now: string; audience_user_id: number | null };
type ListingRow = { id: number; neighborhood: string; rent: number; status: string; roommates: string[]; landlord_company: string };
type MatchRow = { id: number; status: string; listing_id: number; roommates: { id: number; name: string }[]; landlord: { id: number } | null };
type Spot = { rank: number; of: number; message: string; card: { match_pct: number } };
type DeckCard = { listing_id: number; neighborhood: string; reasons: { feature: string; text: string }[] };
type Item = { id: string; title: string; run: (w: Windows, request: APIRequestContext, round: number) => Promise<void> };

let windows: Windows | undefined;

// --- Helpers ----------------------------------------------------------------------------------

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

const top = async (request: APIRequestContext) => (await json<{ top: Top }>(request, "/api/health")).top;

async function personaId(request: APIRequestContext, window: Role): Promise<number> {
  const body = await json<{ default: string }>(request, `/api/personas/${window}`);
  const match = /^user:(\d+)$/.exec(body.default);
  if (!match) throw new Error(`no user persona for ${window}: ${body.default}`);
  return Number(match[1]);
}

async function audienceId(request: APIRequestContext): Promise<number> {
  const id = (await top(request)).audience_user_id;
  if (!id) throw new Error("no audience profile");
  return id;
}

const status = (page: Page) => page.getByLabel("Demo status");
const actingAs = (page: Page) => page.getByRole("combobox", { name: "Acting as" });
const toasts = (page: Page) => page.getByRole("status", { name: "Notifications" });
const tab = (page: Page, name: RegExp) => page.getByRole("tab", { name });
// The card on top; a swiped card fading out is `inert` (DragCard) until it leaves the DOM.
const deckCard = (page: Page) => page.getByTestId("swipe-card").and(page.locator(":not([inert])"));
const learning = (page: Page) => page.getByRole("region", { name: "Learning from your swipes" });
const spotlight = (page: Page) => page.getByRole("region", { name: "Audience profile" });
const statusCard = (page: Page) => page.getByRole("article", { name: /^Your listing in / });
const queue = (page: Page) => page.getByRole("region", { name: /^Approval queue/ });
const account = (page: Page) => page.getByRole("region", { name: /Properties|Rentals|Management|Realty/ }).first();
const units = (page: Page) => page.getByRole("region", { name: /^Your units/ });
const unitRow = (page: Page, place: string) => units(page).getByRole("listitem").filter({ hasText: place });
const listingItem = (page: Page, place: string) => queue(page).getByRole("article", { name: new RegExp(`^Listing: ${place} · `) });
const subletterItem = (page: Page, name: string) => queue(page).getByRole("article", { name: new RegExp(`^Subletter for unit: ${name} for `) });
const live = (page: Page) => page.getByRole("region", { name: "Live controls" });
const clock = (page: Page) => page.getByRole("region", { name: "Demo clock" });

async function open(browser: Browser, role: Role): Promise<Page> {
  const width = role === "admin" ? 1280 : 640;
  const context = await browser.newContext({ reducedMotion: "reduce", viewport: { width, height: 1000 } });
  const page = await context.newPage();
  const stream = page.waitForResponse((r) => r.url().endsWith("/api/stream"));
  await page.goto(`/?role=${role}`);
  await stream;
  return page;
}

/** A within-2-s check from `at` (root section 2: an action in one window shows in the others). */
const within2s = (at: number) => ({ timeout: Math.max(1, 2_000 - (Date.now() - at)) });

async function shot(page: Page, round: number, name: string) {
  if (round !== 1) return;
  // From the top (sticky bars draw where the page is scrolled), once fades and slides have settled,
  // so the capture shows the steady state (no fixed sleep).
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished.catch(() => undefined))));
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
}

/** Load a preset from Demo Control with real clicks, then wait until every window has drawn the new
 * load (its top bar read carries the new reset generation and the scenario), with no reload. */
async function load(w: Windows, request: APIRequestContext, name: string) {
  const before = await top(request);
  const followed = ROLES.map((role) =>
    w[role].waitForResponse(
      async (r) => {
        if (!r.url().endsWith("/api/health") || r.status() !== 200) return false;
        try {
          const body = (await r.json()) as { top?: Top };
          return body.top?.scenario === name && body.top.generation !== before.generation;
        } catch {
          return false;
        }
      },
      { timeout: 20_000 },
    ),
  );
  const admin = w.admin;
  await tab(admin, /^Demo Control/).click();
  await admin.getByRole("combobox", { name: "Scenario" }).selectOption(name);
  await admin.getByRole("button", { name: "Load scenario" }).click();
  const answered = admin.waitForResponse((r) => r.url().endsWith("/api/admin/scenario") && r.request().method() === "POST", { timeout: 20_000 });
  await admin.getByRole("button", { name: "Yes, erase and load" }).click();
  const result = (await (await answered).json()) as Result;
  expect(result.ok, result.message).toBe(true);
  // Demo Control shows this load's "Loaded ..." (5 s), replacing the last one; checked right away.
  await expect(toasts(admin).getByText(/^Loaded /)).toHaveText([new RegExp(`^Loaded ${name} `)]);
  await Promise.all(followed);
  for (const role of ROLES) {
    const page = w[role];
    // The load starts a new story: the window drops the last item's tab, deal and room (S10).
    await expect.poll(() => [...new URL(page.url()).searchParams.keys()].filter((k) => ["tab", "match", "listing"].includes(k))).toEqual([]);
    await expect(status(page).getByText(name, { exact: true })).toBeVisible();
    await expect(page.getByText("Loading…")).toHaveCount(0);
    // The previous preset's toasts are gone from the role windows (S10 review round 1).
    if (role !== "admin") await expect(toasts(page)).toHaveText("");
  }
  // Each role window acts as the preset's suggested persona before the item clicks anything (a
  // scenario name alone can't tell two loads of one preset apart).
  for (const role of ["sublessor", "subletter", "landlord"] as const) {
    const menu = await json<{ default: string | null }>(request, `/api/personas/${role}`);
    if (menu.default) await expect(actingAs(w[role])).toHaveValue(menu.default);
  }
}

/** The audience profile with the form's demo values (Quinn: spring, $1,300, Kendall Square), as L3. */
async function createAudience(page: Page) {
  await expect(page.getByRole("heading", { name: "New audience profile" })).toBeVisible();
  await page.getByRole("button", { name: "Fill demo values" }).click();
  await page.getByRole("button", { name: "Create profile" }).click();
  await expect(page.getByText("School email verified")).toBeVisible();
  await expect(tab(page, /^Swipe/)).toBeVisible();
}

/** LIVE_BACKUP after L10: A likes the audience back (the audience liked A's room in its 8 swipes). */
async function liveBackupMatch(request: APIRequestContext) {
  const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const quinn = await audienceId(request);
  const liked = await post(request, `/api/listings/${pair.a_listing_id}/swipes`, { sublessor_id: pair.a_sublessor_id, subletter_id: quinn, liked: true });
  expect(liked.ok && liked.data.matched, liked.message).toBe(true);
  const match = (await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0];
  if (!match) throw new Error("no match for A");
  return { pair, quinn, match, room: await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`) };
}

async function reject(item: Locator, reason: string) {
  await item.getByLabel("Reason to reject").selectOption(reason);
  await item.getByRole("button", { name: "Reject" }).click();
}

async function dealWith(page: Page, name: string): Promise<Locator> {
  await tab(page, /^Matches/).click();
  const deal = page.getByRole("article", { name: new RegExp(`^Deal with ${name}`) });
  await expect(deal).toBeVisible();
  return deal;
}

// --- 16.1 Live run (LIVE) ---------------------------------------------------------------------

const L1: Item = {
  id: "L1",
  title: "Northline approves three openers and rejects the fourth; the rejected room is in no deck",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const page = w.landlord;
    await expect(page.getByRole("heading", { name: "Northline Properties" })).toBeVisible();
    await expect(queue(page).getByRole("heading", { name: "Approval queue (4)" })).toBeVisible();
    const places = ["Allston", "Jamaica Plain", "Somerville", "South End"];
    for (const place of places) await expect(listingItem(page, place)).toBeVisible();
    await expect(listingItem(page, "South End").getByText("From the sublessor: “Lease requires owner consent; not confirmed”")).toBeVisible();
    await shot(page, round, "l1-queue-640");
    for (const place of places.slice(0, 3)) {
      await listingItem(page, place).getByRole("button", { name: "Approve" }).click();
      await expect(listingItem(page, place)).toHaveCount(0);
    }
    await reject(listingItem(page, "South End"), "Lease doesn't allow subletting");
    await expect(toasts(page).getByText("Rejected: Lease doesn't allow subletting.")).toBeVisible();
    await expect(queue(page).getByText("No requests waiting")).toBeVisible();
    for (const place of places.slice(0, 3)) await expect(unitRow(page, place).getByText("Live", { exact: true })).toBeVisible();
    await expect(unitRow(page, "South End").getByText("Rejected by you")).toBeVisible();
    await shot(page, round, "l1-decided-640");
    // In no deck: a spring profile with the top budget (made through the API; L3 covers the form)
    // gets the approved Allston room and never Dev's.
    const northline = await personaId(request, "landlord");
    const unitsNow = await json<{ listing_id: number; neighborhood: string }[]>(request, `/api/landlords/${northline}/units`);
    const options = await json<{ periods: { key: string }[]; default_answers: Record<string, string> }>(request, "/api/form-options");
    const made = await post(request, "/api/audience", {
      display_name: "Jamie",
      email: "audience.demo@bu.edu",
      period_key: options.periods[0]?.key,
      budget: 2200,
      work_area: "kendall_square",
      answers: options.default_answers,
    });
    expect(made.ok, made.message).toBe(true);
    const deck = await json<{ cards: DeckCard[] }>(request, `/api/subletters/${await audienceId(request)}/deck`);
    const id = (place: string) => unitsNow.find((u) => u.neighborhood === place)?.listing_id;
    expect(deck.cards.some((c) => c.listing_id === id("Allston"))).toBe(true);
    expect(deck.cards.some((c) => c.listing_id === id("South End"))).toBe(false);
  },
};

const L1b: Item = {
  id: "L1b",
  title: "Northline's verification panel: deed on file, matched to the city property record",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const panel = account(w.landlord);
    await expect(panel.getByText("Ownership verified · deed + city record (simulated)")).toBeVisible();
    await expect(panel.getByText("Simulated check")).toBeVisible();
    await panel.getByText("How this account was verified").click();
    await expect(panel.getByText("Deed · northline_deed_SAMPLE.pdf")).toBeVisible();
    await expect(panel.getByRole("definition").filter({ hasText: /^RP-02120-014$/ })).toBeVisible();
    await expect(panel.getByRole("definition").filter({ hasText: /^Northline Properties LLC$/ })).toHaveCount(2);
    await expect(panel.getByText(/In production: deed or management agreement, matched against city property records/)).toBeVisible();
    await shot(w.landlord, round, "l1b-evidence-640");
  },
};

const L2: Item = {
  id: "L2",
  title: "a non-school email fails with 2 tries left; the school email passes",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const page = w.subletter;
    await expect(page.getByRole("heading", { name: "New audience profile" })).toBeVisible();
    await page.getByRole("button", { name: "Use a non-school email (shows the failed check)" }).click();
    await page.getByRole("button", { name: "Create profile" }).click();
    await expect(page.getByText("Simulated check failed: use a school email. 2 tries left.")).toBeVisible();
    await expect(page.getByRole("alert").filter({ hasText: "is not a school email" })).toBeVisible();
    await shot(page, round, "l2-failed-640");
    await page.getByRole("button", { name: "Check my school email" }).click();
    await expect(page.getByText("School email verified")).toBeVisible();
    const user = await json<{ verified: boolean; tries_left: number }>(request, `/api/users/${await audienceId(request)}`);
    expect(user.verified).toBe(true);
  },
};

const L3: Item = {
  id: "L3",
  title: "the form offers only the allowed values and creates the profile with is_audience",
  async run(w, request) {
    await load(w, request, "LIVE");
    const page = w.subletter;
    const options = await json<{ audience_names: string[]; budget: { min: number; max: number; step: number }; work_areas: { label: string }[] }>(
      request,
      "/api/form-options",
    );
    await expect(page.getByRole("group", { name: "First name" }).getByRole("radio")).toHaveCount(options.audience_names.length);
    for (const name of options.audience_names) await expect(page.getByRole("radio", { name, exact: true })).toBeAttached();
    await expect(page.getByRole("group", { name: "Co-op period" }).getByRole("radio")).toHaveCount(3);
    const slider = page.getByRole("slider", { name: "Max monthly budget" });
    await expect(slider).toHaveAttribute("min", String(options.budget.min));
    await expect(slider).toHaveAttribute("max", String(options.budget.max));
    await expect(slider).toHaveAttribute("step", String(options.budget.step));
    await expect(page.getByRole("combobox", { name: "Work area" }).locator("option")).toHaveText(options.work_areas.map((a) => a.label));
    for (const title of ["Bedtime", "Tidiness", "Guests", "Noise at home", "Smoking", "Pets"]) {
      await expect(page.getByRole("group", { name: title }).getByRole("radio")).not.toHaveCount(0);
    }
    await expect(page.getByText(/step-free/i)).toHaveCount(0);
    await expect(page.getByRole("textbox", { name: "First name" })).toHaveCount(0);
    await createAudience(page);
    const user = await json<{ is_audience: boolean }>(request, `/api/users/${await audienceId(request)}`);
    expect(user.is_audience).toBe(true);
  },
};

const L4: Item = {
  id: "L4",
  title: "the deck shows match %, 2-3 reasons, 1-2 watch-outs and Ranked by: hybrid model",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const page = w.subletter;
    await createAudience(page);
    await expect(deckCard(page).getByLabel(/^\d{1,3}% match$/)).toBeVisible();
    const reasons = deckCard(page).getByRole("list", { name: "Why it fits" }).getByRole("listitem");
    const watchouts = deckCard(page).getByRole("list", { name: "Watch out" }).getByRole("listitem");
    expect(await reasons.count()).toBeGreaterThanOrEqual(2);
    expect(await reasons.count()).toBeLessThanOrEqual(3);
    expect(await watchouts.count()).toBeGreaterThanOrEqual(1);
    expect(await watchouts.count()).toBeLessThanOrEqual(2);
    await expect(status(page).getByText("Ranked by: hybrid model")).toBeVisible();
    await expect(learning(page).getByText("Ranked by: hybrid model")).toBeVisible();
    await expect(deckCard(page).getByText(/^Synthetic/).first()).toBeVisible();
    await shot(page, round, "l4-deck-640");
  },
};

const L5: Item = {
  id: "L5",
  title: "each swipe grows the counter and the bar and re-orders the deck; a CF reason by swipe 8",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const page = w.subletter;
    await createAudience(page);
    const uid = await audienceId(request);
    const bar = learning(page).getByRole("progressbar", { name: "Weight of your swipe history" });
    let weight = 0;
    let reordered = 0;
    for (const [i, move] of [...LIVE_BACKUP_SWIPES].entries()) {
      const before = (await json<{ cards: DeckCard[] }>(request, `/api/subletters/${uid}/deck`)).cards.map((c) => c.listing_id);
      await expect(deckCard(page)).toHaveAttribute("data-listing-id", String(before[0]));
      if (move === "L") {
        await page.getByRole("button", { name: "♥ Like" }).click();
      } else {
        await page.getByRole("button", { name: "✕ Pass" }).click();
        await page.getByRole("button", { name: "✕ Pass" }).click(); // the reason is optional
      }
      await expect(learning(page).getByText(`Learning from your swipes: ${i + 1}`)).toBeVisible();
      await expect.poll(async () => Number(await bar.getAttribute("aria-valuenow"))).toBeGreaterThan(weight);
      weight = Number(await bar.getAttribute("aria-valuenow"));
      const after = (await json<{ cards: DeckCard[] }>(request, `/api/subletters/${uid}/deck`)).cards.map((c) => c.listing_id);
      if (JSON.stringify(before.slice(1)) !== JSON.stringify(after)) reordered += 1;
    }
    expect(reordered).toBeGreaterThanOrEqual(1);
    const deck = await json<{ cards: DeckCard[] }>(request, `/api/subletters/${uid}/deck`);
    expect(deck.cards.some((c) => c.reasons.some((r) => r.feature === "cf" && r.text.startsWith("Because you liked the room in")))).toBe(true);
    // Keep swiping until a card with the reason is on top (the runbook says the same).
    const cf = deckCard(page).getByText(/^Because you liked the room in /);
    for (let i = 0; i < 12 && (await cf.count()) === 0; i += 1) {
      const passed = await deckCard(page).getAttribute("data-listing-id");
      await page.getByRole("button", { name: "✕ Pass" }).click();
      await page.getByRole("button", { name: "✕ Pass" }).click();
      await expect(learning(page).getByText(`Learning from your swipes: ${9 + i}`)).toBeVisible();
      await expect(deckCard(page)).not.toHaveAttribute("data-listing-id", passed ?? ""); // the next card stands on top
    }
    await expect(cf).toBeVisible();
    await shot(page, round, "l5-cf-reason-640");
  },
};

const L5b: Item = {
  id: "L5b",
  title: "Around Boston: rooms elsewhere, unverified, with the fit label, the price check and the invite",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const page = w.subletter;
    await createAudience(page);
    await tab(page, /^Around Boston/).click();
    const headline = page.getByText(/^(\d+) more rooms elsewhere fit your dates and budget/);
    await expect(headline).toBeVisible();
    expect(Number(/^(\d+)/.exec((await headline.textContent()) ?? "")?.[1])).toBeGreaterThanOrEqual(5);
    const first = page.getByRole("article", { name: /^Room elsewhere in / }).first();
    await expect(first.getByText("Unverified · not on Roomr")).toBeVisible();
    await expect(first.getByText("Fit on dates, price and commute only")).toBeVisible();
    await expect(first.getByText(/^(Craigslist|.+ portal)$/).first()).toBeVisible();
    await expect(first.getByText(/Price check passed|possible scam|Price check: not enough/)).toBeVisible();
    await expect(first.getByText(/% match/)).toHaveCount(0);
    await first.getByRole("button", { name: "Ask them to join Roomr" }).click();
    await expect(first.getByText("Invite sent: we'll let you know if they join")).toBeVisible();
    await shot(page, round, "l5b-around-boston-640");
  },
};

const L6: Item = {
  id: "L6",
  title: "the ranking before/after swipes ranks the same rooms at 0 swipes and now, with each move",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const admin = w.admin;
    await expect(live(admin).getByText("Audience profile: Quinn · 8 swipes")).toBeVisible();
    await live(admin).getByRole("button", { name: "Show ranking before/after swipes" }).click();
    type Row = { listing_id: number; rank: number; other_rank: number };
    const ranking = await json<{ before: Row[]; now: Row[]; left_out: number }>(request, `/api/admin/ranking?user_id=${await audienceId(request)}`);
    await expect(live(admin).getByRole("list", { name: "At 0 swipes" }).getByRole("listitem")).toHaveCount(ranking.before.length);
    const now = live(admin).getByRole("list", { name: "Now, after 8 swipes" }).getByRole("listitem");
    await expect(now).toHaveCount(ranking.now.length);
    expect(ranking.now.some((r) => r.other_rank !== r.rank)).toBe(true);
    await expect(now.filter({ hasText: /was #\d+/ }).first()).toBeVisible();
    await expect(live(admin).getByText(`Both columns rank the rooms still in the deck. ${ranking.left_out} rooms already swiped are left out.`)).toBeVisible();
    await shot(admin, round, "l6-ranking-1280");
  },
};

const L7: Item = {
  id: "L7",
  title: "Pick contrast pair gives a 30-point gap and moves the sublessor and landlord windows to A's people within 2 s",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    await createAudience(w.subletter);
    const admin = w.admin;
    await expect(live(admin).getByRole("button", { name: "Pick contrast pair" })).toBeEnabled();
    const answered = admin.waitForResponse((r) => r.url().endsWith("/api/admin/contrast-pair") && r.request().method() === "POST");
    await live(admin).getByRole("button", { name: "Pick contrast pair" }).click();
    expect(((await (await answered).json()) as Result).ok).toBe(true);
    const at = Date.now();
    const people = await json<{ a_sublessor_id: number; a_listing_id: number }>(request, "/api/contrast-people");
    const aRoom = await json<ListingRow>(request, `/api/listings/${people.a_listing_id}`);
    await expect(actingAs(w.sublessor)).toHaveValue(`user:${people.a_sublessor_id}`, within2s(at));
    // A's landlord, read from A's room (not from the suggestion the pick itself sets).
    await expect(w.landlord.getByRole("heading", { name: aRoom.landlord_company })).toBeVisible(within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    expect(aRoom.landlord_company).not.toBe("Northline Properties"); // the openers' landlord, before the pick
    const summary = await json<{ summary: string; gap_points: number }>(request, "/api/admin/contrast");
    expect(summary.gap_points).toBeGreaterThanOrEqual(30);
    await expect(live(admin).getByRole("group", { name: "Contrast pair" }).getByText(summary.summary)).toBeVisible();
    await shot(admin, round, "l7-contrast-1280");
  },
};

const L8: Item = {
  id: "L8",
  title: "as A, the spotlight shows a high match %, a top rank and reasons",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
    const a = await json<Spot>(request, `/api/listings/${pair.a_listing_id}/spotlight`);
    const page = w.sublessor;
    const name = (await json<{ name: string }>(request, `/api/users/${pair.a_sublessor_id}`)).name;
    await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    await expect(spotlight(page).getByText(a.message)).toBeVisible();
    await expect(spotlight(page).getByLabel(`${a.card.match_pct}% match`)).toBeVisible();
    expect(a.rank).toBeLessThanOrEqual(Math.ceil(a.of / 2));
    expect(await spotlight(page).getByRole("list", { name: "Why it fits" }).getByRole("listitem").count()).toBeGreaterThanOrEqual(2);
    await shot(page, round, "l8-spotlight-a-640");
  },
};

const L9: Item = {
  id: "L9",
  title: "as B, the spotlight shows a low match % and rank with watch-outs; B's deck tops it",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const pair = await json<{ a_listing_id: number; b_listing_id: number }>(request, "/api/contrast-people");
    const a = await json<Spot>(request, `/api/listings/${pair.a_listing_id}/spotlight`);
    const b = await json<Spot>(request, `/api/listings/${pair.b_listing_id}/spotlight`);
    const page = w.sublessor;
    await expect(spotlight(page).getByText(a.message)).toBeVisible();
    await page.getByRole("button", { name: "View as weak match (B)" }).click();
    await expect(spotlight(page).getByText(b.message)).toBeVisible({ timeout: 2_000 });
    await expect(spotlight(page).getByLabel(`${b.card.match_pct}% match`)).toBeVisible();
    expect(a.card.match_pct - b.card.match_pct).toBeGreaterThanOrEqual(30);
    expect(b.rank).toBeGreaterThan(Math.floor(b.of / 2));
    expect(await spotlight(page).getByRole("list", { name: "Watch out" }).getByRole("listitem").count()).toBeGreaterThanOrEqual(1);
    const topPct = deckCard(page).getByLabel(/^\d{1,3}% match$/);
    await expect(topPct).toBeVisible();
    expect(Number.parseInt((await topPct.getAttribute("aria-label")) ?? "0", 10)).toBeGreaterThan(b.card.match_pct);
    await shot(page, round, "l9-spotlight-b-640");
  },
};

const L10: Item = {
  id: "L10",
  title: "A likes the audience profile: It's a match in both windows; chat both ways within 2 s",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
    const likers = await json<{ is_audience: boolean }[]>(request, `/api/listings/${pair.a_listing_id}/likes`);
    expect(likers.some((c) => c.is_audience)).toBe(true); // the audience liked A's room in its swipes
    const room = await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`);
    const aName = (await json<{ name: string }>(request, `/api/users/${pair.a_sublessor_id}`)).name;
    const { sublessor, subletter } = w;
    await expect(subletter.getByRole("heading", { name: "Quinn" })).toBeVisible();
    await spotlight(sublessor).getByRole("button", { name: "Swipe on this profile" }).click();
    const review = sublessor.getByRole("region", { name: "Reviewing Quinn" });
    await expect(review.getByText(/@/)).toHaveCount(0); // R-PRIV-01
    const at = Date.now();
    await review.getByRole("button", { name: "♥ Like" }).click();
    const overlay = sublessor.getByRole("dialog", { name: "It's a match!" });
    await expect(overlay).toBeVisible();
    const banner = subletter.getByRole("status").filter({ hasText: `It's a match! ${aName} liked you back for the room in ${room.neighborhood}.` });
    await expect(banner).toBeVisible(within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    await shot(sublessor, round, "l10-overlay-640");
    await overlay.getByRole("button", { name: "Open chat" }).click();
    await banner.getByRole("button", { name: "Open chat" }).click();
    await sublessor.getByRole("textbox", { name: "Message" }).fill("Hi Quinn! Want to see the room on a call?");
    await sublessor.getByRole("button", { name: "Send" }).click();
    let sent = Date.now();
    await expect(subletter.getByRole("list", { name: "Messages" }).getByText("Hi Quinn! Want to see the room on a call?")).toBeVisible(within2s(sent));
    expect(Date.now() - sent).toBeLessThanOrEqual(2_000);
    await subletter.getByRole("textbox", { name: "Message" }).fill("Yes please, tomorrow works.");
    await subletter.getByRole("button", { name: "Send" }).click();
    sent = Date.now();
    await expect(sublessor.getByRole("list", { name: "Messages" }).getByText("Yes please, tomorrow works.")).toBeVisible(within2s(sent));
    expect(Date.now() - sent).toBeLessThanOrEqual(2_000);
    await shot(subletter, round, "l10-chat-subletter-640");
  },
};

const L11: Item = {
  id: "L11",
  title: "A proposes the sublet and every roommate approves",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const { pair, room } = await liveBackupMatch(request); // L10 makes the match through the windows
    const deal = await dealWith(w.sublessor, "Quinn");
    await deal.getByRole("button", { name: "Propose sublet" }).click();
    await expect(toasts(w.sublessor).getByText("Proposed. Waiting for the roommates.")).toBeVisible();
    for (const name of room.roommates) {
      await deal.getByRole("button", { name: `Approve ${name}` }).click();
      await expect(deal.getByText(`${name}: approved`)).toBeVisible();
    }
    await expect(deal.getByText(`Waiting for ${room.landlord_company} to approve Quinn for your room`)).toBeVisible();
    expect((await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0]?.status).toBe("landlord_pending");
    await shot(w.sublessor, round, "l11-roommates-640");
  },
};

const L12: Item = {
  id: "L12",
  title: "A's landlord approves the audience: on hold, agreement, both sign, payment Held",
  async run(w, request, round) {
    await load(w, request, "LIVE_BACKUP");
    const { pair, match, room } = await liveBackupMatch(request);
    // L11 proposes and the roommates approve through the window.
    expect((await post(request, `/api/matches/${match.id}/propose`, { user_id: pair.a_sublessor_id })).ok).toBe(true);
    for (const r of (await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0]?.roommates ?? []) {
      expect((await post(request, `/api/roommate-approvals/${r.id}`, { approve: true })).ok).toBe(true);
    }
    const landlord = w.landlord;
    await expect(landlord.getByRole("heading", { name: room.landlord_company })).toBeVisible();
    const item = subletterItem(landlord, "Quinn");
    await expect(item).toBeVisible();
    await expect(item.getByText(/@/)).toHaveCount(0); // R-PRIV-01
    await item.getByRole("button", { name: "Approve" }).click();
    await expect(subletterItem(landlord, "Quinn")).toHaveCount(0);
    await expect(unitRow(landlord, room.neighborhood).filter({ hasText: "Quinn" }).getByText("On hold for an approved subletter")).toBeVisible();
    // A room on hold shows its deal without tabs (S6), within 2 s of the landlord's approval.
    await expect(statusCard(w.sublessor).getByText("On hold", { exact: true })).toBeVisible({ timeout: 2_000 });
    const mine = w.sublessor.getByRole("article", { name: /^Deal with Quinn/ });
    await mine.getByRole("button", { name: "Sign" }).click();
    await expect(toasts(w.sublessor).getByText("Signed. Waiting for the other side.")).toBeVisible();
    const theirs = await dealWith(w.subletter, "");
    await theirs.getByRole("button", { name: "Sign" }).click();
    await theirs.getByRole("button", { name: "Pay first month + deposit (simulated)" }).click();
    await expect(theirs.getByRole("list", { name: "Payments (simulated)" }).getByText("Held", { exact: true })).toHaveCount(2);
    await expect(theirs.getByText("Address (fictional)")).toBeVisible();
    await shot(w.subletter, round, "l12-held-640");
  },
};

const L13: Item = {
  id: "L13",
  title: "the model card shows the table and the learning curve; the dashboard counts the run",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    const admin = w.admin;
    await tab(admin, /^Model card/).click();
    const card = await json<{ curve_line: string; comparison: { label: string }[] }>(request, "/api/admin/model-card");
    await expect(admin.getByRole("table", { name: "Comparison table" }).getByRole("row")).toHaveCount(card.comparison.length + 1);
    await expect(admin.getByRole("figure", { name: /^Learning curve chart/ }).locator(".recharts-line")).toHaveCount(4);
    expect(await admin.getByTestId("curve-line").textContent()).toBe(card.curve_line);
    await shot(admin, round, "l13-model-card-1280");
    await tab(admin, /^Dashboard/).click();
    const signedUp = admin.getByRole("table", { name: "Funnel" }).getByRole("row", { name: /^Signed up / });
    await expect(signedUp.getByRole("cell").nth(2)).toHaveText("0"); // This run
    await createAudience(w.subletter);
    await expect(signedUp.getByRole("cell").nth(2)).toHaveText("1", { timeout: 2_000 });
    await expect(admin.getByRole("region", { name: "Market coverage" }).getByText("983", { exact: true })).toBeVisible();
    await shot(admin, round, "l13-dashboard-1280");
  },
};

const L14: Item = {
  id: "L14",
  title: "LIVE_BACKUP loads straight into the state after L7",
  async run(w, request, round) {
    await load(w, request, "LIVE");
    await load(w, request, "LIVE_BACKUP"); // the load from Demo Control is the line itself
    const admin = w.admin;
    await expect(live(admin).getByText("Audience profile: Quinn · 8 swipes")).toBeVisible();
    const summary = await json<{ summary: string; gap_points: number }>(request, "/api/admin/contrast");
    await expect(live(admin).getByRole("group", { name: "Contrast pair" }).getByText(summary.summary)).toBeVisible();
    const people = await json<{ a_sublessor_id: number }>(request, "/api/contrast-people");
    await expect(actingAs(w.sublessor)).toHaveValue(`user:${people.a_sublessor_id}`);
    await expect(w.sublessor.getByRole("button", { name: "View as strong match (A)" })).toHaveAttribute("aria-pressed", "true");
    await expect(w.subletter.getByRole("heading", { name: "Quinn" })).toBeVisible();
    await expect(learning(w.subletter).getByText("Learning from your swipes: 8")).toBeVisible();
    await shot(admin, round, "l14-live-backup-1280");
  },
};

// --- 16.2 Scripted rehearsal (MAIN) and failure presets ----------------------------------------

const M1: Item = {
  id: "M1",
  title: "MAIN end to end: listing, approval, top pick, match, chat, roommates, landlord, sign, pay, move-in, move-out, outcome",
  async run(w, request, round) {
    await load(w, request, "MAIN");
    const { sublessor, subletter, landlord, admin } = w;
    // Maya signs up and lists her room.
    await expect(sublessor.getByRole("heading", { name: "Sign up as a sublessor (Maya)" })).toBeVisible();
    await sublessor.getByRole("button", { name: "Fill demo values" }).click();
    await sublessor.getByRole("button", { name: "Sign up" }).click();
    await expect(sublessor.getByRole("heading", { name: "List your room" })).toBeVisible();
    await sublessor.getByRole("button", { name: "Fill demo values" }).click();
    await expect(sublessor.getByText(/^Suggested price \(advice only, you set the rent\):/)).toBeVisible();
    await sublessor.getByRole("button", { name: "Submit listing" }).click();
    await expect(statusCard(sublessor).getByText("Waiting for Northline Properties to approve your listing.")).toBeVisible();
    // Northline approves it: live in Maya's window within 2 s.
    const item = listingItem(landlord, "Mission Hill");
    await expect(item).toBeVisible({ timeout: 2_000 });
    await item.getByRole("button", { name: "Approve" }).click();
    const at = Date.now();
    await expect(statusCard(sublessor).getByText("Live", { exact: true })).toBeVisible(within2s(at));
    // Leo signs up; Maya's room is his top pick, and he likes it.
    await expect(subletter.getByRole("heading", { name: "Sign up as a subletter (Leo)" })).toBeVisible();
    await subletter.getByRole("button", { name: "Fill demo values" }).click();
    await subletter.getByRole("button", { name: "Sign up" }).click();
    await expect(subletter.getByText("School email verified")).toBeVisible();
    const maya = await personaId(request, "sublessor");
    const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
    await expect(deckCard(subletter)).toHaveAttribute("data-listing-id", String(listing.id));
    await expect(deckCard(subletter).getByText("Top pick today")).toBeVisible();
    await shot(subletter, round, "m1-top-pick-640");
    await subletter.getByRole("button", { name: "♥ Like" }).click();
    await expect(learning(subletter).getByText("Learning from your swipes: 1")).toBeVisible();
    // Maya likes Leo back from Likes you: It's a match.
    await expect(tab(sublessor, /^Likes you\s*1/)).toBeVisible({ timeout: 2_000 });
    await tab(sublessor, /^Likes you/).click();
    await sublessor.getByRole("button", { name: "Review Leo" }).click();
    await sublessor.getByRole("region", { name: "Reviewing Leo" }).getByRole("button", { name: "♥ Like" }).click();
    const overlay = sublessor.getByRole("dialog", { name: "It's a match!" });
    await expect(overlay).toBeVisible();
    await overlay.getByRole("button", { name: "Open chat" }).click();
    // Chat.
    await sublessor.getByRole("button", { name: "Fill demo values" }).click();
    await sublessor.getByRole("button", { name: "Send" }).click();
    const leoDeal = await dealWith(subletter, "Maya");
    await expect(subletter.getByRole("list", { name: "Messages" }).getByRole("listitem")).toHaveCount(1, { timeout: 2_000 });
    // Propose, roommates, landlord approves Leo.
    const deal = sublessor.getByRole("article", { name: /^Deal with Leo/ });
    await deal.getByRole("button", { name: "Propose sublet" }).click();
    for (const name of ["Priya", "Sam"]) {
      await deal.getByRole("button", { name: `Approve ${name}` }).click();
      await expect(deal.getByText(`${name}: approved`)).toBeVisible();
    }
    const leoItem = subletterItem(landlord, "Leo");
    await expect(leoItem).toBeVisible({ timeout: 2_000 });
    await leoItem.getByRole("button", { name: "Approve" }).click();
    await expect(statusCard(sublessor).getByText("On hold", { exact: true })).toBeVisible({ timeout: 2_000 });
    // Both sign; Leo pays: Held.
    await deal.getByRole("button", { name: "Sign" }).click();
    await expect(toasts(sublessor).getByText("Signed. Waiting for the other side.")).toBeVisible();
    await leoDeal.getByRole("button", { name: "Sign" }).click();
    await leoDeal.getByRole("button", { name: "Pay first month + deposit (simulated)" }).click();
    await expect(leoDeal.getByRole("list", { name: "Payments (simulated)" }).getByText("Held", { exact: true })).toHaveCount(2);
    // Move-in, then move-out, from the admin clock.
    await tab(admin, /^Demo Control/).click();
    await expect(clock(admin).getByRole("combobox", { name: "Deal" })).toBeVisible({ timeout: 2_000 });
    await clock(admin).getByRole("button", { name: "Jump to move-in" }).click();
    await expect(status(subletter).getByText("Sun, Jan 3, 9:00 AM")).toBeVisible({ timeout: 2_000 });
    await leoDeal.getByRole("button", { name: "Confirm move-in" }).click();
    await expect(toasts(subletter).getByText("Welcome home. The first month went to the sublessor.")).toBeVisible();
    const moveOut = clock(admin).getByRole("button", { name: "Jump to move-out" });
    await expect(moveOut).toBeEnabled({ timeout: 2_000 });
    await moveOut.click();
    await expect(status(sublessor).getByText("Wed, Jun 30, 9:00 AM")).toBeVisible({ timeout: 2_000 });
    await deal.getByRole("button", { name: "Room checked" }).click();
    await expect(toasts(sublessor).getByText("Room checked. The deposit went back to the subletter.")).toBeVisible();
    for (const [page, card] of [[sublessor, deal], [subletter, leoDeal]] as const) {
      await card.getByRole("group", { name: "Did it work out?" }).getByRole("button", { name: "Yes" }).click();
      await expect(toasts(page).getByText("Thanks for telling us.")).toBeVisible();
    }
    expect(((await json<MatchRow[]>(request, `/api/users/${maya}/matches`))[0] as MatchRow).status).toBe("completed");
    await shot(sublessor, round, "m1-completed-640");
    // The dashboard counted the run.
    await tab(admin, /^Dashboard/).click();
    const funnel = admin.getByRole("table", { name: "Funnel" });
    await expect(funnel.getByRole("row", { name: /^Signed up / }).getByRole("cell").nth(2)).toHaveText("2");
    await expect(funnel.getByRole("row", { name: /^Signed / }).filter({ hasNotText: "Signed up" }).getByRole("cell").nth(2)).toHaveText("1");
    await shot(admin, round, "m1-dashboard-1280");
  },
};

const F1: Item = {
  id: "F1",
  title: "Alex's email fails with 2 tries left and locks on the third failure",
  async run(w, request, round) {
    await load(w, request, "F1_STUDENT_FAIL");
    const page = w.subletter;
    await expect(page.getByRole("heading", { name: "Sign up as a subletter (Alex)" })).toBeVisible();
    await page.getByRole("button", { name: "Fill demo values" }).click();
    await page.getByRole("button", { name: "Sign up" }).click();
    await expect(page.getByText("Simulated check failed: use a school email. 2 tries left.")).toBeVisible();
    await page.getByRole("button", { name: "Check my school email" }).click();
    await expect(page.getByText("Simulated check failed: use a school email. 1 try left.")).toBeVisible();
    await page.getByRole("button", { name: "Check my school email" }).click();
    await expect(page.getByRole("alert").filter({ hasText: /locked/ })).toBeVisible();
    await expect(page.getByRole("button", { name: "Check my school email" })).toHaveCount(0);
    await shot(page, round, "f1-locked-640");
  },
};

const F2: Item = {
  id: "F2",
  title: "Northline rejects Maya's listing with a reason; Maya sees it; the room is in no deck",
  async run(w, request, round) {
    await load(w, request, "F2_LANDLORD_REJECTS_LISTING");
    const maya = await personaId(request, "sublessor");
    const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
    await reject(listingItem(w.landlord, "Mission Hill"), "Lease doesn't allow subletting");
    const at = Date.now();
    await expect(statusCard(w.sublessor).getByText("Northline Properties rejected your listing: Lease doesn't allow subletting.")).toBeVisible(within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    expect((await json<ListingRow>(request, `/api/listings/${listing.id}`)).status).toBe("rejected"); // only live rooms reach a deck
    await shot(w.sublessor, round, "f2-rejected-640");
  },
};

const F3: Item = {
  id: "F3",
  title: "+72 h: the reminder at 48 h, then the request expires; Maya is told; Leo sees the room is available again",
  async run(w, request, round) {
    await load(w, request, "F3_LANDLORD_TIMEOUT");
    const northline = await personaId(request, "landlord");
    const maya = await personaId(request, "sublessor");
    await expect(subletterItem(w.landlord, "Leo")).toBeVisible();
    const leoDeal = await dealWith(w.subletter, "Maya");
    await tab(w.admin, /^Demo Control/).click();
    await clock(w.admin).getByRole("button", { name: "+72 hours" }).click();
    await expect(toasts(w.admin).getByText(/1 reminder sent, 1 request expired/)).toBeVisible();
    const at = Date.now();
    await expect(leoDeal.getByText(/This room is available again/)).toBeVisible(within2s(at));
    await expect(subletterItem(w.landlord, "Leo")).toHaveCount(0, within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    type Note = { at: string; kind: string; text: string };
    const reminder = (await json<Note[]>(request, `/api/users/${northline}/notifications`)).find((n) => n.kind === "landlord_reminder_sent");
    expect(reminder?.at).toBe("2026-12-10T09:00:00"); // stamped at its due time, 48 h after the request
    const told = (await json<Note[]>(request, `/api/users/${maya}/notifications`)).filter((n) => n.at === "2026-12-11T09:00:00");
    expect(told.length).toBeGreaterThanOrEqual(1);
    await expect(statusCard(w.sublessor).getByText("Live", { exact: true })).toBeVisible();
    await shot(w.subletter, round, "f3-available-again-640");
  },
};

const F4: Item = {
  id: "F4",
  title: "Riley's listing shows both flag reasons and is in no deck; Confirm fraud removes it",
  async run(w, request, round) {
    await load(w, request, "F4_SCAM_LISTING");
    const riley = await personaId(request, "sublessor");
    const leo = await personaId(request, "subletter");
    const listing = (await json<ListingRow[]>(request, `/api/sublessors/${riley}/listings`))[0] as ListingRow;
    const deck = await json<{ cards: DeckCard[] }>(request, `/api/subletters/${leo}/deck`);
    expect(deck.cards.some((c) => c.listing_id === listing.id)).toBe(false);
    await tab(w.admin, /^Staff review/).click();
    const item = w.admin.getByRole("article", { name: /^Listing · item \d+$/ });
    await expect(item.getByText(/^Price is \d+% below the median/)).toBeVisible();
    await expect(item.getByText(/Asks for payment outside the platform \("Zelle"\)/)).toBeVisible();
    await shot(w.admin, round, "f4-staff-queue-1280");
    await item.getByRole("button", { name: "Confirm fraud" }).click();
    const at = Date.now();
    await expect(w.sublessor.getByText("Removed after a staff review.").first()).toBeVisible(within2s(at));
    expect((await json<ListingRow>(request, `/api/listings/${listing.id}`)).status).toBe("removed");
  },
};

const F5: Item = {
  id: "F5",
  title: "Riley sends the Zelle message: Leo sees the warning banner and a staff item opens",
  async run(w, request, round) {
    await load(w, request, "F5_SCAM_MESSAGE");
    const leoDeal = await dealWith(w.subletter, "Riley");
    await tab(w.admin, /^Staff review/).click();
    await expect(w.admin.getByRole("article", { name: /^Chat message · item/ })).toHaveCount(0);
    await dealWith(w.sublessor, "Leo");
    await w.sublessor.getByRole("button", { name: "Fill demo values" }).click();
    await expect(w.sublessor.getByRole("textbox", { name: "Message" })).toHaveValue("Zelle me the deposit to hold it");
    await w.sublessor.getByRole("button", { name: "Send" }).click();
    const at = Date.now();
    // In Leo's Matches tab, not his notification toast, which carries the same text (S4).
    await expect(w.subletter.getByRole("tabpanel", { name: "Matches" }).getByText("Only deposits paid here are protected. Never pay outside the platform.")).toBeVisible(within2s(at));
    await expect(w.admin.getByRole("article", { name: /^Chat message · item \d+$/ })).toBeVisible(within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    await expect(leoDeal).toBeVisible();
    await shot(w.subletter, round, "f5-warning-640");
  },
};

const F6: Item = {
  id: "F6",
  title: "Chris's listing can't go live under an unverified landlord; Quick Keys' account says why",
  async run(w, request, round) {
    await load(w, request, "F6_UNVERIFIED_LANDLORD");
    await expect(w.sublessor.getByRole("heading", { name: "Chris" })).toBeVisible();
    await expect(statusCard(w.sublessor).getByText("Can't go live: landlord account not verified.")).toBeVisible();
    const panel = account(w.landlord);
    await expect(w.landlord.getByRole("heading", { name: "Quick Keys Management" })).toBeVisible();
    await expect(
      panel.getByText("The document names Quick Keys Holdings LLC, but city records list Larkmoor Realty Trust LLC as the owner of parcel RP-02134-022."),
    ).toBeVisible();
    await shot(w.landlord, round, "f6-unverified-640");
  },
};

const F7: Item = {
  id: "F7",
  title: "a roommate rejects: the match is cancelled, Leo is back in his deck, Maya's room is live",
  async run(w, request, round) {
    await load(w, request, "F7_ROOMMATE_REJECTS");
    const leoDeal = await dealWith(w.subletter, "Maya");
    const deal = await dealWith(w.sublessor, "Leo");
    await deal.getByRole("button", { name: "Reject Priya" }).click();
    await expect(toasts(w.sublessor).getByText("Priya declined. The match is cancelled.")).toBeVisible();
    const at = Date.now();
    await expect(leoDeal.getByText(/The household declined this sublet\. Keep swiping/)).toBeVisible(within2s(at));
    await expect(statusCard(w.sublessor).getByText("Live", { exact: true })).toBeVisible();
    await tab(w.subletter, /^Swipe/).click();
    await expect(deckCard(w.subletter)).toBeVisible();
    await shot(w.sublessor, round, "f7-cancelled-640");
  },
};

const F8: Item = {
  id: "F8",
  title: "Jordan's proposal is refused (on hold); Northline's approval of Leo for his second room is refused",
  async run(w, request, round) {
    await load(w, request, "F8_DOUBLE_BOOKING");
    await expect(statusCard(w.sublessor).getByText("On hold", { exact: true })).toBeVisible();
    await w.sublessor.getByRole("button", { name: /Jordan · Mission Hill/ }).click();
    const deal = w.sublessor.getByRole("article", { name: /^Deal with Jordan/ });
    await deal.getByRole("button", { name: "Propose sublet" }).click();
    await expect(deal.getByRole("alert").filter({ hasText: "This room is on hold for another subletter." })).toBeVisible();
    await shot(w.sublessor, round, "f8-on-hold-640");
    const item = subletterItem(w.landlord, "Leo");
    await item.getByRole("button", { name: "Approve" }).click();
    await expect(item.getByRole("alert").getByText("This subletter already has an active sublet.")).toBeVisible();
    await expect(subletterItem(w.landlord, "Leo")).toBeVisible();
    await shot(w.landlord, round, "f8-refused-640");
  },
};

const F9: Item = {
  id: "F9",
  title: "Maya passes on Jordan: no match, no chat, and Jordan sees nothing",
  async run(w, request, round) {
    await load(w, request, "F9_ONE_SIDED");
    const maya = await personaId(request, "sublessor");
    const jordan = await personaId(request, "subletter");
    await tab(w.sublessor, /^Likes you\s*1/).click();
    await w.sublessor.getByRole("button", { name: "Review Jordan" }).click();
    const review = w.sublessor.getByRole("region", { name: "Reviewing Jordan" });
    await review.getByRole("button", { name: "✕ Pass" }).click();
    await review.getByRole("button", { name: "✕ Pass" }).click();
    await expect(w.sublessor.getByRole("heading", { name: "No likes yet" })).toBeVisible();
    expect(await json<unknown[]>(request, `/api/users/${maya}/matches`)).toHaveLength(0);
    await tab(w.subletter, /^Likes you/).click();
    await expect(w.subletter.getByRole("heading", { name: "No likes yet" })).toBeVisible();
    await tab(w.subletter, /^Matches/).click();
    await expect(w.subletter.getByRole("heading", { name: "No matches yet" })).toBeVisible();
    expect(await json<unknown[]>(request, `/api/users/${jordan}/matches`)).toHaveLength(0);
    await shot(w.subletter, round, "f9-jordan-nothing-640");
  },
};

const F10: Item = {
  id: "F10",
  title: "Taylor sees No rooms match yet, joins the waitlist; Add listing alerts Taylor",
  async run(w, request, round) {
    await load(w, request, "F10_NO_MATCHES");
    const page = w.subletter;
    await expect(page.getByRole("heading", { name: "No rooms match yet." })).toBeVisible();
    await expect(page.getByText("You can: Widen your budget · Pick a different work area or dates · Join the waitlist")).toBeVisible();
    await page.getByRole("button", { name: "Join waitlist" }).click();
    await expect(page.getByText("You're on the waitlist: we'll alert you here when a new room fits.")).toBeVisible();
    await tab(w.admin, /^Demo Control/).click();
    await w.admin.getByRole("button", { name: "Add listing", exact: true }).click();
    const at = Date.now();
    await expect(toasts(page).getByText(/West Medford/)).toBeVisible(within2s(at));
    expect(Date.now() - at).toBeLessThanOrEqual(2_000);
    await expect(deckCard(page).getByRole("heading", { name: "West Medford" })).toBeVisible();
    await shot(page, round, "f10-alert-640");
  },
};

const F11: Item = {
  id: "F11",
  title: "rules mode re-ranks Leo's deck under the rules label and the deck still works",
  async run(w, request, round) {
    await load(w, request, "F11_MODEL_OFF");
    const leo = await personaId(request, "subletter");
    const page = w.subletter;
    await expect(status(page).getByText("Ranked by: hybrid model")).toBeVisible();
    await tab(w.admin, /^Demo Control/).click();
    const switches = w.admin.getByRole("region", { name: "Switches" });
    await switches.getByText("rules (model unavailable)").click();
    const at = Date.now();
    await expect(status(page).getByText("Ranked by: rules (model unavailable)")).toBeVisible(within2s(at));
    const rules = await json<{ cards: DeckCard[] }>(request, `/api/subletters/${leo}/deck`);
    await expect(deckCard(page)).toHaveAccessibleName(`Swipe card: ${rules.cards[0]?.neighborhood}`, { timeout: 2_000 });
    await page.getByRole("button", { name: "♥ Like" }).click();
    await expect(learning(page).getByText("Learning from your swipes: 1")).toBeVisible();
    await expect(deckCard(page)).toBeVisible();
    await shot(page, round, "f11-rules-640");
  },
};

const F12: Item = {
  id: "F12",
  title: "Beacon Row's deed fails, the management agreement passes, Approve puts Hana's room in Leo's deck",
  async run(w, request, round) {
    await load(w, request, "F12_LANDLORD_OWNERSHIP");
    const leo = await personaId(request, "subletter");
    const hana = await personaId(request, "sublessor");
    const room = (await json<ListingRow[]>(request, `/api/sublessors/${hana}/listings`))[0] as ListingRow;
    const page = w.landlord;
    const panel = account(page);
    await expect(page.getByRole("heading", { name: "Beacon Row Realty" })).toBeVisible();
    await panel.getByRole("button", { name: "Fill demo values" }).click();
    await expect(panel.getByText("Attached:")).toContainText("deed_SAMPLE.svg");
    await panel.getByRole("button", { name: "Submit for verification" }).click();
    await expect(
      panel.getByText("The document names Beacon Row Realty, but city records list Elmwood Court Holdings LLC as the owner of parcel RP-02130-031."),
    ).toBeVisible();
    await expect(panel.getByText("Demo attempt 2 of 2: the management agreement")).toBeVisible();
    await panel.getByRole("button", { name: "Fill demo values" }).click();
    await expect(panel.getByText("Attached:")).toContainText("management_agreement_SAMPLE.svg");
    await panel.getByRole("button", { name: "Submit for verification" }).click();
    await expect(panel.getByText("Ownership verified · management agreement + city record (simulated)")).toBeVisible();
    const item = listingItem(page, "Jamaica Plain");
    await expect(item).toBeVisible();
    await item.getByRole("button", { name: "Approve" }).click();
    await expect(unitRow(page, "Jamaica Plain").getByText("Live", { exact: true })).toBeVisible();
    await shot(page, round, "f12-approved-640");
    await expect(statusCard(w.sublessor).getByText("Live", { exact: true })).toBeVisible({ timeout: 2_000 });
    await expect
      .poll(async () => (await json<{ cards: DeckCard[] }>(request, `/api/subletters/${leo}/deck`)).cards.some((c) => c.listing_id === room.id))
      .toBe(true);
    // In the subletter window: the card on top, or the first row of Up next (the card in view stays put).
    const arrived = w.subletter
      .getByRole("list", { name: "Up next" })
      .getByRole("listitem", { name: new RegExp(`^${room.neighborhood}, \\$${room.rent.toLocaleString("en-US")} a month`) })
      .or(deckCard(w.subletter).and(w.subletter.getByRole("article", { name: `Swipe card: ${room.neighborhood}` })));
    await expect(arrived.first()).toBeVisible({ timeout: 2_000 });
  },
};

const ITEMS: Item[] = [L1, L1b, L2, L3, L4, L5, L5b, L6, L7, L8, L9, L10, L11, L12, L13, L14, M1, F1, F2, F3, F4, F5, F6, F7, F8, F9, F10, F11, F12];

// --- The run: round 1 over every item, then round 2, one server -------------------------------

test.describe.configure({ timeout: 120_000 });

test.beforeAll(async ({ browser }) => {
  windows = {
    admin: await open(browser, "admin"),
    sublessor: await open(browser, "sublessor"),
    subletter: await open(browser, "subletter"),
    landlord: await open(browser, "landlord"),
  };
});

test.afterAll(async ({ request }) => {
  for (const page of Object.values(windows ?? {})) await page.context().close();
  windows = undefined;
  const reset = await request.post("/api/admin/scenario", { data: { name: "LIVE" }, timeout: 60_000 });
  expect(reset.ok()).toBe(true); // leave the shared e2e server as the other specs expect it
});

test("S10 the checklist covers every line in order", () => {
  expect(ITEMS.map((i) => i.id)).toEqual([
    "L1", "L1b", "L2", "L3", "L4", "L5", "L5b", "L6", "L7", "L8", "L9", "L10", "L11", "L12", "L13", "L14",
    "M1", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
  ]);
});

for (const round of ROUNDS) {
  for (const item of ITEMS) {
    test(`round ${round} · ${item.id} ${item.title}`, async ({ request }) => {
      if (!windows) throw new Error("the four windows are not open");
      await item.run(windows, request, round);
    });
  }
}
