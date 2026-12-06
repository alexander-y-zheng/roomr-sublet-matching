/**
 * Notification kinds this window holds back from its toasts for a moment, because it already shows
 * the news itself: the window that made a match shows the "It's a match!" overlay, so its own
 * `match_created` notification (sent to both people, S1) must not also toast (root step 7
 * decision 4: the overlay here, a banner and toast in the other window). The bell still lists it.
 * One store per browser tab, which is one window.
 */
const held = new Map<string, number>();

export const HOLD_BACK_MS = 10_000;

export function holdBack(kind: string, ms = HOLD_BACK_MS): void {
  held.set(kind, Date.now() + ms);
}

export function isHeldBack(kind: string): boolean {
  const until = held.get(kind);
  if (until === undefined) return false;
  if (Date.now() <= until) return true;
  held.delete(kind);
  return false;
}

/** Stop holding a kind back (the like didn't make a match after all). */
export function releaseHoldBack(kind: string): void {
  held.delete(kind);
}

/** Tests only. */
export function resetHoldBack(): void {
  held.clear();
}
