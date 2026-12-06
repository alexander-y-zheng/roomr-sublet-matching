import { useReducedMotionConfig } from "framer-motion";

/**
 * Whether this window should avoid movement (web/CLAUDE.md 5.3: every animation respects
 * `prefers-reduced-motion`, fading instead of moving). It follows the app's `MotionConfig
 * reducedMotion="user"`, which reads the viewer's setting, so a test or a section can force it with
 * `MotionConfig reducedMotion="always"`.
 */
export function useReduceMotion(): boolean {
  return Boolean(useReducedMotionConfig());
}
