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

          <div
            v-else-if="data.report"
            class="flex flex-col gap-4 transition-opacity"
            :class="report.loading ? 'opacity-60' : ''"
          >
            <MetaAccountNotices
              :accounts="accounts"
              :has-social="!!social"
              :insights-enabled="data.insights_enabled"
              :no-social-text="
                __(
                  'No social media account is connected for this client, so only the content calendar is reported. Connect Meta from the client\'s project, on its Meta tab.'
                )
              "
            />

            <section
              v-if="data.report.highlights.length"
              class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.highlights"
            >
              <h2
                :id="ids.highlights"
                class="text-base font-semibold text-ink-gray-9"
              >
                {{ __("Highlights") }}
              </h2>
              <ul class="flex flex-col gap-2">
                <li
                  v-for="(line, i) in data.report.highlights"
                  :key="i"
                  class="flex items-start gap-2 text-p-sm text-ink-gray-8"
                >
                  <component
                    :is="TONES[line.tone].icon"
                    class="mt-0.5 size-4 shrink-0"
                    :class="TONES[line.tone].ink"
                    aria-hidden="true"
                  />
                  <span>
                    <span class="sr-only">{{ TONES[line.tone].label }}: </span>
                    {{ line.text }}
                  </span>
                </li>
              </ul>
            </section>

            <MetaInsights
              v-if="social"
              :social="social"
              :period-label="state.periodLabel"
            />

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              :aria-labelledby="ids.calendar"
            >
              <div class="flex flex-col gap-0.5">
                <h2
                  :id="ids.calendar"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("Content calendar") }}
                </h2>
                <p class="text-xs text-ink-gray-6">
                  {{
                    __(
                      "The client's posts due in this period, where they are in approval, and their open tasks."
                    )
                  }}
                </p>
              </div>
              <p
                v-if="!calendar.summary.posts"
                class="py-6 text-center text-p-sm text-ink-gray-6"
              >
                {{ __("No posts were due in this period.") }}
              </p>
              <div v-else class="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <dl class="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div
                    v-for="item in deliveryCounts"
                    :key="item.label"
                    class="flex flex-col gap-0.5 rounded-lg bg-surface-gray-1 px-3 py-2"
                  >
                    <dt class="text-xs text-ink-gray-6">{{ item.label }}</dt>
                    <dd
                      class="font-mono text-lg font-semibold tabular-nums"
                      :class="
                        item.attention ? 'text-danger' : 'text-ink-gray-9'
                      "
                    >
                      {{ item.value }}
                    </dd>
                  </div>
                </dl>
                <ul class="flex flex-col gap-2.5" :aria-label="__('Approval')">
                  <li
                    v-for="stage in approvalStages"
                    :key="stage.key"
                    class="flex flex-col gap-1"
                  >
                    <div
                      class="flex items-baseline justify-between gap-2 text-sm"
                    >
                      <span class="text-ink-gray-8">{{ stage.label }}</span>
                      <b class="font-semibold tabular-nums text-ink-gray-9">{{
                        stage.value
                      }}</b>
                    </div>
                    <span
                      class="h-1.5 overflow-hidden rounded-full bg-surface-gray-2"
                      aria-hidden="true"
                    >
                      <span
                        class="block h-full rounded-full bg-brand"
                        :style="{
                          width: `${percent(
                            stage.value,
                            calendar.summary.posts
                          )}%`,
                        }"
                      />
                    </span>
                  </li>
                </ul>
              </div>
            </section>

            <MetaDefinitions v-if="social" />
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import { percent } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button } from "frappe-ui";
import { computed, toRefs, useId, type Component } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import LucideRefreshCw from "~icons/lucide/refresh-cw";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import MetaAccountNotices from "./components/MetaAccountNotices.vue";
import MetaDefinitions from "./components/MetaDefinitions.vue";
import MetaInsights from "./components/MetaInsights.vue";
import SocialReportFilters from "./components/SocialReportFilters.vue";
import { type Tone } from "./socialReport";
import { useSocialReport } from "./useSocialReport";

// a highlight's tone is said in words too, for readers who can't see the icon
const TONES: Record<Tone, { icon: Component; ink: string; label: string }> = {
  good: {
    icon: LucideCircleCheck,
    ink: "text-success",
    label: __("Going well"),
  },
  attention: {
    icon: LucideTriangleAlert,
    ink: "text-warning",
    label: __("Needs attention"),
  },
  info: { icon: LucideInfo, ink: "text-info", label: __("Note") },
};

const ids = {
  highlights: useId(),
  calendar: useId(),
};

// -- the client, the period and the report

const state = useSocialReport(
  ["last_28_days", "this_week", "last_week", "this_month", "last_month"],
  "this_month"
);
const { report, data, social, accounts, syncable, syncing } = toRefs(state);
const calendar = computed(() => data.value!.report!.calendar);

// -- the content calendar

const deliveryCounts = computed(() => {
  const { summary, tasks } = calendar.value;
  return [
    { label: __("Due"), value: summary.posts },
    { label: __("Published"), value: summary.published },
    {
      label: __("On time"),
      value: summary.on_time_pct == null ? "—" : `${summary.on_time_pct}%`,
    },
    {
      label: __("Missed"),
      value: summary.missed,
      attention: summary.missed > 0,
    },
    { label: __("Still to come"), value: summary.upcoming },
    { label: __("Open tasks"), value: tasks.pending },
    {
      label: __("Overdue tasks"),
      value: tasks.overdue,
      attention: tasks.overdue > 0,
    },
  ];
});

const approvalStages = computed(() =>
  [
    { key: "in_production", label: __("In production") },
    { key: "with_client", label: __("Waiting on the client") },
    { key: "changes_requested", label: __("Changes requested") },
    { key: "approved", label: __("Approved or scheduled") },
    { key: "published", label: __("Published") },
  ].map((stage) => ({
    ...stage,
    value: calendar.value.approvals[stage.key] ?? 0,
  }))
);
</script>
