import type { State } from "./projectReport";
import { COLORS } from "./ReportBars.vue";

/** A project status's colour in the charts, the same in the PDF. */
export const STATE_COLORS: Record<State, string> = {
  active: COLORS.blue,
  delayed: COLORS.red,
  pending: COLORS.gray,
  on_hold: COLORS.amber,
  completed: COLORS.green,
  cancelled: "var(--ink-gray-4)",
};

/** A heat cell's background: the more of the largest value, the darker. It stays light
 * enough for the page's own text colour on it. */
export const heat = (value: number, top: number) =>
  `color-mix(in srgb, ${COLORS.teal} ${Math.round(
    8 + (value / top) * 37
  )}%, var(--surface-base))`;
