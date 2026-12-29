<template>
  <!-- a job offer's letter (docs/hr-dashboard.md, "Hiring from an applicant"), laid out as the
       proposal pages: its details in cards on the left and, on the right, the letter as its PDF
       prints it, redrawn as they change -->
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <Button
          class="mr-2 shrink-0"
          variant="ghost"
          :label="__('Back')"
          :tooltip="__('Back')"
          @click="goBack()"
        >
          <template #icon>
            <LucideArrowLeft class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <nav
          class="flex min-w-0 items-center gap-1.5 text-lg-medium"
          :aria-label="__('Breadcrumb')"
        >
          <router-link
            :to="offer"
            class="hidden min-w-0 shrink truncate rounded text-ink-gray-6 sm:block hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
            >{{ doc.applicant_name || name }}</router-link
          >
          <LucideChevronRight
            class="hidden size-4 shrink-0 text-ink-gray-4 sm:block"
            aria-hidden="true"
          />
          <h1 class="truncate text-ink-gray-9 max-sm:sr-only">
            {{ __("Job offer letter") }}
          </h1>
        </nav>
      </template>
      <template v-if="answer" #right-header>
        <!-- on a phone the note below says it is ready, which leaves room for the buttons -->
        <Badge
          v-if="state && !(isMobileView && isDraft && kept.data?.ready)"
          :label="state.label"
          :theme="state.theme"
          variant="subtle"
          size="lg"
        />
        <Button
          v-if="open && changed"
          size="md"
          :label="__('Save changes')"
          :loading="saving.loading || savingText.loading"
          @click="saveChanges"
        />
        <!-- read-only while it is ready; a sent offer is submitted and stays so -->
        <Button
          v-if="kept.data && editable && isDraft"
          size="md"
          :variant="kept.data.ready ? 'subtle' : 'solid'"
          :label="kept.data.ready ? __('Reopen') : __('Mark ready')"
          :tooltip="
            kept.data.ready
              ? __('Change it again; mark it ready before sending')
              : changed
              ? __('Save your changes first')
              : needsDuties
              ? __('Add this job\'s duties to the letter first')
              : __('Lock it so it can be sent')
          "
          :disabled="changed || (needsDuties && !kept.data.ready)"
          :loading="marking.loading"
          @click="marking.submit()"
        />
        <Dropdown v-if="isMobileView" :options="moreActions" align="end">
          <Button size="md" :aria-label="__('More actions')">
            <template #icon>
              <LucideEllipsis class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
        <template v-else>
          <Button
            v-for="action in moreActions"
            :key="action.label"
            size="md"
            :label="action.label"
            :disabled="action.disabled"
            :tooltip="action.tooltip"
            @click="action.onClick"
          >
            <template #prefix>
              <component :is="action.icon" class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </template>
        <Button
          v-if="canSend && !(isMobileView && sent)"
          size="md"
          :variant="sent ? 'subtle' : 'solid'"
          :label="sent ? __('Send again') : __('Send email')"
          @click="sendOpen = true"
        >
          <template #prefix>
            <LucideSend class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <HrOfferEmployeeButton v-if="!changed" :doc="doc" />
      </template>
    </LayoutHeader>

    <div ref="pane" class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="load.error && !answer"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(load.error, __("Couldn't open {0}.", name)) }}
          <Button size="sm" :label="__('Retry')" @click="load.reload()" />
        </div>
        <div
          v-else-if="!form"
          class="grid grid-cols-1 gap-5 xl:grid-cols-2"
          aria-busy="true"
          :aria-label="__('Loading')"
        >
          <div class="h-96 animate-pulse rounded-xl bg-surface-gray-3" />
          <div class="h-96 animate-pulse rounded-xl bg-surface-gray-3" />
        </div>
        <div v-else class="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
          <div class="flex min-w-0 flex-col gap-4">
            <p
              v-if="error"
              class="rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{ error }}
            </p>
            <p
              v-if="!open"
              class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-7"
            >
              {{
                kept.data?.ready && editable
                  ? __("Ready to send. Reopen it to change anything.")
                  : __(
                      "This offer can't be changed; its letter can be downloaded."
                    )
              }}
            </p>
            <HrOfferAnswer :name="name" />
            <HrOfferEmails :name="name" />
            <section
              class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Letter')"
            >
              <FormControl
                :model-value="current"
                :disabled="!textOpen"
                type="select"
                :label="__('Letter')"
                :options="letterOptions"
                :description="
                  textOpen
                    ? __(
                        'Set by the designation and department. You can change it.'
                      )
                    : isDraft
                    ? __('Reopen the offer to change its letter.')
                    : __('It can\'t be changed once the offer is submitted.')
                "
                @update:model-value="picked = $event"
              />
              <router-link
                :to="{ name: 'HrLetterTemplates' }"
                class="mt-2 inline-block rounded text-p-sm text-brand-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >{{ __("Add or edit letters") }}</router-link
              >
            </section>
            <HrLetterText
              :key="current"
              :standard="standardText"
              :own="ownText"
              :editable="textOpen"
              :placeholders="letter.data?.placeholders ?? []"
              :needs-duties="needsDuties"
              :duties-note="
                __(
                  'Open Role & responsibilities and write this job\'s duties. The offer can\'t be marked ready without them.'
                )
              "
              @change="setText"
              @active="(index, top) => preview?.followSection(index, top)"
            />
            <!-- a click too: Safari doesn't focus a button that is clicked -->
            <HrRecordForm
              :answer="form"
              :doc="doc"
              :locked="!open"
              cards
              @focusin="preview?.follow($event)"
              @click="preview?.follow($event)"
            />
          </div>
          <HrLetterPreview
            ref="preview"
            :html="letter.data?.html"
            :error="letter.error"
            :title="__('Job offer letter')"
            :pane="pane"
            @retry="draw"
          />
        </div>
      </div>
    </div>
    <HrSendOfferDialog
      v-if="sendOpen"
      v-model:open="sendOpen"
      :name="name"
      :draft="kept.data.draft"
      :submits="isDraft"
      @sent="reload"
      @refused="reload"
    />
    <Dialog v-model:open="askOpen" :title="asked.title">
      <p class="text-p-base text-ink-gray-7">{{ asked.text }}</p>
      <p
        v-if="answering.error"
        class="mt-4 rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
        role="alert"
      >
        {{ errorText(answering.error, __("Couldn't change the job offer.")) }}
      </p>
      <template #actions>
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="askOpen = false" />
          <Button
            variant="solid"
            :theme="asking === 'Rejected' ? 'red' : 'gray'"
            :label="asked.title"
            :loading="answering.loading"
            @click="answering.submit().catch(() => {})"
          />
        </div>
      </template>
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useGoBack } from "@/composables/goBack";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useEventListener } from "@vueuse/core";
import {
  Badge,
  Button,
  createResource,
  Dialog,
  Dropdown,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref } from "vue";
