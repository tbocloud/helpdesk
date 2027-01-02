<template>
  <!-- no delay: the icons carry no words, so the name shows the moment a pointer or the keyboard lands -->
  <Tooltip :text="label" placement="right" :hover-delay="0" :disabled="mobile">
    <button
      type="button"
      class="relative grid size-10 shrink-0 place-items-center rounded-xl transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      :class="[
        active
          ? sliding
            ? 'text-[color:var(--rail-dot)]'
            : 'bg-brand text-brand-on'
          : 'text-[color:var(--ink-rail)] hover:bg-[color:var(--rail-hover)] hover:text-[color:var(--ink-rail-hover)]',
        // a marker on the rail's edge: the area being viewed, or the one holding the open page
        !(sliding && active) &&
          (active || current) &&
          'before:absolute before:inset-y-2 before:-start-2 before:w-[3px] before:rounded-e-full before:bg-[color:var(--ink-rail-hover)]',
      ]"
      :aria-label="label"
      v-bind="$attrs"
    >
      <slot />
      <span
        v-if="count"
        class="absolute -end-0.5 top-0 min-w-[18px] rounded-full bg-danger px-1 text-center text-[11px] font-semibold leading-[18px] tabular-nums text-ink-base"
        aria-hidden="true"
        >{{ count > 99 ? "99+" : count }}</span
      >
      <span
        v-else-if="dot"
        class="absolute end-2.5 top-2 size-[9px] rounded-full bg-[color:var(--rail-dot)] ring-2 ring-[color:var(--surface-rail)]"
        aria-hidden="true"
      />
    </button>
  </Tooltip>
</template>

<script setup lang="ts">
import { Tooltip } from "frappe-ui";

defineOptions({ inheritAttrs: false });

defineProps<{
  label: string;
  active?: boolean;
  /** holds the page being viewed while another area is selected */
  current?: boolean;
  /** an unread marker; the count itself lives in the label */
  dot?: boolean;
  /** how many things wait, in place of the marker; the label says it too */
  count?: number;
  mobile?: boolean;
  /** the list draws the active mark itself (useSlidingPill) */
  sliding?: boolean;
}>();
</script>
