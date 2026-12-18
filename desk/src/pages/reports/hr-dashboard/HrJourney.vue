<template>
  <!-- the twelve steps in the order an employee moves through them, each in its phase's
       colour and a link to its page; the phases are named in the sections below -->
  <section
    class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    :style="{ '--accent': 'var(--cc-cyan)' }"
    aria-labelledby="hr-journey-heading"
  >
    <div class="flex flex-wrap items-start justify-between gap-2">
      <div>
        <h2
          id="hr-journey-heading"
          class="text-base font-semibold text-ink-gray-9"
        >
          {{ __("Employee journey") }}
        </h2>
        <p class="mt-0.5 text-p-sm text-ink-gray-6">
          {{
            __(
              "{0} ERPNext HRMS steps, in the order an employee moves through them",
              String(STEPS.length)
            )
          }}
        </p>
      </div>
      <p class="text-xs text-ink-gray-6">
        {{ __("“—” = no records in ERP yet") }}
      </p>
    </div>

    <ol class="mt-4 flex gap-1 overflow-x-auto pb-1">
      <li
        v-for="step in STEPS"
        :key="step.key"
        class="relative min-w-[76px] flex-1"
        :style="{ '--accent': `var(--cc-${phaseOf(step.phase).accent})` }"
      >
        <RouterLink
          :to="{ name: hrStepRoute(step.key) }"
          class="group flex flex-col items-center gap-2 rounded-lg px-1 py-1.5 text-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
          :aria-label="
            __('Step {0}: {1}', String(step.number), step.label) +
            ` (${phaseOf(step.phase).label})`
          "
        >
          <span
            class="cc-fill relative z-10 grid size-8 place-items-center rounded-full font-mono text-sm font-bold tabular-nums text-[color:var(--cc-card)] ring-4 ring-[color:var(--cc-card)] transition-transform group-hover:scale-110 motion-reduce:transition-none"
            aria-hidden="true"
          >
            {{ step.number }}
          </span>
          <span
            class="text-xs font-medium leading-tight text-ink-gray-7 group-hover:text-ink-gray-9"
          >
            {{ step.label }}
          </span>
        </RouterLink>
        <!-- the line to the next step -->
        <span
          v-if="step.number < STEPS.length"
          class="absolute left-1/2 top-[22px] h-0.5 w-full bg-surface-gray-3"
          aria-hidden="true"
        />
      </li>
    </ol>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { hrStepRoute } from "./hrStepRoutes";
import { phaseOf, STEPS } from "./hrSteps";
</script>
