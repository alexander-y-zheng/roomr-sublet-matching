import { motion } from "framer-motion";
import { ArrowDown, ArrowUp } from "lucide-react";
import { Badge } from "../../design/Badge";
import { useReduceMotion } from "../../design/motion";
import "./UpNext.css";

export const UP_NEXT_COUNT = 5;

/** One row: a room (neighborhood, rent) or a subletter (first name, school), with its match %. */
export interface UpNextItem {
  id: number;
  title: string;
  /** The second column: the rent on the subletter's deck, the school on a household's. */
  detail: string;
  /** How the row reads to a screen reader after the title ("$1,150 a month"). */
  spoken: string;
  pct: number;
}

interface Props {
  items: UpNextItem[];
  /** People (a household's deck): the school goes under the first name, since a long school name
   * would crowd the name out of its column. */
  stacked?: boolean;
  /** Places each room moved in the last re-rank (positive is up), shown briefly as ▲ / ▼. */
  moves: ReadonlyMap<number, number>;
}

/**
 * The next five cards after the one on top (web/CLAUDE.md 5.3, "watch the order change"): after
 * every swipe the server re-ranks, the rows slide to their new places (layout animation), and each
 * moved row shows ▲ or ▼ with how many places it moved.
 */
export function UpNext({ items, moves, stacked = false, emptyText = "No more rooms after this one." }: Props & { emptyText?: string }) {
  const reduce = useReduceMotion();
  return (
    <section className="upnext" aria-labelledby="upnext-title">
      <div className="upnext__head">
        <h2 id="upnext-title" className="upnext__title">
          Up next
        </h2>
        <Badge tone="neutral">All synthetic</Badge>
      </div>
      {items.length === 0 ? (
        <p className="upnext__empty">{emptyText}</p>
      ) : (
        <ol className="upnext__list" aria-label="Up next">
          {items.slice(0, UP_NEXT_COUNT).map((item) => {
            const move = moves.get(item.id) ?? 0;
            return (
              <motion.li
                key={item.id}
                layout={reduce ? false : "position"}
                transition={{ duration: 0.35, ease: "easeOut" }}
                className={stacked ? "upnext__row upnext__row--stacked" : "upnext__row"}
                aria-label={`${item.title}, ${item.spoken}, ${item.pct}% match${
                  move ? `, moved ${move > 0 ? "up" : "down"} ${Math.abs(move)}` : ""
                }`}
              >
                {stacked ? (
                  <span className="upnext__who">
                    <span className="upnext__place">{item.title}</span>
                    <span className="upnext__detail">{item.detail}</span>
                  </span>
                ) : (
                  <>
                    <span className="upnext__place">{item.title}</span>
                    <span className="upnext__rent">{item.detail}</span>
                  </>
                )}
                <span className="upnext__pct">{item.pct}%</span>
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
