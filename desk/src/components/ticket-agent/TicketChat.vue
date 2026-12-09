<template>
  <!-- the chat a ticket came from, in its channel's look (phase 39): the whole chat, the part
       before this ticket folded, and the reply box -->
  <div class="flex min-h-0 flex-1 flex-col">
    <div class="chl-head" :class="`chl-${look.name}`">
      <span class="chl-head-avatar" aria-hidden="true">
        <span>{{ initials(contactName) }}</span>
      </span>
      <div class="min-w-0 flex-1">
        <div class="truncate text-[15px] font-semibold">{{ contactName }}</div>
        <div class="chl-head-sub truncate">{{ subline }}</div>
      </div>
      <Badge
        v-if="windowText"
        :label="windowText"
        :theme="windowTheme"
        size="md"
      />
      <Button
        v-if="chat.open_in_messages"
        size="sm"
        variant="subtle"
        :label="__('Open in Messages')"
        @click="openInMessages"
      >
        <template #suffix>
          <LucideExternalLink class="size-3.5" aria-hidden="true" />
        </template>
      </Button>
    </div>

    <ChannelChat
      ref="view"
      :messages="chat.messages"
      :channel-key="channelKey"
      :contact-name="contactName"
      :starts-at="chat.starts_at"
      :more-earlier="chat.more_earlier"
      :current-ticket="chat.ticket"
    />

    <ChatComposer
      v-if="chat.reply"
      v-model="draft"
      v-model:note="asNote"
      :channel-key="channelKey"
      :sending="sending"
      :locked="locked"
      :can-send="canSend"
      @send="send"
    >
      <template #above>
        <div
          v-if="notice"
          class="mb-2 rounded-lg px-3 py-2 text-p-sm"
          :class="
            notice.ok
              ? 'bg-surface-green-1 text-ink-green-4'
              : 'bg-surface-red-1 text-ink-red-4'
          "
          role="status"
        >
          {{ notice.text }}
        </div>
        <div
          v-if="windowNote && !asNote"
          class="mb-2 rounded-lg bg-surface-amber-1 px-3 py-2 text-p-sm text-ink-gray-8"
        >
          {{ windowNote }}
          <Button
            v-if="locked && isWhatsApp && chat.open_in_messages"
            class="mt-2"
            size="sm"
            variant="solid"
            :label="__('Send a template in Messages')"
            @click="openInMessages"
          />
        </div>
        <div v-if="!asNote && aiTalking" class="mb-1 text-xs text-ink-gray-6">
          {{ __("Sending takes the chat over from the AI.") }}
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
      <template v-if="chat.reply === 'messages'" #tools>
        <FileUploader
          :upload-args="{ private: true }"
          @success="(f) => attachments.push(f)"
        >
          <template #default="{ openFileSelector, uploading }">
            <Button
              variant="ghost"
              class="!h-11 !w-11"
              :aria-label="uploading ? __('Uploading…') : __('Attach a file')"
              :disabled="uploading || sending || (locked && !asNote)"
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
    </ChatComposer>
    <div
      v-else
      class="flex flex-wrap items-center gap-2 border-t border-outline-gray-2 px-4 py-3 text-p-sm text-ink-gray-7"
    >
      <LucideInfo class="size-4 shrink-0" aria-hidden="true" />
      <span class="min-w-0 flex-1">{{
        chat.why_no_reply || __("Replies to this chat aren't made here.")
      }}</span>
      <Button
        v-if="chat.chat_ticket && chat.chat_ticket !== chat.ticket"
        size="sm"
        variant="subtle"
        :label="__('Open ticket #{0}', chat.chat_ticket)"
        :route="{
          name: 'TicketAgent',
          params: { ticketId: chat.chat_ticket },
        }"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import ChannelChat from "@/components/channel-chat/ChannelChat.vue";
import ChatComposer from "@/components/channel-chat/ChatComposer.vue";
import { initials, lookOf } from "@/components/channel-chat/channelLooks";
import type { TicketChat } from "@/components/channel-chat/types";
import { peopleLeft } from "@/pages/messages/replyWindow";
import { globalStore } from "@/stores/globalStore";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import {
  Badge,
  Button,
  FileUploader,
  LoadingIndicator,
  call,
  dayjs,
} from "frappe-ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import LucideExternalLink from "~icons/lucide/external-link";
import LucideInfo from "~icons/lucide/info";
import LucidePaperclip from "~icons/lucide/paperclip";

const props = withDefaults(
  defineProps<{
    chat: TicketChat;
    /** on screen: the panel keeps the chat mounted, hidden, behind other chips and tabs */
    shown?: boolean;
  }>(),
  { shown: true }
);
const emit = defineEmits<{ (e: "reload"): void }>();
const router = useRouter();

// live updates do the work; this only covers a lost socket
const REFRESH_MS = 60000;

const view = ref<InstanceType<typeof ChannelChat> | null>(null);
const draft = ref("");
const asNote = ref(false);
const sending = ref(false);
const attachments = ref<{ file_url: string; file_name: string }[]>([]);
const notice = ref<{ ok: boolean; text: string } | null>(null);
// set by a send: the reload that follows scrolls to the new message
let justSent = false;

