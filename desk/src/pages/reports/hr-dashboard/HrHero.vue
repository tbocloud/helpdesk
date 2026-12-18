<template>
  <!-- an HR page's dark summary panel: the day and division, what the page is for, its
       actions (the dashboard's: Refresh and the monthly report), a chip per thing worth a
       look today, each a link to its step, and a panel at the side (`aside`) -->
  <section
    class="relative overflow-hidden rounded-xl bg-hero p-5 text-hero-ink md:p-7"
    aria-labelledby="hr-hero-heading"
  >
    <!-- the mockup's rings: decoration only, kept faint and behind the text -->
    <svg
      class="pointer-events-none absolute -right-16 -top-24 hidden size-[420px] text-hero-ink opacity-[0.12] md:block"
      viewBox="0 0 420 420"
      fill="none"
      aria-hidden="true"
    >
      <circle
        cx="210"
        cy="210"
        r="208"
        stroke="currentColor"
        stroke-width="2"
      />
      <circle
        cx="210"
        cy="210"
        r="150"
        stroke="currentColor"
        stroke-width="2"
      />
      <circle cx="250" cy="210" r="96" stroke="currentColor" stroke-width="2" />
    </svg>

    <div class="relative flex flex-col gap-5 lg:flex-row lg:items-start">
      <div class="flex min-w-0 flex-1 flex-col gap-4">
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="min-w-0 max-w-2xl">
            <p class="text-sm text-hero-muted tabular-nums">{{ dateLine }}</p>
            <h2
              id="hr-hero-heading"
              class="mt-1 text-2xl font-bold tracking-[-0.01em] md:text-3xl"
            >
              {{ title ?? __("HR dashboard") }}
            </h2>
            <p class="mt-1.5 text-p-base text-hero-muted">
              {{
                description ??
                __(
                  "The whole employee journey in one place, from recruitment and onboarding to payroll."
                )
              }}
            </p>
          </div>
          <div v-if="!$slots.actions" class="flex shrink-0 items-center gap-2">
            <button
              type="button"
              class="grid size-9 place-items-center rounded-lg border border-white/20 bg-white/5 text-hero-ink transition-colors hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-60"
              :aria-label="__('Refresh')"
              :title="
                __('Read everything again, from the hub and the ERP site')
              "
              :disabled="refreshing"
              @click="emit('refresh')"
            >
              <LucideRefreshCw
                class="size-4"
                :class="
                  refreshing ? 'animate-spin motion-reduce:animate-none' : ''
                "
                aria-hidden="true"
              />
            </button>
            <RouterLink
              :to="{ name: 'HrReport' }"
              class="flex h-9 items-center gap-2 rounded-lg bg-white px-3.5 text-sm font-semibold text-hero transition-colors hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            >
              <LucideFileUser class="size-4" aria-hidden="true" />
              {{ __("Monthly HR report") }}
            </RouterLink>
          </div>
        </div>

        <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2">
          <slot name="actions" />
        </div>

        <ul v-if="chips.length" class="flex flex-wrap gap-2">
          <li v-for="chip in chips" :key="chip.text">
            <RouterLink
              :to="chip.to"
              class="inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
              :class="
                chip.attention
                  ? 'bg-warning-soft text-warning hover:brightness-95'
                  : 'bg-white/10 text-hero-ink hover:bg-white/15'
              "
            >
              <LucideCircleAlert
                v-if="chip.attention"
                class="size-3.5"
                aria-hidden="true"
              />
              <span class="font-mono font-bold tabular-nums">{{
                chip.count
              }}</span>
              {{ chip.text }}
            </RouterLink>
          </li>
        </ul>
      </div>
      <slot name="aside" />
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideFileUser from "~icons/lucide/file-user";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import type { HeroChip } from "./hrDashboard";

withDefaults(
  defineProps<{
    dateLine: string;
    chips?: HeroChip[];
    refreshing?: boolean;
    /** the HR dashboard's, unless another page's */
    title?: string;
    description?: string;
  }>(),
  { chips: () => [], title: undefined, description: undefined }
);
const emit = defineEmits<{ (e: "refresh"): void }>();
</script>
