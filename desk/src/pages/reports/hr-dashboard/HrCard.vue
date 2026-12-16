<template>
  <!-- one dashboard card: its colour at the top edge (theme.css), an icon on a soft
       square, the heading and a line under it, actions at the right -->
  <section
    class="flex min-w-0 flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
    :style="{ '--accent': `var(--cc-${accent})` }"
    :aria-labelledby="headingId"
  >
    <header class="flex flex-wrap items-start gap-3 px-4 pb-3 pt-4">
      <span
        class="grid size-9 shrink-0 place-items-center rounded-lg"
        :style="{
          background: `color-mix(in srgb, var(--cc-${accent}) 12%, transparent)`,
          color: `var(--cc-${accent})`,
        }"
        aria-hidden="true"
      >
        <component :is="icon" class="size-[18px]" />
      </span>
      <div class="min-w-0 flex-1">
        <h2 :id="headingId" class="text-base font-semibold text-ink-gray-9">
          {{ title }}
        </h2>
        <p v-if="subtitle" class="mt-0.5 text-p-sm text-ink-gray-6">
          {{ subtitle }}
        </p>
      </div>
      <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2">
        <slot name="actions" />
      </div>
    </header>
    <div class="flex min-h-0 flex-1 flex-col" :class="flush ? '' : 'px-4 pb-4'">
      <slot />
    </div>
  </section>
</template>

<script setup lang="ts">
import { useId, type Component } from "vue";

defineProps<{
  title: string;
  subtitle?: string;
  icon: Component;
  /** the --cc-* colour that marks this section */
  accent:
    | "blue"
    | "violet"
    | "cyan"
    | "green"
    | "amber"
    | "orange"
    | "pink"
    | "red";
  /** no padding below the header: the content runs to the card's edges (a table) */
  flush?: boolean;
}>();

const headingId = `hr-card-${useId()}`;
</script>
