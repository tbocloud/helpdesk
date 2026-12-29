<template>
  <ReportSection
    :title="__('AMC')"
    :note="
      __(
        'Projects under an annual maintenance contract, as of today, by the contract that ends last. A contract in its last 90 days is still active.'
      )
    "
  >
    <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
      <StatTile
        v-for="tile in tiles"
        :key="tile.drill"
        :label="tile.label"
        :value="tile.value"
        :sub="tile.sub"
        :value-tone="tile.value ? tile.tone : 'neutral'"
        action
        @click="emit('drill', tile.drill)"
      />
    </div>
    <ReportBars
      v-if="rows.length"
      :title="__('Contracts by time left')"
      :rows="bars"
    />
    <ReportTable
      :caption="__('AMC contracts')"
      :columns="columns"
      :rows="rows"
      :row-key="(p) => p.project"
      :empty="__('No project is under AMC.')"
      min-width="1100px"
      opens
      @open="(p) => emit('project', p.project)"
    />
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed } from "vue";
import {
  AMC_GROUP,
  dateText,
  moneyText,
  moneyTotals,
  type AmcDrill,
  type AmcGroup,
  type ProjectReport,
  type ProjectRow,
} from "./projectReport";
import ReportBars, { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [what: AmcDrill];
  project: [name: string];
}>();

const COLOR: Record<AmcGroup, string> = {
  active: COLORS.green,
  in_90: COLORS.amber,
  in_60: COLORS.amber,
  in_30: COLORS.red,
  expired: COLORS.red,
  none: COLORS.gray,
};
const ORDER: Record<AmcGroup, number> = {
  expired: 0,
  in_30: 1,
  in_60: 1,
  in_90: 1,
  active: 1,
  none: 2,
};
const NEXT: Record<AmcGroup, string> = {
  active: __("None"),
  in_90: __("Send renewal quote"),
  in_60: __("Send renewal quote"),
  in_30: __("Send renewal quote"),
  expired: __("Renew or close"),
  none: __("Create contract"),
};

// the most urgent first
const rows = computed(() =>
  props.report.projects
    .filter((p) => p.amc_group)
    .sort(
      (a, b) =>
        ORDER[a.amc_group!] - ORDER[b.amc_group!] ||
        (a.amc?.days_left ?? 0) - (b.amc?.days_left ?? 0)
    )
);

const tiles = computed(() => {
  const groups = Object.fromEntries(props.report.amc.map((g) => [g.key, g]));
  const soon = [groups.in_30, groups.in_60, groups.in_90];
  const renew = moneyTotals(soon.flatMap((g) => g.value));
  const lost = moneyTotals(groups.expired.value);
  const list: {
    drill: AmcDrill;
    label: string;
    value: number;
    sub: string;
    tone: Tone;
  }[] = [
    {
      drill: "under_amc",
      label: __("Under AMC"),
      value: rows.value.length,
      sub: __("projects"),
      tone: "info",
    },
    {
      drill: "active_amc",
      label: __("Active contracts"),
      value: props.report.summary.active_amc,
      sub: __("running today"),
      tone: "success",
    },
    {
      drill: "expiring",
      label: __("Expiring in 90 days"),
      value: soon.reduce((sum, g) => sum + g.count, 0),
      sub: renew ? __("{0} to renew", renew) : __("part of active"),
      tone: "warning",
    },
    {
      drill: "amc_expired",
      label: __("Expired"),
      value: groups.expired.count,
      sub: lost ? __("{0} not renewed", lost) : __("not renewed"),
      tone: "danger",
    },
    {
      drill: "no_contract",
      label: __("No contract"),
      value: groups.none.count,
      sub: __("contract to be made"),
      tone: "neutral",
    },
  ];
  return list;
});

const bars = computed(() =>
  props.report.amc.map((g) => ({
    key: g.key,
    name: AMC_GROUP[g.key].label,
    parts: [{ value: g.count, color: COLOR[g.key] }],
    text: [String(g.count), moneyTotals(g.value)].filter(Boolean).join(" · "),
  }))
);

const columns: ReportColumn<ProjectRow>[] = [
  {
    key: "name",
    label: __("Project"),
    value: (p) => p.project_name,
    text: (p) => p.project_name,
  },
  {
    key: "client",
    label: __("Client"),
    value: (p) => p.customer,
    text: (p) => p.customer || "—",
  },
  {
    key: "contract",
    label: __("AMC contract"),
    value: (p) => p.amc?.contract_name,
    text: (p) => p.amc?.contract_name ?? "—",
  },
  {
    key: "start",
    label: __("Start"),
    nowrap: true,
    value: (p) => p.amc?.start,
    text: (p) => dateText(p.amc?.start),
  },
  {
    key: "end",
    label: __("Expiry"),
    nowrap: true,
    value: (p) => p.amc?.end,
    text: (p) => dateText(p.amc?.end),
  },
  {
    key: "days_left",
    label: __("Days left"),
    right: true,
    value: (p) => p.amc?.days_left,
    text: (p) => {
      const days = p.amc?.days_left;
      if (days == null) return "—";
      return days < 0 ? __("{0} days ago", String(-days)) : String(days);
    },
    tone: (p) => {
      const tone = AMC_GROUP[p.amc_group!].tone;
      return tone === "neutral" ? undefined : tone;
    },
  },
  {
    key: "value",
    label: __("AMC value"),
    right: true,
    value: (p) => p.amc?.value,
    text: (p) => moneyText(p.amc?.value, p.amc?.currency ?? null),
  },
  {
    key: "status",
    label: __("Status"),
    value: (p) => ORDER[p.amc_group!],
    text: (p) => AMC_GROUP[p.amc_group!].label,
    badge: (p) => AMC_GROUP[p.amc_group!].tone,
  },
  {
    key: "next",
    label: __("Next action"),
    value: (p) => NEXT[p.amc_group!],
    text: (p) => NEXT[p.amc_group!],
  },
];
</script>
