<template>
  <div ref="chatRoot" class="relative flex h-full min-h-0">
    <div class="flex min-w-0 flex-1 flex-col">
      <!-- header -->
      <div
        class="flex items-center gap-2 border-b border-outline-gray-2 py-2.5 pl-3 pr-3 md:pl-5"
      >
        <Button
          class="md:hidden"
          variant="ghost"
          icon="lucide-arrow-left"
          :aria-label="__('Back')"
          @click="emit('back')"
        />
        <div v-if="chat" class="min-w-0 flex-1">
          <h2
            class="truncate text-lg font-semibold leading-snug text-ink-gray-9"
          >
            {{ chat.contact_name }}
          </h2>
          <!-- a mail thread's subject (phase 44) -->
          <div
            v-if="chat.mail && chat.subject"
            class="truncate text-p-sm text-ink-gray-8"
            :title="chat.subject"
          >
            {{ chat.subject }}
          </div>
          <div class="truncate text-p-sm text-ink-gray-6">{{ whoHasIt }}</div>
        </div>
        <div v-if="chat" class="ml-auto flex shrink-0 items-center gap-1.5">
          <Button
            v-if="chat.state === 'AI talking'"
            variant="outline"
            :label="__('I\'ll answer')"
            :loading="busy === 'take'"
            @click="takeOver"
          />
          <Button
            v-if="data?.spam"
            variant="outline"
            :label="__('Not spam')"
            :loading="busy === 'spam'"
            @click="clearSpam"
          />
          <Button
            v-if="data?.can_close"
            variant="outline"
            :label="__('Close chat')"
            :loading="busy === 'close'"
            @click="closeChat"
          />
          <Dropdown :options="moreActions" placement="right">
            <Button
              variant="ghost"
              icon="lucide-more-horizontal"
              :aria-label="__('More actions')"
              :loading="['summary', 'move', 'back', 'read'].includes(busy)"
            />
          </Dropdown>
          <Button
            variant="ghost"
            icon="lucide-panel-right"
            :aria-label="__('Details')"
            :aria-pressed="infoOpen"
            @click="toggleInfo"
          />
        </div>
      </div>

      <div
        v-if="purpose?.suggestion"
        class="mx-4 mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-surface-blue-1 px-3 py-2 text-p-sm text-ink-gray-8"
      >
        <span>{{ __("The AI suggests: {0}", purpose.suggestion) }}</span>
        <Button
          size="sm"
          variant="solid"
          :label="__('Do it')"
          :loading="busy === 'suggest'"
          @click="acceptSuggestion"
        />
        <Button size="sm" :label="__('Dismiss')" @click="dismissSuggestion" />
      </div>
      <div
        v-if="purpose?.handover_reason"
        class="mx-4 mt-2 text-center text-xs text-ink-gray-5"
      >
        {{ __("Handed over: {0}", purpose.handover_reason) }}
      </div>

      <div
        v-if="data?.spam"
        class="mx-4 mt-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
      >
        {{
          __(
            "Marked as spam by {0} {1}. New messages from this contact are still kept here, but open no ticket and get no AI reply. Not spam takes the mark off.",
            data.spam.by || __("someone"),
            data.spam.at ? dayjs(data.spam.at).fromNow() : ""
          )
        }}
      </div>

      <div
        v-if="notice"
        class="mx-4 mt-2 rounded-lg px-3 py-2 text-p-sm"
        :class="
          notice.ok
            ? 'bg-surface-green-1 inbox-ok'
            : 'bg-surface-red-1 inbox-alert'
        "
      >
        {{ notice.text }}
      </div>

      <!-- messages, in the channel's look (phase 39) -->
      <ChannelChat
        ref="view"
        :messages="messages"
        :channel-key="chat?.channel_key || ''"
        :contact-name="chat?.contact_name || ''"
        inbox
        :actions="messageActions"
        @open-mail="openMail"
      >
        <template #top>
          <div v-if="!data && loading" class="text-p-sm text-ink-gray-5">
            {{ __("Loading…") }}
          </div>
        </template>
      </ChannelChat>

      <!-- reply box -->
      <InboxComposer
        v-model="draft"
        v-model:note="asNote"
        :sending="sending"
        :locked="windowClosed"
        :placeholder="
          windowClosed
            ? __('The reply window is closed')
            : __('Reply to {0}', chat?.contact_name || __('the customer'))
        "
        :hint="timeLeft.text"
        :hint-class="timeLeft.tone"
        :can-send="
          (!!draft.trim() || attachments.length > 0) &&
          !(windowClosed && !asNote)
        "
        @send="send"
      >
        <template #above>
          <div
            v-if="windowClosed && !asNote"
            class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
          >
            {{
              !chat?.window?.direct
                ? __(
                    "The 24-hour window closed {0}. This chat was in Chatwoot, which is switched off: it goes on here when they write again. You can still add an internal note.",
                    closedWhen
                  )
                : isWhatsApp
                ? __(
                    "The 24-hour window closed {0}. WhatsApp takes only an approved template now. You can still add an internal note.",
                    closedWhen
                  )
                : __(
                    "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here: reply by email. You can still add an internal note.",
                    closedWhen
                  )
            }}
            <!-- a chat Chatwoot carried is history: nothing, a template neither, goes out on it -->
            <Button
              v-if="isWhatsApp && chat?.window?.direct"
              class="mt-2"
              size="sm"
              variant="solid"
              :label="__('Send a template')"
              @click="openTemplates"
            />
          </div>
          <div
            v-if="chat?.window?.people && !asNote"
            class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
          >
            {{
              __(
                "The 24-hour window closed {0}. Only a person may reply now, until {1} (Meta's Human Agent tag); the AI doesn't.",
                closedWhen,
                peopleUntil
              )
            }}
          </div>
          <div
            v-if="fromAI && draft.trim() && !asNote"
            class="mb-1 text-xs text-ink-gray-6"
          >
            {{ __("The AI's draft: edit it or send it as it is.") }}
          </div>
          <!-- a draft that came while the person typed: offered, not put over their words -->
          <div
            v-if="laterDraft"
            class="mb-2 rounded-lg bg-surface-blue-1 px-3 py-2 text-p-sm text-ink-gray-8"
            role="status"
          >
            <div class="mb-1 text-xs text-ink-gray-6">
              {{ __("The AI's draft came while you were typing:") }}
            </div>
            <div class="whitespace-pre-wrap break-words">{{ laterDraft }}</div>
            <div class="mt-2 flex gap-2">
              <Button
                size="sm"
                variant="solid"
                :label="__('Use the draft')"
                @click="useLaterDraft"
              />
              <Button
                size="sm"
                :label="__('Dismiss')"
                @click="laterDraft = ''"
              />
            </div>
          </div>
          <div v-if="attachments.length" class="mb-2 flex flex-wrap gap-2">
            <span
              v-for="(f, i) in attachments"
              :key="f.file_url"
              class="flex items-center gap-1 rounded bg-surface-gray-2 px-2 py-1 text-p-sm text-ink-gray-8"
            >
              {{ f.file_name }}
              <button
                type="button"
                class="text-ink-gray-5 hover:text-ink-gray-8"
                :aria-label="__('Remove {0}', f.file_name)"
                @click="attachments.splice(i, 1)"
              >
                ×
              </button>
            </span>
          </div>
        </template>
        <template #tools>
          <FileUploader
            :upload-args="{ private: true }"
            @success="(f) => attachments.push(f)"
          >
            <template #default="{ openFileSelector, uploading }">
              <Button
                variant="ghost"
                :aria-label="uploading ? __('Uploading…') : __('Attach a file')"
                :disabled="uploading || sending || (windowClosed && !asNote)"
                @click="openFileSelector()"
              >
                <template #icon>
                  <LoadingIndicator v-if="uploading" class="size-4" />
                  <LucidePaperclip v-else class="size-5" aria-hidden="true" />
                </template>
              </Button>
            </template>
          </FileUploader>
          <!-- ready replies are filled in from the chat's ticket -->
          <Button
            v-if="chat?.ticket && !windowClosed"
            variant="ghost"
            :label="__('Ready replies')"
            :disabled="sending"
            @click="readyReplies = true"
          />
          <Button
            v-if="!asNote && !windowClosed"
            variant="ghost"
            icon-left="lucide-sparkles"
            :label="__('AI draft')"
            :loading="busy === 'draft'"
            :disabled="sending"
            @click="aiDraft"
          />
        </template>
        <template #below>
          <p
            v-if="!asNote && chat?.state === 'AI talking'"
            class="mt-1.5 text-p-sm text-ink-gray-6"
          >
            {{ __("Sending takes the chat over from the AI.") }}
          </p>
        </template>
      </InboxComposer>
    </div>

    <!-- context -->
    <aside
      v-if="data && infoOpen"
      class="inbox-side overflow-y-auto border-l border-outline-gray-2 px-4 pb-4"
      :class="infoPlace"
      :aria-label="__('About this chat')"
    >
      <div v-if="noInfo" class="flex justify-end pt-2">
        <Button
          variant="ghost"
          icon="lucide-x"
          :aria-label="__('Close details')"
          @click="toggleInfo"
        />
      </div>
      <section v-if="purpose?.can_create_lead && !purpose?.lead">
        <h3>{{ __("Sales enquiry") }}</h3>
        <p class="mb-2.5 text-p-sm text-ink-gray-7">
          {{
            __("Save the name, number and what they asked as a lead in ERP.")
          }}
        </p>
        <Button
          variant="solid"
          :label="__('Create lead')"
          :loading="busy === 'lead'"
          @click="createLead"
        />
      </section>
      <section>
        <h3>{{ __("Contact") }}</h3>
        <dl>
          <dt>{{ __("Name") }}</dt>
          <dd>{{ purpose?.name || data.contact.name || "—" }}</dd>
          <template v-if="purpose?.company">
            <dt>{{ __("Company") }}</dt>
            <dd>{{ purpose.company }}</dd>
          </template>
          <template v-if="data.contact.phone">
            <dt>{{ __("Phone") }}</dt>
            <dd>{{ data.contact.phone }}</dd>
          </template>
          <template v-if="data.contact.email">
            <dt>{{ __("Email") }}</dt>
            <dd>{{ data.contact.email }}</dd>
          </template>
          <template v-if="data.contact.customer">
            <dt>{{ __("Customer") }}</dt>
            <dd>{{ data.contact.customer }}</dd>
          </template>
          <template v-if="purpose?.language">
            <dt>{{ __("Language") }}</dt>
            <dd>{{ purpose.language }}</dd>
          </template>
          <template v-for="(value, key) in purpose?.details" :key="key">
            <dt>{{ key }}</dt>
            <dd>{{ value }}</dd>
          </template>
        </dl>
        <p v-if="!data.contact.verified" class="mt-2 text-xs text-ink-gray-6">
          {{ __("The email or phone was typed in the chat; not verified.") }}
        </p>
      </section>
      <!-- phase 34: the chat's purpose, as the AI read it or a person chose; a person may change it -->
      <section v-if="purpose">
        <h3>{{ __("What it is about") }}</h3>
        <select
          v-model="chosenPurpose"
          class="w-full rounded-lg border border-outline-gray-3 bg-surface-base px-2 py-1.5 text-p-sm text-ink-gray-9"
          :aria-label="__('Change the purpose')"
          :disabled="busy === 'purpose'"
          @change="changePurpose"
        >
          <option value="" :disabled="!!purpose.purpose">
            {{ __("Not set") }}
          </option>
          <option v-for="c in purpose.choices" :key="c.name" :value="c.name">
            {{ c.label }}
          </option>
        </select>
        <p v-if="purposeNote" class="mt-1.5 text-xs text-ink-gray-6">
          {{ purposeNote }}
        </p>
        <p v-if="purpose.lead" class="mt-1.5 text-p-sm text-ink-gray-8">
          {{ __("ERP lead {0}", purpose.lead)
          }}{{ purpose.lead_owner ? ` · ${purpose.lead_owner}` : "" }}
        </p>
      </section>
      <section>
        <h3>{{ __("Ticket") }}</h3>
        <template v-if="data.ticket">
          <button type="button" class="inbox-link" @click="openTicket">
            #{{ data.ticket.name }} {{ data.ticket.subject }}
          </button>
          <p class="mt-1 text-p-sm text-ink-gray-7">
            {{ data.ticket.status }} · {{ data.ticket.priority }}
          </p>
          <dl class="mt-2">
            <template v-if="data.ticket.team">
              <dt>{{ __("Team") }}</dt>
              <dd>{{ data.ticket.team }}</dd>
            </template>
            <dt>{{ __("With") }}</dt>
            <dd>
              {{
                data.ticket.assignees.map((a) => a.name).join(", ") ||
                __("Nobody yet")
              }}
            </dd>
          </dl>
        </template>
        <p v-else class="text-p-sm text-ink-gray-6">
          {{ __("No ticket yet.") }}
        </p>
      </section>
      <section v-if="data.earlier.length">
        <h3>{{ __("Earlier tickets") }}</h3>
        <button
          v-for="t in data.earlier"
          :key="t.name"
          type="button"
          class="inbox-link mb-1 block"
          @click="openTicket(t.name)"
        >
          #{{ t.name }} {{ t.subject }} ({{ t.status }})
        </button>
      </section>
    </aside>

    <SavedRepliesSelectorModal
      v-if="chat?.ticket"
      v-model="readyReplies"
      doctype="HD Ticket"
      :ticket-id="chat.ticket"
      @apply="useReadyReply"
    />

    <Dialog v-model="templatesOpen" :options="{ title: __('Send a template') }">
      <template #body-content>
        <div class="flex flex-col gap-3">
          <div v-if="!templates.length" class="text-p-sm text-ink-gray-6">
            {{
              __(
                "No approved templates are in use. Add them in Settings → TBO Chat → WhatsApp outreach."
              )
            }}
          </div>
          <select
            v-else
            v-model="chosen"
            class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
          >
            <option v-for="t in templates" :key="t.name" :value="t.name">
              {{ t.name }} ({{ t.language }})
            </option>
          </select>
          <template v-if="chosenTemplate">
            <input
              v-for="(_v, i) in blanks"
              :key="i"
              v-model="blanks[i]"
              class="rounded border border-outline-gray-2 px-2 py-1.5 text-p-base"
              :placeholder="__('Blank {0}', String(i + 1))"
            />
            <div
              class="whitespace-pre-wrap rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-8"
            >
              {{ templatePreview }}
            </div>
          </template>
          <Button
            variant="solid"
            :label="__('Send template')"
            :loading="busy === 'template'"
            :disabled="!chosenTemplate || blanks.some((b) => !b.trim())"
            @click="sendTemplate"
          />
        </div>
      </template>
    </Dialog>

    <!-- a message shown to a teammate: inside TBO Support, never to the customer -->
    <Dialog
      v-model="forwardOpen"
      :options="{ title: __('Forward to a teammate') }"
    >
      <template #body-content>
        <div class="flex flex-col gap-3">
          <blockquote
            class="max-h-32 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-surface-gray-2 px-3 py-2 text-p-sm text-ink-gray-8"
          >
            {{ forwarding?.text || __("A file") }}
          </blockquote>
          <Autocomplete
            v-model="forwardTo"
            :options="forwardPeople"
            :placeholder="__('Choose a teammate')"
          />
          <FormControl
            v-model="forwardNote"
            type="textarea"
            :label="__('Your words (optional)')"
          />
          <p class="text-p-sm text-ink-gray-6">
            {{
              __(
                "They get a notice that opens this chat. The customer sees nothing."
              )
            }}
          </p>
          <Button
            variant="solid"
            :label="__('Forward')"
            :loading="busy === 'forward'"
            :disabled="!forwardTo"
            @click="forward"
          />
        </div>
      </template>
    </Dialog>

    <!-- a mail as received (phase 44, decision 4): in a sandboxed frame, no scripts -->
    <Dialog
      v-model="mailOpen"
      :options="{ title: __('The whole mail'), size: '4xl' }"
    >
      <template #body-content>
        <div v-if="mailLoading" class="text-p-sm text-ink-gray-5">
          {{ __("Loading…") }}
        </div>
        <iframe
          v-else
          class="h-[65vh] w-full rounded border border-outline-gray-2 bg-white"
          sandbox="allow-popups allow-popups-to-escape-sandbox"
          referrerpolicy="no-referrer"
          :srcdoc="mailHtml"
          :title="__('The whole mail')"
        />
      </template>
    </Dialog>

    <Dialog
      v-model="confirmSpam"
      :options="{
        title: __('Mark as spam?'),
        message: __(
          'The ticket and the chat close. New messages from this contact are still kept, but open no ticket and get no AI reply until someone presses Not spam.'
        ),
        actions: [
          {
            label: __('Mark as spam'),
            variant: 'solid',
            theme: 'red',
            onClick: markSpam,
          },
        ],
      }"
    />

    <Dialog
      v-model="confirmMove"
      :options="{
        title: __('Move to Support?'),
        message: __(
          'For a customer\'s ERP problem: the ticket goes to the customer\'s own people, and Copilot and triage may start. Replies still go back on this channel.'
        ),
        actions: [
          {
            label: __('Move to Support'),
            variant: 'solid',
            onClick: moveToSupport,
          },
        ],
      }"
    />
  </div>
