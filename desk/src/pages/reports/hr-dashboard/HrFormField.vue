<template>
  <!-- one field of an HR form, as the ERP site describes it: a record picker for a Link,
       a checkbox, or the input its type calls for -->
  <HrLinkField
    v-if="field.fieldtype === 'Link'"
    :model-value="modelValue ?? ''"
    :doctype="field.options!"
    :label="field.label"
    :required="!!field.reqd"
    :filters="filters"
    :can-create="field.can_create"
    @update:model-value="emit('update:modelValue', $event)"
    @create="emit('create')"
  />
  <FormControl
    v-else-if="field.fieldtype === 'Check'"
    type="checkbox"
    :label="field.label"
    :model-value="!!modelValue"
    @update:model-value="emit('update:modelValue', $event ? 1 : 0)"
  />
  <FormControl
    v-else
    :model-value="modelValue"
    :type="inputType"
    :label="field.label"
    :required="!!field.reqd"
    :description="field.description ?? undefined"
    :options="selectOptions"
    @update:model-value="emit('update:modelValue', $event)"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { FormControl } from "frappe-ui";
import { computed } from "vue";
import HrLinkField from "./HrLinkField.vue";
import { NUMBER_TYPES, WIDE_TYPES, type FormField } from "./hrForm";

const props = defineProps<{
  field: FormField;
  modelValue: any;
  filters?: Record<string, unknown> | null;
}>();
const emit = defineEmits<{
  (e: "update:modelValue", value: any): void;
  (e: "create"): void;
}>();

const inputType = computed(() => {
  const type = props.field.fieldtype;
  if (type === "Select") return "select";
  if (WIDE_TYPES.has(type)) return "textarea";
  if (type === "Date") return "date";
  if (type === "Datetime") return "datetime";
  if (type === "Time") return "time";
  if (NUMBER_TYPES.has(type)) return "number";
  if (type === "Phone") return "tel";
  return "text";
});

const selectOptions = computed(() => {
  if (props.field.fieldtype !== "Select") return undefined;
  return (props.field.options ?? "")
    .split("\n")
    .map((o) => ({ label: o || __("—"), value: o }));
});
</script>
