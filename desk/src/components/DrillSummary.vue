<template>
  <!-- the top of a report's drill-down: the number, what it counts, last month -->
  <div class="flex flex-col gap-4">
    <div class="flex flex-col gap-2">
      <p class="flex flex-wrap items-baseline gap-x-2">
        <span
          class="font-mono text-4xl font-bold tabular-nums text-ink-gray-9"
          >{{ metric.value }}</span
        >
        <span v-if="metric.tag" class="text-base text-ink-gray-7">{{
          metric.tag
        }}</span>
      </p>
      <p v-if="metric.rule" class="text-p-base text-ink-gray-7">
        {{ metric.rule }}
      </p>
      <p v-if="metric.previous" class="text-sm text-ink-gray-6">
        {{ metric.previous }}
      </p>
    </div>

    <dl
      v-if="metric.facts?.length"
      class="grid grid-cols-2 gap-x-4 gap-y-3 rounded-xl bg-surface-gray-1 p-4 text-sm"
    >
      <div v-for="fact in metric.facts" :key="fact.label">
        <dt class="text-ink-gray-6">{{ fact.label }}</dt>
        <dd class="font-medium tabular-nums text-ink-gray-9">
          {{ fact.value }}
        </dd>
      </div>
    </dl>
  </div>
</template>

<script setup lang="ts">
import type { Metric } from "./drill";

defineProps<{ metric: Metric }>();
</script>
