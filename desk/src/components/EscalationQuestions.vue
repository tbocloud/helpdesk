<template>
  <!-- asks whose work has escalated why, one at a time, until each has an answer
       (docs/follow-ups.md, "Answering an escalation") -->
  <Dialog
    :open="turn && !closing.length"
    :title="__('Why is this still waiting?')"
    size="lg"
    @update:open="(value: boolean) => !value && later()"
  >
    <form
      v-if="current"
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <p class="text-p-base text-ink-gray-7">
        {{
          questions.length === 1
            ? __("This went up to your managers.")
            : __(
                "{0} of your items went up to your managers. Answer each one.",
                String(questions.length)
              )
        }}
      </p>
      <div
        class="flex flex-col gap-1.5 rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3"
      >
        <p class="text-base font-medium text-ink-gray-9">
          {{ current.title }}
        </p>
        <p
          class="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-ink-gray-6"
        >
          <EscalationBadge :level="current.level" />
          <span v-if="current.days" class="tabular-nums">
            {{
              current.days === 1
                ? __("1 working day late")
                : __("{0} working days late", String(current.days))
            }}
          </span>
        </p>
        <p v-if="current.answer" class="text-p-sm text-danger">
          {{ answerText(current.answer) }}
        </p>
        <div class="mt-1 flex flex-wrap gap-2">
          <Button
            :label="isTicket ? __('Open and reply') : __('Open the task')"
            @click="openIt"
          />
          <Button
            v-if="isTicket"
            :label="__('Close it')"
            @click="closing = [{ name: current.name, title: current.title }]"
          />
        </div>
      </div>

      <fieldset class="flex flex-col">
        <legend class="mb-1.5 text-xs text-ink-gray-5">
          {{ __("Reason") }}
          <span class="text-danger" aria-hidden="true">*</span>
        </legend>
        <div class="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          <label
            v-for="option in ESCALATION_REASONS"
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
      </fieldset>

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-[180px_1fr]">
        <TextInput
          v-model="until"
          type="date"
          :label="__('Done by')"
          :min="today"
          :max="latest"
          required
        />
        <Textarea
          v-model="note"
          :label="__('Note')"
          :required="noteRequired"
          :placeholder="
            noteRequired
              ? __('Write a line to explain')
              : __('What is it waiting for?')
          "
          :rows="2"
        />
      </div>

      <p
        v-if="problem"
        role="alert"
        class="rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        {{ problem }}
      </p>
    </form>
    <template #actions>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <Button
          variant="ghost"
          :label="__('Ask me again in an hour')"
          @click="later"
        />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="questions.length > 1 ? __('Save and next') : __('Save')"
          :loading="saving.loading"
          :disabled="!reason || !until || (noteRequired && !note.trim())"
        />
      </div>
    </template>
  </Dialog>
  <CloseEscalationDialog v-model:tickets="closing" />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useDocumentVisibility, useIntervalFn } from "@vueuse/core";
import {
  Button,
  Dialog,
  TextInput,
  Textarea,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { useRouter } from "vue-router";
import CloseEscalationDialog from "./CloseEscalationDialog.vue";
import EscalationBadge from "./EscalationBadge.vue";
import { useTurn } from "./oneQuestion";
import {
  ESCALATION_REASONS,
  REASONS_WITH_NOTE,
  answerText,
  errorText,
  escalationsChanged,
  type EscalationQuestion,
} from "./escalations";

// "Ask me again" and opening an item put the questions away for this long
const LATER_MS = 60 * 60 * 1000;
const WORKING_MS = 20 * 60 * 1000;
// how often an open page looks for new ones
const LOOK_AGAIN_MS = 15 * 60 * 1000;
const LATER_KEY = "helpdesk-escalations-ask-after";
const MAX_DAYS = 14;

const router = useRouter();
const formId = `escalation-${useId()}`;
const open = ref(false);
const reason = ref("");
const until = ref("");
const note = ref("");
const problem = ref("");
const closing = ref<{ name: string; title: string }[]>([]);
const today = dayjs().format("YYYY-MM-DD");
const latest = dayjs().add(MAX_DAYS, "day").format("YYYY-MM-DD");

const asked = createResource({
  url: "helpdesk.api.follow_ups.get_escalation_questions",
  onSuccess: () => {
    open.value = Date.now() >= askAfter();
  },
  // nothing to ask is not worth a message
  onError() {},
});
const questions = computed<EscalationQuestion[]>(
  () => asked.data?.questions ?? []
);
const current = computed(() => questions.value[0]);
const turn = useTurn(
  "escalation",
  computed(() => open.value && !!current.value)
);
const isTicket = computed(() => current.value?.doctype === "HD Ticket");
const noteRequired = computed(() => REASONS_WITH_NOTE.includes(reason.value));

// remembered per browser: a second tab doesn't ask what was just put away
function askAfter(): number {
  try {
    return Number(localStorage.getItem(LATER_KEY)) || 0;
  } catch {
    return 0;
  }
}
function putAway(ms: number) {
  open.value = false;
  try {
    localStorage.setItem(LATER_KEY, String(Date.now() + ms));
  } catch {
    // private browsing: it asks again on the next page load
  }
}
const later = () => putAway(LATER_MS);

function openIt() {
  const link = current.value.link;
  putAway(WORKING_MS);
  router.push(link);
}

watch(
  () => current.value && `${current.value.doctype}:${current.value.name}`,
  () => {
    reason.value = "";
    until.value = "";
    note.value = "";
    problem.value = "";
  }
);

const saving = createResource({
  url: "helpdesk.api.follow_ups.answer_escalation",
  onSuccess() {
    toast.success(__("Answer saved"));
    escalationsChanged.value++;
  },
  onError(error: any) {
    problem.value = errorText(error, __("Couldn't save it. Try again."));
  },
});
function submit() {
  problem.value = "";
  saving.submit({
    doctype: current.value.doctype,
    name: current.value.name,
    reason: reason.value,
    until: until.value,
    note: note.value,
  });
}

const visibility = useDocumentVisibility();
const look = () => visibility.value === "visible" && asked.fetch();
look();
watch(escalationsChanged, () => asked.fetch());
useIntervalFn(() => !open.value && look(), LOOK_AGAIN_MS);
</script>
