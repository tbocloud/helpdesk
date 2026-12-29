<template>
  <ReportSection
    :title="__('Project list')"
    :note="
      __(
        'Delayed first, then by nearest end date; click a heading to sort. Tasks and hours are over the whole project, red hours are past the estimate. Click a project for its team, dates and overdue tasks.'
      )
    "
  >
    <ReportTable
      :caption="__('Project list')"
      :columns="columns"
      :rows="rows"
      :row-key="(p) => p.project"
      :total="total"
      :empty="__('No project matches these filters.')"
      min-width="1500px"
      :limit="60"
      opens
      @open="(p) => emit('drill', p.project)"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed } from "vue";
import {
  dateText,
  daysLeftText,
  hoursText,
  pctText,
  STATE,
  type ProjectReport,
  type ProjectRow,
  type State,
} from "./projectReport";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{ drill: [project: string] }>();

const ORDER: Record<State, number> = {
  delayed: 0,
  active: 1,
  pending: 1,
  on_hold: 2,
  completed: 3,
  cancelled: 4,
};
const rows = computed(() =>
  [...props.report.projects].sort(
    (a, b) =>
      ORDER[a.state] - ORDER[b.state] ||
      (a.end ?? "9999").localeCompare(b.end ?? "9999") ||
      a.project_name.localeCompare(b.project_name)
  )
);

const count = (
  key: "total" | "completed" | "pending" | "overdue",
  label: string
): ReportColumn<ProjectRow> => ({
  key,
  label,
  right: true,
  value: (p) => p.tasks[key],
  text: (p) => p.tasks[key].toLocaleString(),
  tone: (p) => (key === "overdue" && p.tasks.overdue ? "danger" : undefined),
});

const columns: ReportColumn<ProjectRow>[] = [
  {
    key: "name",
    label: __("Project"),
    value: (p) => p.project_name,
    text: (p) => p.project_name,
  },
  {
    key: "client",
    label: __("Client"),
    value: (p) => p.customer,
    text: (p) => p.customer || "—",
  },
  {
    key: "type",
    label: __("Type"),
    value: (p) => p.project_type,
    text: (p) => (p.project_type ? __(p.project_type) : __("Not set")),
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
    key: "start",
    label: __("Start"),
    nowrap: true,
    value: (p) => p.start,
    text: (p) => dateText(p.start),
  },
  {
    key: "end",
    label: __("End"),
    nowrap: true,
    value: (p) => p.end,
    text: (p) => (p.ongoing ? __("Ongoing") : dateText(p.end)),
  },
  {
    key: "days_left",
    label: __("Days left"),
    right: true,
    value: (p) => p.days_left,
    text: daysLeftText,
    tone: (p) =>
      p.days_left == null
        ? undefined
        : p.days_left < 0
        ? "danger"
        : p.days_left <= 30
        ? "warning"
        : undefined,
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
  count("total", __("Tasks")),
  count("completed", __("Done")),
  count("pending", __("Pending")),
  count("overdue", __("Overdue")),
  {
    key: "estimated",
    label: __("Est. h"),
    right: true,
    hint: __("Estimated hours of its tasks"),
    value: (p) => p.estimated_hours || null,
    text: (p) => (p.estimated_hours ? hoursText(p.estimated_hours) : "—"),
  },
  {
    key: "actual",
    label: __("Actual h"),
    right: true,
    hint: __("Hours ever logged on it"),
    value: (p) => p.actual_hours,
    text: (p) => hoursText(p.actual_hours),
    tone: (p) => (p.over_estimate_pct == null ? undefined : "danger"),
  },
  {
    key: "range",
    label: __("In period h"),
    right: true,
    value: (p) => p.range_hours,
    text: (p) => hoursText(p.range_hours),
  },
];

const total = computed(() => {
  const s = props.report.summary;
  return {
    name: __("Total"),
    total: s.tasks.total.toLocaleString(),
    completed: s.tasks.completed.toLocaleString(),
    pending: s.tasks.pending.toLocaleString(),
    overdue: s.tasks.overdue.toLocaleString(),
    estimated: hoursText(s.estimated_hours),
    actual: hoursText(s.actual_hours),
    range: hoursText(s.range_hours),
  };
});
</script>
