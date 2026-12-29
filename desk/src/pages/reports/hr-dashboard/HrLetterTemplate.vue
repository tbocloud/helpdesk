<template>
  <!-- one of HR's own offer letters (docs/hr-dashboard.md, "HR's own letters"): its details and
       sections on the left and, on the right, the letter for a made-up offer -->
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
        <h1 class="truncate text-lg-medium text-ink-gray-9">
          {{ isNew ? __("New offer letter") : saved?.letter_name || "" }}
        </h1>
      </template>
      <template v-if="form" #right-header>
        <Button
          v-if="!isNew && can?.delete"
          size="md"
          variant="ghost"
          theme="red"
          :label="__('Delete')"
          @click="confirmDelete = true"
        />
        <Button
          v-if="editable || saving.loading"
          size="md"
          variant="solid"
          :label="isNew ? __('Create letter') : __('Save changes')"
          :disabled="!changed"
          :loading="saving.loading"
          @click="save"
        />
      </template>
    </LayoutHeader>

    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div
          v-if="load.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-p-sm text-danger"
          role="alert"
        >
          {{ errorText(load.error, __("Couldn't open the letter.")) }}
          <Button size="sm" :label="__('Retry')" @click="load.reload()" />
        </div>
        <div
          v-else-if="!form"
          class="h-96 animate-pulse rounded-xl bg-surface-gray-3"
          aria-busy="true"
          :aria-label="__('Loading')"
        />
        <div v-else class="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
          <div class="flex min-w-0 flex-col gap-4">
            <p
              v-if="error"
              class="rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{ error }}
            </p>
            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Letter')"
            >
              <FormControl
                v-model="form.letter_name"
                type="text"
                required
                :label="__('Name')"
                :placeholder="__('e.g. Developer')"
                :disabled="!editable"
              />
              <FormControl
                v-model="form.used_for"
                type="text"
                :label="__('Used for')"
                :placeholder="__('e.g. Developer, Software Engineer, Intern')"
                :description="
                  __(
                    'Designations or departments, separated by commas. Their offers start on this letter. Leave it empty to pick the letter by hand.'
                  )
                "
                :disabled="!editable"
              />
              <Switch
                v-model="form.enabled"
                :label="__('In use')"
                :description="
                  __('Turned off, it can\'t be picked for another offer.')
                "
                :disabled="!editable"
              />
            </section>
            <section
              class="rounded-xl border border-outline-gray-2 bg-surface-base p-4 md:p-5"
              :aria-label="__('Letter text')"
            >
              <ProposalBlocks
                :sections="form.sections"
                :editable="editable"
                :guidance="{}"
                :section-types="['Custom']"
                :hint="letterTextHint(preview.data?.placeholders)"
                collapsed
                @update:sections="form.sections = $event"
              />
            </section>
          </div>
          <section
            class="flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base xl:sticky xl:top-0"
            :aria-label="__('Letter preview')"
          >
            <p class="px-4 py-3 text-p-sm text-ink-gray-6">
              {{ __("Preview with example details") }}
            </p>
            <div
              v-if="preview.error"
              class="flex items-center justify-between gap-3 bg-danger-soft px-4 py-3 text-p-sm text-danger"
              role="alert"
            >
              {{ errorText(preview.error, __("Couldn't draw the letter.")) }}
              <Button size="sm" :label="__('Retry')" @click="draw" />
            </div>
            <div
              v-if="!preview.data && !preview.error"
              class="h-96 animate-pulse bg-surface-gray-3"
              aria-busy="true"
              :aria-label="__('Loading')"
            />
            <!-- a sandbox runs nothing (same origin only lets this page keep its scroll). A new
                 frame each time: a changed srcdoc would add to the history Back goes through -->
            <iframe
              v-if="preview.data"
              ref="frame"
              :key="page"
              :title="__('Letter preview')"
              sandbox="allow-same-origin"
              :srcdoc="page"
              class="h-[75vh] w-full bg-white"
              @load="drawn"
            />
          </section>
        </div>
      </div>
    </div>
    <ConfirmDialog
      v-model="confirmDelete"
      :title="__('Delete this letter?')"
      :message="__('It is removed for everyone and can\'t be brought back.')"
      :on-confirm="remove"
    />
  </div>
</template>

