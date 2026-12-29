<template>
  <ReportSection
    :title="__('Delivery: UAT and go-live')"
    :note="
      __(
        'Planned against actual dates. A step past its plan and not done runs on to today. The dates come from the project\'s sign-offs and its Delivery dates (Edit project).'
      )
    "
  >
    <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatTile
        v-for="phase in PHASES"
        :key="phase"
        :label="PHASE[phase].label"
        :value="tracked.filter((p) => p.delivery!.phase === phase).length"
        :value-tone="
          tracked.some((p) => p.delivery!.phase === phase)
            ? PHASE[phase].tone
            : 'neutral'
        "
        action
        @click="emit('drill', phase)"
      />
    </div>

    <section
      v-if="drawn.length"
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      :aria-label="__('Project delivery timeline')"
    >
      <div class="min-w-[820px]">
        <p
          class="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-gray-6"
        >
          <span
            v-for="kind in kinds"
            :key="kind"
            class="flex items-center gap-1.5"
          >
            <span
              class="size-2.5 rounded-sm"
              :style="{ background: KIND[kind].color }"
              aria-hidden="true"
            />{{ KIND[kind].label }}
          </span>
        </p>
        <div class="relative">
          <!-- the months, and today -->
          <div class="absolute inset-y-0 left-56 right-0" aria-hidden="true">
            <div
              v-for="month in months"
              :key="month.label"
              class="absolute inset-y-0 border-l border-outline-gray-1 pl-1 text-[11px] text-ink-gray-6"
              :style="{ left: `${month.at}%` }"
            >
              {{ month.label }}
            </div>
            <div
              v-if="todayAt >= 0 && todayAt <= 100"
              class="absolute inset-y-0 border-l border-dashed border-danger"
              :style="{ left: `${todayAt}%` }"
            />
          </div>
          <ul class="relative flex flex-col pt-6">
            <li
              v-for="p in drawn"
              :key="p.project"
              class="flex h-9 items-center"
            >
              <button
                type="button"
                aria-haspopup="dialog"
                class="w-56 shrink-0 truncate rounded pr-3 text-left text-xs font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('project', p.project)"
              >
                {{ p.project_name }}
              </button>
              <span class="relative h-full flex-1">
                <span
                  v-for="bar in visible(p)"
                  :key="bar.kind"
                  class="absolute top-1/2 -translate-y-1/2 rounded"
                  :class="bar.kind === 'live' ? 'h-1' : 'h-3'"
                  :style="{
                    left: `${at(bar.from)}%`,
                    width: `max(3px, ${at(bar.to, 1) - at(bar.from)}%)`,
                    background: KIND[bar.kind].color,
                    opacity: bar.from > report.today ? 0.4 : 1,
                  }"
                  :title="
                    __(
                      '{0}: {1} to {2}',
                      KIND[bar.kind].label,
                      dateText(bar.from),
                      dateText(bar.to)
                    )
                  "
                />
              </span>
            </li>
          </ul>
        </div>
        <Button
          v-if="lines.length > LIMIT"
          class="mt-2"
          size="sm"
          :label="
            all ? __('Show fewer') : __('Show all {0}', String(lines.length))
          "
          @click="all = !all"
        />
      </div>
    </section>

    <ReportTable
      :caption="__('UAT sign-off and go-live tracker')"
      :columns="columns"
      :rows="tracked"
      :row-key="(p) => p.project"
      :empty="
        __(
          'No project has delivery dates yet. Add them on the project\'s edit form, or send its UAT sign-off.'
        )
      "
      min-width="1300px"
      opens
      @open="(p) => emit('project', p.project)"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref } from "vue";
import {
  dateText,
  isOpen,
  PHASE,
  type Phase,
  type ProjectReport,
  type ProjectRow,
  type TimelineBar,
} from "./projectReport";
import { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [phase: Phase];
  project: [project: string];
}>();

const PHASES: Phase[] = ["implementation", "uat", "go_live_pending", "live"];
const KIND: Record<TimelineBar["kind"], { label: string; color: string }> = {
  implementation: { label: __("Implementation"), color: COLORS.blue },
  uat: { label: __("UAT"), color: COLORS.amber },
  go_live: { label: __("Go-live preparation"), color: COLORS.violet },
  live: { label: __("Live / support"), color: COLORS.green },
  plain: { label: __("Start to end, no UAT"), color: COLORS.teal },
  late: { label: __("Past its end date"), color: COLORS.red },
};
const LIMIT = 12;
const all = ref(false);

