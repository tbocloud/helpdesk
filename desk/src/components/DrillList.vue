<template>
  <!-- the rows behind a report's number, in a SlideOver -->
  <p
    v-if="partial"
    class="mb-3 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm text-ink-gray-6"
  >
    {{
      __(
        "This month has more than the page lists; the first ones are shown. The counts on the page include them all."
      )
    }}
  </p>
  <p v-if="!rows.length" class="py-14 text-center text-p-sm text-ink-gray-6">
    {{ empty || __("Nothing behind this number this month.") }}
  </p>
  <ul v-else class="flex flex-col">
    <li
      v-for="row in rows"
      :key="row.key"
      class="flex items-start justify-between gap-3 border-b border-outline-gray-1 py-2.5 last:border-0"
    >
      <span class="flex min-w-0 flex-col gap-0.5">
        <span class="text-sm font-medium text-ink-gray-9">{{ row.title }}</span>
        <span class="text-xs text-ink-gray-6">{{ row.meta }}</span>
      </span>
      <span
        v-if="row.value"
        class="shrink-0 text-sm font-medium tabular-nums"
        :class="INK[row.tone]"
        >{{ row.value }}</span
      >
    </li>
  </ul>
</template>

<script setup lang="ts">
import { INK } from "@/components/tone";
import type { DrillRow } from "./drill";
import { __ } from "@/translation";

defineProps<{ rows: DrillRow[]; partial?: boolean; empty?: string }>();
</script>
