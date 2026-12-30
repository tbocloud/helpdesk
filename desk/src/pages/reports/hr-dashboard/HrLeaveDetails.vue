<template>
  <!-- the Leave calendar's side panel: one leave, or everyone away on a day -->
  <aside
    ref="panel"
    tabindex="-1"
    class="w-full shrink-0 overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base focus:outline-none xl:sticky xl:top-4 xl:w-80"
    :style="{ '--accent': accent.ink }"
    :aria-label="heading"
    @keydown.esc="emit('close')"
  >
    <header class="px-4 pb-4 pt-3" :style="{ background: accent.soft }">
      <div class="flex items-center justify-between gap-2">
        <h2 class="text-base font-semibold text-ink-gray-9">{{ heading }}</h2>
        <Button :aria-label="__('Close')" @click="emit('close')">
          <template #icon
            ><LucideX class="size-4" aria-hidden="true"
          /></template>
        </Button>
      </div>
      <div v-if="leave" class="mt-2 flex items-center gap-3">
        <PersonAvatar
          :name="leave.employee_name"
          size="xl"
          :fill="accent.ink"
        />
        <div class="min-w-0">
          <p class="break-words text-lg font-bold text-ink-gray-9">
            {{ leave.employee_name }}
          </p>
          <p class="text-p-sm text-ink-gray-7">
            {{ leave.department ?? __("No department") }}
          </p>
        </div>
      </div>
      <p v-else class="mt-1 text-lg font-bold text-ink-gray-9">{{ dayNote }}</p>
    </header>

    <div v-if="leave" class="flex flex-col gap-4 p-4">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="text-base font-semibold text-ink-gray-9">{{
          leave.leave_type ?? __("Leave")
        }}</span>
        <span
          class="flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold"
          :class="
            leave.waiting
              ? 'bg-warning-soft text-warning'
              : 'bg-success-soft text-success'
          "
        >
          <component
            :is="leave.waiting ? LucideClock : LucideCheck"
            class="size-3.5"
            aria-hidden="true"
          />
          {{ leave.waiting ? __("Waiting for approval") : __("Approved") }}
        </span>
      </div>

      <div
        class="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 text-center"
      >
        <template v-for="(end, i) in ends" :key="end.label">
          <LucideArrowRight
            v-if="i"
            class="size-4 text-ink-gray-6"
            aria-hidden="true"
          />
          <p
            class="rounded-xl px-1.5 py-2.5"
            :style="{ background: accent.soft }"
          >
            <span class="block text-xs text-ink-gray-7"
              >{{ end.label }} {{ dayjs(end.date).format("ddd") }}</span
            >
            <span
              class="block text-xl font-bold tabular-nums"
              :style="{ color: accent.ink }"
              >{{ dayjs(end.date).format("D MMM") }}</span
            >
          </p>
        </template>
      </div>

      <dl class="divide-y divide-outline-gray-1 text-sm">
        <div
          v-for="row in rows"
          :key="row.label"
          class="flex justify-between gap-4 py-2"
        >
          <dt class="shrink-0 text-ink-gray-6">{{ row.label }}</dt>
          <dd
            class="min-w-0 break-words text-right font-semibold text-ink-gray-9"
          >
            {{ row.value }}
          </dd>
        </div>
      </dl>

      <div v-if="balance" class="flex items-center gap-3">
        <svg
          v-if="balance.allocated"
          class="size-[60px] shrink-0 -rotate-90"
          viewBox="0 0 60 60"
          fill="none"
          stroke-width="8"
          aria-hidden="true"
        >
          <circle cx="30" cy="30" r="25" stroke="var(--surface-gray-4)" />
          <circle
            cx="30"
            cy="30"
            r="25"
            pathLength="100"
            :stroke="accent.ink"
            :stroke-dasharray="`${share} 100`"
          />
        </svg>
        <p>
          <span class="block text-lg font-bold tabular-nums text-ink-gray-9">{{
            balance.allocated
              ? __(
                  "{0} of {1} days left",
                  String(balance.left),
                  String(balance.allocated)
                )
              : __("{0} left", daysText(balance.left))
          }}</span>
          <span class="text-p-sm text-ink-gray-6">{{
            __("{0} balance as of today", leave.leave_type ?? __("Leave"))
          }}</span>
        </p>
      </div>

      <div
        v-if="leave.department"
        class="rounded-xl bg-surface-gray-1 px-3.5 py-3"
      >
        <h3 class="text-sm font-semibold text-ink-gray-9">
          {{ __("Others on leave in {0}", leave.department) }}
        </h3>
        <p class="mt-0.5 text-p-sm text-ink-gray-7">{{ others }}</p>
      </div>

      <HrRecordActions
        v-if="leave.waiting"
        doctype="Leave Application"
        :name="leave.name"
        :actions="['reject', 'approve']"
        @done="emit('changed')"
      />
      <RouterLink
        v-if="linked"
        :to="recordRoute('Leave Application', leave.name)"
        class="self-start rounded text-sm font-semibold text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      >
        {{ __("Open full leave application") }}
      </RouterLink>
    </div>

    <ul
      v-else-if="people.length"
      class="divide-y divide-outline-gray-1 px-4 py-1"
      role="list"
    >
      <li v-for="p in people" :key="p.name">
        <button
          type="button"
          class="flex w-full items-center gap-3 rounded py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          @click="emit('leave', p.name)"
        >
          <PersonAvatar
            :name="p.employee_name"
            size="lg"
            :fill="tone(p.leave_type).ink"
          />
          <span class="flex min-w-0 flex-col">
            <span class="truncate font-semibold text-ink-gray-9">{{
              p.employee_name
            }}</span>
            <span class="text-xs text-ink-gray-6">{{ describe(p) }}</span>
          </span>
        </button>
      </li>
    </ul>
  </aside>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { Button, dayjs } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import LucideArrowRight from "~icons/lucide/arrow-right";
