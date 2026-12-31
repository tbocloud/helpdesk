<template>
  <li
    class="flex items-start gap-3 border-t border-outline-gray-1 px-4 py-3 transition-colors first:border-t-0 lg:grid lg:items-center lg:gap-4"
    :class="[GRID, chosen ? 'bg-brand-soft' : 'hover:bg-surface-gray-1']"
  >
    <input
      type="checkbox"
      class="mt-3.5 size-4 shrink-0 rounded border-outline-gray-3 text-brand focus:ring-2 focus:ring-outline-gray-4 disabled:opacity-40 lg:mt-0"
      :checked="chosen"
      :disabled="row.erp"
      :title="row.erp ? __('Open it to work on it') : undefined"
      :aria-label="__('Choose {0}', row.title)"
      @change="emit('choose')"
    />
    <div class="flex min-w-0 flex-1 flex-col gap-2 lg:contents">
      <RouterLink
        :to="to"
        class="flex min-w-0 items-center gap-3 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
      >
        <InboxAvatar
          class="hidden sm:block"
          :name="row.title"
          :channel-key="row.channel_key"
          :window="row.window"
        />
        <span class="min-w-0">
          <span class="flex min-w-0 items-baseline gap-2">
            <span class="truncate text-base font-semibold text-ink-gray-9">{{
              row.title
            }}</span>
            <span class="shrink-0 text-xs text-ink-gray-6">{{
              row.channel
            }}</span>
          </span>
          <span
            v-if="row.about"
            class="block truncate text-p-sm font-medium text-ink-gray-8"
            >{{ row.about }}</span
          >
          <span class="block truncate text-p-sm text-ink-gray-7">{{
            row.text || "—"
          }}</span>
        </span>
      </RouterLink>
      <div class="flex min-w-0 items-center gap-2 lg:contents">
        <span
          class="flex min-w-0 flex-1 items-center gap-2 text-sm text-ink-gray-8"
        >
          <template v-if="row.assignees.length">
            <PersonAvatar :name="row.assignees[0].name" />
            <span class="truncate">{{
              row.assignees.map((a) => a.name).join(", ")
            }}</span>
          </template>
          <span v-else class="truncate font-medium text-danger">{{
            __("Nobody yet")
          }}</span>
        </span>
        <span class="shrink-0 lg:text-right">
          <span
            class="inline-block whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold tabular-nums"
            :class="waitTone(row)"
            >{{ waitedLabel(row.minutes) }}</span
          >
          <span
            v-if="left !== null"
            class="mt-1 hidden text-xs tabular-nums text-ink-gray-6 lg:block"
            >{{ leftLabel(left) }}</span
          >
        </span>
        <Button
          class="shrink-0 lg:justify-self-end"
          :label="row.over ? __('Open') : __('Reply')"
          @click="router.push(to)"
        />
      </div>
    </div>
  </li>
</template>

<script lang="ts">
export const GRID =
  "lg:grid-cols-[1rem_minmax(0,1fr)_minmax(0,11rem)_8.5rem_5rem]";
</script>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import InboxAvatar from "@/components/inbox/InboxAvatar.vue";
import { leftLabel, minutesLeft } from "@/components/inbox/inbox";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed } from "vue";
import { useRouter } from "vue-router";
import { waitTone, waitedLabel, type WaitingRow } from "./waiting";

const props = defineProps<{ row: WaitingRow; chosen: boolean }>();
const emit = defineEmits<{ choose: [] }>();

const router = useRouter();
const to = computed(() => ({
  name: "Messages",
  query: { view: "answer", c: props.row.key },
}));
const left = computed(() => minutesLeft(props.row.window));
</script>
