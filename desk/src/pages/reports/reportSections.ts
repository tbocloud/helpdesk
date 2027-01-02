/**
 * A report's sections: one of them, all, or the ones picked in ChoosePagesDialog (a PDF by
 * the page) or ChooseSectionsDialog, on the page (kept in the address as `section` and
 * `sections`) and in its download.
 */
import { __ } from "@/translation";
import { computed, ref, type Ref } from "vue";
import { useRoute } from "vue-router";

export interface ReportSection<K extends string = string> {
  /** as the server names it */
  key: K;
  label: string;
  about: string;
}

/** One page of a report's PDF, as helpdesk.report_slides.outline lists it. */
export interface PdfPage {
  id: string;
  /** a ReportSection's key, or "cover", "overview" or "closing" */
  section: string;
  title: string;
  layout:
    | "cover"
    | "tiles"
    | "charts"
    | "table"
    | "cards"
    | "review"
    | "notes"
    | "heat";
  charts: string[];
}

export function useReportSections<K extends string>(
  sections: ReportSection<K>[],
  options: {
    allLabel?: string;
    /** the numbers on the tabs */
    counts?: () => Partial<Record<K, number | null>>;
  } = {}
) {
  const { query } = useRoute();
  const keys = sections.map((s) => s.key);
  const asked = String(query.sections ?? "").split(",");

  const picked = ref(keys.filter((k) => asked.includes(k))) as Ref<K[]>;
  const section = ref(
    keys.includes(query.section as K) ||
      (query.section === "picked" && picked.value.length)
      ? query.section
      : "all"
  ) as Ref<K | "all" | "picked">;

  const shown = computed<K[]>(() =>
    section.value === "all"
      ? keys
      : section.value === "picked"
      ? picked.value
      : [section.value]
  );
  const shows = (key: K) => shown.value.includes(key);
  function showSections(next: K[]) {
    const all = next.length === keys.length;
    picked.value = all ? [] : next;
    section.value = all ? "all" : "picked";
  }

  const tabs = computed(() => {
    const counts: Partial<Record<K, number | null>> = options.counts?.() ?? {};
    return [
      { value: "all", label: options.allLabel ?? __("All sections") },
      ...(picked.value.length
        ? [{ value: "picked", label: __("Picked"), count: picked.value.length }]
        : []),
      ...sections.map(({ key, label }) => ({
        value: key,
        label,
        count: counts[key] ?? null,
      })),
    ];
  });
  /** What the address keeps. */
  const sectionQuery = computed<Record<string, string>>(() => ({
    section: section.value,
    ...(section.value === "picked" ? { sections: picked.value.join(",") } : {}),
  }));

  return { section, shown, shows, showSections, tabs, sectionQuery };
}

/** A download's `sections`: nothing when it holds all it can. */
export function sectionParams(
  picked: string[],
  offered: { length: number }
): Record<string, string> {
  return picked.length === offered.length ? {} : { sections: picked.join(",") };
}
