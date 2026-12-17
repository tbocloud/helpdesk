<template>
  <SettingsSection
    :title="__('Sort new mail')"
    :description="
      __(
        'After the rules, the AI reads each new mail of these mailboxes before it makes a ticket. Notices nobody needs to act on are ignored, support opens a Support ticket, and the rest goes to Messages for the team of its purpose. Replies and known customers\' mail are never ignored.'
      )
    "
  >
    <ul
      v-if="rows.length"
      class="flex flex-col divide-y divide-outline-gray-1 rounded-lg border border-outline-gray-2"
      :aria-label="__('Mailboxes to sort')"
    >
      <li
        v-for="(row, index) in rows"
        :key="index"
        class="flex min-w-0 flex-col gap-2 p-3 sm:p-4"
      >
        <div
          class="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-3 sm:grid-cols-[minmax(0,1fr)_10rem_auto]"
        >
          <FormControl
            v-model="row.email_account"
            type="select"
            class="col-span-2 sm:col-span-1"
            :label="__('Mailbox')"
            :options="optionsFor(row)"
          />
          <FormControl
            v-model="row.mode"
            type="select"
            :label="__('Sorting')"
            :options="MODES"
          />
          <Button
            variant="ghost"
            :aria-label="__('Remove {0}', row.email_account || __('mailbox'))"
            @click="rows.splice(index, 1)"
          >
            <LucideTrash2 class="size-4" aria-hidden="true" />
          </Button>
        </div>
        <p class="text-p-xs text-ink-gray-6">{{ MODE_HELP[row.mode] }}</p>
      </li>
    </ul>
    <p v-else class="text-p-sm text-ink-gray-6">
      {{ __("No mailbox is sorted: every new mail opens a Support ticket.") }}
    </p>
    <ul
      v-if="rows.length && warnings.length"
      role="status"
      class="flex flex-col gap-1.5 rounded-lg border border-outline-gray-2 p-3"
    >
      <li
        v-for="warning in warnings"
        :key="warning"
        class="flex items-start gap-1.5 text-p-sm text-ink-gray-8"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0 text-warning"
          aria-hidden="true"
        />
        <span class="min-w-0 break-words">{{ warning }}</span>
      </li>
    </ul>
    <div>
      <Button
        :label="__('Add mailbox')"
        :disabled="!unused.length"
        :tooltip="
          unused.length
            ? ''
            : __('Every mailbox that opens tickets is listed already')
        "
        @click="rows.push({ email_account: unused[0].name, mode: 'Try' })"
      >
        <template #prefix>
          <LucidePlus class="size-4" aria-hidden="true" />
        </template>
      </Button>
    </div>
  </SettingsSection>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, FormControl } from "frappe-ui";
import { computed } from "vue";
import LucidePlus from "~icons/lucide/plus";
import LucideTrash2 from "~icons/lucide/trash-2";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import SettingsSection from "../SettingsSection.vue";
import type { Mailbox, SortedMailbox, SortMode } from "./types";

const props = defineProps<{
  /** The Email Accounts whose new mail opens tickets. */
  mailboxes: Mailbox[];
  /** What keeps sorting from working, from the saved settings. */
  warnings: string[];
}>();
const rows = defineModel<SortedMailbox[]>({ required: true });

const MODES: { label: string; value: SortMode }[] = [
  { label: __("Off"), value: "Off" },
  { label: __("Try"), value: "Try" },
  { label: __("On"), value: "On" },
];
const MODE_HELP: Record<SortMode, string> = {
  Off: __("Not sorted: every new mail opens a Support ticket."),
  Try: __(
    "Every mail still opens its Support ticket, with a note on what the AI would do. The list below shows those too."
  ),
  On: __(
    "The AI's reading decides. An ignored mail is kept in the list below for 30 days."
  ),
};

const label = (m: Mailbox) =>
  m.email_id && m.email_id !== m.name ? `${m.name} (${m.email_id})` : m.name;
const unused = computed(() => {
  const listed = new Set(rows.value.map((r) => r.email_account));
  return props.mailboxes.filter((m) => !listed.has(m.name));
});

/** The row's own mailbox and the unlisted ones; one that no longer opens tickets stays visible. */
function optionsFor(row: SortedMailbox) {
  const own = props.mailboxes.find((m) => m.name === row.email_account) ?? {
    name: row.email_account,
    email_id: "",
  };
  return [own, ...unused.value].map((m) => ({
    label: label(m),
    value: m.name,
  }));
}
</script>
