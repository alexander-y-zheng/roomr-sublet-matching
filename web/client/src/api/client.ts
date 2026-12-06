import type { components } from "./types.gen";

export type Schemas = components["schemas"];
export type Health = Schemas["HealthOut"];
export type TopBar = Schemas["TopBarOut"];
/** What every POST answers (web/CLAUDE.md section 4.1): `ok: false` is a business refusal with
 * HTTP 200; show `message` and `next_step` (R-UX-01). */
export type ApiResult = Schemas["ResultOut"];
export type Personas = Schemas["PersonasOut"];
export type PersonaOption = Schemas["PersonaOptionOut"];
export type User = Schemas["UserOut"];
export type Note = Schemas["NoteOut"];
export type FormOptions = Schemas["FormOptionsOut"];
export type PhotoCredits = Schemas["PhotoCreditsOut"];
export type Photo = Schemas["PhotoOut"];
export type TrustChain = Schemas["TrustChainOut"];
export type TrustStep = Schemas["TrustStepOut"];
export type TimelineStep = Schemas["StepOut"];
export type ContrastPeople = Schemas["ContrastPeopleOut"];
export type WindowRole = "subletter" | "sublessor" | "landlord" | "admin";

/** A request the server couldn't answer (network down, or a non-2xx status). A 4xx or 500 from
 * the API carries the server's own `message` and `next_step` when it sent them. */
export class ApiError extends Error {
  readonly status: number | null;
  readonly nextStep: string;

  constructor(message: string, status: number | null, nextStep = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.nextStep = nextStep;
  }
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers: { Accept: "application/json", ...init.headers } });
  } catch {
    throw new ApiError("Can't reach the Roomr server.", null);
  }
  if (!response.ok) {
    let message = `The server answered ${response.status}.`;
    let nextStep = "";
    try {
      const body = (await response.json()) as { message?: unknown; next_step?: unknown };
      if (typeof body.message === "string") message = body.message;
      if (typeof body.next_step === "string") nextStep = body.next_step;
    } catch {
      // not JSON: keep the status line
    }
    throw new ApiError(message, response.status, nextStep);
  }
  return (await response.json()) as T;
}

export function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  return send<T>(path, { ...init, method: "GET" });
}

/** POST a JSON body. Resolves with the result, refusals included; rejects only on a malformed
 * request, a missing id or a server error. */
export function postJson<T = ApiResult>(path: string, body: unknown = {}): Promise<T> {
  return send<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export const api = {
  health: () => getJson<Health>("/api/health"),
  personas: (window: WindowRole) => getJson<Personas>(`/api/personas/${window}`),
  /** The acting persona only: its own email and status (R-PRIV-01, S1 decision). */
  user: (id: number) => getJson<User>(`/api/users/${id}`),
  notifications: (id: number) => getJson<Note[]>(`/api/users/${id}/notifications`),
  formOptions: () => getJson<FormOptions>("/api/form-options"),
  contrastPeople: () => getJson<ContrastPeople | null>("/api/contrast-people"),
  photoCredits: () => getJson<PhotoCredits>("/api/photo-credits"),
  loadScenario: (name: string, actorId: number | null) =>
    postJson("/api/admin/scenario", actorId === null ? { name } : { name, actor_id: actorId }),
};

/** Query keys shared by the shell and the windows, so a refetch reaches every reader. */
export const keys = {
  health: ["health"] as const,
  personas: (window: WindowRole) => ["personas", window] as const,
  user: (id: number) => ["user", id] as const,
  notifications: (id: number) => ["notifications", id] as const,
  formOptions: ["form-options"] as const,
  contrastPeople: ["contrast-people"] as const,
  photoCredits: ["photo-credits"] as const,
};
