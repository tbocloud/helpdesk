<template>
  <section
    :aria-label="__('Your hours today')"
    class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3"
    :style="{ '--accent': accent }"
  >
    <div
      v-if="day.error && !data"
      class="flex min-h-10 flex-wrap items-center justify-between gap-2 text-p-sm text-ink-gray-6"
      role="alert"
    >
      {{ errorText(day.error, __("Couldn't load your hours today.")) }}
      <Button size="sm" :label="__('Retry')" @click="day.reload()" />
    </div>

    <div
      v-else-if="!data"
      class="flex min-h-10 items-center gap-6"
      :aria-label="__('Loading')"
    >
      <div class="h-5 w-32 animate-pulse rounded bg-surface-gray-3" />
      <div class="h-3 flex-1 animate-pulse rounded-full bg-surface-gray-3" />
    </div>

    <p
      v-else-if="!data.working"
      class="flex min-h-10 items-center gap-2.5 text-p-sm text-ink-gray-6"
    >
      <LucideMoon class="size-4 shrink-0" aria-hidden="true" />
      <span>
        <span class="font-semibold text-ink-gray-9">{{ __("Day off") }}</span>
        {{
          data.day_off
            ? __("Today is {0}, so no hours are expected.", data.day_off)
            : __("No hours are expected today.")
        }}
      </span>
    </p>

    <div v-else class="flex flex-wrap items-center gap-x-6 gap-y-2.5">
      <div class="w-52 shrink-0">
        <p class="text-xs text-ink-gray-6">{{ __("Logged today") }}</p>
        <p class="whitespace-nowrap font-mono tabular-nums text-ink-gray-9">
          <span class="text-xl font-semibold">{{ duration(data.logged) }}</span>
          <span class="text-sm text-ink-gray-6">
            / {{ duration(data.target) }}</span
          >
        </p>
      </div>

      <div class="flex min-w-0 flex-[1_1_300px] gap-1.5">
        <div class="min-w-0" :style="{ flex: `${data.target} 1 0` }">
          <div class="relative">
            <div
              role="progressbar"
              aria-valuemin="0"
              aria-valuemax="100"
              :aria-valuenow="Math.round(share(data.logged))"
              :aria-valuetext="
                __(
                  '{0} of {1} logged',
                  duration(data.logged),
                  duration(data.target)
                )
              "
              :aria-label="__('Hours logged today')"
              class="flex h-3 overflow-hidden rounded-full bg-surface-gray-4"
            >
              <div
                class="shrink-0"
                :class="done ? 'bg-success' : 'bg-brand'"
                :style="{ width: `${share(data.logged)}%` }"
              />
              <div
                class="bg-brand opacity-40"
                :style="{ width: `${share(data.on_timers)}%` }"
              />
            </div>
            <!-- the hours that keep pace with the day by now -->
            <div
              v-if="data.pace > 0 && !data.ended && !done"
              class="absolute -inset-y-1 w-0.5 -translate-x-1/2 rounded-full bg-surface-gray-10"
              :style="{ left: `${share(data.pace)}%` }"
              :title="__('{0} keeps pace by now', duration(data.pace))"
              aria-hidden="true"
            />
          </div>
          <div
            class="mt-1.5 flex justify-between text-xs tabular-nums text-ink-gray-6"
          >
            <span>{{ clock(data.starts_at) }}</span>
            <span>{{ clock(data.ends_at) }}</span>
          </div>
        </div>
        <!-- hours past the full day, as their own piece on the same scale -->
        <div
          v-if="extra > 0"
          class="min-w-fit"
          :style="{ flex: `${extra} 1 0` }"
        >
          <div class="h-3 rounded-full bg-info" aria-hidden="true" />
          <p class="mt-1.5 whitespace-nowrap text-xs tabular-nums text-info">
            +{{ duration(extra) }}
          </p>
        </div>
      </div>

      <div class="w-48 shrink-0">
        <p
          class="flex items-center gap-1.5 text-sm font-semibold"
          :class="status.class"
        >
          <component
            :is="status.icon"
            class="size-4 shrink-0"
            aria-hidden="true"
          />
          {{ status.label }}
        </p>
        <p
          class="mt-0.5 flex items-center gap-1.5 text-xs tabular-nums text-ink-gray-6"
        >
          <span
            v-if="data.on_timers > 0"
            class="mx-[3px] size-2.5 shrink-0 rounded-sm bg-brand opacity-40"
            aria-hidden="true"
          />
          {{ detail }}
        </p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useIntervalFn } from "@vueuse/core";
