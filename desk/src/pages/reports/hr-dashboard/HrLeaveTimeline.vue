<template>
  <!-- the approved leave of the next 30 days on one time line: a row per person, a bar
       per leave in its type's colour, holidays marked on the scale -->
  <HrCard
    id="leave-upcoming"
    accent="blue"
    :icon="LucideCalendarRange"
    :title="__('Coming up: next 30 days')"
    :subtitle="
      __(
        '{0} approved requests · {1} in all',
        String(leaves.length),
        daysText(total)
      )
    "
  >
    <p v-if="!leaves.length" class="py-6 text-center text-p-sm text-ink-gray-6">
      {{ __("No leave starts in the next 30 days.") }}
    </p>
    <div v-else class="overflow-x-auto">
      <div class="min-w-[640px]">
        <ul
          class="mb-2 flex flex-wrap justify-end gap-x-4 gap-y-1 text-xs text-ink-gray-7"
          :aria-label="__('Leave types')"
        >
          <li
            v-for="kind in kinds"
            :key="kind"
            class="flex items-center gap-1.5"
          >
            <span
              class="size-2.5 rounded-sm"
              :style="{ background: colour(kind) }"
              aria-hidden="true"
            />
            {{ kind }}
          </li>
        </ul>
        <div
          class="relative ml-40 h-6 text-xs text-ink-gray-6"
          aria-hidden="true"
        >
          <span
            v-for="tick in ticks"
            :key="tick.date"
            class="absolute whitespace-nowrap"
            :style="{ left: `${tick.at}%` }"
            >{{ tick.label }}</span
          >
        </div>
        <ul class="flex flex-col gap-2" role="list">
          <li
            v-for="leave in leaves"
            :key="leave.user + leave.from_date"
            class="flex items-center"
          >
            <span class="flex w-40 shrink-0 flex-col pr-3">
              <span class="truncate text-sm font-semibold text-ink-gray-9">{{
                leave.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">{{
                leave.department ?? "—"
              }}</span>
            </span>
            <span class="relative h-9 flex-1 rounded-lg bg-surface-gray-1">
              <span
                v-for="tick in ticks.slice(1)"
                :key="tick.date"
                class="absolute inset-y-0 border-l border-outline-gray-2"
                :style="{ left: `${tick.at}%` }"
                aria-hidden="true"
              />
              <span
                class="absolute inset-y-1 flex items-center overflow-hidden rounded-md px-2 text-xs font-semibold text-ink-base"
                :style="bar(leave)"
                :title="describe(leave)"
              >
                <span class="truncate">{{
                  `${short(leave.leave_type)} · ${daysText(leave.days)}`
                }}</span>
              </span>
              <span class="sr-only">{{ describe(leave) }}</span>
            </span>
          </li>
        </ul>
      </div>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideCalendarRange from "~icons/lucide/calendar-range";
import HrCard from "./HrCard.vue";
import {
  daysText,
  rangeText,
  type LeaveDay,
  type UpcomingLeave,
} from "./hrDashboard";

const props = defineProps<{
  leaves: UpcomingLeave[];
  today: string;
  /** the dashboard's calendar, for the holidays on the scale */
  days: LeaveDay[];
  colour: (leaveType: string | null) => string;
}>();

const SPAN = 31;
const start = computed(() => dayjs(props.today).add(1, "day"));
const total = computed(() =>
  props.leaves.reduce((sum, leave) => sum + leave.days, 0)
);
const kinds = computed(() => [
  ...new Set(props.leaves.map((l) => l.leave_type ?? __("Leave"))),
]);

function at(date: string) {
  const days = dayjs(date).diff(start.value, "day");
  return Math.min(100, Math.max(0, (days / SPAN) * 100));
}

// a mark every six days, and the named holidays
const ticks = computed(() => {
  const holidays = new Map(
    props.days
      .filter((d) => d.off === "holiday")
      .map((d) => [d.date, d.holiday])
  );
  return Array.from({ length: 6 }, (_, i) => {
    const date = start.value.add(i * 6, "day").format("YYYY-MM-DD");
    return {
      date,
      at: at(date),
      label: holidays.has(date)
        ? `${dayjs(date).format("D MMM")} · ${__("holiday")}`
        : dayjs(date).format("D MMM"),
    };
  });
});
function bar(leave: UpcomingLeave) {
  const left = at(leave.from_date);
  const right = at(dayjs(leave.to_date).add(1, "day").format("YYYY-MM-DD"));
  return {
    left: `${left}%`,
    width: `${Math.max(right - left, 2.5)}%`,
    background: props.colour(leave.leave_type),
  };
}

/** "Earned leave" → "Earned": the bar has little room */
function short(leaveType: string | null) {
  return (leaveType ?? __("Leave")).replace(/\s*leave$/i, "") || __("Leave");
}

function describe(leave: UpcomingLeave) {
  return `${leave.name}: ${leave.leave_type ?? __("Leave")}, ${rangeText(
    leave.from_date,
    leave.to_date
  )} (${daysText(leave.days)})`;
}
</script>
