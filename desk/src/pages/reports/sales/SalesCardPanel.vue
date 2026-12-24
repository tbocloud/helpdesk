<template>
  <!-- what a number card counts, a line for each: its own rows, or the leads behind it read
       from the ERP site a page at a time -->
  <SlideOver
    :open="!!details"
    :title="shown?.title ?? ''"
    :subtitle="shown?.note"
    @update:open="(open: boolean) => !open && emit('close')"
  >
    <div v-if="shown" class="flex flex-col gap-3">
      <p class="flex items-baseline justify-between gap-4">
        <span
          class="font-mono text-2xl font-bold tabular-nums text-ink-gray-9"
          >{{ shown.total }}</span
        >
        <span
          v-if="shown.leads && rows.length"
          class="text-xs tabular-nums text-ink-gray-6"
          aria-live="polite"
        >
          {{
            __(
              "Showing {0} of {1} leads",
              rows.length.toLocaleString(),
              found.toLocaleString()
            )
          }}
        </span>
      </p>

      <ul
        v-if="rows.length"
        class="flex flex-col divide-y divide-outline-gray-1"
        role="list"
      >
        <li v-for="row in rows" :key="row.key">
          <component
            :is="row.to ? RouterLink : 'div'"
            v-bind="row.to ? { to: row.to } : {}"
            class="flex items-start gap-3 rounded px-1 py-2.5"
            :class="
              row.to &&
              'hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight'
            "
          >
            <PersonAvatar v-if="row.person" :name="row.person" size="md" />
            <span class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="truncate text-sm font-medium text-ink-gray-9">{{
                row.title
              }}</span>
              <span v-if="row.sub" class="text-xs text-ink-gray-6">{{
                row.sub
              }}</span>
              <span v-if="row.who" class="text-xs text-ink-gray-7">{{
                row.who
              }}</span>
            </span>
            <span class="flex shrink-0 flex-col items-end gap-0.5">
              <span class="text-sm font-semibold tabular-nums text-ink-gray-9">
                {{ row.value }}
              </span>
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

      <div
        v-if="failed"
        class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3 text-p-sm text-danger"
        role="alert"
      >
        {{ failed }}
        <Button size="sm" :label="__('Retry')" @click="load" />
      </div>
      <div
        v-else-if="loading && !rows.length"
        class="flex flex-col gap-2"
        role="status"
        :aria-label="__('Loading the leads')"
      >
        <div
          v-for="i in 6"
          :key="i"
          class="h-12 animate-pulse rounded-lg bg-surface-gray-3"
        />
      </div>
      <p
        v-else-if="!rows.length"
        class="py-14 text-center text-p-sm text-ink-gray-6"
      >
        {{ shown.empty }}
      </p>
      <Button
        v-else-if="more"
        class="self-center"
        size="md"
        :label="__('Load more')"
        :loading="loading"
        @click="load"
      />
    </div>
    <template v-if="shown?.leads" #footer>
      <Button
        size="md"
        :label="__('Open in Leads')"
        :route="leadsLink(shown.leads)"
      />
    </template>
  </SlideOver>
</template>

<script setup lang="ts">
import PersonAvatar from "@/components/PersonAvatar.vue";
import SlideOver from "@/components/SlideOver.vue";
import type { LeadRow } from "@/pages/leads/leads";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, call } from "frappe-ui";
import { computed, ref, shallowRef, watch } from "vue";
import { RouterLink } from "vue-router";
import LucideCalendarX from "~icons/lucide/calendar-x";
import { leadDetail, leadsLink, type CardDetails } from "./salesReport";

const PAGE_LENGTH = 50;

/** null closes it */
const props = defineProps<{ details: CardDetails | null }>();
const emit = defineEmits<{ close: [] }>();

// the last card opened, so the panel keeps its words while it slides out
const shown = shallowRef<CardDetails | null>(null);
const leads = shallowRef<LeadRow[]>([]);
const found = ref(0);
const loading = ref(false);
const failed = ref("");
// the next page's start: not the rows shown, as a lead that moved between pages shows once
const next = ref(0);
let opened = 0;

const rows = computed(() =>
  shown.value?.leads
    ? leads.value.map((row) => leadDetail(row, shown.value!.leads!))
    : shown.value?.rows ?? []
);
const more = computed(() => !!shown.value?.leads && next.value < found.value);

watch(
  () => props.details,
  (details) => {
    // an answer for a card that was closed is dropped
    opened++;
    loading.value = false;
    if (!details) return;
    shown.value = details;
    leads.value = [];
    found.value = 0;
    next.value = 0;
    failed.value = "";
    if (details.leads) load();
  }
);

async function load() {
  const query = shown.value?.leads;
  if (!query || loading.value) return;
  const turn = opened;
  loading.value = true;
  failed.value = "";
  try {
    const answer: { rows: LeadRow[]; total: number } = await call(
      "helpdesk.api.leads.list_leads",
      {
        view: "all",
        stage: query.stage,
        owner: query.owner,
        metric: query.metric,
        period: query.period,
        from_date: query.from,
        to_date: query.to,
        start: next.value,
        page_length: PAGE_LENGTH,
      }
    );
    if (turn !== opened) return;
    const seen = new Set(leads.value.map((row) => row.name));
    leads.value = [
      ...leads.value,
      ...answer.rows.filter((row) => !seen.has(row.name)),
    ];
    // an empty page is the end, whatever the total says
    next.value += PAGE_LENGTH;
    found.value = answer.rows.length ? answer.total : leads.value.length;
  } catch (error) {
    if (turn === opened)
      failed.value = errorText(error, __("Couldn't load the leads."));
  } finally {
    if (turn === opened) loading.value = false;
  }
}
</script>
