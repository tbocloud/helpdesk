<template>
  <div class="flex flex-col gap-2">
    <div class="flex justify-end">
      <Button
        :label="__('Refresh')"
        :loading="leads.loading"
        @click="leads.reload()"
      >
        <template #prefix>
          <LucideRefreshCw class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </div>
    <ErrorMessage
      v-if="leads.error"
      role="alert"
      :message="__('Couldn\'t load the recent leads.')"
    />
    <p
      v-else-if="leads.data && !leads.data.length"
      class="text-p-sm text-ink-gray-6"
    >
      {{
        __(
          "None yet. Meta's Lead Ads Testing Tool sends a test lead from a connected Page."
        )
      }}
    </p>
    <ul
      v-else-if="leads.data"
      class="divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2"
    >
      <li
        v-for="lead in leads.data"
        :key="lead.name"
        class="flex flex-col gap-1 px-3 py-2"
      >
        <div class="flex flex-wrap items-center gap-2">
          <TaskyBadge
            :tone="STATUS[lead.status].tone"
            :icon="STATUS[lead.status].icon"
            :label="STATUS[lead.status].label"
          />
          <span class="min-w-0 truncate text-base text-ink-gray-9">
            {{ lead.person_name || __("Not read yet") }}
          </span>
          <span
            v-if="lead.erp_lead"
            class="font-mono text-sm text-ink-gray-7"
            >{{ lead.erp_lead }}</span
          >
          <span class="ms-auto text-sm text-ink-gray-6">
            {{ lead.page_name || lead.page_id }} ·
            <time :datetime="lead.creation">{{ timeAgo(lead.creation) }}</time>
          </span>
        </div>
        <div
          v-if="lead.error || canRetry(lead)"
          class="flex flex-wrap items-center justify-between gap-2"
        >
          <p v-if="lead.error" class="text-p-sm text-ink-gray-7">
            {{ lead.error }}
          </p>
          <Button
            v-if="canRetry(lead)"
            :label="__('Retry')"
            :loading="retry.loading && retry.params?.name === lead.name"
            @click="retry.submit({ name: lead.name })"
          />
        </div>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import TaskyBadge from "@/components/TaskyBadge.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { timeAgo } from "@/utils";
import { Button, createResource, ErrorMessage, toast } from "frappe-ui";
import type { Component } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleSlash from "~icons/lucide/circle-slash";
import LucideClock from "~icons/lucide/clock";
import LucideCopy from "~icons/lucide/copy";
import LucideRefreshCw from "~icons/lucide/refresh-cw";

type Status = "Queued" | "Created" | "Duplicate" | "Failed" | "Ignored";
interface MetaLead {
  name: string;
  status: Status;
  person_name?: string | null;
  page_name?: string | null;
  page_id?: string | null;
  erp_lead?: string | null;
  error?: string | null;
  creation: string;
}

const STATUS: Record<Status, { tone: Tone; icon: Component; label: string }> = {
  Queued: { tone: "neutral", icon: LucideClock, label: __("Queued") },
  Created: { tone: "success", icon: LucideCircleCheck, label: __("Created") },
  Duplicate: { tone: "info", icon: LucideCopy, label: __("Note on lead") },
  Failed: { tone: "danger", icon: LucideCircleAlert, label: __("Failed") },
  Ignored: {
    tone: "warning",
    icon: LucideCircleSlash,
    label: __("Not connected"),
  },
};

const leads = createResource({
  url: "helpdesk.api.meta.recent_leads",
  auto: true,
}) as { data?: MetaLead[]; loading: boolean; error: unknown; reload(): void };

const retry = createResource({
  url: "helpdesk.api.meta.retry_lead",
  onSuccess() {
    toast.success(__("Trying again"));
    leads.reload();
  },
  onError(e: { messages?: string[] }) {
    toast.error(e.messages?.[0] || __("Couldn't retry the lead"));
  },
});

function canRetry(lead: MetaLead) {
  return lead.status === "Failed" || lead.status === "Ignored";
}
</script>
