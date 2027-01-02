<template>
  <div
    class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border px-4 py-3 text-sm"
    :class="
      off
        ? 'border-transparent bg-warning-soft text-ink-gray-9'
        : 'border-outline-gray-2 bg-surface-base text-ink-gray-7'
    "
  >
    <LucideBellRing v-if="!off" class="size-4 shrink-0" aria-hidden="true" />
    <LucideBellOff v-else class="size-4 shrink-0" aria-hidden="true" />
    <span class="min-w-0 flex-1 basis-60">{{ sentence }}</span>
    <Button
      v-if="notices.can_change"
      :variant="off ? 'solid' : 'subtle'"
      :label="off ? __('Set it up') : __('Change')"
      @click="open = true"
    />
  </div>
  <WatchDialog
    v-model:open="open"
    :notices="notices"
    @saved="(value) => emit('saved', value)"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, ref } from "vue";
import LucideBellOff from "~icons/lucide/bell-off";
import LucideBellRing from "~icons/lucide/bell-ring";
import WatchDialog from "./WatchDialog.vue";
import { lateSentence, lateOff, type LateNotices } from "./waiting";

const props = defineProps<{ notices: LateNotices }>();
const emit = defineEmits<{ saved: [value: LateNotices] }>();

const open = ref(false);
const off = computed(() => lateOff(props.notices));
const sentence = computed(() => {
  const { today_name } = props.notices;
  const late = lateSentence(props.notices);
  return today_name
    ? `${__("{0} watches the chats today.", today_name)} ${late}`
    : late;
});
</script>
