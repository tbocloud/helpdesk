<template>
  <!-- a chat's messages in its channel's look (phase 39): the Messages screen and the ticket
       page both draw a chat with this, so it looks the same in both places -->
  <div
    ref="scroller"
    class="chl min-h-0 flex-1 overflow-y-auto px-4 py-3 md:px-8"
    :class="[`chl-${look.name}`, { 'chl-wide': inbox }]"
    role="log"
    :aria-label="__('{0} chat', look.label)"
    @scroll.passive="onScroll"
    @load.capture="keepAtEnd"
    @loadedmetadata.capture="keepAtEnd"
  >
    <slot name="top" />
    <div v-if="moreEarlier && (!folded || !startsAt)" class="chl-line">
      {{ __("Older messages aren't shown here.") }}
    </div>
    <div v-if="folded" class="mb-3 flex justify-center">
      <button type="button" class="chl-fold" @click="unfold">
        <LucideChevronUp class="size-4" aria-hidden="true" />
        {{
          hiddenCount === 1
            ? __("Show 1 earlier message")
            : __("Show {0} earlier messages", String(hiddenCount))
        }}
      </button>
    </div>

    <template v-for="row in rows" :key="row.m.name">
      <!-- a new day -->
      <div v-if="row.day" class="flex justify-center">
        <span :class="look.dayChip ? 'chl-day-chip' : 'chl-line'">{{
          row.day
        }}</span>
      </div>
      <!-- where a ticket starts (the whole chat may hold several) -->
      <div v-if="row.ticketLine" class="chl-ticket-line">
        <span aria-hidden="true" class="chl-rule" />
        <router-link
          v-if="row.ticketLine !== currentTicket"
          :to="{ name: 'TicketAgent', params: { ticketId: row.ticketLine } }"
          class="chl-ticket-link"
          >{{ __("Ticket #{0} starts here", row.ticketLine) }}</router-link
        >
        <span v-else class="chl-ticket-here">{{
          __("Ticket #{0} starts here", row.ticketLine)
        }}</span>
        <span aria-hidden="true" class="chl-rule" />
      </div>
      <!-- Chatwoot's history copied in (phase 36.6): one line above the copied messages -->
      <div v-if="row.copiedLine" class="chl-line">
        {{ __("Earlier messages copied from Chatwoot") }}
      </div>

      <!-- Chatwoot's own lines and the system's -->
      <div v-if="row.kind === 'system'" class="my-1.5 flex justify-center">
        <span class="chl-system">
          {{ row.m.text }}
          <span class="chl-system-time">· {{ timeOf(row.m.sent_at) }}</span>
        </span>
      </div>

      <!-- an internal note: never sent -->
      <div v-else-if="row.kind === 'note'" class="chl-note">
        <div class="flex flex-wrap items-baseline gap-x-2">
          <span class="font-semibold">{{
            __("Note, only our team sees this")
          }}</span>
          <span class="chl-note-meta"
            >{{ row.m.author || __("staff") }} ·
            {{ timeOf(row.m.sent_at) }}</span
          >
        </div>
        <div v-if="row.m.text" class="mt-0.5 whitespace-pre-wrap break-words">
          {{ row.m.text }}
        </div>
        <ChatMessageFiles :files="row.m.files" />
      </div>

      <!-- a message: the customer's on the left, ours on the right -->
      <div
        v-else
        class="group flex min-w-0 items-end gap-2"
        :class="[
          row.out ? 'justify-end' : 'justify-start',
          row.first ? 'mt-2' : 'mt-0.5',
        ]"
      >
        <span
          v-if="look.avatars && !row.out"
          class="chl-avatar"
          :class="{ invisible: !row.last }"
          aria-hidden="true"
          >{{ initials(contactName) }}</span
        >
        <div
          class="flex min-w-0 max-w-[78%] flex-col md:max-w-[70%]"
          :class="row.out ? 'order-2 items-end' : 'items-start'"
        >
          <!-- who wrote it, above the run (Instagram, Messenger) -->
          <span
            v-if="
              !look.timeInside && look.name !== 'plain' && row.first && row.out
            "
            class="chl-name chl-name-above"
            :class="row.m.from === 'AI' ? 'chl-name-ai' : 'chl-name-staff'"
            >{{ whoOf(row.m) }}</span
          >
          <div
            class="chl-bubble"
            :class="bubbleClasses(row)"
            :title="fullTimeOf(row.m.sent_at)"
          >
            <!-- who wrote it, inside (WhatsApp; the plain look also says when) -->
            <div
              v-if="look.timeInside && row.first && row.out"
              class="chl-name"
              :class="row.m.from === 'AI' ? 'chl-name-ai' : 'chl-name-staff'"
            >
              {{ whoOf(row.m) }}
            </div>
            <div v-if="look.name === 'plain'" class="chl-meta mb-0.5">
              {{ whoOf(row.m) }} · {{ timeOf(row.m.sent_at) }}
            </div>
            <div
              v-if="row.m.text"
              class="chl-text whitespace-pre-wrap break-words"
            >
              {{ row.m.text }}
            </div>
            <ChatMessageFiles :files="row.m.files" />
            <!-- a mail (phase 44): only its new text shows; the whole mail opens as received -->
            <button
              v-if="row.m.mail"
              type="button"
              class="chl-meta mt-1 underline underline-offset-2 hover:no-underline"
              @click="emit('open-mail', row.m)"
            >
              {{ __("Show the whole mail") }}
            </button>
            <div v-if="row.m.shared && row.m.shared.length" class="chl-card">
              <span class="chl-meta">{{ __("Shared our post") }}</span>
              <span class="font-medium">{{
                row.m.shared.map((item) => item.title).join(", ")
              }}</span>
            </div>
            <!-- WhatsApp: the time and the ticks in the bubble's corner -->
            <div v-if="look.timeInside" class="chl-meta chl-corner">
              {{ timeOf(row.m.sent_at, true) }}
              <Ticks
                v-if="row.out && row.m.status && row.m.status !== 'Failed'"
                :status="row.m.status"
              />
            </div>
          </div>
          <!-- delivery: Failed always, with Meta's reason -->
          <span v-if="failed(row.m)" class="chl-failed" role="status">
            <LucideCircleAlert class="size-3.5" aria-hidden="true" />
            {{ __("Failed: {0}", row.m.error || __("no reason given")) }}
          </span>
          <!-- plain: the status under the bubble, as before -->
          <span
            v-else-if="look.name === 'plain' && row.out && row.m.status"
            class="chl-meta mt-0.5"
          >
            <Ticks :status="row.m.status" with-word />
          </span>
          <!-- Instagram, Messenger: the time under a run; Seen under our last read message,
               even inside a run; Sent or Delivered under our newest while it's unread -->
          <span
            v-else-if="
              !look.timeInside &&
              look.name !== 'plain' &&
              (row.last || receiptOf(row))
            "
            class="chl-meta mt-0.5 flex items-center gap-1"
          >
            <template v-if="row.last">{{
              timeOf(row.m.sent_at, true)
            }}</template>
            <span
              v-if="receiptOf(row) === 'avatar'"
              class="chl-seen-avatar"
              role="img"
              :aria-label="__('Seen by {0}', contactName)"
              >{{ initials(contactName).slice(0, 1) }}</span
            >
            <span v-else-if="receiptOf(row)"
              >{{ row.last ? "· " : "" }}{{ statusWord(row.m.status) }}</span
            >
          </span>
        </div>
        <!-- what can be done with one message: copy, forward to a teammate... -->
        <Dropdown
          v-if="actions"
          :options="actions(row.m)"
          :placement="row.out ? 'right' : 'left'"
        >
          <button
            type="button"
            class="chl-more"
            :aria-label="__('Message actions')"
          >
            <LucideChevronDown class="size-4" aria-hidden="true" />
          </button>
        </Dropdown>
      </div>
    </template>
    <slot name="bottom" />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dateFormat } from "@/utils";
