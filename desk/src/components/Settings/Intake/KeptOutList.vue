<template>
  <div class="flex flex-col gap-3">
    <ul
      v-if="entries.length"
      class="divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2"
      :aria-label="__('Recently kept out')"
    >
      <li
        v-for="entry in entries"
        :key="entry.name"
        class="flex min-w-0 flex-col gap-1.5 px-3 py-2"
      >
        <div
          class="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-center sm:gap-3"
        >
          <TaskyBadge
            class="self-start sm:self-auto"
            :tone="TONE[entry.action]"
            :icon="ICON[entry.action]"
            :label="
              entry.action === 'Tried' ? __(entry.rule) : __(entry.action)
            "
          />
          <span class="min-w-0 flex-1 truncate text-sm text-ink-gray-8">
            {{ entry.subject }}
          </span>
          <span class="min-w-0 truncate font-mono text-xs text-ink-gray-5">
            {{ entry.sender }}
          </span>
          <time
            class="shrink-0 text-p-xs text-ink-gray-5"
            :datetime="entry.creation"
            :title="dateFormat(entry.creation, dateTooltipFormat)"
            >{{ timeAgo(entry.creation) }}</time
          >
        </div>
        <p
          v-if="entry.reason"
          class="min-w-0 break-words text-p-xs text-ink-gray-6"
        >
          {{ entry.reason }}
        </p>
        <details v-if="entry.mail_text" class="min-w-0 text-p-xs">
          <summary
            class="w-fit cursor-pointer text-ink-gray-6 hover:text-ink-gray-8"
          >
            {{ __("Read the mail") }}
          </summary>
          <p
            class="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words rounded bg-surface-gray-1 p-2 text-ink-gray-7"
          >
            {{ entry.mail_text }}
          </p>
        </details>
        <div
          v-if="entry.can_open || entry.ticket"
          class="flex flex-wrap items-center gap-2"
        >
          <template v-if="entry.can_open">
            <Button
              :label="__('Make a ticket')"
              :loading="busy === `open:${entry.name}`"
              :disabled="!!busy"
              @click="makeTicket(entry)"
            />
            <Button
              variant="ghost"
              :label="__('Always ignore this sender')"
              :loading="busy === `ignore:${entry.name}`"
              :disabled="!!busy || unsaved"
              :tooltip="unsaved ? __('Save your changes first') : ''"
              @click="alwaysIgnore(entry)"
            />
          </template>
          <a
            v-if="entry.ticket"
            class="text-p-xs text-ink-gray-7 underline"
            :href="`/helpdesk/tickets/${entry.ticket}`"
            target="_blank"
            rel="noopener noreferrer"
            >{{ __("Ticket {0}", entry.ticket) }}</a
          >
        </div>
      </li>
    </ul>
    <p v-else class="text-p-sm text-ink-gray-6">
      {{ __("No mail has been ignored or grouped yet.") }}
    </p>
    <a
      v-if="entries.length"
      class="w-fit text-p-sm text-ink-gray-7 underline"
      href="/app/hd-intake-log"
      target="_blank"
      rel="noopener noreferrer"
      >{{ __("See the whole log") }}</a
    >
  </div>
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { dateFormat, dateTooltipFormat, errorText, timeAgo } from "@/utils";
import { Button, call, toast } from "frappe-ui";
import { ref, type Component } from "vue";
import LucideBan from "~icons/lucide/ban";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFlaskConical from "~icons/lucide/flask-conical";
import LucideLayers from "~icons/lucide/layers";
import type { LogAction, LogEntry } from "./types";

defineProps<{
  entries: LogEntry[];
  /** The page has unsaved changes, which a saved sender would overwrite. */
  unsaved: boolean;
}>();
const emit = defineEmits<{
  recent: [entries: LogEntry[]];
  /** The settings as saved, with the sender on the ignore list. */
  saved: [settings: any];
}>();

const API = "helpdesk.api.intake";
const TONE: Record<LogAction, Tone> = {
  Ignored: "neutral",
  Grouped: "info",
  Resolved: "success",
  Tried: "info",
};
const ICON: Record<LogAction, Component> = {
  Ignored: LucideBan,
  Grouped: LucideLayers,
  Resolved: LucideCircleCheck,
  Tried: LucideFlaskConical,
};

const busy = ref("");

async function makeTicket(entry: LogEntry) {
  busy.value = `open:${entry.name}`;
  try {
    const made = await call(`${API}.make_ticket`, { name: entry.name });
    emit("recent", made.recent);
    toast.success(__("Ticket {0} opened from the mail", made.ticket));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't make a ticket of this mail")));
  } finally {
    busy.value = "";
  }
}

async function alwaysIgnore(entry: LogEntry) {
  busy.value = `ignore:${entry.name}`;
  try {
    const saved = await call(`${API}.always_ignore_sender`, {
      name: entry.name,
    });
    emit("saved", saved);
    toast.success(__("Mail from {0} is always ignored now", saved.sender));
  } catch (e) {
    toast.error(errorText(e, __("Couldn't add this sender")));
  } finally {
    busy.value = "";
  }
}
</script>
