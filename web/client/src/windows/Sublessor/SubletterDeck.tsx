import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence } from "framer-motion";
import { Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, keys, type SubletterCard as Card } from "../../api/client";
import { EmptyState } from "../../design/EmptyState";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { plural } from "../../format";
import type { MatchNews } from "../../features/deals/MatchBanner";
import { holdBack, releaseHoldBack } from "../../features/notifications/holdBack";
import { SubletterCard } from "../../features/people/SubletterCard";
import { DragCard, failure, type Motion } from "../../features/swipe/DragCard";
import { MATCH_KIND } from "../../features/swipe/SwipeDeck";
import { SwipeButtons, type PassReason } from "../../features/swipe/SwipeButtons";
import { arrivals, rankMoves, type SwipeDirection } from "../../features/swipe/threshold";
import { UpNext, UpNextStrip } from "../../features/swipe/UpNext";
import { useSwipeAnnouncer } from "../../features/swipe/announce";
import "../../features/swipe/SwipeDeck.css";

const MOVES_SHOWN_MS = 3000; // how long ▲ / ▼ stay on a moved Up next row

interface Props {
  listingId: number;
  sublessorId: number;
  /** Where the room is, for the match overlay ("the room in Mission Hill"). */
  place: string;
  reasons: PassReason[];
  onMatch: (news: MatchNews) => void;
  /** The match overlay or a held review is open: the ← / → keys leave the deck alone. */
  paused?: boolean;
}

/**
 * **Swipe subletters** (web/CLAUDE.md 6.3, root 11.4): the household's deck for this room, best
 * match first, in the subletter deck's card style: drag, ✕ Pass / ♥ Like, the ← / → keys, optional
 * pass reasons, and the Up next queue re-ordering after every swipe (5.3). The household side is
 * ranked by the content model only (R-ML-03), so there is no learning bar here.
 *
 * As on the subletter's deck, the card on top is held in place under live refreshes and changes
 * only when it is swiped or the ranking mode switches (F11); after a swipe the next card is the
 * re-ranked deck's top. Today's top pick is kept for the day with `POST /api/top-pick`.
 */