import { Dropdown, dayjsLocal } from "frappe-ui";
import {
  computed,
  h,
  nextTick,
  ref,
  watch,
  type FunctionalComponent,
} from "vue";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideChevronUp from "~icons/lucide/chevron-up";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import ChatMessageFiles from "./ChatMessageFiles.vue";
import { initials, lookOf } from "./channelLooks";
import type { ChatMessage } from "./types";

const props = withDefaults(
  defineProps<{
    messages: ChatMessage[];
    channelKey: string;
    contactName: string;
    /** the ticket page: the message where this ticket starts; what comes before is folded */
    startsAt?: string;
    /** older messages weren't loaded */
    moreEarlier?: boolean;
    /** the ticket shown, whose "starts here" line isn't a link */
    currentTicket?: string;
    /** the inbox: every chat in WhatsApp's look instead of the channel's own */
    inbox?: boolean;
    /** a message's menu; none without it */
    actions?: (m: ChatMessage) => { label: string; onClick: () => void }[];
  }>(),
  {
    startsAt: "",
    moreEarlier: false,
    currentTicket: "",
    inbox: false,
    actions: undefined,
  }
);

const emit = defineEmits<{
  /** "Show the whole mail" on a received mail (phase 44) */
  (e: "open-mail", message: ChatMessage): void;
}>();

// a run: one sender's messages in a row, within this many minutes
const RUN_MINUTES = 10;

const look = computed(() => lookOf(props.channelKey, props.inbox));
const scroller = ref<HTMLElement | null>(null);
const showEarlier = ref(false);
watch(
  () => props.startsAt,
  () => (showEarlier.value = false)
);

