<template>
  <div class="flex flex-col gap-2">
    <!-- the legend: always there for two or more groups, so a bar is never told by colour alone -->
    <ul
      v-if="series.length > 1"
      class="flex flex-wrap gap-x-4 gap-y-1"
      :aria-label="__('Legend')"
    >
      <li
        v-for="bar in series"
        :key="bar.name"
        class="inline-flex items-center gap-1.5 text-xs text-ink-gray-7"
      >
        <span
          class="size-2.5 rounded-sm"
          :style="{ background: cssColor(bar.color) }"
          aria-hidden="true"
        />
        {{ bar.name }}
      </li>
    </ul>
    <div :class="height" role="img" :aria-label="summary">
      <ECharts :options="options" class="h-full w-full" />
    </div>
  </div>
</template>

<script setup lang="ts">
import {
  baseOptions,
  categoryAxis,
  tooltipRow,
  useChartColors,
  valueAxis,
} from "@/pages/performance/chartTheme";
import { cssColor, drawColor } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { ECharts } from "frappe-ui";
import { computed } from "vue";

/** One group of bars; `color` is a theme variable such as "--cc-pink", or a colour. */
export interface BarSeries {
  name: string;
  values: number[];
  color: string;
}

const props = withDefaults(
  defineProps<{
    categories: string[];
    series: BarSeries[];
    /** what the chart shows, for screen readers */
    label: string;
    /** bars run left to right, the categories down the side */
    horizontal?: boolean;
    /** what follows each value, such as "%" */
    unit?: string;
    height?: string;
  }>(),
  { height: "h-56", unit: "" }
);
const colors = useChartColors();

const summary = computed(
  () =>
    `${props.label}: ` +
    props.categories
      .map(
        (category, i) =>
          `${category} ` +
          props.series
            .map((bar) => `${bar.name} ${bar.values[i]}${props.unit}`)
            .join(", ")
      )
      .join("; ")
);

const options = computed(() => {
  const c = colors.value;
  const categories = categoryAxis(c, {
    data: props.categories,
    // the first category on top, as a list reads
    inverse: props.horizontal,
  });
  const values = valueAxis(c, {
    axisLabel: {
      color: c.textSecondary,
      fontSize: 11,
      formatter: `{value}${props.unit}`,
    },
  });
  return {
    ...baseOptions(c),
    grid: { left: 8, right: 16, top: 8, bottom: 4, containLabel: true },
    tooltip: {
      ...baseOptions(c).tooltip,
      trigger: "axis",
      axisPointer: { type: "shadow", shadowStyle: { color: c.grid } },
      formatter: (items: { dataIndex: number }[]) => {
        const i = items[0].dataIndex;
        return `<div style="font-weight:600;margin-bottom:4px">${
          props.categories[i]
        }</div>${props.series
          .map((bar) =>
            tooltipRow(
              drawColor(bar.color),
              bar.name,
              `${bar.values[i]}${props.unit}`
            )
          )
          .join("")}`;
      },
    },
    xAxis: props.horizontal ? values : categories,
    yAxis: props.horizontal ? categories : values,
    series: props.series.map((bar) => ({
      type: "bar",
      name: bar.name,
      data: bar.values,
      barMaxWidth: 18,
      barGap: "20%",
      itemStyle: {
        color: drawColor(bar.color),
        borderRadius: props.horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0],
      },
    })),
  };
});
</script>
