<template>
  <!-- a new ERP record from the hub: the form is the doctype's own fields, as the ERP site
       describes them, and the record is created there as the signed-in person; made from
       another record (an Employee from its onboarding) when `fromDoctype` is given -->
  <Dialog
    v-model:open="open"
    :title="
      fromName
        ? __('New {0} from {1}', doctype, fromName)
        : __('New {0}', doctype)
    "
    :message="
      __('Created on the ERP site as you; its own rules and approvals apply.')
    "
    size="xl"
  >
    <div v-if="form.loading" class="flex justify-center py-10">
      <LoadingIndicator class="size-5 text-ink-gray-6" />
    </div>
    <p
      v-else-if="form.error"
      class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(form.error, __("Couldn't open the form.")) }}
    </p>
    <form
      v-else-if="fields.length"
      class="grid grid-cols-1 gap-4 sm:grid-cols-2"
      @submit.prevent="save(false)"
    >
      <div
        v-for="field in fields"
        :key="field.fieldname"
        :class="WIDE.has(field.fieldtype) ? 'sm:col-span-2' : ''"
      >
        <HrLinkField
          v-if="field.fieldtype === 'Link'"
          v-model="values[field.fieldname]"
          :doctype="field.options!"
          :label="field.label"
          :required="!!field.reqd"
          :filters="linkFilters(field)"
          :can-create="field.can_create"
          @create="setup = field"
        />
        <FormControl
          v-else-if="field.fieldtype === 'Check'"
          type="checkbox"
          :label="field.label"
          :model-value="!!values[field.fieldname]"
          @update:model-value="values[field.fieldname] = $event ? 1 : 0"
        />
        <FormControl
          v-else
          v-model="values[field.fieldname]"
          :type="inputType(field)"
          :label="field.label"
          :required="!!field.reqd"
          :description="field.description ?? undefined"
          :options="selectOptions(field)"
        />
      </div>
    </form>
    <p
      v-if="saveError"
      class="mt-4 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ saveError }}
    </p>

    <!-- a setup record the field points at, made on the spot and then picked -->
    <HrRecordDialog
      v-if="setup"
      v-model:open="setupOpen"
      :doctype="setup.options!"
      @created="picked"
    />

    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          :variant="submittable ? 'subtle' : 'solid'"
          :label="submittable ? __('Save as draft') : __('Save')"
          :loading="create.loading && !submitting"
          :disabled="!ready || create.loading"
          @click="save(false)"
        />
        <Button
          v-if="submittable"
          variant="solid"
          :label="__('Save and submit')"
          :loading="create.loading && submitting"
          :disabled="!ready || create.loading"
          @click="save(true)"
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
  createResource,
  Dialog,
  FormControl,
  LoadingIndicator,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";
import HrLinkField from "./HrLinkField.vue";

type FormField = {
  fieldname: string;
  label: string;
  fieldtype: string;
  options: string | null;
  reqd: number;
  default: string | null;
  description: string | null;
  /** a Link field whose record may be made on the spot */
  can_create?: boolean;
  /** {field: value or {field: a field of this form}} the linked record must have */
  link_filters?: Record<string, unknown> | null;
};

const props = defineProps<{
  doctype: string;
  fromDoctype?: string;
  fromName?: string;
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{ (e: "created", name: string): void }>();

const WIDE = new Set(["Small Text", "Text", "Long Text"]);
const NUMBERS = new Set(["Int", "Float", "Currency", "Percent"]);

const values = reactive<Record<string, any>>({});
const saveError = ref("");
const submitting = ref(false);

const form = createResource({
  url: "helpdesk.api.hr_actions.get_hr_form",
  makeParams: () => ({
    doctype: props.doctype,
    from_doctype: props.fromDoctype,
    from_name: props.fromName,
  }),
  onSuccess(data: { fields: FormField[] }) {
    for (const key of Object.keys(values)) delete values[key];
    for (const f of data.fields) {
      values[f.fieldname] =
        f.fieldtype === "Check" ? Number(f.default ?? 0) : f.default ?? "";
    }
  },
});
watch(
  open,
  (isOpen) => {
    if (!isOpen) return;
    saveError.value = "";
    form.fetch();
  },
  { immediate: true }
);

const fields = computed<FormField[]>(() => form.data?.fields ?? []);
const submittable = computed(() => !!form.data?.submittable);
const ready = computed(
  () =>
    fields.value.length > 0 &&
    fields.value.every(
      (f) =>
        !f.reqd ||
        f.fieldtype === "Check" ||
        `${values[f.fieldname] ?? ""}`.trim()
    )
);

/** The field's filters with this form's values put in: none for a value not chosen yet. */
function linkFilters(field: FormField) {
  if (!field.link_filters) return null;
  const out: Record<string, unknown> = {};
  for (const [key, want] of Object.entries(field.link_filters)) {
    const value =
      want && typeof want === "object" && "field" in want
        ? values[(want as { field: string }).field]
        : want;
    if (value !== "" && value != null) out[key] = value;
  }
  return out;
}

const setup = ref<FormField | null>(null);
const setupOpen = computed({
  get: () => !!setup.value,
  set: (isOpen) => {
    if (!isOpen) setup.value = null;
  },
});
function picked(name: string) {
  if (setup.value) values[setup.value.fieldname] = name;
}

function inputType(field: FormField) {
  if (field.fieldtype === "Select") return "select";
  if (WIDE.has(field.fieldtype)) return "textarea";
  if (field.fieldtype === "Date") return "date";
  if (field.fieldtype === "Datetime") return "datetime";
  if (field.fieldtype === "Time") return "time";
  if (NUMBERS.has(field.fieldtype)) return "number";
  if (field.fieldtype === "Phone") return "tel";
  return "text";
}

function selectOptions(field: FormField) {
  if (field.fieldtype !== "Select") return undefined;
  return (field.options ?? "")
    .split("\n")
    .map((o) => ({ label: o || __("—"), value: o }));
}

const create = createResource({
  url: "helpdesk.api.hr_actions.create_hr_record",
  onSuccess(data: { name: string }) {
    toast.success(
      submitting.value
        ? __("{0} {1} created and submitted", props.doctype, data.name)
        : __("{0} {1} created", props.doctype, data.name)
    );
    // before closing: a form that opened this one picks the new record while it is still set
    emit("created", data.name);
    open.value = false;
  },
  onError(e: unknown) {
    saveError.value = errorText(e, __("The ERP site didn't take that."));
  },
});

function save(submit: boolean) {
  if (!ready.value || create.loading) return;
  submitting.value = submit;
  saveError.value = "";
  create.submit({
    doctype: props.doctype,
    values: { ...values },
    submit: submit ? 1 : 0,
    from_doctype: props.fromDoctype,
    from_name: props.fromName,
  });
}
</script>
