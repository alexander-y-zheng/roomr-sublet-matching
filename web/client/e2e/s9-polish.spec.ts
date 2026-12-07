import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { loadPreset } from "./helpers";

// S9 (web/CLAUDE.md 5.3 and 11): motion and polish. Presenter zoom at 640 px in every window with no
// sideways scroll and nothing cut off at the right edge; a keyboard-only walk through every window
// with a visible focus ring on every stop; swipe results in the aria-live region; the trust chain's
// light-up and the before/after ranking's open animation with motion on; and the swipe-to-next-card
// round trip, measured with motion on (the numbers are printed and attached as S9-swipe.json; TRACE logs them).
// Screenshots of every state go to test-results/screens/S9 for the visual review.
const SHOTS = "test-results/screens/S9";

type Role = "admin" | "landlord" | "sublessor" | "subletter";
type Result = { ok: boolean; message: string; data: Record<string, unknown> };

async function open(
  browser: Browser,
  role: Role,
  query = "",
  { width = 640, motion = "reduce" }: { width?: number; motion?: "reduce" | "no-preference" } = {},
): Promise<Page> {
  const context = await browser.newContext({ reducedMotion: motion, viewport: { width, height: 1000 } });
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

/** A live audience profile with the default answers (spring, $1,300, Kendall Square), as L3 makes. */
async function createAudience(request: APIRequestContext): Promise<void> {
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
}

/** Nothing runs off the right edge: no sideways page scroll, and no element (outside a box that clips
 * it on purpose, such as the Up next strip) ends past the window's width. */
async function fitsWidth(page: Page, what: string) {
  const report = await page.evaluate(() => {
    const width = window.innerWidth;
    const out: string[] = [];
    if (document.documentElement.scrollWidth > width) out.push(`page scrolls sideways (${document.documentElement.scrollWidth} > ${width})`);
    for (const el of document.body.querySelectorAll<HTMLElement>("*")) {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.right <= width + 1 || el.closest(".visually-hidden, [inert], .toasts")) continue;
      let clipped = false;
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const style = getComputedStyle(p);
        if (style.overflowX !== "visible" && p.getBoundingClientRect().right <= width + 1) {
          clipped = true;
          break;
        }
      }
      if (!clipped) out.push(`${el.tagName.toLowerCase()}.${el.className} "${(el.textContent ?? "").trim().slice(0, 40)}" ends at ${Math.round(rect.right)}`);
    }
    return out.slice(0, 8);
  });
  expect(report, what).toEqual([]);
}

/** Two shots per state: the first screen as the room sees it (`<name>.png`), and the whole page
 * (`<name>-full.png`; sticky bars repeat over the content there, an artifact of full-page capture). */
async function shoot(page: Page, name: string) {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.screenshot({ path: `${SHOTS}/${name}-full.png`, fullPage: true });
}

test.afterAll(async ({ request }) => {
  await loadPreset(request, "LIVE"); // leave the shared e2e server as the other specs expect it
});