import LucideCheck from "~icons/lucide/check";
import LucideClock from "~icons/lucide/clock";
import LucideX from "~icons/lucide/x";
import { daysText, dayText } from "./hrDashboard";
import { recordRoute } from "./hrRecord";
import HrRecordActions from "./HrRecordActions.vue";
import {
  awayOn,
  halfDayOnly,
  type CalendarDay,
  type CalendarLeave,
  type LeaveBalances,
  type LeaveTone,
} from "./leaveCalendar";

const props = defineProps<{
  /** one leave; without it, the day's people */
  leave: CalendarLeave | null;
  day: CalendarDay | null;
  /** the month's leave as filtered: the people a day lists */
  shown: CalendarLeave[];

  balances: LeaveBalances | null;
  /** the ERP site answered, so the leave application can be opened */
  linked: boolean;
  tone: (leaveType: string | null) => LeaveTone;
  describe: (leave: CalendarLeave) => string;
}>();
const emit = defineEmits<{
  (e: "close"): void;
  (e: "leave", name: string): void;
  (e: "changed"): void;
}>();

const panel = ref<HTMLElement | null>(null);
// beside the calendar it stays in view; under it, on a narrow screen, focus scrolls to it
watch(
  () => props.leave?.name ?? props.day?.date,
  async () => {
    await nextTick();
    panel.value?.focus();
  },
  { immediate: true }
);

const accent = computed<LeaveTone>(() =>
  props.leave
    ? props.tone(props.leave.leave_type)
    : { ink: "var(--brand)", soft: "var(--brand-soft)" }
);
const heading = computed(() =>
  props.leave
    ? __("Leave details")
    : dayjs(props.day?.date).format("dddd, D MMMM")
);

const people = computed(() =>
  props.day ? awayOn(props.shown, props.day) : []
);
const dayNote = computed(() => {
  const n = people.value.length;
  if (!n && props.day?.off === "holiday")
    return __("Holiday: {0}", props.day.holiday ?? "");
  if (!n && props.day?.off) return __("Weekly off");
  if (!n) return __("No one is on leave");
  return n === 1
    ? __("1 person on leave")
    : __("{0} people on leave", String(n));
});

const ends = computed(() =>
  props.leave
    ? [
        { label: __("From"), date: props.leave.from_date },
        { label: __("To"), date: props.leave.to_date },
      ]
    : []
);
const rows = computed(() => {
  const l = props.leave;
  if (!l) return [];
  return [
    {
      label: __("Duration"),
      value: halfDayOnly(l) ? __("Half day") : daysText(l.days),
    },
    {
      label: __("Half day on"),
      value: !halfDayOnly(l) && l.half_day_on && dayText(l.half_day_on),
    },
    {
      label: __("Returns to work"),
      value: l.returns_on ? dayText(l.returns_on) : __("Same day"),
    },
    {
      label: __("Applied on"),
      value: l.applied_on && dayjs(l.applied_on).format("D MMM YYYY"),
    },
    { label: __("Leave approver"), value: l.approver },
  ].filter((row) => row.value);
});

const balance = computed(() => {
  const l = props.leave;
  return (l && props.balances?.[l.employee]?.[l.leave_type ?? ""]) || null;
});
const share = computed(() => {
  const { left = 0, allocated } = balance.value ?? {};
  return allocated ? Math.min(100, Math.max(0, (left / allocated) * 100)) : 0;
});

const others = computed(
  () =>
    (props.leave?.others ?? [])
      .map((o) => (o.waiting ? __("{0} (not approved yet)", o.name) : o.name))
      .join(", ") || __("No one else is on leave on these dates.")
);
</script>
