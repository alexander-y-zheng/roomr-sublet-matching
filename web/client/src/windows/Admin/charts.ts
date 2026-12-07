import { useSearchParam } from "../../session/url";

/** Chart colors for the admin window (validated with the dataviz skill's palette checker on the
 * white card surface: lightness band, chroma floor, color-blind and normal-vision separation, 3:1
 * contrast). Text never wears these; legends and tables carry identity too. */
export const CHART = {
  // Review round 2: content and hybrid nearly overlap, so they get the most distinct pair (blue and
  // terracotta, ΔE 18 for color-blind viewers); the hybrid is also dashed. Neither is the status green,
  // so no line reads as "the one that passed" (root 12.5 never claims the hybrid ranks better).
  content: "#2f6fb0", // a deeper sky
  cf: "#3d8a50", // a deeper sage (dashed-hybrid's neighbor only by legend, never overlapping)
  hybrid: "#c4553b", // terracotta, dashed
  factors: "#c4553b",
  baseline: "#9a8a82", // random order: a dashed gray reference line, not a series to compare
  setup: "#a8968b", // a preset's own setup: context, behind this run
  run: "#2f6fb0",
  grid: "#ece3d8",
  axis: "#7a6a62",
} as const;

/** The learning curve's methods in a fixed order with their colors (queries.CURVE_METHODS). */
// Content and hybrid nearly overlap, so the hybrid is dashed as well as colored (identity is never
// color alone); random order is a dotted gray baseline.
export const CURVE_SERIES: { method: string; color: string; dash?: string }[] = [
  { method: "Content model", color: CHART.content },
  { method: "CF only", color: CHART.cf },
  { method: "Hybrid", color: CHART.hybrid, dash: "9 4" },
  { method: "Random order", color: CHART.baseline, dash: "2 4" },
];

/** Chart text and sizes that follow Presenter zoom (S9): recharts draws in px, so the charts don't grow
 * with the root font size by themselves. `px(n)` scales a length (axis widths, row heights) the same
 * way: 1.25 under Presenter zoom (web/CLAUDE.md 5.2). */
export function useChartScale(): { font: number; px: (n: number) => number } {
  const zoom = useSearchParam("zoom") === "1" ? 1.25 : 1;
  return { font: Math.round(14 * zoom), px: (n: number) => Math.round(n * zoom) };
}
