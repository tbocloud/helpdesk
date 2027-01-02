<template>
  <div class="flex h-full flex-col">
    <LayoutHeader :title="__('Messages')" :subtitle="subtitle">
      <template #right-header>
        <Button
          size="sm"
          variant="subtle"
          icon-left="lucide-clock"
          :label="__('Waiting for a reply')"
          @click="router.push({ name: 'MessagesWaiting' })"
        />
        <Button
          v-if="auth.isAdmin || auth.isManager"
          size="sm"
          variant="subtle"
          icon-left="lucide-bar-chart-3"
          :label="__('Report')"
          @click="router.push({ name: 'MessagesReport' })"
        />
        <Button
          v-if="canNotify"
          size="sm"
          :variant="notifyOn ? 'subtle' : 'solid'"
          :icon-left="notifyOn ? 'lucide-bell' : 'lucide-bell-off'"
          :label="notifyOn ? __('Notifications on') : __('Notify me')"
          @click="toggleNotify"
        />
      </template>
    </LayoutHeader>
    <div class="flex min-h-0 flex-1">
      <!-- the conversations -->
      <section
        class="flex w-full flex-col border-r border-outline-gray-2 bg-surface-base md:w-[22.5rem] md:shrink-0"
        :class="{ 'hidden md:flex': selected }"
        :aria-label="__('Conversations')"
      >
        <!-- phase 36.1: TBO Chat deliveries that were not processed, for admins -->
        <a
          v-if="failedEvents"
          href="/app/hd-chatwoot-event?status=Failed"
          target="_blank"
          class="mx-4 mt-3 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm inbox-alert hover:underline"
        >
          {{
            __(
              "{0} messages from TBO Chat were not processed in the last {1} days. Open the list.",
              String(failedEvents),
              String(failedDays)
            )
          }}
        </a>
        <div
          class="flex items-stretch gap-5 border-b border-outline-gray-2 px-4"
        >
          <button
            v-for="v in tabs"
            :key="v.value"
            type="button"
            class="inbox-tab"
            :aria-pressed="view === v.value"
            @click="setView(v.value)"
          >
            {{ v.label }}
          </button>
          <Dropdown :options="moreViews" placement="right">
            <button
              type="button"
              class="inbox-tab inline-flex items-center gap-1"
              :aria-pressed="!!moreLabel"
            >
              {{ moreLabel || __("More") }}
              <LucideChevronDown class="size-3.5" aria-hidden="true" />
            </button>
          </Dropdown>
        </div>
        <div class="flex gap-2 px-4 py-3">
          <TextInput
            v-model="search"
            class="min-w-0 flex-1"
            type="search"
            :placeholder="__('Name, phone, text or ticket')"
            :aria-label="__('Search')"
            :debounce="400"
          />
          <select
            v-model="channel"
            class="h-8 w-32 shrink-0 rounded border-0 bg-surface-gray-2 py-0 pl-2 pr-7 text-p-sm text-ink-gray-8"
            :aria-label="__('Channel')"
          >
            <option value="">{{ __("All channels") }}</option>
            <option v-for="c in channels" :key="c.value" :value="c.value">
              {{ c.label }}
            </option>
          </select>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
          <div
            v-if="loading && !rows.length"
            class="px-2 py-4 text-p-sm text-ink-gray-6"
          >
            {{ __("Loading…") }}
          </div>
          <div
            v-if="loadError"
            class="m-2 rounded-lg bg-surface-red-1 px-3 py-2 text-p-sm inbox-alert"
            role="alert"
          >
            {{ loadError }}
          </div>
          <div
            v-else-if="!loading && !rows.length"
            class="px-2 py-4 text-p-sm text-ink-gray-6"
          >
            {{
              view === "answer" && !search && !channel
                ? __("Nobody is waiting for a reply.")
                : __("No conversations here.")
            }}
          </div>
          <template v-for="(r, i) in rows" :key="r.key">
            <h2
              v-if="r.group && r.group !== rows[i - 1]?.group"
              class="px-2 pb-1.5 pt-3 text-xs font-semibold text-ink-gray-6"
            >
              {{ groupLabel(r.group) }}
            </h2>
            <InboxListRow
              :row="r"
              :open="selected === r.key"
              @click="open(r.key)"
            />
          </template>
          <div v-if="hasMore" class="p-2">
            <Button
              :label="__('More')"
              class="w-full"
              :loading="loading"
              @click="load(true)"
            />
          </div>
        </div>
      </section>

      <!-- the chat -->
      <section
        class="min-w-0 flex-1 bg-surface-base"
        :class="{ 'hidden md:flex': !selected, flex: selected }"
        :aria-label="__('Chat')"
      >
        <CustomerChatThread
          v-if="selected.startsWith(ERP_KEY)"
          :key="selected"
          :name="selected.slice(ERP_KEY.length)"
          class="min-w-0 flex-1"
          @back="close"
          @changed="refreshList"
        />
        <ChatThread
          v-else-if="selected"
          :key="`m-${selected}`"
          :name="selected"
          class="min-w-0 flex-1"
          @back="close"
          @changed="refreshList"
        />
        <div
          v-else
          class="flex flex-1 items-center justify-center p-8 text-p-base text-ink-gray-6"
        >
          {{ __("Pick a conversation.") }}
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { useAuthStore } from "@/stores/auth";
import { globalStore } from "@/stores/globalStore";
import { useDebounceFn } from "@vueuse/core";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import InboxListRow from "@/components/inbox/InboxListRow.vue";
import { sortRows, type InboxRow } from "@/components/inbox/inbox";
import CustomerChatThread from "@/pages/customer-chats/CustomerChatThread.vue";
import { Button, Dropdown, TextInput, call, usePageMeta } from "frappe-ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideChevronDown from "~icons/lucide/chevron-down";
import ChatThread from "./ChatThread.vue";
import type { ReplyWindow } from "./replyWindow";

