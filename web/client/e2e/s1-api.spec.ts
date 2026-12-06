import { expect, test } from "@playwright/test";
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
