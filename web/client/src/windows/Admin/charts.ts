/** Chart colors for the admin window (validated with the dataviz skill's palette checker on the
 * white card surface: lightness band, chroma floor, color-blind and normal-vision separation, 3:1
 * contrast). Text never wears these; legends and tables carry identity too. */
export const CHART = {
  content: "#c4553b", // terracotta
  cf: "#2f6fb0", // a deeper sky
  hybrid: "#3d8a50", // a deeper sage
  baseline: "#9a8a82", // random order: a dashed gray reference line, not a series to compare
  setup: "#a8968b", // a preset's own setup: context, behind this run
  run: "#c4553b",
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