export function SubletterDeck({ listingId, sublessorId, place, reasons, onMatch, paused = false }: Props) {
  const queryClient = useQueryClient();
  const reduce = useReduceMotion();
  const deck = useQuery({ queryKey: keys.householdDeck(listingId), queryFn: () => api.householdDeck(listingId) });
  const [gone, setGone] = useState<ReadonlySet<number>>(() => new Set());
  const [held, setHeld] = useState<number | null>(null);
  const [repinAfter, setRepinAfter] = useState<{ at: number; id: number } | null>(null);
  const [stackHeight, setStackHeight] = useState<number | null>(null);
  const stack = useRef<HTMLDivElement>(null);
  const [seenMode, setSeenMode] = useState<string | null>(null);
  const [motionState, setMotionState] = useState<Motion>({ dir: "like", back: false, reduce });
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<{ message: string; next_step: string } | null>(null);
  const [order, setOrder] = useState<{ ids: number[]; at: number } | null>(null);
  const [moves, setMoves] = useState<ReadonlyMap<number, number>>(() => new Map());
  const [fresh, setFresh] = useState<ReadonlySet<number>>(() => new Set());

  const data = deck.data;
  const cards = (data?.cards ?? []).filter((c) => !gone.has(c.user_id));
  // React's "adjust state while rendering" pattern, as in the subletter's SwipeDeck.
  const modeChanged = data !== undefined && seenMode !== null && data.mode_label !== seenMode;
  if (data && data.mode_label !== seenMode) setSeenMode(data.mode_label);
  const waiting =
    repinAfter !== null && (deck.dataUpdatedAt <= repinAfter.at || (data?.cards ?? []).some((c) => c.user_id === repinAfter.id));
  if (repinAfter !== null && !waiting) setRepinAfter(null);
  const kept = modeChanged ? undefined : cards.find((c) => c.user_id === held);
  const top: Card | null = waiting ? null : (kept ?? cards[0] ?? null);
  if (!waiting && (top?.user_id ?? null) !== held) setHeld(top?.user_id ?? null);
  if (!waiting && stackHeight !== null) setStackHeight(null);
  if (data && order?.at !== deck.dataUpdatedAt) {
    const ids = data.cards.map((c) => c.user_id);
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

  // Keep today's top pick fixed for the demo day (root 11.4: per household; S1: the client posts it).
  const posted = useRef<string | null>(null);
  useEffect(() => {
    const pick = data?.top_pick_is_new ? data.top_pick_id : null;
    if (pick == null) return;
    const key = `${listingId}:${pick}`;
    if (posted.current === key) return;
    posted.current = key;
    const forget = () => {
      if (posted.current === key) posted.current = null;
    };
    api
      .topPick("listing", listingId, pick)
      .then((result) => {
        if (!result.ok) forget();
      })
      .catch(forget);
  }, [data, listingId, deck.dataUpdatedAt]);

  const speech = useSwipeAnnouncer(
    top?.user_id ?? null,
    waiting,
    top ? `${top.first_name}${top.school ? `, ${top.school}` : ""}, ${top.match_pct}% match` : null,
    "No more subletters in your deck right now.",
  );

  const commit = async (dir: SwipeDirection, reason: string | null = null) => {
    if (!top || busy) return;
    const card = top;
    const liked = dir === "like";
    setMotionState({ dir, back: false, reduce });
    setBusy(true);
    setRefusal(null);
    setGone((g) => new Set(g).add(card.user_id));
    setHeld(null);
    setRepinAfter({ at: deck.dataUpdatedAt, id: card.user_id });
    setStackHeight(stack.current?.offsetHeight ?? null);
    if (liked) holdBack(MATCH_KIND);
    const restore = (why: { message: string; next_step: string }) => {
      if (liked) releaseHoldBack(MATCH_KIND);
      speech.cancel();
      setMotionState({ dir, back: true, reduce });
      setGone((g) => {
        const next = new Set(g);
        next.delete(card.user_id);
        return next;
      });
      setHeld(card.user_id);
      setRepinAfter(null);
      setStackHeight(null);
      setRefusal(why);
    };
    try {
      const result = await api.swipeSubletter(listingId, {
        sublessor_id: sublessorId,
        subletter_id: card.user_id,
        liked,
        pass_reason: liked ? null : reason,
      });
      if (!result.ok) {
        restore({ message: result.message, next_step: result.next_step ?? "" });
        return;
      }
      const matchId = typeof result.data?.match_id === "number" ? result.data.match_id : null;
      speech.said(`${liked ? "Liked" : "Passed on"} ${card.first_name}.${result.data?.matched ? ` It's a match with ${card.first_name}!` : ""}`);
      if (result.data?.matched && matchId !== null) {
        holdBack(MATCH_KIND); // the overlay is the news here; the bell still lists it
        onMatch({ matchId, other: card.first_name, place });
      } else if (liked) {
        releaseHoldBack(MATCH_KIND);
      }
      for (const key of [keys.householdDeck(listingId), keys.listingLikes(listingId), keys.spotlight(listingId)])
        void queryClient.invalidateQueries({ queryKey: key });
      if (result.data?.matched) void queryClient.invalidateQueries({ queryKey: keys.matches(sublessorId) });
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

  const rest = cards.filter((c) => c.user_id !== top?.user_id);
  const queue = rest.map((c) => ({ id: c.user_id, title: c.first_name, detail: c.school ?? "", spoken: c.school ?? "school not given", pct: c.match_pct }));
  return (
    <div className="deck">
      <p className="deck__count">
        {data.mode_label} · {plural(cards.length, "subletter")} in your deck
      </p>
      {top === null && !waiting ? (
        <EmptyState title="No subletters to swipe right now" icon={<Users />}>
          {data.empty_message ?? "You've seen everyone for now. New profiles show up here as students sign up and fit your room's dates."}
        </EmptyState>
      ) : (
        <div className="split">
          <div className="deck__main">
            <UpNextStrip items={queue} moves={moves} arrivals={fresh} />
            <div className="deck__stack" ref={stack} style={stackHeight ? { minHeight: stackHeight } : undefined}>
              <AnimatePresence initial={false} custom={motionState}>
                {top && (
                  <DragCard
                    key={top.user_id}
                    dataId={{ "data-user-id": top.user_id }}
                    label={`Swipe card: ${top.first_name}`}
                    disabled={busy}
                    motion={motionState}
                    onCommit={(dir) => void commit(dir)}
                  >
                    <SubletterCard card={top} />
                  </DragCard>
                )}
              </AnimatePresence>
            </div>
            <div className="deck__actions">
              <SwipeButtons
                key={top?.user_id ?? "waiting"} // the pass-reason tray belongs to one card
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
            stacked
            items={queue}
            moves={moves}
            arrivals={fresh}
            emptyText="No more subletters after this one."
          />
        </div>
      )}
    </div>
  );
}
