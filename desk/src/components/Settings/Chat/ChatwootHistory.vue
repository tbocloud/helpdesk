<template>
  <SettingsSection
    :title="__('Chatwoot\'s history')"
    :description="
      __(
        'Copies Chatwoot\'s old chats into Messages before Chatwoot is switched off: WhatsApp, website, Facebook and Instagram, with their files. Not the email inbox. Nothing is sent, no ticket is made and the AI doesn\'t answer. Copy again just before Chatwoot is switched off: what is kept already is skipped.'
      )
    "
  >
    <div class="flex flex-col gap-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <p class="text-p-sm text-ink-gray-7">{{ summary }}</p>
        <Button
          :label="
            state?.status ? __('Copy again') : __('Copy Chatwoot\'s history')
          "
          :loading="start.loading || !!state?.running"
          :disabled="!!state?.not_ready"
          @click="start.submit()"
        >
          <template #prefix><LucideHistory class="h-4 w-4" /></template>
        </Button>
      </div>
      <p v-if="state?.not_ready" class="text-p-sm text-ink-amber-3">
        {{ state.not_ready }}
      </p>
      <p v-if="report.error" class="text-p-sm text-ink-red-4">
        {{ report.error }}
      </p>

      <div v-if="report.were_open?.length" class="flex flex-col gap-1">
        <h3 class="text-base-medium text-ink-gray-8">
          {{
            __(
              "Chats Chatwoot still had open ({0})",
              String(report.were_open_count)
            )
          }}
        </h3>
        <p class="max-w-prose text-p-sm text-ink-gray-6">
          {{
            __(
              "They came in closed. Look at each: a customer who writes again opens their chat as usual."
            )
          }}
        </p>
        <ul class="flex flex-col gap-0.5 text-p-sm">
          <li v-for="chat in report.were_open" :key="chat.chat">
            <router-link
              class="text-ink-gray-8 underline"
              :to="{ name: 'Messages', query: { view: 'all', c: chat.chat } }"
              >{{
                chat.customer || __("Chat {0}", String(chat.conversation))
              }}</router-link
            >
            <span class="text-ink-gray-5">
              · {{ channelName(chat.channel) }}
              <template v-if="chat.last_message_at">
                · {{ chat.last_message_at.slice(0, 10) }}
              </template>
            </span>
          </li>
        </ul>
      </div>

      <div v-if="report.failed?.length" class="flex flex-col gap-1">
        <h3 class="text-base-medium text-ink-gray-8">
          {{ __("Not copied ({0})", String(report.failed_count)) }}
        </h3>
        <ul class="flex flex-col gap-0.5 text-p-sm text-ink-gray-7">
          <li v-for="item in report.failed" :key="item.conversation">
            {{
              __("Chatwoot chat {0}: {1}", String(item.conversation), item.why)
            }}
          </li>
        </ul>
      </div>
    </div>
  </SettingsSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, toast } from "frappe-ui";
import { computed, onBeforeUnmount, watch } from "vue";
import LucideHistory from "~icons/lucide/history";
import SettingsSection from "../SettingsSection.vue";

interface Report {
  conversations?: number;
  new_chats?: number;
  messages?: number;
  already_kept?: number;
  files?: number;
  files_not_copied?: number;
  failed_count?: number;
  failed?: { conversation: number; why: string }[];
  were_open_count?: number;
  were_open?: {
    chat: string;
    conversation: number;
    channel: string;
    customer: string;
    last_message_at: string;
  }[];
  error?: string;
}
interface State {
  status: "" | "Copying" | "Done" | "Failed" | "Stopped";
  running: boolean;
  started_at: string | null;
  finished_at: string | null;
  report: Report;
  not_ready: string;
}

const CHANNELS: Record<string, string> = {
  "Channel::Whatsapp": "WhatsApp",
  "Channel::WebWidget": __("Website"),
  "Channel::FacebookPage": "Facebook",
  "Channel::Instagram": "Instagram",
};
const POLL_MS = 5000;

const current = createResource({
  url: "helpdesk.api.chatwoot_history.get_state",
  auto: true,
});
const state = computed(() => current.data as State | undefined);
const report = computed<Report>(() => state.value?.report ?? {});

function channelName(channel: string): string {
  return CHANNELS[channel] || channel;
}

const summary = computed(() => {
  const s = state.value;
  if (!s) return "";
  const r = report.value;
  const counts = __(
    "{0} chats ({1} new), {2} messages and {3} files copied; {4} messages kept already.",
    String(r.conversations ?? 0),
    String(r.new_chats ?? 0),
    String(r.messages ?? 0),
    String(r.files ?? 0),
    String(r.already_kept ?? 0)
  );
  if (s.running) return __("Copying… so far: {0}", counts);
  if (s.status === "Done")
    return __("Copied on {0}: {1}", (s.finished_at || "").slice(0, 16), counts);
  if (s.status === "Failed") return __("The last copy stopped: {0}", counts);
  if (s.status === "Stopped")
    return __("The last copy was cut off: {0} Copy again to go on.", counts);
  return __("Not copied yet.");
});

// while it copies, the page follows it
let timer: ReturnType<typeof setInterval> | undefined;
watch(
  () => state.value?.running,
  (running) => {
    if (running && !timer) timer = setInterval(() => current.reload(), POLL_MS);
    if (!running && timer) {
      clearInterval(timer);
      timer = undefined;
    }
  }
);
onBeforeUnmount(() => timer && clearInterval(timer));

const start = createResource({
  url: "helpdesk.api.chatwoot_history.start",
  method: "POST",
  onSuccess(data: State) {
    current.setData(data);
    toast.success(__("Copying Chatwoot's history"));
  },
  onError(e: unknown) {
    toast.error(errorText(e, __("Couldn't start the copy")));
  },
});
</script>
