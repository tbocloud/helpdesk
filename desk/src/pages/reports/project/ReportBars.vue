<template>
  <section
    class="flex min-w-0 flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :aria-label="title"
  >
    <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
      <h3 class="text-sm font-semibold text-ink-gray-9">{{ title }}</h3>
      <p
        v-if="legend?.length"
        class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-gray-6"
      >
        <span
          v-for="key in legend"
          :key="key.label"
          class="flex items-center gap-1.5"
        >
          <span
            class="size-2.5 rounded-sm"
            :style="{ background: key.color }"
            aria-hidden="true"
          />
          {{ key.label }}
        </span>
      </p>
    </div>
    <p v-if="!rows.length" class="py-6 text-center text-p-sm text-ink-gray-6">
      {{ empty }}
    </p>
    <ul v-else class="flex flex-col gap-2">
      <li
        v-for="row in rows"
        :key="row.key"
        class="grid items-center gap-3 text-xs"
        :style="{ gridTemplateColumns: columns }"
      >
        <component
          :is="opens ? NativeButton : 'span'"
          :type="opens ? 'button' : undefined"
          class="min-w-0 truncate rounded text-right text-ink-gray-7"
          :class="
            opens
              ? 'hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight'
              : ''
          "
          :title="row.name"
          @click="opens && emit('open', row.key)"
        >
          {{ row.name }}
        </component>
        <span
          class="relative flex h-2.5 gap-px rounded bg-surface-gray-2"
          aria-hidden="true"
        >
          <span
            v-for="(part, i) in row.parts.filter((p) => p.value > 0)"
            :key="i"
            class="block h-full min-w-[2px] rounded"
            :style="{ width: share(part.value), background: part.color }"
          />
          <span
            v-if="row.mark"
            class="absolute -inset-y-1 w-0.5 bg-surface-gray-10"
            :style="{ left: share(row.mark) }"
          />
        </span>
        <span
          class="whitespace-nowrap text-right font-mono font-medium tabular-nums text-ink-gray-9"
          >{{ row.text }}</span
        >
      </li>
    </ul>
    <p v-if="note" class="text-xs text-ink-gray-6">{{ note }}</p>
  </section>
</template>

<script lang="ts">
export interface BarRow {
  key: string;
  name: string;
  parts: { value: number; color: string }[];
  text: string;
  /** a tick on the bar, e.g. the estimate */
  mark?: number | null;
}

/** The report's chart colours, the same in the PDF. */
export const COLORS = {
  blue: "var(--cc-blue)",
  red: "var(--cc-red)",
  amber: "var(--cc-amber)",
  green: "var(--cc-green)",
  violet: "var(--cc-violet)",
  teal: "var(--cc-cyan)",
  gray: "var(--ink-gray-5)",
};
</script>

<script setup lang="ts">
import NativeButton from "@/components/NativeButton";
import { computed } from "vue";

const props = defineProps<{
  title: string;
  rows: BarRow[];
  legend?: { label: string; color: string }[];
  /** the value of a full bar; the longest row's by default */
  top?: number;
  /** names are buttons; emits open with the row's key */
  opens?: boolean;
  empty?: string;
  note?: string;
}>();
const emit = defineEmits<{ open: [key: string] }>();

const top = computed(
  () =>
    props.top ||
    Math.max(
      1,
      ...props.rows.map((r) =>
        Math.max(
          r.parts.reduce((sum, p) => sum + p.value, 0),
          r.mark ?? 0
        )
      )
    )
);
// the figures' column fits the longest one, so every bar starts and ends in line
const columns = computed(() => {
  const longest = Math.max(4, ...props.rows.map((r) => r.text.length));
  return `minmax(0, 2fr) minmax(0, 3fr) ${longest + 1}ch`;
});
const share = (value: number) => `${Math.min((value / top.value) * 100, 100)}%`;
</script>
