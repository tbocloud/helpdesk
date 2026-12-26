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
          <h1 class="truncate text-ink-gray-9">{{ __("Job offer letter") }}</h1>
        </nav>
      </template>
      <template v-if="answer" #right-header>
        <Badge
          v-if="state"
          :label="state.label"
          :theme="state.theme"
          variant="subtle"
          size="lg"
        />
        <Button
          v-if="editable && changed"
          size="md"
          :label="__('Save changes')"
          :loading="saving.loading"
          @click="saveChanges"
        />
        <Button
          size="md"
          variant="solid"
          :label="__('Download PDF')"
          :disabled="changed"
          :tooltip="changed ? __('Save your changes first') : undefined"
          @click="download"
        >
          <!-- a phone shows the icon only; the label stays its accessible name -->
          <template #[iconSlot]>
            <LucideDownload class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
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
              v-if="!editable"
              class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3 text-p-sm text-ink-gray-7"
            >
              {{
                __("This offer can't be changed; its letter can be downloaded.")
              }}
            </p>
            <section
              class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Letter')"
            >
              <FormControl
                :model-value="picked || letter.data?.letter"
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
            <HrRecordForm :answer="form" :doc="doc" :locked="!editable" cards />
          </div>
          <section
            class="flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base xl:sticky xl:top-0"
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
            <!-- a sandbox runs nothing and keeps the app's styles out; paper is white in dark too.
                 A new frame each time: a changed srcdoc would add to the history Back goes through -->
            <iframe
              v-if="letter.data"
              :key="page"
              :title="__('Job offer letter')"
              sandbox=""
              :srcdoc="page"
              class="h-[80vh] w-full bg-white"
            />
          </section>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useGoBack } from "@/composables/goBack";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useEventListener, watchDebounced } from "@vueuse/core";
import { Badge, Button, createResource, FormControl, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideDownload from "~icons/lucide/download";
import HrRecordForm from "./HrRecordForm.vue";
import { recordRoute, stateOf } from "./hrRecord";
import { useHrRecord } from "./useHrRecord";

const props = defineProps<{ name: string }>();

const offer = recordRoute("Job Offer", props.name);
const { goBack } = useGoBack(offer);
const { isMobileView } = useScreenSize();
const iconSlot = computed(() => (isMobileView.value ? "icon" : "prefix"));
const { answer, doc, error, load, saving, changed, editable, save } =
  useHrRecord(() => ({ doctype: "Job Offer", name: props.name }));
load.fetch();

const state = computed(() =>
  answer.value ? stateOf(answer.value, doc.value) : null
);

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

const LETTERS = [
  { label: __("Standard"), value: "standard" },
  { label: __("Sales"), value: "sales" },
];
/** the letter picked by hand; until then the hub picks the one for the role */
const picked = ref("");
const letter = createResource({
  url: "helpdesk.api.hr_hiring.preview_job_offer",
  makeParams: () => ({
    doc: JSON.stringify(doc.value),
    letter: picked.value || undefined,
  }),
});
function draw() {
  // a newer drawing drops the one still on its way, so a slow answer can't land last
  if (letter.loading) letter.abort();
  // a failure shows above the letter
  letter.fetch().catch(() => {});
}
watchDebounced(
  () => !!answer.value && JSON.stringify(doc.value) + picked.value,
  (values) => values && draw(),
  { debounce: 500 }
);
// the PDF's margins come from its page; on screen the letter needs its own
const page = computed(() =>
  String(letter.data.html).replace(
    "</head>",
    "<style>body{padding:32px 28px;overflow-wrap:anywhere}</style></head>"
  )
);

async function saveChanges() {
  const saved = await save(
    Number(doc.value.docstatus ?? 0) === 1 ? "Update" : "Save"
  );
  if (saved) toast.success(__("{0} saved", props.name));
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
    !editable.value ||
    window.confirm(__("Leave without saving your changes?"))
);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
  if (changed.value && editable.value) event.preventDefault();
});
</script>
