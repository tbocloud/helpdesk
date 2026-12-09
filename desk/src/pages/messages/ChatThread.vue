<template>
  <div class="flex h-full min-h-0">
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
            v-if="chat.ticket"
            variant="ghost"
            :label="__('Ticket #{0}', chat.ticket)"
            @click="openTicket"
          />
        </div>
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
              isWhatsApp
                ? __(
                    "The 24-hour window closed {0}. WhatsApp takes only an approved template now. You can still add an internal note.",
                    closedWhen
                  )
                : chat?.window?.direct
                ? __(
                    "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here: reply by email. You can still add an internal note.",
                    closedWhen
                  )
                : __(
                    "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here; a person may still answer in TBO Chat within 7 days. You can still add an internal note.",
                    closedWhen
                  )
            }}
            <Button
              v-if="isWhatsApp"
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
      class="hidden w-72 shrink-0 overflow-y-auto border-l border-outline-gray-2 px-4 py-3 lg:block"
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

    <Dialog
      v-model="confirmSpam"
      :options="{
        title: __('Mark as spam?'),
        message: __(
          'The ticket closes and the chat closes in TBO Chat. New messages from this contact are still kept, but open no ticket and get no AI reply until someone presses Not spam.'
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
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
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
  spam: { by: string; at: string | null } | null;
};

const props = defineProps<{ name: string }>();
const emit = defineEmits<{ (e: "back"): void; (e: "changed"): void }>();
const router = useRouter();

const data = ref<Data | null>(null);
const loading = ref(false);
const sending = ref(false);
const busy = ref<"" | "take" | "move" | "template" | "spam">("");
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

const chat = computed(() => data.value?.conversation || null);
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
  } catch (err) {
    notice.value = { ok: false, text: errorText(err, __("Not loaded")) };
  } finally {
    loading.value = false;
  }
  // a new message scrolls into view only when the person was already at the bottom
  if (scroll || atBottom) await scrollToEnd();
}

function isAtBottom() {
  return view.value?.isAtBottom() ?? true;
}

async function scrollToEnd() {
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
    if (draft.value.trim() === text) draft.value = "";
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
// a template's blanks: one box per {{n}}
watch(chosenTemplate, (t) => {
  blanks.value = Array.from({ length: t?.blanks || 0 }, () => "");
});
</script>
