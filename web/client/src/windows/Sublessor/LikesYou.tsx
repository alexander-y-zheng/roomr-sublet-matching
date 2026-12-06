import { useQuery } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import { api, keys, type SubletterCard } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { EmptyState } from "../../design/EmptyState";
import { Refusal } from "../../design/Refusal";

interface Props {
  listingId: number;
  onReview: (card: SubletterCard) => void;
}

/**
 * Likes you (web/CLAUDE.md 6.3, L10, F9): subletters who liked this room, best match first, with
 * their school and the note they left. **Review** opens one in the held area for ♥ Like / ✕ Pass; a
 * like makes the match, a pass makes nothing and the subletter sees nothing (R-MATCH-01).
 */
export function LikesYou({ listingId, onReview }: Props) {
  const likes = useQuery({ queryKey: keys.listingLikes(listingId), queryFn: () => api.listingLikes(listingId) });
  if (likes.isError) return <Refusal message="Couldn't load who liked your room." nextStep="Reload the window." />;
  if (!likes.data) return <p aria-busy="true">Loading…</p>;
  if (likes.data.length === 0) {
    return (
      <EmptyState title="No likes yet" icon={<Heart />}>
        Subletters who like your room show up here, best match first. A match needs a like from both sides.
      </EmptyState>
    );
  }
  return (
    <ul className="likes__list" aria-label="Subletters who liked your room">
      {likes.data.map((c) => (
        <li key={c.user_id} className="likes__row">
          <span className="likes__pct">{c.match_pct}%</span>
          <span className="likes__what">
            <strong>{c.first_name}</strong>
            {c.school ? ` · ${c.school}` : ""} {c.is_audience && <Badge tone="sky">Audience profile</Badge>}
            {c.note && <span className="likes__note">“{c.note}”</span>}
          </span>
          <Button size="sm" onClick={() => onReview(c)} aria-label={`Review ${c.first_name}`}>
            Review
          </Button>
        </li>
      ))}
    </ul>
  );
}
