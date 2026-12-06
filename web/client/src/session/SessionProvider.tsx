import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, keys, type PersonaOption, type WindowRole } from "../api/client";
import { generationTag, markerKey, resolvePersona, userIdOf, type PersonaValue } from "./persona";
import { setParams, useSearchParam } from "./url";

export interface Session {
  role: WindowRole;
  /** "user:12", "signup:maya", "new_audience", or null while loading / when the role has none. */
  persona: PersonaValue | null;
  /** The acting persona's user id when it is a user (not a sign-up form). */
  userId: number | null;
  label: string | null;
  options: PersonaOption[];
  /** Pin a persona ("Acting as"); it is written to the URL as `as`. */
  setPersona: (value: PersonaValue) => void;
  loading: boolean;
  /** The personas read failed (the server is down or answered an error). */
  failed: boolean;
}

const SessionContext = createContext<Session | null>(null);

/**
 * The window's role and acting persona (web/CLAUDE.md section 4.2). Every window keeps its own
 * persona: a pin lives in this window's URL, and with no pin the window follows the scenario's
 * suggested persona, including after a load or a contrast pick (`resolvePersona`). Windows read a
 * persona's private fields (its email, budget, work area) only for the acting persona, never for
 * anyone else (R-PRIV-01; S1 decision).
 */
export function SessionProvider({ role, children }: { role: WindowRole; children: ReactNode }) {
  const queryClient = useQueryClient();
  const personas = useQuery({ queryKey: keys.personas(role), queryFn: () => api.personas(role) });
  const pinned = useSearchParam("as");
  const pinGeneration = useSearchParam("asg");
  // What this window knows about the pin in its URL: the marker it belongs to (null: read from the
  // URL on load, not yet seen with data), whether it was dropped (the URL still holds it until the
  // effect below removes it; meanwhile it must not count as a fresh pin), and when the options it
  // was checked against were read (`since`: a pin made after that read may not be listed yet).
  const [pin, setPin] = useState<{ value: PersonaValue; marker: string | null; dropped: boolean; since: number } | null>(
    null,
  );
  const data = personas.data;
  const known = pin !== null && pin.value === pinned ? pin : null;
  const optionsKnown = known === null || personas.dataUpdatedAt > known.since;
  const resolved = useMemo(
    () =>
      data
        ? resolvePersona(data, known?.dropped ? null : pinned, known?.marker ?? null, pinGeneration, optionsKnown)
        : { value: null, keepPin: true, pinMarker: known?.marker ?? null },
    [data, pinned, known?.dropped, known?.marker, pinGeneration, optionsKnown],
  );

  const next =
    pinned === null
      ? null
      : {
          value: pinned,
          marker: resolved.pinMarker,
          dropped: Boolean(known?.dropped) || !resolved.keepPin,
          since: known?.since ?? personas.dataUpdatedAt,
        };
  if (data && (next?.value !== pin?.value || next?.marker !== pin?.marker || next?.dropped !== pin?.dropped)) {
    // React's "adjust state while rendering" pattern: no effect, no extra paint with a stale pin.
    setPin(next);
  }
  useEffect(() => {
    // A dropped pin leaves the URL, so a reload follows the suggestion too.
    if (data && pinned !== null && (known?.dropped || !resolved.keepPin)) setParams({ as: null, asg: null });
  }, [data, pinned, known?.dropped, resolved.keepPin]);

  const setPersona = useCallback(
    (value: PersonaValue) => {
      setPin({ value, marker: data ? markerKey(data.marker) : null, dropped: false, since: personas.dataUpdatedAt });
      setParams({ as: value, asg: data ? generationTag(data.marker) : null });
      // A persona made a moment ago (a sign-up) may not be in the menu yet: read it again.
      void queryClient.invalidateQueries({ queryKey: keys.personas(role) });
    },
    [data, personas.dataUpdatedAt, queryClient, role],
  );

  const options = useMemo(() => data?.options ?? [], [data]);
  const session = useMemo<Session>(() => {
    const value = resolved.value;
    return {
      role,
      persona: value,
      userId: userIdOf(value),
      label: options.find((o) => o.value === value)?.label ?? null,
      options,
      setPersona,
      loading: personas.isPending,
      failed: personas.isError,
    };
  }, [role, resolved.value, options, setPersona, personas.isPending, personas.isError]);

  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>;
}

/** The window's session, or null outside a role window (the window picker, credits page). */
export function useSession(): Session | null {
  return useContext(SessionContext);
}
