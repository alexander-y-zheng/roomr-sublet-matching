import { expect, type APIRequestContext } from "@playwright/test";

/** Load a preset through the API's scenario loader (web/CLAUDE.md section 7: a fresh database per
 * spec file). Later sections call this in `beforeAll` / `beforeEach`. */
export async function loadPreset(request: APIRequestContext, name: string): Promise<void> {
  const response = await request.post("/api/admin/scenario", { data: { name }, timeout: 60_000 });
  expect(response.ok()).toBe(true);
  const body = (await response.json()) as { ok: boolean; message: string };
  expect(body.ok, body.message).toBe(true);
}
