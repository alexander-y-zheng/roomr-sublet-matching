import { useSyncExternalStore } from "react";

/**
 * Window state that must survive a reload lives in the URL (web/CLAUDE.md section 4.2: "a reload
 * returns to the same state, because everything lives in the database or the URL"):
 * - `role`: which window this is (subletter, sublessor, landlord, admin);
 * - `as`: a persona the driver pinned with "Acting as" ("user:12", "signup:maya", "new_audience");
 * - `tab` (or a tab set's own key): the open tab;
 * - `zoom=1`: Presenter zoom;
 * - `page`: `credits` (Photo credits) or `design` (the design sheet), shown instead of the window.
 *
 * Changes use `history.replaceState`, so they never add Back-button steps, and notify every
 * `useSearchParam` hook through one event.
 */
const URL_EVENT = "roomr:url";

export function getParam(name: string): string | null {
  return new URLSearchParams(window.location.search).get(name);
}

/** Set (string) or remove (null) several parameters at once, keeping the others and the hash. */
export function setParams(updates: Record<string, string | null>): void {
  const params = new URLSearchParams(window.location.search);
  for (const [name, value] of Object.entries(updates)) {
    if (value === null) params.delete(name);
    else params.set(name, value);
  }
  const query = params.toString();
  const next = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
  window.history.replaceState(window.history.state, "", next);
  window.dispatchEvent(new Event(URL_EVENT));
}

/**
 * Parameters that belong to one scenario load: the open tab, the open match (`match`) and the
 * sublessor's open room (`listing`). A load starts a new story and reuses ids (S10), so the window
 * opens on its first tab with nothing picked, as the persona pin is dropped too (S4); a reload
 * within a load keeps them. `as`/`asg`, `zoom`, `page` and `role` are not the load's.
 */
export const LOAD_SCOPED_PARAMS = ["tab", "match", "listing"] as const;

/** Drop the load-scoped parameters (a scenario load just happened). */
export function dropLoadScopedParams(): void {
  if (LOAD_SCOPED_PARAMS.some((name) => getParam(name) !== null)) {
    setParams(Object.fromEntries(LOAD_SCOPED_PARAMS.map((name) => [name, null])));
  }
}

/** A link to this window with some parameters changed (for real `<a href>`s, such as the Photo
 * credits link, so a middle click still opens a new tab). */
export function hrefWith(updates: Record<string, string | null>, hash = ""): string {
  const params = new URLSearchParams(window.location.search);
  for (const [name, value] of Object.entries(updates)) {
    if (value === null) params.delete(name);
    else params.set(name, value);
  }
  const query = params.toString();
  return `${window.location.pathname}${query ? `?${query}` : ""}${hash}`;
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener(URL_EVENT, onChange);
  window.addEventListener("popstate", onChange);
  return () => {
    window.removeEventListener(URL_EVENT, onChange);
    window.removeEventListener("popstate", onChange);
  };
}

/** The whole query string, re-rendering when any parameter changes: a component that builds a
 * link with `hrefWith` reads this, so its link never keeps an old `as` or `tab`. */
export function useSearch(): string {
  return useSyncExternalStore(
    subscribe,
    () => window.location.search,
    () => "",
  );
}

/** A link to this window with some parameters changed, kept current as the URL changes. */
export function useHrefWith(updates: Record<string, string | null>, hash = ""): string {
  useSearch();
  return hrefWith(updates, hash);
}

/** One URL parameter, re-rendering when it changes. */
export function useSearchParam(name: string): string | null {
  return useSyncExternalStore(
    subscribe,
    () => getParam(name),
    () => null,
  );
}
