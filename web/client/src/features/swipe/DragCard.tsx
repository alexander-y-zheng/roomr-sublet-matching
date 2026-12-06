import { animate, motion, useIsPresent, useMotionValue, useTransform, type PanInfo } from "framer-motion";
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { ApiError } from "../../api/client";
import { rotationFor, stampOpacity, swipeDecision, type SwipeDirection } from "./threshold";

export interface Motion {
  dir: SwipeDirection;
  /** The card is coming back after a refusal (it springs back from the side it left by). */
  back: boolean;
  reduce: boolean;
}

export const variants = {
  enter: (m: Motion) =>
    m.back && !m.reduce ? { x: m.dir === "like" ? 420 : -420, opacity: 0, scale: 1 } : { x: 0, opacity: 0, scale: m.reduce ? 1 : 0.95 },
  center: { x: 0, opacity: 1, scale: 1, rotate: 0, transition: { type: "spring" as const, stiffness: 420, damping: 34 } },
  exit: (m: Motion) =>
    m.reduce
      ? { opacity: 0, transition: { duration: 0.2 } }
      : {
          x: (m.dir === "like" ? 1 : -1) * Math.max(700, typeof window === "undefined" ? 700 : window.innerWidth),
          rotate: m.dir === "like" ? 18 : -18,
          opacity: 0,
          transition: { duration: 0.3, ease: "easeIn" as const },
        },
};

interface DragProps {
  /** The data attribute that names the card's item (`data-listing-id`, `data-user-id`), for tests. */
  dataId: Record<`data-${string}`, number>;
  label: string;
  disabled: boolean;
  motion: Motion;
  onCommit: (dir: SwipeDirection) => void;
  children: ReactNode;
}

/** The card on top: it follows the pointer, tilts up to ±15° and shows the LIKE or PASS stamp as it
 * goes; a release past 120 px, or a fling, commits; a shorter release springs back (web 5.3). A tap
 * on the photo (under 8 px) still changes the photo (PhotoGallery). A card on its way out can't be
 * focused, clicked, dragged or read by assistive tech (`inert`); the deck's grid overlays it with
 * the next card. */
export function DragCard({ dataId, label, disabled, motion: m, onCommit, children }: DragProps) {
  const isPresent = useIsPresent();
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = ref.current;
    if (isPresent || !element) return;
    element.setAttribute("inert", ""); // React 18 has no `inert` prop
    return () => element.removeAttribute("inert");
  }, [isPresent]);
  const x = useMotionValue(0);
  const rotate = useTransform(x, (v) => (m.reduce ? 0 : rotationFor(v)));
  const like = useTransform(x, (v) => stampOpacity(v, "like"));
  const pass = useTransform(x, (v) => stampOpacity(v, "pass"));
  const onDragEnd = (_: unknown, info: PanInfo) => {
    const dir = swipeDecision(info.offset.x, info.velocity.x);
    if (dir) onCommit(dir);
    else void animate(x, 0, { type: "spring", stiffness: 500, damping: 32 });
  };
  return (
    <motion.div
      ref={ref}
      className="swipecard"
      aria-label={label}
      style={{ x, rotate }}
      custom={m}
      variants={variants}
      initial="enter"
      animate="center"
      exit="exit"
      drag={disabled || !isPresent ? false : "x"}
      dragMomentum={false}
      dragElastic={0.85}
      dragSnapToOrigin={false}
      onDragEnd={onDragEnd}
      data-testid="swipe-card"
      {...dataId}
    >
      <motion.span className="swipecard__stamp swipecard__stamp--like" style={{ opacity: like }} aria-hidden="true">
        LIKE
      </motion.span>
      <motion.span className="swipecard__stamp swipecard__stamp--pass" style={{ opacity: pass }} aria-hidden="true">
        PASS
      </motion.span>
      {children}
    </motion.div>
  );
}

/** A request that failed outright (network, a 4xx) as a refusal with a next step (R-UX-01). */
export function failure(error: unknown): { message: string; next_step: string } {
  if (error instanceof ApiError) return { message: error.message, next_step: error.nextStep || "Try again, or reload the window." };
  return { message: "Something went wrong on our side.", next_step: "Try again, or reload the window." };
}

