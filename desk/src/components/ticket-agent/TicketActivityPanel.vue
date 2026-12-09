<template>
  <!-- the conversation with the customer (filters) or everything that happened (Phase 12) -->
  <div
    v-if="mode === 'customer'"
    class="flex shrink-0 flex-wrap gap-1.5 border-b border-outline-gray-1 px-5 py-2.5"
    role="group"
    :aria-label="__('Show')"
  >
    <Button
      v-for="chip in chips"
      :key="chip.value"
      size="sm"
      :variant="kind === chip.value ? 'solid' : 'subtle'"
      :aria-pressed="kind === chip.value"
      @click="choose(chip.value)"
    >
      {{ chip.label }}
      <span
        v-if="chip.value !== 'all' && chip.value !== 'chat' && chip.count"
        class="ms-1 font-mono text-2xs tabular-nums opacity-70"
      >
        {{ chip.count }}
      </span>
    </Button>
  </div>
  <!-- the chat the ticket came from, in its channel's look (phase 39). It stays mounted while
       another chip or the Activity tab shows, so a half-written reply and its files survive -->
  <TicketChat
    v-if="chat"
    v-show="showChat"
    :key="chat.ticket"
    :chat="chat"
    :shown="showChat"
    @reload="ticketChat?.reload()"
  />
  <div v-if="!showChat" class="flex min-h-0 flex-1 flex-col">
    <TicketAgentActivities
      v-if="Boolean(activities.data)"
      ref="ticketAgentActivitiesRef"
      :activities="shown"
      :title="title"
      :ticket-status="ticket.doc.status"
      :fold-emails="mode === 'customer'"
      @email:reply="
        (e) => {
          communicationAreaRef?.replyToEmail(e);
        }
      "
      @update="
        () => {
          activities.reload();
          ticketAgentActivitiesRef?.scrollToLatestActivity();
        }
      "
    />
    <TaskyState
      v-else-if="activities.error"
      :icon="LucideCircleAlert"
      :title="__('Couldn\'t load the conversation')"
      :message="errorText(activities.error, __('Check your connection.'))"
      error
    >
      <Button :label="__('Retry')" @click="activities.reload()" />
    </TaskyState>
    <div
      v-else
      class="flex flex-col gap-4 px-5 py-6"
      aria-busy="true"
      :aria-label="__('Loading conversation')"
    >
      <div
        v-for="i in 3"
        :key="i"
        class="h-24 animate-pulse rounded-xl bg-surface-gray-2"
        aria-hidden="true"
      />
    </div>
  </div>
  <!-- Comm Area -->
  <CommunicationArea
    v-show="!showChat"
    ref="communicationAreaRef"
    :ticketId="String(ticket.doc?.name)"
    :to-emails="[ticket.doc?.raised_by]"
    :cc-emails="[]"
    :bcc-emails="[]"
    :key="ticket.doc?.name"
    @update="
      () => {
        activities.reload();
        ticketAgentActivitiesRef?.scrollToLatestActivity();
      }
    "
  />
</template>

<script setup lang="ts">
import CommunicationArea from "@/components/CommunicationArea.vue";
import { lookOf } from "@/components/channel-chat/channelLooks";
import { TicketChatSymbol } from "@/components/channel-chat/ticketChat";
import TaskyState from "@/components/TaskyState.vue";
import { useTicketActivities } from "@/composables/useTicketActivities";
import { useTelephonyStore } from "@/stores/telephony";
import { ActivitiesSymbol, TicketSymbol } from "@/types";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { storeToRefs } from "pinia";
import { computed, inject, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import { showCommentBox, showEmailBox } from "@/pages/ticket/modalStates";
import { TicketAgentActivities } from "../ticket";
import TicketChat from "./TicketChat.vue";

const props = withDefaults(
  defineProps<{
    /** customer: the conversation with the customer; activity: everything */
    mode?: "customer" | "activity";
  }>(),
  { mode: "activity" }
);

const ticket = inject(TicketSymbol)!;
const activities = inject(ActivitiesSymbol)!;

const ticketAgentActivitiesRef = ref<InstanceType<
  typeof TicketAgentActivities
> | null>(null);
const communicationAreaRef = ref<InstanceType<typeof CommunicationArea> | null>(
  null
);
const telephonyStore = useTelephonyStore();
const { isCallingEnabled } = storeToRefs(telephonyStore);

const { filterActivities, filterConversation } = useTicketActivities(
  activities,
  computed(() => ticket.value?.doc)
);

// the ticket page's chat (TicketViews provides it; the phone's page doesn't, decision 5)
const ticketChat = inject(TicketChatSymbol, null);
const chat = computed(() => {
  const answer = ticketChat?.answer.value;
  return answer && answer.for === String(ticket.value?.doc?.name || "")
    ? answer.chat
    : null;
});

type Kind = "chat" | "all" | "email" | "comment" | "call";
const kind = ref<Kind>("all");
// a ticket from a chat shows the chat first; emails, comments and calls are a chip away.
// A chip the person chose, or a Reply or Comment they opened, while the chat was still
// loading stays: only another ticket starts afresh.
const chose = ref(false);
watch(
  [() => String(ticket.value?.doc?.name || ""), () => chat.value?.ticket],
  ([name, now], before) => {
    if (!before || name !== before[0]) chose.value = false;
    if (chose.value) return;
    kind.value =
      now && !showEmailBox.value && !showCommentBox.value ? "chat" : "all";
  },
  { immediate: true }
);
function choose(value: Kind) {
  chose.value = true;
  kind.value = value;
}
const showChat = computed(
  () => props.mode === "customer" && kind.value === "chat" && !!chat.value
);
// the header's Reply and Comment open the ticket's editor: it isn't under the chat
watch([showEmailBox, showCommentBox], ([email, comment]) => {
  if ((email || comment) && showChat.value) choose("all");
});

const chips = computed(() => {
  const list: { value: Kind; label: string; count: number }[] = [];
  if (chat.value)
    list.push({
      value: "chat",
      label: lookOf(chat.value.conversation.channel_key).label,
      count: 0,
    });
  list.push(
    { value: "all", label: __("All"), count: 0 },
    {
      value: "email",
      label: __("Emails"),
      count: filterConversation("email").length,
    },
    {
      value: "comment",
      label: __("Comments"),
      count: filterConversation("comment").length,
    }
  );
  if (isCallingEnabled.value)
    list.push({
      value: "call",
      label: __("Calls"),
      count: filterConversation("call").length,
    });
  return list;
});

const shown = computed(() =>
  props.mode === "customer"
    ? filterConversation(kind.value === "chat" ? "all" : kind.value)
    : filterActivities("activity")
);
const title = computed(() =>
  props.mode === "customer"
    ? chips.value.find((c) => c.value === kind.value)?.label || __("All")
    : __("Activity")
);
</script>
