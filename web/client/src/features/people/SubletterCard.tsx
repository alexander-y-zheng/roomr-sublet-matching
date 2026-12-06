import { CalendarDays, MessageSquareQuote, Star } from "lucide-react";
import type { SubletterCard as Card } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import { Badge, VerifiedBadge } from "../../design/Badge";
import { Chip } from "../../design/Chip";
import { TrustChain } from "../../design/TrustChain";
import { formatDateRange } from "../../format";
import { MatchPct, ReasonChips } from "../swipe/RoomCard";
import "./SubletterCard.css";

interface Props {
  card: Card;
}

/**
 * A subletter as the household sees them (web/CLAUDE.md 6.3, root 11.5): initials art (people never
 * get photos, R-IMG-01), first name, school, dates, the big match %, reasons and watch-outs from the
 * household side, the partial-overlap warning, the six answers, the note with their like, and the
 * student step of the chain of trust. Before a match the household sees nothing else: no email,
 * budget, work area or commute (R-PRIV-01; the card carries none of them).
 */
export function SubletterCard({ card }: Props) {
  return (
    <article className={card.top_pick ? "person person--pick" : "person"} aria-label={`Subletter ${card.first_name}`}>
      <div className="person__head">
        <Avatar name={card.first_name} size="lg" />
        <div className="person__title">
          <h2 className="person__name">{card.first_name}</h2>
          <p className="person__school">{card.school ?? "School not given"}</p>
          {card.top_pick && (
            <span className="person__pick">
              <Star aria-hidden="true" /> Top pick today
            </span>
          )}
        </div>
        <MatchPct pct={card.match_pct} />
      </div>
      {/* The reasons come right under the match %, so they're in view with it (L8-L9, web 5.2). */}
      <ReasonChips reasons={card.reasons} watchouts={card.watchouts} />
      {card.warning && (
        <p className="person__warning" role="note">
          {card.warning}
        </p>
      )}
      <p className="person__line">
        <CalendarDays aria-hidden="true" />
        <span>Needs a room {formatDateRange(card.start_date, card.end_date)}</span>
      </p>
      <div className="person__badges">
        <Badge tone="neutral">{card.badge}</Badge>
        {card.verified && <VerifiedBadge>School email verified</VerifiedBadge>}
        {card.is_audience && <Badge tone="sky">Audience profile</Badge>}
      </div>
      <TrustChain chain={card.trust} />
      <div>
        <p className="person__label">Answers</p>
        <ul className="person__chips" aria-label="Answers">
          {Object.entries(card.answers).map(([question, answer]) => (
            <li key={question}>
              <Chip kind="fact">
                {question}: {answer}
              </Chip>
            </li>
          ))}
        </ul>
      </div>
      {card.note && (
        <p className="person__note">
          <MessageSquareQuote aria-hidden="true" />
          <span>Note with their like: “{card.note}”</span>
        </p>
      )}
    </article>
  );
}
