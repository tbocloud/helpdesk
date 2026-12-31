<template>
  <Dialog
    :open="!!action"
    :title="action === 'give' ? giveTitle : closeTitle"
    size="md"
    :dismissible="action !== 'give'"
    @update:open="(open: boolean) => !open && emit('update:action', '')"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <PickOne
        v-model="user"
        v-if="action === 'give'"
        :label="__('Person')"
        :placeholder="__('Choose a person')"
        :options="people"
        :loading="loadingPeople"
      />
      <template v-else>
        <fieldset class="flex flex-col gap-1.5">
          <legend class="mb-1.5 text-xs text-ink-gray-5">
            {{ __("Why does it need no reply?") }}
            <span class="text-danger" aria-hidden="true">*</span>
          </legend>
          <label
            v-for="option in outcomes"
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
          :placeholder="__('A line for whoever reads the chat later')"
          :rows="2"
        />
        <p class="text-p-sm text-ink-gray-6">
          {{
            __(
              "Nothing is sent to the customer. Their next message opens the chat again."
            )
          }}
        </p>
      </template>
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
          :label="action === 'give' ? __('Give') : __('Close')"
          :loading="saving"
          :disabled="!ready"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import PickOne from "@/components/PickOne.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, Dialog, Textarea, call, toast } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { WAITING_API, type ManyResult, type WaitingRow } from "./waiting";

const props = defineProps<{
  action: "" | "give" | "close";
  chats: WaitingRow[];
  outcomes: string[];
  people: { label: string; value: string }[];
  loadingPeople: boolean;
}>();
const emit = defineEmits<{
  "update:action": [value: "" | "give" | "close"];
  /** the chats that went through */
  done: [names: string[]];
}>();

const formId = `waiting-${useId()}`;
const user = ref("");
const outcome = ref("");
const note = ref("");
const problem = ref("");
const saving = ref(false);

const giveTitle = computed(() =>
  props.chats.length === 1
    ? __("Give this chat to someone")
    : __("Give {0} chats to someone", String(props.chats.length))
);
const closeTitle = computed(() =>
  props.chats.length === 1
    ? __("Close without a reply")
    : __("Close {0} chats without a reply", String(props.chats.length))
);
const ready = computed(() =>
  props.action === "give"
    ? !!user.value
    : !!outcome.value && (outcome.value !== "Other" || !!note.value.trim())
);

watch(
  () => props.action,
  () => {
    user.value = outcome.value = note.value = problem.value = "";
  }
);

async function submit() {
  if (!ready.value || saving.value) return;
  problem.value = "";
  saving.value = true;
  const giving = props.action === "give";
  const names = props.chats.map((c) => c.name);
  try {
    const result = (await call(
      `${WAITING_API}.${giving ? "give_chats" : "close_chats"}`,
      giving
        ? { names, user: user.value }
        : { names, outcome: outcome.value, note: note.value }
    )) as ManyResult;
    if (result.done.length) toast.success(doneText(giving, result.done.length));
    // what one try left behind says why it is still here
    const title = new Map(props.chats.map((c) => [c.name, c.title]));
    problem.value = result.failed
      .map((f) => `${title.get(f.name) || f.name}: ${f.why}`)
      .join(" ");
    emit("done", result.done);
    if (!result.failed.length) emit("update:action", "");
  } catch (error) {
    problem.value = errorText(error, __("Couldn't save it. Try again."));
  } finally {
    saving.value = false;
  }
}

function doneText(giving: boolean, count: number) {
  if (count === 1) return giving ? __("Chat given") : __("Chat closed");
  return giving
    ? __("{0} chats given", String(count))
    : __("{0} chats closed", String(count));
}
</script>
