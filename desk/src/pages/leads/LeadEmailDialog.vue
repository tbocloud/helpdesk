<template>
  <!-- first, the leads that can't be mailed: they are left out of To -->
  <Dialog
    :open="open && step === 'missing'"
    :title="
      withEmail.length
        ? __('Some leads have no email')
        : __('No email to send to')
    "
    size="md"
    @update:open="(value: boolean) => !value && close()"
  >
    <div class="flex flex-col gap-3">
      <p class="text-p-sm text-ink-gray-7">
        {{
          withEmail.length
            ? __(
                "These {0} leads have no email address, so they are not in the mail. Add an email to mail them too, or continue without them.",
                String(withoutEmail.length)
              )
            : __(
                "None of the leads you picked has an email address. Add one below to mail them."
              )
        }}
      </p>
      <ul
        class="max-h-56 overflow-y-auto rounded-lg border border-outline-gray-2 text-p-sm text-ink-gray-8"
      >
        <li
          v-for="lead in withoutEmail.slice(0, SHOWN)"
          :key="lead.name"
          class="flex flex-col gap-2 border-b border-outline-gray-1 px-3 py-2.5 last:border-b-0"
        >
          <div class="flex min-w-0 items-center gap-2">
            <LucideMailX
              class="size-4 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
            <span class="truncate">{{ lead.lead_name || lead.name }}</span>
            <span v-if="lead.company_name" class="truncate text-ink-gray-5"
              >· {{ lead.company_name }}</span
            >
          </div>
          <!-- the email is saved on the lead itself, then it joins the mail -->
          <form
            class="flex items-start gap-2 ps-6"
            novalidate
            @submit.prevent="saveEmail(lead)"
          >
            <FormControl
              v-model="drafts[lead.name]"
              class="flex-1"
              type="email"
              size="sm"
              :placeholder="__('Add an email')"
              :aria-label="__('Email for {0}', lead.lead_name || lead.name)"
              :disabled="savingEmail.has(lead.name)"
            />
            <Button
              type="submit"
              size="sm"
              :label="__('Save')"
              :loading="savingEmail.has(lead.name)"
              :disabled="!(drafts[lead.name] || '').trim()"
            />
          </form>
          <p
            v-if="emailErrors[lead.name]"
            role="alert"
            class="ps-6 text-p-xs text-danger"
          >
            {{ emailErrors[lead.name] }}
          </p>
        </li>
        <li
          v-if="withoutEmail.length > SHOWN"
          class="px-3 py-2 text-ink-gray-6"
        >
          {{ __("and {0} more", String(withoutEmail.length - SHOWN)) }}
        </li>
      </ul>
      <p
        v-if="added.size"
        role="status"
        class="flex items-center gap-1.5 text-p-sm text-ink-gray-7"
      >
        <LucideCircleCheck
          class="size-4 shrink-0 text-success"
          aria-hidden="true"
        />
        {{
          __(
            "{0} emails saved on their leads and added to the mail.",
            String(added.size)
          )
        }}
      </p>
    </div>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button
          :label="withEmail.length ? __('Cancel') : __('Close')"
          @click="close"
        />
        <Button
          v-if="withEmail.length"
          variant="solid"
          :label="__('Continue with {0}', String(withEmail.length))"
          @click="step = 'compose'"
        />
      </div>
    </template>
  </Dialog>

  <Dialog
    :open="open && step === 'compose'"
    :title="__('Send mail')"
    size="3xl"
    @update:open="(value: boolean) => !value && close()"
  >
    <form
      :id="formId"
      class="flex flex-col gap-4"
      novalidate
      @submit.prevent="send"
    >
      <div
        v-if="options.loading && !options.data"
        class="flex items-center gap-2 text-p-sm text-ink-gray-6"
        aria-busy="true"
      >
        <LoadingIndicator class="size-4" />
        {{ __("Loading the email accounts…") }}
      </div>
      <div
        v-else-if="options.error"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span class="flex-1">{{
          errorText(options.error, __("Couldn't load the email accounts."))
        }}</span>
        <Button size="sm" :label="__('Try again')" @click="options.reload()" />
      </div>
      <div
        v-else-if="!senders.length"
        role="status"
        class="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <LucideCircleAlert
          class="mt-0.5 size-4 shrink-0 text-warning"
          aria-hidden="true"
        />
        <span>{{
          __(
            "No email account can send mail yet. Ask an admin to turn on outgoing mail for one in Settings → Email accounts."
          )
        }}</span>
      </div>

      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <FormControl
          v-model="form.sender"
          type="select"
          :label="__('From')"
          :options="senderChoices"
          :disabled="!senders.length"
        />
        <FormControl
          v-model="form.template"
          type="select"
          :label="__('Template')"
          :options="templateChoices"
          :disabled="!templates.length"
          :description="
            templates.length ? '' : __('No email templates saved yet.')
          "
        />
      </div>

      <div class="flex flex-col gap-1.5">
        <span class="text-xs text-ink-gray-5">
          {{ __("To") }}
          <span class="tabular-nums">({{ to.length }})</span>
        </span>
        <div
          class="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto rounded-md border border-outline-gray-2 bg-surface-gray-1 p-2"
        >
          <span
            v-for="lead in to.slice(0, SHOWN)"
            :key="lead.name"
            class="inline-flex max-w-full items-center gap-1 rounded-full border border-outline-gray-2 bg-surface-base py-0.5 pl-2.5 pr-1 text-xs text-ink-gray-8"
            :title="lead.lead_name || lead.name"
          >
            <span class="truncate font-mono">{{ emailOf(lead) }}</span>
            <button
              type="button"
              class="rounded-full p-0.5 text-ink-gray-5 hover:bg-surface-gray-3 hover:text-ink-gray-8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-40"
              :aria-label="__('Remove {0}', emailOf(lead))"
              :disabled="to.length === 1"
              @click="removed.add(lead.name)"
            >
              <LucideX class="size-3" aria-hidden="true" />
            </button>
          </span>
          <span
            v-if="to.length > SHOWN"
            class="inline-flex items-center px-1.5 text-xs text-ink-gray-6"
          >
            {{ __("+{0} more", (to.length - SHOWN).toLocaleString()) }}
          </span>
        </div>
        <p class="text-p-xs text-ink-gray-6">
          {{
            __(
              "Each lead gets an email of their own, so no one sees the other addresses."
            )
          }}
        </p>
      </div>

      <FormControl
        v-model="form.cc"
        type="email"
        :label="__('Cc')"
        :placeholder="__('manager@example.com')"
        :description="
          __(
            'Optional. Copied on every email sent. Separate addresses with commas.'
          )
        "
      />
      <FormControl
        v-model="form.subject"
        type="text"
        maxlength="140"
        :label="__('Subject')"
        required
      />
      <div class="flex flex-col gap-1.5">
        <span class="text-xs text-ink-gray-5">{{ __("Message") }}</span>
        <CompactEditor
          :key="editorKey"
          v-model="form.message"
          type="Email"
          :placeholder="__('Write your message…')"
          min-height="min-h-[200px]"
          max-height="max-h-[320px]"
        />
        <p class="text-p-xs text-ink-gray-6">
          {{ __("Filled in for each lead:") }}
          <code
            v-for="p in PLACEHOLDERS"
            :key="p"
            class="ml-1 rounded bg-surface-gray-2 px-1 font-mono"
            v-text="placeholder(p)"
          />
        </p>
      </div>

      <div
        v-if="errorMessage"
        role="alert"
        class="flex items-start gap-2 rounded-md bg-danger-soft px-3 py-2 text-p-sm text-danger"
      >
        <LucideCircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>{{ errorMessage }}</span>
      </div>
    </form>

    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="close" />
        <Button
          variant="solid"
          type="submit"
          :form="formId"
          :label="__('Send to {0}', String(to.length))"
          :loading="sending"
          :disabled="!senders.length"
        >
          <template #prefix>
            <LucideSend class="size-4" aria-hidden="true" />
          </template>
        </Button>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import CompactEditor from "@/components/CompactEditor.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Button,
  call,
  createResource,
  Dialog,
  FormControl,
  LoadingIndicator,
  toast,
} from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideMailX from "~icons/lucide/mail-x";
import LucideSend from "~icons/lucide/send";
import LucideX from "~icons/lucide/x";
import type { LeadRow } from "./leads";

