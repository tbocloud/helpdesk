<template>
  <button
    type="button"
    class="flex w-full gap-3 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-surface-gray-2"
    :class="{ 'chosen-cell inbox-row-open': open }"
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
          class="size-2 shrink-0 self-center rounded-full bg-brand"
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
      <span class="mt-0.5 flex items-center gap-1.5 text-xs text-ink-gray-6">
        <span
          v-if="row.holder && !isOld"
          class="truncate rounded-[4px] px-1.5 font-medium leading-[18px]"
          :class="HOLDER_CLASSES[row.holder]"
          >{{ row.people }}</span
        >
        <span class="truncate">{{ words }}</span>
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
import { useLook } from "@/composables/useLook";
import { __ } from "@/translation";
import { timeAgo } from "@/utils";
import { computed } from "vue";
import InboxAvatar from "./InboxAvatar.vue";
import { leftLabel, minutesLeft, urgencyOf, type InboxRow } from "./inbox";

const props = defineProps<{ row: InboxRow; open: boolean }>();

const { isOld } = useLook();

// who has the chat, as a small tag: orange for a person, blue for the AI
const HOLDER_CLASSES = {
  person: "bg-[color:var(--human-soft)] text-[color:var(--human)]",
  ai: "bg-brand-soft text-brand-ink",
  nobody: "text-danger ring-1 ring-inset ring-danger",
};

const words = computed(() =>
  [
    props.row.about || props.row.channel,
    (isOld.value || !props.row.holder) && props.row.people,
  ]
    .filter(Boolean)
    .join(" · ")
);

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
.inbox-row-open,
.inbox-row-open:hover {
  background: var(--brand-soft);
}
.inbox-row-open .inbox-channel {
  border-color: var(--brand-soft);
}
</style>