</template>

<script setup lang="ts">
import { useChatInfo } from "@/composables/chatInfo";
import ChannelChat from "@/components/channel-chat/ChannelChat.vue";
import InboxComposer from "@/components/inbox/InboxComposer.vue";
import { leftLabel, minutesLeft, urgencyOf } from "@/components/inbox/inbox";
import { SavedRepliesSelectorModal } from "@/components";
import type { ChatMessage } from "@/components/channel-chat/types";
import { __ } from "@/translation";
import { errorText, htmlToText } from "@/utils";
import { useCopilotChatStore } from "@/stores/copilotChat";
import { globalStore } from "@/stores/globalStore";
import {
  Autocomplete,
  Button,
  Dialog,
  Dropdown,
  FileUploader,
  FormControl,
  LoadingIndicator,
  call,
  dayjs,
  toast,
} from "frappe-ui";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useRouter } from "vue-router";
import LucidePaperclip from "~icons/lucide/paperclip";
import type { ReplyWindow } from "./replyWindow";

const API = "helpdesk.api.messages";
// live updates do the work; this only covers a lost socket
const REFRESH_MS = 60000;

type Conversation = {
  name: string;
  contact_name: string;
  channel: string;
  // Chatwoot's channel type: the chat's look (phase 39)
  channel_key: string;
  state: string;
  ticket: string;
  window: ReplyWindow | null;
  // a mail thread and its subject (phase 44)
  mail: boolean;
  subject: string;
};
type Data = {
  conversation: Conversation;
  contact: {
    name: string;
    email: string;
    phone: string;
    customer: string;
    verified: boolean;
  };
  ticket: {
    name: string;
    subject: string;
    status: string;
    priority: string;
    team: string;
    assignees: { user: string; name: string }[];
  } | null;
  earlier: { name: string; subject: string; status: string }[];
  messages: ChatMessage[];
  can_move_to_support: boolean;
  can_close: boolean;
  can_give_back: boolean;
  spam: { by: string; at: string | null } | null;
  purpose: Purpose | null;
  draft: string;
};
type Purpose = {
  purpose: string;
  label: string;
  mode: string;
  sure: number;
  unsure: boolean;
  set_by: string;
  language: string;
  name: string;
  company: string;
  details: Record<string, string>;
  suggestion: string;
  draft: string;
  handover_reason: string;
  lead: string;
  lead_owner: string;
  can_create_lead: boolean;
  choices: { name: string; label: string }[];
};

