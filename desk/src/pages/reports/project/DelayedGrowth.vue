<template>
  <section
    class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-label="title"
  >
    <h3 class="text-sm font-semibold text-ink-gray-9">{{ title }}</h3>
    <p
      v-if="!points.length"
      class="py-10 text-center text-p-sm text-ink-gray-6"
    >
      {{ __("No project is delayed.") }}
    </p>
    <svg v-else :viewBox="`0 0 ${W} ${H}`" class="w-full" role="img">
      <title>{{ title }}</title>
      <g v-for="level in levels" :key="level.value">
        <line
          :x1="LEFT"
          :x2="W - RIGHT"
          :y1="level.y"
          :y2="level.y"
          stroke="var(--outline-gray-2)"
        />
        <text
          :x="LEFT - 8"
          :y="level.y + 4"
          text-anchor="end"
          class="fill-current text-[11px] text-ink-gray-6"
        >
          {{ level.value }}
        </text>
      </g>
      <polyline
        :points="places.map((p) => `${p.x},${p.y}`).join(' ')"
        fill="none"
        stroke="var(--cc-red)"
        stroke-width="2.5"
        stroke-linejoin="round"
      />
      <circle
        v-for="p in places.filter((p) => p.count)"
        :key="p.date + p.count"
        :cx="p.x"
        :cy="p.y"
        r="4"
        fill="var(--cc-red)"
        stroke="var(--surface-base)"
        stroke-width="1.5"
      >
        <title>
          {{ __("{0}: {1} delayed", dateText(p.date), String(p.count)) }}
        </title>
      </circle>
      <text
        v-for="month in months"
        :key="month.label"
        :x="month.x"
        :y="H - 6"
        text-anchor="middle"
        class="fill-current text-[11px] text-ink-gray-6"
      >
        {{ month.label }}
      </text>
    </svg>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed } from "vue";
import { dateText } from "./projectReport";

const props = defineProps<{
  points: { date: string; count: number }[];
  count: number;
}>();

const [W, H, LEFT, RIGHT, TOP, BOTTOM] = [560, 190, 34, 24, 12, 30];

const title = computed(() =>
  __("Delayed projects: how the number grew to {0}", String(props.count))
);
const first = computed(() => dayjs(props.points[0]?.date));
const span = computed(() =>
  Math.max(1, dayjs(props.points.at(-1)?.date).diff(first.value, "day"))
);
// a round, even number, so its half is one too
const top = computed(() => {
  const size = 10 ** (String(props.count).length - 1);
  return [2, 4, 6, 8, 10].map((n) => n * size).find((n) => n >= props.count)!;
});
const x = (date: string) =>
  LEFT +
  (dayjs(date).diff(first.value, "day") / span.value) * (W - LEFT - RIGHT);
const y = (count: number) =>
  H - BOTTOM - (count / top.value) * (H - BOTTOM - TOP);

const places = computed(() =>
  props.points.map((p) => ({ ...p, x: x(p.date), y: y(p.count) }))
);
const levels = computed(() =>
  [0, top.value / 2, top.value].map((value) => ({ value, y: y(value) }))
);
const months = computed(() => {
  const last = dayjs(props.points.at(-1)?.date);
  const every = Math.ceil((last.diff(first.value, "month") + 1) / 6);
  const out: { label: string; x: number }[] = [];
  for (let m = first.value; m.isBefore(last); m = m.add(every, "month")) {
    const at = x(m.format("YYYY-MM-DD"));
    if (at < W - RIGHT - 50) out.push({ label: m.format("D MMM"), x: at });
  }
  return [...out, { label: __("Today"), x: W - RIGHT }];
});
</script>
