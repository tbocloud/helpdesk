<template>
  <ul role="list" class="divide-y divide-outline-gray-1">
    <li
      v-for="item in calls"
      :key="item.item"
      class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3"
    >
      <span class="min-w-[10rem] flex-1">
        <span class="block truncate text-base font-semibold text-ink-gray-9">
          {{ item.summary.lead_name || item.summary.name || item.lead }}
        </span>
        <span class="block truncate text-p-sm text-ink-gray-6">
          {{
            [item.summary.company_name, item.summary.phone]
              .filter(Boolean)
              .join(" · ")
          }}
        </span>
        <span
          v-if="item.note"
          class="block line-clamp-2 text-p-sm text-ink-gray-7"
          >{{ item.note }}</span
        >
      </span>
      <TaskyBadge
        v-if="item.outcome"
        :tone="OUTCOME_LOOK[item.outcome]?.tone"
        :icon="OUTCOME_LOOK[item.outcome]?.icon"
        :label="outcomeLabel(item.outcome)"
      />
      <TaskyBadge v-else :label="__('Not called')" />
      <span
        v-if="item.called_at"
        class="min-w-16 text-right font-mono text-sm tabular-nums text-ink-gray-6"
        >{{ calledAt(item.called_at) }}</span
      >
    </li>
  </ul>
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { OUTCOME_LOOK, outcomeLabel, type CalledCall } from "./callBatches";

const props = defineProps<{
  calls: CalledCall[];
  /** the day the leads were given (YYYY-MM-DD): a call made on a later day shows its date */
  day?: string;
}>();

function calledAt(at: string) {
  const time = dayjs(at);
  return props.day && time.format("YYYY-MM-DD") !== props.day
    ? time.format("D MMM, h:mm A")
    : time.format("h:mm A");
}
</script>
