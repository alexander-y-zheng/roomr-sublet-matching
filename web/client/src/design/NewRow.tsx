import { AnimatePresence, motion } from "framer-motion";
import type { ReactNode } from "react";
import { useReduceMotion } from "./motion";

/**
 * A list whose new rows animate in (web/CLAUDE.md 5.3, "new rows in queues and chat animate in"):
 * rows present on first view just show; a row added later slides down into place, and a row that
 * leaves fades out while the others close the gap. Reduced motion: fades only.
 */
export function NewRows({ children }: { children: ReactNode }) {
  return <AnimatePresence initial={false}>{children}</AnimatePresence>;
}

export function NewRow({ children, className, label }: { children: ReactNode; className?: string; label?: string }) {
  const reduce = useReduceMotion();
  return (
    <motion.li
      layout={reduce ? false : "position"}
      className={className}
      aria-label={label}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: -10, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.25, ease: "easeOut" }}
    >
      {children}
    </motion.li>
  );
}
