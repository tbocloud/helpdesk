<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("2. Employee-wise monthly performance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Tasks due in this period, in every department. The performance score is the average of the completion rate, the on-time rate and how many working days have a timesheet."
          )
        }}
      </p>
    </div>

    <p
      v-if="!people.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No active agents to report on.") }}
    </p>

    <template v-else>
      <!-- wide screens: one row per person, the name kept in view while scrolling -->
      <div
        class="hidden overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base md:block"
      >
        <table class="w-full min-w-[1300px] text-left text-sm">
          <thead
            class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <tr>
              <th
                scope="col"
                class="sticky left-0 z-10 h-11 bg-surface-gray-1 px-3 pl-4"
              >
                {{ __("Employee") }}
              </th>
              <th
                v-for="col in COLUMNS"
                :key="col.key"
                scope="col"
                class="h-11 whitespace-nowrap px-3 text-right"
              >
                {{ col.label }}
              </th>
              <th scope="col" class="h-11 px-3 pr-4">
                {{ __("Level") }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in people"
              :key="p.user"
              class="group border-b border-outline-gray-1 last:border-0"
              :class="ROW_CLASS"
              @click="isRowClick($event) && emit('drill', p.user)"
            >
              <th
                scope="row"
                class="sticky left-0 z-10 bg-surface-base px-3 py-2.5 group-hover:bg-surface-gray-1 pl-4 text-left font-normal"
              >
                <button
                  type="button"
                  aria-haspopup="dialog"
                  class="flex items-center gap-2 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="emit('drill', p.user)"
                >
                  <PersonAvatar :name="p.name" size="sm" />
                  <span class="flex min-w-0 flex-col">
                    <span class="truncate font-medium text-ink-gray-9">{{
                      p.name
                    }}</span>
                    <span class="truncate text-xs text-ink-gray-6">{{
                      roleText(p)
                    }}</span>
                  </span>
                </button>
              </th>
              <td
                v-for="col in COLUMNS"
                :key="col.key"
                class="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums"
                :class="
                  col.key === 'overdue' && p.overdue
                    ? 'text-danger'
                    : 'text-ink-gray-8'
                "
              >
                {{ col.text(p) }}
              </td>
              <td class="whitespace-nowrap px-3 py-2.5 pr-4">
                <LevelBadge :level="p.level" :score="p.score" />
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- phones: a card per person -->
      <ul class="flex flex-col gap-3 md:hidden">
        <li
          v-for="p in people"
          :key="p.user"
          class="cursor-pointer rounded-xl border border-outline-gray-2 bg-surface-base p-4"
          @click="isRowClick($event) && emit('drill', p.user)"
        >
          <button
            type="button"
            aria-haspopup="dialog"
            class="flex w-full items-center justify-between gap-2 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            @click="emit('drill', p.user)"
          >
            <span class="flex min-w-0 items-center gap-2">
              <PersonAvatar :name="p.name" size="sm" />
              <span class="flex min-w-0 flex-col">
                <span class="truncate font-medium text-ink-gray-9">{{
                  p.name
                }}</span>
                <span class="truncate text-xs text-ink-gray-6">{{
                  roleText(p)
                }}</span>
              </span>
            </span>
            <LevelBadge :level="p.level" :score="p.score" />
          </button>
          <dl class="mt-3 grid grid-cols-3 gap-x-3 gap-y-2 text-xs">
            <div v-for="col in COLUMNS" :key="col.key">
              <dt class="text-ink-gray-6">{{ col.label }}</dt>
              <dd
                class="font-mono text-sm tabular-nums"
                :class="
                  col.key === 'overdue' && p.overdue
                    ? 'text-danger'
                    : 'text-ink-gray-9'
                "
              >
                {{ col.text(p) }}
              </dd>
            </div>
          </dl>
        </li>
      </ul>
    </template>
  </section>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { useId } from "vue";
import { isRowClick, ROW_CLASS } from "../hr-dashboard/rowClick";
import { numberText, pctText, type Person } from "./hrReport";
import LevelBadge from "./LevelBadge.vue";

defineProps<{ people: Person[] }>();
const emit = defineEmits<{ drill: [user: string] }>();
const headingId = useId();

const roleText = (p: Person) =>
  [p.department || p.team, p.designation].filter(Boolean).join(" · ") ||
  __("No department");

const COLUMNS: { key: string; label: string; text: (p: Person) => string }[] = [
  {
    key: "projects",
    label: __("Projects"),
    text: (p) => numberText(p.projects),
  },
  { key: "assigned", label: __("Tasks"), text: (p) => numberText(p.assigned) },
  { key: "completed", label: __("Done"), text: (p) => numberText(p.completed) },
  { key: "on_time", label: __("On time"), text: (p) => numberText(p.on_time) },
  { key: "late", label: __("Late"), text: (p) => numberText(p.late) },
  { key: "overdue", label: __("Overdue"), text: (p) => numberText(p.overdue) },
  { key: "timely", label: __("Timely"), text: (p) => pctText(p.timely_pct) },
  {
    key: "delay",
    label: __("Avg delay"),
    text: (p) => (p.avg_delay == null ? "—" : __("{0} d", String(p.avg_delay))),
  },
  { key: "hours", label: __("Hours"), text: (p) => numberText(p.hours) },
  {
    key: "billable",
    label: __("Billable"),
    text: (p) => pctText(p.billable_pct),
  },
  {
    key: "leave",
    label: __("Leave"),
    text: (p) => numberText(p.leave_days),
  },
];
</script>