const foldAt = computed(() =>
  props.startsAt
    ? props.messages.findIndex((m) => m.name === props.startsAt)
    : -1
);
const folded = computed(() => foldAt.value > 0 && !showEarlier.value);
const hiddenCount = computed(() => (folded.value ? foldAt.value : 0));
const shown = computed(() =>
  folded.value ? props.messages.slice(foldAt.value) : props.messages
);

// our last message that went out (not a note): Delivered or Sent shows under it
const lastOut = computed(() =>
  [...props.messages]
    .reverse()
    .find((m) => isBubble(m) && m.direction === "Out")
);
// our last message the customer read: Seen shows under it, even with newer unread ones after
const lastRead = computed(() =>
  [...props.messages]
    .reverse()
    .find((m) => isBubble(m) && m.direction === "Out" && m.status === "Read")
);
// Instagram and Messenger: which receipt a message shows ("" none; "avatar" Messenger's Seen)
function receiptOf(row: Row): "" | "avatar" | "word" {
  const m = row.m;
  if (!row.out || !m.status || m.status === "Failed") return "";
  if (m.name === lastRead.value?.name)
    return look.value.seen === "avatar" ? "avatar" : "word";
  return m.name === lastOut.value?.name ? "word" : "";
}

type Row = {
  m: ChatMessage;
  kind: "system" | "note" | "bubble";
  out: boolean;
  first: boolean;
  last: boolean;
  day: string;
  ticketLine: string;
  copiedLine: boolean;
};

const rows = computed<Row[]>(() => {
  const list = shown.value;
  const all = props.messages;
  const offset = folded.value ? foldAt.value : 0;
  const made: Row[] = list.map((m, i) => {
    const before = list[i - 1];
    // the ticket line compares with the message just before in the whole chat, folded or not
    const previous = all[offset + i - 1];
    const day = dayOf(m.sent_at);
    return {
      m,
      kind: isBubble(m) ? "bubble" : m.kind === "Note" ? "note" : "system",
      out: m.direction === "Out",
      first: true,
      last: true,
      day: !before || dayOf(before.sent_at) !== day ? dayLabel(m.sent_at) : "",
      ticketLine:
        m.ticket && m.ticket !== (previous?.ticket || "") && !m.comment
          ? m.ticket
          : "",
      copiedLine: !!m.copied && (i === 0 || !before?.copied),
    };
  });
  // runs: the same sender, side by side, no day or ticket line between
  for (let i = 1; i < made.length; i++) {
    const a = made[i - 1];
    const b = made[i];
    const together =
      a.kind === "bubble" &&
      b.kind === "bubble" &&
      a.out === b.out &&
      a.m.from === b.m.from &&
      a.m.author === b.m.author &&
      !b.day &&
      !b.ticketLine &&
      Math.abs(
        dayjsLocal(b.m.sent_at).diff(dayjsLocal(a.m.sent_at), "minute")
      ) <= RUN_MINUTES;
    if (together) {
      a.last = false;
      b.first = false;
    }
  }
  return made;
});

function isBubble(m: ChatMessage) {
  return m.kind !== "Note" && m.kind !== "Activity" && m.from !== "System";
}

function failed(m: ChatMessage) {
  return m.direction === "Out" && m.kind !== "Note" && m.status === "Failed";
}

function bubbleClasses(row: Row) {
  const side = row.out ? "chl-out" : "chl-in";
  const who = row.out && row.m.from === "AI" ? "chl-ai" : "";
  // corners: a run's bubbles sit close, with the inner corners tighter (Messenger, WhatsApp)
  const place =
    row.first && row.last
      ? "chl-alone"
      : row.first
      ? "chl-first"
      : row.last
      ? "chl-last"
      : "chl-middle";
  return [side, who, place];
}

function whoOf(m: ChatMessage) {
  if (m.from === "Customer") return props.contactName || __("Customer");
  if (m.from === "AI") return __("AI assistant");
  if (m.kind === "Template")
    return __("Template by {0}", m.author || __("staff"));
  return m.author || __("Staff");
}

function statusWord(status: string) {
  return (
    {
      Sent: __("Sent"),
      Delivered: __("Delivered"),
      Read: __("Seen"),
    }[status] || ""
  );
}

function dayOf(stamp: string) {
  return stamp ? dayjsLocal(stamp).format("YYYY-MM-DD") : "";
}

function dayLabel(stamp: string) {
  if (!stamp) return "";
  const day = dayjsLocal(stamp);
  const today = dayjsLocal();
  const name = day.isSame(today, "day")
    ? __("Today")
    : day.isSame(today.subtract(1, "day"), "day")
    ? __("Yesterday")
    : day.isSame(today, "year")
    ? day.format("ddd D MMM")
    : day.format("D MMM YYYY");
  // the apps without a day chip show the day with the time its first message came
  return look.value.dayChip ? name : `${name} ${day.format("HH:mm")}`;
}

