import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence } from "framer-motion";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, keys, type ListingCard, type ListingDeck } from "../../api/client";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { formatMoney } from "../../format";
import type { MatchNews } from "../deals/MatchBanner";
import { holdBack, releaseHoldBack } from "../notifications/holdBack";
import { LearningBar } from "./LearningBar";
import { RoomCard } from "./RoomCard";
import { SwipeButtons, type PassReason } from "./SwipeButtons";
import { DragCard, failure, type Motion } from "./DragCard";
import { arrivals, openingPhoto, rankMoves, type SwipeDirection } from "./threshold";
import { UpNext, UpNextStrip } from "./UpNext";
import { useSwipeAnnouncer } from "./announce";
import "./SwipeDeck.css";

export const MATCH_KIND = "match_created";
const MOVES_SHOWN_MS = 3000; // how long ▲ / ▼ stay on a moved Up next row

export type { MatchNews } from "../deals/MatchBanner";

interface Props {
  userId: number;
  reasons: PassReason[];
  noteMax: number;
  /** The persona's Fill demo values note (Leo's "Quiet, tidy, on co-op at a biotech."). */
  noteDefault: string;
  onMatch: (news: MatchNews) => void;
  /** The match overlay is open: the ← / → keys leave the deck behind it alone. */
  paused?: boolean;
  /** What the deck shows when it has no card (the no-match state, F10, and the end of the deck). */
  empty: (deck: ListingDeck) => ReactNode;
}

/**
 * The subletter's swipe deck (web/CLAUDE.md 6.2 and 5.3, root 11.4, L4–L5): the best room first as
 * a large card, ✕ Pass / ♥ Like (buttons, ← / → keys, or a drag), a like on one detail with an
 * optional note, and pass reasons. After every swipe the server re-scores the deck: the Up next
 * queue slides into its new order and the learning bar grows.
 *
 * The card on top is held in place while the deck refetches under live changes; it changes only
 * when it is swiped, or when Demo Control switches the ranking mode (F11, root step 8 decision 3).
 * A swipe is sent on commit; the card flies off at once and the next card scales up. If the server
 * refuses, the card springs back and the refusal shows. Today's top pick is kept for the day with
 * `POST /api/top-pick` (a GET never writes, S1).
 */
