import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult, type Spotlight, type SubletterCard as Card, type SubletterDeck } from "../../api/client";
import { Button } from "../../design/Button";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import type { MatchNews } from "../../features/deals/MatchBanner";
import { holdBack, releaseHoldBack } from "../../features/notifications/holdBack";
import { SubletterCard } from "../../features/people/SubletterCard";
import { MATCH_KIND } from "../../features/swipe/SwipeDeck";
import { SwipeButtons, type PassReason } from "../../features/swipe/SwipeButtons";

/** A profile picked for review from the spotlight or Likes you: a copy, so the live refresh never
 * swaps it out under the driver (root 14.1, step 7 decision 4). */
export interface Reviewing {
  card: Card;
  from: "spotlight" | "likes";
}

interface Props {
  reviewing: Reviewing;
  listingId: number;
  sublessorId: number;
  place: string;
  reasons: PassReason[];
  onDone: () => void;
  onMatch: (news: MatchNews) => void;
}

/**
 * The held area (web/CLAUDE.md 6.3): one subletter's card with **♥ Like** / **✕ Pass** for this
 * room. A like that completes a mutual like makes the match (R-MATCH-01): the overlay shows here and
 * the subletter's window gets a banner. A refusal keeps the card and says what to do (R-UX-01).
 */
export function ReviewPanel({ reviewing, listingId, sublessorId, place, reasons, onDone, onMatch }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const card = reviewing.card;

  const swipe = async (liked: boolean, reason: string | null) => {
    if (busy) return;
    setBusy(true);
    setRefusal(null);
    if (liked) holdBack(MATCH_KIND);
    try {
      const result = await api.swipeSubletter(listingId, {
        sublessor_id: sublessorId,
        subletter_id: card.user_id,
        liked,
        pass_reason: liked ? null : reason,
      });
      if (!result.ok) {
        if (liked) releaseHoldBack(MATCH_KIND);
        setRefusal(result);
        return;
      }
      // The swipe is recorded: drop this profile from the cached deck and Likes you and mark the
      // spotlight, so nothing offers it again while the refetch is on its way.
      queryClient.setQueryData<Spotlight | null>(keys.spotlight(listingId), (s) =>
        s && s.card?.user_id === card.user_id ? { ...s, household_liked: liked } : s,
      );
      queryClient.setQueryData<SubletterDeck>(keys.householdDeck(listingId), (d) =>
        d ? { ...d, cards: d.cards.filter((c) => c.user_id !== card.user_id) } : d,
      );
      queryClient.setQueryData<Card[]>(keys.listingLikes(listingId), (l) => l?.filter((c) => c.user_id !== card.user_id));
      onDone();
      const matchId = typeof result.data?.match_id === "number" ? result.data.match_id : null;
      if (result.data?.matched && matchId !== null) {
        holdBack(MATCH_KIND); // the overlay is the news here; the bell still lists it
        onMatch({ matchId, other: card.first_name, place });
      } else {
        if (liked) releaseHoldBack(MATCH_KIND);
        push({ title: result.message, tone: "sage", kind: "result" });
      }
    } catch (error) {
      if (liked) releaseHoldBack(MATCH_KIND);
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(false);
      for (const key of [keys.spotlight(listingId), keys.listingLikes(listingId), keys.householdDeck(listingId), keys.matches(sublessorId)])
        void queryClient.invalidateQueries({ queryKey: key });
    }
  };

  return (
    <section className="review" aria-label={`Reviewing ${card.first_name}`}>
      <div className="review__head">
        <h2 className="review__title">Reviewing {card.first_name}</h2>
        <Button variant="ghost" size="sm" icon={<ArrowLeft />} onClick={onDone}>
          {reviewing.from === "likes" ? "Back to the list" : "Back"}
        </Button>
      </div>
      <SubletterCard card={card} />
      <div className="deck__actions">
        <SwipeButtons reasons={reasons} busy={busy} onPass={(reason) => void swipe(false, reason)} onLike={() => void swipe(true, null)} />
      </div>
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
    </section>
  );
}