function timeOf(stamp: string, short = false) {
  if (!stamp) return "";
  return dateFormat(stamp, short ? "HH:mm" : "D MMM, HH:mm");
}

function fullTimeOf(stamp: string) {
  return stamp ? dateFormat(stamp, "D MMM YYYY, HH:mm") : "";
}

function nearEnd() {
  const el = scroller.value;
  return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 40;
}

// whether the chat follows its newest message: a picture or video that loads later grows the
// chat, and must not leave the newest messages out of sight
const following = ref(true);
let lastTop = 0;

// only the person scrolling up stops the following; the chat growing under a scroll to the end
// (a picture's size known before it loads) does not
function onScroll() {
  const el = scroller.value;
  if (!el) return;
  if (el.scrollTop < lastTop - 4) following.value = nearEnd();
  else if (nearEnd()) following.value = true;
  lastTop = el.scrollTop;
}

function isAtBottom() {
  return following.value || nearEnd();
}

async function scrollToEnd() {
  await nextTick();
  const el = scroller.value;
  if (el) el.scrollTop = el.scrollHeight;
  following.value = true;
}

// the person reads the earlier messages now: their pictures loading must not jump to the end
function unfold() {
  showEarlier.value = true;
  following.value = false;
}

function keepAtEnd() {
  const el = scroller.value;
  if (el && following.value) el.scrollTop = el.scrollHeight;
}

defineExpose({ isAtBottom, scrollToEnd });

// ✓ sent, ✓✓ delivered, ✓✓ in blue read; the word too where the look shows no ticks alone
const Ticks: FunctionalComponent<{ status: string; withWord?: boolean }> = (
  p
) => {
  const read = p.status === "Read";
  const two = read || p.status === "Delivered";
  const label =
    { Sent: __("Sent"), Delivered: __("Delivered"), Read: __("Read") }[
      p.status
    ] || "";
  if (!label) return null;
  const icon = h(
    "svg",
    {
      width: 18,
      height: 11,
      viewBox: "0 0 18 11",
      class: read ? "chl-tick-read" : "chl-tick",
      role: p.withWord ? undefined : "img",
      "aria-label": p.withWord ? undefined : label,
      "aria-hidden": p.withWord ? "true" : undefined,
    },
    [
      h("path", {
        d: two ? "M1 6l3 3 6-7M8.5 8.2l.8.8 6.5-7.5" : "M4 6l3 3 6-7",
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 1.6,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
      }),
    ]
  );
  return p.withWord
    ? h("span", { class: "inline-flex items-center gap-1" }, [icon, label])
    : icon;
};
Ticks.props = ["status", "withWord"];
</script>

<style>
/*
 * The channels' looks (phase 39). Each look sets these colours, light and dark; every text
 * colour passes 4.5:1 on its bubble, ticks and icons 3:1. The plain look is TBO's own.
 */
.chl {
  --chl-bg: var(--surface-base);
  --chl-ink: var(--ink-gray-9);
  --chl-meta: var(--ink-gray-6);
  --chl-in-bg: var(--surface-gray-2);
  --chl-in-ink: var(--ink-gray-9);
  --chl-out-bg: #e6f4ea;
  --chl-out-ink: var(--ink-gray-9);
  --chl-ai-bg: #e8f0fe;
  --chl-ai-ink: var(--ink-gray-9);
  --chl-out-meta: var(--ink-gray-6);
  --chl-name-ai: #1d4ed8;
  --chl-name-staff: #047857;
  --chl-day-bg: var(--surface-gray-2);
  --chl-day-ink: var(--ink-gray-7);
  --chl-system-bg: var(--surface-gray-2);
  --chl-system-ink: var(--ink-gray-7);
  --chl-tick: var(--ink-gray-6);
  --chl-tick-read: #1d4ed8;
  --chl-avatar-bg: var(--surface-gray-3);
  --chl-avatar-ink: var(--ink-gray-8);
  --chl-radius: 12px;
  --chl-radius-tight: 12px;
  --chl-shadow: none;
  --chl-note-bg: #fff7d6;
  --chl-note-ink: #4a3b00;
  --chl-note-border: #b38600;
  --chl-failed: #b42318;
  --chl-card-bg: var(--surface-base);
  --chl-card-border: var(--outline-gray-2);
  background: var(--chl-bg);
  color: var(--chl-ink);
  font-size: 14px;
  line-height: 19px;
}

.chl-whatsapp {
  --chl-bg: #efeae2;
  --chl-ink: #111b21;
  --chl-meta: #54656f;
  --chl-in-bg: #ffffff;
  --chl-in-ink: #111b21;
  --chl-out-bg: #d9fdd3;
  --chl-out-ink: #111b21;
  --chl-ai-bg: #d9fdd3;
  --chl-ai-ink: #111b21;
  --chl-out-meta: #54656f;
  --chl-name-ai: #06786b;
  --chl-name-staff: #6b4fbb;
  --chl-day-bg: #ffffff;
  --chl-day-ink: #54656f;
  --chl-system-bg: #ffeecd;
  --chl-system-ink: #54471d;
  --chl-tick: #667781;
  --chl-tick-read: #0a72b5;
  --chl-radius: 8px;
  --chl-radius-tight: 8px;
  --chl-shadow: 0 1px 0.5px rgb(11 20 26 / 0.13);
}