interface Sender {
  name: string;
  email_id: string;
  default_outgoing: 0 | 1;
  own: boolean;
}
interface Template {
  name: string;
  subject: string;
  message: string;
}

const props = defineProps<{ open: boolean; leads: LeadRow[] }>();
const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "sent"): void;
  /** an email was saved on a lead from here: the list shows it from now on */
  (e: "email-added", lead: string, email: string): void;
}>();

// what helpdesk.api.lead_email fills in per lead
const PLACEHOLDERS = ["lead_name", "first_name", "company_name"];
// Select all can pick thousands: the lists show this many and count the rest
const SHOWN = 50;
const formId = `lead-mail-${useId()}`;
const placeholder = (name: string) => `{{ ${name} }}`;

const options = createResource({
  url: "helpdesk.api.lead_email.get_lead_email_options",
  cache: "lead-email-options",
});
const senders = computed<Sender[]>(() => options.data?.senders ?? []);
const templates = computed<Template[]>(() => options.data?.templates ?? []);
const senderChoices = computed(() =>
  senders.value.map((s) => ({
    label: s.name === s.email_id ? s.email_id : `${s.name} <${s.email_id}>`,
    value: s.name,
  }))
);
const templateChoices = computed(() => [
  { label: __("No template"), value: "" },
  ...templates.value.map((t) => ({ label: t.name, value: t.name })),
]);