const API = "helpdesk.api.messages";
const ERP_API = "helpdesk.api.customer_chats";
// an ERP chat's place in the address and the list: its name after this
const ERP_KEY = "erp:";
const ERP = "erp";
// live updates do the work; this only covers a lost socket
const REFRESH_MS = 60000;
const NOTIFY_KEY = "hd-messages-notify";

type Row = {
  name: string;
  contact_name: string;
  channel: string;
  channel_key: string;
  assignees: { user: string; name: string }[];
  last_message: string;
  last_message_at: string | null;
  unread: boolean;
  state: string;
  window: ReplyWindow | null;
  waiting_minutes: number;
  overdue: boolean;
  // "To answer": soon, waiting or over (the reply time)
  group: "" | "soon" | "waiting" | "over";
  spam: boolean;
  purpose: string;
  purpose_unsure: boolean;
  ai_draft: boolean;
  ai_suggestion: string;
  // a mail thread and its subject (phase 44)
  mail: boolean;
  subject: string;
};
type ErpRow = {
  name: string;
  customer: string;
  user: string;
  title: string;
  state: string;
  asked_for_person: boolean;
  assignees: { user: string; name: string }[];
  last_message: string;
  last_message_at: string | null;
};
type Page<T> = { data: T[]; next_cursor: number | null };

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const tabs = [
  { value: "answer", label: __("To answer") },
  { value: "mine", label: __("Mine") },
  { value: "ai", label: __("With the AI") },
];
const otherViews = computed(() => {
  const all = [
    { value: "team", label: __("My teams") },
    { value: "unassigned", label: __("Unassigned") },
    { value: "spam", label: __("Spam") },
  ];
  if (auth.isAdmin || auth.isManager)
    all.push({ value: "all", label: __("All") });
  return all;
});
const moreViews = computed(() =>
  otherViews.value.map((v) => ({
    label: v.label,
    onClick: () => setView(v.value),
  }))
);
const moreLabel = computed(
  () => otherViews.value.find((v) => v.value === view.value)?.label || ""
);

// the customers' ERP chats beside the channels, for those who may see them
const ERP_VIEWS: Record<string, string> = {
  answer: "waiting",
  mine: "mine",
  ai: "ai",
  all: "all",
};
const channels = computed(() => {
  const all = [
    { value: "Channel::Whatsapp", label: __("WhatsApp") },
    { value: "Channel::Instagram", label: __("Instagram") },
    { value: "Channel::FacebookPage", label: __("Facebook") },
    { value: "Channel::WebWidget", label: __("Website") },
    { value: "Channel::Email", label: __("Email") },
  ];
  if (auth.canUseCustomerChats)
    all.push({ value: ERP, label: __("ERP support") });
  return all;
});

const asView = (value: unknown) =>
  // an older link's "waiting" is "To answer" now
  !value || value === "waiting" ? "answer" : String(value);
