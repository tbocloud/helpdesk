<template>
  <div
    class="flex flex-col gap-4 px-4 py-3 *:shrink-0 lg:min-h-0 lg:overflow-y-auto"
  >
    <p v-if="!user" class="text-p-sm text-ink-gray-7">
      {{ __("Pick one person to see the leads they were given before.") }}
    </p>
    <template v-else>
      <div class="grid grid-cols-2 gap-3">
        <FormControl
          v-model="period"
          type="select"
          class="col-span-2"
          :label="__('Period')"
          :options="PERIODS"
        />
        <template v-if="period === 'custom'">
          <FormControl
            v-model="custom.from"
            type="date"
            :label="__('From')"
            :max="today"
          />
          <FormControl
            v-model="custom.to"
            type="date"
            :label="__('To')"
            :max="today"
          />
        </template>
      </div>

      <p
        v-if="datesProblem"
        class="text-p-sm text-ink-gray-7"
        aria-live="polite"
      >
        {{ datesProblem }}
      </p>

      <div
        v-else-if="history.error"
        class="flex flex-col items-start gap-2"
        role="alert"
      >
        <p class="text-p-sm text-ink-gray-8">
          {{ errorText(history.error, __("Couldn't load their past calls.")) }}
        </p>
        <Button :label="__('Try again')" @click="load" />
      </div>

      <div
        v-else-if="!history.data"
        class="flex flex-col gap-3"
        aria-busy="true"
        :aria-label="__('Loading')"
      >
        <div class="h-16 animate-pulse rounded-xl bg-surface-gray-3" />
        <div class="h-40 animate-pulse rounded-xl bg-surface-gray-3" />
      </div>

      <p v-else-if="!history.data.available" class="text-p-sm text-ink-gray-7">
        {{
          __(
            "Past calls need the latest TBO Smart on the ERP site. Ask an admin to update it."
          )
        }}
      </p>

      <p
        v-else-if="!history.data.days.length"
        class="py-6 text-center text-p-sm text-ink-gray-6"
      >
        {{
          __(
            "{0} was given no leads to call on these days.",
            people[0].full_name
          )
        }}
      </p>

      <template v-else>
        <dl
          class="grid grid-cols-3 divide-x divide-outline-gray-2 rounded-lg border border-outline-gray-2"
        >
          <div
            v-for="total in totals"
            :key="total.label"
            class="flex flex-col-reverse gap-0.5 px-3 py-2"
          >
            <dt class="text-xs text-ink-gray-6">{{ total.label }}</dt>
            <dd class="text-lg font-bold text-ink-gray-9 tabular-nums">
              {{ total.value.toLocaleString() }}
            </dd>
          </div>
        </dl>

        <ul
          role="list"
          class="divide-y divide-outline-gray-2 overflow-hidden rounded-lg border border-outline-gray-2"
        >
          <li v-for="day in history.data.days" :key="day.date">
            <button
              type="button"
              class="flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
              :aria-expanded="openDay === day.date"
              @click="toggleDay(day.date)"
            >
              <span class="flex min-w-0 flex-1 flex-col gap-0.5">
                <span class="text-sm font-semibold text-ink-gray-9">
                  {{ dayjs(day.date).format("ddd, D MMM YYYY") }}
                </span>
                <span class="text-xs text-ink-gray-6 tabular-nums">
                  {{
                    __(
                      "{0} of {1} called · {2} contacted",
                      String(day.called),
                      String(day.size),
                      String(day.connected)
                    )
                  }}
                </span>
              </span>
              <LucideChevronDown
                class="size-4 shrink-0 text-ink-gray-5"
                :class="openDay === day.date && 'rotate-180'"
                aria-hidden="true"
              />
            </button>
            <div
              v-if="openDay === day.date"
              class="border-t border-outline-gray-1"
            >
              <div
                v-if="dayCalls.error"
                class="flex flex-col items-start gap-2 px-4 py-3"
                role="alert"
              >
                <p class="text-p-sm text-ink-gray-8">
                  {{
                    errorText(dayCalls.error, __("Couldn't load these calls."))
                  }}
                </p>
                <Button :label="__('Try again')" @click="loadDay(day.date)" />
              </div>
              <div
                v-else-if="!dayCalls.data"
                class="m-3 h-20 animate-pulse rounded bg-surface-gray-2"
                aria-busy="true"
                :aria-label="__('Loading')"
              />
              <CalledList
                v-else
                :calls="dayCalls.data.calls ?? []"
                :day="day.date"
              />
            </div>
          </li>
        </ul>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, dayjs, FormControl } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import LucideChevronDown from "~icons/lucide/chevron-down";
import { useCallHistory } from "./callBatches";
import CalledList from "./CalledList.vue";
import type { PlanMember } from "./callPlans";

const props = defineProps<{ department: string; people: PlanMember[] }>();

// the ERP site refuses a longer period
const MAX_DAYS = 92;
const PERIODS = [
  { label: __("Yesterday"), value: "1" },
  { label: __("Last 7 days"), value: "7" },
  { label: __("Last 30 days"), value: "30" },
  { label: __("Custom dates"), value: "custom" },
];

const isoDay = (daysAgo: number) =>
  dayjs().subtract(daysAgo, "day").format("YYYY-MM-DD");
const today = isoDay(0);

const user = computed(() =>
  props.people.length === 1 ? props.people[0].user : ""
);
const period = ref("7");
const custom = reactive({ from: isoDay(7), to: isoDay(1) });

// the days before today; only custom dates can take today in
const range = computed(() =>
  period.value === "custom"
    ? { from: custom.from, to: custom.to }
    : { from: isoDay(Number(period.value)), to: isoDay(1) }
);
const datesProblem = computed(() => {
  const { from, to } = range.value;
  if (!from || !to) return __("Pick both dates.");
  if (to < from) return __("The end date is before the start date.");
  if (dayjs(to).diff(dayjs(from), "day") >= MAX_DAYS)
    return __("Pick at most {0} days.", String(MAX_DAYS));
  return "";
});

const history = useCallHistory();
const dayCalls = useCallHistory();
const openDay = ref("");

function load() {
  openDay.value = "";
  // an earlier person's or period's answer must not land over this one
  history.abort();
  history.reset();
  if (!user.value || datesProblem.value) return;
  history.submit({
    user: user.value,
    department: props.department,
    from_date: range.value.from,
    to_date: range.value.to,
  });
}
// by value: the page hands over new people objects every time it reads the plans again
watch(() => [user.value, range.value.from, range.value.to].join("|"), load, {
  immediate: true,
});

function loadDay(date: string) {
  dayCalls.abort();
  dayCalls.reset();
  dayCalls.submit({
    user: user.value,
    department: props.department,
    from_date: date,
    to_date: date,
    with_calls: 1,
  });
}
function toggleDay(date: string) {
  openDay.value = openDay.value === date ? "" : date;
  if (openDay.value) loadDay(date);
}

const totals = computed(() => {
  const counts = history.data?.totals;
  return [
    { label: __("Leads given"), value: counts?.size ?? 0 },
    { label: __("Called"), value: counts?.called ?? 0 },
    { label: __("Contacted"), value: counts?.connected ?? 0 },
  ];
});
</script>
