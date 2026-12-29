<template>
  <!-- the appointment letter of an accepted job offer (docs/hr-dashboard.md, "The appointment
       letter"), laid out as the offer's own: its text on the left and, on the right, the letter
       as its PDF prints it, redrawn as they change -->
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
            {{ __("Appointment letter") }}
          </h1>
        </nav>
      </template>
      <template v-if="ready" #right-header>
        <Button
          v-if="open && changed"
          size="md"
          :label="__('Save changes')"
          :loading="saving.loading"
          @click="saveChanges"
        />
        <Button
          size="md"
          :label="__('Download PDF')"
          :disabled="changed"
          :tooltip="changed ? __('Save your changes first') : undefined"
          @click="download"
        >
          <template #prefix>
            <LucideDownload class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <Button
          v-if="open"
          size="md"
          :variant="sent ? 'subtle' : 'solid'"
          :label="sent ? __('Send again') : __('Send email')"
          :disabled="!!heldUp"
          :tooltip="heldUp || undefined"
          @click="sendOpen = true"
        >
          <template #prefix>
            <LucideSend class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div ref="pane" class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="failed"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(failed, __("Couldn't open {0}.", name)) }}
          <Button size="sm" :label="__('Retry')" @click="reload" />
        </div>
        <div
          v-else-if="!ready"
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
              v-if="saving.error"
              class="rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{ errorText(saving.error, __("Couldn't save the letter.")) }}
            </p>
            <p
              v-if="!open"
              class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-7"
            >
              {{
                isAccepted(doc)
                  ? __(
                      "You can't change this job offer on the ERP site, so its appointment letter can only be downloaded."
                    )
                  : __(
                      "The appointment letter can be changed and sent once the job offer is accepted."
                    )
              }}
            </p>
            <HrOfferEmails :name="name" :appointment="kept.data.emails" />
            <section
              class="grid grid-cols-1 gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4 sm:grid-cols-2 md:p-5"
              :aria-label="__('Letter')"
            >
              <FormControl
                :model-value="current"
                :disabled="!open"
                type="select"
                :label="__('Letter')"
                :options="LETTERS"
                :description="__('Set by the designation. You can change it.')"
                @update:model-value="picked = $event"
              />
              <div
                data-field="date_of_joining"
                @focusin="preview?.follow($event)"
              >
                <FormControl
                  :model-value="joining"
                  :disabled="!open"
                  type="date"
                  :label="__('Date of joining')"
                  :description="__('For this letter; the offer keeps its own.')"
                  @update:model-value="joiningTyped = $event ?? ''"
                />
              </div>
            </section>
            <HrLetterText
              :key="current"
              :standard="standardText"
              :own="ownText"
              :editable="open"
              :placeholders="letter.data?.placeholders ?? []"
              :needs-duties="needsDuties"
              :duties-note="
                __(
                  'Open Role & responsibilities and write this job\'s duties. The letter can\'t be sent without them.'
                )
              "
              @change="setText"
              @active="(index, top) => preview?.followSection(index, top)"
            />
          </div>
          <HrLetterPreview
            ref="preview"
            :html="letter.data?.html"
            :error="letter.error"
            :title="__('Appointment letter')"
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
      kind="appointment"
      @sent="
        kept.reload();
        draw();
      "
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useGoBack } from "@/composables/goBack";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useEventListener } from "@vueuse/core";
import { Button, createResource, FormControl, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideDownload from "~icons/lucide/download";
import LucideSend from "~icons/lucide/send";
import HrLetterPreview from "./HrLetterPreview.vue";
import HrLetterText from "./HrLetterText.vue";
import HrOfferEmails from "./HrOfferEmails.vue";
import HrSendOfferDialog from "./HrSendOfferDialog.vue";
import type { AppointmentLetter } from "./hrOffer";
import { isAccepted, recordRoute } from "./hrRecord";
import { useHrLetter } from "./useHrLetter";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{ name: string }>();

const LETTERS = [
  { label: __("Standard"), value: "standard" },
  { label: __("Accountant"), value: "accountant" },
  { label: __("Content Writer"), value: "content_writer" },
  { label: __("Digital Marketer"), value: "digital_marketer" },
  { label: __("ERP Consultant"), value: "erp_consultant" },
  { label: __("Frappe Developer"), value: "frappe_developer" },
  { label: __("Graphic Designer"), value: "graphic_designer" },
  { label: __("Project Coordinator"), value: "project_coordinator" },
  { label: __("Videographer & Editor"), value: "videographer_editor" },
];

const offer = recordRoute("Job Offer", props.name);
const { goBack } = useGoBack(offer);
const { answer, doc, load, editable } = useHrRecord(() => ({
  doctype: "Job Offer",
  name: props.name,
}));
load.fetch();
const kept = createResource<AppointmentLetter>({
  url: "helpdesk.api.hr_appointment.get_appointment_letter",
  params: { name: props.name },
  auto: true,
});
const ready = computed(() => !!answer.value && !!kept.data);
const failed = computed(
  () => (!answer.value && load.error) || (!kept.data && kept.error)
);
function reload() {
  load.reload();
  kept.reload();
}

/** it can be changed and sent, as often as HR wants */
const open = computed(() => editable.value && isAccepted(doc.value));
/** the date of joining as typed here and not saved yet */
const joiningTyped = ref<string | null>(null);
const joining = computed<string>(
  () => joiningTyped.value ?? kept.data?.joining_date ?? ""
);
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
} = useHrLetter(
  "helpdesk.api.hr_appointment.preview_appointment_letter",
  () => ({
    offer: ready.value
      ? { ...doc.value, date_of_joining: joining.value }
      : null,
    letter: kept.data?.letter,
    texts: kept.data?.texts,
  })
);
const changed = computed(
  () =>
    textChanged.value ||
    joining.value !== (kept.data?.joining_date ?? "") ||
    (!!picked.value && picked.value !== kept.data?.letter)
);

const sent = computed(() => !!kept.data?.emails.length);
const sendOpen = ref(false);
/** why it can't be sent yet */
const heldUp = computed(() => {
  if (changed.value) return __("Save your changes first");
  if (needsDuties.value) return __("Add this job's duties to the letter first");
  return joining.value ? "" : __("Add the date of joining first");
});

const pane = ref<HTMLElement | null>(null);
const preview = ref<InstanceType<typeof HrLetterPreview> | null>(null);

const saving = createResource({
  url: "helpdesk.api.hr_appointment.save_appointment_letter",
  makeParams: () => ({
    name: props.name,
    letter: current.value,
    texts: JSON.stringify(edits.value),
    joining_date: joining.value || undefined,
  }),
});
async function saveChanges() {
  const saved = { edits: edits.value, joining: joiningTyped.value };
  try {
    await saving.submit();
    await kept.reload();
  } catch {
    return;
  }
  // what was typed while it was being saved is still to save
  if (edits.value === saved.edits) edits.value = {};
  if (joiningTyped.value === saved.joining) joiningTyped.value = null;
  toast.success(__("Appointment letter saved"));
}

function download() {
  window.open(
    `/api/method/helpdesk.api.hr_appointment.appointment_letter_pdf?${new URLSearchParams(
      { name: props.name }
    )}`,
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
