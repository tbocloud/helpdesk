<template>
  <!-- a Link field of an HR form or a list's filter: picks a record on the ERP site,
       searched once it is opened and as you type, among those that fit (`filters`);
       `canCreate` adds a button that makes a new one on the spot (an Interview Type the site
       hasn't yet) -->
  <div class="flex flex-col gap-1" @focusin="open">
    <Combobox
      :model-value="modelValue || null"
      :options="options"
      :label="label"
      :required="required"
      :loading="search.loading"
      :disabled="disabled"
      :placeholder="placeholder ?? __('Search {0}', doctype)"
      :empty-text="emptyText"
      open-on-focus
      @update:query="query = $event"
      @update:model-value="emit('update:modelValue', $event ?? '')"
    />
    <button
      v-if="canCreate"
      type="button"
      class="inline-flex w-fit items-center gap-1 rounded text-xs font-medium text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
      @click="emit('create')"
    >
      <LucidePlus class="size-3.5" aria-hidden="true" />
      {{ __("New {0}", doctype) }}
    </button>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { watchDebounced } from "@vueuse/core";
import { Combobox, createResource } from "frappe-ui";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import LucidePlus from "~icons/lucide/plus";
import { inTurn } from "./inTurn";

const props = defineProps<{
  doctype: string;
  label?: string;
  required?: boolean;
  placeholder?: string;
  modelValue: string;
  /** {field: value} the records must have, e.g. the applicant a job offer is for */
  filters?: Record<string, unknown> | null;
  canCreate?: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "create"): void;
}>();

const query = ref("");
const search = createResource({
  url: "helpdesk.api.hr_actions.search_hr_link",
  makeParams: () => ({
    doctype: props.doctype,
    txt: query.value,
    filters: JSON.stringify(props.filters ?? {}),
  }),
  // the list says it (emptyText), not a toast: a field that holds a value searches as its form
  // opens, also for records the person may not read (an account)
  onError: () => {},
});
const emptyText = computed(() => {
  if (search.loading) return __("Searching…");
  if (search.error) return errorText(search.error, __("Couldn't search."));
  return __("Nothing found");
});
// A form has dozens of these fields, and each search holds a worker here and one on the ERP
// site, often on the same bench: all at once they wait for each other until they time out. So an
// empty field searches when it is opened, and one with a value (for its label) in turn.
let started = false;
let gone = false;
function open() {
  if (started) return;
  started = true;
  research();
}
let queued = false;
watch(
  () => props.modelValue,
  (value) => {
    if (!value || started || queued) return;
    queued = true;
    inTurn(async () => {
      if (started || gone || !props.doctype) return;
      started = true;
      await search.fetch().catch(() => {});
    });
  },
  { immediate: true }
);
onBeforeUnmount(() => (gone = true));

// a newer search drops the one still on its way, so a slow answer can't land last
function research() {
  // a Dynamic Link has no doctype until its type field is picked
  if (!started || !props.doctype) return;
  if (search.loading) search.abort();
  search.reload();
}
watchDebounced(query, research, { debounce: 300 });
// another field of the form changed what fits (a different applicant)
watch(() => JSON.stringify(props.filters ?? {}), research);
watch(() => props.doctype, research);
/** after a new record is made here, it is among those found */
defineExpose({
  reload: () => {
    started = true;
    return search.reload();
  },
});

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