const { chatRoot, noInfo, infoOpen, infoPlace, toggleInfo } = useChatInfo();
const props = defineProps<{ name: string }>();
const emit = defineEmits<{ (e: "back"): void; (e: "changed"): void }>();
const router = useRouter();

const data = ref<Data | null>(null);
const loading = ref(false);
const sending = ref(false);
const busy = ref<
  | ""
  | "take"
  | "move"
  | "template"
  | "spam"
  | "purpose"
  | "read"
  | "suggest"
  | "draft"
  | "lead"
  | "summary"
  | "back"
  | "close"
  | "forward"
>("");
// phase 34: the purpose shown in the picker, and whether the box holds the AI's draft
const chosenPurpose = ref("");
const fromAI = ref(false);
let draftShown = "";
// an AI draft that came after the person changed the reply box: offered beside it
const laterDraft = ref("");
const attachments = ref<{ file_url: string; file_name: string }[]>([]);
const templatesOpen = ref(false);
const templates = ref<
  { name: string; language: string; body: string; blanks: number }[]
>([]);
const chosen = ref("");
const blanks = ref<string[]>([]);
const notice = ref<{ ok: boolean; text: string } | null>(null);
const draft = ref("");
const asNote = ref(false);
const confirmMove = ref(false);
const confirmSpam = ref(false);
const readyReplies = ref(false);
const view = ref<InstanceType<typeof ChannelChat> | null>(null);
// "Show the whole mail" (phase 44)
const mailOpen = ref(false);
const mailLoading = ref(false);
const mailHtml = ref("");

