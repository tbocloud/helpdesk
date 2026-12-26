<template>
  <div ref="chatRoot" class="flex h-full min-h-0">
    <div class="flex min-w-0 flex-1 flex-col">
      <!-- header -->
      <div
        class="flex flex-wrap items-center gap-2 border-b border-outline-gray-2 px-4 py-2.5"
      >
        <Button
          class="md:hidden"
          variant="ghost"
          :label="__('Back')"
          icon-left="lucide-arrow-left"
          @click="emit('back')"
        />
        <div v-if="chat" class="min-w-0 flex-1">
          <div class="truncate text-lg font-semibold text-ink-gray-9">
            {{ chat.contact_name }}
          </div>
          <!-- a mail thread's subject (phase 44) -->
          <div
            v-if="chat.mail && chat.subject"
            class="truncate text-base text-ink-gray-7"
            :title="chat.subject"
          >
            {{ chat.subject }}
          </div>
          <div class="flex flex-wrap items-center gap-1">
            <Badge :label="chat.channel" theme="gray" size="sm" />
            <Badge
              :label="stateLabel(chat.state)"
              :theme="chat.state === 'AI talking' ? 'blue' : 'gray'"
              size="sm"
            />
            <Badge
              v-if="chat.window"
              :label="windowText"
              :theme="
                chat.window.open
                  ? 'green'
                  : chat.window.people
                  ? 'orange'
                  : 'red'
              "
              size="sm"
            />
          </div>
        </div>
        <div v-if="chat" class="flex flex-wrap gap-2">
          <Button
            v-if="chat.state === 'AI talking'"
            :label="__('I\'ll answer')"
            :loading="busy === 'take'"
            @click="takeOver"
          />
          <!-- a chat with a person, given back to the AI: with its ticket or without -->
          <Button
            v-if="data?.can_give_back"
            :label="__('Back to the AI')"
            :loading="busy === 'back'"
            @click="giveBack"
          />
          <Button
            v-if="data?.can_close"
            :label="__('Close chat')"
            :loading="busy === 'close'"
            @click="closeChat"
          />
          <Button
            v-if="data?.can_move_to_support"
            :label="__('Move to Support')"
            :loading="busy === 'move'"
            @click="confirmMove = true"
          />
          <Button
            v-if="!data?.spam"
            :label="__('Mark as spam')"
            :loading="busy === 'spam'"
            @click="confirmSpam = true"
          />
          <Button
            v-else
            :label="__('Not spam')"
            :loading="busy === 'spam'"
            @click="clearSpam"
          />
          <Button
            :label="__('Summarise')"
            :loading="busy === 'summary'"
            @click="summarise"
          />
          <!-- the side column, with the lead, shows on wide screens only -->
          <Button
            v-if="purpose?.can_create_lead && !purpose?.lead"
            :class="!noInfo && 'lg:hidden'"
            :label="__('Create lead')"
            :loading="busy === 'lead'"
            @click="createLead"
          />
          <Button
            v-if="chat.ticket"
            variant="ghost"
            :label="__('Ticket #{0}', chat.ticket)"
            @click="openTicket"
          />
        </div>
      </div>

      <!-- phase 34: the chat's purpose, as the AI read it or a person chose; a person may change it -->
      <div
        v-if="purpose"
        class="flex flex-wrap items-center gap-2 border-b border-outline-gray-1 px-4 py-2 text-p-sm"
      >
        <span class="text-ink-gray-5">{{ __("Purpose") }}</span>
        <Badge
          v-if="purpose.unsure"
          :label="__('AI unsure')"
          theme="orange"
          size="sm"
        />
        <select
          v-model="chosenPurpose"
          class="rounded border border-outline-gray-2 px-2 py-1 text-p-sm"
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
        <span v-if="purpose.purpose && !purpose.set_by" class="text-ink-gray-5">
          {{ __("AI, {0}% sure", String(purpose.sure)) }}
        </span>
        <span v-else-if="purpose.set_by" class="text-ink-gray-5">
          {{ __("set by {0}", purpose.set_by) }}
        </span>
        <span v-if="purpose.mode" class="text-ink-gray-5">
          · {{ __("AI: {0}", modeLabel(purpose.mode)) }}
        </span>
        <span
          v-if="purpose.lead"
          class="text-ink-gray-5"
          :class="!noInfo && 'lg:hidden'"
        >
          · {{ __("ERP lead {0}", purpose.lead) }}
        </span>
        <Button
          size="sm"
          variant="ghost"
          :label="__('Read again')"
          :loading="busy === 'read'"
          @click="readAgain"
        />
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
            ? 'bg-surface-green-1 text-ink-green-4'
            : 'bg-surface-red-1 text-ink-red-4'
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
        @open-mail="openMail"
      >
        <template #top>
          <div v-if="!data && loading" class="text-p-sm text-ink-gray-5">
            {{ __("Loading…") }}
          </div>
        </template>
      </ChannelChat>

      <!-- reply box, in the channel's look -->
      <ChatComposer
        v-model="draft"
        v-model:note="asNote"
        :channel-key="chat?.channel_key || ''"
        :sending="sending"
        :locked="windowClosed"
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
            class="mb-1 text-xs text-ink-blue-3"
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
                class="!h-11 !w-11"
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
        </template>
        <template #below>
          <div class="mt-2 flex flex-wrap items-center gap-3">
            <Button
              size="sm"
              variant="subtle"
              icon-left="lucide-sparkles"
              :label="__('AI draft')"
              :loading="busy === 'draft'"
              :disabled="sending || asNote || windowClosed"
              @click="aiDraft"
            />
            <span
              v-if="!asNote && chat?.state === 'AI talking'"
              class="text-p-sm text-ink-gray-6"
            >
              {{ __("Sending takes the chat over from the AI.") }}
            </span>
          </div>
        </template>
      </ChatComposer>
    </div>

    <!-- context -->
    <aside
      v-if="data"
      class="hidden w-72 shrink-0 overflow-y-auto border-l border-outline-gray-2 px-4 py-3"
      :class="!noInfo && 'lg:block'"
      :aria-label="__('About this chat')"
    >
      <div class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Contact") }}
        </div>
        <div class="text-base text-ink-gray-9">
          {{ data.contact.name || "—" }}
        </div>
        <div v-if="data.contact.phone" class="text-p-sm text-ink-gray-7">
          {{ data.contact.phone }}
        </div>
        <div v-if="data.contact.email" class="text-p-sm text-ink-gray-7">
          {{ data.contact.email }}
        </div>
        <div v-if="data.contact.customer" class="text-p-sm text-ink-gray-7">
          {{ __("Customer") }}: {{ data.contact.customer }}
        </div>
        <div
          v-if="!data.contact.verified"
          class="mt-1 text-xs italic text-ink-gray-6"
        >
          {{ __("The email or phone was typed in the chat; not verified.") }}
        </div>
      </div>
      <div v-if="data.ticket" class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Ticket") }}
        </div>
        <button
          type="button"
          class="text-left text-base text-ink-blue-3 underline"
          @click="openTicket"
        >
          #{{ data.ticket.name }} {{ data.ticket.subject }}
        </button>
        <div class="text-p-sm text-ink-gray-7">
          {{ data.ticket.status }} · {{ data.ticket.priority }}
        </div>
        <div v-if="data.ticket.team" class="text-p-sm text-ink-gray-7">
          {{ __("Team") }}: {{ data.ticket.team }}
        </div>
        <div class="text-p-sm text-ink-gray-7">
          {{ __("With") }}:
          {{
            data.ticket.assignees.map((a) => a.name).join(", ") ||
            __("nobody yet")
          }}
        </div>
      </div>
      <div v-if="fromTheChat" class="mb-4">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("From the chat") }}
        </div>
        <div v-if="purpose.name" class="text-p-sm text-ink-gray-7">
          {{ __("Name") }}: {{ purpose.name }}
        </div>
        <div v-if="purpose.company" class="text-p-sm text-ink-gray-7">
          {{ __("Company") }}: {{ purpose.company }}
        </div>
        <div v-if="purpose.language" class="text-p-sm text-ink-gray-7">
          {{ __("Language") }}: {{ purpose.language }}
        </div>
        <div
          v-for="(value, key) in purpose.details"
          :key="key"
          class="text-p-sm text-ink-gray-7"
        >
          {{ key }}: {{ value }}
        </div>
      </div>
      <div
        v-if="purpose && (purpose.lead || purpose.can_create_lead)"
        class="mb-4"
      >
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("ERP lead") }}
        </div>
        <div v-if="purpose.lead" class="text-p-sm text-ink-gray-8">
          {{ purpose.lead }}
          <span v-if="purpose.lead_owner" class="text-ink-gray-5">
            · {{ purpose.lead_owner }}
          </span>
        </div>
        <Button
          v-else
          size="sm"
          :label="__('Create lead')"
          :loading="busy === 'lead'"
          @click="createLead"
        />
      </div>
      <div v-if="data.earlier.length">
        <div class="mb-1 text-xs uppercase text-ink-gray-5">
          {{ __("Earlier tickets") }}
        </div>
        <button
          v-for="t in data.earlier"
          :key="t.name"
          type="button"
          class="block text-left text-p-sm text-ink-blue-3 underline"
          @click="openTicket(t.name)"
        >
          #{{ t.name }} {{ t.subject }} ({{ t.status }})
        </button>
      </div>
    </aside>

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
import ChatComposer from "@/components/channel-chat/ChatComposer.vue";
import type { ChatMessage } from "@/components/channel-chat/types";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { globalStore } from "@/stores/globalStore";
import {
  Badge,
  Button,
  Dialog,
  FileUploader,
  LoadingIndicator,
  call,
  dayjs,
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
import { peopleLeft, type ReplyWindow } from "./replyWindow";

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

const { chatRoot, noInfo } = useChatInfo();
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
const view = ref<InstanceType<typeof ChannelChat> | null>(null);
// "Show the whole mail" (phase 44)
const mailOpen = ref(false);
const mailLoading = ref(false);
const mailHtml = ref("");

const chat = computed(() => data.value?.conversation || null);
const purpose = computed(() => data.value?.purpose || null);
// what the customer gave in the chat: name, company, language and the purpose's details
const fromTheChat = computed(() => {
  const p = purpose.value;
  return (
    !!p &&
    !!(p.name || p.company || p.language || Object.keys(p.details || {}).length)
  );
});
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
const windowText = computed(() => {
  const w = chat.value?.window;
  if (!w) return "";
  if (w.people) return peopleLeft(w.people_until || null);
  if (!w.open) return __("Window closed");
  const hours = Math.max(dayjs(w.closes_at).diff(dayjs(), "hour"), 0);
  return hours < 1 ? __("Closes soon") : __("Closes in {0} h", String(hours));
});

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

function stateLabel(state: string) {
  return (
    {
      "AI talking": __("AI talking"),
      "With a person": __("With a person"),
      Closed: __("Closed"),
    }[state] || state
  );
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
