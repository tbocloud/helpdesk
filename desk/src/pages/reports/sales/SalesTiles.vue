<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("At a glance") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "Leads as they stand today; meetings, proposals and wins in {0}. Click a card for its leads.",
            monthLabel(report.month)
          )
        }}
      </p>
    </div>
    <div
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7"
    >
      <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideHeart from "~icons/lucide/heart";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideTrophy from "~icons/lucide/trophy";
import LucideUsers from "~icons/lucide/users";
import LucideXCircle from "~icons/lucide/circle-x";
import {
  metricLink,
  moneyText,
  monthLabel,
  stageLink,
  type Previous,
  type SalesReport,
} from "./salesReport";

const props = defineProps<{
  report: SalesReport;
  /** one salesperson's leads; everyone's in the scope when not given */
  owner?: string;
}>();
const headingId = useId();

const ofAll = (count: number) => {
  const total = props.report.summary.total;
  return total
    ? __("{0}% of all leads", String(Math.round((count * 100) / total)))
    : __("no leads yet");
};

/** "5 last month", with the arrow StatTile draws from the sign. */
function change(key: keyof Previous) {
  const before = props.report.previous?.[key];
  if (before == null) return { deltaText: __("this month") };
  return {
    delta: props.report.summary[key] - before,
    deltaText: __("{0} last month", String(before)),
  };
}

const tiles = computed(() => {
  const r = props.report;
  const s = r.summary;
  const owner = props.owner;
  const leads = { name: "Leads", query: { view: "all", owner } };
  return [
    {
      label: __("Total leads"),
      value: s.total.toLocaleString(),
      sub: __("in the lead database"),
      icon: LucideUsers,
      to: leads,
    },
    {
      label: __("Active pipeline"),
      value: s.active.toLocaleString(),
      sub: ofAll(s.active),
      icon: LucideTrendingUp,
      to: metricLink(r, "open", owner),
    },
    {
      label: __("Interested"),
      value: s.interested.toLocaleString(),
      sub: ofAll(s.interested),
      icon: LucideHeart,
      to: stageLink("Positive / Interested", owner),
    },
    {
      label: __("Meetings completed"),
      value: s.meetings.toLocaleString(),
      icon: LucideCalendarCheck,
      to: metricLink(r, "meetings", owner),
      ...change("meetings"),
    },
    {
      label: __("Proposals sent"),
      value: s.proposals.toLocaleString(),
      sub: __("of {0} meetings", String(s.meetings)),
      icon: LucideFileText,
      to: metricLink(r, "quotations", owner),
      ...change("proposals"),
    },
    {
      label: __("Won"),
      value: s.won.toLocaleString(),
      sub: moneyText(s.won_value, r.currency),
      icon: LucideTrophy,
      iconTone: "success" as const,
      to: metricLink(r, "won", owner),
      ...change("won"),
    },
    {
      label: __("Closed / lost"),
      value: s.lost.toLocaleString(),
      sub: ofAll(s.lost),
      icon: LucideXCircle,
      iconTone: "danger" as const,
      to: metricLink(r, "lost", owner),
    },
  ];
});
</script>
