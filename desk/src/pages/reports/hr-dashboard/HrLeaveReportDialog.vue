<template>
  <!-- the Leave dashboard's Download leave report (docs/hr-dashboard.md, "Employee leave
       balance report"): its filters, then the PDF -->
  <Dialog v-model:open="open" :title="__('Download leave report')" size="2xl">
    <p class="text-p-sm text-ink-gray-6">
      {{
        __(
          "Each employee's leave entitlement and balance as a PDF. Leave a filter on All to include everyone."
        )
      }}
    </p>

    <div
      v-if="problem"
      class="mt-4 flex items-center justify-between gap-3 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ problem }}
      <Button size="sm" :label="__('Retry')" @click="choices.reload()" />
    </div>

    <div class="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
      <FormControl
        v-model="form.from_date"
        type="date"
        size="md"
        :label="__('From date')"
      />
      <FormControl
        v-model="form.to_date"
        type="date"
        size="md"
        :label="__('To date')"
      />
      <FormControl
        v-for="field in fields"
        :key="field.key"
        v-model="form[field.key]"
        type="select"
        size="md"
        :label="field.label"
        :options="field.options"
        :disabled="!data"
      />
    </div>
    <p v-if="periodError" class="mt-3 text-p-sm text-danger" role="alert">
      {{ periodError }}
    </p>

    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          :label="__('Download PDF')"
          :loading="choices.loading"
          :disabled="!data || !!periodError"
          @click="download"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, Dialog, FormControl } from "frappe-ui";
import { computed, reactive, watch } from "vue";

type Option = { label: string; value: string };
/** helpdesk.api.hr_leave_balance.get_filters; only `erp` when the site didn't answer. */
type Choices = {
  erp: { available: boolean; reason: string | null };
  employees: Option[];
  leave_types: string[];
  department_options: string[];
  branch_options: string[];
  designation_options: string[];
};

const open = defineModel<boolean>("open", { required: true });

const form = reactive({
  from_date: dayjs().startOf("year").format("YYYY-MM-DD"),
  to_date: dayjs().endOf("year").format("YYYY-MM-DD"),
  employee: "",
  department: "",
  branch: "",
  designation: "",
  leave_type: "",
  approval_status: "",
  leave_status: "",
});

const choices = createResource({
  url: "helpdesk.api.hr_leave_balance.get_filters",
});
const data = computed(() => {
  const answer = choices.data as Choices | undefined;
  return answer?.erp.available ? answer : null;
});
const problem = computed(() => {
  if (choices.loading) return "";
  if (choices.error)
    return errorText(choices.error, __("Couldn't load the filters."));
  const erp = (choices.data as Choices | undefined)?.erp;
  return erp && !erp.available
    ? __(
        "The leave report comes from the ERP site, which didn't answer: {0}",
        erp.reason ?? ""
      )
    : "";
});
watch(open, (now) => {
  if (now && !data.value) choices.reload();
});

const withAll = (options: Option[]) => [
  { label: __("All"), value: "" },
  ...options,
];
const named = (values: string[] = []) =>
  withAll(values.map((value) => ({ label: value, value })));
const fields = computed(() => [
  {
    key: "employee" as const,
    label: __("Employee"),
    options: withAll(data.value?.employees ?? []),
  },
  {
    key: "department" as const,
    label: __("Department"),
    options: named(data.value?.department_options),
  },
  {
    key: "branch" as const,
    label: __("Branch"),
    options: named(data.value?.branch_options),
  },
  {
    key: "designation" as const,
    label: __("Designation"),
    options: named(data.value?.designation_options),
  },
  {
    key: "leave_type" as const,
    label: __("Leave type"),
    options: named(data.value?.leave_types),
  },
  {
    key: "approval_status" as const,
    label: __("Approval status"),
    options: withAll([
      { label: __("Waiting for approval"), value: "Open" },
      { label: __("Approved"), value: "Approved" },
      { label: __("Rejected"), value: "Rejected" },
    ]),
  },
  {
    key: "leave_status" as const,
    label: __("Leave status"),
    options: withAll([
      { label: __("Upcoming"), value: "Upcoming" },
      { label: __("On leave now"), value: "On leave" },
      { label: __("Completed"), value: "Completed" },
    ]),
  },
]);

// the server's own rules (hr_leave_balance.read_period), said before the download opens
const periodError = computed(() => {
  const { from_date, to_date } = form;
  if (!from_date || !to_date || to_date < from_date)
    return __("Pick a start date and an end date on or after it.");
  if (dayjs(to_date).diff(from_date, "day") > 366)
    return __("Pick a period of at most a year.");
  if (from_date > dayjs().format("YYYY-MM-DD"))
    return __("Pick a start date that isn't after today.");
  return "";
});

function download() {
  const params = new URLSearchParams(
    Object.entries(form).filter(([, value]) => value)
  );
  window.open(
    `/api/method/helpdesk.api.hr_leave_balance.export_report?${params}`,
    "_blank"
  );
  open.value = false;
}
</script>