const chat = computed(() => data.value?.conversation || null);
const purpose = computed(() => data.value?.purpose || null);
const messages = computed(() => data.value?.messages || []);
const windowClosed = computed(
  () =>
    !!chat.value?.window && !chat.value.window.open && !chat.value.window.people
);
const isWhatsApp = computed(() => chat.value?.channel === "WhatsApp");
const chosenTemplate = computed(() =>
  templates.value.find((t) => t.name === chosen.value)
);
const templatePreview = computed(() =>
  (chosenTemplate.value?.body || "").replace(/\{\{\s*(\d+)\s*\}\}/g, (all, n) =>
    blanks.value[Number(n) - 1]?.trim() ? blanks.value[Number(n) - 1] : all
  )
);
const closedWhen = computed(() =>
  chat.value?.window?.closes_at
    ? dayjs(chat.value.window.closes_at).fromNow()
    : ""
);
const peopleUntil = computed(() =>
  chat.value?.window?.people_until
    ? dayjs(chat.value.window.people_until).format("D MMM, HH:mm")
    : ""
);
// the channel, and who answers it now
const whoHasIt = computed(() => {
  if (!chat.value) return "";
  const people = (data.value?.ticket?.assignees || []).map((a) => a.name);
  const who =
    chat.value.state === "AI talking"
      ? __("the AI is answering")
      : chat.value.state === "Closed"
      ? __("closed")
      : people.length
      ? __("with {0}", people.join(", "))
      : __("nobody has it yet");
  return `${chat.value.channel} · ${who}`;
});
const timeLeft = computed(() => {
  const w = chat.value?.window || null;
  const minutes = minutesLeft(w);
  if (minutes === null)
    return { text: w ? __("Reply time is over") : "", tone: "" };
  const urgency = urgencyOf(minutes);
  return {
    text: leftLabel(minutes),
    tone: urgency === "fine" ? "" : `inbox-time-${urgency}`,
  };
});
const purposeNote = computed(() => {
  const p = purpose.value;
  if (!p) return "";
  const read = p.unsure
    ? __("The AI is not sure; please choose.")
    : p.set_by
    ? __("Set by {0}", p.set_by)
    : p.purpose
    ? __("The AI chose this, {0}% sure", String(p.sure))
    : "";
  return [read, p.mode && __("AI: {0}", modeLabel(p.mode))]
    .filter(Boolean)
    .join(" · ");
});
// what is needed less often, behind one button
const moreActions = computed(() => {
  const d = data.value;
  const action = (label: string, onClick: () => void, show = true) =>
    show ? [{ label, onClick }] : [];
  return [
    ...action(
      __("Open ticket #{0}", chat.value?.ticket || ""),
      () => openTicket(),
      !!chat.value?.ticket
    ),
    ...action(__("Mark as unread"), markUnread),
    ...action(__("Summarise"), summarise),
    // the side column, with the lead, shows on wide screens only
    ...action(
      __("Create lead"),
      createLead,
      !!purpose.value?.can_create_lead && !purpose.value?.lead
    ),
    ...action(__("Read the purpose again"), readAgain, !!purpose.value),
    // a chat with a person, given back to the AI: with its ticket or without
    ...action(__("Back to the AI"), giveBack, !!d?.can_give_back),
    ...action(
      __("Move to Support"),
      () => (confirmMove.value = true),
      !!d?.can_move_to_support
    ),
    ...action(__("Mark as spam"), () => (confirmSpam.value = true), !d?.spam),
  ];
});

