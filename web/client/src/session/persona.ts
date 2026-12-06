import type { Personas } from "../api/client";

/** A persona option's value as "Acting as" holds it: "user:12", "signup:maya" or "new_audience". */
export type PersonaValue = string;

export function userIdOf(value: PersonaValue | null): number | null {
  const match = /^user:(\d+)$/.exec(value ?? "");
  return match ? Number(match[1]) : null;
}

export function markerKey(marker: Personas["marker"]): string {
  return JSON.stringify(marker);
}

export interface Resolved {
  /** The persona this window acts as now (null when the role has no persona yet). */
  value: PersonaValue | null;
  /** Whether the pinned `as` stays in the URL; false means remove it. */
  keepPin: boolean;
  /** The marker the pin now belongs to (null when there is no pin). */
  pinMarker: string | null;
}

/**
 * Which persona a window acts as (web/CLAUDE.md section 4.2, root section 14.1; the Streamlit
 * `persona_picker`). With no pin, the window follows the scenario's suggestion (the server's
 * `default`: the suggestion, else an existing persona, never a blank sign-up form). A pin (`as` in
 * the URL) holds until the window's marker changes and then:
 * - a scenario load (the marker's generation changed) always drops it, since a reset reuses ids;
 * - a new suggestion, or a contrast pick in the sublessor and landlord windows, drops it when the
 *   suggestion is one of this window's options, so the window moves to the suggested persona;
 * - otherwise it stays (rebased onto the new marker).
 * A pin that names no current option is dropped too. `pinMarker` null means the pin was read from
 * the URL on load: the current marker becomes its baseline, so a reload keeps the pin.
 */
export function resolvePersona(data: Personas, pinned: PersonaValue | null, pinMarker: string | null): Resolved {
  const values = data.options.map((o) => o.value);
  const followed: Resolved = { value: data.default ?? null, keepPin: false, pinMarker: null };
  if (pinned === null) return followed;
  const marker = markerKey(data.marker);
  if (pinMarker !== null && pinMarker !== marker) {
    const before = JSON.parse(pinMarker) as unknown[];
    const reset = before[0] !== data.marker[0];
    if (reset || (data.suggested !== null && values.includes(data.suggested))) return followed;
  }
  if (!values.includes(pinned)) return followed;
  return { value: pinned, keepPin: true, pinMarker: marker };
}
