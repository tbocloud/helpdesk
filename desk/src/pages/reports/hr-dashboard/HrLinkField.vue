<template>
  <!-- a Link field of an HR form: picks a record on the ERP site, searched as you type -->
  <Combobox
    :model-value="modelValue || null"
    :options="options"
    :label="label"
    :required="required"
    :loading="search.loading"
    :placeholder="__('Search {0}', doctype)"
    :empty-text="search.loading ? __('Searching…') : __('Nothing found')"
    open-on-focus
    @update:query="query = $event"
    @update:model-value="emit('update:modelValue', $event ?? '')"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { watchDebounced } from "@vueuse/core";
import { Combobox, createResource } from "frappe-ui";
import { computed, ref } from "vue";

const props = defineProps<{
  doctype: string;
  label: string;
  required?: boolean;
  modelValue: string;
}>();
const emit = defineEmits<{ (e: "update:modelValue", value: string): void }>();

const query = ref("");
const search = createResource({
  url: "helpdesk.api.hr_actions.search_hr_link",
  makeParams: () => ({ doctype: props.doctype, txt: query.value }),
  auto: true,
});
watchDebounced(query, () => search.reload(), { debounce: 300 });

// the record's name goes in the label too: the list filters by label, and a search can
// match the name alone (an employee ID)
const options = computed(() => {
  const found = (search.data ?? []) as { value: string; label: string }[];
  const chosen =
    props.modelValue && !found.some((o) => o.value === props.modelValue)
      ? [{ value: props.modelValue, label: props.modelValue }]
      : [];
  return [...chosen, ...found].map((o) => ({
    value: o.value,
    label: o.label === o.value ? o.value : `${o.label} · ${o.value}`,
  }));
});
</script>
