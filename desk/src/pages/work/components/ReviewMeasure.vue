<template>
  <!-- one measure of a week: its figures, and a bar for how good they are -->
  <span class="flex min-w-0 flex-col gap-1">
    <span class="text-[13px] tabular-nums text-ink-gray-8">{{ text }}</span>
    <span
      class="h-1.5 w-full max-w-24 overflow-hidden rounded-full bg-surface-gray-2"
      aria-hidden="true"
    >
      <span
        v-if="value !== null"
        class="block h-full rounded-full"
        :class="FILL[partTone(value)]"
        :style="{ width: `${Math.max(value, 3)}%` }"
      />
    </span>
  </span>
</template>

<script setup lang="ts">
import { FILL } from "@/components/tone";
import { partTone } from "../performanceReviewMeta";

defineProps<{ text: string; value: number | null }>();
</script>
