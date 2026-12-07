import { afterEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { ApiError, getJson, isLoading, LOAD_RETRIES, LOAD_RETRY_MS, postJson, retryRead, retryReadDelay } from "../src/api/client";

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

describe("Reads during a scenario load (fix after S10)", () => {
  afterEach(() => vi.restoreAllMocks());

  const loadingBody = {
    ok: false,
    message: "A scenario is loading right now.",
    next_step: "Wait a few seconds, then try again.",
    detail: { loading: true },
  };

  it("marks the server's 503 loading answer, and only that one", async () => {
    mockFetch(loadingBody, 503);
    const held = await getJson("/api/admin/audience").catch((e: unknown) => e);
    expect(held).toMatchObject({ status: 503, loading: true, message: "A scenario is loading right now." });
    expect(isLoading(held)).toBe(true);
    vi.restoreAllMocks();

    mockFetch({ ok: false, message: "Something went wrong on our side.", next_step: "" }, 500);
    const broken = await getJson("/api/admin/audience").catch((e: unknown) => e);
    expect(broken).toMatchObject({ status: 500, loading: false });
    vi.restoreAllMocks();

    mockFetch({ ok: false, message: "Busy.", detail: null }, 503); // a 503 without the loading flag
    expect(isLoading(await getJson("/api/admin/audience").catch((e: unknown) => e))).toBe(false);
  });

  it("retries a held read quickly until the load ends, and any other failure once", () => {
    const held = new ApiError("A scenario is loading right now.", 503, "", true);
    const broken = new ApiError("Something went wrong on our side.", 500);
    expect(retryRead(0, held)).toBe(true);
    expect(retryRead(LOAD_RETRIES - 1, held)).toBe(true);
    expect(retryRead(LOAD_RETRIES, held)).toBe(false);
    expect(retryRead(0, broken)).toBe(true);
    expect(retryRead(1, broken)).toBe(false);
    expect(retryReadDelay(3, held)).toBe(LOAD_RETRY_MS);
    expect(retryReadDelay(0, broken)).toBe(1000);
    expect(LOAD_RETRY_MS * LOAD_RETRIES).toBeGreaterThanOrEqual(10_000); // outlasts a slow load
  });

  it("a read held back twice resolves with the data, never an error", async () => {
    let calls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      calls += 1;
      const [body, status] = calls <= 2 ? [loadingBody, 503] : [{ name: "Ava" }, 200];
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: retryRead, retryDelay: () => 1 } } });
    const data = await client.fetchQuery({ queryKey: ["audience"], queryFn: () => getJson<{ name: string }>("/api/admin/audience") });
    expect(data).toEqual({ name: "Ava" });
    expect(calls).toBe(3);
  });
});