const channelKey = computed(() => props.chat.conversation.channel_key);
const look = computed(() => lookOf(channelKey.value));
const contactName = computed(
  () =>
    props.chat.conversation.contact_name ||
    props.chat.contact.name ||
    __("Customer")
);
const isWhatsApp = computed(() => channelKey.value === "Channel::Whatsapp");
const chatWindow = computed(() => props.chat.conversation.window);
const aiTalking = computed(
  () =>
    props.chat.reply === "messages" &&
    props.chat.conversation.state === "AI talking"
);

const subline = computed(() =>
  [
    props.chat.contact.phone,
    look.value.label,
    stateLabel(props.chat.conversation.state),
  ]
    .filter(Boolean)
    .join(" · ")
);

// the Messages reply refuses free text after the window; the ticket's reply goes its own way
const locked = computed(
  () =>
    props.chat.reply === "messages" &&
    !!chatWindow.value &&
    !chatWindow.value.open &&
    !chatWindow.value.people
);
const canSend = computed(
  () =>
    !!(draft.value.trim() || attachments.value.length) &&
    !(locked.value && !asNote.value)
);

const closedWhen = computed(() =>
  chatWindow.value?.closes_at ? dayjs(chatWindow.value.closes_at).fromNow() : ""
);
const windowText = computed(() => {
  const w = chatWindow.value;
  if (!w) return "";
  if (w.people) return peopleLeft(w.people_until || null);
  if (!w.open) return __("Window closed");
  const hours = Math.max(dayjs(w.closes_at).diff(dayjs(), "hour"), 0);
  return hours < 1
    ? __("Reply window: closes soon")
    : __("Reply window: closes in {0} h", String(hours));
});
const windowTheme = computed(() => {
  const w = chatWindow.value;
  return w?.open ? "green" : w?.people ? "orange" : "red";
});
const windowNote = computed(() => {
  const w = chatWindow.value;
  if (!w || w.open) return "";
  if (w.people)
    return __(
      "The 24-hour window closed {0}. Only a person may reply now, until {1} (Meta's Human Agent tag); the AI doesn't.",
      closedWhen.value,
      dayjs(w.people_until).format("D MMM, HH:mm")
    );
  if (props.chat.reply === "ticket")
    return isWhatsApp.value
      ? __(
          "The 24-hour window closed {0}. A reply from here goes as the ticket's update: WhatsApp's update template, or else by email. If neither can reach the customer, a note on the ticket says so.",
          closedWhen.value
        )
      : __(
          "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here: a reply goes by email when the ticket has the customer's email address. If it can't reach them, a note on the ticket says so.",
          closedWhen.value
        );
  if (isWhatsApp.value)
    return __(
      "The 24-hour window closed {0}. WhatsApp takes only an approved template now. You can still add an internal note.",
      closedWhen.value
    );
  return w.direct
    ? __(
        "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here: reply by email. You can still add an internal note.",
        closedWhen.value
      )
    : __(
        "The 24-hour window closed {0}. Instagram and Facebook take no more replies from here; a person may still answer in TBO Chat within 7 days. You can still add an internal note.",
        closedWhen.value
      );
});

function stateLabel(state: string) {
  return (
    {
      "AI talking": __("AI talking"),
      "With a person": __("With a person"),
      Closed: __("Closed"),
    }[state] || state
  );
}

// a ticket's reply and comment take HTML: the text, escaped, a paragraph per blank line
function asHtml(text: string) {
  const escaped = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
  return escaped
    .split(/\n{2,}/)
    .map((p) => `<p>${p.replace(/\n/g, "<br>")}</p>`)
    .join("");
}

async function send() {
  const text = draft.value.trim();
  const files = attachments.value.map((f) => f.file_url);
  if (!canSend.value || sending.value) return;
  // files are added only for a Messages reply; if the ticket moved to Support meanwhile, the
  // ticket's reply can't take them from here, so nothing is sent and nothing is cleared
  if (props.chat.reply !== "messages" && files.length) {
    notice.value = {
      ok: false,
      text: __(
        "This chat's replies now go through the ticket, which can't send these files from here. Remove them to send the text, or attach them with the ticket's Reply."
      ),
    };
    return;
  }
  sending.value = true;
  notice.value = null;
  try {
    if (props.chat.reply === "messages") {
      await call("helpdesk.api.messages.send_message", {
        name: props.chat.conversation.name,
        text,
        private: asNote.value ? 1 : 0,
        files,
      });
    } else if (asNote.value) {
      // a Support ticket's note is a ticket comment
      await call("run_doc_method", {
        dt: "HD Ticket",
        dn: props.chat.ticket,
        method: "new_comment",
        args: { content: asHtml(text), attachments: [] },
      });
    } else {
      // the ticket's own reply: it reaches the chat (helpdesk.chatwoot_bridge)
      await call("run_doc_method", {
        dt: "HD Ticket",
        dn: props.chat.ticket,
        method: "reply_via_agent",
        args: { message: asHtml(text) },
      });
    }
    // only what was sent is cleared: text typed or files added meanwhile stay
    if (draft.value.trim() === text) draft.value = "";
    attachments.value = attachments.value.filter(
      (f) => !files.includes(f.file_url)
    );
    justSent = true;
    emit("reload");
  } catch (err) {
    notice.value = {
      ok: false,
      text: errorText(
        err,
        asNote.value ? __("Note not added") : __("Not sent")
      ),
    };
  } finally {
    sending.value = false;
  }
}

