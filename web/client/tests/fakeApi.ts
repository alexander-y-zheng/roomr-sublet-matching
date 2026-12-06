import { vi } from "vitest";
import type { Health, Note, Personas, TopBar, User } from "../src/api/client";

export const LIVE_TOP: TopBar = {
  scenario: "LIVE",
  now: "2026-12-08T09:00:00",
  mode_label: "Ranked by: hybrid model",
  generation: "g1",
  suggestions: { sublessor: null, subletter: "new_audience", landlord: "user:1" },
  contrast: null,
  audience_user_id: null,
  contrast_pick: null,
};

export function health(top: TopBar | null, ok = true): Health {
  return { ok, message: ok ? "Ready." : "Not ready.", next_step: "", models_problem: null, top };
}

export function personas(over: Partial<Personas> = {}): Personas {
  return {
    role: "landlord",
    options: [
      { value: "user:1", label: "Nadia · Northline Properties", group: "cast" },
      { value: "user:2", label: "Dana · Harbor Gate Rentals", group: "cast" },
    ],
    suggested: "user:1",
    default: "user:1",
    marker: ["g1", "user:1", null],
    ...over,
  };
}

export function user(over: Partial<User> = {}): User {
  return {
    id: 1,
    role: "landlord",
    name: "Nadia",
    email: "nadia@example.com",
    school: null,
    status: "verified",
    tries_left: 3,
    is_audience: false,
    persona_key: "northline",
    verified: true,
    locked: false,
    ...over,
  };
}

type Route = unknown | ((url: string, init?: RequestInit) => unknown);

/** A fake API: `routes` maps a path (or a path prefix ending in `*`) to a JSON body or a function
 * returning one. `null` bodies throw a network error; `{ __status }` answers that HTTP status. */
export function fakeApi(routes: Record<string, Route>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    const key = Object.keys(routes).find((k) => (k.endsWith("*") ? path.startsWith(k.slice(0, -1)) : k === path));
    if (key === undefined) return new Response(JSON.stringify({ detail: "not faked" }), { status: 404 });
    const route = routes[key];
    const body = await (typeof route === "function" ? (route as (u: string, i?: RequestInit) => unknown)(path, init) : route);
    if (body === null) throw new TypeError("Failed to fetch");
    if (typeof body === "object" && body !== null && "__status" in body) {
      const { __status, ...rest } = body as { __status: number };
      return new Response(JSON.stringify(rest), { status: __status, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
  });
}

export const NO_NOTES: Note[] = [];
