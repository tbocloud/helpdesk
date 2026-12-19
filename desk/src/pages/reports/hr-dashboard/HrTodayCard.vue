<template>
  <HrCard
    accent="cyan"
    :icon="LucideCalendarCheck"
    :title="__('Today')"
    :subtitle="todayLine"
  >
    <div class="flex flex-col gap-5">
      <div class="flex flex-wrap items-center gap-5">
        <!-- the ring: each part of the team as an arc, its count in the legend -->
        <div
          class="relative size-36 shrink-0"
          role="img"
          :aria-label="ringLabel"
        >
          <svg
            viewBox="0 0 120 120"
            class="size-36 -rotate-90"
            aria-hidden="true"
          >
            <circle
              cx="60"
              cy="60"
              :r="RADIUS"
              fill="none"
              stroke-width="14"
              class="stroke-surface-gray-2"
            />
            <circle
              v-for="arc in arcs"
              :key="arc.key"
              cx="60"
              cy="60"
              :r="RADIUS"
              fill="none"
              stroke-width="14"
              :stroke="arc.color"
              :stroke-dasharray="`${arc.length} ${CIRCUMFERENCE - arc.length}`"
              :stroke-dashoffset="-arc.offset"
              class="transition-[stroke-dasharray] duration-500 motion-reduce:transition-none"
            />
          </svg>
          <span
            class="absolute inset-0 flex flex-col items-center justify-center"
            aria-hidden="true"
          >
            <span
              class="font-mono text-2xl font-semibold tabular-nums text-ink-gray-9"
              >{{ status.present }}</span
            >
            <span class="text-xs text-ink-gray-6">{{
              __("present of {0}", String(total))
            }}</span>
          </span>
        </div>
        <ul class="flex min-w-[10rem] flex-1 flex-col gap-2" role="list">
          <li
            v-for="part in parts"
            :key="part.key"
            class="flex items-center gap-2.5 text-sm"
          >
            <span
              class="size-2.5 shrink-0 rounded-full"
              :style="{ background: part.color }"
              aria-hidden="true"
            />
            <span class="flex-1 text-ink-gray-7">{{ part.label }}</span>
            <span
              class="font-mono font-semibold tabular-nums text-ink-gray-9"
              >{{ part.value }}</span
            >
          </li>
        </ul>
      </div>

      <p
        v-if="!workingDay"
        class="flex items-center gap-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-7"
      >
        <LucideSunMedium class="size-4 shrink-0" aria-hidden="true" />
        {{ __("Today is a day off on the work calendar.") }}
      </p>

      <div class="flex flex-col gap-2">
        <h3
          class="text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
        >
          {{ __("On leave today") }}
        </h3>
        <p
          v-if="!status.people_on_leave.length"
          class="flex items-center gap-2 text-p-sm text-ink-gray-6"
        >
          <LucideCircleCheck class="size-4 text-success" aria-hidden="true" />
          {{ __("Everyone is in today.") }}
        </p>
        <ul
          v-else
          class="flex flex-col divide-y divide-outline-gray-1"
          role="list"
        >
          <li
            v-for="p in status.people_on_leave"
            :key="p.user + p.from_date"
            class="flex items-center gap-3 py-2.5"
          >
            <PersonAvatar :name="p.name" size="md" />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate font-medium text-ink-gray-9">{{
                p.name
              }}</span>
              <span class="truncate text-xs text-ink-gray-6">
                {{ [p.department, p.leave_type].filter(Boolean).join(" · ") }}
              </span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5 text-xs">
              <span
                v-if="p.half_day"
                class="rounded-full bg-info-soft px-2 py-0.5 font-medium text-info"
                >{{ __("Half day") }}</span
              >
              <span class="text-ink-gray-6">{{
                __("Back {0}", dayText(p.back_on))
              }}</span>
            </span>
          </li>
        </ul>
      </div>

      <!-- who is present, who isn't, and who hasn't logged time: a name each -->
      <details
        v-for="group in groups"
        :key="group.key"
        :open="group.open"
        class="group rounded-lg border border-outline-gray-2"
      >
        <summary
          class="flex cursor-pointer list-none items-center gap-2 rounded-lg px-3 py-2.5 text-sm text-ink-gray-7 hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          <LucideChevronRight
            class="size-4 shrink-0 transition-transform group-open:rotate-90"
            aria-hidden="true"
          />
          {{ group.title }}
        </summary>
        <ul
          v-if="group.people.length"
          class="flex flex-wrap gap-1.5 px-3 pb-3"
          role="list"
        >
          <li
            v-for="p in group.people"
            :key="p.user"
            class="flex items-center gap-1.5 rounded-full bg-surface-gray-1 py-0.5 pl-0.5 pr-2.5 text-xs text-ink-gray-7"
          >
            <PersonAvatar :name="p.name" size="xs" />
            {{ p.name }}
            <span v-if="p.tag" class="text-ink-gray-5">· {{ p.tag }}</span>
          </li>
        </ul>
        <p v-if="group.note" class="px-3 pb-3 text-p-xs text-ink-gray-6">
          {{ group.note }}
        </p>
      </details>
    </div>
  </HrCard>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideSunMedium from "~icons/lucide/sun-medium";
