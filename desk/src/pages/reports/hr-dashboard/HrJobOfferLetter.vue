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
                :options="LETTERS"
                :description="
                  __(
                    'Set by the designation and department. You can change it.'
                  )
                "
                @update:model-value="picked = $event"
              />
            </section>
            <section
              v-if="standardText.length"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Letter text')"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <p class="text-p-sm text-ink-gray-7">
                  {{
                    __(
                      "Open a section to change the letter's text. It changes for this offer only."
                    )
                  }}
                </p>
                <Button
                  v-if="textOpen && ownText"
                  size="sm"
                  variant="ghost"
                  :label="__('Reset all')"
                  :tooltip="
                    __('Put the whole letter back to the standard text')
                  "
                  @click="setText(standardText)"
                />
              </div>
              <p
                v-if="textOpen && needsDuties"
                class="flex items-start gap-2 text-p-sm text-warning"
                role="status"
              >
                <LucideTriangleAlert
                  class="mt-0.5 size-4 shrink-0"
                  aria-hidden="true"
                />
                {{
                  __(
                    "Open Role & responsibilities and write this job's duties. The offer can't be marked ready without them."
                  )
                }}
              </p>
              <ProposalBlocks
                :key="current"
                :sections="sections"
                :editable="textOpen"
                :guidance="{}"
                :section-types="['Custom']"
                :hint="textHint"
                :reset-label="__('Reset to the standard text')"
                collapsed
                @update:sections="setText"
                @regenerate="resetSection"
                @active="followSection"
              />
            </section>
            <!-- a click too: Safari doesn't focus a button that is clicked -->
            <HrRecordForm
              :answer="form"
              :doc="doc"
              :locked="!open"
              cards
              @focusin="follow"
              @click="follow"
            />
          </div>
          <section
            class="flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base transition-[top] duration-300 motion-reduce:transition-none xl:sticky"
            :style="{ top: `${stickAt}px` }"
            :aria-label="__('Letter preview')"
          >
            <div
              v-if="letter.error"
              class="flex items-center justify-between gap-3 bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{ errorText(letter.error, __("Couldn't draw the letter.")) }}
              <Button size="sm" :label="__('Retry')" @click="draw" />
            </div>
            <div
              v-if="!letter.data && !letter.error"
              class="h-96 animate-pulse bg-surface-gray-3"
              aria-busy="true"
              :aria-label="__('Loading')"
            />
            <!-- a sandbox runs nothing (same origin only lets this page measure and tint it) and
                 keeps the app's styles out; paper is white in dark too.
                 A new frame each time: a changed srcdoc would add to the history Back goes through -->
            <iframe
              v-if="letter.data"
              ref="frame"
              :key="page"
              :title="__('Job offer letter')"
              sandbox="allow-same-origin"
              :srcdoc="page"
              class="w-full bg-white"
              :style="{ height: frameHeight ? `${frameHeight}px` : '80vh' }"
              @load="drawn"
            />
          </section>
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
import ProposalBlocks from "@/pages/leads/ProposalBlocks.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  useElementSize,
  useEventListener,
  useResizeObserver,
  watchDebounced,
} from "@vueuse/core";
import {
  Badge,
  Button,
  createResource,
  Dialog,
  Dropdown,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, nextTick, ref } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideCheck from "~icons/lucide/check";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideDownload from "~icons/lucide/download";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucideSend from "~icons/lucide/send";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideX from "~icons/lucide/x";
import HrOfferAnswer from "./HrOfferAnswer.vue";
import HrOfferEmails from "./HrOfferEmails.vue";
import HrOfferEmployeeButton from "./HrOfferEmployeeButton.vue";
import HrRecordForm from "./HrRecordForm.vue";
import HrSendOfferDialog from "./HrSendOfferDialog.vue";
import { offerLetter, type LetterSection } from "./hrOffer";
import { recordRoute, stateOf } from "./hrRecord";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{ name: string }>();

const offer = recordRoute("Job Offer", props.name);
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
/** the letters' text changed here and not saved yet, by letter */
const edits = ref<Record<string, LetterSection[]>>({});
const textChanged = computed(() => Object.keys(edits.value).length > 0);
const changed = computed(() => formChanged.value || textChanged.value);

const kept = offerLetter(props.name);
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
const LETTERS = [
  { label: __("Standard"), value: "standard" },
  { label: __("Accounts"), value: "accounts" },
  { label: __("Sales"), value: "sales" },
];
/** the letter picked by hand, else the one it was marked ready with; the hub picks by role */
const picked = ref("");
const chosen = computed(() => picked.value || kept.data?.letter || "");
const letter = createResource({
  url: "helpdesk.api.hr_hiring.preview_job_offer",
  makeParams: () => ({
    doc: JSON.stringify(doc.value),
    letter: chosen.value || undefined,
    texts: JSON.stringify(texts.value),
  }),
});
const current = computed<string>(
  () => chosen.value || letter.data?.letter || ""
);

