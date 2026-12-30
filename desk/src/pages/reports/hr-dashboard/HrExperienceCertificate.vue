<template>
  <!-- the experience certificate of an employee who left (docs/hr-dashboard.md, "The experience
       certificate"): its details on the left and, on the right, the certificate as its PDF
       prints it -->
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Experience certificate')"
      :subtitle="start.data?.employee_name || name"
    >
      <template v-if="start.data" #right-header>
        <Button
          size="md"
          :label="__('Download PDF')"
          :disabled="!issuedOn"
          @click="download"
        >
          <template #prefix>
            <LucideDownload class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <template v-if="start.data.can_save">
          <Button
            size="md"
            :label="__('Save to employee')"
            :loading="saving.loading"
            :disabled="!issuedOn"
            @click="saving.submit().catch(() => {})"
          >
            <template #prefix>
              <LucidePaperclip class="size-4" aria-hidden="true" />
            </template>
          </Button>
          <Button
            size="md"
            variant="solid"
            :label="__('Send email')"
            :disabled="!issuedOn"
            @click="sendOpen = true"
          >
            <template #prefix>
              <LucideSend class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </template>
      </template>
    </LayoutHeader>

    <div ref="pane" class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <Button
          class="w-fit"
          variant="ghost"
          :label="__('Back to {0}', __('Employee'))"
          @click="goBack()"
        >
          <template #prefix>
            <LucideArrowLeft class="size-4" aria-hidden="true" />
          </template>
        </Button>
        <div
          v-if="start.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(start.error, __("Couldn't open {0}.", name)) }}
          <Button size="sm" :label="__('Retry')" @click="start.reload()" />
        </div>
        <div
          v-else-if="!start.data"
          class="h-96 animate-pulse rounded-xl bg-surface-gray-3"
          aria-busy="true"
          :aria-label="__('Loading')"
        />
        <div v-else class="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
          <div class="flex min-w-0 flex-col gap-4">
            <p
              v-if="saving.error"
              class="rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{
                errorText(saving.error, __("Couldn't save the certificate."))
              }}
            </p>
            <section
              class="flex flex-col gap-5 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Certificate')"
            >
              <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormControl
                  v-model="issuedOn"
                  type="date"
                  :label="__('Certificate date')"
                  required
                />
                <FormControl
                  v-model="title"
                  type="select"
                  :label="__('Title')"
                  :options="TITLES"
                />
              </div>
              <dl class="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div v-for="fact in facts" :key="fact.label" class="min-w-0">
                  <dt class="text-xs text-ink-gray-6">{{ fact.label }}</dt>
                  <dd class="mt-1 break-words text-p-base text-ink-gray-9">
                    {{ fact.value }}
                  </dd>
                </div>
              </dl>
              <Checkbox
                v-if="start.data.can_sign"
                :label="__('Include signature and seal')"
                :model-value="signed"
                @update:model-value="(on: boolean) => (signed = !!on)"
              />
              <Button
                v-if="start.data.can_set_signature"
                class="w-fit"
                :label="
                  start.data.can_sign
                    ? __('Change signature or seal')
                    : __('Add signature and seal')
                "
                @click="openSignature"
              >
                <template #prefix>
                  <LucideSignature class="size-4" aria-hidden="true" />
                </template>
              </Button>
              <p class="text-p-sm text-ink-gray-6">
                {{
                  __(
                    "These come from the employee's record. Change them there if they are wrong. The serial number is given when the certificate is first downloaded, saved or sent, and stays the same after that."
                  )
                }}
              </p>
            </section>
          </div>
          <HrLetterPreview
            :html="preview.data"
            :error="preview.error"
            :title="__('Experience certificate')"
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
      :draft="start.data!.draft"
      :values="letterValues"
      kind="experience"
      @sent="draw"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import {
  setActiveSettingsTab,
  showSettingsModal,
} from "@/components/Settings/settingsModal";
import { useGoBack } from "@/composables/goBack";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  Checkbox,
  createResource,
  dayjs,
  FormControl,
  toast,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import LucideDownload from "~icons/lucide/download";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideSend from "~icons/lucide/send";
import LucideSignature from "~icons/lucide/signature";
import HrLetterPreview from "./HrLetterPreview.vue";
import HrSendOfferDialog from "./HrSendOfferDialog.vue";
import type { EmailDraft } from "./hrOffer";
import { recordRoute } from "./hrRecord";

type Certificate = {
  employee_name: string;
  designation: string;
  date_of_joining: string;
  relieving_date: string;
  title: string;
  issued_on: string;
  can_save: boolean;
  /** there is a signature or seal, and they may use it */
  can_sign: boolean;
  can_set_signature: boolean;
  draft: EmailDraft;
};

const props = defineProps<{ name: string }>();
const { goBack } = useGoBack(recordRoute("Employee", props.name));

const TITLES = [
  { label: __("None"), value: "" },
  { label: "Mr.", value: "Mr." },
  { label: "Ms.", value: "Ms." },
  { label: "Mrs.", value: "Mrs." },
];

const issuedOn = ref("");
const title = ref("");
const signed = ref(true);
const start = createResource<Certificate>({
  url: "helpdesk.api.hr_experience.get_certificate",
  params: { name: props.name },
  auto: true,
  onSuccess(data: Certificate) {
    // read again after a change of signature, which keeps what was typed
    if (issuedOn.value) return draw();
    issuedOn.value = data.issued_on;
    title.value = data.title;
  },
});
const facts = computed(() => {
  const day = (value: string) => dayjs(value).format("DD/MM/YYYY");
  const data = start.data!;
  return [
    { label: __("Employee"), value: data.employee_name },
    { label: __("Designation"), value: data.designation },
    { label: __("Date of joining"), value: day(data.date_of_joining) },
    { label: __("Last working date"), value: day(data.relieving_date) },
  ];
});

const letterValues = computed(() => ({
  issued_on: issuedOn.value,
  title: title.value,
  signed: start.data?.can_sign && signed.value ? "1" : "0",
}));
const values = () => ({ name: props.name, ...letterValues.value });
const preview = createResource<string>({
  url: "helpdesk.api.hr_experience.preview_certificate",
  makeParams: values,
});
function draw() {
  // a newer drawing drops the one still on its way, so a slow answer can't land last
  if (preview.loading) preview.abort();
  // a failure shows above the certificate
  preview.fetch().catch(() => {});
}
watch([issuedOn, title, signed], () => issuedOn.value && draw());

function openSignature() {
  setActiveSettingsTab("Letter signature");
  showSettingsModal.value = true;
}
watch(showSettingsModal, (open) => {
  if (!open && start.data) start.reload();
});

const saving = createResource({
  url: "helpdesk.api.hr_experience.save_certificate",
  makeParams: values,
  onSuccess() {
    toast.success(__("Certificate saved on the employee's record"));
    draw(); // with the serial number it was given
  },
});
const sendOpen = ref(false);

function download() {
  window.open(
    `/api/method/helpdesk.api.hr_experience.certificate_pdf?${new URLSearchParams(
      values()
    )}`,
    "_blank",
    "noopener"
  );
}
</script>
