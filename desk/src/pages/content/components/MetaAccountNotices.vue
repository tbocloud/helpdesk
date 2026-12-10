<template>
  <!-- why some social numbers are missing, and what to do about it -->
  <p
    v-if="!hasSocial"
    class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
  >
    <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
    {{ noSocialText }}
  </p>
  <p
    v-else-if="!insightsEnabled"
    class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
  >
    <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
    {{
      __(
        "Reach reports are off, so no new numbers come from Meta. A System Manager turns them on in Settings → Meta once Meta has approved the insights permissions."
      )
    }}
  </p>
  <div
    v-for="account in notices"
    :key="account.project"
    class="flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3.5 text-p-sm text-ink-gray-8"
    :class="account.tone === 'info' ? 'bg-info-soft' : 'bg-warning-soft'"
    :role="account.tone === 'info' ? 'status' : 'alert'"
  >
    <span class="flex items-start gap-2">
      <component
        :is="account.tone === 'info' ? LucideClock : LucideTriangleAlert"
        class="mt-0.5 size-4 shrink-0"
        :class="account.tone === 'info' ? 'text-info' : 'text-warning'"
        aria-hidden="true"
      />
      <span>
        <b class="font-semibold">{{ account.name }}:</b>
        {{ account.text }}
      </span>
    </span>
    <Button
      v-if="account.fix"
      size="sm"
      :label="__('Open the Meta tab')"
      :route="{ name: 'TaskyMeta', params: { projectId: account.project } }"
    />
  </div>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui";
import { computed } from "vue";
import LucideClock from "~icons/lucide/clock";
import LucideInfo from "~icons/lucide/info";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import { accountNotices, type Account } from "../socialReport";

const props = defineProps<{
  accounts: Account[];
  hasSocial: boolean;
  insightsEnabled: boolean;
  /** what the page says when the client has no Meta account connected */
  noSocialText: string;
}>();

const notices = computed(() => accountNotices(props.accounts));
</script>
