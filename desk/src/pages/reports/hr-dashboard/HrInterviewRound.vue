<template>
  <!-- one interview being scheduled: its round, date, times and interviewers, with what the
       round expects as set up on the ERP site -->
  <section
    class="flex flex-col gap-4 rounded-lg border border-outline-gray-2 p-4"
    :aria-labelledby="headingId"
  >
    <div class="flex min-h-7 items-center justify-between gap-2">
      <h3 :id="headingId" class="text-base-medium text-ink-gray-9">
        {{ __("Round {0}", String(number)) }}
      </h3>
      <Button
        v-if="removable"
        size="sm"
        variant="ghost"
        :label="__('Remove')"
        :aria-label="__('Remove round {0}', String(number))"
        @click="emit('remove')"
      />
    </div>

    <div
      v-if="load.loading && !answer"
      class="h-28 animate-pulse rounded bg-surface-gray-3"
      aria-busy="true"
      :aria-label="__('Loading')"
    />
    <div
      v-else-if="load.error && !answer"
      class="flex items-center justify-between gap-3 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(load.error, __("Couldn't open the form.")) }}
      <Button size="sm" :label="__('Retry')" @click="start" />
    </div>
    <template v-else-if="answer">
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <HrRecordField
          v-for="field in asked.filter((f) => isShown(f, doc))"
          :key="field.fieldname"
          :model-value="doc[field.fieldname]"
          :field="field"
          :doc="doc"
          doctype="Interview"
          :required="isRequired(field, doc)"
          :filters="linkFilters(field, doc)"
          @update:model-value="set(field, $event)"
          @create="creating = true"
        />
      </div>

      <p v-if="details.loading" class="text-p-sm text-ink-gray-6" role="status">
        {{ __("Reading the round's details…") }}
      </p>
      <p
        v-else-if="details.error"
        class="text-p-sm text-ink-gray-7"
        role="status"
      >
        {{
          __(
            "Couldn't read this round's details. You can still schedule it; add its interviewers below."
          )
        }}
      </p>
      <dl
        v-else-if="facts.length"
        class="grid grid-cols-1 gap-x-4 gap-y-2 rounded-lg bg-surface-gray-1 px-3 py-2.5 text-p-sm sm:grid-cols-[10rem_minmax(0,1fr)]"
      >
        <template v-for="fact in facts" :key="fact.label">
          <dt class="text-ink-gray-6">{{ fact.label }}</dt>
          <dd class="whitespace-pre-line break-words text-ink-gray-8">
            {{ fact.value }}
          </dd>
        </template>
      </dl>

      <HrRecordTable
        v-if="interviewers"
        :label="__('Interviewers')"
        required
        :rows="doc[interviewers.fieldname] ?? []"
        :fields="answer.children[interviewers.options ?? ''] ?? []"
        :parent="doc"
        doctype="Interview"
        :docstatus="0"
        @change="(row, field, value) => (row[field.fieldname] = value)"
        @add="(row) => setInterviewers([...interviewerRows(), row])"
        @remove="
          (index) =>
            setInterviewers(interviewerRows().filter((_, i) => i !== index))
        "
      />
      <HrRecordField
        v-if="notes"
        v-model="doc[notes.fieldname]"
        :field="notes"
        :doc="doc"
        doctype="Interview"
      />
      <p
        v-if="problem || error"
        class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
        role="alert"
      >
        {{ problem || error }}
      </p>

      <HrRecordDialog
        v-if="creating"
        v-model:open="creating"
        :doctype="roundField!.options!"
        @created="(name) => set(roundField!, name)"
      />
    </template>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource } from "frappe-ui";
import { computed, ref, useId } from "vue";
import HrRecordDialog from "./HrRecordDialog.vue";
import HrRecordField from "./HrRecordField.vue";
import HrRecordTable from "./HrRecordTable.vue";
import {
  INTERVIEW_PLACE,
  INTERVIEW_TIMES,
  isRequired,
  isShown,
  linkFilters,
  timesProblem,
  valueText,
  type Doc,
  type RecordAnswer,
  type RecordField,
} from "./hrRecord";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{
  number: number;
  /** the Job Applicant */
  applicant: Doc;
  /** rounds the applicant already has, or is being given beside this one */
  taken: string[];
  removable: boolean;
}>();
/** the round picked, for the other rounds not to repeat it */
const round = defineModel<string>("round", { required: true });
const emit = defineEmits<{ (e: "remove"): void }>();

