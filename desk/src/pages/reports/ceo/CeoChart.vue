<template>
  <ReportBars
    v-if="chart.kind === 'bars'"
    :title="chart.title"
    :rows="bars"
    :empty="chart.empty"
    :note="chart.note || undefined"
    :style="{ '--accent': color }"
  />
  <section
    v-else
    class="flex min-w-0 flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :style="{ '--accent': color }"
    :aria-label="chart.title"
  >
    <h3 class="text-sm font-semibold text-ink-gray-9">{{ chart.title }}</h3>
    <p
      v-if="!chart.rows.length"
      class="py-6 text-center text-p-sm text-ink-gray-6"
    >
      {{ chart.empty }}
    </p>
    <div v-else class="flex flex-wrap items-center gap-x-6 gap-y-3">
      <DonutChart
        :parts="slices"
        :value="total"
        :label="chart.title"
        :caption="__('in all')"
      />
      <ul class="flex min-w-[9rem] flex-1 flex-col gap-2 text-sm">
        <li
          v-for="row in chart.rows"
          :key="row.label"
          class="flex items-center gap-2 text-ink-gray-7"
        >
          <span
            class="size-2.5 shrink-0 rounded-sm"
            :style="{ background: `var(${TOKENS[row.tone]})` }"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1 truncate">{{ row.label }}</span>
          <span class="font-mono font-medium tabular-nums text-ink-gray-9">{{
            row.text
          }}</span>
        </li>
      </ul>
    </div>
    <p v-if="chart.note" class="text-xs text-ink-gray-6">{{ chart.note }}</p>
  </section>
</template>

<script setup lang="ts">
import type { Tone } from "@/components/tone";
import DonutChart from "@/pages/sales-dashboard/DonutChart.vue";
import { __ } from "@/translation";
import { computed } from "vue";
import ReportBars from "../project/ReportBars.vue";
import type { CeoChartData } from "./ceoReport";

const props = defineProps<{
  chart: CeoChartData;
  /** the department's colour: the card's edge, and the bars that mean nothing else */
  color: string;
}>();

const TOKENS: Record<Tone, string> = {
  info: "--cc-blue",
  success: "--cc-green",
  warning: "--cc-amber",
  danger: "--cc-red",
  neutral: "--ink-gray-5",
};

const bars = computed(() =>
  props.chart.rows.map((row) => ({
    key: row.label,
    name: row.label,
    text: row.text,
    parts: [
      {
        value: row.value,
        color: row.tone === "info" ? props.color : `var(${TOKENS[row.tone]})`,
      },
    ],
  }))
);
const slices = computed(() =>
  props.chart.rows.map((row) => ({
    label: row.label,
    value: row.value,
    color: TOKENS[row.tone],
  }))
);
const total = computed(() =>
  props.chart.rows.reduce((sum, row) => sum + row.value, 0)
);
</script>
