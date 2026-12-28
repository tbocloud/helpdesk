<template>
  <SettingsLayoutBase
    :title="email.label"
    :description="`${TO[email.to]} · ${email.when}`"
    :back-label="__('Back to recruitment emails')"
    :dirty="dirty"
    :saving="save.loading"
    @back="back"
    @save="save.submit()"
  >
    <template #content>
      <div class="flex flex-col gap-5">
        <div v-if="perRound" class="flex flex-col gap-1.5">
          <FormControl
            v-model="round"
            type="select"
            class="w-full sm:w-72"
            :label="__('Interview round')"
            :options="roundOptions"
            :disabled="dirty"
          />
          <p class="text-p-sm text-ink-gray-6">
            {{ roundHint }}
          </p>
        </div>
        <TextInput
          v-model="subject"
          :label="__('Subject')"
          maxlength="140"
          required
        />
        <div class="flex flex-col gap-1.5">
          <span class="text-xs text-ink-gray-5">{{ __("Message") }}</span>
          <CompactEditor
            :key="editorKey"
            v-model="body"
            type="Email"
            min-height="min-h-[240px]"
          />
        </div>
        <div class="flex flex-col gap-1.5">
          <span class="text-xs text-ink-gray-5">{{
            __("Type these anywhere and they are filled in:")
          }}</span>
          <p class="font-mono text-p-xs text-ink-gray-6">
            {{ placeholderList }}
          </p>
        </div>
        <div class="flex flex-wrap items-start justify-between gap-2">
          <SettingsAction
            method="helpdesk.api.recruitment_emails.send_test"
            :params="{ kind: email.kind, interview_round: round || null }"
            :label="__('Send me a test')"
            :unsaved="dirty"
          />
          <Button
            v-if="round && ownText"
            variant="ghost"
            :label="__('Use the text for all rounds')"
            :loading="save.loading"
            @click="save.submit({ subject: '', body: '' })"
          />
          <Button
            v-else-if="!round && !isStandard"
            variant="ghost"
            :label="__('Use the standard text')"
            @click="useStandard"
          />
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
  <ConfirmDialog
    v-model="confirmLeave"
    :title="__('Leave without saving?')"
    :message="
      __('Your changes on this page haven\'t been saved and will be lost.')
    "
    :on-confirm="() => emit('back')"
    :on-cancel="() => (confirmLeave = false)"
  />
</template>

<script setup lang="ts">
import CompactEditor from "@/components/CompactEditor.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  createResource,
  FormControl,
  TextInput,
  toast,
} from "frappe-ui";
import { computed, onMounted, ref, watch } from "vue";
import SettingsAction from "../SettingsAction.vue";
import type { EmailWording, RecruitmentEmailData } from "./recruitmentEmails";

const TO = {
  hr: __("To HR"),
  applicant: __("To the applicant"),
  interviewer: __("To the interviewers"),
  employee: __("To employees"),
};

const props = defineProps<{
  email: EmailWording;
  /** the resource with the ERP site's interview rounds, read when first needed */
  rounds: { data: string[] | null; error: unknown; fetch: () => void };
}>();
const emit = defineEmits<{ back: []; saved: [RecruitmentEmailData] }>();

const subject = ref(props.email.subject);
const body = ref(props.email.body);
const editorKey = ref(0);
const confirmLeave = ref(false);

// only the emails about interviews have a text per round
const perRound = computed(() =>
  ["applicant", "interviewer"].includes(props.email.to)
);
/** empty: the text for every round */
const round = ref("");
const ownText = computed(() => props.email.rounds[round.value]);
// a round without its own text goes out with the one for all rounds
const saved = computed(() => {
  const { subject, body } = props.email;
  return {
    subject: ownText.value?.subject || subject,
    body: ownText.value?.body || body,
  };
});
const roundOptions = computed(() => [
  { value: "", label: __("All rounds") },
  ...[
    ...new Set([
      ...(props.rounds.data ?? []),
      ...Object.keys(props.email.rounds),
    ]),
  ].map((name) => ({
    value: name,
    label: props.email.rounds[name] ? __("{0} (own text)", name) : name,
  })),
]);
const roundHint = computed(() => {
  if (props.rounds.error)
    return __("Couldn't read the rounds from the ERP site.");
  if (dirty.value)
    return __("Save your changes before choosing another round.");
  if (!round.value)
    return __("Choose a round to give it its own text for this email.");
  return ownText.value
    ? __("{0} has its own text.", round.value)
    : __(
        "{0} uses the text for all rounds. Change it here to give it its own.",
        round.value
      );
});
onMounted(() => {
  if (perRound.value && !props.rounds.data) props.rounds.fetch();
});

const dirty = computed(
  () => subject.value !== saved.value.subject || body.value !== saved.value.body
);
// another round, or what the server kept after a save
watch(saved, (text) => show(text));
const isStandard = computed(
  () =>
    subject.value === props.email.standard.subject &&
    body.value === props.email.standard.body
);
const placeholderList = computed(() =>
  props.email.placeholders.map((p) => "{{ " + p + " }}").join("  ")
);

function show(text: { subject: string; body: string }) {
  subject.value = text.subject;
  body.value = text.body;
  // the editor reads its text once
  editorKey.value++;
}

function useStandard() {
  show(props.email.standard);
}

function back() {
  if (dirty.value) confirmLeave.value = true;
  else emit("back");
}

const save = createResource({
  url: "helpdesk.api.recruitment_emails.save_wording",
  // both empty: the round goes back to the text for all rounds
  makeParams: (text?: { subject: string; body: string }) => ({
    kind: props.email.kind,
    interview_round: round.value || null,
    subject: subject.value,
    body: body.value,
    ...text,
  }),
  onSuccess(data: RecruitmentEmailData) {
    toast.success(__("{0} email saved", props.email.label));
    emit("saved", data);
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't save the email")));
  },
});
</script>
