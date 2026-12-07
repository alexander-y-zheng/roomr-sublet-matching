import { useQuery } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import { api, keys, type SubletterCard } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import { Badge, SyntheticBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { EmptyState } from "../../design/EmptyState";
import { NewRow, NewRows } from "../../design/NewRow";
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
        Subletters who like your room land here, best match first. Like one back and it&apos;s a match.
      </EmptyState>
    );
  }
  return (
    <ul className="likes__list" aria-label="Subletters who liked your room">
      <NewRows>
        {likes.data.map((c) => (
          <NewRow key={c.user_id} className="likes__row">
            <Avatar name={c.first_name} size="sm" />
            <span className="likes__what likes__what--person">
              <strong>{c.first_name}</strong>
              {c.school ? ` · ${c.school}` : ""} <SyntheticBadge /> {c.is_audience && <Badge tone="sky">Audience profile</Badge>}
              {c.note && <span className="likes__note">“{c.note}”</span>}
            </span>
            <span className="likes__pct">{c.match_pct}%</span>
            <Button size="sm" onClick={() => onReview(c)} aria-label={`Review ${c.first_name}`}>
              Review
            </Button>
          </NewRow>
        ))}
      </NewRows>
    </ul>
  );
}
