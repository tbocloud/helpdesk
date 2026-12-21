/**
 * The monthly reports' drill-down panel (SlideOver + DrillSummary + DrillList): the number
 * in plain words, last month beside it, and the rows behind it.
 */
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";

export interface DrillRow {
  key: string;
  title: string;
  meta: string;
  /** the row's figure or state, in words */
  value: string;
  tone: Tone;
}

export interface Metric {
  value: string;
  /** a few words beside the value, e.g. "people" or "Good" */
  tag?: string;
  /** what the number counts, in one plain sentence */
  rule?: string;
  /** last month's figure and the change, in one line */
  previous?: string;
  /** a few more figures, only where they add something (a person, a project) */
  facts?: { label: string; value: string }[];
}

/** "Last month: 31 (up 4)", "Last month: 31 (no change)", or nothing to say.
 * `label` names a compared period other than last month ("15 Nov – 30 Nov 2026"). */
export function previousLine(
  now: number | null | undefined,
  before: number | null | undefined,
  text: (value: number) => string = (v) => v.toLocaleString(),
  label?: string
): string | undefined {
  if (before == null) return undefined;
  if (label && (now == null || now === before))
    return __("{0}: {1} (no change)", label, text(before));
  if (now == null || now === before)
    return __("Last month: {0} (no change)", text(before));
  const diff = Math.round(Math.abs(now - before) * 10) / 10;
  if (label) {
    return now > before
      ? __("{0}: {1} (up {2})", label, text(before), text(diff))
      : __("{0}: {1} (down {2})", label, text(before), text(diff));
  }
  return now > before
    ? __("Last month: {0} (up {1})", text(before), text(diff))
    : __("Last month: {0} (down {1})", text(before), text(diff));
}

/** What "Copy" puts on the clipboard. */
export function metricSummary(
  title: string,
  subtitle: string | undefined,
  metric: Metric
): string {
  return [
    title,
    subtitle,
    `${metric.value}${metric.tag ? ` ${metric.tag}` : ""}`,
    metric.rule,
    metric.previous,
    ...(metric.facts ?? []).map((f) => `${f.label}: ${f.value}`),
  ]
    .filter(Boolean)
    .join("\n");
}

/**
 * The number from a StatTile's own props (value, sub, delta): for the reports whose tiles
 * already carry this month and the change.
 */
/** A StatTile's figure for the panel. `label` names a compared period other than last
 * month, as for `previousLine`. */
export function tileMetric(
  tile: Record<string, unknown>,
  label?: string
): Metric {
  const value = String(tile.value ?? "—");
  const percent = value.trim().endsWith("%");
  const now = Number(value.replace(/[^\d.-]/g, ""));
  const numeric = /\d/.test(value) && !Number.isNaN(now);
  const delta = typeof tile.delta === "number" ? tile.delta : null;
  return {
    value,
    rule: tile.sub ? String(tile.sub) : undefined,
    previous:
      numeric && delta != null
        ? previousLine(
            now,
            now - delta,
            (v) => (percent ? `${v}%` : v.toLocaleString()),
            label
          )
        : tile.deltaText
        ? String(tile.deltaText)
        : undefined,
  };
}