// --- one message's menu ---------------------------------------------------------------------------
const copilot = useCopilotChatStore();
const forwarding = ref<ChatMessage | null>(null);
const forwardOpen = ref(false);
const forwardPeople = ref<{ label: string; value: string }[]>([]);
const forwardTo = ref<{ label: string; value: string } | null>(null);
const forwardNote = ref("");

function messageActions(m: ChatMessage) {
  return [
    ...(m.text
      ? [
          { label: __("Copy"), onClick: () => copyText(m.text) },
          { label: __("Ask Copilot"), onClick: () => askCopilot(m) },
        ]
      : []),
    { label: __("Forward to a teammate"), onClick: () => openForward(m) },
  ];
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(__("Copied"));
  } catch {
    toast.error(__("The browser did not allow copying."));
  }
}

// the person adds what they want done with it, and sends it themselves
function askCopilot(m: ChatMessage) {
  const who = chat.value?.contact_name || __("the customer");
  copilot.compose(
    `${__("Message from {0} ({1}):", who, chat.value?.channel || "")}\n"${
      m.text
    }"\n\n`
  );
}

async function openForward(m: ChatMessage) {
  forwarding.value = m;
  forwardTo.value = null;
  forwardNote.value = "";
  forwardOpen.value = true;
  try {
    const people = (await call(`${API}.forward_people`, {
      name: props.name,
    })) as { user: string; name: string }[];
    forwardPeople.value = people.map((p) => ({ label: p.name, value: p.user }));
  } catch (err) {
    forwardOpen.value = false;
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  }
}

