<template>
  <ReportSection
    :title="__('Status, types and leads')"
    :note="
      __(
        'How far the work has got, and which type and which lead hold it. Click a type or a lead to see the report for just their projects.'
      )
    "
  >
    <div class="grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
      <ReportBars
        :title="__('Projects by completion')"
        :rows="completion"
        :empty="__('No projects.')"
      />
      <ReportBars
        :title="__('Open projects, least complete first')"
        :rows="leastComplete"
        :top="100"
        :legend="openLegend"
        :empty="__('No open project has tasks.')"
        opens
        @open="(key) => emit('project', key)"
      />
    </div>
    <h3 class="text-sm font-semibold text-ink-gray-8">
      {{ __("Projects by type") }}
    </h3>
    <ReportTable
      :caption="__('Projects by type')"
      :columns="columns(__('Project type'), __('Type not set'))"
      :rows="report.by_type"
      :row-key="(g) => g.key ?? ''"
      :total="total"
      opens
      @open="(g) => g.key && emit('filter', 'project_type', g.key)"
    />
    <h3 class="text-sm font-semibold text-ink-gray-8">
      {{ __("Projects by lead") }}
    </h3>
    <ReportTable
      :caption="__('Projects by lead')"
      :columns="columns(__('Project lead'), __('Not set'))"
      :rows="report.by_lead"
      :row-key="(g) => g.key ?? ''"
      :total="total"
      opens
      @open="(g) => g.key && emit('filter', 'manager', g.key)"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import { STATE_COLORS } from "./projectCharts";
import {
  hoursText,
  isOpen,
  STATE,
  STATES,
  type Group,
  type ProjectReport,
} from "./projectReport";
import ReportBars, { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  project: [project: string];
  filter: [key: "project_type" | "manager", value: string];
}>();

const STEPS: Record<string, string> = {
  none: __("No tasks yet"),
  "0-25": "0 – 25%",
  "26-50": "26 – 50%",
  "51-75": "51 – 75%",
  "76-99": "76 – 99%",
  "100": "100%",
};
const completion = computed(() =>
  props.report.completion.map((step) => ({
    key: step.key,
    name: STEPS[step.key],
    parts: [{ value: step.count, color: COLORS.teal }],
    text: String(step.count),
  }))
);

const leastComplete = computed(() =>
  props.report.projects
    .filter((p) => isOpen(p) && p.tasks.total)
    .sort(
      (a, b) =>
        a.tasks.completed / a.tasks.total - b.tasks.completed / b.tasks.total ||
        b.tasks.total - a.tasks.total
    )
    .slice(0, 12)
    .map((p) => ({
      key: p.project,
      name: p.project_name,
      parts: [{ value: p.completion_pct ?? 0, color: STATE_COLORS[p.state] }],
      text: __(
        "{0}% · {1} of {2}",
        String(p.completion_pct),
        String(p.tasks.completed),
        String(p.tasks.total)
      ),
    }))
);
const openLegend = (["active", "delayed", "pending"] as const).map((s) => ({
  label: STATE[s].label,
  color: STATE_COLORS[s],
}));

// a status no project has only takes room
const states = computed(() =>
  STATES.filter(
    (s) =>
      props.report.summary[s] || !["on_hold", "cancelled"].includes(s as string)
  )
);

function columns(label: string, missing: string): ReportColumn<Group>[] {
  const count = (
    key: string,
    title: string,
    read: (g: Group) => number,
    danger = false
  ): ReportColumn<Group> => ({
    key,
    label: title,
    right: true,
    value: read,
    text: (g) => read(g).toLocaleString(),
    tone: (g) => (danger && read(g) ? "danger" : undefined),
  });
  const time = (
    key: "estimated_hours" | "actual_hours" | "range_hours",
    title: string
  ): ReportColumn<Group> => ({
    key,
    label: title,
    right: true,
    value: (g) => g[key],
    text: (g) => hoursText(g[key]),
  });
  return [
    {
      key: "name",
      label,
      value: (g) => g.name,
      text: (g) => (g.name ? __(g.name) : missing),
    },
    count("projects", __("Projects"), (g) => g.projects),
    ...states.value.map((s) =>
      count(s, STATE[s].label, (g) => g[s], s === "delayed")
    ),
    count("tasks", __("Tasks"), (g) => g.tasks),
    count("pending_tasks", __("Pending"), (g) => g.pending_tasks),
    count("overdue_tasks", __("Overdue"), (g) => g.overdue_tasks, true),
    time("estimated_hours", __("Est. h")),
    time("actual_hours", __("Actual h")),
    time("range_hours", __("In period h")),
  ];
}

const total = computed(() => {
  const s = props.report.summary;
  return {
    name: __("Total"),
    projects: String(s.total),
    ...Object.fromEntries(STATES.map((state) => [state, String(s[state])])),
    tasks: s.tasks.total.toLocaleString(),
    pending_tasks: s.tasks.pending.toLocaleString(),
    overdue_tasks: s.tasks.overdue.toLocaleString(),
    estimated_hours: hoursText(s.estimated_hours),
    actual_hours: hoursText(s.actual_hours),
    range_hours: hoursText(s.range_hours),
  };
});
</script>
