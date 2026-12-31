<template>
  <!-- in the task's details: its time against what it was expected to take, and what was said
       about it (docs/task-time.md) -->
  <section
    v-if="time.expected"
    class="flex flex-col gap-2 rounded-md border border-outline-gray-2 px-3 py-2.5 text-sm"
    :aria-label="__('Time')"
  >
    <p class="tabular-nums text-ink-gray-9">
      {{
        __(
          "{0} taken, {1} expected",
          time.taken ? formatEstimate(time.taken) : __("Nothing"),
          formatEstimate(time.expected)
        )
      }}
      <span v-if="!time.estimated" class="text-ink-gray-6">
        {{ __("(worked out by the hub)") }}
      </span>
    </p>
    <p v-if="!time.estimated && time.basis" class="text-p-sm text-ink-gray-6">
      {{ time.basis }}
    </p>
    <ul v-if="time.answers.length" role="list" class="flex flex-col gap-2">
      <li
        v-for="row in time.answers"
        :key="row.name"
        class="flex flex-wrap items-center justify-between gap-2 border-t border-outline-gray-1 pt-2"
      >
        <p class="min-w-0 break-words text-p-sm text-ink-gray-7">
          {{
            __(
              "{0} at {1}: {2}",
              row.by,
              formatEstimate(row.taken_hours),
              __(row.reason)
            )
          }}<template v-if="row.note">. {{ row.note }}</template>
          <template v-if="row.agreed_by">
            · {{ __("{0} agreed", formatEstimate(row.proposed_hours)) }}
          </template>
        </p>
        <Button
          v-if="row.can_agree"
          size="sm"
          :label="__('Agree {0}', formatEstimate(row.proposed_hours))"
          :loading="agreeing.loading"
          @click="agreeing.submit({ name: row.name })"
        />
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import type { TaskTime } from "@/components/taskTime";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, toast } from "frappe-ui";
import { formatEstimate } from "../taskMeta";

defineProps<{ time: TaskTime }>();
const emit = defineEmits<{ changed: [] }>();

const agreeing = createResource({
  url: "helpdesk.api.task_time.agree_expected_time",
  onSuccess() {
    toast.success(__("The estimate is changed"));
    emit("changed");
  },
  onError(error: any) {
    toast.error(errorText(error, __("Couldn't save it. Try again.")));
  },
});
</script>
