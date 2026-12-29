<template>
  <!-- the header buttons that take an applicant to a job offer (docs/hr-dashboard.md, "Hiring
       from an applicant"): schedule and open interviews, move one, make and open the offer -->
  <Button
    v-if="hiring.error"
    size="md"
    :label="__('Couldn\'t load the interviews. Retry')"
    @click="hiring.reload()"
  />
  <template v-else-if="hiring.data">
    <template v-if="doctype === 'Job Applicant'">
      <Button
        v-if="interviews.length === 1"
        size="md"
        :label="__('Open interview')"
        @click="openInterview(interviews[0].name)"
      />
      <Dropdown v-else-if="interviews.length" :options="interviewOptions">
        <Button size="md" :label="__('Open interview')">
          <template #suffix>
            <LucideChevronDown class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </Dropdown>
      <Button
        v-if="canSchedule"
        size="md"
        :variant="interviews.length ? 'subtle' : 'solid'"
        :label="__('Schedule interview')"
        @click="scheduling = true"
      />
    </template>
    <Button
      v-if="hiring.data.offer"
      size="md"
      :label="__('Open job offer')"
      @click="router.push(recordRoute('Job Offer', hiring.data.offer))"
    />
    <Button
      v-else-if="cleared"
      size="md"
      :variant="leadsWithOffer ? 'solid' : 'subtle'"
      :label="__('Create job offer')"
      @click="createOffer"
    />
  </template>
  <Button
    v-if="canReschedule"
    size="md"
    :label="__('Reschedule')"
    @click="rescheduling = true"
  />
  <Button
    v-if="doctype === 'Job Offer'"
    size="md"
    :label="__('Generate job offer')"
    @click="
      router.push({ name: 'HrJobOfferLetter', params: { name: doc.name } })
    "
  />
  <Button
    v-if="doctype === 'Job Offer' && isAccepted(doc)"
    size="md"
    :label="__('Generate appointment letter')"
    @click="
      router.push({ name: 'HrAppointmentLetter', params: { name: doc.name } })
    "
  />
  <HrOfferEmployeeButton v-if="doctype === 'Job Offer'" :doc="doc" />

  <HrScheduleInterviewDialog
    v-if="scheduling"
    v-model:open="scheduling"
    :applicant="doc"
    :interviews="interviews"
    @scheduled="hiring.reload()"
  />
  <HrRescheduleDialog
    v-if="rescheduling"
    v-model:open="rescheduling"
    :doc="doc"
    :fields="fields"
    :error="error"
    :save="save"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, createResource, dayjs, Dropdown } from "frappe-ui";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import LucideChevronDown from "~icons/lucide/chevron-down";
import HrOfferEmployeeButton from "./HrOfferEmployeeButton.vue";
import HrRescheduleDialog from "./HrRescheduleDialog.vue";
import HrScheduleInterviewDialog from "./HrScheduleInterviewDialog.vue";
import {
  isAccepted,
  recordRoute,
  timeText,
  type ApplicantInterview,
  type Doc,
  type RecordField,
} from "./hrRecord";

const props = defineProps<{
  doctype: string;
  /** the saved record: a Job Applicant, an Interview or a Job Offer */
  doc: Doc;
  fields: RecordField[];
  /** the person may change the record */
  editable: boolean;
  /** why the last save was refused */
  error: string;
  save: (values: Doc) => Promise<boolean>;
}>();

const router = useRouter();
const applicant = computed<string>(() =>
  props.doctype === "Job Applicant" ? props.doc.name : props.doc.job_applicant
);

const hiring = createResource({
  url: "helpdesk.api.hr_hiring.get_applicant_hiring",
  makeParams: () => ({ job_applicant: applicant.value }),
  // a Job Offer's page needs neither its interviews nor itself
  auto: props.doctype !== "Job Offer" && !!applicant.value,
});
const interviews = computed<ApplicantInterview[]>(
  () => hiring.data?.interviews ?? []
);
const interviewOptions = computed(() =>
  interviews.value.map((i) => ({
    label: [
      i.round,
      i.scheduled_on && dayjs(i.scheduled_on).format("D MMM YYYY"),
      i.from_time && timeText(i.from_time),
      i.status,
    ]
      .filter(Boolean)
      .join(" · "),
    onClick: () => openInterview(i.name),
  }))
);
function openInterview(name: string) {
  router.push(recordRoute("Interview", name));
}

// as on the ERP desk: none for an applicant already decided on
const scheduling = ref(false);
const canSchedule = computed(
  () => !["Accepted", "Rejected"].includes(props.doc.status)
);

const rescheduling = ref(false);
const canReschedule = computed(
  () =>
    props.doctype === "Interview" &&
    props.editable &&
    Number(props.doc.docstatus ?? 0) === 0 &&
    props.doc.status === "Pending"
);

const cleared = computed(() =>
  props.doctype === "Interview"
    ? props.doc.status === "Cleared"
    : props.doc.status !== "Rejected" &&
      interviews.value.some((i) => i.status === "Cleared")
);
// a cleared interview still in draft has Submit as its main button
const leadsWithOffer = computed(
  () =>
    props.doctype === "Job Applicant" || Number(props.doc.docstatus ?? 0) === 1
);
function createOffer() {
  router.push(
    recordRoute("Job Offer", "new", {
      from_doctype: "Job Applicant",
      from_name: applicant.value,
    })
  );
}
</script>