async function forward() {
  if (!forwarding.value || !forwardTo.value) return;
  busy.value = "forward";
  notice.value = null;
  try {
    await call(`${API}.forward_message`, {
      name: props.name,
      message: forwarding.value.name,
      user: forwardTo.value.value,
      note: forwardNote.value,
    });
    notice.value = {
      ok: true,
      text: __("Forwarded to {0}.", forwardTo.value.label),
    };
    forwardOpen.value = false;
  } catch (err) {
    forwardOpen.value = false;
    notice.value = { ok: false, text: errorText(err, __("Not forwarded")) };
  } finally {
    busy.value = "";
  }
  await load(true);
}

// the chat closes too: an open chat is read
async function markUnread() {
  try {
    await call(`${API}.mark_unread`, { name: props.name });
    emit("changed");
    emit("back");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  }
}

async function load(scroll = false) {
  loading.value = true;
  const atBottom = isAtBottom();
  try {
    data.value = (await call(`${API}.get_conversation`, {
      name: props.name,
    })) as Data;
    chosenPurpose.value = data.value.purpose?.purpose || "";
    offerDraft(data.value.draft);
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  } finally {
    loading.value = false;
  }
  // a new message scrolls into view only when the person was already at the bottom
  if (scroll || atBottom) await scrollToEnd();
}

