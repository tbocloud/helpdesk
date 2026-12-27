<template>
  <!-- what Copilot did for an answer: one quiet line, which opens into one line per step -->
  <div class="text-p-sm" :role="working ? 'status' : undefined">
    <button
      type="button"
      class="flex max-w-full items-center gap-1.5 rounded text-left text-ink-gray-6 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      :aria-expanded="open"
      @click="open = !open"
    >
      <LoadingIndicator
        v-if="working"
        class="size-3.5 shrink-0"
        aria-hidden="true"
      />
      <span class="truncate" :class="{ 'text-ink-gray-8': working }">{{
        title
      }}</span>
      <LucideChevronRight
        class="size-3.5 shrink-0 transition-transform"
        :class="{ 'rotate-90': open }"
        aria-hidden="true"
      />
    </button>
    <ol
      v-if="open"
      class="ml-1.5 mt-1.5 space-y-1 border-l border-outline-gray-2 pl-3"
    >
      <li v-for="(step, i) in steps" :key="i" class="text-ink-gray-6">
        {{ step.done || step.now }}
      </li>
    </ol>
    <p v-if="working && seconds >= 10" class="mt-1 text-ink-gray-5">
      {{
        __(
          "This one takes longer. You can keep working; the answer comes here."
        )
      }}
    </p>
  </div>
</template>

<script setup lang="ts">
import type { CopilotStep } from "@/stores/copilotChat";
import { __ } from "@/translation";
import { useIntervalFn } from "@vueuse/core";
import { LoadingIndicator } from "frappe-ui";
import { computed, ref } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";

const props = defineProps<{ steps: CopilotStep[]; working?: boolean }>();

const open = ref(false);
const seconds = ref(0);
useIntervalFn(() => (seconds.value += props.working ? 1 : 0), 1000);

const title = computed(() => {
  if (props.working) return `${props.steps.at(-1)?.now ?? ""}…`;
  const count = props.steps.length;
  return [
    props.steps[0]?.done,
    count === 1 ? __("1 step") : __("{0} steps", String(count)),
  ].join(" · ");
});
</script>
