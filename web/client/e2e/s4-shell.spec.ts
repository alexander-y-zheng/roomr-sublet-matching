import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S4 (web/CLAUDE.md section 11): the client shell. Four browser contexts, one per window; Demo
// Control loads a preset and the other three follow its scenario and suggested persona within 2 s,
// with no reload. Also: a pinned persona, notification toasts, Presenter zoom, the narrow layout,
// the Photo credits page, and screenshots of every state for the visual review.
const SHOTS = "test-results/screens/S4";
type WindowRole = "subletter" | "sublessor" | "landlord" | "admin";

/** A window, open the way the demo's windows are: with its live stream connected. (A stream's first
 * message carries no events, S1, so a toast for something done before the stream connected never
 * shows; on demo day the windows are open long before anyone acts.) */
async function open(browser: Browser, role: WindowRole, width: number): Promise<Page> {
  const context = await browser.newContext({ reducedMotion: "reduce", viewport: { width, height: 900 } });
  const page = await context.newPage();
  const stream = page.waitForResponse((r) => r.url().endsWith("/api/stream"));
  await page.goto(`/?role=${role}`);
  await stream;
  return page;
}

const status = (page: Page) => page.getByLabel("Demo status");
const actingAs = (page: Page) => page.getByRole("combobox", { name: "Acting as" });

async function suggested(request: APIRequestContext, role: WindowRole): Promise<{ value: string; label: string }> {
  const body = (await (await request.get(`/api/personas/${role}`)).json()) as {
    default: string;
    options: { value: string; label: string }[];
  };
  const option = body.options.find((o) => o.value === body.default);
  if (!option) throw new Error(`no default persona for ${role}`);
  return option;
}

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("S4 four windows follow a preset loaded from Demo Control within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const admin = await open(browser, "admin", 1280);
  const others = {
    subletter: await open(browser, "subletter", 640),
    sublessor: await open(browser, "sublessor", 640),
    landlord: await open(browser, "landlord", 640),
  };
  for (const page of [admin, ...Object.values(others)]) {
    await expect(status(page).getByText("LIVE", { exact: true })).toBeVisible();
  }
  await expect(actingAs(others.subletter)).toHaveValue("new_audience");
  await expect(actingAs(others.landlord)).toHaveValue((await suggested(request, "landlord")).value);
  for (const [role, page] of Object.entries(others)) await page.screenshot({ path: `${SHOTS}/${role}-640-live.png`, fullPage: true });

  await admin.getByRole("combobox", { name: "Scenario" }).selectOption("F3_LANDLORD_TIMEOUT");
  await admin.getByRole("button", { name: "Load scenario" }).click();
  await admin.screenshot({ path: `${SHOTS}/admin-1280-confirm.png`, fullPage: true });
  // The 2 s start when the load's POST answers (the load is done), not when Demo Control's own
  // window has followed it (review round 1).
  const answered = admin.waitForResponse((r) => r.url().endsWith("/api/admin/scenario") && r.request().method() === "POST", {
    timeout: 15_000,
  });
  await admin.getByRole("button", { name: "Yes, erase and load" }).click();
  expect((await (await answered).json()) as { ok: boolean }).toMatchObject({ ok: true });
  const loadedAt = Date.now();

  const expected = {
    subletter: await suggested(request, "subletter"),
    sublessor: await suggested(request, "sublessor"),
    landlord: await suggested(request, "landlord"),
  };
  expect(expected.subletter.label).toBe("Leo · Drexel University");
  expect(expected.sublessor.label).toBe("Maya · Mission Hill");
  expect(expected.landlord.label).toBe("Nadia · Northline Properties");
  await Promise.all(
    Object.entries(others).map(async ([role, page]) => {
      const want = expected[role as keyof typeof expected];
      const left = () => Math.max(1, 2_000 - (Date.now() - loadedAt));
      await expect(status(page).getByText("F3_LANDLORD_TIMEOUT", { exact: true })).toBeVisible({ timeout: left() });
      await expect(actingAs(page)).toHaveValue(want.value, { timeout: left() });
      await expect(page.getByRole("heading", { name: want.label.split(" · ")[0] })).toBeVisible({ timeout: left() });
    }),
  );
  expect(Date.now() - loadedAt).toBeLessThanOrEqual(2_000);
  await expect(status(admin).getByText("F3_LANDLORD_TIMEOUT", { exact: true })).toBeVisible({ timeout: 2_000 });
  // A load sends several reset messages (S1); after the last one no window is left blank or
  // loading (review round 3; the deterministic check is the unit test on later reset messages).
  for (const page of [admin, ...Object.values(others)]) {
    await expect(page.getByText("Loading…")).toHaveCount(0);
    await expect(status(page).getByText("F3_LANDLORD_TIMEOUT", { exact: true })).toBeVisible();
  }
  await expect(admin.getByRole("combobox", { name: "Scenario" })).toHaveValue("F3_LANDLORD_TIMEOUT");
  for (const [role, page] of Object.entries(others)) {
    await expect(page.getByRole("heading", { name: expected[role as keyof typeof expected].label.split(" · ")[0] })).toBeVisible();
  }

  await admin.screenshot({ path: `${SHOTS}/admin-1280-loaded.png`, fullPage: true });
  for (const [role, page] of Object.entries(others)) {
    await page.screenshot({ path: `${SHOTS}/${role}-640-f3.png`, fullPage: true });
    await noHorizontalScroll(page);
  }
  for (const page of [admin, ...Object.values(others)]) await page.context().close();
});

