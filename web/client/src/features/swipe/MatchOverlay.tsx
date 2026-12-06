import confetti from "canvas-confetti";
import { motion } from "framer-motion";
import { MessageCircle } from "lucide-react";
import { useEffect, useRef } from "react";
import { Avatar } from "../../design/Avatar";
import { Button } from "../../design/Button";
import { useReduceMotion } from "../../design/motion";
import "./MatchOverlay.css";

const CONFETTI_COLORS = ["#e8735a", "#5e9b6e", "#f3b9a2", "#b9d6bf"]; // coral and sage (5.3)

interface Props {
  me: string;
  other: string;
  place: string;
  onOpenChat: () => void;
  onKeepSwiping: () => void;
}

/**
 * "It's a match!" (web/CLAUDE.md 5.3): a full-window overlay in the window that made the match,
 * with both people's initials sliding together, a short coral and sage confetti burst, and **Open
 * chat** / **Keep swiping**. Escape keeps swiping. Reduced motion: no confetti, a fade.
 */
export function MatchOverlay({ me, other, place, onOpenChat, onKeepSwiping }: Props) {
  const reduce = useReduceMotion();
  const openChat = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    openChat.current?.focus();
    if (reduce) return;
    try {
      void confetti({ particleCount: 90, spread: 75, startVelocity: 38, origin: { y: 0.45 }, colors: CONFETTI_COLORS, disableForReducedMotion: true });
    } catch {
      // no canvas (a test, an old browser): the overlay is the news anyway
    }
  }, [reduce]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onKeepSwiping();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onKeepSwiping]);
  const slide = reduce ? 0 : 60;
  return (
    <motion.div
      className="match"
      role="dialog"
      aria-modal="true"
      aria-labelledby="match-title"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.2 }}
    >
      <div className="match__panel">
        <div className="match__people" aria-hidden="true">
          <motion.span initial={{ x: -slide, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.45, ease: "easeOut" }}>
            <Avatar name={me} size="lg" />
          </motion.span>
          <motion.span initial={{ x: slide, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.45, ease: "easeOut" }}>
            <Avatar name={other} size="lg" />
          </motion.span>
        </div>
        <h2 id="match-title" className="match__title">
          It&apos;s a match!
        </h2>
        <p className="match__text">
          You and {other} both said yes to the room in {place}. Chat is open.
        </p>
        <div className="match__actions">
          <Button ref={openChat} size="lg" icon={<MessageCircle />} onClick={onOpenChat}>
            Open chat
          </Button>
          <Button size="lg" variant="secondary" onClick={onKeepSwiping}>
            Keep swiping
          </Button>
        </div>
      </div>
    </motion.div>
  );
}