test("S9 Presenter zoom on a 640 px window: every window and tab fits the width and stays readable", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  const tabs: Record<Role, string[]> = {
    subletter: ["swipe", "likes", "matches", "around"],
    sublessor: ["swipe", "likes", "matches"],
    landlord: [""],
    admin: ["control", "review", "dashboard", "model"],
  };
  for (const role of ["subletter", "sublessor", "landlord", "admin"] as Role[]) {
    const page = await open(browser, role, "&zoom=1");
    await expect(page.locator("html")).toHaveClass(/presenter-zoom/);
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).fontSize)).toBe("20px");
    for (const tab of tabs[role]) {
      if (tab) await page.getByRole("tab", { name: new RegExp(`^${{ swipe: role === "sublessor" ? "Swipe subletters" : "Swipe", likes: "Likes you", matches: "Matches", around: "Around Boston", control: "Demo Control", review: "Staff review", dashboard: "Dashboard", model: "Model card" }[tab]}`) }).click();
      await expect(page.getByRole("main").getByRole("heading").first()).toBeVisible();
      if (role === "landlord") await expect(page.getByText(/^Ownership verified/).first()).toBeVisible(); // the account panel has loaded
      if (role === "subletter" && tab === "swipe") {
        // The swipe card reads from the back row at zoom: the match % at least 64 px * 1.25.
        const pct = page.getByTestId("swipe-card").getByLabel(/^\d{1,3}% match$/).getByText(/^\d{1,3}%$/);
        await expect(pct).toBeVisible();
        expect(Number.parseFloat(await pct.evaluate((el) => getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(80);
        await expect(page.getByTestId("upnext-strip")).toBeVisible(); // the queue's moves are in view above the card
        // L4 at first view, zoomed: the match % and the photo's illustrative label stand above the sticky
        // ✕ Pass / ♥ Like bar, without scrolling (S9 review round 1).
        const bar = await page.getByRole("button", { name: "♥ Like" }).boundingBox();
        const pctBox = await pct.boundingBox();
        const label = await page.getByTestId("swipe-card").getByText("Illustrative photo · not this room").first().boundingBox();
        expect(pctBox && bar && pctBox.y + pctBox.height <= bar.y, "match % above the swipe bar").toBe(true);
        expect(label && bar && label.y + label.height <= bar.y, "photo label above the swipe bar").toBe(true);
        // and the whole row of reasons (S9 review round 2).
        const reasons = await page.getByTestId("swipe-card").getByRole("list", { name: "Why it fits" }).boundingBox();
        expect(reasons && bar && reasons.y + reasons.height <= bar.y, "reasons above the swipe bar").toBe(true);
      }
      if (role === "sublessor" && tab === "swipe") {
        // L8 at zoom: the spotlight, and the household's own deck below it, have loaded before the shot.
        await expect(page.getByText(/^Ranked #\d+ of \d+ for this room$/)).toBeVisible();
        await expect(page.getByTestId("swipe-card").first()).toBeVisible();
      }
      if (role === "admin" && tab === "model") await expect(page.getByRole("figure", { name: /^Learning curve chart/ })).toBeVisible();
      await fitsWidth(page, `${role} ${tab || "window"} at Presenter zoom, 640 px`);
      await shoot(page, `zoom-${role}${tab ? `-${tab}` : ""}-640`);
    }
    await page.context().close();
  }
  // The landlord's queue with all four opener items, at zoom.
  await loadPreset(request, "LIVE");
  const landlord = await open(browser, "landlord", "&zoom=1");
  await expect(landlord.getByRole("heading", { name: "Approval queue (4)" })).toBeVisible();
  await fitsWidth(landlord, "landlord queue at Presenter zoom, 640 px");
  await shoot(landlord, "zoom-landlord-queue-640");
  await landlord.context().close();
});

test("S9 keyboard: every window is walked with Tab from the skip link, and every stop shows a focus ring", async ({ browser, request }) => {
  await loadPreset(request, "LIVE_BACKUP");
  for (const role of ["subletter", "sublessor", "landlord", "admin"] as Role[]) {
    const page = await open(browser, role, "", { width: 1280 });
    await expect(page.getByLabel("Demo status")).toBeVisible();
    // The window's own content has loaded (its controls are what the walk is for).
    const ready = {
      subletter: page.getByRole("button", { name: "♥ Like" }),
      sublessor: page.getByRole("button", { name: "Swipe on this profile" }),
      landlord: page.getByRole("heading", { name: /^Approval queue/ }),
      admin: page.getByRole("button", { name: "Pick contrast pair" }),
    }[role];
    await expect(ready).toBeVisible();
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to main content" });
    await expect(skip).toBeFocused();
    await expect(skip).toBeInViewport();
    const stops: string[] = [];
    const missing: string[] = [];
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press("Tab");
      const stop = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el || el === document.body) return { name: "body", ring: false };
        const shown = [el, el.nextElementSibling, el.closest("label"), el.closest(".seg__option")].filter((x): x is Element => Boolean(x));
        const ring = shown.some((x) => {
          const s = getComputedStyle(x);
          return s.outlineStyle !== "none" && Number.parseFloat(s.outlineWidth) >= 2;
        });
        const name = `${el.tagName.toLowerCase()} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 40)}`;
        return { name, ring };
      });
      // Past the last control, Tab leaves the page (focus on body), and the next Tab starts over.
      if (stop.name === "body" || stop.name.startsWith("a Skip to main content")) break;
      stops.push(stop.name);
      if (!stop.ring) missing.push(stop.name);
      if (stops.length === 8) await page.screenshot({ path: `${SHOTS}/keyboard-${role}-focus-1280.png` });
    }
    expect(missing, `${role}: stops without a visible focus ring`).toEqual([]);
    expect(new Set(stops).size, `${role}: distinct Tab stops`).toBeGreaterThan(5);
    // The skip link moves focus past the top bar.
    await page.keyboard.press("Shift+Tab");
    await skip.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused();
    await page.screenshot({ path: `${SHOTS}/keyboard-${role}-1280.png` });
    await page.context().close();
  }
});