import { onBeforeRouteLeave, useRouter } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideCheck from "~icons/lucide/check";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideDownload from "~icons/lucide/download";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucideFileText from "~icons/lucide/file-text";
import LucideSend from "~icons/lucide/send";
import LucideX from "~icons/lucide/x";
import HrLetterPreview from "./HrLetterPreview.vue";
import HrLetterText from "./HrLetterText.vue";
import HrOfferAnswer from "./HrOfferAnswer.vue";
import HrOfferEmails from "./HrOfferEmails.vue";
import HrOfferEmployeeButton from "./HrOfferEmployeeButton.vue";
import HrRecordForm from "./HrRecordForm.vue";
import HrSendOfferDialog from "./HrSendOfferDialog.vue";
import { offerLetter, offerLetters } from "./hrOffer";
import { isAccepted, recordRoute, stateOf } from "./hrRecord";
import { useHrLetter } from "./useHrLetter";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{ name: string }>();

const offer = recordRoute("Job Offer", props.name);
const router = useRouter();
const { goBack } = useGoBack(offer);
const { isMobileView } = useScreenSize();
const {
  answer,
  doc,
  error,
  load,
  saving,
  changed: formChanged,
  editable,
  save,
} = useHrRecord(() => ({ doctype: "Job Offer", name: props.name }));
load.fetch();

