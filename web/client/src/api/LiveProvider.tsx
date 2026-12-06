import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { subscribeLive, type Change, type LiveDeps } from "./live";

type Listener = (change: Change) => void;

// Reads a reset keeps (refetched, not dropped): the top bar, the forms' fixed choices and their demo
// values hold no persona data, and dropping them would blank every window's bar and Demo Control's
// loader.
const KEPT_ON_RESET = new Set<unknown>(["health", "form-options", "photo-credits", "demo-values", "model-card", "market-coverage", "data-notes"]);

const LiveContext = createContext<Set<Listener> | null>(null);

export function signatureOf(change: Change): string {
  return `${change.generation ?? ""}|${change.scenario ?? ""}|${change.event_id ?? ""}`;
}

/**
 * Follow the server's live stream (web/CLAUDE.md section 4.1; S1's one stream per browser) and
 * refetch every cached read whenever another window changes anything, so the windows follow
 * within about 1 s. Any new signature (a change, a reset, or a reconnect that missed changes)
 * invalidates the cache. The first one does too: a change can land between this window's first
 * reads and its first signature (a reload during a scenario load), and one extra refetch per page
 * load is cheap.
 *
 * Components hear each new change through `useLiveChange` (the notification toasts use its event
 * list). Listeners run before the cache is invalidated, so they can note what to look for in the
 * refetched data.
 */
export function LiveProvider({ children, deps }: { children: ReactNode; deps?: LiveDeps }) {
  const queryClient = useQueryClient();
  const [listeners] = useState(() => new Set<Listener>());
  useEffect(() => {
    let last: string | null = null;
    let resetGeneration: string | null = null;
    let generation: string | null | undefined; // undefined until the first change
    return subscribeLive((change) => {
      const next = signatureOf(change);
      // The baseline read and the stream's first message can arrive in either order, so a change
      // that carries events reaches the listeners even with a signature already seen (the
      // notification toasts skip events they have shown). Only the refetch is deduplicated.
      if (next === last && change.events.length === 0) return;
      const fresh = next !== last;
      last = next;
      for (const listener of listeners) listener(change);
      if (!fresh) return;
      // A stream that reconnected across a whole load (or a new leader tab) never says `reset`, but
      // its generation is new (review round 4).
      const newGeneration = generation !== undefined && change.generation !== generation;
      generation = change.generation;
      if ((change.reset || newGeneration) && change.generation !== resetGeneration) {
        // A scenario load erased the database and reuses its ids: drop the cached reads once per
        // load (its first reset message), so no window shows the previous preset's person under a
        // reused id. A load sends several reset messages (every change until its scenario is
        // recorded, S1); the later ones only refetch, or each would blank the windows again.
        resetGeneration = change.generation;
        void queryClient.resetQueries({ predicate: (q) => !KEPT_ON_RESET.has(q.queryKey[0]) });
        void queryClient.invalidateQueries({ predicate: (q) => KEPT_ON_RESET.has(q.queryKey[0]) });
      } else {
        void queryClient.invalidateQueries();
      }
    }, deps);
  }, [queryClient, deps, listeners]);
  return <LiveContext.Provider value={listeners}>{children}</LiveContext.Provider>;
}

/** Call `listener` with every new change from the live stream (one per new signature). */
export function useLiveChange(listener: Listener): void {
  const set = useContext(LiveContext);
  const latest = useRef(listener);
  useEffect(() => {
    latest.current = listener;
  });
  useEffect(() => {
    if (!set) return;
    const relay: Listener = (change) => latest.current(change);
    set.add(relay);
    return () => {
      set.delete(relay);
    };
  }, [set]);
}
