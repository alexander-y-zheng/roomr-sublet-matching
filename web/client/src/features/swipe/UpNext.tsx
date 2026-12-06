import { motion } from "framer-motion";
import { ArrowDown, ArrowUp } from "lucide-react";
import type { ListingCard } from "../../api/client";
import { useReduceMotion } from "../../design/motion";
import { formatMoney } from "../../format";
import "./UpNext.css";

export const UP_NEXT_COUNT = 5;

interface Props {
  cards: ListingCard[];
  /** Places each room moved in the last re-rank (positive is up), shown briefly as ▲ / ▼. */
  moves: ReadonlyMap<number, number>;
}

/**
 * The next five rooms after the card on top (web/CLAUDE.md 5.3, "watch the order change"): after
 * every swipe the server re-ranks, the rows slide to their new places (layout animation), and each
 * moved row shows ▲ or ▼ with how many places it moved.
 */
export function UpNext({ cards, moves }: Props) {
  const reduce = useReduceMotion();
  return (
    <section className="upnext" aria-labelledby="upnext-title">
      <h2 id="upnext-title" className="upnext__title">
        Up next
      </h2>
      {cards.length === 0 ? (
        <p className="upnext__empty">No more rooms after this one.</p>
      ) : (
        <ol className="upnext__list" aria-label="Up next">
          {cards.slice(0, UP_NEXT_COUNT).map((card) => {
            const move = moves.get(card.listing_id) ?? 0;
            return (
              <motion.li
                key={card.listing_id}
                layout={reduce ? false : "position"}
                transition={{ duration: 0.35, ease: "easeOut" }}
                className="upnext__row"
                aria-label={`${card.neighborhood}, ${formatMoney(card.rent)} a month, ${card.match_pct}% match${
                  move ? `, moved ${move > 0 ? "up" : "down"} ${Math.abs(move)}` : ""
                }`}
              >
                <span className="upnext__place">{card.neighborhood}</span>
                <span className="upnext__rent">{formatMoney(card.rent)}</span>
                <span className="upnext__pct">{card.match_pct}%</span>
                {move !== 0 && (
                  <motion.span
                    className={move > 0 ? "upnext__move upnext__move--up" : "upnext__move upnext__move--down"}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    aria-hidden="true"
                  >
                    {move > 0 ? <ArrowUp /> : <ArrowDown />}
                    {Math.abs(move)}
                  </motion.span>
                )}
              </motion.li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
