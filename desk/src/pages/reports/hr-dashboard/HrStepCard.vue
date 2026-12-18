<template>
  <!-- a step of the employee journey on the dashboard: its four figures ("—" when the ERP
       site has no records yet), its chart, and the ERPNext doctypes it covers -->
  <section
    class="flex min-w-0 flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
    :style="{ '--accent': `var(--cc-${phase.accent})` }"
    :aria-labelledby="headingId"
  >
    <header class="flex items-start gap-3 px-4 pb-3 pt-4">
      <span
        class="cc-soft grid size-9 shrink-0 place-items-center rounded-lg"
        aria-hidden="true"
      >
        <component :is="step.icon" class="size-[18px]" />
      </span>
      <div class="min-w-0 flex-1">
        <p
          class="cc-ink text-2xs font-bold uppercase tracking-[0.08em] tabular-nums"
        >
          {{ stepNumber(step) }}
        </p>
        <h3
          :id="headingId"
          class="text-base font-semibold leading-snug text-ink-gray-9"
        >
          {{ step.label }}
        </h3>
      </div>
      <RouterLink
        :to="{ name: hrStepRoute(step.key) }"
        class="shrink-0 rounded text-sm font-medium text-brand-ink underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        :aria-label="__('Open {0}', step.label)"
      >
        {{ __("Open") }}
      </RouterLink>
    </header>

    <div class="flex flex-1 flex-col gap-3 px-4 pb-4">
      <dl
        class="grid gap-2"
        :class="wide ? 'grid-cols-2 sm:grid-cols-4' : 'grid-cols-2'"
      >
        <div
          v-for="figure in figures"
          :key="figure.label"
          class="relative flex flex-col-reverse justify-end gap-1 rounded-lg bg-surface-gray-1 px-3 py-2.5 transition-colors focus-within:ring-2 focus-within:ring-highlight hover:bg-surface-gray-2"
        >
          <!-- the whole box opens what the figure counts on the step's page -->
          <RouterLink
            :to="{
              name: hrStepRoute(step.key),
              query: { show: figure.show },
            }"
            class="absolute inset-0 rounded-lg focus-visible:outline-none"
            :aria-label="`${figure.label}: ${figure.value ?? '—'}`"
          />
          <dt class="text-xs leading-snug text-ink-gray-6">
            {{ figure.label }}
          </dt>
          <dd
            class="font-mono text-lg font-bold leading-none tabular-nums text-ink-gray-9"
          >
            <span
              v-if="loading"
              class="inline-block h-5 w-8 animate-pulse rounded bg-surface-gray-3"
            />
            <template v-else>{{ figure.value ?? "—" }}</template>
          </dd>
        </div>
      </dl>

      <HrPartState
        v-if="partState"
        :loading="partState.loading"
        :error="partState.error"
        :data="partState.data"
        :rows="1"
        @retry="emit('retry')"
      >
        <HrMiniChart :chart="chart" />
      </HrPartState>
      <HrMiniChart v-else :chart="chart" />
    </div>

    <footer class="mt-auto border-t border-outline-gray-1 px-4 py-3">
      <p class="text-2xs font-bold uppercase tracking-[0.08em] text-ink-gray-7">
        {{ step.module }}
      </p>
      <p class="mt-1 text-xs leading-relaxed text-ink-gray-6">
        {{ step.doctypes.join(", ") }}
      </p>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import HrMiniChart from "./HrMiniChart.vue";
import HrPartState from "./HrPartState.vue";
import { hrStepRoute } from "./hrStepRoutes";
import { phaseOf, stepNumber, type Step, type StepContext } from "./hrSteps";

const props = defineProps<{
  step: Step;
  ctx: StepContext;
  /** the figures in one row (a card twice as wide) */
  wide?: boolean;
}>();
const emit = defineEmits<{ (e: "retry"): void }>();

const headingId = `hr-step-${useId()}`;
const phase = computed(() => phaseOf(props.step.phase));
const partState = computed(() =>
  props.step.part ? props.ctx.parts[props.step.part] : null
);
const loading = computed(
  () =>
    (!!partState.value?.loading && !partState.value.data) ||
    (!!props.step.hub && !props.ctx.dash)
);
const figures = computed(() => props.step.figures(props.ctx));
const chart = computed(() => props.step.chart(props.ctx));
</script>
