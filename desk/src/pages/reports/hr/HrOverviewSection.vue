<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("1. Overall HR performance") }}
    </h2>
    <div class="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div
        class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
      >
        <StatTile
          v-for="tile in tiles"
          :key="tile.label"
          v-bind="tile"
          :action="!!tile.drill"
          @click="tile.drill && emit('drill', tile.drill)"
        />
      </div>

      <!-- item 2: the people by department, and by role inside it -->
      <section
        class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-labelledby="departmentsId"
      >
        <h3
          :id="departmentsId"
          class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{ __("Employees by department / role") }}
        </h3>
        <Select
          v-if="report.by_department.length > 1"
          v-model="department"
          size="sm"
          :options="departmentOptions"
          :aria-label="__('Department')"
        />
        <p class="text-xs text-ink-gray-6">
          {{
            department === ALL
              ? __(
                  "{0} people in {1} departments. Pick one to see its roles.",
                  String(total),
                  String(report.by_department.length)
                )
              : __(
                  "{0} of {1} people, by role.",
                  String(chosen?.count ?? 0),
                  String(total)
                )
          }}
        </p>
        <ul class="flex flex-col gap-1">
          <li v-for="row in rows" :key="row.key">
            <component
              :is="row.pick ? 'button' : 'div'"
              :type="row.pick ? 'button' : undefined"
              class="flex w-full flex-col gap-1 rounded-md px-1.5 py-1 text-left"
              :class="row.pick && 'hover:bg-surface-gray-2'"
              @click="row.pick && (department = row.pick)"
            >
              <span class="flex items-baseline justify-between gap-2 text-sm">
                <span
                  class="min-w-0 truncate text-ink-gray-8"
                  :title="row.label"
                  >{{ row.label }}</span
                >
                <span class="font-mono tabular-nums text-ink-gray-9">{{
                  row.count
                }}</span>
              </span>
              <span
                class="block h-1.5 overflow-hidden rounded-full bg-surface-gray-3"
                aria-hidden="true"
              >
                <span
                  class="block h-full rounded-full bg-brand"
                  :style="{ width: `${row.width}%` }"
                />
              </span>
            </component>
          </li>
        </ul>
        <Button
          v-if="department !== ALL"
          variant="ghost"
          size="sm"
          class="self-start"
          :label="__('All departments')"
          @click="department = ALL"
        >
          <template #prefix><LucideArrowLeft class="size-3.5" /></template>
        </Button>
        <p v-if="!report.erp.available" class="text-xs text-ink-gray-6">
          {{ __("Departments and roles come from the ERP site's Employees.") }}
        </p>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { Button, Select } from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideAlarmClock from "~icons/lucide/alarm-clock";
import LucideAward from "~icons/lucide/award";
import LucideCalendarOff from "~icons/lucide/calendar-off";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideClock from "~icons/lucide/clock";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideReceipt from "~icons/lucide/receipt";
import LucideTimer from "~icons/lucide/timer";
import LucideUsers from "~icons/lucide/users";
import {
  change,
  LEVEL_LABELS,
  LEVEL_TONES,
  numberText,
  pctText,
  type HrReport,
} from "./hrReport";

export type OverviewDrill =
  | "people"
  | "assigned"
  | "timely"
  | "on_time"
  | "late"
  | "overdue"
  | "hours"
  | "billable"
  | "leave"
  | "score";

const props = defineProps<{ report: HrReport }>();
const emit = defineEmits<{ drill: [what: OverviewDrill] }>();
const headingId = useId();
const departmentsId = useId();

