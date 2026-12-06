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
  /** Cards new to the deck since the last read (a room that just went live), marked "New" briefly. */
  arrivals?: ReadonlySet<number>;
}

const NO_ARRIVALS: ReadonlySet<number> = new Set();

function rowClass(base: string, move: number, fresh: boolean): string {
  if (fresh) return `${base} ${base}--new`;
  if (move > 0) return `${base} ${base}--up`;
  if (move < 0) return `${base} ${base}--down`;
  return base;
}

function spokenMove(move: number, fresh: boolean): string {
  if (fresh) return ", new";
  return move ? `, moved ${move > 0 ? "up" : "down"} ${Math.abs(move)}` : "";
}

/** How many rows the slim strip above the card shows on a narrow window. */
export const STRIP_COUNT = 3;

/**
 * Up next on a narrow window (S9): below 760 px the full queue sits under the card, out of view at
 * 640 px, so a slim strip above the card shows the next three with their moves, and the narrator can
 * still say "watch the order change". It repeats the list below, so it is hidden from screen readers.
 * Hidden on wide windows (CSS), where the queue sits beside the card.
 */
export function UpNextStrip({ items, moves, arrivals = NO_ARRIVALS }: Props) {
  const reduce = useReduceMotion();
  if (items.length === 0) return null;
  return (
    <div className="upstrip" aria-hidden="true" data-testid="upnext-strip">
      <span className="upstrip__label">Up next</span>
      <ol className="upstrip__list">
        {items.slice(0, STRIP_COUNT).map((item) => {
          const move = moves.get(item.id) ?? 0;
          const fresh = arrivals.has(item.id);
          return (
            <motion.li
              key={item.id}
              layout={reduce ? false : "position"}
              transition={{ duration: 0.35, ease: "easeOut" }}
              className={rowClass("upstrip__item", move, fresh)}
            >
              <span className="upstrip__place">{item.title}</span>
              <span className="upstrip__pct">{item.pct}%</span>
              {fresh ? (
                <span className="upstrip__move">New</span>
              ) : (
                move !== 0 && (
                  <span className="upstrip__move">
                    {move > 0 ? <ArrowUp /> : <ArrowDown />}
                    {Math.abs(move)}
                  </span>
                )
              )}
            </motion.li>
          );
        })}
      </ol>
    </div>
  );
}

/**
 * The next five cards after the one on top (web/CLAUDE.md 5.3, "watch the order change"): after
 * every swipe the server re-ranks, the rows slide to their new places (layout animation), and each
 * moved row shows ▲ or ▼ with how many places it moved, its row flashing green (up) or amber (down).
 * A card new to the deck (a room that just went live) is marked "New".
 */
export function UpNext({
  items,
  moves,
  arrivals = NO_ARRIVALS,
  stacked = false,
  emptyText = "No more rooms after this one.",
}: Props & { emptyText?: string }) {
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
            const fresh = arrivals.has(item.id);
            return (
              <motion.li
                key={item.id}
                layout={reduce ? false : "position"}
                initial={fresh && !reduce ? { opacity: 0, scale: 0.96 } : false}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.35, ease: "easeOut" }}
                className={rowClass(stacked ? "upnext__row upnext__row--stacked" : "upnext__row", move, fresh)}
                aria-label={`${item.title}, ${item.spoken}, ${item.pct}% match${spokenMove(move, fresh)}`}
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
                {fresh && (
                  <motion.span className="upnext__move upnext__move--new" initial={{ opacity: 0 }} animate={{ opacity: 1 }} aria-hidden="true">
                    New
                  </motion.span>
                )}
                {!fresh && move !== 0 && (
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