test("S4 a pinned persona survives a reload and follows the next scenario load", async ({ browser, request }) => {
  await loadPreset(request, "F3_LANDLORD_TIMEOUT");
  const landlord = await open(browser, "landlord", 640);
  await actingAs(landlord).selectOption({ label: "Dana · Harbor Gate Rentals" });
  await expect(landlord.getByRole("heading", { name: "Dana" })).toBeVisible();
  expect(new URL(landlord.url()).searchParams.get("as")).toMatch(/^user:\d+$/);
  await landlord.reload();
  await expect(actingAs(landlord)).toHaveValue(new URL(landlord.url()).searchParams.get("as") ?? "");
  await expect(landlord.getByRole("heading", { name: "Dana" })).toBeVisible();

  await loadPreset(request, "F2_LANDLORD_REJECTS_LISTING");
  await expect(landlord.getByRole("heading", { name: "Nadia" })).toBeVisible({ timeout: 2_000 });
  await expect(actingAs(landlord)).toHaveValue((await suggested(request, "landlord")).value);
  expect(new URL(landlord.url()).searchParams.get("as")).toBeNull();
  await landlord.context().close();
});

test("S4 a notification for the acting persona slides in as a toast within 2 s", async ({ browser, request }) => {
  await loadPreset(request, "F3_LANDLORD_TIMEOUT");
  const sublessor = await open(browser, "sublessor", 640);
  const maya = await suggested(request, "sublessor");
  await expect(sublessor.getByRole("heading", { name: "Maya" })).toBeVisible();
  const mayaId = Number(maya.value.replace("user:", ""));
  // The live stream reports a load as reset messages, its last one when the scenario is recorded,
  // and never toasts them (S1). An action within one poll (0.4 s) of the load's end is folded into
  // that last reset message, so first move the clock an hour and wait until the window shows it:
  // the stream has then caught up with the load.
  await request.post("/api/admin/clock/advance", { data: { hours: 1 } });
  await expect(status(sublessor).getByText("Tue, Dec 8, 10:00 AM")).toBeVisible();
  const before = (await (await request.get(`/api/users/${mayaId}/notifications`)).json()) as { id: number }[];

  // Another window acts (Demo Control's clock, 72 hours in all: the landlord's request times out, F3).
  const advanced = await request.post("/api/admin/clock/advance", { data: { hours: 71 } });
  const advancedAt = Date.now();
  expect(((await advanced.json()) as { ok: boolean }).ok).toBe(true);
  const after = (await (await request.get(`/api/users/${mayaId}/notifications`)).json()) as { id: number; text: string }[];
  const fresh = after.filter((n) => !before.some((b) => b.id === n.id));
  expect(fresh.length).toBeGreaterThan(0);
  const newest = fresh[0];
  if (!newest) throw new Error("no new notification");

  const toasts = sublessor.getByRole("status", { name: "Notifications" });
  await expect(toasts.getByText(newest.text)).toBeVisible({ timeout: Math.max(1, 2_000 - (Date.now() - advancedAt)) });
  await expect(sublessor.getByRole("button", { name: `Notifications, ${fresh.length} new` })).toBeVisible();
  // The toast sits below the top bar, never over Acting as, the bell or Presenter zoom (review round 1).
  const toast = toasts.getByText(newest.text);
  const barBottom = await sublessor.getByRole("banner").evaluate((el) => el.getBoundingClientRect().bottom);
  const toastTop = await toast.evaluate((el) => el.getBoundingClientRect().top);
  expect(toastTop).toBeGreaterThanOrEqual(barBottom);
  await expect.poll(() => toast.evaluate((el) => getComputedStyle(el.closest("[class~=toast]") ?? el).opacity)).toBe("1");
  await sublessor.screenshot({ path: `${SHOTS}/sublessor-640-toast.png`, fullPage: true });
  await sublessor.getByRole("button", { name: /^Notifications, \d+ new$/ }).click();
  const panel = sublessor.getByRole("dialog", { name: "Notifications" });
  await expect(panel.getByText(newest.text)).toBeVisible();
  await expect(toasts.getByText(newest.text)).toBeHidden(); // opening the bell clears the toasts (review round 2)
  await sublessor.screenshot({ path: `${SHOTS}/sublessor-640-bell.png`, fullPage: true });
  await sublessor.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(sublessor.getByRole("button", { name: "Notifications", exact: true })).toBeVisible();
  await sublessor.context().close();
});

