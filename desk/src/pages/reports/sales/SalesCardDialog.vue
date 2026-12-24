<template>
  <!-- what a number card adds up, a line for each -->
  <Dialog
    :open="!!details"
    size="2xl"
    :title="details?.title"
    @update:open="(open: boolean) => !open && emit('close')"
  >
    <div v-if="details" class="flex flex-col gap-3">
      <div class="flex items-start justify-between gap-4">
        <p class="text-p-sm text-ink-gray-6">{{ details.note }}</p>
        <p
          class="shrink-0 font-mono text-lg font-bold tabular-nums text-ink-gray-9"
        >
          {{ details.total }}
        </p>
      </div>
      <p
        v-if="!details.rows.length"
        class="rounded-lg bg-surface-gray-1 px-4 py-10 text-center text-p-sm text-ink-gray-6"
      >
        {{ details.empty }}
      </p>
      <ul
        v-else
        class="max-h-[60vh] divide-y divide-outline-gray-1 overflow-y-auto rounded-lg border border-outline-gray-2"
        role="list"
      >
        <li v-for="row in details.rows" :key="row.key">
          <component
            :is="row.to ? RouterLink : 'div'"
            v-bind="row.to ? { to: row.to } : {}"
            class="flex items-start justify-between gap-4 px-3 py-2.5"
            :class="
              row.to &&
              'hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight'
            "
          >
            <span class="flex min-w-0 flex-col gap-0.5">
              <span class="truncate text-sm font-medium text-ink-gray-9">{{
                row.title
              }}</span>
              <span v-if="row.sub" class="text-xs text-ink-gray-6">{{
                row.sub
              }}</span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5">
              <span
                class="font-mono text-sm font-semibold tabular-nums text-ink-gray-9"
                >{{ row.value }}</span
              >
              <span
                v-if="row.when"
                class="flex items-center gap-1 text-xs tabular-nums"
                :class="row.overdue ? 'text-danger' : 'text-ink-gray-6'"
              >
                <LucideCalendarX
                  v-if="row.overdue"
                  class="size-3.5"
                  aria-hidden="true"
                />
                {{ row.overdue ? __("Overdue, {0}", row.when) : row.when }}
              </span>
            </span>
          </component>
        </li>
      </ul>
    </div>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Dialog } from "frappe-ui";
import { RouterLink } from "vue-router";
import LucideCalendarX from "~icons/lucide/calendar-x";
import type { CardDetails } from "./salesReport";

/** null closes it */
defineProps<{ details: CardDetails | null }>();
const emit = defineEmits<{ close: [] }>();
</script>