<script setup lang="ts">
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useGoBack } from "@/composables/goBack";
import ProposalBlocks from "@/pages/leads/ProposalBlocks.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useEventListener, watchDebounced } from "@vueuse/core";
import { Button, createResource, FormControl, Switch, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { onBeforeRouteLeave, useRouter } from "vue-router";
import LucideArrowLeft from "~icons/lucide/arrow-left";
import {
  letterPage,
  letterTextHint,
  offerLetters,
  type LetterSection,
} from "./hrOffer";

const props = defineProps<{
  /** "new", or the letter's name */
  name: string;
  /** a new letter: the one its text starts as */
  start?: string;
}>();

type Letter = {
  based_on: "standard" | "sales";
  sections: LetterSection[];
  name?: string;
  letter_name?: string;
  used_for?: string | null;
  enabled?: 0 | 1;
  modified?: string;
};
type Form = {
  letter_name: string;
  used_for: string;
  enabled: boolean;
  sections: LetterSection[];
};

const LIST = { name: "HrLetterTemplates" };
const router = useRouter();
const { goBack } = useGoBack(LIST);
const isNew = props.name === "new";
const letters = offerLetters();
const can = computed(() => letters.data?.can);

const form = ref<Form | null>(null);
const original = ref("");
const error = ref("");
const saved = computed<Letter | null>(() => load.data);
const load = createResource({
  url: "helpdesk.api.hr_offer_letters.get_letter",
  makeParams: () => ({
    name: isNew ? props.start || "standard" : props.name,
  }),
  auto: true,
  onSuccess(letter: Letter) {
    form.value = {
      letter_name: isNew ? "" : letter.letter_name ?? "",
      used_for: isNew ? "" : letter.used_for ?? "",
      enabled: isNew || !!letter.enabled,
      sections: letter.sections,
    };
    original.value = JSON.stringify(form.value);
  },
});
const changed = computed(
  () => !!form.value && JSON.stringify(form.value) !== original.value
);

const preview = createResource({
  url: "helpdesk.api.hr_offer_letters.preview_letter",
  makeParams: () => ({
    based_on: saved.value?.based_on,
    sections: JSON.stringify(form.value?.sections),
  }),
});
function draw() {
  // a newer drawing drops the one still on its way, so a slow answer can't land last
  if (preview.loading) preview.abort();
  // a failure shows above the letter
  preview.fetch().catch(() => {});
}
watchDebounced(
  () => form.value && JSON.stringify(form.value.sections),
  (sections) => sections && draw(),
  { debounce: 500 }
);
const page = computed(() => letterPage(preview.data.html));
const frame = ref<HTMLIFrameElement | null>(null);
// each drawing is a new frame, which goes back to where the last one was scrolled to
let scrolled = 0;
function drawn() {
  const view = frame.value?.contentWindow;
  if (!view) return;
  view.scrollTo(0, scrolled);
  view.addEventListener("scroll", () => (scrolled = view.scrollY));
}

const saving = createResource({
  url: "helpdesk.api.hr_offer_letters.save_letter",
  makeParams: () => ({
    data: JSON.stringify({
      ...form.value,
      name: isNew ? undefined : props.name,
      modified: saved.value?.modified,
      based_on: saved.value?.based_on,
      enabled: form.value?.enabled ? 1 : 0,
    }),
  }),
});
// nothing can be typed while it is being saved, as saving leaves the page
const editable = computed(
  () => !saving.loading && !!(isNew ? can.value?.create : can.value?.edit)
);
async function save() {
  error.value = "";
  if (!form.value?.letter_name.trim()) {
    error.value = __("Give the letter a name.");
    return;
  }
  try {
    await saving.submit();
  } catch (e) {
    error.value = errorText(e, __("Couldn't save the letter."));
    return;
  }
  toast.success(__("{0} saved", form.value.letter_name.trim()));
  original.value = JSON.stringify(form.value);
  router.push(LIST);
}

const confirmDelete = ref(false);
const deleting = createResource({
  url: "helpdesk.api.hr_offer_letters.delete_letter",
  makeParams: () => ({ name: props.name }),
});
async function remove() {
  confirmDelete.value = false;
  error.value = "";
  try {
    await deleting.submit();
  } catch (e) {
    error.value = errorText(e, __("Couldn't delete the letter."));
    return;
  }
  toast.success(__("Letter deleted"));
  original.value = JSON.stringify(form.value);
  router.push(LIST);
}

onBeforeRouteLeave(
  () =>
    !changed.value || window.confirm(__("Leave without saving your changes?"))
);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
  if (changed.value) event.preventDefault();
});
</script>
