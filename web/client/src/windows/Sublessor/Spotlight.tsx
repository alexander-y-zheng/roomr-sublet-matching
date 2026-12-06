import { useQuery } from "@tanstack/react-query";
import { Heart, Spotlight as SpotlightIcon } from "lucide-react";
import { api, keys, type SubletterCard } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import { Badge, StatusBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { MatchPct, ReasonChips } from "../../features/swipe/RoomCard";

interface Props {
  listingId: number;
  /** **Swipe on this profile**: the window moves the card into the held area. */
  onReview: (card: SubletterCard) => void;
}

/**
 * The audience spotlight (web/CLAUDE.md 6.3, root 11.4, L8-L9), pinned above the deck whenever an
 * audience profile exists: its match % for this room, its rank in this household's list ("Ranked #3
 * of 52 for this room"), and its reasons and watch-outs from the household side only (R-PRIV-01), so
 * the audience finds its profile whatever its rank. **Swipe on this profile** opens it in the held
 * area for ♥ Like / ✕ Pass.
 */
export function Spotlight({ listingId, onReview }: Props) {
  const spot = useQuery({ queryKey: keys.spotlight(listingId), queryFn: () => api.spotlight(listingId) });
  const s = spot.data;
  if (spot.isError) return <Refusal message="Couldn't load the audience profile." nextStep="Reload the window." />;
  if (!s) return null;
  const card = s.card;
  return (
    <Card className="spot" highlight aria-label="Audience profile">
      <div className="spot__top">
        <p className="spot__kicker">
          <SpotlightIcon aria-hidden="true" /> Audience profile <span className="spot__demo">(demo mode)</span>
        </p>
        <p className="spot__rank">{s.message}</p>
      </div>
      {card && (
        <>
          <div className="spot__head">
            <Avatar name={card.first_name} size="md" />
            <div className="spot__who">
              <h2 className="spot__name">{card.first_name}</h2>
              <p className="spot__school">{card.school ?? "School not given"}</p>
              <div className="spot__badges">
                <Badge tone="neutral">{card.badge}</Badge>
                <Badge tone="sky">Audience profile</Badge>
              </div>
            </div>
            <MatchPct pct={card.match_pct} />
          </div>
          <ReasonChips reasons={card.reasons} watchouts={card.watchouts} />
          {card.warning && (
            <p className="person__warning" role="note">
              {card.warning}
            </p>
          )}
        </>
      )}
      <div className="spot__act">
        {s.household_liked === true ? (
          <StatusBadge status="approved" label="You liked this profile." />
        ) : s.household_liked === false ? (
          <StatusBadge status="cancelled" label="You passed on this profile." />
        ) : card && s.eligible ? (
          <Button icon={<Heart />} onClick={() => onReview(card)}>
            Swipe on this profile
          </Button>
        ) : null}
      </div>
    </Card>
  );
}