const view = ref<string>(asView(route.query.view));
const search = ref("");
const selected = ref<string>((route.query.c as string) || "");
const channel = ref("");
const messageRows = ref<InboxRow[]>([]);
const erpRows = ref<InboxRow[]>([]);
const messagesNext = ref<number | null>(null);
const erpNext = ref<number | null>(null);
const hasMore = computed(
  () => messagesNext.value != null || erpNext.value != null
);
const rows = computed(() =>
  sortRows([...messageRows.value, ...erpRows.value], view.value === "answer")
);
const subtitle = computed(() => {
  const soon = rows.value.filter((r) => r.group === "soon").length;
  if (view.value !== "answer" || !soon)
    return auth.canUseCustomerChats
      ? __(
          "WhatsApp, Instagram, Facebook, website and ERP support in one place."
        )
      : __("WhatsApp, Instagram, Facebook and the website chat in one place.");
  return soon === 1
    ? __("1 chat needs a reply within 4 hours.")
    : __("{0} chats need a reply within 4 hours.", String(soon));
});

const loading = ref(false);
const loadError = ref("");
// a slower, older answer never overwrites a newer one (a view switched while it loaded)
let asked = 0;

const names = (people: { name: string }[]) =>
  (people || []).map((p) => p.name).join(", ");

function messageRow(r: Row): InboxRow {
  return {
    key: r.name,
    source: "messages",
    name: r.name,
    title: r.contact_name,
    channelKey: r.channel_key,
    channel: r.channel,
    subject: r.mail ? r.subject : "",
    preview: r.last_message,
    at: r.last_message_at,
    unread: r.unread,
    window: r.window,
    group: r.group,
    about: r.purpose,
    people:
      r.state === "AI talking"
        ? __("The AI")
        : names(r.assignees) || __("Nobody yet"),
    holder:
      r.state === "AI talking"
        ? "ai"
        : r.assignees?.length
        ? "person"
        : "nobody",
    flag: flagOf(r),
  };
}

function flagOf(r: Row) {
  if (r.spam) return __("Spam");
  if (r.overdue) return __("Late");
  if (r.ai_suggestion) return __("AI suggestion");
  if (r.ai_draft) return __("AI draft");
  return r.purpose_unsure ? __("Check purpose") : "";
}

function erpRow(r: ErpRow): InboxRow {
  return {
    key: ERP_KEY + r.name,
    source: "erp",
    name: r.name,
    title: r.customer || r.user,
    channelKey: ERP,
    channel: __("ERP support"),
    subject: r.title,
    preview: r.last_message,
    at: r.last_message_at,
    unread: false,
    window: null,
    group: view.value === "answer" ? "waiting" : "",
    about: __("ERP support"),
    people: names(r.assignees) || r.user,
    holder: r.assignees?.length ? "person" : "",
    flag: r.asked_for_person ? __("Asked for a person") : "",
  };
}

/** The first page of both lists, or with `more` the next of each. One list failing leaves the
 * other's chats shown, with the reason above them. */
async function load(more = false) {
  const ask = ++asked;
  loading.value = true;
  const erpView = auth.canUseCustomerChats ? ERP_VIEWS[view.value] : undefined;
  const wantMessages =
    channel.value !== ERP && (!more || messagesNext.value != null);
  const wantErp =
    !!erpView &&
    (!channel.value || channel.value === ERP) &&
    (!more || erpNext.value != null);
  const [messages, erp] = await Promise.allSettled([
    wantMessages
      ? (call(`${API}.get_conversations`, {
          view: view.value,
          search: search.value,
          channel: channel.value,
          cursor: more ? messagesNext.value : 0,
        }) as Promise<Page<Row>>)
      : null,
    wantErp
      ? (call(`${ERP_API}.get_customer_chats`, {
          view: erpView,
          search: search.value,
          cursor: more ? erpNext.value : 0,
        }) as Promise<Page<ErpRow>>)
      : null,
  ]);
  if (ask !== asked) return;
  const failed = [messages, erp].find((r) => r.status === "rejected");
  loadError.value = failed
    ? errorText((failed as PromiseRejectedResult).reason, __("Not loaded"))
    : "";
  if (messages.status === "fulfilled" && (messages.value || !more)) {
    const page = (messages.value?.data || []).map(messageRow);
    messageRows.value = more ? joined(messageRows.value, page) : page;
    messagesNext.value = messages.value?.next_cursor ?? null;
  }
  if (erp.status === "fulfilled" && (erp.value || !more)) {
    const page = (erp.value?.data || []).map(erpRow);
    erpRows.value = more ? joined(erpRows.value, page) : page;
    erpNext.value = erp.value?.next_cursor ?? null;
  }
  loading.value = false;
}

