import { expect, test, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S1 (web/CLAUDE.md section 11): presets load through the API, and the live stream is served to a
// browser as an event stream. The client's live refresh itself arrives in S4.
test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("S1 a preset loaded through the API shows in the window's top bar", async ({ page, request }) => {
  await loadPreset(request, "F9_ONE_SIDED");
  await page.goto("/?role=sublessor");
  await expect(page.getByLabel("Demo status").getByText("F9_ONE_SIDED", { exact: true })).toBeVisible();
});

test("S1 the browser receives the live stream's first change message", async ({ page }) => {
  await page.goto("/?role=admin");
  const first = await page.evaluate(
    () =>
      new Promise<{ scenario: string | null; initial: boolean }>((resolve, reject) => {
        const source = new EventSource("/api/stream");
        const timer = window.setTimeout(() => reject(new Error("no change message")), 5_000);
        source.addEventListener("change", (event) => {
          window.clearTimeout(timer);
          source.close();
          resolve(JSON.parse((event as MessageEvent<string>).data) as { scenario: string | null; initial: boolean });
        });
      }),
  );
  expect(first.initial).toBe(true);
  expect(first.scenario).not.toBeNull();
});

// Review round 2: a browser allows 6 connections per host for all its tabs, so the windows of one
// browser share one stream (a leader tab relays it). Six windows in one context still follow a
// preset load within 2 s, without a reload, and their requests still get answers.
test("S1 six windows in one browser share one live stream and follow a load within 2 s", async ({
  browser,
  request,
}) => {
  await loadPreset(request, "LIVE");
  const context = await browser.newContext({ reducedMotion: "reduce" });
  let streams = 0;
  context.on("request", (r) => {
    if (r.url().endsWith("/api/stream")) streams += 1;
  });
  const roles = ["subletter", "sublessor", "landlord", "admin", "subletter", "sublessor"];
  const pages: Page[] = [];
  for (const role of roles) {
    const page = await context.newPage();
    await page.goto(`/?role=${role}`);
    await expect(page.getByLabel("Demo status").getByText("LIVE", { exact: true })).toBeVisible();
    pages.push(page);
  }
  expect(streams).toBe(1);

  // Every window, measured from one moment: all six follow within 2 s of the load (review round 4).
  await loadPreset(request, "F10_NO_MATCHES");
  await Promise.all(
    pages.map((page) =>
      expect(page.getByLabel("Demo status").getByText("F10_NO_MATCHES", { exact: true })).toBeVisible({
        timeout: 2_000,
      }),
    ),
  );
  const [first, ...others] = pages;
  const status = await others[others.length - 1]?.evaluate(async () => (await fetch("/api/health")).status);
  expect(status).toBe(200);

  // The leader's window closes: another window takes over the stream and still follows.
  await first?.close();
  await loadPreset(request, "F9_ONE_SIDED");
  await Promise.all(
    others.map((page) =>
      expect(page.getByLabel("Demo status").getByText("F9_ONE_SIDED", { exact: true })).toBeVisible({
        timeout: 2_000,
      }),
    ),
  );
  expect(streams).toBe(2);
  await context.close();
});
