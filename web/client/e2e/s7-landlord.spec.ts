import { expect, test, type APIRequestContext, type Browser, type Locator, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S7 (web/CLAUDE.md sections 6.4 and 11): the landlord window through real clicks. L1 (approve three
// openers, reject the fourth with a reason; the rejected room is in no deck), L1b (Northline's
// verification evidence), L12 (approve the audience for A's unit -> on hold -> both sign -> pay ->
// "Held"), F2, F3 (the request expires on the clock), F6 (why Quick Keys is unverified), F8
// (Northline's refusal of a busy subletter) and F12 (fail, then pass, then approve -> live, in Leo's
// deck), with cross-window timing in both directions. Screenshots of every state go to
// test-results/screens/S7.
const SHOTS = "test-results/screens/S7";

type Result = { ok: boolean; message: string; next_step: string; data: Record<string, unknown> };
type Role = "landlord" | "sublessor" | "subletter";

async function open(browser: Browser, role: Role, query = "", width = 640): Promise<Page> {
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

type Unit = { listing_id: number; neighborhood: string; status: string; status_text: string; sublessor_name: string; deal: string | null };
type ListingRow = { id: number; neighborhood: string; rent: number; status: string; roommates: string[]; landlord_company: string };
type MatchRow = { id: number; status: string; listing_id: number; roommates: { id: number; name: string }[]; landlord: { id: number } | null };

const toasts = (page: Page) => page.getByRole("status", { name: "Notifications" });
const queue = (page: Page) => page.getByRole("region", { name: /^Approval queue/ });
const account = (page: Page) => page.getByRole("region", { name: /Properties|Rentals|Management|Realty/ }).first();
const units = (page: Page) => page.getByRole("region", { name: /^Your units/ });
const listingItem = (page: Page, place: string) => queue(page).getByRole("article", { name: new RegExp(`^Listing: ${place} · `) });
const subletterItem = (page: Page, name: string) => queue(page).getByRole("article", { name: new RegExp(`^Subletter for unit: ${name} for `) });
const unitRow = (page: Page, place: string) => units(page).getByRole("listitem").filter({ hasText: place });

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** Pick a reason and press Reject on one queue item. */
async function reject(item: Locator, reason: string) {
  await item.getByLabel("Reason to reject").selectOption(reason);
  await item.getByRole("button", { name: "Reject" }).click();
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("L1 L1b Northline approves three openers and rejects the fourth with a reason; its evidence is on file; the rejected room is in no deck", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const northline = await personaId(request, "landlord");
  const page = await open(browser, "landlord");
  await expect(page.getByRole("heading", { name: "Northline Properties" })).toBeVisible();
  await expect(queue(page).getByRole("heading", { name: "Approval queue (4)" })).toBeVisible();
  const places = ["Allston", "Jamaica Plain", "Somerville", "South End"];
  for (const place of places) await expect(listingItem(page, place)).toBeVisible();
  // A listing item: the tenant confirmation line (R-TRUST-05), lease, all three trust steps, the
  // Synthetic badge, its illustrative photo, due times and every reject reason.
  const ava = listingItem(page, "Allston");
  await expect(ava.getByText("Approving confirms Ava is your current tenant.")).toBeVisible();
  await expect(ava.getByText(/^Lease on file · lease ends /)).toBeVisible();
  await expect(ava.getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified.*Tenant confirmed by owner.*Student verified/);
  await expect(ava.getByText(/^Synthetic/).first()).toBeVisible();
  await expect(ava.getByText("Illustrative photo · not this room").first()).toBeVisible();
  await expect(ava.getByText(/^Requested .* · reminder .* · expires /)).toBeVisible();
  const reasons = await ava.getByLabel("Reason to reject").locator("option").allTextContents();
  expect(reasons).toEqual([
    "Pick a reason to reject",
    "Lease doesn't allow subletting",
    "Unit not available",
    "Subletter doesn't meet requirements",
    "Not a current tenant of this unit",
    "Other",
  ]);
  const dev = listingItem(page, "South End");
  await expect(dev.getByText("From the sublessor: “Lease requires owner consent; not confirmed”")).toBeVisible();
  await noHorizontalScroll(page);
  await page.screenshot({ path: `${SHOTS}/l1-queue-640.png`, fullPage: true });

  // L1b: Northline's own verification: deed on file, matched to the city record.
  const panel = account(page);
  await expect(panel.getByText("Ownership verified · deed + city record (simulated)")).toBeVisible();
  await expect(panel.getByText("Simulated check")).toBeVisible();
  await panel.getByText("How this account was verified").click();
  await expect(panel.getByText("Deed · northline_deed_SAMPLE.pdf")).toBeVisible();
  await expect(panel.getByRole("definition").filter({ hasText: /^RP-02120-014$/ })).toBeVisible();
  await expect(panel.getByRole("definition").filter({ hasText: /^Northline Properties LLC$/ })).toHaveCount(2); // on the deed and in the records
  await expect(panel.getByText(/In production: deed or management agreement, matched against city property records/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/l1b-evidence-640.png`, fullPage: true });

  // Rejecting without a reason is refused with the next step (R-UX-01); nothing changes.
  await dev.getByRole("button", { name: "Reject" }).click();
  await expect(dev.getByRole("alert").getByText("Pick a reason for the rejection.")).toBeVisible();
  await expect(dev.getByText("Choose one of the listed reasons.")).toBeVisible();

  for (const place of places.slice(0, 3)) {
    await listingItem(page, place).getByRole("button", { name: "Approve" }).click();
    await expect(listingItem(page, place)).toHaveCount(0);
  }
  await expect(toasts(page).getByText("Approved: the listing is live.").first()).toBeVisible();
  await reject(dev, "Lease doesn't allow subletting");
  await expect(toasts(page).getByText("Rejected: Lease doesn't allow subletting.")).toBeVisible();
  await expect(queue(page).getByRole("heading", { name: "Approval queue (0)" })).toBeVisible();
  await expect(queue(page).getByText("No requests waiting")).toBeVisible();
  for (const place of places.slice(0, 3)) await expect(unitRow(page, place).getByText("Live", { exact: true })).toBeVisible();
  await expect(unitRow(page, "South End").getByText("Rejected by you")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/l1-decided-640.png`, fullPage: true });

  // In no deck: a spring profile with the highest budget sees the approved Allston room, not Dev's.
  const unitsNow = await json<Unit[]>(request, `/api/landlords/${northline}/units`);
  const allston = unitsNow.find((u) => u.neighborhood === "Allston");
  const southEnd = unitsNow.find((u) => u.neighborhood === "South End");
  const options = await json<{ periods: { key: string }[] }>(request, "/api/form-options");
  const created = await post(request, "/api/audience", {
    display_name: "Jamie",
    email: "audience.demo@bu.edu",
    period_key: options.periods[0]?.key,
    budget: 2200,
    work_area: "kendall_square",
    answers: { bedtime: "11_to_1", cleanliness: "average", guests: "sometimes", noise: "some_noise", smoking: "no", pets: "none" },
  });
  expect(created.ok, created.message).toBe(true);
  const audience = (await json<{ top: { audience_user_id: number } }>(request, "/api/health")).top.audience_user_id;
  const deck = await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${audience}/deck`);
  expect(deck.cards.some((c) => c.listing_id === allston?.listing_id)).toBe(true);
  expect(deck.cards.some((c) => c.listing_id === southEnd?.listing_id)).toBe(false);
  await page.context().close();
});

test("L12 A's landlord approves the audience: the room goes on hold, both sign, payment shows Held; the request arrives within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const pair = await json<{ a_listing_id: number; a_sublessor_id: number }>(request, "/api/contrast-people");
  const quinn = (await json<{ top: { audience_user_id: number } }>(request, "/api/health")).top.audience_user_id;
  const liked = await post(request, `/api/listings/${pair.a_listing_id}/swipes`, { sublessor_id: pair.a_sublessor_id, subletter_id: quinn, liked: true });
  expect(liked.ok && liked.data.matched, liked.message).toBe(true);
  const room = await json<ListingRow>(request, `/api/listings/${pair.a_listing_id}`);
  const match = (await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0] as MatchRow;
  expect((await post(request, `/api/matches/${match.id}/propose`, { user_id: pair.a_sublessor_id })).ok).toBe(true);

  const landlord = await open(browser, "landlord");
  await expect(landlord.getByRole("heading", { name: room.landlord_company })).toBeVisible();
  await expect(subletterItem(landlord, "Quinn")).toHaveCount(0);
  // The roommates approve in the sublessor window; the request reaches the landlord within 2 s.
  const sublessor = await open(browser, "sublessor", `&tab=matches&match=${match.id}`);
  const deal = sublessor.getByRole("article", { name: /^Deal with Quinn/ });
  const roommates = (await json<MatchRow[]>(request, `/api/users/${pair.a_sublessor_id}/matches`))[0]?.roommates ?? [];
  const last = roommates.at(-1);
  if (!last) throw new Error("A's room has no roommates to approve");
  for (const r of roommates.slice(0, -1)) expect((await post(request, `/api/roommate-approvals/${r.id}`, { approve: true })).ok).toBe(true);
  await expect(deal.getByRole("button", { name: `Approve ${last.name}` })).toBeVisible();
  await deal.getByRole("button", { name: `Approve ${last.name}` }).click();
  const at = Date.now();
  const item = subletterItem(landlord, "Quinn");
  await expect(item).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);

  // R-PRIV-01: first name, school, badges, dates and coverage, answers, match date, roommates; no
  // email, budget, work area, commute or note.
  await expect(item.getByText(/^Their dates: .* · the sublet would run .*\(\d+% of their dates\)$/)).toBeVisible();
  await expect(item.getByRole("list", { name: "Their answers" }).getByRole("listitem")).toHaveCount(6);
  await expect(item.getByText(new RegExp(`roommates who approved: ${room.roommates.join(", ")}`))).toBeVisible();
  await expect(item.getByText("School email verified")).toBeVisible();
  await expect(item.getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified.*Tenant confirmed by owner.*Student verified: passed/);
  await expect(item.getByText(/@/)).toHaveCount(0);
  await expect(item.getByText(/budget|work area|commute|Kendall/i)).toHaveCount(0);
  await noHorizontalScroll(landlord);
  await landlord.screenshot({ path: `${SHOTS}/l12-subletter-item-640.png`, fullPage: true });

  await item.getByRole("button", { name: "Approve" }).click();
  await expect(toasts(landlord).getByText(/^Approved/).first()).toBeVisible();
  await expect(subletterItem(landlord, "Quinn")).toHaveCount(0);
  const unit = unitRow(landlord, room.neighborhood).filter({ hasText: "Quinn" });
  await expect(unit.getByText("On hold for an approved subletter")).toBeVisible();
  await expect(unit.getByText(/^Deal: Quinn · /)).toBeVisible();

  // Both sign, the subletter pays: "Held".
  await expect(deal.getByRole("button", { name: "Sign" })).toBeVisible({ timeout: 2_000 });
  await deal.getByRole("button", { name: "Sign" }).click();
  await expect(toasts(sublessor).getByText("Signed. Waiting for the other side.")).toBeVisible();
  const subletter = await open(browser, "subletter", `&tab=matches&match=${match.id}`);
  const theirs = subletter.getByRole("article", { name: /^Deal with / });
  await theirs.getByRole("button", { name: "Sign" }).click();
  await theirs.getByRole("button", { name: "Pay first month + deposit (simulated)" }).click();
  await expect(theirs.getByRole("list", { name: "Payments (simulated)" }).getByText("Held", { exact: true })).toHaveCount(2);
  await expect(unit.getByText(/^Deal: Quinn · /)).not.toHaveText(/Landlord approved/, { timeout: 2_000 });
  await landlord.screenshot({ path: `${SHOTS}/l12-on-hold-640.png`, fullPage: true });
  await subletter.screenshot({ path: `${SHOTS}/l12-held-subletter-640.png`, fullPage: true });
  await landlord.setViewportSize({ width: 1280, height: 1000 });
  await landlord.screenshot({ path: `${SHOTS}/l12-on-hold-1280.png`, fullPage: true });
  for (const p of [landlord, sublessor, subletter]) await p.context().close();
});

test("F2 Northline rejects Maya's listing with a reason: Maya sees it within 2 s and the room is in no deck", async ({ browser, request }) => {
  await loadPreset(request, "F2_LANDLORD_REJECTS_LISTING");
  const maya = await personaId(request, "sublessor");
  const listing = (await json<ListingRow[]>(request, `/api/sublessors/${maya}/listings`))[0] as ListingRow;
  const landlord = await open(browser, "landlord");
  const sublessor = await open(browser, "sublessor");
  const item = listingItem(landlord, "Mission Hill");
  await expect(item.getByText("Approving confirms Maya is your current tenant.")).toBeVisible();
  await expect(sublessor.getByRole("article", { name: /^Your listing in / }).getByText("Waiting for landlord")).toBeVisible();
  await landlord.screenshot({ path: `${SHOTS}/f2-queue-640.png`, fullPage: true });
  await reject(item, "Unit not available");
  const at = Date.now();
  const card = sublessor.getByRole("article", { name: /^Your listing in / });
  await expect(card.getByText("Rejected", { exact: true })).toBeVisible({ timeout: 2_000 });
  await expect(card.getByText(/Unit not available/).first()).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(unitRow(landlord, "Mission Hill").getByText("Rejected by you")).toBeVisible();
  const status = await json<ListingRow>(request, `/api/listings/${listing.id}`);
  expect(status.status).toBe("rejected"); // root 11.1: only live rooms are eligible for any deck
  await landlord.screenshot({ path: `${SHOTS}/f2-rejected-640.png`, fullPage: true });
  await sublessor.screenshot({ path: `${SHOTS}/f2-maya-sees-640.png`, fullPage: true });
  await landlord.context().close();
  await sublessor.context().close();
});

test("F3 Leo's request waits with its reminder and expiry; +72 h on the clock expires it and the room is live again", async ({ browser, request }) => {
  await loadPreset(request, "F3_LANDLORD_TIMEOUT");
  const page = await open(browser, "landlord");
  const item = subletterItem(page, "Leo");
  await expect(item).toBeVisible();
  await expect(item.getByText(/^Requested Tue, Dec 8, 9:00 AM · reminder Thu, Dec 10, 9:00 AM · expires Fri, Dec 11, 9:00 AM$/)).toBeVisible();
  await expect(unitRow(page, "Mission Hill").getByText(/^Deal: Leo · /)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f3-waiting-640.png`, fullPage: true });
  await expect(item.getByText("Reminder sent")).toHaveCount(0);
  // Nobody answers (demo_response none). At +48 h the reminder goes out; at +72 h the request expires.
  expect((await post(request, "/api/admin/clock/advance", { hours: 48 })).ok).toBe(true);
  await expect(item.getByText("Reminder sent")).toBeVisible({ timeout: 2_000 });
  await expect(item.getByText(/^Requested .* · reminder Thu, Dec 10, 9:00 AM \(sent\) · expires /)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f3-reminded-640.png`, fullPage: true });
  expect((await post(request, "/api/admin/clock/advance", { hours: 24 })).ok).toBe(true);
  const at = Date.now();
  await expect(subletterItem(page, "Leo")).toHaveCount(0, { timeout: 2_000 });
  await expect(unitRow(page, "Mission Hill").getByText("Live", { exact: true })).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(unitRow(page, "Mission Hill").getByText("No deal yet")).toBeVisible();
  await expect(page.getByLabel("Demo status").getByText("Fri, Dec 11, 9:00 AM")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f3-expired-640.png`, fullPage: true });
  await page.context().close();
});

