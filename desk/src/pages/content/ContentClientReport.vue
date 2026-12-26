<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="flex min-w-0 flex-col gap-1">
          <div
            class="flex min-w-0 items-center gap-1.5 text-lg font-bold md:text-[28px] md:leading-[1.2] md:tracking-[-0.02em]"
          >
            <router-link
              :to="{ name: 'ContentCalendar' }"
              class="truncate rounded text-ink-gray-6 hover:text-ink-gray-9"
              >{{ __("Content Calendar") }}</router-link
            >
            <LucideChevronRight
              class="size-5 shrink-0 text-ink-gray-5"
              aria-hidden="true"
            />
            <h1 class="truncate text-ink-gray-9">{{ __("Client report") }}</h1>
          </div>
          <p class="hidden text-[14px] text-ink-gray-6 md:block">
            {{
              __(
                "How the client's Instagram and Facebook did and what the content calendar delivered."
              )
            }}
          </p>
        </div>
      </template>
      <template #right-header>
        <Button
          v-if="syncable.length"
          size="md"
          :label="__('Sync now')"
          :tooltip="__('Read the last 90 days from Meta again')"
          :loading="syncing"
          @click="state.syncNow"
        >
          <template #prefix
            ><LucideRefreshCw class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="__('Download this report as a PDF to send to the client')"
          :disabled="!data?.report"
          @click="state.downloadPdf"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative flex-1 overflow-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <SocialReportFilters :state="state" />

        <div
          v-if="report.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(report.error, __("Couldn't load the report.")) }}
          <Button size="sm" :label="__('Retry')" @click="report.reload()" />
        </div>

        <div
          v-else-if="report.loading && !data"
          class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          aria-busy="true"
        >
          <div
            v-for="i in 4"
            :key="i"
            class="h-36 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            v-for="i in 2"
            :key="`chart-${i}`"
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-3"
          />
        </div>

        <template v-else-if="data">
          <p
            v-if="!data.clients.length"
            class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
          >
            {{
              __(
                "No clients to report on yet. A client shows here once it has a post in the content calendar or a connected Meta account."
              )
            }}
          </p>

          <ClientReportBody
            v-else-if="data.report"
            :report="data.report"
            :insights-enabled="data.insights_enabled"
            :period-label="state.periodLabel"
            :class="report.loading ? 'opacity-60' : ''"
          />
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { toRefs } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideFileText from "~icons/lucide/file-text";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import ClientReportBody from "./components/ClientReportBody.vue";
import SocialReportFilters from "./components/SocialReportFilters.vue";
import { useSocialReport } from "./useSocialReport";

const state = useSocialReport(
  ["last_28_days", "this_week", "last_week", "this_month", "last_month"],
  "this_month"
);
const { report, data, syncable, syncing } = toRefs(state);
</script>
