<template>
  <button
    type="button"
    class="flex w-full gap-3 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-surface-gray-2"
    :class="{ 'inbox-row-open': open }"
    :aria-current="open ? 'true' : undefined"
  >
    <InboxAvatar
      :name="row.title"
      :channel-key="row.channelKey"
      :window="row.group ? row.window : null"
    />
    <span class="block min-w-0 flex-1">
      <span class="flex items-baseline gap-2">
        <span
          class="truncate text-base text-ink-gray-9"
          :class="row.unread ? 'font-bold' : 'font-semibold'"
          >{{ row.title }}</span
        >
        <span
          v-if="row.unread"
          class="size-2 shrink-0 self-center rounded-full inbox-unread"
          role="img"
          :aria-label="__('Unread')"
        />
        <span
          class="ml-auto shrink-0 text-xs tabular-nums"
          :class="timeClass"
          :title="row.at ? timeAgo(row.at) : ''"
          >{{ time }}</span
        >
      </span>
      <span
        v-if="row.subject"
        class="block truncate text-p-sm font-medium text-ink-gray-8"
        >{{ row.subject }}</span
      >
      <span class="block truncate text-p-sm text-ink-gray-7">{{
        row.preview || "—"
      }}</span>
      <span class="flex items-center gap-1.5 text-xs text-ink-gray-6">
        <span class="truncate">{{
          [row.about || row.channel, row.people].filter(Boolean).join(" · ")
        }}</span>
        <span
          v-if="row.flag"
          class="ml-auto shrink-0 font-medium text-ink-gray-8"
          >{{ row.flag }}</span
        >
      </span>
    </span>
  </button>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { timeAgo } from "@/utils";
import { computed } from "vue";
import InboxAvatar from "./InboxAvatar.vue";
import { leftLabel, minutesLeft, urgencyOf, type InboxRow } from "./inbox";

const props = defineProps<{ row: InboxRow; open: boolean }>();

// how long is left while it waits for us; else when the last message came
const left = computed(() =>
  props.row.group && props.row.group !== "over"
    ? minutesLeft(props.row.window)
    : null
);
const time = computed(() => {
  if (left.value !== null) return leftLabel(left.value);
  return props.row.at ? timeAgo(props.row.at) : "";
});
const timeClass = computed(() => {
  const urgency = left.value === null ? "fine" : urgencyOf(left.value);
  return urgency === "fine" ? "text-ink-gray-6" : `inbox-time-${urgency}`;
});
</script>

<style>
.inbox-unread {
  background: #1a6680;
}
[data-theme="dark"] .inbox-unread {
  background: #6bb5d0;
}
.inbox-row-open,
.inbox-row-open:hover {
  background: #e8f2f5;
}
.inbox-row-open .inbox-channel {
  border-color: #e8f2f5;
}
[data-theme="dark"] .inbox-row-open,
[data-theme="dark"] .inbox-row-open:hover {
  background: #132c3a;
}
[data-theme="dark"] .inbox-row-open .inbox-channel {
  border-color: #132c3a;
}
</style>
