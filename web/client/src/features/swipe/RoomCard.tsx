import { motion } from "framer-motion";
import { CalendarDays, Star, TrainFront, Users } from "lucide-react";
import { useEffect, useState } from "react";
import type { ListingCard, Reason } from "../../api/client";
import { Badge, SyntheticBadge, VerifiedBadge } from "../../design/Badge";
import { Chip } from "../../design/Chip";
import { PhotoGallery } from "../../design/PhotoGallery";
import { TrustChain } from "../../design/TrustChain";
import { useReduceMotion } from "../../design/motion";
import { formatDateRange, formatMoney } from "../../format";
import "./RoomCard.css";

export const ROOM_TYPES: Record<string, string> = {
  private_room: "Private room",
  shared_room: "Shared room",
  entire_unit: "Entire unit",
};

interface Props {
  card: ListingCard;
  /** The photo the carousel opens on (S11: `photo_start`, or the next one, `openingPhoto`). */
  photoStart?: number;
  /** "♥ this detail": the fact chip a like targets (one at most), and its toggle. */
  likedDetail?: string | null;
  onToggleDetail?: (fact: string) => void;
  /** CF reasons this window has already shown: a new one fades in with a sky accent (5.3). */
  seenCf?: Set<number>;
}

/** The match % and its label, at least 64 px (readable from the back row, web/CLAUDE.md 5.2). */
export function MatchPct({ pct }: { pct: number }) {
  return (
    <p className="room__pct" aria-label={`${pct}% match`}>
      <span className="room__pct-num">{pct}%</span>
      <span className="room__pct-word">match</span>
    </p>
  );
}

/** Reasons in sage ("Because you liked the room in ..." in sky, the learning color) and watch-outs
 * in amber, at least 18 px (R-ML-02: every one is a fact from the data). */
export function ReasonChips({ reasons, watchouts, cfFresh = false }: { reasons: Reason[]; watchouts: Reason[]; cfFresh?: boolean }) {
  const reduce = useReduceMotion();
  return (
    <div className="room__why">
      {reasons.length > 0 && (
        <ul className="room__reasons" aria-label="Why it fits">
          {reasons.map((r) => (
            <li key={`r-${r.feature}-${r.text}`}>
              {r.feature === "cf" ? (
                <motion.span
                  className="room__cf"
                  initial={cfFresh ? { opacity: 0, y: reduce ? 0 : 6 } : false}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.45 }}
                >
                  <Chip kind="cf" size="lg">
                    {r.text}
                  </Chip>
                </motion.span>
              ) : (
                <Chip kind="reason" size="lg">
                  {r.text}
                </Chip>
              )}
            </li>
          ))}
        </ul>
      )}
      {watchouts.length > 0 && (
        <ul className="room__reasons" aria-label="Watch out">
          {watchouts.map((w) => (
            <li key={`w-${w.feature}-${w.text}`}>
              <Chip kind="watchout" size="lg">
                {w.text}
              </Chip>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * A Roomr room as the subletter sees it (web/CLAUDE.md 6.2): illustrative photos, neighborhood,
 * rent, dates ("dates set for the demo" when they aren't the poster's own), the big match %, 2–3
 * reasons and 1–2 watch-outs, the partial-overlap warning, the owner and tenant steps of the chain
 * of trust, the Synthetic badge, today's top pick, and the room's facts, likeable one at a time.
 * Never an address, link or scraped identifier (R-DATA-01): the card has none to show.
 */
export function RoomCard({ card, photoStart, likedDetail = null, onToggleDetail, seenCf }: Props) {
  // Whether this card's CF reason is new to this window, decided once when the card first renders
  // (the deck keys each card by its room, so a new room is a new card).
  const hasCf = card.reasons.some((r) => r.feature === "cf");
  const [fresh] = useState(() => Boolean(seenCf && hasCf && !seenCf.has(card.listing_id)));
  useEffect(() => {
    if (hasCf) seenCf?.add(card.listing_id);
  }, [hasCf, seenCf, card.listing_id]);
  const roommates = card.roommate_names.length ? card.roommate_names.join(", ") : "none";
  return (
    <article className={card.top_pick ? "room room--pick" : "room"} aria-label={`Room in ${card.neighborhood}`}>
      <PhotoGallery photos={card.photos} neighborhood={card.neighborhood} start={photoStart ?? card.photo_start} />
      <div className="room__body">
        <div className="room__head">
          <div className="room__title">
            <h2 className="room__place">{card.neighborhood}</h2>
            <p className="room__rent">
              {formatMoney(card.rent)}
              <span>/month</span>
              {card.top_pick && (
                <span className="room__pick">
                  <Star aria-hidden="true" /> Top pick today
                </span>
              )}
            </p>
          </div>
          <MatchPct pct={card.match_pct} />
        </div>
        {/* The reasons come right under the match %, so they're in view with it (L4, web 5.2). */}
        <ReasonChips reasons={card.reasons} watchouts={card.watchouts} cfFresh={fresh} />
        {card.warning && (
          <p className="room__warning" role="note">
            {card.warning}
          </p>
        )}
        <p className="room__line">
          <CalendarDays aria-hidden="true" />
          <span>
            {formatDateRange(card.start_date, card.end_date)}
            {card.dates_adjusted && <em className="room__adjusted"> (dates set for the demo)</em>}
            {" · "}
            {ROOM_TYPES[card.room_type] ?? card.room_type}
          </span>
        </p>
        <p className="room__line">
          <TrainFront aria-hidden="true" />
          <span>{card.commute_label}</span>
        </p>
        <TrustChain chain={card.trust} />
        <div className="room__badges">
          <Badge tone="neutral">{card.badge}</Badge>
          {card.sublessor_verified && <VerifiedBadge>Sublessor verified</VerifiedBadge>}
        </div>
        <p className="room__who">
          <Users aria-hidden="true" />
          <span>
            Sublessor: {card.sublessor_name}
            {card.sublessor_school ? `, ${card.sublessor_school}` : ""} · Roommates staying: {roommates}{" "}
            <SyntheticBadge />
          </span>
        </p>
        {card.facts.length > 0 && (
          <div className="room__facts">
            <p className="room__label">{onToggleDetail ? "Room facts: ♥ a detail you like (optional)" : "Room facts"}</p>
            <ul className="room__chips">
              {card.facts.map((fact) => (
                <li key={fact}>
                  {onToggleDetail ? (
                    <Chip kind="fact" onToggle={() => onToggleDetail(fact)} pressed={likedDetail === fact}>
                      {fact}
                    </Chip>
                  ) : (
                    <Chip kind="fact">{fact}</Chip>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="room__household">
          <p className="room__label">Household</p>
          <ul className="room__chips">
            {Object.entries(card.household).map(([question, answer]) => (
              <li key={question}>
                <Chip kind="fact">
                  {question}: {answer}
                </Chip>
              </li>
            ))}
          </ul>
        </div>
        <p className="room__description">{card.generated_description}</p>
        {card.listing_text && <p className="room__text">From the sublessor: “{card.listing_text}”</p>}
      </div>
    </article>
  );
}