test("S4 the sublessor window's A/B buttons, and a contrast pick moves it back to A", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const sublessor = await open(browser, "sublessor", 640);
  const strong = sublessor.getByRole("button", { name: "View as strong match (A)" });
  const weak = sublessor.getByRole("button", { name: "View as weak match (B)" });
  await expect(strong).toHaveAttribute("aria-pressed", "true");
  const a = await actingAs(sublessor).inputValue();
  await weak.click();
  await expect(weak).toHaveAttribute("aria-pressed", "true");
  await expect(actingAs(sublessor)).not.toHaveValue(a);
  await sublessor.screenshot({ path: `${SHOTS}/sublessor-640-view-b.png`, fullPage: true });

  const audience = (await (await request.get("/api/health")).json()) as { top: { audience_user_id: number } };
  const picked = await request.post("/api/admin/contrast-pair", { data: { subletter_id: audience.top.audience_user_id } });
  expect(((await picked.json()) as { ok: boolean }).ok).toBe(true);
  await expect(actingAs(sublessor)).toHaveValue(a, { timeout: 2_000 });
  await expect(strong).toHaveAttribute("aria-pressed", "true");
  await sublessor.context().close();
});

test("S4 Presenter zoom scales every window and the narrow layout never scrolls sideways", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  for (const role of ["subletter", "sublessor", "landlord", "admin"] as const) {
    const page = await open(browser, role, 640);
    await expect(status(page).getByText("LIVE_BACKUP", { exact: true })).toBeVisible();
    await noHorizontalScroll(page);
    await page.getByRole("button", { name: "Presenter zoom" }).click();
    await expect(page.locator("html")).toHaveClass(/presenter-zoom/);
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).fontSize)).toBe("20px");
    await noHorizontalScroll(page);
    await page.screenshot({ path: `${SHOTS}/${role}-640-zoom.png`, fullPage: true });
    await page.reload(); // kept in this window's URL
    await expect(page.locator("html")).toHaveClass(/presenter-zoom/);
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.getByRole("button", { name: "Presenter zoom" }).click();
    await expect(page.locator("html")).not.toHaveClass(/presenter-zoom/);
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).fontSize)).toBe("16px");
    await page.screenshot({ path: `${SHOTS}/${role}-1280.png`, fullPage: true });
    await page.context().close();
  }
});

test("S4 the footer opens Photo credits; the design sheet shows every component", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  for (const width of [640, 1280]) {
    const page = await open(browser, "subletter", width);
    await page.getByRole("link", { name: "Photo credits" }).click();
    await expect(page.getByRole("heading", { name: "Photo credits" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Source page" }).first()).toBeVisible();
    expect(new URL(page.url()).searchParams.get("role")).toBe("subletter");
    await noHorizontalScroll(page);
    await page.screenshot({ path: `${SHOTS}/credits-${width}.png` });
    await page.getByRole("link", { name: "Back to the window" }).click();
    await expect(page.getByRole("combobox", { name: "Acting as" })).toBeVisible();

    await page.goto("/?role=subletter&page=design");
    await expect(page.getByRole("heading", { name: "Roomr design sheet" })).toBeVisible();
    const photo = page.getByRole("img", { name: "Illustrative photo · not this room" }).first();
    await expect(photo).toBeVisible();
    await expect.poll(() => photo.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    // A full-page capture draws a sticky top bar mid-page, so the sheet's captures pin it to the top.
    await page.addStyleTag({ content: ".topbar { position: static !important; }" });
    await page.getByRole("button", { name: "Chain of trust. Owner verified: passed; Tenant confirmed by owner: not yet; Student verified: failed. Show details" }).click();
    const popover = page.getByRole("dialog", { name: "Chain of trust" });
    await expect(popover).toBeVisible();
    await expect(popover.getByText("Simulated check")).toBeVisible();
    await popover.screenshot({ path: `${SHOTS}/trust-popover-${width}.png` });
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Show a notification toast" }).click();
    await expect(page.getByRole("status", { name: "Notifications" }).getByText("Northline approved your listing")).toBeVisible();
    await noHorizontalScroll(page);
    await page.screenshot({ path: `${SHOTS}/design-sheet-${width}.png`, fullPage: true });
    await page.context().close();
  }
});
