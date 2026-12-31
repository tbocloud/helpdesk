<template>
  <!-- frappe-ui's Autocomplete for one value inside a form. Its button has no type, so without
       this a click that only opens the list would send the form. -->
  <div @click="stayOnForm">
    <Autocomplete
      :label="label"
      :placeholder="placeholder"
      :options="options"
      :loading="loading"
      :model-value="modelValue || null"
      @update:model-value="
        (v: { value: string } | string | null) =>
          emit(
            'update:modelValue',
            (typeof v === 'string' ? v : v?.value) || ''
          )
      "
    />
  </div>
</template>

<script setup lang="ts">
import { Autocomplete } from "frappe-ui";

defineProps<{
  modelValue: string;
  label: string;
  placeholder?: string;
  options: { label: string; value: string }[];
  loading?: boolean;
}>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();

function stayOnForm(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest("button");
  if (button?.type === "submit") event.preventDefault();
}
</script>