.chl-instagram {
  --chl-bg: #ffffff;
  --chl-ink: #0c1014;
  --chl-meta: #65676b;
  --chl-in-bg: #efefef;
  --chl-in-ink: #0c1014;
  --chl-out-bg: #7136f5;
  --chl-out-ink: #ffffff;
  --chl-ai-bg: #7136f5;
  --chl-ai-ink: #ffffff;
  --chl-out-meta: #ffffff;
  --chl-name-ai: #6a1b9a;
  --chl-name-staff: #4f4f4f;
  --chl-system-bg: #f5f5f5;
  --chl-system-ink: #4f4f4f;
  --chl-avatar-bg: #e9d7c7;
  --chl-avatar-ink: #5a4636;
  --chl-radius: 22px;
  --chl-radius-tight: 22px;
}

.chl-messenger {
  --chl-bg: #ffffff;
  --chl-ink: #050505;
  --chl-meta: #65676b;
  --chl-in-bg: #f0f0f0;
  --chl-in-ink: #050505;
  --chl-out-bg: #0866ff;
  --chl-out-ink: #ffffff;
  --chl-ai-bg: #0866ff;
  --chl-ai-ink: #ffffff;
  --chl-out-meta: #ffffff;
  --chl-name-ai: #0a4fc2;
  --chl-name-staff: #4b4f56;
  --chl-system-bg: #f0f2f5;
  --chl-system-ink: #4b4f56;
  --chl-avatar-bg: #c9d7ee;
  --chl-avatar-ink: #233a63;
  --chl-radius: 18px;
  --chl-radius-tight: 4px;
}

.chl-calm {
  --chl-bg: var(--surface-gray-1);
  --chl-in-bg: var(--surface-base);
  --chl-out-bg: #dcedf2;
  --chl-ai-bg: var(--surface-gray-4);
  --chl-name-ai: var(--ink-gray-7);
  --chl-name-staff: var(--ink-gray-7);
  --chl-day-bg: transparent;
  --chl-day-ink: var(--ink-gray-6);
  --chl-system-bg: transparent;
  --chl-system-ink: var(--ink-gray-6);
  --chl-radius: 14px;
  --chl-note-bg: #fff6dd;
  --chl-note-ink: #6b4a00;
  --chl-note-border: transparent;
  line-height: 21px;
}
.chl-calm > * {
  width: 100%;
  max-width: 52rem;
  margin-inline: auto;
}
.chl-calm .chl-in {
  border: 1px solid var(--outline-gray-2);
}
.chl-calm .chl-in.chl-last,
.chl-calm .chl-in.chl-alone {
  border-bottom-left-radius: 4px;
}
.chl-calm .chl-out.chl-last,
.chl-calm .chl-out.chl-alone {
  border-bottom-right-radius: 4px;
}
.chl-calm .chl-day-chip {
  text-transform: none;
}
.chl-calm .chl-meta,
.chl-calm .chl-name-above {
  font-size: 12px;
}
.chl-calm .chl-name-above {
  margin: 0 2px 3px;
}

[data-theme="dark"] .chl {
  --chl-out-bg: #16352a;
  --chl-ai-bg: #172a4a;
  --chl-name-ai: #93b4ff;
  --chl-name-staff: #6ee7b7;
  --chl-tick-read: #93b4ff;
  --chl-note-bg: #3a2f05;
  --chl-note-ink: #f5e6a8;
  --chl-note-border: #b38600;
  --chl-failed: #ff8a80;
}

[data-theme="dark"] .chl-calm {
  --chl-out-bg: #17414f;
  --chl-ai-bg: #1a2540;
  --chl-name-ai: var(--ink-gray-7);
  --chl-name-staff: var(--ink-gray-7);
  --chl-note-bg: #332a10;
  --chl-note-ink: #f2d998;
  --chl-note-border: transparent;
}

[data-theme="dark"] .chl-whatsapp {
  --chl-bg: #0b141a;
  --chl-ink: #e9edef;
  --chl-meta: #c5d0d6;
  --chl-in-bg: #202c33;
  --chl-in-ink: #e9edef;
  --chl-out-bg: #005c4b;
  --chl-out-ink: #e9edef;
  --chl-ai-bg: #005c4b;
  --chl-ai-ink: #e9edef;
  --chl-out-meta: #c5d0d6;
  --chl-name-ai: #7ae3c3;
  --chl-name-staff: #d2c4ff;
  --chl-day-bg: #182229;
  --chl-day-ink: #c5d0d6;
  --chl-system-bg: #2a2410;
  --chl-system-ink: #f3e2a9;
  --chl-tick: #c5d0d6;
  --chl-tick-read: #53bdeb;
  --chl-shadow: none;
}

