<template>
  <!-- one field of an HR record, as the ERP site describes it: the input its type calls for,
       or its value when it can't be changed -->
  <h3
    v-if="field.fieldtype === 'Heading'"
    class="pt-1 text-base font-semibold text-ink-gray-9"
  >
    {{ label }}
  </h3>
  <HrAttachField
    v-else-if="ATTACH_TYPES.has(field.fieldtype)"
    :model-value="modelValue ?? null"
    :label="label"
    :fieldtype="field.fieldtype"
    :fieldname="field.fieldname"
    :doctype="doctype"
    :name="docName"
    :required="required"
    :locked="locked"
    @update:model-value="emit('update:modelValue', $event)"
  />
  <div
    v-else-if="
      field.fieldtype === 'Text Editor' || field.fieldtype === 'HTML Editor'
    "
    class="flex flex-col gap-1.5"
  >
    <span class="text-xs text-ink-gray-5">
      {{ label }}
      <span v-if="required" class="text-danger" aria-hidden="true">*</span>
    </span>
    <TextEditor
      :content="modelValue ?? ''"
      :editable="!locked"
      :fixed-menu="!locked"
      :aria-label="label"
      editor-class="prose-sm max-w-none min-h-[6rem] px-3 py-2"
      class="rounded-lg border border-outline-gray-2"
      @change="setText"
    />
  </div>
  <div v-else-if="locked" class="flex min-w-0 flex-col gap-1.5">
    <span class="text-xs text-ink-gray-5">{{ label }}</span>
    <p
      class="min-h-7 whitespace-pre-line break-words text-base text-ink-gray-9"
      :class="[
        field.bold ? 'font-semibold' : '',
        NUMBER_TYPES.has(field.fieldtype) ? 'font-mono tabular-nums' : '',
      ]"
    >
      {{ valueText(field, modelValue) }}
    </p>
  </div>
  <HrLinkField
    v-else-if="field.fieldtype === 'Link' || field.fieldtype === 'Dynamic Link'"
    :model-value="modelValue ?? ''"
    :doctype="linkDoctype"
    :label="label"
    :required="required"
    :filters="filters"
    :can-create="field.can_create"
    :disabled="!linkDoctype"
    :placeholder="linkDoctype ? undefined : __('Pick the type first')"
    @update:model-value="emit('update:modelValue', $event || null)"
    @create="emit('create')"
  />
  <FormControl
    v-else-if="field.fieldtype === 'Check'"
    type="checkbox"
    :label="label"
    :model-value="!!Number(modelValue)"
    @update:model-value="emit('update:modelValue', $event ? 1 : 0)"
  />
  <div v-else-if="field.fieldtype === 'Rating'" class="flex flex-col gap-1.5">
    <span class="text-xs text-ink-gray-5">{{ label }}</span>
    <Rating
      :model-value="Math.round(Number(modelValue || 0) * stars)"
      :max="stars"
      :aria-label="label"
      @update:model-value="emit('update:modelValue', $event / stars)"
    />
  </div>
  <Duration
    v-else-if="field.fieldtype === 'Duration'"
    :model-value="modelValue == null ? null : Number(modelValue)"
    :label="label"
    @update:model-value="emit('update:modelValue', $event)"
  />
  <!-- a browser's own time input follows the computer's clock, so many show no AM or PM -->
  <TimePicker
    v-else-if="field.fieldtype === 'Time'"
    :model-value="modelValue ?? ''"
    :format="TIME_FORMAT"
    :placeholder="__('e.g. 10:30 AM')"
    :label="label"
    :required="required"
    :description="field.description ?? undefined"
    @update:model-value="emit('update:modelValue', $event)"
  />
  <FormControl
    v-else
    :model-value="modelValue ?? ''"
    :type="inputType"
    :label="label"
    :required="required"
    :description="field.description ?? undefined"
    :options="selectOptions"
    @update:model-value="emit('update:modelValue', $event)"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { isContentEmpty } from "@/utils";
import {
  Duration,
  FormControl,
  Rating,
  TextEditor,
  TimePicker,
} from "frappe-ui";
import { computed } from "vue";
import HrAttachField from "./HrAttachField.vue";
import HrLinkField from "./HrLinkField.vue";
import {
  ATTACH_TYPES,
  NUMBER_TYPES,
  TIME_FORMAT,
  valueText,
  WIDE_TYPES,
  type Doc,
  type RecordField,
} from "./hrRecord";

const props = defineProps<{
  field: RecordField;
  modelValue: any;
  /** the record or row the field is on, for a Dynamic Link's doctype */
  doc: Doc;
  /** the record's doctype and name, for a file attached to it */
  doctype: string;
  docName?: string | null;
  required?: boolean;
  locked?: boolean;
  filters?: Record<string, unknown> | null;
}>();
const emit = defineEmits<{
  (e: "update:modelValue", value: any): void;
  (e: "create"): void;
}>();

const label = computed(() => props.field.label ?? props.field.fieldname);
const stars = computed(() => Number(props.field.options) || 5);
// a Dynamic Link's doctype is the value of another of its fields
const linkDoctype = computed(() =>
  props.field.fieldtype === "Dynamic Link"
    ? props.doc[props.field.options ?? ""] || ""
    : props.field.options ?? ""
);

// the editor also reports a change when it is only locked or unlocked, with an
// empty paragraph for no text, which would mark an untouched record as changed
function setText(html: string) {
  if (props.locked) return;
  if (isContentEmpty(html) && !props.modelValue) return;
  emit("update:modelValue", html);
}

const inputType = computed(() => {
  const type = props.field.fieldtype;
  if (type === "Select") return "select";
  if (WIDE_TYPES.has(type)) return "textarea";
  if (type === "Date") return "date";
  if (type === "Datetime") return "datetime";
  if (NUMBER_TYPES.has(type)) return "number";
  if (type === "Phone") return "tel";
  if (type === "Password") return "password";
  return "text";
});

const selectOptions = computed(() => {
  if (props.field.fieldtype !== "Select") return undefined;
  return (props.field.options ?? "")
    .split("\n")
    .map((o) => ({ label: o || __("—"), value: o }));
});
</script>
