<template>
  <!-- a setup record a Link field points at (an Interview Type the site hasn't yet), made on
       the spot with its own form, as the desk's quick entry does, then picked in the field -->
  <Dialog
    v-model:open="open"
    :title="__('New {0}', doctype)"
    :message="
      __('Created on the ERP site as you; its own rules and approvals apply.')
    "
    size="4xl"
  >
    <div v-if="load.loading && !answer" class="flex justify-center py-10">
      <LoadingIndicator class="size-5 text-ink-gray-6" />
    </div>
    <p
      v-else-if="load.error && !answer"
      class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(load.error, __("Couldn't open the form.")) }}
    </p>
    <HrRecordForm v-else-if="answer" :answer="answer" :doc="doc" />
    <p
      v-if="error"
      class="mt-4 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ error }}
    </p>

    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          :label="__('Save')"
          :loading="saving.loading"
          :disabled="!answer"
          @click="create"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, Dialog, LoadingIndicator, toast } from "frappe-ui";
import { defineAsyncComponent, watch } from "vue";
import { useHrRecord } from "./useHrRecord";

// the form may open this dialog in turn, for a setup record of its own
const HrRecordForm = defineAsyncComponent(() => import("./HrRecordForm.vue"));

const props = defineProps<{ doctype: string }>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{ (e: "created", name: string): void }>();

const { answer, doc, error, load, saving, save } = useHrRecord(() => ({
  doctype: props.doctype,
}));
watch(
  open,
  (isOpen) => {
    if (isOpen) load.fetch();
  },
  { immediate: true }
);

async function create() {
  const saved = await save("Save");
  if (!saved) return;
  toast.success(__("{0} {1} created", props.doctype, saved.doc.name));
  // before closing: the form that opened this picks the new record while it is still set
  emit("created", saved.doc.name);
  open.value = false;
}
</script>