/** HR's own text, saved or not, by letter */
const texts = computed<Record<string, LetterSection[]>>(() => ({
  ...kept.data?.texts,
  ...edits.value,
}));
/** the hub's text of the letter shown; none while another one is on its way */
const standardText = computed<LetterSection[]>(() =>
  letter.data?.letter === current.value ? letter.data.sections : []
);
/** the letter doesn't say what the job is yet; the standard one leaves that to HR */
const needsDuties = computed(() => !!letter.data?.needs_duties);
const ownText = computed(() => texts.value[current.value]);
const sections = computed(() =>
  (ownText.value ?? standardText.value).map((section) => {
    const standard = standardOf(section);
    const edited =
      !!standard &&
      (standard.heading !== section.heading || standard.body !== section.body);
    return { ...section, edited: Number(edited), rebuildable: edited };
  })
);
function standardOf(section: LetterSection) {
  return standardText.value.find((s) => !!s.key && s.key === section.key);
}
function setText(value: LetterSection[]) {
  edits.value = { ...edits.value, [current.value]: value };
}
function resetSection(index: number) {
  setText(sections.value.map((s, i) => (i === index ? standardOf(s) ?? s : s)));
}
const textHint = computed(() =>
  __(
    "A blank line starts a paragraph; “- ” a list item; “## ” a subheading; **two stars** bold. These fill in from the offer: {0}.",
    (letter.data?.placeholders ?? []).map((p: string) => `{${p}}`).join(", ")
  )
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
function draw() {
  // a newer drawing drops the one still on its way, so a slow answer can't land last
  if (letter.loading) letter.abort();
  // a failure shows above the letter
  letter.fetch().catch(() => {});
}
watchDebounced(
  () =>
    !!answer.value && JSON.stringify([doc.value, chosen.value, texts.value]),
  (values) => values && draw(),
  { debounce: 500 }
);
// the PDF's margins come from its page; on screen the letter needs its own
const page = computed(() =>
  String(letter.data.html).replace(
    "</head>",
    "<style>body{padding:32px 28px;overflow-wrap:anywhere}.editing{background:#fff3c4}</style></head>"
  )
);

const pane = ref<HTMLElement | null>(null);
const { height: paneHeight } = useElementSize(pane);
const frame = ref<HTMLIFrameElement | null>(null);
const letterHeight = ref(0);
/**
 * A letter of several pages is longer than the form, so it scrolls in a box to stay
 * beside the fields. Any other shows whole and scrolls with the page, with nothing cut off.
 */
const boxed = computed(() => letterHeight.value > 2 * paneHeight.value);
const frameHeight = computed(() =>
  boxed.value ? paneHeight.value - 32 : letterHeight.value
);
// where a boxed letter was scrolled to, as each drawing is a new frame
let scrolled = 0;
/** the field being edited, how far down the page it sits, and the part of the letter it fills */
const editing = ref({ field: "", level: 0, part: null as number | null });

/**
 * Where the letter stops scrolling beside the longer form, on a wide screen: once its end
 * shows, or sooner, with the part being edited level with its field.
 */
const stickAt = computed(() => {
  const end = Math.min(0, paneHeight.value - frameHeight.value - 32);
  const { level, part } = editing.value;
  return part === null || boxed.value
    ? end
    : Math.min(0, Math.max(end, level - part));
});

/** Bring the part of the letter that a field fills level with the field. */
function follow(event: Event) {
  const box = (event.target as HTMLElement).closest<HTMLElement>(
    "[data-field]"
  );
  if (box) edit(box.dataset.field!, box.getBoundingClientRect().top);
}
/** The same for a section of its text, which the letter marks with its place in the list. */
function followSection(index: number, top: number) {
  edit(`section-${index}`, top);
}
function edit(field: string, top: number) {
  if (!pane.value) return;
  editing.value = {
    field,
    level: top - pane.value.getBoundingClientRect().top,
    part: null,
  };
  showEditing(
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth"
  );
}

/** The letter's templates name in data-field the offer fields each part comes from. */
function showEditing(behavior: ScrollBehavior) {
  const view = frame.value?.contentWindow;
  const letterDoc = view?.document;
  if (!letterDoc || !editing.value.field) return;
  letterDoc.querySelector(".editing")?.classList.remove("editing");
  // a field the letter doesn't show leaves it where it is
  const part = letterDoc.querySelector(
    `[data-field~="${editing.value.field}"]`
  );
  part?.classList.add("editing");
  editing.value.part = part
    ? part.getBoundingClientRect().top + view.scrollY
    : null;
  if (part && boxed.value) {
    const level = Math.min(
      Math.max(editing.value.level, 40),
      frameHeight.value / 2
    );
    view.scrollTo({ top: editing.value.part! - level, behavior });
  }
}

async function drawn() {
  measure();
  // the frame takes its height first, or there is nothing to scroll
  await nextTick();
  const view = frame.value?.contentWindow;
  if (!view) return;
  view.scrollTo(0, scrolled);
  view.addEventListener("scroll", () => (scrolled = view.scrollY));
  showEditing("auto");
}

function measure() {
  const height = frame.value?.contentDocument?.documentElement.offsetHeight;
  if (height) letterHeight.value = height;
}
// a narrower letter wraps onto more lines
useResizeObserver(frame, measure);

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
