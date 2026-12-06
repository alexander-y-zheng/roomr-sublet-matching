import { motion } from "framer-motion";
import { Sparkles } from "lucide-react";
import { useReduceMotion } from "../../design/motion";
import { plural } from "../../format";
import "./LearningBar.css";

interface Props {
  nSwipes: number;
  /** The CF weight w = n / (n + 10) in hybrid mode, 0 otherwise (root 11.2, R-ML-03). */
  cfWeight: number;
  modeLabel: string;
  /** Rooms left in the deck ("43 rooms in your deck"), when it has any. */
  roomsLeft?: number | null;
}

/** "Learning from your swipes: n" and the weight of the swipe history as a sky bar that grows with
 * every swipe (web/CLAUDE.md 5.3; the runbook's "blue bar"), plus the mode that ranked the deck
 * (R-ML-01). */
export function LearningBar({ nSwipes, cfWeight, modeLabel, roomsLeft = null }: Props) {
  const reduce = useReduceMotion();
  const pct = Math.round(Math.max(0, Math.min(1, cfWeight)) * 100);
  return (
    <section className="learning" aria-label="Learning from your swipes">
      <div className="learning__row">
        <p className="learning__count">
          <Sparkles aria-hidden="true" />
          <span>
            Learning from your swipes: <strong>{nSwipes}</strong>
          </span>
        </p>
        <p className="learning__mode">{modeLabel}</p>
      </div>
      <div
        className="learning__track"
        role="progressbar"
        aria-label="Weight of your swipe history"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
      >
        <motion.div
          className="learning__fill"
          initial={false}
          animate={{ width: `${pct}%` }}
          transition={{ duration: reduce ? 0 : 0.5, ease: "easeOut" }}
        />
      </div>
      <p className="learning__weight">
        Weight of your swipe history: {pct}%{roomsLeft ? ` · ${plural(roomsLeft, "room")} in your deck` : ""}
      </p>
    </section>
  );
}
