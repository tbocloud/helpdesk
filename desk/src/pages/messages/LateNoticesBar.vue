<template>
  <div
    class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border px-4 py-3 text-sm"
    :class="
      off
        ? 'border-transparent bg-warning-soft text-ink-gray-9'
        : 'border-outline-gray-2 bg-surface-base text-ink-gray-7'
    "
  >
    <LucideBellRing v-if="!off" class="size-4 shrink-0" aria-hidden="true" />
    <LucideBellOff v-else class="size-4 shrink-0" aria-hidden="true" />
    <span class="min-w-0 flex-1 basis-60">{{ sentence }}</span>
    <Button
      v-if="notices.can_change"
      :variant="off ? 'solid' : 'subtle'"
      :label="off ? __('Set it up') : __('Change')"
      @click="edit"
    />
  </div>
  <!-- the list of people opens outside the dialog, hence :dismissible="false" -->
  <Dialog
    v-model:open="open"
    :title="__('Who is told about a late reply')"
    :dismissible="false"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="save"
    >
      <TextInput
        v-model="target"
        type="number"
        min="0"
        max="1440"
        :label="__('Tell the people who have the chat after (minutes)')"
        :description="
          __('Office hours only. With nobody on it, its team is told. 0: off.')
        "
      />
      <PickOne
        v-model="person"
        :label="__('Then tell')"
        :placeholder="__('Nobody')"
        :options="people"
        :loading="loadingPeople"
      />
      <TextInput
        v-if="person"
        v-model="after"
        type="number"
        min="0"
        max="1440"
        :label="__('After (minutes)')"
      />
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
          :label="__('Save')"
          :loading="saving"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import PickOne from "@/components/PickOne.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, Dialog, TextInput, call, toast } from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideBellOff from "~icons/lucide/bell-off";
import LucideBellRing from "~icons/lucide/bell-ring";
import { WAITING_API, waitedLabel, type LateNotices } from "./waiting";

const props = defineProps<{
  notices: LateNotices;
  people: { label: string; value: string }[];
  loadingPeople: boolean;
}>();
const emit = defineEmits<{
  /** the list of people is needed now */
  people: [];
  saved: [value: LateNotices];
}>();

const formId = `late-notices-${useId()}`;
const open = ref(false);
const target = ref<string | number>(0);
const person = ref("");
const after = ref<string | number>(0);
const problem = ref("");
const saving = ref(false);

const second = computed(
  () => !!props.notices.person && props.notices.person_after > 0
);
const off = computed(() => !props.notices.target && !second.value);
const sentence = computed(() => {
  const { target: first, person_name, person_after } = props.notices;
  if (off.value) return __("Nobody is told when a customer waits too long.");
  if (!second.value)
    return __(
      "After {0} the people who have the chat are told.",
      waitedLabel(first)
    );
  if (!first)
    return __("After {0} {1} is told.", waitedLabel(person_after), person_name);
  return __(
    "After {0} the people who have the chat are told, after {1} {2} too.",
    waitedLabel(first),
    waitedLabel(person_after),
    person_name
  );
});

function edit() {
  emit("people");
  // a first set-up starts from what the owner's plan names
  target.value = off.value ? 15 : props.notices.target;
  person.value = props.notices.person;
  after.value = props.notices.person_after || 120;
  problem.value = "";
  open.value = true;
}

async function save() {
  problem.value = "";
  saving.value = true;
  try {
    const saved = (await call(`${WAITING_API}.save_notices`, {
      target: Number(target.value) || 0,
      person: person.value,
      person_after: person.value ? Number(after.value) || 0 : 0,
    })) as LateNotices;
    emit("saved", saved);
    open.value = false;
    toast.success(__("Saved"));
  } catch (error) {
    problem.value = errorText(error, __("Couldn't save it. Try again."));
  } finally {
    saving.value = false;
  }
}
</script>
