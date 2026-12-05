import type { components } from "./types.gen";

export type TopBar = components["schemas"]["TopBarOut"];

/** A request the server couldn't answer (network down, or a non-2xx status). */
export class ApiError extends Error {
  readonly status: number | null;

  constructor(message: string, status: number | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" }, ...init });
  } catch {
    throw new ApiError("Can't reach the Roomr server.", null);
  }
  if (!response.ok) {
    throw new ApiError(`The server answered ${response.status}.`, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => getJson<TopBar>("/api/health"),
};
