<template>
  <!-- a month of the Leave dashboard: how many people are on leave each working day, the
       darker the more; holidays marked H, weekly offs faint, today ringed -->
  <HrCard
    accent="amber"
    :icon="LucideCalendarDays"
    :title="dayjs(`${month}-01`).format('MMMM YYYY')"
    :subtitle="__('People on leave each working day')"
  >
    <template #actions>
      <div class="flex items-center gap-1">
        <Button
          size="sm"
          variant="ghost"
          :label="__('Full calendar')"
          :route="{ name: 'HrLeaveCalendar' }"
        />
        <Button
          size="sm"
          variant="ghost"
          :aria-label="__('Previous month')"
          :disabled="at <= 0"
          @click="at--"
        >
          <template #icon
            ><LucideChevronLeft class="size-4" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="sm"
          variant="ghost"
          :aria-label="__('Next month')"
          :disabled="at >= months.length - 1"
          @click="at++"
        >
          <template #icon
            ><LucideChevronRight class="size-4" aria-hidden="true"
          /></template>
        </Button>
      </div>
    </template>

    <div
      class="grid grid-cols-7 gap-1.5 text-center"
      role="list"
      :aria-label="dayjs(`${month}-01`).format('MMMM YYYY')"
    >
      <span
        v-for="name in WEEKDAYS"
        :key="name"
        class="pb-1 text-xs font-semibold text-ink-gray-6"
        aria-hidden="true"
        >{{ name }}</span
      >
      <span v-for="n in lead" :key="`blank-${n}`" aria-hidden="true" />
      <span
        v-for="day in shown"
        :key="day.date"
        role="listitem"
        class="flex aspect-square min-h-9 flex-col items-center justify-center rounded-lg text-sm tabular-nums"
        :class="[
          day.off === 'weekly'
            ? 'text-ink-gray-4'
            : day.off === 'holiday'
            ? 'bg-info-soft text-info'
            : 'text-ink-gray-8',
          day.date === today ? 'ring-2 ring-highlight' : '',
          shade(day) >= 3 ? 'text-ink-base' : '',
        ]"
        :style="fill(day)"
        :title="title(day)"
        :aria-label="title(day)"
      >
        <span class="font-semibold leading-none">{{
          Number(day.date.slice(8))
        }}</span>
        <span
          v-if="day.off === 'holiday'"
          class="mt-0.5 text-[10px] font-bold leading-none"
          aria-hidden="true"
          >H</span
        >
        <span
          v-else-if="day.people"
          class="mt-0.5 text-[11px] leading-none"
          aria-hidden="true"
          >{{ day.people }}</span
        >
      </span>
    </div>

    <p
      class="mt-4 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-ink-gray-6"
    >
      {{ __("Fewer") }}
      <span
        v-for="level in 5"
        :key="level"
        class="size-3.5 rounded"
        :style="{ background: SHADES[level - 1] }"
        aria-hidden="true"
      />
      {{ __("More") }} ·
      <span class="size-3.5 rounded ring-2 ring-highlight" aria-hidden="true" />
      {{ __("Today") }} · <span class="font-bold text-info">H</span>
      {{ __("holiday") }}
    </p>
  </HrCard>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, ref } from "vue";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideChevronLeft from "~icons/lucide/chevron-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import HrCard from "./HrCard.vue";
import type { LeaveDay } from "./hrDashboard";

const props = defineProps<{ days: LeaveDay[]; today: string }>();

const WEEKDAYS = [
  __("Mon"),
  __("Tue"),
  __("Wed"),
  __("Thu"),
  __("Fri"),
  __("Sat"),
  __("Sun"),
];
// the five steps of "more people away", from the leave colour
const SHADES = [12, 25, 45, 70, 100].map(
  (pct) => `color-mix(in srgb, var(--cc-amber) ${pct}%, transparent)`
);

const months = computed(() => [
  ...new Set(props.days.map((d) => d.date.slice(0, 7))),
]);
const at = ref(Math.max(0, months.value.indexOf(props.today.slice(0, 7))));
const month = computed(() => months.value[at.value] ?? props.today.slice(0, 7));
const shown = computed(() =>
  props.days.filter((d) => d.date.startsWith(month.value))
);
// Monday first: the blank cells before the 1st
const lead = computed(() => (dayjs(`${month.value}-01`).day() + 6) % 7);
const most = computed(() => Math.max(1, ...props.days.map((d) => d.people)));

function shade(day: LeaveDay) {
  if (day.off || !day.people) return -1;
  return Math.min(4, Math.ceil((day.people / most.value) * 5) - 1);
}

function fill(day: LeaveDay) {
  const level = shade(day);
  if (level >= 0) return { background: SHADES[level] };
  return day.off ? undefined : { background: "var(--surface-gray-1)" };
}

function title(day: LeaveDay) {
  const date = dayjs(day.date).format("ddd D MMM");
  if (day.off === "holiday")
    return `${date}: ${day.holiday ?? __("a holiday")}`;
  if (day.off === "weekly") return `${date}: ${__("a weekly off")}`;
  return day.people === 1
    ? __("{0}: 1 person on leave", date)
    : __("{0}: {1} people on leave", date, String(day.people));
}
</script>
