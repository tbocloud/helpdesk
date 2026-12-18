<template>
  <!-- a step's chart: bars, a column a month, or one bar in parts with its legend; each
       value in words beside it or in the chart's accessible name -->
  <div
    class="flex flex-col gap-3 rounded-lg border border-outline-gray-1 p-3"
    :class="tall ? 'min-h-48' : 'min-h-32'"
  >
    <div class="flex items-baseline justify-between gap-2">
      <h3 class="text-sm font-semibold text-ink-gray-8">{{ chart.title }}</h3>
      <span
        v-if="chart.caption"
        class="shrink-0 text-xs tabular-nums text-ink-gray-6"
      >
        {{ chart.caption }}
      </span>
    </div>

    <p
      v-if="!total"
      class="grid flex-1 place-items-center rounded-md border border-dashed border-outline-gray-2 px-3 py-4 text-center text-xs text-ink-gray-6"
    >
      {{ chart.empty }}
    </p>

    <ul
      v-else-if="chart.kind === 'bars'"
      class="flex flex-col gap-2"
      :aria-label="label"
    >
      <li
        v-for="item in chart.items"
        :key="item.label"
        class="grid grid-cols-[minmax(0,7rem)_1fr_2.5rem] items-center gap-2 text-xs"
      >
        <span class="truncate text-ink-gray-7" :title="item.label">{{
          item.label
        }}</span>
        <span class="h-2 overflow-hidden rounded-full bg-surface-gray-2">
          <span
            class="cc-fill block h-full rounded-full"
            :style="{ width: `${barWidth(item.value, largest)}%` }"
          />
        </span>
        <span class="text-right font-mono tabular-nums text-ink-gray-8">{{
          item.text ?? item.value
        }}</span>
      </li>
    </ul>

    <div
      v-else-if="chart.kind === 'months'"
      class="flex flex-1 items-end gap-1"
      role="img"
      :aria-label="label"
    >
      <div
        v-for="item in chart.items"
        :key="item.label"
        class="flex min-w-0 flex-1 flex-col items-center gap-1"
        :title="`${item.label}: ${item.text ?? item.value}`"
      >
        <span
          v-if="!item.text && item.value"
          class="font-mono text-2xs tabular-nums text-ink-gray-7"
          >{{ item.value }}</span
        >
        <span
          class="cc-fill w-full max-w-6 rounded-t"
          :class="item.value ? '' : 'opacity-20'"
          :style="{
            height: `${Math.max(
              2,
              (item.value / largest) * (tall ? 96 : 56)
            )}px`,
          }"
        />
        <span class="text-2xs text-ink-gray-6">{{ item.label }}</span>
      </div>
    </div>

    <div v-else class="flex flex-col gap-2.5">
      <div
        class="flex h-2.5 overflow-hidden rounded-full bg-surface-gray-2"
        role="img"
        :aria-label="label"
      >
        <span
          v-for="item in chart.items"
          :key="item.label"
          class="h-full"
          :class="FILL[item.tone ?? 'neutral']"
          :style="{ width: `${(item.value / total) * 100}%` }"
        />
      </div>
      <ul class="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-gray-7">
        <li
          v-for="item in chart.items"
          :key="item.label"
          class="flex items-center gap-1.5"
        >
          <span
            class="size-2 rounded-full"
            :class="FILL[item.tone ?? 'neutral']"
            aria-hidden="true"
          />
          {{ item.label }}
          <span class="font-mono font-semibold tabular-nums text-ink-gray-9">{{
            item.value
          }}</span>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup lang="ts">
import { FILL } from "@/components/tone";
import { computed } from "vue";
import { barWidth } from "./hrDashboard";
import type { Chart } from "./hrSteps";

const props = defineProps<{
  chart: Chart;
  /** the step page's larger chart */
  tall?: boolean;
}>();

const total = computed(() =>
  props.chart.items.reduce((sum, item) => sum + item.value, 0)
);
const largest = computed(() =>
  Math.max(1, ...props.chart.items.map((item) => item.value))
);
const label = computed(
  () =>
    `${props.chart.title}: ` +
    props.chart.items
      .map((item) => `${item.label} ${item.text ?? item.value}`)
      .join(", ")
);
</script>
