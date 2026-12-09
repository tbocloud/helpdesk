<template>
  <!-- the ticket's main area (Phase 12): it opens on the chat with Copilot and the team; the
       conversation with the customer and everything that happened are beside it -->
  <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
    <div
      role="tablist"
      :aria-label="__('Ticket views')"
      class="flex shrink-0 gap-6 border-b border-outline-gray-1 px-5"
    >
      <button
        v-for="(view, i) in views"
        :id="`ticket-view-${view.value}`"
        :key="view.value"
        :ref="(el) => (tabRefs[i] = el as HTMLElement)"
        type="button"
        role="tab"
        :aria-selected="ticketView === view.value"
        aria-controls="ticket-view-panel"
        :tabindex="ticketView === view.value ? 0 : -1"
        class="flex h-10 shrink-0 items-center gap-2 whitespace-nowrap border-b-2 text-sm font-medium transition-colors"
        :class="
          ticketView === view.value
            ? 'border-ink-gray-9 text-ink-gray-9'
            : 'border-transparent text-ink-gray-5 hover:text-ink-gray-9'
        "
        @click="ticketView = view.value"
        @keydown.right.prevent="move(i, 1)"
        @keydown.left.prevent="move(i, -1)"
      >
        <component :is="view.icon" class="size-4" aria-hidden="true" />
        {{ view.label }}
        <LoadingIndicator
          v-if="view.value === 'customer' && chatLoading"
          class="size-3 text-ink-gray-5"
          :aria-label="__('Loading the chat')"
        />
        <span
          v-if="view.count"
          class="rounded bg-surface-gray-2 px-1.5 font-mono text-2xs tabular-nums text-ink-gray-5"
        >
          {{ view.count }}
        </span>
      </button>
    </div>
    <div
      id="ticket-view-panel"
      role="tabpanel"
      :aria-labelledby="`ticket-view-${ticketView}`"
      class="flex min-h-0 flex-1 flex-col overflow-hidden"
    >
      <!-- both stay mounted, so a half-written message or reply survives a switch -->
      <CopilotThread
        v-show="ticketView === 'chat'"
        :ticket="String(ticket.doc.name)"
        :request="request"
        wide
      />
      <div
        v-show="ticketView !== 'chat'"
        class="flex min-h-0 flex-1 flex-col overflow-hidden"
      >
        <!-- the chat's request failed: not the same as a ticket with no chat -->
        <div
          v-if="ticketView === 'customer' && chatFailed"
          role="alert"
          class="flex shrink-0 flex-wrap items-center gap-2 border-b border-outline-gray-1 bg-surface-red-1 px-5 py-2 text-p-sm text-ink-red-4"
        >
          <LucideCircleAlert class="size-4 shrink-0" aria-hidden="true" />
          <span class="min-w-0 flex-1">
            {{ __("Couldn't check whether this ticket came from a chat.") }}
            {{ ticketChat.error.value }}
          </span>
          <Button
            size="sm"
            variant="subtle"
            :label="__('Retry')"
            @click="ticketChat.reload()"
          />
        </div>
        <TicketActivityPanel
          :mode="ticketView === 'customer' ? 'customer' : 'activity'"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { lookOf } from "@/components/channel-chat/channelLooks";
import {
  makeTicketChat,
  TicketChatSymbol,
} from "@/components/channel-chat/ticketChat";
import { ActivityIcon, EmailIcon } from "@/components/icons";
import { useTicketActivities } from "@/composables/useTicketActivities";
import { ticketView, type TicketView } from "@/pages/ticket/modalStates";
import { ActivitiesSymbol, TicketSymbol } from "@/types";
import { __ } from "@/translation";
import { Button, LoadingIndicator } from "frappe-ui";
import { computed, inject, nextTick, provide, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideMessageCircle from "~icons/lucide/message-circle";
import LucideMessagesSquare from "~icons/lucide/messages-square";
import CopilotThread from "./CopilotThread.vue";
import TicketActivityPanel from "./TicketActivityPanel.vue";
import { ticketRequest } from "./ticketRequest";

const ticket = inject(TicketSymbol)!;
const activities = inject(ActivitiesSymbol)!;
const { filterConversation } = useTicketActivities(
  activities,
  computed(() => ticket.value?.doc)
);

// the chat the ticket came from (phase 39): the Customer tab is named after its channel
const ticketName = computed(() => String(ticket.value?.doc?.name || ""));
const ticketChat = makeTicketChat(() => ticketName.value);
provide(TicketChatSymbol, ticketChat);
const answered = computed(
  () => ticketChat.answer.value?.for === ticketName.value
);
const chat = computed(() =>
  answered.value ? ticketChat.answer.value!.chat : null
);
// before this ticket's first answer: loading, or the request failed. An answer of "no chat"
// is an answer, so it shows neither.
const chatLoading = computed(() => !answered.value && ticketChat.loading.value);
const chatFailed = computed(
  () => !answered.value && !ticketChat.loading.value && !!ticketChat.error.value
);

// decision 1: a Messages ticket opens on its chat; a Support ticket keeps Copilot's chat first.
// Only when it has just opened: a tab the person chose stays.
let opening = "";
watch(
  ticketName,
  (name) => {
    opening = name;
    ticketChat.reload();
  },
  { immediate: true }
);
watch(chat, (now) => {
  if (!now || opening !== now.ticket) return;
  opening = "";
  if (now.messages_ticket && ticketView.value === "chat")
    ticketView.value = "customer";
});
watch(ticketView, (now, before) => {
  // the person moved off the opening tab themselves
  if (before && now !== before && opening) opening = "";
});

const views = computed(() => [
  {
    value: "chat" as TicketView,
    label: __("Chat"),
    icon: LucideMessagesSquare,
  },
  chat.value
    ? {
        value: "customer" as TicketView,
        label: lookOf(chat.value.conversation.channel_key).label,
        icon: LucideMessageCircle,
        count: 0,
      }
    : {
        value: "customer" as TicketView,
        label: __("Customer"),
        icon: EmailIcon,
        count: filterConversation("all").filter((a) => a.type !== "feedback")
          .length,
      },
  {
    value: "activity" as TicketView,
    label: __("Activity"),
    icon: ActivityIcon,
  },
]);

const tabRefs = ref<HTMLElement[]>([]);
async function move(i: number, step: number) {
  const next = (i + step + views.value.length) % views.value.length;
  ticketView.value = views.value[next].value;
  await nextTick();
  tabRefs.value[next]?.focus();
}

// the customer's request opens the chat: who, when, their words
const request = computed(() => ticketRequest(ticket.value?.doc));
</script>
