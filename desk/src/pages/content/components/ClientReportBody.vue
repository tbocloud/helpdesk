<template>
  <div class="flex flex-col gap-4 transition-opacity">
    <MetaAccountNotices
      :accounts="report.accounts"
      :has-social="!!report.social"
      :insights-enabled="insightsEnabled"
      :no-social-text="
        __(
          'No social media account is connected for this client, so only the content calendar is reported. Connect Meta from the client\'s project, on its Meta tab.'
        )
      "
    />

    <section
      v-if="report.highlights.length"
      class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      :aria-labelledby="ids.highlights"
    >
      <h2 :id="ids.highlights" class="text-base font-semibold text-ink-gray-9">
        {{ __("Highlights") }}
      </h2>
      <ul class="flex flex-col gap-2">
        <li
          v-for="(line, i) in report.highlights"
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
      v-if="report.social"
      :social="report.social"
      :period-label="periodLabel"
    />

    <section
      class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      :aria-labelledby="ids.calendar"
    >
      <div class="flex flex-col gap-0.5">
        <h2 :id="ids.calendar" class="text-base font-semibold text-ink-gray-9">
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
              :class="item.attention ? 'text-danger' : 'text-ink-gray-9'"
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
            <div class="flex items-baseline justify-between gap-2 text-sm">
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
                  width: `${percent(stage.value, calendar.summary.posts)}%`,
                }"
              />
            </span>
          </li>
        </ul>
      </div>
    </section>

    <MetaDefinitions v-if="report.social" />
  </div>
</template>

<script setup lang="ts">
/** A client's report for a period: the Client report page's body, and the Digital
 * Marketing report's for the picked client. */
import { percent } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { computed, useId, type Component } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideInfo from "~icons/lucide/info";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import { type ClientReportData, type Tone } from "../socialReport";
import MetaAccountNotices from "./MetaAccountNotices.vue";
import MetaDefinitions from "./MetaDefinitions.vue";
import MetaInsights from "./MetaInsights.vue";

const props = defineProps<{
  report: ClientReportData;
  insightsEnabled: boolean;
  periodLabel: string;
}>();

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

const calendar = computed(() => props.report.calendar);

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
