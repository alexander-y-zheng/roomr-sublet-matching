import { expect, test } from "@playwright/test";

// S0 acceptance (web/CLAUDE.md section 11): the API serves the built client and the admin
// window's top bar shows the scenario the server was started with (LIVE).
test("S0 admin window shows the top bar with the scenario name", async ({ page }) => {
  await page.goto("/?role=admin");
  await expect(page.getByText("Roomr", { exact: true })).toBeVisible();
  // The role pill, and since S8 the admin window's first tab.
  await expect(page.getByText("Demo Control", { exact: true })).toHaveCount(2);
  await expect(page.getByText("Demo Control", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("tab", { name: "Demo Control" })).toBeVisible();
  const status = page.getByLabel("Demo status");
  await expect(status.getByText("Scenario", { exact: true })).toBeVisible();
  await expect(status.getByText("LIVE", { exact: true })).toBeVisible();
  await expect(status.getByText("Ranked by: hybrid model")).toBeVisible();
  await page.screenshot({ path: "test-results/screens/S0/admin-1280.png", fullPage: true });
});

test("S0 top bar fits a 640 px window", async ({ page }) => {
  await page.setViewportSize({ width: 640, height: 900 });
  for (const role of ["subletter", "sublessor", "landlord"]) {
    await page.goto(`/?role=${role}`);
    await expect(page.getByLabel("Demo status").getByText("LIVE", { exact: true })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    await page.screenshot({ path: `test-results/screens/S0/${role}-640.png`, fullPage: true });
  }
});

test("S0 no role offers the four windows", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Demo Control" })).toHaveAttribute("href", "/?role=admin");
  await page.screenshot({ path: "test-results/screens/S0/picker-1280.png", fullPage: true });
});