// a chat that moved between two pages meanwhile shows once
function joined(before: InboxRow[], page: InboxRow[]) {
  const fresh = new Set(page.map((r) => r.key));
  return [...before.filter((r) => !fresh.has(r.key)), ...page];
}

function refreshList() {
  load();
}

// phase 36.1: deliveries from TBO Chat that were not processed (admins may read the event log)
const failedEvents = ref(0);
const failedDays = ref(7);

async function loadFailedEvents() {
  if (!auth.isAdmin) return;
  try {
    const data = (await call(`${API}.get_failed_events`)) as {
      failed: number;
      days: number;
    };
    failedEvents.value = data.failed;
    failedDays.value = data.days;
  } catch {
    // the list works without it
  }
}

function setView(value: string) {
  view.value = value;
}

function open(name: string) {
  selected.value = name;
}

function close() {
  selected.value = "";
}

function groupLabel(group: InboxRow["group"]) {
  if (group === "soon") return __("Reply soon");
  if (group === "over") return __("Reply time is over");
  return __("Waiting");
}

// the view and the open chat stay in the address, so a link or a reload keeps them
watch([view, selected], () => {
  router.replace({
    query: { ...route.query, view: view.value, c: selected.value || undefined },
  });
});
watch([view, search, channel], () => {
  // the last view's rows never stand under the new view's name
  messageRows.value = [];
  erpRows.value = [];
  messagesNext.value = erpNext.value = null;
  refreshList();
});
// a link to a view or a chat, while this page is open (Copilot's Today card)
watch(
  () => route.query,
  (query) => {
    // the address of the page being opened next is not this one's
    if (route.name !== "Messages") return;
    if (query.view) view.value = asView(query.view);
    if (query.c) selected.value = String(query.c);
  }
);

// --- live updates and notifications --------------------------------------------------------

const { $socket } = globalStore();
const refreshSoon = useDebounceFn(refreshList, 700);
const canNotify = typeof window !== "undefined" && "Notification" in window;
const notifyOn = ref(readNotify());

// a per-person convenience: remembered in this browser only
function readNotify() {
  try {
    return (
      canNotify &&
      Notification.permission === "granted" &&
      localStorage.getItem(NOTIFY_KEY) === "1"
    );
  } catch {
    return false;
  }
}

async function toggleNotify() {
  if (notifyOn.value) {
    notifyOn.value = false;
  } else {
    const permission =
      Notification.permission === "granted"
        ? "granted"
        : await Notification.requestPermission();
    notifyOn.value = permission === "granted";
  }
  try {
    localStorage.setItem(NOTIFY_KEY, notifyOn.value ? "1" : "0");
  } catch {
    // private window: it lasts for this visit only
  }
}

function onLive(event: { conversation: string; direction: string }) {
  refreshSoon();
  // a customer wrote, and the person isn't looking at that chat: tell them, without the text
  const looking = !document.hidden && selected.value === event?.conversation;
  if (event?.direction === "In" && notifyOn.value && !looking) {
    const note = new Notification(__("New message"), {
      body: __("A customer wrote in Messages."),
      tag: `hd-messages-${event.conversation}`,
    });
    note.onclick = () => {
      window.focus();
      open(event.conversation);
      note.close();
    };
  }
}

let timer: number | undefined;
onMounted(() => {
  refreshList();
  loadFailedEvents();
  // the server checks this person may read conversations before letting them in
  $socket?.emit("doctype_subscribe", "HD Chat Conversation");
  $socket?.on("helpdesk:chat-message", onLive);
  // sent to each person who may see the ERP chats (their own room)
  $socket?.on("helpdesk:customer-chat", refreshSoon);
  timer = window.setInterval(refreshList, REFRESH_MS);
});
onBeforeUnmount(() => {
  $socket?.off("helpdesk:chat-message", onLive);
  $socket?.off("helpdesk:customer-chat", refreshSoon);
  $socket?.emit("doctype_unsubscribe", "HD Chat Conversation");
  window.clearInterval(timer);
});

usePageMeta(() => ({ title: __("Messages") }));
</script>

<style>
@import "@/components/inbox/tabs.css";
</style>
