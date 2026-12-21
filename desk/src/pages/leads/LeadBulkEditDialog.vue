<template>
  <Dialog
    :open="open"
    :title="__('Bulk edit')"
    size="2xl"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <form
      :id="formId"
      class="flex flex-col gap-5"
      novalidate
      @submit.prevent="submit"
    >
      <p class="text-p-sm text-ink-gray-7">
        {{
          __(
            "Applies to the {0} selected leads. A field left as it is changes nothing; pick “Clear” to empty one.",
            leads.length.toLocaleString()
          )
        }}
      </p>

      <section class="flex flex-col gap-3" :aria-labelledby="`${formId}-lead`">
        <h3
          :id="`${formId}-lead`"
          class="text-sm font-semibold text-ink-gray-8"
        >
          {{ __("Lead") }}
        </h3>
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <!-- Combobox layers inside a dialog, so Escape and clicking outside still close it -->
          <Combobox
            :label="__('Owner')"
            :options="ownerOptions"
            :placeholder="__('Leave as it is')"
            :empty-text="__('No one with a sales account')"
            :model-value="form.lead_owner || null"
            @update:model-value="(v: string | null) => (form.lead_owner = v || '')"
          />
          <div class="flex flex-col gap-1.5">
            <FormControl
              v-model="form.stage"
              type="select"
              :label="__('Stage')"
              :options="stageChoices"
            />
            <p class="text-p-xs text-ink-gray-6">
              {{
                __(
                  "{0} and {1} are set one lead at a time: each needs its own amount or proposal.",
                  CLOSED_WON,
                  PROPOSAL_SENT
                )
              }}
            </p>
          </div>
          <FormControl
            v-if="form.stage === CLOSED_LOST"
            v-model="form.lost_reason"
            class="sm:col-span-2"
            type="textarea"
            :rows="2"
            required
            :label="__('Why they were lost')"
            :placeholder="__('e.g. Went with another vendor')"
          />
          <FormControl
            v-model="form.source"
            type="select"
            :label="__('Source')"
            :options="clearable(options?.sources)"
          />
          <FormControl
            v-model="form.segment"
            type="select"
            :label="__('Segment')"
            :options="clearable(options?.segments)"
          />
          <FormControl
            v-model="form.city"
            type="text"
            maxlength="140"
            :label="__('City')"
            :placeholder="__('Leave as it is')"
          />
          <FormControl
            v-model="form.next_follow_up"
            type="date"
            :label="__('Next follow-up')"
          />
        </div>
      </section>

      <section
        class="flex flex-col gap-3"
        :aria-labelledby="`${formId}-category`"
      >
        <h3
          :id="`${formId}-category`"
          class="text-sm font-semibold text-ink-gray-8"
        >
          {{ __("Category") }}
        </h3>
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <LeadCategoryFields
            v-model:industry="form.industry"
            v-model:state="form.state"
            v-model:district="form.district"
            v-model:org-size="form.org_size"
            :options="options"
            :blank="__('Leave as it is')"
            :clearable="true"
          />
          <div v-if="productChoices.length > 2" class="flex flex-col gap-1.5">
            <FormControl
              v-model="form.product"
              type="select"
              :label="__('Product')"
              :options="productChoices"
            />
            <p class="text-p-xs text-ink-gray-6">
              {{
                __(
                  "A lead only takes a product of its own department; the others are listed as left out."
                )
              }}
            </p>
          </div>
        </div>
      </section>

      <div
        v-if="skipped.length"
        role="status"
        class="rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        {{
          __(
            "{0} leads were left out: {1}",
            String(skipped.length),
            skipped.map((s) => `${s.name} (${s.reason})`).join(", ")
          )
        }}
      </div>
      <div
        v-if="errorMessage"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ errorMessage }}</span>
      </div>
    </form>

    <template #actions="{ close }">
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Update {0} leads', leads.length.toLocaleString())"
          :loading="saving"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call, Combobox, Dialog, FormControl, toast } from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LeadCategoryFields from "./LeadCategoryFields.vue";
import {
  allProducts,
  CLEAR,
  CLOSED_LOST,
  CLOSED_WON,
  leadOptions,
  PROPOSAL_SENT,
  stageLabel,
  type LeadOptions,
} from "./leads";

const props = defineProps<{ open: boolean; leads: string[] }>();
const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "saved"): void;
}>();

const formId = `bulk-edit-${useId()}`;
const options = computed(() => leadOptions.data as LeadOptions | undefined);

const EMPTY_FORM = {
  lead_owner: "",
  stage: "",
  lost_reason: "",
  source: "",
  segment: "",
  city: "",
  next_follow_up: "",
  industry: "",
  state: "",
  district: "",
  org_size: "",
  product: "",
};
const form = reactive({ ...EMPTY_FORM });

const LEAVE = () => ({ label: __("Leave as it is"), value: "" });
function clearable(values: string[] | undefined) {
  return [
    LEAVE(),
    { label: __("Clear"), value: CLEAR },
    ...(values ?? []).map((v) => ({ label: v, value: v })),
  ];
}
const ownerOptions = computed(() =>
  (options.value?.owners ?? []).map((o) => ({
    label: o.full_name || o.email,
    value: o.email,
    description: o.full_name ? o.email : undefined,
  }))
);
// a lead or a stage is never emptied, so neither offers "Clear"
const stageChoices = computed(() => [
  LEAVE(),
  ...(options.value?.stages ?? [])
    .filter((s) => s.name !== CLOSED_WON && s.name !== PROPOSAL_SENT)
    .map((s) => ({ label: stageLabel(options.value, s.name), value: s.name })),
]);
// shown only where a department has products
const productChoices = computed(() => clearable(allProducts(options.value)));

const errorMessage = ref("");
const skipped = ref<{ name: string; reason: string }[]>([]);
const saving = ref(false);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    Object.assign(form, EMPTY_FORM);
    errorMessage.value = "";
    skipped.value = [];
  }
);

/** What the form sets: "" is left as it is, CLEAR empties the field on the ERP site. */
function values() {
  const picked = Object.fromEntries(
    Object.entries(form)
      .map(([k, v]) => [k, k === "city" ? v.trim() : v])
      .filter(([k, v]) => v && k !== "lost_reason")
      .map(([k, v]) => [k, v === CLEAR ? "" : v])
  );
  if (picked.stage === CLOSED_LOST)
    picked.lost_reason = form.lost_reason.trim();
  return picked;
}

function submit() {
  if (saving.value) return;
  const payload = values();
  if (!Object.keys(payload).length) {
    errorMessage.value = __("Choose at least one thing to change.");
    return;
  }
  if (payload.stage === CLOSED_LOST && !payload.lost_reason) {
    errorMessage.value = __("Say why the leads were lost.");
    return;
  }
  errorMessage.value = "";
  saving.value = true;
  call("helpdesk.api.leads.bulk_update_leads", {
    leads: props.leads,
    values: payload,
  })
    .then((result: { updated: number; skipped: typeof skipped.value }) => {
      toast.success(__("{0} leads updated", String(result.updated)));
      emit("saved");
      if (result.skipped?.length) skipped.value = result.skipped;
      else emit("update:open", false);
    })
    .catch((e: unknown) => {
      errorMessage.value = errorText(
        e,
        __("Couldn't update the leads. Check your connection and try again.")
      );
    })
    .finally(() => (saving.value = false));
}
</script>