const kept = offerLetter(props.name);
const {
  edits,
  textChanged,
  picked,
  letter,
  current,
  standardText,
  ownText,
  needsDuties,
  setText,
  draw,
} = useHrLetter("helpdesk.api.hr_hiring.preview_job_offer", () => ({
  offer: answer.value && doc.value,
  letter: kept.data?.letter,
  texts: kept.data?.texts,
}));
const changed = computed(() => formChanged.value || textChanged.value);
const isDraft = computed(() => Number(doc.value.docstatus ?? 0) === 0);
/** it can be changed: not while it is ready to send; once sent, only its status */
const open = computed(
  () => editable.value && !(isDraft.value && kept.data?.ready)
);
/** the letter and its text can be changed: once sent, they stay as they went */
const textOpen = computed(() => open.value && isDraft.value);
const sent = computed(() => !!kept.data?.emails.length);
const sendOpen = ref(false);
const canSend = computed(
  () =>
    !!kept.data &&
    editable.value &&
    !changed.value &&
    (!isDraft.value || kept.data.ready) &&
    !["Accepted", "Rejected", "Cancelled"].includes(doc.value.status)
);
const marking = createResource({
  url: "helpdesk.api.hr_offer_email.set_offer_ready",
  makeParams: () => ({
    name: props.name,
    ready: !kept.data.ready,
    // the one just picked, also while its preview is still on its way
    letter: current.value,
  }),
  onSuccess: () => kept.reload(),
  onError(e: unknown) {
    error.value = errorText(e, __("Couldn't change the job offer."));
  },
});
/** the answer HR gives for the applicant, asked first */
const asking = ref<"Accepted" | "Rejected">("Accepted");
const askOpen = ref(false);
function ask(answer: typeof asking.value) {
  asking.value = answer;
  answering.error = null;
  askOpen.value = true;
}
const asked = computed(() =>
  asking.value === "Accepted"
    ? {
        title: __("Mark accepted"),
        done: __("{0} marked accepted", props.name),
        text: isDraft.value
          ? __(
              "Mark this offer accepted without emailing it? It is submitted on the ERP site, and the applicant is marked accepted too."
            )
          : __(
              "Mark this offer accepted? The applicant is marked accepted on the ERP site too."
            ),
      }
    : {
        title: __("Mark rejected"),
        done: __("{0} marked rejected", props.name),
        text: isDraft.value
          ? __(
              "Mark this offer rejected without emailing it? It is submitted on the ERP site, and the applicant is marked rejected too."
            )
          : __(
              "Mark this offer rejected? The applicant is marked rejected on the ERP site too, and can't answer it any more. No email is sent."
            ),
      }
);
const answering = createResource({
  url: "helpdesk.api.hr_offer_email.mark_answer",
  makeParams: () => ({
    name: props.name,
    accepted: asking.value === "Accepted",
  }),
  onSuccess() {
    askOpen.value = false;
    toast.success(asked.value.done);
    reload();
  },
  // it may have been submitted before the rest was refused
  onError: reload,
});
/** beside the main button; on a phone, in a menu */
const moreActions = computed(() => [
  {
    label: __("Download PDF"),
    icon: LucideDownload,
    disabled: changed.value,
    tooltip: changed.value ? __("Save your changes first") : undefined,
    onClick: download,
  },
  ...(canSend.value
    ? [
        {
          label: __("Mark accepted"),
          icon: LucideCheck,
          tooltip: __(
            "The applicant accepted by email, on a call or on a signed copy"
          ),
          onClick: () => ask("Accepted"),
        },
        {
          label: __("Mark rejected"),
          icon: LucideX,
          tooltip: __("The applicant said no, or the offer is withdrawn"),
          onClick: () => ask("Rejected"),
        },
      ]
    : []),
  ...(isAccepted(doc.value)
    ? [
        {
          label: __("Appointment letter"),
          icon: LucideFileText,
          onClick: () =>
            router.push({
              name: "HrAppointmentLetter",
              params: { name: props.name },
            }),
        },
      ]
    : []),
  ...(canSend.value && sent.value && isMobileView.value
    ? [
        {
          label: __("Send again"),
          icon: LucideSend,
          onClick: () => (sendOpen.value = true),
        },
      ]
    : []),
]);
function reload() {
  load.reload();
  kept.reload();
}

