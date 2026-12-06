import { expect, test } from "@playwright/test";

// S11 (web/CLAUDE.md sections 3.4 and 11): every shipped photo loads from the real server, and a
// contact sheet of all of them is saved for the visual reviewer (R-IMG-01: no people, no readable
// numbers, signs, plates, logos or watermarks; plausible for a Boston student sublet). The cards'
// PhotoGallery arrives with the windows (S4/S5); this sheet shows the files themselves.
type Credit = {
  id: string;
  src: string;
  kind: "bedroom" | "common" | "neighborhood";
  neighborhood: string | null;
  author: string;
  license: string;
};

test("S11 every shipped photo loads, with a contact sheet per kind", async ({ page, request }) => {
  const response = await request.get("/api/photo-credits");
  expect(response.ok()).toBe(true);
  const credits = ((await response.json()) as { photos: Credit[] }).photos;
  expect(credits.length).toBeGreaterThanOrEqual(40);

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/?role=admin"); // same origin, so the sheet's images load from /api/photos/
  const PER_SHEET = 9; // 3 x 3, so each screenshot stays small enough to open as one image
  for (const kind of ["bedroom", "common", "neighborhood"] as const) {
    const all = credits.filter((c) => c.kind === kind);
    for (let start = 0; start < all.length; start += PER_SHEET) {
      const shown = all.slice(start, start + PER_SHEET);
      const sheet = start / PER_SHEET + 1;
      await page.evaluate(
        ({ kind, shown, start }) => {
          const esc = (s: string) => s.replace(/[&<>"]/g, (ch) => `&#${ch.charCodeAt(0)};`);
          document.body.innerHTML = `
            <h1 style="font: 600 22px system-ui; margin: 16px">S11 contact sheet: ${kind} ${start + 1}-${start + shown.length}</h1>
            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; padding: 0 16px 16px">
              ${shown
                .map(
                  (c, i) => `<figure style="margin: 0; font: 12px system-ui">
                    <img src="${esc(c.src)}" alt="Contact sheet photo ${start + i + 1}" style="width: 100%; aspect-ratio: 3 / 2; object-fit: cover; display: block">
                    <figcaption>${start + i + 1}. ${esc(c.id)}${c.neighborhood ? ` · ${esc(c.neighborhood)}` : ""}<br>
                    ${esc(c.author.slice(0, 60))} · ${esc(c.license)}</figcaption></figure>`,
                )
                .join("")}
            </div>`;
        },
        { kind, shown, start },
      );
      const images = page.getByRole("img", { name: /^Contact sheet photo \d+$/ });
      await expect(images).toHaveCount(shown.length);
      await expect
        .poll(() =>
          images.evaluateAll((els) => els.filter((e) => (e as HTMLImageElement).complete && (e as HTMLImageElement).naturalWidth > 0).length),
        )
        .toBe(shown.length);
      await page.screenshot({ path: `test-results/screens/S11/contact-sheet-${kind}-${sheet}.png`, fullPage: true });
    }
  }
});

test("S11 a path outside the photo manifest is a 404", async ({ request }) => {
  // The HTTP client normalizes `..` before sending, so traversal through `..` is tested against
  // photos.lookup() directly in web/api/tests/test_photos.py; these paths reach the photo route.
  for (const path of ["manifest.json", "bedroom/missing.jpg", "bedroom%2F..%2F..%2Fserver.py", "BEDROOM/x.JPG"]) {
    expect((await request.get(`/api/photos/${path}`)).status(), path).toBe(404);
  }
});
