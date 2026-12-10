<template>
  <!-- Hand the lead over to another lead department: one of its members becomes the owner, the
       reason is required, and the lead is flagged so managers can list every handed-over lead
       (Leads → Handed over). The ERP site checks who may and decides (sales.handover). -->
  <Dialog
    :open="open"
    :title="__('Hand over to another department')"
    size="lg"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <p
      v-if="choices.loading && !choices.data"
      class="text-p-sm text-ink-gray-6"
    >
      {{ __("Loading the departments…") }}
    </p>
    <p
      v-else-if="choices.data && !choices.data.available"
      class="text-p-sm text-ink-gray-7"
    >
      {{
        __(
          "The ERP site can't hand leads over yet. It needs the latest TBO Smart."
        )
      }}
    </p>
    <p
      v-else-if="choices.data && !departments.length"
      class="text-p-sm text-ink-gray-7"
    >
      {{
        choices.data.can_hand_over
          ? __("There's no other active department with members to hand it to.")
          : __(
              "Only the lead's owner, a head of its department or a manager can hand it over."
            )
      }}
    </p>

    <form
      v-else
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <p v-if="currentDepartment" class="text-p-sm text-ink-gray-6">
        {{ __("Now in {0}.", currentDepartment) }}
      </p>
      <FormControl
        v-model="department"
        type="select"
        :label="__('Hand over to')"
        :options="departmentOptions"
        required
      />
      <FormControl
        v-model="owner"
        type="select"
        :label="__('New owner')"
        :options="memberOptions"
        :disabled="!department"
        required
      />
      <FormControl
        v-model="reason"
        type="textarea"
        :rows="3"
        :label="__('Reason')"
        :placeholder="__('Why this lead should go to that department…')"
        maxlength="500"
        required
      />
      <p v-if="errorMessage" class="text-p-xs text-danger">
        {{ errorMessage }}
      </p>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" :disabled="saving" @click="close" />
        <Button
          v-if="departments.length"
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Hand over')"
          :loading="saving"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dialog,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref, useId, watch } from "vue";

interface Person {
  user: string;
  full_name: string;
}
interface Department {
  name: string;
  lead_type?: string;
  members: Person[];
}

const props = defineProps<{
  open: boolean;
  leadId: string;
  currentDepartment?: string | null;
}>();
const emit = defineEmits<{
  "update:open": [value: boolean];
  /** the lead's new payload, or { handed_over } when the person can't see it any more */
  done: [result: Record<string, any>];
}>();

const formId = useId();
const department = ref("");
const owner = ref("");
const reason = ref("");
const errorMessage = ref("");
const saving = ref(false);

const choices = createResource<{
  available: boolean;
  can_hand_over?: boolean;
  departments?: Department[];
}>({
  url: "helpdesk.api.leads.get_handover_choices",
  makeParams: () => ({ name: props.leadId }),
});

const departments = computed(() => choices.data?.departments ?? []);
const departmentOptions = computed(() => [
  { label: __("Pick a department"), value: "" },
  ...departments.value.map((row) => ({ label: row.name, value: row.name })),
]);
const memberOptions = computed(() => {
  const people =
    departments.value.find((row) => row.name === department.value)?.members ??
    [];
  return [
    {
      label: department.value
        ? __("Pick a member")
        : __("Pick the department first"),
      value: "",
    },
    ...people.map((person) => ({
      label: person.full_name || person.user,
      value: person.user,
    })),
  ];
});

// a new department: its own member, or the only one it has
watch(department, () => {
  const people =
    departments.value.find((row) => row.name === department.value)?.members ??
    [];
  owner.value = people.length === 1 ? people[0]?.user ?? "" : "";
});

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    department.value = "";
    owner.value = "";
    reason.value = "";
    errorMessage.value = "";
    choices.reload();
  },
  { immediate: true }
);

function validate() {
  if (!department.value) return __("Pick the department to hand it to.");
  if (!owner.value) return __("Pick the new owner.");
  if (!reason.value.trim()) return __("Say why the lead is handed over.");
  return "";
}

async function submit() {
  if (saving.value) return;
  errorMessage.value = validate();
  if (errorMessage.value) return;
  saving.value = true;
  try {
    const result = await call("helpdesk.api.leads.handover_lead", {
      name: props.leadId,
      department: department.value,
      owner: owner.value,
      reason: reason.value.trim(),
    });
    toast.success(__("Handed over to {0}.", department.value));
    emit("update:open", false);
    emit("done", result || {});
  } catch (e) {
    errorMessage.value = errorText(
      e,
      __("Couldn't hand the lead over. Try again.")
    );
  } finally {
    saving.value = false;
  }
}
</script>