import { Button, createResource, dayjs } from "frappe-ui";
import { computed } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideClock from "~icons/lucide/clock";
import LucideMoon from "~icons/lucide/moon";
import { formatEstimate } from "../taskMeta";

/** helpdesk.tasky.time_sessions.day_progress; hours are decimal, lunch left out */
type Day =
  | { working: false; day_off: string }
  | {
      working: true;
      starts_at: string;
      ends_at: string;
      /** set during lunch */
      break_until: string | null;
      ended: boolean;
      target: number;
      logged: number;
      on_timers: number;
      /** hours that keep up with the target by now */
      pace: number;
    };

const REFRESH_MS = 60_000;
// time neither logged nor on a timer is pointed out from half an hour
const GAP_HOURS = 0.5;
// hours are kept to two decimals
const TOLERANCE = 0.01;

const day = createResource({
  url: "helpdesk.tasky.api.get_my_day",
  auto: true,
  onError() {},
});
const data = computed<Day | undefined>(() => day.data);

function reload() {
  if (!day.loading) day.reload();
}
useIntervalFn(reload, REFRESH_MS);
defineExpose({ reload });

const done = computed(
  () =>
    !!data.value?.working && data.value.logged >= data.value.target - TOLERANCE
);

// hours past the target: a day holds more than the pace asks for, and Log time has no
// daily limit
const extra = computed(() => {
  if (!data.value?.working) return 0;
  const over = data.value.logged - data.value.target;
  return over > TOLERANCE ? over : 0;
});

const accent = computed(() => {
  if (!data.value?.working) return "var(--outline-gray-3)";
  return done.value ? "var(--success)" : "var(--brand)";
});

const status = computed(() => {
  const calm = { icon: LucideClock, class: "text-ink-gray-9" };
  const warn = { icon: LucideCircleAlert, class: "text-warning" };
  if (!data.value?.working) return { ...calm, label: "" };
  if (done.value)
    return {
      icon: LucideCircleCheck,
      class: "text-success",
      label: __("Full day logged"),
    };
  const { pace, logged, on_timers, ended, break_until } = data.value;
  const gap = pace - logged - on_timers;
  if (gap >= GAP_HOURS)
    return {
      ...warn,
      label: ended
        ? __("{0} missing today", duration(gap))
        : __("{0} behind pace", duration(gap)),
    };
  if (break_until)
    return { ...calm, label: __("Lunch until {0}", clock(break_until)) };
  return { ...calm, label: ended ? __("Almost there") : __("On track") };
});

const detail = computed(() => {
  if (!data.value?.working) return "";
  const { target, logged, on_timers } = data.value;
  if (on_timers > 0) return __("{0} on timers", duration(on_timers));
  if (extra.value) return __("{0} extra today", duration(extra.value));
  if (done.value) return __("Nothing left to log");
  return __("{0} left to log", duration(target - logged));
});

function share(hours: number) {
  if (!data.value?.working) return 0;
  return Math.min(Math.max(hours / data.value.target, 0), 1) * 100;
}

function duration(hours: number) {
  // under half a minute rounds to nothing, which formatEstimate shows as "—"
  return hours * 60 < 0.5 ? __("0 min") : formatEstimate(hours);
}

/** "10 am", "5:30 pm" */
function clock(moment: string) {
  const at = dayjs(moment);
  return at.format(at.minute() ? "h:mm a" : "h a");
}
</script>
