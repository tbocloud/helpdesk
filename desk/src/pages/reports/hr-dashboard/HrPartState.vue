<template>
  <!-- what an ERP part shows until its data is ready: a skeleton, why it can't be
       read (with Retry), or that HRMS hasn't got it; then its content -->
  <div
    v-if="loading && !data"
    class="flex flex-col gap-2"
    aria-busy="true"
    :aria-label="__('Loading')"
  >
    <div
      v-for="i in rows"
      :key="i"
      class="h-12 animate-pulse rounded-lg bg-surface-gray-3"
    />
  </div>
  <div
    v-else-if="problem"
    class="flex flex-col items-start gap-3 rounded-lg px-4 py-5 text-p-sm"
    :class="
      problem.kind === 'error'
        ? 'bg-danger-soft text-danger'
        : 'bg-surface-gray-1 text-ink-gray-7'
    "
    :role="problem.kind === 'error' ? 'alert' : 'status'"
  >
    <span class="flex items-start gap-2">
      <component
        :is="problem.icon"
        class="mt-0.5 size-4 shrink-0"
        aria-hidden="true"
      />
      {{ problem.text }}
    </span>
    <Button
      v-if="problem.kind === 'error'"
      size="sm"
      :label="__('Retry')"
      @click="emit('retry')"
    />
  </div>
  <div
    v-else-if="data"
    class="transition-opacity"
    :class="loading ? 'opacity-60' : ''"
  >
    <slot />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { computed } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideLock from "~icons/lucide/lock";
import LucidePackageX from "~icons/lucide/package-x";
import type { PartProblem } from "./hrDashboard";

const props = withDefaults(
  defineProps<{
    loading: boolean;
    error?: unknown;
    data?: PartProblem | null;
    /** skeleton rows while loading */
    rows?: number;
  }>(),
  { rows: 3, error: null, data: null }
);
const emit = defineEmits<{ (e: "retry"): void }>();

const problem = computed(() => {
  if (props.error)
    return {
      kind: "error",
      icon: LucideCircleAlert,
      text: errorText(props.error, __("Couldn't read this from the ERP site.")),
    };
  const d = props.data;
  if (!d) return null;
  if (d.restricted)
    return { kind: "restricted", icon: LucideLock, text: d.error ?? "" };
  if (d.missing)
    return { kind: "missing", icon: LucidePackageX, text: d.missing };
  if (d.error) return { kind: "error", icon: LucideCircleAlert, text: d.error };
  return null;
});
</script>