// emails saved on leads from the popup, until the list passes the leads in again
const added = reactive(new Map<string, string>());
const emailOf = (lead: LeadRow) =>
  (added.get(lead.name) || lead.email_id || "").trim();
const withEmail = computed(() => props.leads.filter((l) => emailOf(l)));
const withoutEmail = computed(() => props.leads.filter((l) => !emailOf(l)));

const drafts = reactive<Record<string, string>>({});
const emailErrors = reactive<Record<string, string>>({});
const savingEmail = reactive(new Set<string>());
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
async function saveEmail(lead: LeadRow) {
  const email = (drafts[lead.name] || "").trim();
  if (!email || savingEmail.has(lead.name)) return;
  if (!EMAIL.test(email)) {
    emailErrors[lead.name] = __("Check the email address.");
    return;
  }
  emailErrors[lead.name] = "";
  savingEmail.add(lead.name);
  try {
    await call("helpdesk.api.leads.update_lead", {
      name: lead.name,
      data: { email_id: email },
    });
    added.set(lead.name, email);
    emit("email-added", lead.name, email);
  } catch (e) {
    emailErrors[lead.name] = errorText(e, __("Couldn't save the email."));
  } finally {
    savingEmail.delete(lead.name);
  }
}
// a lead taken out of To here; the selection on the list stays as it is
const removed = reactive(new Set<string>());
const to = computed(() => withEmail.value.filter((l) => !removed.has(l.name)));

const step = ref<"missing" | "compose">("compose");
const form = reactive({
  sender: "",
  template: "",
  cc: "",
  subject: "",
  message: "",
});
// the editor reads its content once: a template picked remounts it
const editorKey = ref(0);
const errorMessage = ref("");
const sending = ref(false);

watch(
  () => props.open,
  (open) => {
    if (!open) return;
    removed.clear();
    added.clear();
    for (const key of Object.keys(drafts)) delete drafts[key];
    for (const key of Object.keys(emailErrors)) delete emailErrors[key];
    Object.assign(form, { template: "", cc: "", subject: "", message: "" });
    errorMessage.value = "";
    editorKey.value++;
    step.value = withoutEmail.value.length ? "missing" : "compose";
    options.fetch();
  }
);
watch(
  senders,
  (list) => {
    if (list.some((s) => s.name === form.sender)) return;
    form.sender = list[0]?.name ?? "";
  },
  { immediate: true }
);
watch(
  () => form.template,
  (name) => {
    const template = templates.value.find((t) => t.name === name);
    if (!template) return;
    form.subject = template.subject;
    form.message = template.message;
    editorKey.value++;
  }
);

// the last lead without an email got one: nothing is left to ask, so on to the mail
watch(
  () => withoutEmail.value.length,
  (left) => {
    if (!left && step.value === "missing" && withEmail.value.length)
      step.value = "compose";
  }
);

function close() {
  emit("update:open", false);
}

function send() {
  if (sending.value) return;
  if (!form.subject.trim()) {
    errorMessage.value = __("Write a subject.");
    return;
  }
  if (!form.message.replace(/<[^>]*>/g, "").trim()) {
    errorMessage.value = __("Write the message.");
    return;
  }
  errorMessage.value = "";
  sending.value = true;
  call("helpdesk.api.lead_email.send_lead_email", {
    recipients: to.value.map((l) => ({
      lead: l.name,
      email: emailOf(l),
      lead_name: l.lead_name,
      company_name: l.company_name,
    })),
    sender: form.sender,
    cc: form.cc,
    subject: form.subject,
    message: form.message,
  })
    .then((result: { queued: number; skipped: unknown[] }) => {
      toast.success(
        result.skipped.length
          ? __(
              "{0} emails are on their way; {1} addresses weren't valid.",
              String(result.queued),
              String(result.skipped.length)
            )
          : __("{0} emails are on their way.", String(result.queued))
      );
      emit("sent");
      close();
    })
    .catch((e: unknown) => {
      errorMessage.value = errorText(e, __("Couldn't send the mail."));
    })
    .finally(() => {
      sending.value = false;
    });
}
</script>
