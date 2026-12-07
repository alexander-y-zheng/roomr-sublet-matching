import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Heart } from "lucide-react";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult, type ListingCard } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { EmptyState } from "../../design/EmptyState";
import { NewRow, NewRows } from "../../design/NewRow";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { formatMoney } from "../../format";
import { holdBack, releaseHoldBack } from "../../features/notifications/holdBack";
import { RoomCard } from "../../features/swipe/RoomCard";
import { MATCH_KIND, type MatchNews } from "../../features/swipe/SwipeDeck";
import { SwipeButtons, type PassReason } from "../../features/swipe/SwipeButtons";

interface Props {
  userId: number;
  reasons: PassReason[];
  onMatch: (news: MatchNews) => void;
}

/**
 * Likes you (web/CLAUDE.md 6.2, L10): rooms whose household liked this profile, best match first.
 * **Review** opens one in a held area that the live refresh never swaps out, with **♥ Like** /
 * **✕ Pass**; a like makes the match.
 */
export function LikesYou({ userId, reasons, onMatch }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const likes = useQuery({ queryKey: keys.likesYou(userId), queryFn: () => api.likesYou(userId) });
  // A copy of the card picked for review: the live refresh never swaps it out under the driver.
  const [reviewing, setReviewing] = useState<ListingCard | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const cards = likes.data ?? [];
  const card = reviewing;

  const swipe = async (liked: boolean, reason: string | null) => {
    if (!card || busy) return;
    setBusy(true);
    setRefusal(null);
    if (liked) holdBack(MATCH_KIND);
    try {
      const result = await api.swipe(userId, { listing_id: card.listing_id, liked, pass_reason: liked ? null : reason });
      if (!result.ok) {
        if (liked) releaseHoldBack(MATCH_KIND);
        setRefusal(result);
        return;
      }
      setReviewing(null);
      const matchId = typeof result.data?.match_id === "number" ? result.data.match_id : null;
      if (result.data?.matched && matchId !== null) {
        holdBack(MATCH_KIND);
        onMatch({ matchId, other: card.sublessor_name, place: card.neighborhood });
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
      for (const key of [keys.likesYou(userId), keys.deck(userId), keys.matches(userId)]) void queryClient.invalidateQueries({ queryKey: key });
    }
  };

  if (likes.isError) return <Refusal message="Couldn't load who liked you." nextStep="Reload the window." />;
  if (!likes.data) return <p aria-busy="true">Loading…</p>;
  if (card) {
    return (
      <div className="likes__review">
        <Button variant="ghost" size="sm" icon={<ArrowLeft />} onClick={() => setReviewing(null)}>
          Back to the list
        </Button>
        <RoomCard card={card} />
        <SwipeButtons reasons={reasons} busy={busy} onPass={(reason) => void swipe(false, reason)} onLike={() => void swipe(true, null)} />
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </div>
    );
  }
  return (
    <div className="likes">
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      {cards.length === 0 ? (
        <EmptyState title="No likes yet" icon={<Heart />}>
          When a household likes your profile, their room lands here. Like it back and you&apos;re matched.
        </EmptyState>
      ) : (
        <ul className="likes__list" aria-label="Rooms whose household liked you">
          <NewRows>
            {cards.map((c) => (
              <NewRow key={c.listing_id} className="likes__row">
                <span className="likes__pct">{c.match_pct}%</span>
                <span className="likes__what">
                  <strong>{c.neighborhood}</strong> · {formatMoney(c.rent)}/month · {c.sublessor_name} <Badge tone="neutral">{c.badge}</Badge>
                </span>
                <Button size="sm" onClick={() => setReviewing(c)} aria-label={`Review ${c.neighborhood}, ${c.sublessor_name}`}>
                  Review
                </Button>
              </NewRow>
            ))}
          </NewRows>
        </ul>
      )}
    </div>
  );
}