// a received mail as it came (phase 44); its links open in a new tab, outside the frame
async function openMail(m: ChatMessage) {
  mailOpen.value = true;
  mailLoading.value = true;
  mailHtml.value = "";
  try {
    const answer = (await call(`${API}.get_mail`, {
      name: props.name,
      message: m.name,
    })) as { html: string };
    mailHtml.value = `<base target="_blank">${answer.html || ""}`;
  } catch (err) {
    mailOpen.value = false;
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  } finally {
    mailLoading.value = false;
  }
}

function isAtBottom() {
  return view.value?.isAtBottom() ?? true;
}

async function scrollToEnd() {
  await nextTick();
  await view.value?.scrollToEnd();
}

async function send() {
  const text = draft.value.trim();
  const files = attachments.value.map((f) => f.file_url);
  if ((!text && !files.length) || sending.value) return;
  if (windowClosed.value && !asNote.value) return;
  sending.value = true;
  notice.value = null;
  try {
    await call(`${API}.send_message`, {
      name: props.name,
      text,
      private: asNote.value ? 1 : 0,
      files,
    });
    // only what was sent is cleared: text typed or files added meanwhile stay
    if (draft.value.trim() === text) {
      draft.value = "";
      fromAI.value = false;
    }
    attachments.value = attachments.value.filter(
      (f) => !files.includes(f.file_url)
    );
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not sent")) };
  } finally {
    sending.value = false;
  }
  await load(true);
}

// Suggest mode: the AI's draft fills an empty reply box once; the person edits or sends it.
// While they type or write a note, it is offered beside the box instead (laterDraft)
function offerDraft(text: string) {
  if (!text || text === draftShown) return;
  draftShown = text;
  if (!draft.value.trim() && !asNote.value) {
    draft.value = text;
    fromAI.value = true;
  } else {
    laterDraft.value = text;
  }
}

async function aiDraft() {
  busy.value = "draft";
  notice.value = null;
  laterDraft.value = "";
  // what the box held when asked: typing meanwhile keeps the person's words
  const before = draft.value;
  const noteBefore = asNote.value;
  try {
    const answer = (await call(`${API}.ai_draft`, { name: props.name })) as {
      draft: string;
    };
    draftShown = answer.draft;
    if (draft.value !== before || asNote.value !== noteBefore) {
      laterDraft.value = answer.draft;
    } else {
      draft.value = answer.draft;
      fromAI.value = true;
    }
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("No draft")) };
  } finally {
    busy.value = "";
  }
}

function useReadyReply(html: string) {
  const text = htmlToText(html).trim();
  // under what the person already wrote, never over it
  draft.value = draft.value.trim() ? `${draft.value.trimEnd()}\n${text}` : text;
}

function useLaterDraft() {
  draft.value = laterDraft.value;
  laterDraft.value = "";
  asNote.value = false;
  fromAI.value = true;
}

