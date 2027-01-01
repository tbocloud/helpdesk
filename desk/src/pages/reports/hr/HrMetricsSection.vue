<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("6. Additional HR performance metrics") }}
    </h2>

    <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <StatTile
        action
        :label="__('Utilization')"
        :value="pctText(s.utilization_pct)"
        :sub="__('of available hours, leave taken out')"
        :meter="s.utilization_pct"
        v-bind="change(s.utilization_pct, p.utilization_pct, true, '%')"
        @click="emit('review', 'utilization')"
      />
      <StatTile
        action
        :label="__('Timesheet compliance')"
        :value="pctText(s.compliance_pct)"
        :sub="__('of working days with a timesheet')"
        :meter="s.compliance_pct"
        v-bind="change(s.compliance_pct, p.compliance_pct, true, '%')"
        @click="emit('review', 'compliance')"
      />
      <StatTile
        action
        :label="__('Rework rate')"
        :value="pctText(s.rework_pct)"
        :sub="__('of completed tasks sent back or reopened')"
        v-bind="change(s.rework_pct, p.rework_pct, false, '%')"
        @click="emit('review', 'rework')"
      />
      <StatTile
        action
        :label="__('Overtime')"
        :value="numberText(s.overtime)"
        :sub="__('hours logged past the work day')"
        v-bind="change(s.overtime, p.overtime, false)"
        @click="emit('review', 'overtime')"
      />
    </div>

    <div class="grid grid-cols-1 gap-3 xl:grid-cols-3">
      <!-- item 62: tasks per person, against the team's average -->
      <section
        class="flex flex-col gap-2 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-labelledby="workloadId"
      >
        <h3
          :id="workloadId"
          class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{ __("Workload distribution") }}
        </h3>
        <p
          v-if="!busy.length"
          class="py-6 text-center text-p-sm text-ink-gray-6"
        >
          {{ __("No tasks in this period.") }}
        </p>
        <ul v-else class="flex flex-col gap-2">
          <li
            v-for="person in busy"
            :key="person.user"
            class="flex flex-col gap-1 rounded"
            :class="ROW_CLASS"
            @click="isRowClick($event) && emit('drill', person.user)"
          >
            <span class="flex items-center justify-between gap-2 text-sm">
              <button
                type="button"
                aria-haspopup="dialog"
                class="truncate rounded text-left text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                @click="emit('drill', person.user)"
              >
                {{ person.name }}
              </button>
              <span class="flex shrink-0 items-center gap-2">
                <span
                  v-if="person.workload"
                  class="text-xs"
                  :class="INK[WORKLOAD[person.workload].tone]"
                  >{{ WORKLOAD[person.workload].label }}</span
                >
                <span class="font-mono tabular-nums text-ink-gray-9">{{
                  person.assigned
                }}</span>
              </span>
            </span>
            <span
              class="h-1.5 rounded-full bg-surface-gray-2"
              aria-hidden="true"
            >
              <span
                class="block h-full rounded-full bg-surface-gray-7"
                :style="{ width: `${(person.assigned / most) * 100}%` }"
              />
            </span>
          </li>
        </ul>
      </section>

      <!-- items 64 and 65 -->
      <section
        v-for="list in lists"
        :key="list.key"
        class="flex flex-col gap-2 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        :aria-label="list.title"
      >
        <h3
          class="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{ list.title }}
        </h3>
        <p
          v-if="!list.people.length"
          class="py-6 text-center text-p-sm text-ink-gray-6"
        >
          {{ list.empty }}
        </p>
        <ul v-else class="flex flex-col">
          <li
            v-for="person in list.people"
            :key="person.user"
            class="flex items-start justify-between gap-3 border-t border-outline-gray-1 py-2 first:border-0"
            :class="ROW_CLASS"
            @click="isRowClick($event) && emit('drill', person.user)"
          >
            <button
              type="button"
              aria-haspopup="dialog"
              class="flex min-w-0 flex-col rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              @click="emit('drill', person.user)"
            >
              <span class="truncate text-sm font-medium text-ink-gray-9">{{
                person.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{
                  person.why?.join(" · ") ||
                  __("{0} tasks done", String(person.completed))
                }}
              </span>
            </button>
            <LevelBadge :level="person.level" :score="person.score" />
          </li>
        </ul>
      </section>
    </div>

    <!-- item 66 -->
    <div
      class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
    >
      <table class="w-full min-w-[480px] text-left text-sm">
        <caption
          class="px-4 pb-2 pt-3 text-left text-[11px] font-bold uppercase tracking-[0.06em] text-ink-gray-7"
        >
          {{
            __("{0} vs {1}", report.previous_label, report.label)
          }}
        </caption>
        <thead class="border-y border-outline-gray-2 bg-surface-gray-1">
          <tr class="text-xs text-ink-gray-6">
            <th scope="col" class="h-9 px-3 pl-4 font-medium">
              {{ __("Measure") }}
            </th>
            <th scope="col" class="px-3 text-right font-medium">
              {{ report.previous_label }}
            </th>
            <th scope="col" class="px-3 pr-4 text-right font-medium">
              {{ report.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in comparison"
            :key="row.label"
            class="border-b border-outline-gray-1 last:border-0"
          >
            <th scope="row" class="px-3 py-2 pl-4 font-normal text-ink-gray-8">
              {{ row.label }}
            </th>
            <td class="px-3 text-right font-mono tabular-nums text-ink-gray-7">
              {{ row.before }}
            </td>
            <td
              class="px-3 pr-4 text-right font-mono tabular-nums text-ink-gray-9"
            >
              {{ row.now }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { INK } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import { isRowClick, ROW_CLASS } from "../hr-dashboard/rowClick";
import {
  change,
  numberText,
  pctText,
  WORKLOAD,
  type HrReport,
  type ReviewDrill,
} from "./hrReport";
import LevelBadge from "./LevelBadge.vue";

const props = defineProps<{ report: HrReport }>();
const emit = defineEmits<{
  drill: [user: string];
  review: [what: ReviewDrill];
}>();
const headingId = useId();
const workloadId = useId();

const s = computed(() => props.report.summary);
const p = computed(() => props.report.previous);

const busy = computed(() =>
  props.report.people
    .filter((person) => person.assigned)
    .sort((a, b) => b.assigned - a.assigned)
);
const most = computed(() => Math.max(1, ...busy.value.map((x) => x.assigned)));

const lists = computed(() => [
  {
    key: "top",
    title: __("Top performing employees"),
    people: props.report.highlights.top,
    empty: __("No one had work to rate yet."),
  },
  {
    key: "support",
    title: __("Employees requiring support"),
    people: props.report.highlights.support,
    empty: __("No one is behind in this period."),
  },
]);

const comparison = computed(() => {
  const rows: [string, (x: HrReport["summary"]) => string][] = [
    [__("Tasks assigned"), (x) => numberText(x.assigned)],
    [__("Tasks completed"), (x) => numberText(x.completed)],
    [__("Timely completion"), (x) => pctText(x.timely_pct)],
    [__("Timesheet hours"), (x) => numberText(x.hours)],
    [__("Billable hours"), (x) => pctText(x.billable_pct)],
    [__("Utilization"), (x) => pctText(x.utilization_pct)],
    [__("Timesheet compliance"), (x) => pctText(x.compliance_pct)],
    [__("Leave taken (days)"), (x) => numberText(x.leave_days)],
    [__("Performance score"), (x) => numberText(x.score)],
  ];
  return rows.map(([label, text]) => ({
    label,
    before: text(p.value),
    now: text(s.value),
  }));
});
</script>