test("S9 a keyboard swipe is announced in the aria-live region, with the next card", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  await createAudience(request);
  const page = await open(browser, "subletter", "&zoom=1");
  const card = page.getByTestId("swipe-card").and(page.locator(":not([inert])"));
  await expect(card).toBeVisible();
  const first = await card.getAttribute("aria-label");
  const place = (first ?? "").replace("Swipe card: ", "");
  await page.keyboard.press("ArrowRight");
  const log = page.getByRole("log", { name: "Announcements" });
  await expect(log).toContainText(`Liked the room in ${place}.`);
  await expect(log).toContainText(/Next: .+, \$[\d,]+ a month, \d+% match\./);
  await expect(page.getByTestId("upnext-strip")).toBeVisible();
  await expect.poll(() => card.evaluate((el) => getComputedStyle(el).opacity)).toBe("1"); // the next card has faded in
  await page.screenshot({ path: `${SHOTS}/strip-after-swipe-640.png` }); // the strip's moves (▲ / ▼, New), if the re-rank moved any
  await page.keyboard.press("ArrowLeft");
  await expect(log).toContainText(/Passed on the room in .+\./);
  await page.context().close();
});

test("S9 motion on: the trust chain lights up left to right, and the before/after ranking slides into place", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  const watch = () => {
    // framer-motion animates opacity and transform through the Web Animations API, not inline styles,
    // so this samples each animated element's computed style every frame: its first opacity and
    // transform, and when it first stood at full opacity.
    type Seen = { opacity: number; transform: string; full: number | null; lastTransform: string };
    const seen = new WeakMap<Element, Seen>();
    (window as unknown as { __seen: typeof seen }).__seen = seen;
    const started = performance.now();
    const frame = () => {
      for (const el of document.querySelectorAll(".trust__step, .ranking__row")) {
        const style = getComputedStyle(el);
        let entry = seen.get(el);
        if (!entry) {
          entry = { opacity: Number(style.opacity), transform: style.transform, full: null, lastTransform: style.transform };
          seen.set(el, entry);
        }
        entry.lastTransform = style.transform;
        if (entry.full === null && Number(style.opacity) >= 0.99) entry.full = performance.now();
      }
      if (performance.now() - started < 30_000) requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  };

  // The next swipe card mounts its chain (owner, tenant) on an idle page, as on stage.
  await createAudience(request);
  const subletter = await open(browser, "subletter", "", { width: 1280, motion: "no-preference" });
  await subletter.addInitScript(watch);
  await subletter.reload();
  const top = subletter.locator('[data-testid="swipe-card"]:not([inert])');
  await expect(top).toBeVisible();
  const before = await top.getAttribute("data-listing-id");
  // Let the page settle (no read on its way for 800 ms) so the next card's light-up is sampled every frame.
  let inFlight = 0;
  let lastActivity = Date.now();
  const settle = (req: { url: () => string }, delta: number) => {
    if (req.url().endsWith("/api/stream")) return;
    inFlight += delta;
    lastActivity = Date.now();
  };
  subletter.on("request", (req) => settle(req, 1));
  subletter.on("requestfinished", (req) => settle(req, -1));
  subletter.on("requestfailed", (req) => settle(req, -1));
  await expect.poll(() => inFlight <= 0 && Date.now() - lastActivity > 800, { timeout: 10_000 }).toBe(true);
  await subletter.keyboard.press("ArrowLeft");
  await expect(top).not.toHaveAttribute("data-listing-id", before ?? "");
  const chain = top.getByRole("button", { name: /^Chain of trust/ });
  type Seen = { opacity: number; transform: string; full: number | null; lastTransform: string };
  const stepsSeen = () =>
    chain.locator(".trust__step").evaluateAll((els) => {
      const seen = (window as unknown as { __seen: WeakMap<Element, Seen> }).__seen;
      return els.map((e) => seen.get(e) ?? null);
    });
  await expect.poll(async () => (await stepsSeen()).map((x) => x !== null && x.full !== null)).toEqual([true, true]);
  const steps = await stepsSeen();
  for (const step of steps) expect(step?.opacity ?? 1).toBeLessThan(0.6); // starts dim
  const [t0 = 0, t1 = 0] = steps.map((x) => x?.full ?? 0);
  expect(t1 - t0).toBeGreaterThanOrEqual(80); // about 150 ms apart, left to right
  await subletter.context().close();

  await loadPreset(request, "LIVE_BACKUP");
  const admin = await open(browser, "admin", "", { width: 1280, motion: "no-preference" });
  await admin.addInitScript(watch);
  await admin.reload();
  await admin.getByRole("button", { name: "Show ranking before/after swipes" }).click();
  const now = admin.getByRole("list", { name: /^Now, after \d+ swipes$/ });
  await expect(now.getByRole("listitem").first()).toBeVisible();
  const rowsSeen = () =>
    now.getByRole("listitem").evaluateAll((els) => {
      const seen = (window as unknown as { __seen: WeakMap<Element, Seen> }).__seen;
      const dy = (t: string) => (t === "none" ? 0 : Number(/matrix\(([^)]+)\)/.exec(t)?.[1]?.split(",")[5] ?? 0));
      return els.map((e) => ({ label: e.getAttribute("aria-label") ?? "", firstDy: dy(seen.get(e)?.transform ?? "none"), lastDy: dy(seen.get(e)?.lastTransform ?? "none") }));
    });
  const rows = await rowsSeen();
  const moved = rows.filter((r) => /▲|▼/.test(r.label));
  expect(moved.length).toBeGreaterThan(0);
  for (const row of moved) expect(Math.abs(row.firstDy), row.label).toBeGreaterThan(10); // starts at its 0-swipe place
  await expect
    .poll(async () => (await rowsSeen()).every((r) => Math.abs(r.lastDy) < 0.5), { timeout: 4000 })
    .toBe(true); // and ends in its own
  await now.scrollIntoViewIfNeeded();
  await admin.screenshot({ path: `${SHOTS}/ranking-motion-1280.png` });
  await admin.context().close();
});