// item 2: Select can't hold an empty value, so "No department" and "all" get their own keys
const ALL = "__all__";
const NONE = "__none__";
const department = ref(ALL);
const departmentName = (d: string) => d || __("No department");
const total = computed(() =>
  props.report.by_department.reduce((sum, g) => sum + g.count, 0)
);
const departmentOptions = computed(() => [
  { label: __("All departments"), value: ALL },
  ...props.report.by_department.map((g) => ({
    label: `${departmentName(g.department)} (${g.count})`,
    value: g.department || NONE,
  })),
]);
const chosen = computed(() =>
  props.report.by_department.find(
    (g) => (g.department || NONE) === department.value
  )
);
const rows = computed(() => {
  const list = chosen.value
    ? chosen.value.roles.map((r) => ({
        key: r.designation || NONE,
        label: r.designation || __("No role"),
        count: r.count,
        pick: null,
      }))
    : props.report.by_department.map((g) => ({
        key: g.department || NONE,
        label: departmentName(g.department),
        count: g.count,
        pick: g.department || NONE,
      }));
  const top = Math.max(1, ...list.map((r) => r.count));
  return list.map((r) => ({ ...r, width: Math.max(4, (r.count * 100) / top) }));
});

const tiles = computed(() => {
  const s = props.report.summary;
  const p = props.report.previous;
  return [
    {
      label: __("Total employees"),
      value: numberText(s.employees),
      sub:
        s.employees == null
          ? __("needs the ERP site's employee records")
          : __("active employee records"),
      ...change(s.employees, p.employees),
      deltaTone: "neutral" as Tone,
      icon: LucideUsers,
      drill: "people" as OverviewDrill,
    },
    {
      label: __("Tasks assigned"),
      value: numberText(s.assigned),
      sub: __("due in this period"),
      icon: LucideClipboardList,
      drill: "assigned" as OverviewDrill,
      ...change(s.assigned, p.assigned),
      deltaTone: "neutral" as Tone,
    },
    {
      label: __("Tasks completed"),
      value: numberText(s.completed),
      sub: __("{0} on time", String(s.on_time)),
      icon: LucideCircleCheck,
      iconTone: "success" as Tone,
      drill: "on_time" as OverviewDrill,
      ...change(s.completed, p.completed),
    },
    {
      label: __("Completed late"),
      value: numberText(s.late),
      sub: __("after their due date"),
      icon: LucideAlarmClock,
      drill: "late" as OverviewDrill,
      ...change(s.late, p.late, false),
    },
    {
      label: __("Overdue"),
      value: numberText(s.overdue),
      sub: __("not done by their due date, as the period ended"),
      icon: LucideHourglass,
      iconTone: (s.overdue ? "danger" : "neutral") as Tone,
      drill: "overdue" as OverviewDrill,
    },
    {
      label: __("Timely completion"),
      value: pctText(s.timely_pct),
      sub: __("of completed tasks with a due date"),
      icon: LucideClock,
      drill: "timely" as OverviewDrill,
      meter: s.timely_pct,
      tone: "success" as Tone,
      ...change(s.timely_pct, p.timely_pct, true, "%"),
    },
    {
      label: __("Timesheet hours"),
      value: numberText(s.hours),
      sub: __("logged in this period"),
      icon: LucideTimer,
      iconTone: "info" as Tone,
      drill: "hours" as OverviewDrill,
      ...change(s.hours, p.hours),
    },
    {
      label: __("Billable hours"),
      value: pctText(s.billable_pct),
      sub: __("of timesheet hours"),
      icon: LucideReceipt,
      meter: s.billable_pct,
      drill: "billable" as OverviewDrill,
      ...change(s.billable_pct, p.billable_pct, true, "%"),
    },
    {
      label: __("Leave taken"),
      value: numberText(s.leave_days),
      sub: __("working days"),
      icon: LucideCalendarOff,
      drill: "leave" as OverviewDrill,
      ...change(s.leave_days, p.leave_days),
      deltaTone: "neutral" as Tone,
    },
    {
      label: __("Performance level"),
      value: s.level ? LEVEL_LABELS[s.level] ?? s.level : "—",
      valueTone: s.level ? LEVEL_TONES[s.level] : ("neutral" as Tone),
      sub:
        s.score == null
          ? __("no work to rate yet")
          : __("{0} / 100", String(s.score)),
      icon: LucideAward,
      drill: "score" as OverviewDrill,
      ...change(s.score, p.score),
    },
  ];
});
</script>
