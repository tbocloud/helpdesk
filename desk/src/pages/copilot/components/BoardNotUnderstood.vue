<template>
  <div class="flex flex-col gap-4">
    <SectionCard
      :title="__('What Copilot did not understand')"
      :description="
        __(
          'Messages to TBO Copilot in Teams or the panel in the last 30 days that it did not understand, or answered only by asking which one was meant. The most common are the next requests to teach it.'
        )
      "
      :count="data ? data.total : undefined"
    >
      <p
        v-if="rows.length"
        class="px-4 pb-2 text-sm text-ink-gray-6"
        aria-live="polite"
      >
        {{
          __(
            "{0} not understood · {1} asked which one",
            String(data?.not_understood ?? 0),
            String(data?.asked_which ?? 0)
          )
        }}
        <template v-if="data && data.total > rows.length">
          ·
          {{
            __(
              "showing the newest {0} of {1}",
              String(rows.length),
              String(data.total)
            )
          }}
        </template>
      </p>
      <ul v-if="rows.length" class="border-t border-outline-gray-1">
        <li
          v-for="row in rows"
          :key="`${row.user}-${row.at}`"
          class="border-b border-outline-gray-1 px-4 py-3 last:border-b-0"
        >
          <div class="flex flex-wrap items-center gap-1.5">
            <Badge
              :label="__(row.missed)"
              :theme="row.missed === 'Not understood' ? 'orange' : 'gray'"
              size="sm"
            />
            <span class="text-sm text-ink-gray-7">{{ row.name }}</span>
            <span class="text-sm text-ink-gray-5">{{
              row.at.slice(0, 16)
            }}</span>
            <span
              v-if="row.intent && row.intent !== 'unclear'"
              class="font-mono text-sm text-ink-gray-5"
            >
              {{ row.intent }}
            </span>
          </div>
          <p
            class="mt-1 whitespace-pre-line break-words text-base text-ink-gray-9"
          >
            {{ row.text }}
          </p>
          <p v-if="row.answer" class="mt-1 break-words text-sm text-ink-gray-6">
            {{ __("Copilot answered: {0}", row.answer) }}
          </p>
        </li>
      </ul>
      <p v-else-if="data" class="px-4 pb-4 text-sm text-ink-gray-5">
        {{ __("Copilot understood every message in the last 30 days.") }}
      </p>
      <div
        v-else-if="missed.loading"
        class="mx-4 mb-4 h-24 animate-pulse rounded-lg bg-surface-gray-1"
      />
      <ErrorMessage
        v-else-if="missed.error"
        class="px-4 pb-4"
        :message="errorText(missed.error, __('Couldn\'t read the list'))"
      />
    </SectionCard>
  </div>
</template>

<script setup lang="ts">
// Phase 41: what people asked TBO Copilot that it didn't understand (Agent Managers)
import SectionCard from "@/components/SectionCard.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Badge, createResource, ErrorMessage } from "frappe-ui";
import { computed } from "vue";
import { BOARD_API, useBoardRefresh } from "../boardMeta";

type Missed = {
  at: string;
  user: string;
  name: string;
  text: string;
  missed: "Not understood" | "Asked which";
  intent: string;
  answer: string;
};

// the newest 300 of the window, with the counts of all of it
type MissedList = {
  days: number;
  rows: Missed[];
  total: number;
  not_understood: number;
  asked_which: number;
};

const missed = createResource({
  url: `${BOARD_API}.not_understood`,
  params: { days: 30 },
  auto: true,
});
useBoardRefresh(missed);
const data = computed(() => missed.data as MissedList | undefined);
const rows = computed(() => data.value?.rows || []);
</script>