[data-theme="dark"] .chl-instagram {
  --chl-bg: #000000;
  --chl-ink: #f5f5f5;
  --chl-meta: #a8a8a8;
  --chl-in-bg: #262626;
  --chl-in-ink: #f5f5f5;
  /* the brand's own bubble in the dark too, not the general dark one above */
  --chl-out-bg: #7136f5;
  --chl-out-ink: #ffffff;
  --chl-ai-bg: #7136f5;
  --chl-ai-ink: #ffffff;
  --chl-out-meta: #ffffff;
  --chl-name-ai: #d6b4fc;
  --chl-name-staff: #d4d4d4;
  --chl-system-bg: #1f1f1f;
  --chl-system-ink: #d4d4d4;
  --chl-avatar-bg: #5a4636;
  --chl-avatar-ink: #f5e9dd;
}

[data-theme="dark"] .chl-messenger {
  --chl-bg: #18191a;
  --chl-ink: #e4e6eb;
  --chl-meta: #b0b3b8;
  --chl-in-bg: #303030;
  --chl-in-ink: #e4e6eb;
  /* the brand's own bubble in the dark too, not the general dark one above */
  --chl-out-bg: #0866ff;
  --chl-out-ink: #ffffff;
  --chl-ai-bg: #0866ff;
  --chl-ai-ink: #ffffff;
  --chl-out-meta: #ffffff;
  --chl-name-ai: #8fb8ff;
  --chl-name-staff: #d0d3d8;
  --chl-system-bg: #242526;
  --chl-system-ink: #d0d3d8;
  --chl-avatar-bg: #233a63;
  --chl-avatar-ink: #dfe8f7;
}

.chl-bubble {
  padding: 6px 9px 4px;
  border-radius: var(--chl-radius);
  box-shadow: var(--chl-shadow);
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.chl-instagram .chl-bubble,
.chl-messenger .chl-bubble {
  padding: 8px 12px;
}
.chl-in {
  background: var(--chl-in-bg);
  color: var(--chl-in-ink);
}
.chl-out {
  background: var(--chl-out-bg);
  color: var(--chl-out-ink);
}
.chl-out.chl-ai {
  background: var(--chl-ai-bg);
  color: var(--chl-ai-ink);
}
/* WhatsApp: the tail corner on a run's first bubble */
.chl-whatsapp .chl-in.chl-first,
.chl-whatsapp .chl-in.chl-alone {
  border-top-left-radius: 0;
}
.chl-whatsapp .chl-out.chl-first,
.chl-whatsapp .chl-out.chl-alone {
  border-top-right-radius: 0;
}
/* Messenger: a run's bubbles with the inner corners tight */
.chl-messenger .chl-in.chl-first {
  border-bottom-left-radius: var(--chl-radius-tight);
}
.chl-messenger .chl-in.chl-middle {
  border-top-left-radius: var(--chl-radius-tight);
  border-bottom-left-radius: var(--chl-radius-tight);
}
.chl-messenger .chl-in.chl-last {
  border-top-left-radius: var(--chl-radius-tight);
}
.chl-messenger .chl-out.chl-first {
  border-bottom-right-radius: var(--chl-radius-tight);
}
.chl-messenger .chl-out.chl-middle {
  border-top-right-radius: var(--chl-radius-tight);
  border-bottom-right-radius: var(--chl-radius-tight);
}
.chl-messenger .chl-out.chl-last {
  border-top-right-radius: var(--chl-radius-tight);
}

.chl-meta {
  font-size: 11px;
  line-height: 15px;
  color: var(--chl-meta);
}
.chl-out .chl-meta,
.chl-out .chl-quiet {
  color: var(--chl-out-meta);
}
.chl-quiet {
  color: var(--chl-meta);
}
.chl-name {
  font-size: 12px;
  font-weight: 600;
  margin-bottom: 2px;
}
.chl-name-above {
  font-size: 11px;
  margin: 0 12px 2px;
}
.chl-name-ai {
  color: var(--chl-name-ai);
}
.chl-name-staff {
  color: var(--chl-name-staff);
}
.chl-tick {
  color: var(--chl-tick);
}
.chl-tick-read {
  color: var(--chl-tick-read);
}

.chl-line {
  margin: 8px 0;
  text-align: center;
  font-size: 12px;
  color: var(--chl-meta);
}
.chl-day-chip {
  margin: 8px 0;
  padding: 4px 12px;
  border-radius: 8px;
  background: var(--chl-day-bg);
  color: var(--chl-day-ink);
  font-size: 12px;
  text-transform: uppercase;
  box-shadow: var(--chl-shadow);
}
.chl-system {
  max-width: 85%;
  padding: 5px 12px;
  border-radius: 8px;
  background: var(--chl-system-bg);
  color: var(--chl-system-ink);
  font-size: 12px;
  line-height: 16px;
  text-align: center;
}
.chl-instagram .chl-system,
.chl-messenger .chl-system {
  border-radius: 999px;
}
.chl-system-time {
  opacity: 0.85;
}
.chl-ticket-line {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 14px 0 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--chl-ink);
}
.chl-rule {
  flex: 1;
  border-top: 1px solid var(--chl-meta);
  opacity: 0.45;
}
.chl-ticket-link {
  text-decoration: underline;
  text-underline-offset: 2px;
}
.chl-ticket-here,
.chl-ticket-link {
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--chl-day-bg);
}
.chl-fold {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--chl-card-border);
  background: var(--chl-card-bg);
  color: var(--chl-ink);
  font-size: 13px;
  font-weight: 500;
}
.chl-note {
  margin: 8px 0;
  padding: 8px 12px;
  border-radius: 8px;
  border: 1px dashed var(--chl-note-border);
  background: var(--chl-note-bg);
  color: var(--chl-note-ink);
  font-size: 13px;
  line-height: 18px;
}
.chl-note .chl-quiet,
.chl-note-meta {
  color: var(--chl-note-ink);
  opacity: 0.85;
}
.chl-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--chl-avatar-bg);
  color: var(--chl-avatar-ink);
  font-size: 11px;
  font-weight: 600;
}
.chl-seen-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--chl-avatar-bg);
  color: var(--chl-avatar-ink);
  font-size: 8px;
  font-weight: 600;
}
.chl-failed {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--chl-failed);
}
.chl-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 6px;
  padding: 8px 10px;
  border-radius: 12px;
  border: 1px solid var(--chl-card-border);
  background: var(--chl-card-bg);
  color: var(--chl-ink);
  font-size: 12px;
  line-height: 16px;
}
.chl-card .chl-meta {
  color: var(--chl-meta);
}
.chl-file {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--chl-card-border);
  background: var(--chl-card-bg);
  color: var(--chl-ink);
  font-size: 13px;
  text-decoration: none;
}
.chl-file:hover {
  text-decoration: underline;
}
.chl-file-size {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--chl-meta);
}
.chl-tag {
  background: var(--chl-card-bg);
  color: var(--chl-ink);
}
.chl-tag .chl-quiet {
  color: var(--chl-meta);
}
.chl audio {
  max-width: 280px;
}