function openInMessages() {
  router.push({
    name: "Messages",
    query: { c: props.chat.conversation.name, view: "all" },
  });
}

// a new message scrolls into view when the person was at the bottom, or just sent one
watch(
  () => props.chat.messages.length,
  (now, before) => {
    if (now === before) return;
    const follow = justSent || view.value?.isAtBottom();
    justSent = false;
    if (follow) view.value?.scrollToEnd();
  },
  { flush: "pre" }
);
watch(asNote, () => (notice.value = null));
// shown again after another chip or tab: the chat had no size while hidden
watch(
  () => props.shown,
  (now, before) => {
    if (now && !before) view.value?.scrollToEnd();
  }
);
watch(
  () => props.chat.ticket,
  () => {
    draft.value = "";
    asNote.value = false;
    attachments.value = [];
    notice.value = null;
    view.value?.scrollToEnd();
  }
);

// a new message in this chat, or a new comment on this ticket, reloads it at once
const { $socket } = globalStore();
function onLive(event: { conversation: string }) {
  if (event?.conversation === props.chat.conversation.name && !sending.value)
    emit("reload");
}
function onComment(event: { ticket_id: string }) {
  if (String(event?.ticket_id) === props.chat.ticket && !sending.value)
    emit("reload");
}

let timer: number | undefined;
onMounted(() => {
  view.value?.scrollToEnd();
  // any agent may join the room; only the conversation's name travels in it
  $socket?.emit("doctype_subscribe", "HD Chat Conversation");
  $socket?.on("helpdesk:chat-message", onLive);
  $socket?.on("helpdesk:ticket-comment", onComment);
  timer = window.setInterval(() => {
    if (!sending.value && !document.hidden) emit("reload");
  }, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", onLive);
  $socket?.off("helpdesk:ticket-comment", onComment);
  $socket?.emit("doctype_unsubscribe", "HD Chat Conversation");
  window.clearInterval(timer);
});
</script>

<style>
.chl-head {
  --chl-head-bg: var(--surface-base);
  --chl-head-ink: var(--ink-gray-9);
  --chl-head-sub: var(--ink-gray-6);
  --chl-head-avatar-bg: var(--surface-gray-3);
  --chl-head-avatar-ink: var(--ink-gray-8);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 12px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--outline-gray-2);
  background: var(--chl-head-bg);
  color: var(--chl-head-ink);
}
.chl-head.chl-whatsapp {
  --chl-head-bg: #f0f2f5;
  --chl-head-ink: #111b21;
  --chl-head-sub: #54656f;
  --chl-head-avatar-bg: #c7d3d9;
  --chl-head-avatar-ink: #3b4a54;
}
.chl-head.chl-instagram {
  --chl-head-bg: #ffffff;
  --chl-head-ink: #0c1014;
  --chl-head-sub: #65676b;
  --chl-head-avatar-bg: #e9d7c7;
  --chl-head-avatar-ink: #5a4636;
}
.chl-head.chl-messenger {
  --chl-head-bg: #ffffff;
  --chl-head-ink: #050505;
  --chl-head-sub: #65676b;
  --chl-head-avatar-bg: #c9d7ee;
  --chl-head-avatar-ink: #233a63;
}
[data-theme="dark"] .chl-head.chl-whatsapp {
  --chl-head-bg: #202c33;
  --chl-head-ink: #e9edef;
  --chl-head-sub: #c5d0d6;
}
[data-theme="dark"] .chl-head.chl-instagram {
  --chl-head-bg: #000000;
  --chl-head-ink: #f5f5f5;
  --chl-head-sub: #a8a8a8;
}
[data-theme="dark"] .chl-head.chl-messenger {
  --chl-head-bg: #18191a;
  --chl-head-ink: #e4e6eb;
  --chl-head-sub: #b0b3b8;
}
.chl-head-sub {
  font-size: 12px;
  color: var(--chl-head-sub);
}
.chl-head-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: var(--chl-head-avatar-bg);
  color: var(--chl-head-avatar-ink);
  font-weight: 600;
  font-size: 14px;
}
/* Instagram: a coloured ring around the picture, as its app draws it */
.chl-head.chl-instagram .chl-head-avatar {
  padding: 2px;
  background: conic-gradient(#f9ce34, #ee2a7b, #6228d7, #f9ce34);
}
.chl-head.chl-instagram .chl-head-avatar > span {
  display: inline-flex;
  width: 100%;
  height: 100%;
  align-items: center;
  justify-content: center;
  border: 2px solid var(--chl-head-bg);
  border-radius: 50%;
  background: var(--chl-head-avatar-bg);
}
</style>
