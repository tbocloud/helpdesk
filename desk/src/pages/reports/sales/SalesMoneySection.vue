<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("Sales") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "What was invoiced this month, the proposals in money, and what is still to collect."
          )
        }}
      </p>
    </div>
    <p
      v-if="error"
      class="rounded-xl bg-warning-soft px-4 py-3 text-p-sm text-warning"
    >
      {{ error }}
    </p>
    <div
      v-if="tiles.length"
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5"
    >
      <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
    </div>
    <div
      class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      style="--accent: var(--cc-green)"
    >
      <h3 class="text-xs font-bold uppercase tracking-[0.06em] text-ink-gray-7">
        {{ __("Invoiced by salesperson") }}
      </h3>
      <p
        v-if="!sellers.length"
        class="py-6 text-center text-sm text-ink-gray-6"
      >
        {{ __("Nothing was invoiced this month.") }}
      </p>
      <ul v-else class="flex flex-col gap-2.5">
        <li
          v-for="(row, index) in sellers"
          :key="row.user"
          class="grid grid-cols-[minmax(8rem,12rem)_1fr_auto] items-center gap-3 text-sm"
        >
          <span class="truncate text-ink-gray-8">{{ row.full_name }}</span>
          <span
            class="block h-3 overflow-hidden rounded-full bg-surface-gray-2"
            aria-hidden="true"
          >
            <span
              class="block h-full rounded-full"
              :style="{
                width: `${Math.max((row.invoiced * 100) / top, 2)}%`,
                background: `var(--cc-${ACCENTS[index % ACCENTS.length]})`,
              }"
            />
          </span>
          <span class="font-mono font-semibold tabular-nums text-ink-gray-9">
            {{ moneyText(row.invoiced, report.currency) }}
            <span class="font-normal text-ink-gray-5"> · {{ row.won }} </span>
          </span>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { ACCENTS } from "@/pages/sales-dashboard/salesDashboard";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideBanknote from "~icons/lucide/banknote";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideFileText from "~icons/lucide/file-text";
import LucideHandCoins from "~icons/lucide/hand-coins";
import LucideTrophy from "~icons/lucide/trophy";
import { metricLink, moneyText, type HeadReport } from "./salesReport";

const props = defineProps<{ report: HeadReport; error?: string }>();
const headingId = useId();

const sellers = computed(() =>
  (props.report.revenue ?? []).filter((r) => r.invoiced > 0)
);
const top = computed(() =>
  Math.max(1, ...sellers.value.map((r) => r.invoiced))
);

const tiles = computed(() => {
  const r = props.report;
  const cash = r.money;
  if (!cash) return [];
  const money = (n: number) => moneyText(n, r.currency);
  return [
    {
      // the revenue: Sales Invoices posted this month, never the won value typed at
      // Closed - Won
      label: __("Invoiced"),
      value: cash.invoiced == null ? "—" : money(cash.invoiced),
      sub:
        cash.invoiced == null
          ? __("not counted by this ERP site")
          : __("{0} deals won", String(r.summary.won)),
      icon: LucideTrophy,
      iconTone: "success" as const,
    },
    {
      label: __("Proposals value"),
      value: money(cash.proposals_value),
      sub: __("{0} proposals sent", String(cash.proposals_sent)),
      icon: LucideFileText,
      to: metricLink(r, "quotations"),
    },
    {
      label: __("Collected"),
      value: money(cash.advances),
      sub: __("received this month"),
      icon: LucideHandCoins,
    },
    {
      label: __("Still to collect"),
      value: money(cash.to_collect),
      sub: __("on won deals, now"),
      icon: LucideBanknote,
    },
    {
      label: __("Overdue"),
      value: money(cash.overdue),
      sub: __("past its due date"),
      icon: LucideCalendarClock,
      iconTone: cash.overdue ? ("danger" as const) : ("neutral" as const),
      valueTone: cash.overdue ? ("danger" as const) : ("neutral" as const),
    },
  ];
});
</script>