test("F6 Quick Keys is unverified: the account says why (its deed names another owner) and Chris's listing is blocked", async ({ browser, request }) => {
  await loadPreset(request, "F6_UNVERIFIED_LANDLORD");
  const page = await open(browser, "landlord");
  const panel = account(page);
  await expect(page.getByRole("heading", { name: "Quick Keys Management" })).toBeVisible();
  await expect(panel.getByText("Ownership not verified")).toBeVisible();
  await expect(panel.getByText("Simulated check failed")).toBeVisible();
  await expect(
    panel.getByText("The document names Quick Keys Holdings LLC, but city records list Larkmoor Realty Trust LLC as the owner of parcel RP-02134-022."),
  ).toBeVisible();
  await expect(panel.getByText(/^Next: Upload a management agreement signed by Larkmoor Realty Trust LLC/)).toBeVisible();
  await expect(panel.getByText("1 listing is blocked until you verify. They come to your approval queue as soon as you pass.")).toBeVisible();
  await expect(panel.getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified.*failed/);
  await expect(panel.getByRole("button", { name: "Submit for verification" })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Fill demo values" })).toHaveCount(0); // F6 has no demo attempt
  await expect(queue(page).getByText("No requests waiting")).toBeVisible();
  await expect(unitRow(page, "Allston").getByText("Blocked: account not verified")).toBeVisible();
  await noHorizontalScroll(page);
  await page.screenshot({ path: `${SHOTS}/f6-unverified-640.png`, fullPage: true });
  await page.context().close();
});

test("F8 Northline's approval of Leo for his second room is refused: he already has an active sublet", async ({ browser, request }) => {
  await loadPreset(request, "F8_DOUBLE_BOOKING");
  const page = await open(browser, "landlord");
  const item = subletterItem(page, "Leo");
  await expect(item).toBeVisible();
  await item.getByRole("button", { name: "Approve" }).click();
  const refusal = item.getByRole("alert");
  await expect(refusal.getByText("This subletter already has an active sublet.")).toBeVisible();
  await expect(refusal.getByText("Reject this request with a reason; their other sublet is already approved.")).toBeVisible();
  await expect(subletterItem(page, "Leo")).toBeVisible(); // nothing changed: still waiting
  await page.screenshot({ path: `${SHOTS}/f8-refused-640.png`, fullPage: true });
  await page.context().close();
});

test("F12 Beacon Row: the sample deed fails with the mismatch; the management agreement passes; Approve puts Hana's room live in Leo's deck within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F12_LANDLORD_OWNERSHIP");
  const leo = await personaId(request, "subletter");
  const hana = await personaId(request, "sublessor");
  const room = (await json<ListingRow[]>(request, `/api/sublessors/${hana}/listings`))[0] as ListingRow;
  const page = await open(browser, "landlord");
  const panel = account(page);
  await expect(page.getByRole("heading", { name: "Beacon Row Realty" })).toBeVisible();
  await expect(panel.getByText("Ownership not verified")).toBeVisible();
  await expect(unitRow(page, "Jamaica Plain").getByText("Blocked: account not verified")).toBeVisible();
  await expect(queue(page).getByText("No requests waiting")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f12-start-640.png`, fullPage: true });

  // 1. The sample deed: fails with the mismatch reason.
  await panel.getByRole("button", { name: "Fill demo values" }).click();
  await expect(panel.getByText("Demo attempt 1 of 2: the deed")).toBeVisible();
  await expect(panel.getByText("Attached:")).toContainText("deed_SAMPLE.svg");
  await expect(panel.getByLabel("Owner name (as on the document)")).toHaveValue("Beacon Row Realty");
  await expect(panel.getByLabel("Parcel ID")).toHaveValue("RP-02130-031");
  await expect(panel.getByRole("radio", { name: "Deed" })).toBeChecked();
  await page.screenshot({ path: `${SHOTS}/f12-deed-filled-640.png`, fullPage: true });
  await panel.getByRole("button", { name: "Submit for verification" }).click();
  await expect(panel.getByText("Simulated check failed")).toBeVisible();
  await expect(
    panel.getByText("The document names Beacon Row Realty, but city records list Elmwood Court Holdings LLC as the owner of parcel RP-02130-031."),
  ).toBeVisible();
  await expect(panel.getByText("Deed · deed_SAMPLE.svg")).toBeVisible();
  await expect(panel.getByLabel("Owner name (as on the document)")).toHaveValue(""); // the form starts over
  await page.screenshot({ path: `${SHOTS}/f12-deed-failed-640.png`, fullPage: true });

  // 2. The management agreement signed by the record owner: passes; the badge turns green and the
  // blocked listing moves to the queue.
  await expect(panel.getByText("Demo attempt 2 of 2: the management agreement")).toBeVisible();
  await panel.getByRole("button", { name: "Fill demo values" }).click();
  await expect(panel.getByText("Attached:")).toContainText("management_agreement_SAMPLE.svg");
  await expect(panel.getByLabel("Owner name (as on the document)")).toHaveValue("Elmwood Court Holdings LLC");
  await expect(panel.getByRole("radio", { name: "Management agreement" })).toBeChecked();
  await panel.getByRole("button", { name: "Submit for verification" }).click();
  await expect(panel.getByText("Ownership verified · management agreement + city record (simulated)")).toBeVisible();
  await expect(panel.getByRole("button", { name: "Submit for verification" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified \(management agreement \+ city record\): passed/);
  const item = listingItem(page, "Jamaica Plain");
  await expect(item).toBeVisible();
  await expect(item.getByText("Approving confirms Hana is your current tenant.")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/f12-verified-640.png`, fullPage: true });

  // 3. Approve: live, and in Leo's deck in the subletter window within 2 s.
  const subletter = await open(browser, "subletter");
  await expect(subletter.getByRole("heading", { name: "Leo" })).toBeVisible();
  // Hana's room tops Leo's deck once live (S2). The card Leo is looking at stays in place (S5), so it
  // arrives as the first row of Up next, or as the card itself if the deck was empty.
  const arrived = subletter
    .getByRole("list", { name: "Up next" })
    .getByRole("listitem")
    .first()
    .and(subletter.getByRole("listitem", { name: new RegExp(`^${room.neighborhood}, \\$${room.rent.toLocaleString("en-US")} a month`) }))
    .or(subletter.getByTestId("swipe-card").and(subletter.getByRole("article", { name: `Swipe card: ${room.neighborhood}` })));
  await expect(arrived).toHaveCount(0);
  await item.getByRole("button", { name: "Approve" }).click();
  const at = Date.now();
  await expect(arrived.first()).toBeVisible({ timeout: 2_000 });
  expect(Date.now() - at).toBeLessThanOrEqual(2_000);
  await expect(unitRow(page, "Jamaica Plain").getByText("Live", { exact: true })).toBeVisible();
  const deck = await json<{ cards: { listing_id: number }[] }>(request, `/api/subletters/${leo}/deck`);
  expect(deck.cards.some((c) => c.listing_id === room.id)).toBe(true);
  await page.screenshot({ path: `${SHOTS}/f12-approved-640.png`, fullPage: true });
  await subletter.screenshot({ path: `${SHOTS}/f12-leo-deck-640.png`, fullPage: true });
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.screenshot({ path: `${SHOTS}/f12-approved-1280.png`, fullPage: true });
  await page.context().close();
  await subletter.context().close();
});