async function changePurpose() {
  if (!chosenPurpose.value) return;
  busy.value = "purpose";
  notice.value = null;
  try {
    await call(`${API}.set_purpose`, {
      name: props.name,
      purpose: chosenPurpose.value,
    });
    notice.value = {
      ok: true,
      text: __("Purpose changed; the chat went to its team."),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function readAgain() {
  busy.value = "read";
  notice.value = null;
  try {
    await call(`${API}.read_again`, { name: props.name });
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not read")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function acceptSuggestion() {
  busy.value = "suggest";
  notice.value = null;
  try {
    await call(`${API}.accept_suggestion`, { name: props.name });
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not done")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function dismissSuggestion() {
  try {
    await call(`${API}.dismiss_suggestion`, { name: props.name });
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  }
  await load();
}

async function createLead() {
  busy.value = "lead";
  notice.value = null;
  try {
    const lead = (await call(`${API}.create_lead`, { name: props.name })) as {
      lead: string;
      created: boolean;
    };
    notice.value = {
      ok: true,
      text: lead.created
        ? __("ERP lead {0} made.", lead.lead)
        : __("Linked to the existing ERP lead {0}.", lead.lead),
    };
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("No lead made")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function summarise() {
  busy.value = "summary";
  notice.value = null;
  try {
    const answer = (await call(`${API}.summarise`, { name: props.name })) as {
      subject: string;
      summary: string;
    };
    notice.value = {
      ok: true,
      text: [answer.subject, answer.summary].filter(Boolean).join(": "),
    };
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not summarised")) };
  } finally {
    busy.value = "";
  }
}

function modeLabel(mode: string) {
  return (
    { Off: __("Off"), Suggest: __("Suggest"), Automatic: __("Automatic") }[
      mode
    ] || mode
  );
}

async function openTemplates() {
  templatesOpen.value = true;
  try {
    const answer = (await call(`${API}.get_templates`, {
      name: props.name,
    })) as { templates: typeof templates.value };
    templates.value = answer.templates;
    if (!chosen.value && templates.value.length)
      chosen.value = templates.value[0].name;
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  }
}

async function sendTemplate() {
  if (!chosenTemplate.value) return;
  busy.value = "template";
  notice.value = null;
  try {
    await call(`${API}.send_template`, {
      name: props.name,
      template: chosen.value,
      values: blanks.value.map((b) => b.trim()),
    });
    templatesOpen.value = false;
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not sent")) };
  } finally {
    busy.value = "";
  }
  await load(true);
}

async function takeOver() {
  busy.value = "take";
  notice.value = null;
  try {
    await call(`${API}.take_over`, { name: props.name });
    notice.value = { ok: true, text: __("The chat is yours; the AI stopped.") };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not taken over")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function giveBack() {
  busy.value = "back";
  notice.value = null;
  try {
    await call(`${API}.give_back_to_ai`, { name: props.name });
    notice.value = {
      ok: true,
      text: __("The AI has the chat again; it answers their next message."),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not given back")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function closeChat() {
  busy.value = "close";
  notice.value = null;
  try {
    await call(`${API}.close_chat`, { name: props.name });
    notice.value = {
      ok: true,
      text: __("The chat is closed; their next message opens it again."),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not closed")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function moveToSupport() {
  confirmMove.value = false;
  if (!chat.value?.ticket) return;
  busy.value = "move";
  notice.value = null;
  try {
    await call(`${API}.move_to_support`, { ticket: chat.value.ticket });
    emit("changed");
    router.push({
      name: "TicketAgent",
      params: { ticketId: chat.value.ticket },
    });
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not moved")) };
  } finally {
    busy.value = "";
  }
}

async function markSpam() {
  confirmSpam.value = false;
  busy.value = "spam";
  notice.value = null;
  try {
    await call(`${API}.mark_spam`, { name: props.name });
    notice.value = { ok: true, text: __("Marked as spam; the ticket closed.") };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not marked")) };
  } finally {
    busy.value = "";
  }
  await load();
}

async function clearSpam() {
  busy.value = "spam";
  notice.value = null;
  try {
    await call(`${API}.clear_spam`, { name: props.name });
    notice.value = {
      ok: true,
      text: __(
        "Not spam any more: the contact's next message opens a new ticket."
      ),
    };
    emit("changed");
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not changed")) };
  } finally {
    busy.value = "";
  }
  await load();
}

function openTicket(name?: string | Event) {
  const ticket = typeof name === "string" ? name : chat.value?.ticket;
  if (ticket)
    router.push({ name: "TicketAgent", params: { ticketId: ticket } });
}

// a new message in this chat (or a delivery tick) reloads it at once
const { $socket } = globalStore();
function onLive(event: { conversation: string }) {
  if (event?.conversation === props.name && !sending.value) load();
}

let timer: number | undefined;
onMounted(() => {
  load(true);
  $socket?.on("helpdesk:chat-message", onLive);
  timer = window.setInterval(() => {
    if (!sending.value) load();
  }, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", onLive);
  window.clearInterval(timer);
});
watch(asNote, () => (notice.value = null));
// typing over the box empties it of the AI's draft
watch(draft, (text) => {
  if (!text.trim()) fromAI.value = false;
});
// a template's blanks: one box per {{n}}
watch(chosenTemplate, (t) => {
  blanks.value = Array.from({ length: t?.blanks || 0 }, () => "");
});
</script>
