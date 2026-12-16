<template>
  <!-- how many people sit at each level, as one thin bar; the counts in words on hover
       and for screen readers -->
  <Tooltip :text="summary">
    <span
      class="flex h-2 w-full min-w-[6rem] overflow-hidden rounded-full bg-surface-gray-2"
      role="img"
      :aria-label="summary"
    >
      <span
        v-for="part in parts"
        :key="part.level"
        class="h-full"
        :class="FILL[part.tone]"
        :style="{ width: `${(part.count * 100) / total}%` }"
      />
    </span>
  </Tooltip>
</template>

<script setup lang="ts">
import { FILL } from "@/components/tone";
import { __ } from "@/translation";
import { Tooltip } from "frappe-ui";
import { computed } from "vue";
import {
  LEVEL_BAR_TONES,
  LEVEL_LABELS,
  LEVELS,
  type LevelCounts,
} from "./hrDashboard";

const props = defineProps<{ levels: LevelCounts }>();

const total = computed(
  () => Object.values(props.levels).reduce((sum, n) => sum + n, 0) || 1
);
const parts = computed(() =>
  [...LEVELS, "Not rated" as const]
    .map((level) => ({
      level,
      count: props.levels[level] ?? 0,
      tone: LEVEL_BAR_TONES[level],
    }))
    .filter((p) => p.count)
);
const summary = computed(() =>
  parts.value
    .map(
      (p) =>
        `${
          p.level === "Not rated"
            ? __("Not rated")
            : LEVEL_LABELS[p.level] ?? p.level
        }: ${p.count}`
    )
    .join(", ")
);
</script>
