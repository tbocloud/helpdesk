<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :icon="LucideClipboardList"
      :title="__('Checklists')"
      :subtitle="
        __(
          'The discovery checklists filled in at first meetings, latest first.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :aria-label="__('Refresh')"
          :loading="list.loading"
          @click="list.reload()"
        >
          <LucideRefreshCw class="size-4" aria-hidden="true" />
        </Button>
        <!-- the printed form, to fill in by hand -->
        <Dropdown :options="blankOptions">
          <Button size="md" :label="__('Download blank')">
            <template #prefix>
              <LucideFileDown class="size-4" aria-hidden="true" />
            </template>
          </Button>
        </Dropdown>
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <section
          class="rounded-xl border border-outline-gray-2 bg-surface-base"
          :aria-label="__('Filled-in checklists')"
        >
          <div
            class="flex flex-col gap-3 border-b border-outline-gray-2 px-4 py-4 sm:flex-row sm:items-center"
          >
            <FormControl
              v-model="search"
              class="sm:w-80"
              size="md"
              type="text"
              :placeholder="__('Search by lead')"
              :aria-label="__('Search by lead')"
            >
              <template #prefix>
                <LucideSearch
                  class="size-4 text-ink-gray-5"
                  aria-hidden="true"
                />
              </template>
            </FormControl>
            <TabButtons v-model="checklist" :buttons="checklistTabs" />
          </div>

          <TaskyState
            v-if="list.error && !rows.length"
            class="py-10"
            error
            :icon="LucideCircleAlert"
            :title="__('Couldn\'t load the checklists')"
            :message="
              errorText(list.error, __('Check your connection and try again.'))
            "
          >
            <Button :label="__('Retry')" @click="list.reload()" />
          </TaskyState>
          <p
            v-else-if="list.loading && !list.data"
            class="py-10 text-center text-p-sm text-ink-gray-6"
          >
            {{ __("Loading the checklists…") }}
          </p>
          <TaskyState
            v-else-if="!rows.length"
            class="py-10"
            :icon="LucideClipboardList"
            :title="
              search || checklist
                ? __('No checklist matches')
                : __('No checklists yet')
            "
            :message="
              search || checklist
                ? __('Try another search or show all.')
                : __(
                    'Open a lead and press Checklist, or start a meeting with a lead. What you save shows here.'
                  )
            "
          />

          <ul v-else class="divide-y divide-outline-gray-1">
            <li
              v-for="row in rows"
              :key="row.name"
              class="flex flex-col gap-2 px-4 py-3 hover:bg-surface-gray-1 sm:flex-row sm:items-center sm:gap-4"
            >
              <div class="min-w-0 flex-1">
                <router-link
                  :to="{ name: 'Lead', params: { leadId: row.lead } }"
                  class="truncate rounded text-base-medium text-ink-gray-9 hover:text-brand-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                >
                  {{ row.lead_name || row.lead }}
                </router-link>
                <p class="truncate text-p-xs text-ink-gray-6">
                  <span class="font-mono">{{ row.lead }}</span>
                  <template v-if="row.lead_type">
                    · {{ row.lead_type }}</template
                  >
                </p>
              </div>
              <span
                class="w-fit shrink-0 rounded-full bg-surface-gray-2 px-2.5 py-0.5 text-xs font-medium text-ink-gray-7"
              >
                {{ row.checklist }}
              </span>
              <span class="shrink-0 text-sm text-ink-gray-7 sm:w-32">
                <span class="font-mono tabular-nums">{{
                  __("{0} of {1} answered", row.ticked, row.total)
                }}</span>
                <span class="block text-p-xs text-ink-gray-6">
                  {{
                    row.meetings.length === 1
                      ? __("1 meeting")
                      : __("{0} meetings", row.meetings.length)
                  }}
                </span>
              </span>
              <span class="shrink-0 text-p-xs text-ink-gray-6 sm:w-44">
                {{ row.modified_by_name }} ·
                <time :datetime="row.modified">{{
                  dayjs(row.modified).format("D MMM, HH:mm")
                }}</time>
              </span>
              <div class="flex shrink-0 gap-1">
                <Button
                  class="size-9 bg-brand-soft text-brand-ink"
                  :aria-label="
                    __('Open the checklist of {0}', row.lead_name || row.lead)
                  "
                  :tooltip="__('Open')"
                  @click="opened = row"
                >
                  <LucideSquarePen class="size-4" aria-hidden="true" />
                </Button>
                <!-- each meeting's summary, or the whole checklist -->
                <Dropdown :options="rowDownloads(row)">
                  <Button
                    class="size-9"
                    variant="ghost"
                    :aria-label="
                      __(
                        'Download the checklist of {0}',
                        row.lead_name || row.lead
                      )
                    "
                    :tooltip="__('Download PDF')"
                  >
                    <LucideDownload class="size-4" aria-hidden="true" />
                  </Button>
                </Dropdown>
              </div>
            </li>
          </ul>

          <div
            v-if="total > PAGE"
            class="flex items-center justify-between gap-2 border-t border-outline-gray-2 px-4 py-3.5 text-p-sm text-ink-gray-6"
          >
            <span class="tabular-nums">
              {{
                __(
                  "Showing {0}–{1} of {2}",
                  start + 1,
                  start + rows.length,
                  total
                )
              }}
            </span>
            <div class="flex gap-2">
              <Button
                :label="__('Previous')"
                :disabled="start === 0"
                @click="start = Math.max(start - PAGE, 0)"
              />
              <Button
                :label="__('Next')"
                :disabled="start + PAGE >= total"
                @click="start += PAGE"
              />
            </div>
          </div>
        </section>
      </div>
    </div>

    <LeadChecklistDialog
      v-if="opened"
      :open="!!opened"
      :lead="opened.lead"
      @update:open="(isOpen) => !isOpen && (opened = null)"
      @saved="list.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import TaskyState from "@/components/TaskyState.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { refDebounced } from "@vueuse/core";
import {
  Button,
  createResource,
  dayjs,
  Dropdown,
  FormControl,
  TabButtons,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideDownload from "~icons/lucide/download";
import LucideFileDown from "~icons/lucide/file-down";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideSearch from "~icons/lucide/search";
import LucideSquarePen from "~icons/lucide/square-pen";
import LeadChecklistDialog from "./LeadChecklistDialog.vue";
import { checklistPdfUrl, type ChecklistRow } from "./leadChecklists";

const PAGE = 20;

const search = ref("");
const searchDebounced = refDebounced(search, 300);
const checklist = ref("");
const start = ref(0);
const opened = ref<ChecklistRow | null>(null);

const list = createResource({
  url: "helpdesk.api.lead_checklists.list_lead_checklists",
  makeParams: () => ({
    search: searchDebounced.value,
    checklist: checklist.value,
    start: start.value,
    page_length: PAGE,
  }),
  auto: true,
});

const rows = computed(() => (list.data?.rows ?? []) as ChecklistRow[]);
const total = computed(() => (list.data?.total ?? 0) as number);
const names = computed(() => (list.data?.checklists ?? []) as string[]);

const checklistTabs = computed(() => [
  { label: __("All"), value: "" },
  ...names.value.map((name) => ({ label: name, value: name })),
]);

function rowDownloads(row: ChecklistRow) {
  const go = (url: string) => () => (window.location.href = url);
  return [
    ...row.meetings.map((m) => ({
      label: __("{0} summary", m.label),
      onClick: go(checklistPdfUrl(row.checklist, row.lead, m.no)),
    })),
    {
      label: __("Full checklist"),
      onClick: go(checklistPdfUrl(row.checklist, row.lead)),
    },
  ];
}

const blankOptions = computed(() =>
  names.value.map((name) => ({
    label: __("{0} checklist", name),
    onClick: () => (window.location.href = checklistPdfUrl(name)),
  }))
);

// a new filter starts at the first page (moving there reloads)
watch([searchDebounced, checklist], () => {
  if (start.value) start.value = 0;
  else list.reload();
});
watch(start, () => list.reload());
</script>