/* the inbox's WhatsApp look: our own line drawings behind the chat, bubbles with a tail and
   the time in their corner */
.chl-wide > * {
  width: 100%;
  max-width: 60rem;
  margin-inline: auto;
}
.chl-whatsapp.chl-wide {
  --chl-doodle: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='248' height='190' fill='none' stroke='%23ddd5c9' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M14 20h26a5 5 0 0 1 5 5v12a5 5 0 0 1-5 5H26l-8 7v-7h-4a5 5 0 0 1-5-5V25a5 5 0 0 1 5-5zM18 29h18M18 34h11'/%3E%3Cpath d='M84 22l8 6-4 6c2 5 6 9 11 11l6-4 6 8c-3 5-8 6-13 4-10-4-17-11-20-20-1-5 1-9 6-11z'/%3E%3Cpath d='M150 18l4 9 10 1-7 7 2 10-9-5-9 5 2-10-7-7 10-1z'/%3E%3Cpath d='M200 24h30v24h-30zM200 30l15 10 15-10'/%3E%3Cpath d='M30 82a14 14 0 1 0 .1 0zM30 88v9l6 4'/%3E%3Cpath d='M72 92l34-14-10 32-8-12zM88 98l18-20'/%3E%3Cpath d='M142 86h22v14a8 8 0 0 1-8 8h-6a8 8 0 0 1-8-8zM164 90h4a5 5 0 0 1 0 10h-4M148 74v6M156 74v6'/%3E%3Cpath d='M212 82a14 14 0 1 0 .1 0zM207 93v1M217 93v1M205 101c4 5 10 5 14 0'/%3E%3Cpath d='M16 146h34v8a5 5 0 0 0 0 10v8H16v-8a5 5 0 0 0 0-10zM38 146v26'/%3E%3Cpath d='M92 170c-9-7-15-12-15-19a8 8 0 0 1 15-4 8 8 0 0 1 15 4c0 7-6 12-15 19z'/%3E%3Cpath d='M136 142h26l8 8v26h-34zM162 142v8h8M142 158h20M142 165h14'/%3E%3Cpath d='M200 158l14-14a7 7 0 0 1 10 10l-18 18a4 4 0 0 1-6-6l16-16'/%3E%3Cpath d='M58 62a3 3 0 1 0 .1 0zM124 60l6 6M130 60l-6 6M184 66a2 2 0 1 0 .1 0zM62 130l7 0M65.500 126.500v7M124 128a3 3 0 1 0 .1 0zM186 124l6 6M192 124l-6 6M238 68a2 2 0 1 0 .1 0zM8 62h6M236 126v7'/%3E%3C/svg%3E");
  background-image: var(--chl-doodle);
  background-attachment: local;
}
[data-theme="dark"] .chl-whatsapp.chl-wide {
  --chl-doodle: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='248' height='190' fill='none' stroke='%2317232b' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M14 20h26a5 5 0 0 1 5 5v12a5 5 0 0 1-5 5H26l-8 7v-7h-4a5 5 0 0 1-5-5V25a5 5 0 0 1 5-5zM18 29h18M18 34h11'/%3E%3Cpath d='M84 22l8 6-4 6c2 5 6 9 11 11l6-4 6 8c-3 5-8 6-13 4-10-4-17-11-20-20-1-5 1-9 6-11z'/%3E%3Cpath d='M150 18l4 9 10 1-7 7 2 10-9-5-9 5 2-10-7-7 10-1z'/%3E%3Cpath d='M200 24h30v24h-30zM200 30l15 10 15-10'/%3E%3Cpath d='M30 82a14 14 0 1 0 .1 0zM30 88v9l6 4'/%3E%3Cpath d='M72 92l34-14-10 32-8-12zM88 98l18-20'/%3E%3Cpath d='M142 86h22v14a8 8 0 0 1-8 8h-6a8 8 0 0 1-8-8zM164 90h4a5 5 0 0 1 0 10h-4M148 74v6M156 74v6'/%3E%3Cpath d='M212 82a14 14 0 1 0 .1 0zM207 93v1M217 93v1M205 101c4 5 10 5 14 0'/%3E%3Cpath d='M16 146h34v8a5 5 0 0 0 0 10v8H16v-8a5 5 0 0 0 0-10zM38 146v26'/%3E%3Cpath d='M92 170c-9-7-15-12-15-19a8 8 0 0 1 15-4 8 8 0 0 1 15 4c0 7-6 12-15 19z'/%3E%3Cpath d='M136 142h26l8 8v26h-34zM162 142v8h8M142 158h20M142 165h14'/%3E%3Cpath d='M200 158l14-14a7 7 0 0 1 10 10l-18 18a4 4 0 0 1-6-6l16-16'/%3E%3Cpath d='M58 62a3 3 0 1 0 .1 0zM124 60l6 6M130 60l-6 6M184 66a2 2 0 1 0 .1 0zM62 130l7 0M65.500 126.500v7M124 128a3 3 0 1 0 .1 0zM186 124l6 6M192 124l-6 6M238 68a2 2 0 1 0 .1 0zM8 62h6M236 126v7'/%3E%3C/svg%3E");
}
.chl-whatsapp .chl-bubble {
  position: relative;
}
.chl-whatsapp .chl-text {
  display: inline;
}
.chl-corner {
  display: flex;
  float: right;
  align-items: center;
  gap: 3px;
  margin: 6px 0 0 12px;
}
.chl-whatsapp .chl-first::before,
.chl-whatsapp .chl-alone::before {
  content: "";
  position: absolute;
  top: 0;
  width: 8px;
  height: 12px;
}
.chl-whatsapp .chl-in.chl-first::before,
.chl-whatsapp .chl-in.chl-alone::before {
  right: 100%;
  background: var(--chl-in-bg);
  clip-path: polygon(0 0, 100% 0, 100% 100%);
}
.chl-whatsapp .chl-out.chl-first::before,
.chl-whatsapp .chl-out.chl-alone::before {
  left: 100%;
  background: var(--chl-out-bg);
  clip-path: polygon(0 0, 100% 0, 0 100%);
}
/* words straight on the drawings get a ground of their own */
.chl-whatsapp.chl-wide .chl-line {
  width: fit-content;
  padding: 4px 12px;
  border-radius: 8px;
  background: var(--chl-day-bg);
  color: var(--chl-day-ink);
  box-shadow: var(--chl-shadow);
}
.chl-whatsapp.chl-wide .chl-day-chip {
  text-transform: none;
}
.chl-more {
  display: grid;
  align-self: center;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--chl-day-bg);
  color: var(--chl-day-ink);
  opacity: 0;
}
.group:hover .chl-more,
.chl-more:focus-visible,
.chl-more[data-state="open"],
.chl-more[aria-expanded="true"] {
  opacity: 1;
}
.chl-more:focus-visible {
  outline: 2px solid var(--brand, #17657f);
}
/* a touch screen has no hover: always there, but quiet */
@media (hover: none) {
  .chl-more {
    min-width: 0;
    min-height: 0;
    background: transparent;
    opacity: 1;
  }
}
</style>
