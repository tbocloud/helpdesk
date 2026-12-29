<template>
  <!-- the email a job offer's letter goes in, the one that asks for personal details, the
       appointment letter's, or an employee's experience certificate's -->
  <Dialog v-model:open="open" :title="text.title">
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="send"
    >
      <FormControl
        v-model="email.to"
        type="email"
        :label="__('To')"
        :description="__('Separate more than one address with commas.')"
        required
      />
      <FormControl
        v-model="email.subject"
        type="text"
        maxlength="140"
        :label="__('Subject')"
        required
      />
      <FormControl
        v-model="email.message"
        type="textarea"
        :rows="9"
        :label="__('Message')"
        required
      />
      <p class="flex items-center gap-2 text-p-sm text-ink-gray-7">
        <component
          :is="kind === 'details' ? LucideLink : LucidePaperclip"
          class="size-4 shrink-0"
          aria-hidden="true"
        />
        {{ text.note }}
      </p>
      <p
        v-if="submits"
        class="rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-7"
      >
        {{
          __(
            "Sending submits the job offer on the ERP site. After that only its status can change."
          )
        }}
      </p>
      <p
        v-if="sending.error"
        class="rounded-lg bg-danger-soft px-3 py-2.5 text-p-sm text-danger"
        role="alert"
      >
        {{ errorText(sending.error, __("Couldn't send the email.")) }}
      </p>
    </form>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Send')"
          :loading="sending.loading"
          :disabled="!complete"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, Dialog, FormControl, toast } from "frappe-ui";
import { computed, reactive, useId } from "vue";
import LucideLink from "~icons/lucide/link";
import LucidePaperclip from "~icons/lucide/paperclip";
import type { EmailDraft } from "./hrOffer";

const props = defineProps<{
  name: string;
  /** what the email starts with */
  draft: EmailDraft;
  /** the offer is a draft still, which sending submits */
  submits?: boolean;
  /** what is sent: the offer unless said otherwise, or the link to fill in personal details */
  kind?: "offer" | "details" | "appointment" | "experience";
  /** what else the letter is drawn from */
  values?: Record<string, string>;
}>();
const emit = defineEmits<{ (e: "sent"): void; (e: "refused"): void }>();
const open = defineModel<boolean>("open", { required: true });

const formId = `hr-send-offer-${useId()}`;
const email = reactive({ ...props.draft });
const complete = computed(() =>
  Object.values(email).every((value) => value.trim())
);

const TEXTS = {
  offer: {
    url: "helpdesk.api.hr_offer_email.send_offer",
    title: __("Send job offer"),
    note: __(
      "The offer letter goes with it as a PDF, and a link to accept or decline is added under your message."
    ),
    sent: (to: string) => __("Job offer sent to {0}", to),
  },
  details: {
    url: "helpdesk.api.hr_offer_email.send_details_link",
    title: __("Send details link"),
    note: __(
      "The link to the form is added under your message. It works for 30 days and replaces any sent before."
    ),
    sent: (to: string) => __("Details link sent to {0}", to),
  },
  appointment: {
    url: "helpdesk.api.hr_appointment.send_appointment_letter",
    title: __("Send appointment letter"),
    note: __("The appointment letter goes with it as a PDF."),
    sent: (to: string) => __("Appointment letter sent to {0}", to),
  },
  experience: {
    url: "helpdesk.api.hr_experience.send_certificate",
    title: __("Send experience certificate"),
    note: __(
      "The certificate goes with it as a PDF, and is saved on the employee's record."
    ),
    sent: (to: string) => __("Experience certificate sent to {0}", to),
  },
};
const text = TEXTS[props.kind ?? "offer"];

const sending = createResource({
  url: text.url,
  onSuccess() {
    toast.success(text.sent(email.to));
    open.value = false;
    emit("sent");
  },
  // it may have been submitted before the rest was refused
  onError: () => emit("refused"),
});
function send() {
  if (complete.value && !sending.loading)
    sending
      .submit({ name: props.name, ...props.values, ...email })
      .catch(() => {});
}
</script>