test("S9 performance: a swipe-to-next-card round trip is under 500 ms (median of 8, motion on, measured in the page)", async ({ browser, request }) => {
  await loadPreset(request, "LIVE");
  await createAudience(request);
  const page = await open(browser, "subletter", "", { width: 640, motion: "no-preference" });
  await expect(page.getByTestId("swipe-card")).toBeVisible();
  await expect(page.getByRole("list", { name: "Up next" })).toBeVisible();
  const server: { swipe: number[]; deck: number[] } = { swipe: [], deck: [] };
  page.on("requestfinished", (req) => {
    const t = req.timing();
    const ms = t.responseEnd - t.requestStart;
    if (req.method() === "POST" && /\/api\/subletters\/\d+\/swipes$/.test(req.url())) server.swipe.push(Math.round(ms));
    if (req.method() === "GET" && /\/api\/subletters\/\d+\/deck$/.test(req.url())) server.deck.push(Math.round(ms));
  });
  // A presenter swipes every couple of seconds, so each swipe starts with the window quiet: no read on
  // its way (the stream excepted) for 800 ms, which also lets the previous swipe's live refresh land.
  let inFlight = 0;
  let lastActivity = Date.now();
  const counted = (req: { url: () => string }) => !req.url().endsWith("/api/stream");
  const settle = (req: { url: () => string }, delta: number) => {
    if (!counted(req)) return;
    inFlight += delta;
    lastActivity = Date.now();
  };
  page.on("request", (req) => settle(req, 1));
  page.on("requestfinished", (req) => settle(req, -1));
  page.on("requestfailed", (req) => settle(req, -1));
  const rounds: number[] = [];
  for (const move of "LLPLPLLP") {
    // Then time, in the page, from the key press to the next card standing on top (a different,
    // non-leaving card).
    await expect(page.getByRole("button", { name: "♥ Like" })).toBeEnabled();
    await expect.poll(() => inFlight === 0 && Date.now() - lastActivity > 800, { timeout: 10_000 }).toBe(true);
    const ms = await page.evaluate(
      (like) =>
        new Promise<number>((resolve, reject) => {
          const top = () => [...document.querySelectorAll('[data-testid="swipe-card"]')].find((e) => !e.hasAttribute("inert"));
          const before = top()?.getAttribute("data-listing-id");
          if (!before) return reject(new Error("no card on top"));
          const start = performance.now();
          window.dispatchEvent(new KeyboardEvent("keydown", { key: like ? "ArrowRight" : "ArrowLeft", bubbles: true }));
          const tick = () => {
            const id = top()?.getAttribute("data-listing-id");
            if (id && id !== before) return resolve(performance.now() - start);
            if (performance.now() - start > 5000) return reject(new Error("the next card never came"));
            requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        }),
      move === "L",
    );
    rounds.push(Math.round(ms));
  }
  const sorted = [...rounds].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  const result = { at: new Date().toISOString(), width: 640, motion: "on", rounds_ms: rounds, median_ms: median, max_ms: sorted[sorted.length - 1], server_ms: server };
  await test.info().attach("S9-swipe.json", { body: JSON.stringify(result, null, 2), contentType: "application/json" });
  console.log(`S9 swipe round trip: ${JSON.stringify(result)}`);
  // The claim (web/CLAUDE.md 11, S9): a round trip under 500 ms, read as the median of eight swipes;
  // a single slow read on a busy machine may pass 500 ms, but none may read as a hang.
  expect(median, `round trips ${rounds.join(", ")} ms`).toBeLessThan(500);
  for (const ms of rounds) expect(ms, `round trips ${rounds.join(", ")} ms`).toBeLessThan(1000);
  await page.context().close();
});
