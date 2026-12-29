<template>
  <ReportSection
    :title="__('Pending and due tasks')"
    :note="
      over
        ? __(
            'Every task still open, as {0} ended. Overdue tasks are part of the pending ones.',
            dateText(report.to_date)
          )
        : __(
            'Every task still open as of today. Overdue tasks are part of the pending ones.'
          )
    "
  >
    <div class="grid grid-cols-1 items-start gap-3 lg:grid-cols-2">
      <ReportBars
        v-for="chart in charts"
        :key="chart.title"
        :title="chart.title"
        :rows="chart.rows"
        :note="chart.note"
        :empty="__('None.')"
        opens
        @open="(key) => emit('project', key)"
      />
    </div>
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      <StatTile
        v-for="card in cards"
        :key="card.group"
        :label="card.label"
        :value="card.count"
        :value-tone="card.count ? card.tone : 'neutral'"
        :pressed="group === card.group"
        @click="group = group === card.group ? null : card.group"
      />
    </div>
    <ReportTable
      :caption="__('Due task list')"
      :columns="columns"
      :rows="tasks"
      :row-key="(t) => t.name"
      :empty="__('No open task here.')"
      min-width="1000px"
      :limit="20"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed, ref } from "vue";
import {
  dateText,
  hoursText,
  type DueGroup,
  type OpenTask,
  type ProjectReport,
} from "./projectReport";
import ReportBars, { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ project: [project: string] }>();

/** The range has ended: its tasks stand as they did then. */
const over = computed(() => props.report.to_date < props.report.today);
const group = ref<DueGroup | null>(null);
const tasks = computed(() =>
  group.value
    ? props.report.open_tasks.filter((t) => t.group === group.value)
    : props.report.open_tasks
);

const GROUP_TONE: Record<DueGroup, Tone> = {
  overdue: "danger",
  today: "warning",
  week: "warning",
  later: "neutral",
  none: "neutral",
};
const cards = computed(() => {
  const labels: Record<DueGroup, string> = {
    overdue: __("Overdue"),
    today: over.value ? __("Due the next day") : __("Due today"),
    week: __("Due in 7 days"),
    later: __("Later"),
    none: __("No due date"),
  };
  return (Object.keys(labels) as DueGroup[]).map((key) => ({
    group: key,
    label: labels[key],
    tone: GROUP_TONE[key],
    count: props.report.open_tasks.filter((t) => t.group === key).length,
  }));
});

const charts = computed(() => {
  const chart = (key: "pending" | "overdue", title: string, color: string) => {
    const rows = props.report.projects
      .filter((p) => p.tasks[key])
      .sort((a, b) => b.tasks[key] - a.tasks[key]);
    const rest = rows.slice(12);
    return {
      title,
      note: rest.length
        ? __(
            "{0} more projects have {1} between them.",
            String(rest.length),
            String(rest.reduce((sum, p) => sum + p.tasks[key], 0))
          )
        : undefined,
      rows: rows.slice(0, 12).map((p) => ({
        key: p.project,
        name: p.project_name,
        parts: [{ value: p.tasks[key], color }],
        text: String(p.tasks[key]),
      })),
    };
  };
  return [
    chart("pending", __("Pending tasks, highest first"), COLORS.amber),
    chart("overdue", __("Overdue tasks, highest first"), COLORS.red),
  ];
});

function dueText(t: OpenTask) {
  if (t.days_left == null) return __("No due date");
  if (t.days_left < 0) return __("{0} days overdue", String(-t.days_left));
  if (!t.days_left)
    return over.value ? __("Due the next day") : __("Due today");
  return __("Due in {0} days", String(t.days_left));
}

const columns: ReportColumn<OpenTask>[] = [
  {
    key: "task",
    label: __("Task"),
    value: (t) => t.subject,
    text: (t) => t.subject || t.name,
  },
  {
    key: "project",
    label: __("Project"),
    value: (t) => t.project_name,
    text: (t) => t.project_name,
  },
  {
    key: "people",
    label: __("Assigned to"),
    value: (t) => t.people.join(", ") || null,
    text: (t) => t.people.join(", ") || __("Nobody"),
  },
  {
    key: "due",
    label: __("Due date"),
    nowrap: true,
    value: (t) => t.due,
    text: (t) => dateText(t.due),
  },
  {
    key: "due_status",
    label: __("Due status"),
    value: (t) => t.days_left,
    text: dueText,
    badge: (t) => GROUP_TONE[t.group],
  },
  {
    key: "status",
    label: __("Task status"),
    value: (t) => t.status,
    text: (t) => __(t.status),
  },
  {
    key: "estimated",
    label: __("Est. h"),
    right: true,
    value: (t) => t.estimated_hours,
    text: (t) => hoursText(t.estimated_hours),
  },
  {
    key: "actual",
    label: __("Actual h"),
    right: true,
    value: (t) => t.actual_hours,
    text: (t) => hoursText(t.actual_hours),
    tone: (t) =>
      t.estimated_hours && t.actual_hours > t.estimated_hours
        ? "danger"
        : undefined,
  },
];
</script>
