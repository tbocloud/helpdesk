<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ title }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{ note }}
      </p>
    </div>
    <ul class="grid grid-cols-1 gap-3 lg:grid-cols-2">
      <li
        v-for="(item, index) in observations"
        :key="index"
        class="flex items-start gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5"
        :style="{ '--accent': ACCENT[item.tone ?? 'note'] }"
      >
        <span
          class="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full"
          :class="item.tone ? TONE_CLASSES[item.tone] : TONE_CLASSES.neutral"
          aria-hidden="true"
        >
          <component :is="ICON[item.tone ?? 'note']" class="size-4" />
        </span>
        <span class="flex flex-col gap-0.5">
          <span
            class="text-[11px] font-bold uppercase tracking-[0.08em] text-ink-gray-6"
          >
            {{ LABEL[item.tone ?? "note"]
            }}<template v-if="item.source"> · {{ item.source }}</template>
          </span>
          <span class="text-p-sm text-ink-gray-8">{{ item.text }}</span>
        </span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { useId, type Component } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideInfo from "~icons/lucide/info";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import type { Observation } from "./salesReport";

withDefaults(
  defineProps<{ observations: Observation[]; title?: string; note?: string }>(),
  {
    title: __("Key observations"),
    note: __("What the month's numbers say."),
  }
);
const headingId = useId();

type Key = NonNullable<Observation["tone"]> | "note";
const LABEL: Record<Key, string> = {
  success: __("Good"),
  warning: __("Watch"),
  danger: __("Act now"),
  note: __("Note"),
};
const ICON: Record<Key, Component> = {
  success: LucideCircleCheck,
  warning: LucideTriangleAlert,
  danger: LucideCircleAlert,
  note: LucideInfo,
};
const ACCENT: Record<Key, string> = {
  success: "var(--cc-green)",
  warning: "var(--cc-amber)",
  danger: "var(--cc-red)",
  note: "var(--ink-gray-5)",
};
</script>
