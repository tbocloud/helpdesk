<template>
  <Dialog
    :open="tickets.length > 0"
    :title="
      tickets.length === 1
        ? __('Close this ticket')
        : __('Close {0} tickets', String(tickets.length))
    "
    size="md"
    @update:open="(open: boolean) => !open && emit('update:tickets', [])"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <p v-if="tickets.length === 1" class="text-p-base text-ink-gray-7">
        {{ tickets[0].title }}
      </p>
      <fieldset class="flex flex-col gap-1.5">
        <legend class="mb-1.5 text-xs text-ink-gray-5">
          {{ __("Why can it be closed?") }}
          <span class="text-danger" aria-hidden="true">*</span>
        </legend>
        <label
          v-for="option in CLOSE_OUTCOMES"
          :key="option"
          class="flex cursor-pointer items-center gap-2.5 rounded-md border px-3 py-2 text-sm transition-colors focus-within:ring-2 focus-within:ring-outline-gray-4"
          :class="
            outcome === option
              ? 'border-brand bg-brand-soft text-ink-gray-9'
              : 'border-outline-gray-2 text-ink-gray-7 hover:border-outline-gray-3'
          "
        >
          <input
            v-model="outcome"
            type="radio"
            :name="`${formId}-outcome`"
            :value="option"
            class="size-4 text-brand focus:outline-none"
          />
          {{ __(option) }}
        </label>
      </fieldset>
      <Textarea
        v-model="note"
        :label="__('Note')"
        :required="outcome === 'Other'"
        :placeholder="__('A line for whoever reads the ticket later')"
        :rows="2"
      />
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "The reason is written on the ticket. A new message from the customer still reaches you."
          )
        }}
      </p>
      <p
        v-if="problem"
        role="alert"
        class="rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        {{ problem }}
      </p>
    </form>
    <template #actions="{ close: cancel }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="cancel" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Close')"
          :loading="closing.loading"
          :disabled="!outcome || (outcome === 'Other' && !note.trim())"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, Dialog, Textarea, createResource, toast } from "frappe-ui";
import { ref, useId, watch } from "vue";
import { CLOSE_OUTCOMES, errorText, escalationsChanged } from "./escalations";

const props = defineProps<{
  /** the tickets to close; the dialog is open while there are any */
  tickets: { name: string; title: string }[];
}>();
const emit = defineEmits<{
  "update:tickets": [value: { name: string; title: string }[]];
}>();

const formId = `close-escalation-${useId()}`;
const outcome = ref("");
const note = ref("");
const problem = ref("");

watch(
  () => props.tickets.map((t) => t.name).join(),
  (names, before) => {
    // what one try left behind keeps its reason, and says why it is still here
    if (!names || before) return;
    outcome.value = "";
    note.value = "";
    problem.value = "";
  },
  { immediate: true }
);

const closing = createResource({
  url: "helpdesk.api.follow_ups.close_escalated_tickets",
  onSuccess(data: {
    closed: string[];
    failed: { name: string; why: string }[];
  }) {
    if (data.closed.length) {
      toast.success(
        data.closed.length === 1
          ? __("Ticket closed")
          : __("{0} tickets closed", String(data.closed.length))
      );
      escalationsChanged.value++;
    }
    problem.value = data.failed
      .map((f) => __("#{0}: {1}", f.name, f.why))
      .join(" ");
    const left = new Set(data.failed.map((f) => f.name));
    emit(
      "update:tickets",
      props.tickets.filter((t) => left.has(t.name))
    );
  },
  onError(error: any) {
    problem.value = errorText(error, __("Couldn't close them. Try again."));
  },
});

function submit() {
  problem.value = "";
  closing.submit({
    tickets: props.tickets.map((t) => t.name),
    outcome: outcome.value,
    note: note.value,
  });
}
</script>
