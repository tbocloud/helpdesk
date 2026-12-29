<template>
  <Dialog
    :open="open"
    :title="__('Assign to')"
    size="md"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit"
    >
      <p class="text-p-sm text-ink-gray-7">
        {{
          leads.length === 1
            ? __(
                "This adds a person to the lead and tells them. The owner stays the same."
              )
            : __(
                "This adds a person to the {0} selected leads and tells them. The owners stay the same.",
                leads.length.toLocaleString()
              )
        }}
      </p>
      <!-- Combobox layers inside a dialog, so Escape and clicking outside still close it -->
      <Combobox
        v-model="person"
        :label="__('Person')"
        :options="salespersonChoices(options)"
        :placeholder="__('Pick a person')"
        :empty-text="__('No one with a sales account')"
      />
      <p
        v-if="skipped.length"
        role="status"
        class="rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        {{
          __(
            "Left out: {0}",
            skipped.map((s) => `${s.name} (${s.reason})`).join(", ")
          )
        }}
      </p>
      <p v-if="errorMessage" role="alert" class="text-p-sm text-danger">
        {{ errorMessage }}
      </p>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Assign')"
          :loading="saving"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, Combobox, Dialog, toast } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { leadOptions, salespersonChoices, type LeadOptions } from "./leads";

const props = defineProps<{ open: boolean; leads: string[] }>();
const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "saved"): void;
}>();

const formId = `assign-leads-${useId()}`;
const options = computed(() => leadOptions.data as LeadOptions | undefined);
const person = ref<string | null>(null);
const errorMessage = ref("");
const skipped = ref<{ name: string; reason: string }[]>([]);
const saving = ref(false);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    person.value = null;
    errorMessage.value = "";
    skipped.value = [];
  }
);

function submit() {
  if (saving.value) return;
  if (!person.value) {
    errorMessage.value = __("Pick a person.");
    return;
  }
  errorMessage.value = "";
  skipped.value = [];
  saving.value = true;
  call("helpdesk.api.leads.bulk_update_leads", {
    leads: props.leads,
    values: { assign_to: person.value },
  })
    .then((result: { updated: number; skipped: typeof skipped.value }) => {
      if (result.updated) {
        toast.success(
          result.updated === 1
            ? __("Lead assigned")
            : __("{0} leads assigned", String(result.updated))
        );
        emit("saved");
      }
      if (result.skipped?.length) skipped.value = result.skipped;
      else emit("update:open", false);
    })
    .catch((e: unknown) => {
      errorMessage.value = errorText(
        e,
        __("Couldn't assign the leads. Check your connection and try again.")
      );
    })
    .finally(() => (saving.value = false));
}
</script>