const tracked = computed(() =>
  props.report.projects
    .filter((p) => p.delivery)
    .sort(
      (a, b) =>
        PHASES.indexOf(a.delivery!.phase) - PHASES.indexOf(b.delivery!.phase) ||
        (a.delivery!.go_live_planned ?? "9999").localeCompare(
          b.delivery!.go_live_planned ?? "9999"
        )
    )
);
// the projects with delivery dates, then the other open ones by end date
const lines = computed(() => [
  ...tracked.value.filter((p) => p.timeline.length),
  ...props.report.projects
    .filter((p) => !p.delivery && isOpen(p) && p.timeline.length)
    .sort((a, b) => (a.end ?? "9999").localeCompare(b.end ?? "9999")),
]);
const drawn = computed(() =>
  all.value ? lines.value : lines.value.slice(0, LIMIT)
);
const kinds = computed(() =>
  (Object.keys(KIND) as TimelineBar["kind"][]).filter((kind) =>
    drawn.value.some((p) => p.timeline.some((bar) => bar.kind === kind))
  )
);

// ten months: six before the range's first one, three after its last (as in the PDF)
const first = computed(() =>
  dayjs(props.report.from_date).startOf("month").subtract(6, "month")
);
const last = computed(() =>
  dayjs(props.report.to_date).startOf("month").add(4, "month")
);
const span = computed(() => last.value.diff(first.value, "day"));
const place = (day: string, plus = 0) =>
  ((dayjs(day).diff(first.value, "day") + plus) / span.value) * 100;
const at = (day: string, plus = 0) =>
  Math.max(0, Math.min(100, place(day, plus)));
const todayAt = computed(() => place(props.report.today));
const visible = (p: ProjectRow) =>
  p.timeline.filter((bar) => place(bar.to) >= 0 && place(bar.from) <= 100);
const months = computed(() => {
  const count = last.value.diff(first.value, "month");
  const every = Math.ceil(count / 12);
  return Array.from({ length: Math.ceil(count / every) }, (_, i) => {
    const month = first.value.add(i * every, "month");
    return {
      label: month.format("MMM YYYY"),
      at: at(month.format("YYYY-MM-DD")),
    };
  });
});

const day = (
  key:
    | "implementation_end"
    | "uat_planned"
    | "uat_signed"
    | "go_live_planned"
    | "went_live",
  label: string
): ReportColumn<ProjectRow> => ({
  key,
  label,
  nowrap: true,
  value: (p) => p.delivery![key],
  text: (p) => dateText(p.delivery![key]),
});

/** A step against its plan, and whether it was done. */
function step(
  key: string,
  label: string,
  late: (p: ProjectRow) => number | null,
  done: (p: ProjectRow) => boolean
): ReportColumn<ProjectRow> {
  return {
    key,
    label,
    value: late,
    text: (p) => {
      const days = late(p);
      if (days == null) return done(p) ? __("Done") : "—";
      if (days > 0) return __("{0} days late", String(days));
      if (done(p)) return __("On time");
      return days ? __("due in {0} days", String(-days)) : __("due today");
    },
    badge: (p): Tone | undefined => {
      const days = late(p);
      if (days == null) return done(p) ? "success" : undefined;
      if (days > 0) return done(p) ? "warning" : "danger";
      return done(p) ? "success" : "neutral";
    },
  };
}

const columns: ReportColumn<ProjectRow>[] = [
  {
    key: "name",
    label: __("Project"),
    value: (p) => p.project_name,
    text: (p) => p.project_name,
  },
  {
    key: "lead",
    label: __("Lead"),
    value: (p) => p.manager_name,
    text: (p) => p.manager_name || __("Not set"),
  },
  {
    key: "start",
    label: __("Start"),
    nowrap: true,
    value: (p) => p.start,
    text: (p) => dateText(p.start),
  },
  day("implementation_end", __("Impl. end")),
  {
    key: "days",
    label: __("Impl. period"),
    value: (p) => p.delivery!.implementation_days,
    text: (p) =>
      p.delivery!.implementation_days
        ? __("{0} days", String(p.delivery!.implementation_days))
        : "—",
  },
  day("uat_planned", __("UAT plan")),
  day("uat_signed", __("Signed off")),
  step(
    "uat_status",
    __("UAT status"),
    (p) => p.delivery!.uat_days_late,
    (p) => !!p.delivery!.uat_signed
  ),
  day("go_live_planned", __("Go-live plan")),
  day("went_live", __("Went live")),
  step(
    "live_status",
    __("Go-live status"),
    (p) => p.delivery!.go_live_days_late,
    (p) => !!p.delivery!.went_live
  ),
  {
    key: "phase",
    label: __("Phase"),
    value: (p) => PHASES.indexOf(p.delivery!.phase),
    text: (p) => PHASE[p.delivery!.phase].label,
    badge: (p) => PHASE[p.delivery!.phase].tone,
  },
];
</script>
