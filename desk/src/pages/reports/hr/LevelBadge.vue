<template>
  <!-- a performance level in words on its tone, with the score -->
  <span
    v-if="level"
    class="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium"
    :class="TONE_CLASSES[LEVEL_TONES[level] ?? 'neutral']"
  >
    {{ LEVEL_LABELS[level] ?? level }}
    <span v-if="score != null" class="font-mono tabular-nums">{{ score }}</span>
  </span>
  <span v-else class="text-xs text-ink-gray-5">{{
    __("No work to rate")
  }}</span>
</template>

<script setup lang="ts">
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { LEVEL_LABELS, LEVEL_TONES } from "./hrReport";

defineProps<{ level: string | null; score: number | null }>();
</script>
