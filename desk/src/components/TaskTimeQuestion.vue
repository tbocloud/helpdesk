<template>
  <!-- asks what is taking the time while the timer of a task past its expected time runs
       (docs/task-time.md) -->
  <Dialog
    :open="open"
    :title="__('This has taken longer than expected')"
    size="lg"
    @update:open="(value: boolean) => !value && later()"
  >
    <form
      v-if="current"
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="save('carry-on')"
    >
      <div
        class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3"
      >
        <div class="flex items-start justify-between gap-3">
          <div class="min-w-0">
            <p class="break-words text-base font-medium text-ink-gray-9">
              {{ current.subject }}
            </p>
            <p
              v-if="current.project_name"
              class="mt-0.5 truncate text-sm text-ink-gray-6"
            >
              {{ current.project_name }}
            </p>
          </div>
          <TaskyBadge
            tone="danger"
            class="tabular-nums"
            :label="__('{0} over', formatEstimate(current.over))"
          />
        </div>
        <!-- the expected time, then what went past it -->
        <div
          class="flex h-2 overflow-hidden rounded-full bg-surface-gray-3"
          aria-hidden="true"
        >
          <span class="bg-brand" :style="{ width: `${withinShare}%` }" />
          <span class="flex-1 border-l-2 border-surface-base bg-danger" />
        </div>
        <p class="text-p-sm tabular-nums text-ink-gray-7">
          {{
            __(
              "{0} so far. Expected: {1}.",
              formatEstimate(current.taken),
              formatEstimate(current.expected)
            )
          }}
          <template v-if="current.basis">{{ current.basis }}</template>
        </p>
      </div>

      <fieldset class="flex flex-col">
        <legend class="mb-1.5 text-xs text-ink-gray-5">
          {{ __("What is taking the time?") }}
          <span class="text-danger" aria-hidden="true">*</span>
        </legend>
        <div class="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          <label
            v-for="option in TIME_REASONS"
            :key="option"
            class="flex cursor-pointer items-center gap-2.5 rounded-md border px-3 py-2 text-sm transition-colors focus-within:ring-2 focus-within:ring-outline-gray-4"
            :class="
              reason === option
                ? 'border-brand bg-brand-soft text-ink-gray-9'
                : 'border-outline-gray-2 text-ink-gray-7 hover:border-outline-gray-3'
            "
          >
            <input
              v-model="reason"
              type="radio"
              :name="`${formId}-reason`"
              :value="option"
              class="size-4 text-brand focus:outline-none"
            />
            {{ __(option) }}
          </label>
        </div>
        <p
          v-if="REASON_HINTS[reason]"
          class="mt-2 text-p-sm text-ink-gray-6"
          aria-live="polite"
        >
          {{ REASON_HINTS[reason] }}
        </p>
      </fieldset>

      <EstimateInput
        v-if="reason === TOO_SHORT"
        v-model="proposed"
        class="sm:w-1/2"
        :label="__('How long should it take in all?')"
      />
      <Textarea
        v-model="note"
        :label="__('Note')"
        :required="reason === 'Other'"
        :placeholder="__('A line for whoever looks at this later')"
        :rows="2"
      />

      <p
        v-if="problem"
        role="alert"
        class="rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        {{ problem }}
      </p>
    </form>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button
          :label="__('Stop the timer')"
          :disabled="!ready || saving.loading"
          @click="save('stop')"
        />
        <Button
          v-if="current?.project"
          :label="__('Ask for help')"
          :disabled="!ready || saving.loading"
          @click="save('help')"
        />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Save and carry on')"
          :loading="saving.loading"
          :disabled="!ready"
        />
      </div>
    </template>
  </Dialog>
  <RequestHelpDialog v-model:task="helping" />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import EstimateInput from "@/pages/tasky/components/EstimateInput.vue";
import RequestHelpDialog from "@/pages/tasky/components/RequestHelpDialog.vue";
import { formatEstimate } from "@/pages/tasky/taskMeta";
import { useDocumentVisibility, useIntervalFn } from "@vueuse/core";
import { Button, Dialog, Textarea, createResource, toast } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import TaskyBadge from "./TaskyBadge.vue";
import { useTurn } from "./oneQuestion";
import {
  REASON_HINTS,
  TIME_REASONS,
  TOO_SHORT,
  type TimeQuestion,
} from "./taskTime";

// closing it without an answer puts it away for this long
const LATER_MS = 15 * 60 * 1000;
const LOOK_AGAIN_MS = 5 * 60 * 1000;
const LATER_KEY = "helpdesk-task-time-ask-after";

type Next = "carry-on" | "help" | "stop";

const formId = `task-time-${useId()}`;
const reason = ref("");
const note = ref("");
const proposed = ref<number | string>(0);
const problem = ref("");
const shown = ref(false);
const helping = ref<{
  name: string;
  subject: string;
  project: string | null;
} | null>(null);

const asked = createResource({
  url: "helpdesk.api.task_time.get_time_questions",
  onSuccess: () => {
    shown.value = Date.now() >= askAfter();
  },
  // nothing to ask is not worth a message
  onError() {},
});
const current = computed<TimeQuestion | undefined>(() => asked.data?.[0]);
const open = useTurn(
  "task-time",
  computed(() => shown.value && !!current.value)
);
const withinShare = computed(() =>
  current.value ? (current.value.expected * 100) / current.value.taken : 0
);
const ready = computed(
  () =>
    !!reason.value &&
    (reason.value !== "Other" || !!note.value.trim()) &&
    (reason.value !== TOO_SHORT ||
      Number(proposed.value) > (current.value?.expected ?? 0))
);

// remembered per browser: a second tab doesn't ask what was just put away
function askAfter(): number {
  try {
    return Number(localStorage.getItem(LATER_KEY)) || 0;
  } catch {
    return 0;
  }
}
function later() {
  shown.value = false;
  try {
    localStorage.setItem(LATER_KEY, String(Date.now() + LATER_MS));
  } catch {
    // private browsing: it asks again at the next look
  }
}

watch(
  () => current.value?.name,
  () => {
    reason.value = "";
    note.value = "";
    proposed.value = 0;
    problem.value = "";
  }
);

const saving = createResource({
  url: "helpdesk.api.task_time.answer_time_question",
  onError(error: any) {
    problem.value = errorText(error, __("Couldn't save it. Try again."));
  },
});
async function save(next: Next) {
  if (!current.value || !ready.value || saving.loading) return;
  problem.value = "";
  const { name, task, subject, project } = current.value;
  try {
    await saving.submit({
      name,
      reason: reason.value,
      note: note.value,
      proposed_hours: reason.value === TOO_SHORT ? Number(proposed.value) : 0,
      stop: next === "stop" ? 1 : 0,
    });
  } catch {
    return; // shown in the dialog
  }
  toast.success(next === "stop" ? __("Saved, timer stopped") : __("Saved"));
  if (next === "help") helping.value = { name: task, subject, project };
  asked.fetch();
}

const visibility = useDocumentVisibility();
const look = () =>
  visibility.value === "visible" && !open.value && asked.fetch();
look();
watch(visibility, look);
useIntervalFn(look, LOOK_AGAIN_MS);
</script>