export function SwipeDeck({ userId, reasons, noteMax, noteDefault, onMatch, paused = false, empty }: Props) {
  const queryClient = useQueryClient();
  const reduce = useReduceMotion();
  const deck = useQuery({ queryKey: keys.deck(userId), queryFn: () => api.deck(userId) });
  const [gone, setGone] = useState<ReadonlySet<number>>(() => new Set());
  const [held, setHeld] = useState<number | null>(null);
  // The swipe the next card waits on: the deck read after it (newer, and without the swiped room).
  const [repinAfter, setRepinAfter] = useState<{ at: number; id: number } | null>(null);
  const [stackHeight, setStackHeight] = useState<number | null>(null);
  const stack = useRef<HTMLDivElement>(null);
  const [seenMode, setSeenMode] = useState<string | null>(null);
  const [motionState, setMotionState] = useState<Motion>({ dir: "like", back: false, reduce });
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<{ message: string; next_step: string } | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const [note, setNote] = useState(noteDefault);
  const [noteSeed, setNoteSeed] = useState(noteDefault);
  const [lastPhoto, setLastPhoto] = useState<string | null>(null);
  const [seenCf] = useState(() => new Set<number>());
  const [order, setOrder] = useState<{ ids: number[]; at: number } | null>(null);
  const [moves, setMoves] = useState<ReadonlyMap<number, number>>(() => new Map());
  const [fresh, setFresh] = useState<ReadonlySet<number>>(() => new Set());

  if (noteDefault !== noteSeed) {
    // The demo values arrived after the deck: prefill the note unless it was already typed in.
    setNoteSeed(noteDefault);
    if (note === noteSeed) setNote(noteDefault);
  }
  const data = deck.data;
  const cards = (data?.cards ?? []).filter((c) => !gone.has(c.listing_id));

  // React's "adjust state while rendering" pattern (no effect, no stale paint). A ranking-mode
  // switch lets go of the held card, so the deck shows its new top (F11).
  // After a swipe, the next card is the re-ranked deck's top (L5: the remaining cards re-order), so
  // it shows once the deck read after the swipe arrives; meanwhile the swiped card flies off and
  // the stack keeps its height.
  const modeChanged = data !== undefined && seenMode !== null && data.mode_label !== seenMode;
  if (data && data.mode_label !== seenMode) setSeenMode(data.mode_label);
  const waiting =
    repinAfter !== null &&
    (deck.dataUpdatedAt <= repinAfter.at || (data?.cards ?? []).some((c) => c.listing_id === repinAfter.id));
  if (repinAfter !== null && !waiting) setRepinAfter(null);
  const kept = modeChanged ? undefined : cards.find((c) => c.listing_id === held);
  const top: ListingCard | null = waiting ? null : (kept ?? cards[0] ?? null);
  if (!waiting && (top?.listing_id ?? null) !== held) {
    setHeld(top?.listing_id ?? null);
    setDetail(null); // a liked detail belongs to the card it was liked on (F11 can swap the card)
  }
  if (!waiting && stackHeight !== null) setStackHeight(null);
  if (data && order?.at !== deck.dataUpdatedAt) {
    const ids = data.cards.map((c) => c.listing_id);
    if (order) {
      const moved = rankMoves(order.ids, ids, gone);
      if (moved.size > 0) setMoves(moved);
      const added = arrivals(order.ids, ids);
      if (added.size > 0) setFresh(added);
    }
    setOrder({ ids, at: deck.dataUpdatedAt });
  }
  // A scenario load drops the cached deck: the next read starts a new order, so nothing in it is "New".
  if (!data && order) setOrder(null);

  useEffect(() => {
    if (moves.size === 0) return;
    const timer = window.setTimeout(() => setMoves(new Map()), MOVES_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [moves]);
  useEffect(() => {
    if (fresh.size === 0) return;
    const timer = window.setTimeout(() => setFresh(new Set()), MOVES_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [fresh]);

  // Keep today's top pick fixed for the demo day (root 11.4; S1: the client posts it).
  const posted = useRef<string | null>(null);
  useEffect(() => {
    const pick = data?.top_pick_is_new ? data.top_pick_id : null;
    if (pick == null) return;
    const key = `${userId}:${pick}`;
    if (posted.current === key) return;
    posted.current = key;
    // A refused or failed post is tried again on the next deck read (root 11.4: kept for the day).
    const forget = () => {
      if (posted.current === key) posted.current = null;
    };
    api
      .topPick("subletter", userId, pick)
      .then((result) => {
        if (!result.ok) forget();
      })
      .catch(forget);
    // Every deck read (not only a changed one) retries a post that didn't stick.
  }, [data, userId, deck.dataUpdatedAt]);

  // The photo a card opens on is fixed when it reaches the top, so a live re-rank under the held card
  // never changes its photo (S11's photo_start depends on the card before it).
  const [opened, setOpened] = useState<{ id: number; start: number } | null>(null);
  if (top && opened?.id !== top.listing_id) {
    setOpened({ id: top.listing_id, start: openingPhoto(top.photos.map((p) => p.src), top.photo_start, lastPhoto) });
  }
  const start = top && opened?.id === top.listing_id ? opened.start : 0;
  const speech = useSwipeAnnouncer(
    top?.listing_id ?? null,
    waiting,
    top ? `${top.neighborhood}, ${formatMoney(top.rent)} a month, ${top.match_pct}% match` : null,
    "No more rooms on Roomr right now.",
  );

  const commit = async (dir: SwipeDirection, reason: string | null = null) => {
    if (!top || busy) return;
    const card = top;
    const photoBefore = lastPhoto;
    const liked = dir === "like";
    const trimmed = note.trim();
    setMotionState({ dir, back: false, reduce });
    setBusy(true);
    setRefusal(null);
    setLastPhoto(card.photos[start]?.src ?? null);
    setGone((g) => new Set(g).add(card.listing_id));
    setHeld(null);
    setRepinAfter({ at: deck.dataUpdatedAt, id: card.listing_id });
    setStackHeight(stack.current?.offsetHeight ?? null);
    if (liked) holdBack(MATCH_KIND);
    const restore = (why: { message: string; next_step: string }) => {
      if (liked) releaseHoldBack(MATCH_KIND);
      speech.cancel();
      setMotionState({ dir, back: true, reduce });
      setGone((g) => {
        const next = new Set(g);
        next.delete(card.listing_id);
        return next;
      });
      setHeld(card.listing_id);
      setRepinAfter(null);
      setStackHeight(null);
      setLastPhoto(photoBefore);
      setRefusal(why);
    };
    try {
      const result = await api.swipe(userId, {
        listing_id: card.listing_id,
        liked,
        note: liked && trimmed ? trimmed : null,
        target_detail: liked ? detail : null,
        pass_reason: liked ? null : reason,
      });
      if (!result.ok) {
        restore({ message: result.message, next_step: result.next_step ?? "" });
        return;
      }
      setDetail(null);
      setNote(noteDefault);
      const matchId = typeof result.data?.match_id === "number" ? result.data.match_id : null;
      speech.said(
        `${liked ? "Liked" : "Passed on"} the room in ${card.neighborhood}.${result.data?.matched ? ` It's a match with ${card.sublessor_name}!` : ""}`,
      );
      if (result.data?.matched && matchId !== null) {
        holdBack(MATCH_KIND); // the overlay is the news here; the bell still lists it
        onMatch({ matchId, other: card.sublessor_name, place: card.neighborhood });
      } else if (liked) {
        releaseHoldBack(MATCH_KIND);
      }
      void queryClient.invalidateQueries({ queryKey: keys.deck(userId) });
      void queryClient.invalidateQueries({ queryKey: keys.likesYou(userId) });
      if (result.data?.matched) void queryClient.invalidateQueries({ queryKey: keys.matches(userId) });
    } catch (error) {
      restore(failure(error));
    } finally {
      setBusy(false);
    }
  };

  // ← / → swipe too (web 5.3), unless the focus is in a field, the tabs or a dialog.
  const latest = useRef(commit);
  const pausedRef = useRef(paused);
  useEffect(() => {
    latest.current = commit;
    pausedRef.current = paused;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (pausedRef.current || event.repeat || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest('input, textarea, select, [contenteditable="true"], [role="tablist"], [role="radiogroup"], [role="dialog"]'))
        return;
      event.preventDefault();
      void latest.current(event.key === "ArrowRight" ? "like" : "pass");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (deck.isError) {
    const why = failure(deck.error);
    return <Refusal message={`Couldn't load your deck. ${why.message}`} nextStep={why.next_step} />;
  }
  if (!data) return <p aria-busy="true">Loading your deck…</p>;

  const rest = cards.filter((c) => c.listing_id !== top?.listing_id);
  const queue = rest.map((c) => ({ id: c.listing_id, title: c.neighborhood, detail: formatMoney(c.rent), spoken: `${formatMoney(c.rent)} a month`, pct: c.match_pct }));
  return (
    <div className="deck">
      <LearningBar nSwipes={data.n_swipes} cfWeight={data.cf_weight} modeLabel={data.mode_label} roomsLeft={cards.length} />
      {top === null && !waiting ? (
        empty(data)
      ) : (
        <div className="split">
          <div className="deck__main">
            <UpNextStrip items={queue} moves={moves} arrivals={fresh} />
            <div className="deck__stack" ref={stack} style={stackHeight ? { minHeight: stackHeight } : undefined}>
              <AnimatePresence initial={false} custom={motionState}>
                {top && (
                  <DragCard
                    key={top.listing_id}
                    dataId={{ "data-listing-id": top.listing_id }}
                    label={`Swipe card: ${top.neighborhood}`}
                    disabled={busy}
                    motion={motionState}
                    onCommit={(dir) => void commit(dir)}
                  >
                    <RoomCard
                      card={top}
                      photoStart={start}
                      likedDetail={detail}
                      onToggleDetail={(fact) => setDetail((d) => (d === fact ? null : fact))}
                      seenCf={seenCf}
                    />
                  </DragCard>
                )}
              </AnimatePresence>
            </div>
            <label className="deck__note">
              <span>
                Note with your like (optional){detail ? ` · liking: ${detail}` : ""}
              </span>
              <input
                type="text"
                value={note}
                maxLength={noteMax}
                placeholder="Say why it fits you"
                onChange={(event) => setNote(event.target.value)}
              />
              <span className="deck__counter" aria-hidden="true">
                {note.length}/{noteMax}
              </span>
            </label>
            <div className="deck__actions">
              <SwipeButtons
                key={top?.listing_id ?? "waiting"} // the pass-reason tray belongs to one card
                reasons={reasons}
                busy={busy || !top}
                onPass={(reason) => void commit("pass", reason)}
                onLike={() => void commit("like")}
                hint="Drag the card, or use the ← and → keys."
              />
            </div>
            {refusal && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
          </div>
          <UpNext
            items={queue}
            moves={moves}
            arrivals={fresh}
          />
        </div>
      )}
    </div>
  );
}