import HrCard from "./HrCard.vue";
import { dayText, type Dashboard } from "./hrDashboard";

const props = defineProps<{
  status: Dashboard["today_status"];
  today: string;
  workingDay: boolean;
  /** opens the present and not present lists (the Present today figure's link) */
  openPresence?: boolean;
}>();

const RADIUS = 50;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

const todayLine = computed(() =>
  dayjs(props.today).format("dddd, D MMMM YYYY")
);

// the status colours, each named in the legend beside its count
const parts = computed(() => [
  {
    key: "logged",
    label: __("Logged time"),
    value: props.status.logged,
    color: "var(--success, #136b4a)",
  },
  {
    key: "not_logged",
    label: __("Not logged yet"),
    value: props.status.not_logged,
    color: "var(--cc-blue)",
  },
  {
    key: "half_day",
    label: __("Half day"),
    value: props.status.half_day,
    color: "var(--cc-cyan)",
  },
  {
    key: "on_leave",
    label: __("On leave"),
    value: props.status.on_leave,
    color: "var(--cc-amber)",
  },
]);

const total = computed(() => parts.value.reduce((sum, p) => sum + p.value, 0));

const arcs = computed(() => {
  let offset = 0;
  const gap = total.value > 1 ? 2 : 0;
  return parts.value
    .filter((p) => p.value)
    .map((p) => {
      const full = (p.value / (total.value || 1)) * CIRCUMFERENCE;
      const arc = {
        key: p.key,
        color: p.color,
        length: Math.max(full - gap, 1),
        offset,
      };
      offset += full;
      return arc;
    });
});

const ringLabel = computed(() =>
  [
    __("{0} present of {1}", String(props.status.present), String(total.value)),
    ...parts.value.map((p) => `${p.label}: ${p.value}`),
  ].join(", ")
);

const groups = computed(() => {
  if (!props.workingDay) return [];
  const t = props.status;
  // the ring counts every employee; only those with a hub account have timesheets
  const withoutAccount = t.not_logged - t.not_logged_people.length;
  return [
    {
      key: "present",
      // open when the Present today figure brought them here
      open: props.openPresence,
      title: __("Present today ({0})", String(t.present_people.length)),
      people: t.present_people.map((p) => ({
        ...p,
        tag: p.half_day ? __("half day") : "",
      })),
      note: t.present_people.length
        ? ""
        : __("No one has signed in to the hub yet today."),
    },
    {
      key: "not_present",
      open: props.openPresence,
      title: __("Not present today ({0})", String(t.not_present_people.length)),
      people: t.not_present_people.map((p) => ({
        ...p,
        tag: p.has_account ? "" : __("no hub account"),
      })),
      note: t.not_present_people.length
        ? __("Not signed in to the hub today, and not on leave.")
        : __("Everyone not on leave has signed in today."),
    },
    {
      key: "not_logged",
      open: false,
      title: __("No time logged yet today ({0})", String(t.not_logged)),
      people: t.not_logged_people.map((p) => ({ ...p, tag: "" })),
      note: !withoutAccount
        ? ""
        : withoutAccount === 1
        ? __("And 1 employee without a hub account, who can't log time here.")
        : __(
            "And {0} employees without a hub account, who can't log time here.",
            String(withoutAccount)
          ),
    },
  ].filter((g) => g.key !== "not_logged" || t.not_logged);
});
</script>