const headingId = `hr-round-${useId()}`;
const { answer, doc, error, fields, load, missing, save } = useHrRecord(() => ({
  doctype: "Interview",
}));

async function start() {
  await load.fetch();
  doc.value.job_applicant = props.applicant.name;
}
// a refusal shows in place
start().catch(() => {});

// HRMS 16 calls the round interview_type, older ones interview_round
const roundField = computed(() =>
  fields.value.find((f) =>
    ["interview_type", "interview_round"].includes(f.fieldname)
  )
);
/** the round, the date and times, online or offline, then anything else the ERP site requires */
const asked = computed(() => {
  const first = [
    roundField.value?.fieldname,
    ...INTERVIEW_TIMES,
    ...INTERVIEW_PLACE,
  ];
  const known = first.flatMap(
    (name) => fields.value.find((f) => f.fieldname === name) ?? []
  );
  const others = fields.value.filter(
    (f) =>
      f.reqd &&
      !f.read_only &&
      f.fieldtype !== "Table" &&
      !["job_applicant", "status", ...first].includes(f.fieldname)
  );
  return [...known, ...others];
});
const interviewers = computed(() =>
  fields.value.find((f) => f.fieldname === "interview_details")
);
const notes = computed(() => {
  const field = fields.value.find((f) => f.fieldname === "interview_summary");
  // HRMS gives it no label, only its section's
  return field && { ...field, label: field.label ?? __("Notes") };
});

function interviewerRows(): Doc[] {
  return doc.value[interviewers.value!.fieldname] ?? [];
}
function setInterviewers(rows: Doc[]) {
  doc.value[interviewers.value!.fieldname] = rows;
}

// what the round is about, from its own record on the ERP site
const details = createResource({
  url: "helpdesk.api.hr_actions.get_hr_doc",
  onSuccess(data: RecordAnswer) {
    // the person picked another while this was on its way
    if (data.doc.name !== round.value || !interviewers.value) return;
    setInterviewers(
      (data.doc.interviewers ?? []).map((i: Doc) => ({ interviewer: i.user }))
    );
  },
});
const about = computed<Doc>(() =>
  round.value && details.data?.doc.name === round.value ? details.data.doc : {}
);
const facts = computed(() => {
  const d = about.value;
  const rating = { fieldtype: "Rating", options: null } as RecordField;
  return [
    { label: __("Type"), value: d.interview_type },
    { label: __("For designation"), value: d.designation },
    {
      label: __("Expected skills"),
      value: (d.expected_skill_set ?? [])
        .map((s: Doc) => s.skill)
        .filter(Boolean)
        .join(", "),
    },
    {
      label: __("Expected rating"),
      value:
        d.expected_average_rating &&
        valueText(rating, d.expected_average_rating),
    },
    { label: __("Description"), value: d.description },
  ].filter((fact) => fact.value);
});

function set(field: RecordField, value: unknown) {
  doc.value[field.fieldname] = value;
  if (field !== roundField.value) return;
  round.value = String(value ?? "");
  if (!value) return;
  if (details.loading) details.abort();
  details.submit({ doctype: field.options, name: value }).catch(() => {});
}

const creating = ref(false);

/** the person tried to schedule it, so what is missing is said until it is filled in */
const checked = ref(false);
/** what HRMS would refuse, said before it is asked */
const problem = computed(() => {
  if (round.value && props.taken.includes(round.value))
    return __("{0} already has a {1} interview.", applicantName(), round.value);
  const wanted = about.value.designation;
  if (wanted && wanted !== props.applicant.designation)
    return __(
      "This round is only for {0}; {1} applied as {2}.",
      wanted,
      applicantName(),
      props.applicant.designation || __("no designation")
    );
  const times = timesProblem(doc.value.from_time, doc.value.to_time);
  if (times || !checked.value) return times;
  if (missing.value.length)
    return __("Fill in {0} first.", missing.value.join(", "));
  // HRMS itself doesn't ask who holds it
  return interviewers.value && !interviewerRows().some((i) => i.interviewer)
    ? __("Add at least one interviewer.")
    : "";
});
function applicantName() {
  return props.applicant.applicant_name || props.applicant.name;
}

defineExpose({
  number: computed(() => props.number),
  /** whether it can be saved; says what is missing when it can't */
  check() {
    checked.value = true;
    return !!answer.value && !problem.value;
  },
  save: async () => !!(await save("Save")),
});
</script>
