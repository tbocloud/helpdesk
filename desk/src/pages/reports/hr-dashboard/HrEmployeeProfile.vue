<template>
  <!-- an employee at a glance, in place of the profile HRMS draws only on the desk: their
       photo, job and contact details; each is changed on the form's other tabs -->
  <div class="flex flex-col gap-6">
    <HrAttachField
      v-if="photo"
      :model-value="doc.image ?? null"
      :label="__('Photo')"
      :fieldtype="photo.fieldtype"
      :fieldname="photo.fieldname"
      :doctype="answer.doctype"
      :name="doc.name"
      :locked="locked || isLocked(photo, doc, Number(doc.docstatus ?? 0))"
      @update:model-value="emit('set', doc, photo, $event)"
    />
    <section
      v-for="group in groups"
      :key="group.title"
      class="flex flex-col gap-3"
    >
      <h2 class="text-base font-semibold text-ink-gray-9">{{ group.title }}</h2>
      <dl
        class="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-3"
      >
        <div
          v-for="fact in group.facts"
          :key="fact.label"
          class="flex min-w-0 flex-col gap-1"
        >
          <dt class="text-xs text-ink-gray-5">{{ fact.label }}</dt>
          <dd class="break-words text-base text-ink-gray-9">
            {{ fact.value }}
          </dd>
        </div>
      </dl>
    </section>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { createResource } from "frappe-ui";
import { computed, watch } from "vue";
import HrAttachField from "./HrAttachField.vue";
import {
  isLocked,
  valueText,
  type Doc,
  type RecordAnswer,
  type RecordField,
} from "./hrRecord";

const props = defineProps<{
  answer: RecordAnswer;
  doc: Doc;
  locked?: boolean;
}>();
const emit = defineEmits<{
  (e: "set", into: Doc, field: RecordField, value: unknown): void;
}>();

const JOB_FIELDS = [
  "status",
  "designation",
  "department",
  "reports_to",
  "branch",
  "date_of_joining",
  "employment_type",
  "grade",
  "default_shift",
  "holiday_list",
  "notice_number_of_days",
];
const CONTACT_FIELDS = [
  "cell_number",
  "company_email",
  "personal_email",
  "date_of_birth",
];

// only the fields the ERP site lays out for this person: what they may read
const fields = computed(
  () =>
    new Map(
      props.answer.tabs
        .flatMap((t) => t.sections.flatMap((s) => s.columns.flat()))
        .map((f) => [f.fieldname, f])
    )
);
// not there with an older TBO Smart, which can't save it
const photo = computed(() => fields.value.get("image"));

// Reports to holds an employee's ID; the profile names them
const manager = createResource({
  url: "helpdesk.api.hr_actions.get_hr_link_values",
  makeParams: () => ({
    doctype: "Employee",
    name: props.doc.reports_to,
    fields: JSON.stringify(["name", "employee_name"]),
  }),
});
watch(
  () => props.doc.reports_to,
  (id) => id && manager.fetch(),
  { immediate: true }
);

function facts(names: string[]) {
  return names.flatMap((name) => {
    const field = fields.value.get(name);
    if (!field) return [];
    const value = props.doc[name];
    const named =
      name === "reports_to" && value && manager.data?.name === value
        ? manager.data.employee_name
        : null;
    return [
      { label: field.label ?? name, value: named || valueText(field, value) },
    ];
  });
}

const groups = computed(() =>
  [
    {
      title: __("Job details"),
      facts: [
        { label: __("Employee ID"), value: props.doc.name },
        ...facts(JOB_FIELDS),
      ],
    },
    { title: __("Contact"), facts: facts(CONTACT_FIELDS) },
  ].filter((g) => g.facts.length)
);
</script>