const state = computed(() => {
  if (!answer.value) return null;
  if (isDraft.value && kept.data?.ready)
    return { label: __("Ready to send"), theme: "blue" as const };
  // submitted, the answer says more than "Submitted"
  if (Number(doc.value.docstatus) === 1 && doc.value.status)
    return {
      label: __(doc.value.status),
      theme: ANSWER_THEMES[doc.value.status] ?? ("blue" as const),
    };
  return stateOf(answer.value, doc.value);
});

/**
 * The offer's form without its print settings and what follows them (HRMS ends the form with
 * those): the hub's letter uses its own letterhead.
 */
const form = computed(
  () =>
    answer.value && {
      ...answer.value,
      tabs: answer.value.tabs.map((tab) => {
        const print = tab.sections.findIndex((s) =>
          s.columns.flat().some((f) => f.fieldname === "letter_head")
        );
        return print < 0
          ? tab
          : { ...tab, sections: tab.sections.slice(0, print) };
      }),
    }
);

const ANSWER_THEMES: Record<string, "green" | "red"> = {
  Accepted: "green",
  Rejected: "red",
  Cancelled: "red",
};
const letters = offerLetters();
/** the letters in use, and the one this offer has even when it is turned off */
const letterOptions = computed(() =>
  (letters.data?.letters ?? [])
    .filter((l) => l.enabled || l.name === current.value)
    .map((l) => ({ label: l.label, value: l.name }))
);
const savingText = createResource({
  url: "helpdesk.api.hr_offer_email.save_offer_text",
  makeParams: () => ({
    name: props.name,
    letter: current.value,
    texts: JSON.stringify(edits.value),
  }),
  onError(e: unknown) {
    error.value = errorText(e, __("Couldn't save the letter's text."));
  },
});

const pane = ref<HTMLElement | null>(null);
const preview = ref<InstanceType<typeof HrLetterPreview> | null>(null);

async function saveChanges() {
  if (
    formChanged.value &&
    !(await save(Number(doc.value.docstatus ?? 0) === 1 ? "Update" : "Save"))
  )
    return;
  if (textChanged.value && !(await saveText())) return;
  toast.success(__("{0} saved", props.name));
}

async function saveText() {
  error.value = "";
  const saved = edits.value;
  try {
    await savingText.submit();
    await kept.reload();
  } catch {
    return false;
  }
  // what was typed while it was being saved is still to save
  if (edits.value === saved) edits.value = {};
  return true;
}

function download() {
  window.open(
    `/api/method/helpdesk.api.hr_hiring.job_offer_pdf?${new URLSearchParams({
      name: props.name,
      letter: letter.data?.letter ?? "",
    })}`,
    "_blank",
    "noopener"
  );
}

onBeforeRouteLeave(
  () =>
    !changed.value ||
    !open.value ||
    window.confirm(__("Leave without saving your changes?"))
);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
  if (changed.value && open.value) event.preventDefault();
});
</script>
