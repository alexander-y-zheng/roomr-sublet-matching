import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, postJson } from "../src/api/client";

function mockFetch(body: unknown, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

describe("S1 API result shapes (web/CLAUDE.md section 4.1)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("resolves a business refusal (HTTP 200, ok false) with its next step", async () => {
    const fetchMock = mockFetch({ ok: false, message: "This room is on hold.", next_step: "Keep swiping.", data: {} });
    const result = await postJson("/api/matches/3/propose", { user_id: 1 });
    expect(result).toEqual({ ok: false, message: "This room is on hold.", next_step: "Keep swiping.", data: {} });
    const init = fetchMock.mock.calls[0]?.[1];
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(JSON.stringify({ user_id: 1 }));
  });

  it("rejects a 4xx or 500 with the server's own message and next step", async () => {
    mockFetch({ ok: false, message: "No listing with id 9.", next_step: "Reload the window." }, 404);
    const error = await postJson("/api/listings/9/resend", {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, message: "No listing with id 9.", nextStep: "Reload the window." });
  });

  it("rejects with a status line when the error body isn't JSON", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("<html>", { status: 502 }));
    const error = await postJson("/api/admin/scenario", { name: "LIVE" }).catch((e: unknown) => e);
    expect(error).toMatchObject({ status: 502, message: "The server answered 502.", nextStep: "" });
  });
});
