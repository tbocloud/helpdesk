<template>
  <!-- a table cell: a bar, a status badge, or words with a department's dot -->
  <span
    v-if="cell.bar !== null && !cell.text"
    class="block h-2 rounded-sm bg-[#0e7490]"
    :style="{ width: `${Math.max(cell.bar, 1.5)}%` }"
    aria-hidden="true"
  />
  <span
    v-else-if="cell.badge"
    class="inline-block whitespace-nowrap rounded-full px-2 text-[11px] font-semibold leading-5"
    :class="BADGES[cell.badge]"
  >
    {{ cell.text }}
  </span>
  <span
    v-else
    class="block truncate"
    :class="[
      cell.bold ? 'font-semibold' : '',
      cell.tone === 'good'
        ? 'text-success'
        : cell.tone === 'bad'
        ? 'text-danger'
        : cell.muted
        ? 'text-ink-gray-5'
        : 'text-ink-gray-8',
    ]"
    :title="cell.text"
  >
    <span
      v-if="cell.dot"
      class="mr-1.5 inline-block size-2.5 rounded-sm align-[-1px]"
      :style="{ background: cell.dot }"
      aria-hidden="true"
    />{{ cell.text }}
  </span>
</template>

<script setup lang="ts">
import type { Cell, Tone } from "./financeReport";

defineProps<{ cell: Cell }>();

const BADGES: Record<Tone, string> = {
  good: "bg-success-soft text-success",
  info: "bg-info-soft text-info",
  warn: "bg-warning-soft text-warning",
  bad: "bg-danger-soft text-danger",
};
</script>
