/** Swipe thresholds (web/CLAUDE.md 5.3): releasing the card past 120 px, or with a fast fling,
 * commits the swipe; a shorter, slower release springs back. */
export const COMMIT_PX = 120;
/** A fling: released at this speed (px/s) or faster, in the direction it moved. */
export const FLING_PX_PER_S = 650;
/** A fling still has to move a little, so a twitch never swipes. */
export const FLING_MIN_PX = 30;
/** Rotation at full tilt (±15°) and the drag distance that reaches it. */
export const MAX_ROTATE_DEG = 15;
export const ROTATE_AT_PX = 240;

export type SwipeDirection = "like" | "pass";

/** What a release does: right is ♥ Like, left is ✕ Pass, null springs back. */
export function swipeDecision(offsetX: number, velocityX: number): SwipeDirection | null {
  const direction: SwipeDirection = offsetX >= 0 ? "like" : "pass";
  if (Math.abs(offsetX) >= COMMIT_PX) return direction;
  const fling = Math.abs(velocityX) >= FLING_PX_PER_S && Math.sign(velocityX) === Math.sign(offsetX);
  if (fling && Math.abs(offsetX) >= FLING_MIN_PX) return direction;
  return null;
}

/** The card's tilt for a drag offset, capped at ±15°. */
export function rotationFor(offsetX: number): number {
  const deg = (offsetX / ROTATE_AT_PX) * MAX_ROTATE_DEG;
  return Math.max(-MAX_ROTATE_DEG, Math.min(MAX_ROTATE_DEG, deg));
}

/** The LIKE / PASS stamp's opacity: it fades in with the drag distance, full at the commit point. */
export function stampOpacity(offsetX: number, direction: SwipeDirection): number {
  const toward = direction === "like" ? offsetX : -offsetX;
  return Math.max(0, Math.min(1, toward / COMMIT_PX));
}

/**
 * Up next moves (web/CLAUDE.md 5.3): how many places each room moved since the last order, with the
 * swiped rooms taken out first, so a room only "moves" when the re-ranking moved it (root L5: "the
 * remaining cards re-order"). Places are counted among the rooms in both orders, so a room that
 * arrives (just went live) or leaves (held or flagged elsewhere) shifts nobody (S9 review round 2).
 * Positive is up.
 */
export function rankMoves(before: readonly number[], after: readonly number[], swiped: ReadonlySet<number>): Map<number, number> {
  const now = new Set(after);
  const kept = before.filter((id) => !swiped.has(id) && now.has(id));
  const was = new Map(kept.map((id, i) => [id, i]));
  const moves = new Map<number, number>();
  after
    .filter((id) => was.has(id))
    .forEach((id, i) => {
      const old = was.get(id);
      if (old !== undefined && old !== i) moves.set(id, old - i);
    });
  return moves;
}

/** Cards new to the deck since the last read (S9: a room that just went live, a profile that just
 * signed up), so Up next can mark them "New". Nothing is new on the first read. */
export function arrivals(before: readonly number[] | null, after: readonly number[]): Set<number> {
  if (before === null) return new Set();
  const was = new Set(before);
  return new Set(after.filter((id) => !was.has(id)));
}

/** The photo a deck card opens on (S11): its `photo_start`, or the next photo when that one is the
 * photo the card just swiped opened on, so two cards in a row never look alike. */
export function openingPhoto(srcs: readonly string[], start: number, lastShown: string | null): number {
  if (srcs.length === 0) return 0;
  const first = ((start % srcs.length) + srcs.length) % srcs.length;
  if (lastShown !== null && srcs[first] === lastShown && srcs.length > 1) return (first + 1) % srcs.length;
  return first;
}
