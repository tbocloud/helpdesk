<template>
  <Dialog
    :open="open"
    :title="__('New lead')"
    size="xl"
    @update:open="(value: boolean) => emit('update:open', value)"
  >
    <!-- the ERP site can't be reached, or won't make leads for this person: say why at once -->
    <TaskyState
      v-if="leadForm.error"
      error
      :icon="LucideCircleAlert"
      :title="__('Can\'t create a lead')"
      :message="
        errorText(leadForm.error, __('Check your connection and try again.'))
      "
    >
      <Button :label="__('Try again')" @click="leadForm.reload()" />
    </TaskyState>

    <div
      v-else-if="!leadForm.data"
      class="h-64 animate-pulse rounded-xl bg-surface-gray-2"
      aria-busy="true"
      :aria-label="__('Loading')"
    />

    <form
      v-else
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="submit(false)"
    >
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <FormControl
          v-model="form.lead_name"
          :label="__('Contact name')"
          maxlength="140"
          required
          autocomplete="off"
        />
        <FormControl
          v-model="form.company_name"
          :label="__('Company')"
          maxlength="140"
          autocomplete="off"
        />
        <FormControl
          v-model="form.email_id"
          type="email"
          :label="__('Email')"
          autocomplete="off"
        />
        <FormControl
          v-model="form.mobile_no"
          type="tel"
          :label="__('Mobile')"
          autocomplete="off"
        />
        <FormControl
          v-model="form.source"
          type="select"
          :label="__('Source')"
          :options="choices(options.sources)"
        />
        <FormControl
          v-model="form.segment"
          type="select"
          :label="__('Segment')"
          :options="choices(options.segments)"
        />
        <FormControl
          v-model="form.territory"
          type="select"
          :label="__('Territory')"
          :options="choices(options.territories)"
        />
        <FormControl
          v-model="form.industry"
          type="select"
          :label="__('Industry')"
          :options="choices(options.industries)"
        />
        <FormControl
          v-if="options.departments?.length"
          v-model="form.tbo_department"
          type="select"
          :label="__('Department')"
          :options="choices(options.departments)"
        />
        <FormControl
          v-model="form.lead_owner"
          type="select"
          :label="__('Owner')"
          :options="ownerChoices"
          :description="
            __(
              'Leave empty and the lead is yours; in a round-robin department, its next member gets it. The owner sees this check in Health checks.'
            )
          "
        />
        <FormControl
          v-model="form.next_follow_up"
          type="date"
          :label="__('Next follow-up')"
        />
      </div>

      <FormControl
        v-model="form.remarks"
        type="textarea"
        :rows="5"
        :label="__('Remarks')"
        :description="__('Added to the lead as its first note.')"
      />

      <div
        v-if="duplicate"
        role="alert"
        class="flex flex-col gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-9"
      >
        <span>{{ duplicate }}</span>
        <span class="text-ink-gray-7">{{
          __(
            "Create a new lead anyway, or close this and link that lead by its ID."
          )
        }}</span>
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
          v-if="duplicate"
          variant="solid"
          theme="red"
          :label="__('Create anyway')"
          :loading="saving"
          @click="submit(true)"
        />
        <Button
          v-else
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Create lead')"
          :loading="saving"
          :disabled="!leadForm.data"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dialog,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import {
  choices,
  HEALTH_CHECKS_API,
  type HealthCheckLeadForm,
} from "./healthChecks";

const props = defineProps<{
  open: boolean;
  /** the Business Health Check the lead is made from */
  name: string;
}>();
const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "created", lead: string): void;
}>();

const FIELDS = [
  "lead_name",
  "company_name",
  "email_id",
  "mobile_no",
  "source",
  "segment",
  "territory",
  "industry",
  "tbo_department",
  "lead_owner",
  "next_follow_up",
  "remarks",
] as const;
type Field = typeof FIELDS[number];

const formId = `health-check-lead-${useId()}`;
const form = reactive(
  Object.fromEntries(FIELDS.map((field) => [field, ""])) as Record<
    Field,
    string
  >
);
const saving = ref(false);
const errorMessage = ref("");
// the ERP site's "possible duplicate" message: creating needs a second, explicit click
const duplicate = ref("");

const leadForm = createResource<HealthCheckLeadForm>({
  url: HEALTH_CHECKS_API.leadForm,
  makeParams: () => ({ name: props.name }),
  onSuccess(data: HealthCheckLeadForm) {
    // the check's details, filled in; the person changes anything before creating
    for (const field of FIELDS) form[field] = data.values?.[field] || "";
  },
});
const options = computed(() => leadForm.data?.options || {});
const ownerChoices = computed(() => [
  { label: __("You (or the department's turn)"), value: "" },
  ...(options.value.owners || [])
    .filter((owner) => owner?.email)
    .map((owner) => ({
      label: owner.full_name
        ? `${owner.full_name} (${owner.email})`
        : owner.email,
      value: owner.email,
    })),
]);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    errorMessage.value = "";
    duplicate.value = "";
    leadForm.reload();
  },
  { immediate: true }
);

function submit(allowDuplicate: boolean) {
  if (saving.value) return;
  if (!form.lead_name.trim() && !form.company_name.trim()) {
    errorMessage.value = __("Give the lead a contact name or a company.");
    return;
  }
  errorMessage.value = "";
  saving.value = true;
  call(HEALTH_CHECKS_API.createLead, {
    name: props.name,
    data: { ...form },
    allow_duplicate: allowDuplicate ? 1 : 0,
  })
    .then(
      (result: {
        duplicate?: string;
        lead?: string;
        lead_name?: string;
        noted?: boolean;
      }) => {
        if (result?.duplicate) {
          duplicate.value = result.duplicate;
          return;
        }
        toast.success(
          __("Lead {0} created", result?.lead_name || result?.lead || "")
        );
        if (result && result.noted === false) {
          toast.warning(
            __(
              "The remarks couldn't be added to the lead. Add them as a note on the lead."
            )
          );
        }
        emit("created", result?.lead || "");
        emit("update:open", false);
      }
    )
    .catch((e: unknown) => {
      errorMessage.value = errorText(e, __("Couldn't create the lead."));
    })
    .finally(() => (saving.value = false));
}
</script>
