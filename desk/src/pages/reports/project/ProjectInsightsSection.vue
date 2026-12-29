<template>
  <ReportSection
    :title="__('Attention and decisions')"
    :note="
      __(
        'An open project needs attention when it is past its end date, has an overdue payment, {0} or more overdue tasks, or hours {1}% or more over its estimate; any project but a cancelled one when its AMC has expired.',
        String(report.thresholds.attention_overdue_tasks),
        String(report.thresholds.attention_over_estimate_pct)
      )
    "
  >
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
      <StatTile
        v-for="{ drill, ...tile } in tiles"
        :key="drill"
        v-bind="tile"
        action
        @click="emit('drill', drill)"
      />
    </div>

    <h3 class="text-sm font-semibold text-ink-gray-8">
      {{ __("Projects needing attention") }}
    </h3>
    <ReportTable
      :caption="__('Projects needing attention')"
      :columns="columns"
      :rows="attention"
      :row-key="(p) => p.project"
      :empty="__('No project needs attention.')"
      min-width="1050px"
      opens
      @open="(p) => emit('project', p.project)"
    />

    <h3 class="text-sm font-semibold text-ink-gray-8">
      {{ __("Decisions needed") }}
    </h3>
    <ReportTable
      :caption="__('Decisions needed')"
      :columns="DECISIONS"
      :rows="report.decisions"
      :row-key="(d) => d.title"
      :empty="__('Nothing to decide.')"
      min-width="800px"
      opens
      @open="(d) => emit('decision', d)"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed } from "vue";
import {
  hoursText,
  moneyText,
  pctText,
  STATE,
  type AttentionDrill,
  type Decision,
  type ProjectReport,
  type ProjectRow,
} from "./projectReport";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [what: AttentionDrill];
  project: [project: string];
  decision: [decision: Decision];
}>();

const attention = computed(() =>
  props.report.projects
    .filter((p) => p.attention.length)
    .sort(
      (a, b) =>
        b.days_late - a.days_late ||
        b.tasks.overdue - a.tasks.overdue ||
        (b.over_estimate_pct ?? 0) - (a.over_estimate_pct ?? 0)
    )
);

interface Tile {
  drill: AttentionDrill;
  label: string;
  value: string | number;
  sub: string;
  valueTone?: Tone;
}
const tiles = computed<Tile[]>(() => {
  const s = props.report.summary;
  const over = s.over_estimate_pct;
  const when = (n: number, tone: Tone): Tone => (n ? tone : "neutral");
  return [
    {
      drill: "attention",
      label: __("Need attention"),
      value: s.attention,
      sub: __("of {0} projects", String(s.total)),
      valueTone: when(s.attention, "danger"),
    },
    {
      drill: "delayed",
      label: __("Delayed"),
      value: s.delayed,
      sub: __("{0} by over 30 days", String(s.late_over_30)),
      valueTone: when(s.delayed, "danger"),
    },
    {
      drill: "with_overdue_tasks",
      label: __("Overdue tasks"),
      value: s.tasks.overdue.toLocaleString(),
      sub: __("in {0} projects", String(s.with_overdue_tasks)),
      valueTone: when(s.tasks.overdue, "danger"),
    },
    {
      drill: "against_estimate",
      label: __("Hours against estimate"),
      value: over == null ? "—" : `${over > 0 ? "+" : ""}${over}%`,
      sub: __("on the {0} projects with one", String(s.estimated)),
      valueTone: when(over != null && over > 0 ? 1 : 0, "warning"),
    },
    {
      drill: "open_completion",
      label: __("Average completion"),
      value: pctText(s.open_completion_pct),
      sub: __("of the open projects"),
    },
  ];
});

const columns: ReportColumn<ProjectRow>[] = [
  {
    key: "name",
    label: __("Project"),
    value: (p) => p.project_name,
    text: (p) => p.project_name,
  },
  {
    key: "lead",
    label: __("Project lead"),
    value: (p) => p.manager_name,
    text: (p) => p.manager_name || __("Not set"),
  },
  {
    key: "status",
    label: __("Status"),
    value: (p) => STATE[p.state].label,
    text: (p) => STATE[p.state].label,
    badge: (p) => STATE[p.state].tone,
  },
  {
    key: "days_late",
    label: __("Days late"),
    right: true,
    value: (p) => p.days_late || null,
    text: (p) => (p.days_late ? String(p.days_late) : "—"),
    tone: (p) => (p.days_late ? "danger" : undefined),
  },
  {
    key: "overdue",
    label: __("Overdue tasks"),
    right: true,
    value: (p) => p.tasks.overdue || null,
    text: (p) => (p.tasks.overdue ? String(p.tasks.overdue) : "—"),
    tone: (p) => (p.tasks.overdue ? "danger" : undefined),
  },
  {
    key: "over",
    label: __("Over estimate"),
    right: true,
    hint: __("Hours logged past its estimate"),
    value: (p) => p.over_estimate_pct,
    text: (p) =>
      p.over_estimate_pct == null
        ? "—"
        : `${hoursText(p.actual_hours - p.estimated_hours)} h (${
            p.over_estimate_pct
          }%)`,
    tone: (p) => (p.over_estimate_pct == null ? undefined : "warning"),
  },
  {
    key: "payment",
    label: __("Overdue payment"),
    right: true,
    value: (p) => p.overdue_amount || null,
    text: (p) =>
      p.overdue_amount
        ? moneyText(p.overdue_amount, props.report.currency)
        : "—",
    tone: (p) => (p.overdue_amount ? "danger" : undefined),
  },
  {
    key: "completion",
    label: __("Completion"),
    value: (p) => p.completion_pct,
    text: (p) =>
      p.completion_pct == null ? __("No tasks") : pctText(p.completion_pct),
    bar: (p) => p.completion_pct,
    barTone: (p) => STATE[p.state].tone,
  },
];

const DECISIONS: ReportColumn<Decision>[] = [
  {
    key: "title",
    label: __("Topic"),
    value: (d) => d.title,
    text: (d) => d.title,
  },
  {
    key: "text",
    label: __("What the figures show"),
    value: (d) => d.text,
    text: (d) => d.text,
  },
  {
    key: "decision",
    label: __("Decision needed"),
    value: (d) => d.decision,
    text: (d) => d.decision,
  },
];
</script>
