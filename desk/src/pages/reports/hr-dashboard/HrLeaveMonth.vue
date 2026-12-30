<template>
  <!-- the Leave calendar's month: a bar per leave across its working days, in its type's
       colour, dashed while it waits for approval. Sunday is narrow: it is always off -->
  <div class="overflow-x-auto">
    <div class="min-w-[720px]">
      <div
        class="week-grid border-t border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold text-ink-gray-6"
        aria-hidden="true"
      >
        <span v-for="name in WEEKDAYS" :key="name" class="px-3 py-2">{{
          name
        }}</span>
      </div>
      <div
        v-for="week in weeks"
        :key="week.key"
        class="relative min-h-[142px] border-t border-outline-gray-2"
      >
        <div class="week-grid absolute inset-0">
          <template v-for="(day, i) in week.days" :key="i">
            <button
              v-if="day"
              type="button"
              class="flex min-w-0 items-start gap-1.5 border-r border-outline-gray-1 px-1.5 py-1.5 text-left transition-colors last:border-r-0 hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
              :class="[
                day.off === 'holiday'
                  ? 'bg-surface-gray-3'
                  : day.off
                  ? 'bg-surface-gray-1'
                  : '',
                day.date === selectedDay ? 'bg-brand-soft' : '',
              ]"
              :aria-label="dayLabel(day)"
              :aria-current="day.date === today ? 'date' : undefined"
              @click="emit('day', day.date)"
            >
              <span
                class="grid size-[26px] shrink-0 place-items-center rounded-full text-sm font-semibold tabular-nums"
                :class="[
                  day.off === 'weekly' ? 'text-ink-gray-6' : 'text-ink-gray-9',
                  day.date === today ? 'ring-2 ring-highlight' : '',
                ]"
                >{{ Number(day.date.slice(8)) }}</span
              >
              <span
                v-if="day.holiday || day.date === today"
                class="line-clamp-2 min-w-0 pt-1 text-xs font-semibold text-ink-gray-7"
                >{{ day.holiday ?? __("Today") }}</span
              >
            </button>
            <span
              v-else
              class="border-r border-outline-gray-1 bg-surface-gray-1 last:border-r-0"
            />
          </template>
        </div>
        <div
          class="week-grid pointer-events-none relative auto-rows-[28px] gap-y-1 pb-1.5 pt-[38px]"
        >
          <button
            v-for="bar in week.bars"
            :key="bar.leave.name + bar.column"
            type="button"
            class="pointer-events-auto mx-1 flex min-w-0 items-center gap-1.5 rounded-full border-2 pl-0.5 pr-2 text-left text-xs font-semibold transition hover:brightness-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :class="[
              bar.leave.waiting ? 'border-dashed bg-surface-base' : '',
              bar.leave.name === selected ? 'ring-2 ring-brand' : '',
            ]"
            :style="{
              gridColumn: bar.column,
              gridRow: bar.row,
              ...barStyle(bar.leave),
            }"
            :aria-label="leaveLabel(bar.leave)"
            :title="leaveLabel(bar.leave)"
            :aria-pressed="bar.leave.name === selected"
            @click="emit('leave', bar.leave.name)"
          >
            <PersonAvatar
              :name="bar.leave.employee_name"
              size="xs"
              :fill="tone(bar.leave.leave_type).ink"
            />
            <span class="min-w-0 flex-1 truncate">{{
              bar.leave.employee_name
            }}</span>
            <span
              v-if="halfDayOnly(bar.leave)"
              class="shrink-0"
              aria-hidden="true"
              >½</span
            >
          </button>
          <template v-for="(count, i) in week.hidden" :key="`more-${i}`">
            <button
              v-if="count"
              type="button"
              class="pointer-events-auto h-5 self-start truncate rounded px-3 text-left text-xs font-semibold text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              :style="{ gridColumn: i + 1, gridRow: LINES + 1 }"
              @click="emit('day', week.days[i]!.date)"
            >
              {{ __("+{0} more", String(count)) }}
            </button>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import {
  awayOn,
  halfDayOnly,
  LINES,
  monthWeeks,
  type CalendarDay,
  type CalendarLeave,
  type LeaveTone,
} from "./leaveCalendar";

const props = defineProps<{
  days: CalendarDay[];
  leaves: CalendarLeave[];
  today: string;
  /** the leave or the day whose details are open */
  selected: string | null;
  selectedDay: string | null;
  tone: (leaveType: string | null) => LeaveTone;
  leaveLabel: (leave: CalendarLeave) => string;
}>();
const emit = defineEmits<{
  (e: "leave", name: string): void;
  (e: "day", date: string): void;
}>();

const WEEKDAYS = [
  __("Mon"),
  __("Tue"),
  __("Wed"),
  __("Thu"),
  __("Fri"),
  __("Sat"),
  __("Sun"),
];

const weeks = computed(() => monthWeeks(props.days, props.leaves));

function barStyle(leave: CalendarLeave) {
  const { ink, soft } = props.tone(leave.leave_type);
  return leave.waiting
    ? { borderColor: ink, color: ink }
    : { borderColor: soft, background: soft, color: "var(--ink-gray-9)" };
}

function dayLabel(day: CalendarDay) {
  const date = dayjs(day.date).format("dddd D MMMM");
  if (day.off)
    return `${date}: ${
      day.off === "holiday"
        ? day.holiday ?? __("a holiday")
        : __("a weekly off")
    }`;
  const n = awayOn(props.leaves, day).length;
  return n === 1
    ? __("{0}: 1 person on leave", date)
    : n
    ? __("{0}: {1} people on leave", date, String(n))
    : __("{0}: no one on leave", date);
}
</script>

<style scoped>
.week-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr)) minmax(0, 0.55fr);
}
</style>
