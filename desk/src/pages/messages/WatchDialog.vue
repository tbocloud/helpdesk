<template>
  <!-- the list of people opens outside the dialog, hence :dismissible="false" -->
  <Dialog
    v-model:open="open"
    :title="__('Who watches the chats')"
    :dismissible="false"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="save"
    >
      <p class="text-p-sm text-ink-gray-7">
        {{
          __("You can change this at any time. Only office hours are counted.")
        }}
      </p>
      <div class="grid gap-4 sm:grid-cols-2">
        <PickOne
          v-model="form.watcher"
          :label="__('Watches every day')"
          :placeholder="__('Nobody')"
          :options="people"
          :loading="loading"
        />
        <PickOne
          v-model="form.deputy"
          :label="__('When they are away')"
          :placeholder="__('Nobody')"
          :options="people"
          :loading="loading"
        />
      </div>
      <p class="-mt-2 text-p-sm text-ink-gray-6">
        {{
          __(
            "Every chat and ticket nobody has taken is on this person's list. On their leave days the other one takes over by itself."
          )
        }}
      </p>
      <TextInput
        v-model="form.target"
        type="number"
        min="0"
        max="1440"
        :label="__('Remind the person who has it after (minutes)')"
        :description="__('0: no reminder.')"
      />
      <div class="grid gap-4 sm:grid-cols-2">
        <PickOne
          v-model="form.person"
          :label="__('Then tell')"
          :placeholder="__('Nobody')"
          :options="people"
          :loading="loading"
        />
        <TextInput
          v-model="form.after"
          type="number"
          min="0"
          max="1440"
          :label="__('After (minutes)')"
          :disabled="!form.person"
        />
      </div>
      <div class="grid grid-cols-2 gap-4">
        <TextInput
          v-model="form.opens"
          type="time"
          :label="__('Office opens')"
        />
        <TextInput
          v-model="form.closes"
          type="time"
          :label="__('Office closes')"
        />
      </div>
      <p class="-mt-2 text-p-sm text-ink-gray-6">
        {{
          __(
            "On working days. Empty: the support desk's hours. The AI's welcome uses these hours too."
          )
        }}
      </p>
      <p
        class="rounded-md px-3 py-2 text-p-sm"
        :class="
          wrong || problem
            ? 'bg-danger-soft text-danger'
            : 'bg-brand-soft text-ink-gray-8'
        "
        role="status"
      >
        {{ wrong || problem || lateSentence(chosen) }}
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
          :disabled="!!wrong"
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
import { computed, reactive, ref, useId, watch } from "vue";
import {
  WAITING_API,
  lateOff,
  lateSentence,
  type LateNotices,
} from "./waiting";

const props = defineProps<{ notices: LateNotices }>();
const emit = defineEmits<{ saved: [value: LateNotices] }>();
const open = defineModel<boolean>("open", { required: true });

const formId = `watch-${useId()}`;
const form = reactive({
  watcher: "",
  deputy: "",
  target: 0 as string | number,
  person: "",
  after: 0 as string | number,
  opens: "",
  closes: "",
});
const problem = ref("");
const saving = ref(false);
const people = ref<{ label: string; value: string }[]>([]);
const loading = ref(false);

const chosen = computed(() => ({
  target: Number(form.target) || 0,
  person: form.person,
  person_name:
    people.value.find((p) => p.value === form.person)?.label ||
    props.notices.person_name,
  person_after: form.person ? Number(form.after) || 0 : 0,
}));
// said while they choose; the server checks the same
const wrong = computed(() => {
  const { target, person, person_after } = chosen.value;
  if (form.deputy && !form.watcher)
    return __("Choose who watches the chats first.");
  if (form.deputy && form.deputy === form.watcher)
    return __("Choose someone else for when they are away.");
  if (person && target && person_after && person_after <= target)
    return __(
      "The second person is told later than the first reminder. Choose a longer time."
    );
  if (!form.opens !== !form.closes)
    return __("Set both office hours, or neither.");
  if (form.opens && form.opens >= form.closes)
    return __("The office must open before it closes.");
  return "";
});

watch(open, (on) => {
  if (!on) return;
  const n = props.notices;
  const off = lateOff(n);
  Object.assign(form, {
    watcher: n.watcher,
    deputy: n.deputy,
    // a first set-up starts from what the owner approved: an hour, then two
    target: off ? 60 : n.target,
    person: n.person,
    after: n.person_after || 120,
    opens: n.opens,
    closes: n.closes,
  });
  problem.value = "";
  loadPeople();
});

async function loadPeople() {
  if (people.value.length || loading.value) return;
  loading.value = true;
  try {
    const found = (await call(`${WAITING_API}.get_people`)) as {
      user: string;
      name: string;
    }[];
    people.value = found.map((p) => ({ label: p.name, value: p.user }));
  } catch (error) {
    problem.value = errorText(error, __("Couldn't load the people."));
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (wrong.value) return;
  problem.value = "";
  saving.value = true;
  try {
    const saved = (await call(`${WAITING_API}.save_notices`, {
      target: chosen.value.target,
      person: form.person,
      person_after: chosen.value.person_after,
      watcher: form.watcher,
      deputy: form.deputy,
      opens: form.opens,
      closes: form.closes,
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
