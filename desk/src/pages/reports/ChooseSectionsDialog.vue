<template>
  <Dialog
    v-model:open="open"
    :title="
      kind === 'pdf'
        ? __('Choose sections for the PDF')
        : __('Choose sections for Excel')
    "
    size="xl"
  >
    <p class="text-p-sm text-ink-gray-6">
      {{ __("Tick what you need. Your filters and dates apply too.") }}
    </p>
    <div class="mt-3 flex items-center justify-between gap-3">
      <span class="text-sm tabular-nums text-ink-gray-7" aria-live="polite">
        {{
          __("{0} of {1} picked", String(ready.length), String(offered.length))
        }}
      </span>
      <span class="flex gap-1">
        <Button
          size="sm"
          variant="ghost"
          :label="__('Select all')"
          @click="ticked = [...offered]"
        />
        <Button
          size="sm"
          variant="ghost"
          :label="__('Clear')"
          @click="ticked = []"
        />
      </span>
    </div>
    <fieldset class="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
      <legend class="sr-only">{{ __("Sections") }}</legend>
      <label
        v-for="{ key, label, about } in sections"
        :key="key"
        class="flex items-start gap-2.5 rounded-lg border px-3 py-2.5 transition-colors focus-within:ring-2 focus-within:ring-highlight"
        :class="
          !offered.includes(key)
            ? 'cursor-not-allowed border-outline-gray-1 bg-surface-gray-1'
            : ready.includes(key)
            ? 'cursor-pointer border-brand bg-brand-soft'
            : 'cursor-pointer border-outline-gray-2 hover:border-outline-gray-3'
        "
      >
        <input
          v-model="ticked"
          type="checkbox"
          :value="key"
          :disabled="!offered.includes(key)"
          class="mt-0.5 size-4 rounded-[4px] text-brand focus:outline-none focus:ring-0"
        />
        <span class="flex min-w-0 flex-col">
          <span class="text-sm font-medium text-ink-gray-9">{{ label }}</span>
          <span class="text-xs text-ink-gray-6">{{
            offered.includes(key) ? about : missingNote
          }}</span>
        </span>
      </label>
    </fieldset>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          :label="__('Show on page')"
          :disabled="!ready.length"
          @click="finish('show')"
        />
        <Button
          variant="solid"
          :label="kind === 'pdf' ? __('Download PDF') : __('Download Excel')"
          :disabled="!ready.length"
          @click="finish('download')"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts" generic="K extends string">
import { __ } from "@/translation";
import { Button, Dialog } from "frappe-ui";
import { computed, ref, watch, type Ref } from "vue";
import type { ReportSection } from "./reportSections";

const props = defineProps<{
  kind: "pdf" | "excel";
  sections: ReportSection<K>[];
  /** ticked when it opens: the sections on the page */
  shown: K[];
  /** the sections this download can hold, when not all of them */
  offered?: K[];
  /** under a section that isn't offered */
  missingNote?: string;
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{
  show: [sections: K[]];
  download: [sections: K[]];
}>();

const offered = computed<K[]>(
  () => props.offered ?? props.sections.map((s) => s.key)
);
const ticked = ref([]) as Ref<K[]>;
watch(open, (now) => {
  if (now) ticked.value = [...props.shown];
});
/** The ticked ones this download can hold, in the page's order. */
const ready = computed(() =>
  offered.value.filter((key) => ticked.value.includes(key))
);

function finish(how: "show" | "download") {
  if (how === "show") emit("show", ready.value);
  else emit("download", ready.value);
  open.value = false;
}
</script>
