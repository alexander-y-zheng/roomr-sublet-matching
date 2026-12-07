import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { dropLoadScopedParams } from "../session/url";
import { subscribeLive, type Change, type LiveDeps } from "./live";

type Listener = (change: Change) => void;

// Reads a reset keeps (refetched, not dropped): the top bar, the forms' fixed choices and their demo
// values hold no persona data, and dropping them would blank every window's bar and Demo Control's
// loader.
const KEPT_ON_RESET = new Set<unknown>(["health", "form-options", "photo-credits", "demo-values", "model-card", "market-coverage", "data-notes"]);

/** How long a live refresh waits for reads already on their way (S9). */
export const REFRESH_WAIT_MS = 300;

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
    // A change refreshes every cached read (S9): reads already on their way are not cancelled and
    // restarted. Often one is this window's own read right after its action (a swipe's deck read):
    // restarting it held the next card back by a whole read, and a burst of other reads beside it
    // slowed it down on the one-process server. So the refresh waits until those reads land (at most
    // REFRESH_WAIT_MS), then refetches everything, them included (they may predate the change).
    // A read that began after the change arrived already has it and is left to finish, unless a later
    // change arrived during the wait (that read may predate it), or the read it waited on is still out.
    let timer: number | undefined;
    let waiting = false;
    let again = false;
    const refreshSoon = () => {
      if (waiting) {
        again = true;
        return;
      }
      const before = queryClient.getQueryCache().findAll({ fetchStatus: "fetching" });
      const until = Date.now() + REFRESH_WAIT_MS;
      waiting = true;
      again = false;
      const tick = () => {
        const slow = before.some((q) => q.state.fetchStatus === "fetching");
        if (slow && Date.now() < until) {
          timer = window.setTimeout(tick, 20);
          return;
        }
        waiting = false;
        timer = undefined;
        void queryClient.invalidateQueries(undefined, { cancelRefetch: slow || again });
      };
      tick();
    };
    let last: string | null = null;
    let resetGeneration: string | null = null;
    let generation: string | null | undefined; // undefined until the first change
    const unsubscribe = subscribeLive((change) => { 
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
        // The open tab, match and room were the previous preset's (S10): the window starts over on
        // its first tab, as a driver expects after a load (F10's "No rooms match yet" is on Swipe).
        dropLoadScopedParams();
        void queryClient.resetQueries({ predicate: (q) => !KEPT_ON_RESET.has(q.queryKey[0]) });
        void queryClient.invalidateQueries({ predicate: (q) => KEPT_ON_RESET.has(q.queryKey[0]) });
      } else {
        refreshSoon();
      }
    }, deps);
    return () => {
      unsubscribe();
      window.clearTimeout(timer);
    };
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
