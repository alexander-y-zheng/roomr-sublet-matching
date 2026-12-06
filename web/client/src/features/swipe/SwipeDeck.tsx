import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, animate, motion, useMotionValue, useTransform, type PanInfo } from "framer-motion";
import { forwardRef, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, keys, type ListingCard, type ListingDeck } from "../../api/client";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { holdBack, releaseHoldBack } from "../notifications/holdBack";
import { LearningBar } from "./LearningBar";
import { RoomCard } from "./RoomCard";
import { SwipeButtons, type PassReason } from "./SwipeButtons";
import { openingPhoto, rankMoves, rotationFor, stampOpacity, swipeDecision, type SwipeDirection } from "./threshold";
import { UpNext } from "./UpNext";
import "./SwipeDeck.css";

export const MATCH_KIND = "match_created";
const MOVES_SHOWN_MS = 3000; // how long ▲ / ▼ stay on a moved Up next row

export interface MatchNews {
  matchId: number;
  other: string;
  place: string;
}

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

interface Motion {
  dir: SwipeDirection;
  /** The card is coming back after a refusal (it springs back from the side it left by). */
  back: boolean;
  reduce: boolean;
}

const variants = {
  enter: (m: Motion) =>
    m.back && !m.reduce ? { x: m.dir === "like" ? 420 : -420, opacity: 0, scale: 1 } : { x: 0, opacity: 0, scale: m.reduce ? 1 : 0.95 },
  center: { x: 0, opacity: 1, scale: 1, rotate: 0, transition: { type: "spring" as const, stiffness: 420, damping: 34 } },
  exit: (m: Motion) =>
    m.reduce
      ? { opacity: 0, transition: { duration: 0.2 } }
      : {
          x: (m.dir === "like" ? 1 : -1) * Math.max(700, typeof window === "undefined" ? 700 : window.innerWidth),
          rotate: m.dir === "like" ? 18 : -18,
          opacity: 0,
          transition: { duration: 0.3, ease: "easeIn" as const },
        },
};

interface DragProps {
  listingId: number;
  label: string;
  disabled: boolean;
  motion: Motion;
  onCommit: (dir: SwipeDirection) => void;
  children: ReactNode;
}

/** The card on top: it follows the pointer, tilts up to ±15° and shows the LIKE or PASS stamp as it
 * goes; a release past 120 px, or a fling, commits; a shorter release springs back (web 5.3). A tap
 * on the photo (under 8 px) still changes the photo (PhotoGallery). */
const DragCard = forwardRef<HTMLDivElement, DragProps>(function DragCard({ listingId, label, disabled, motion: m, onCommit, children }, ref) {
  const x = useMotionValue(0);
  const rotate = useTransform(x, (v) => (m.reduce ? 0 : rotationFor(v)));
  const like = useTransform(x, (v) => stampOpacity(v, "like"));
  const pass = useTransform(x, (v) => stampOpacity(v, "pass"));
  const onDragEnd = (_: unknown, info: PanInfo) => {
    const dir = swipeDecision(info.offset.x, info.velocity.x);
    if (dir) onCommit(dir);
    else void animate(x, 0, { type: "spring", stiffness: 500, damping: 32 });
  };
  return (
    <motion.div
      ref={ref}
      className="swipecard"
      aria-label={label}
      style={{ x, rotate }}
      custom={m}
      variants={variants}
      initial="enter"
      animate="center"
      exit="exit"
      drag={disabled ? false : "x"}
      dragMomentum={false}
      dragElastic={0.85}
      dragSnapToOrigin={false}
      onDragEnd={onDragEnd}
      data-testid="swipe-card"
      data-listing-id={listingId}
    >
      <motion.span className="swipecard__stamp swipecard__stamp--like" style={{ opacity: like }} aria-hidden="true">
        LIKE
      </motion.span>
      <motion.span className="swipecard__stamp swipecard__stamp--pass" style={{ opacity: pass }} aria-hidden="true">
        PASS
      </motion.span>
      {children}
    </motion.div>
  );
});

/** A request that failed outright (network, a 4xx) as a refusal with a next step (R-UX-01). */
function failure(error: unknown): { message: string; next_step: string } {
  if (error instanceof ApiError) return { message: error.message, next_step: error.nextStep || "Try again, or reload the window." };
  return { message: "Something went wrong on our side.", next_step: "Try again, or reload the window." };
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
    }
    setOrder({ ids, at: deck.dataUpdatedAt });
  }

  useEffect(() => {
    if (moves.size === 0) return;
    const timer = window.setTimeout(() => setMoves(new Map()), MOVES_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [moves]);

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
  return (
    <div className="deck">
      <LearningBar nSwipes={data.n_swipes} cfWeight={data.cf_weight} modeLabel={data.mode_label} roomsLeft={cards.length} />
      {top === null && !waiting ? (
        empty(data)
      ) : (
        <div className="split">
          <div className="deck__main">
            <div className="deck__stack" ref={stack} style={stackHeight ? { minHeight: stackHeight } : undefined}>
              <AnimatePresence initial={false} custom={motionState} mode="popLayout">
                {top && (
                  <DragCard
                    key={top.listing_id}
                    listingId={top.listing_id}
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
          <UpNext cards={rest} moves={moves} />
        </div>
      )}
    </div>
  );
}
