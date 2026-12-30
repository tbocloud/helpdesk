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
      <StatTile
        v-for="{ details, ...tile } in tiles"
        :key="tile.label"
        v-bind="tile"
        :action="!!details"
        @click="details && (opened = details())"
      />
    </div>
    <SalesCardPanel :details="opened" @close="opened = null" />
    <div
      v-if="!report.brief && !report.employee"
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
          <RouterLink
            :to="{
              name: 'SalesEmployeeReport',
              query: { month: report.month, employee: row.user },
            }"
            class="truncate rounded text-ink-gray-8 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            >{{ row.full_name }}</RouterLink
          >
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
import { computed, ref, useId } from "vue";
import { RouterLink } from "vue-router";
import LucideBanknote from "~icons/lucide/banknote";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideFileText from "~icons/lucide/file-text";
import LucideHandCoins from "~icons/lucide/hand-coins";
import LucideTrophy from "~icons/lucide/trophy";
import SalesCardPanel from "./SalesCardPanel.vue";
import {
  leadsQuery,
  moneyRow,
  moneyText,
  type CardDetails,
  type HeadReport,
  type SalesMoney,
} from "./salesReport";

const props = defineProps<{ report: HeadReport; error?: string }>();
const headingId = useId();
const opened = ref<CardDetails | null>(null);

const UPDATE_ERP = __(
  "The ERP site can't list these yet. Update TBO Smart there."
);

function invoicedDetails(cash: SalesMoney): CardDetails {
  return {
    title: __("Invoiced"),
    note: __("The invoices posted this month, newest first."),
    total: moneyText(cash.invoiced, props.report.currency),
    rows: (cash.invoices ?? []).map((row) =>
      moneyRow(
        row,
        row.invoice,
        [row.invoice],
        row.amount,
        row.date,
        props.report.currency
      )
    ),
    empty: cash.invoices ? __("Nothing was invoiced this month.") : UPDATE_ERP,
  };
}

function collectedDetails(cash: SalesMoney): CardDetails {
  return {
    title: __("Collected"),
    note: __("The payments received this month, newest first."),
    total: moneyText(cash.advances, props.report.currency),
    rows: (cash.receipts ?? []).map((row) =>
      moneyRow(
        row,
        `${row.receipt}-${row.document}`,
        [row.mode, __("for {0}", row.document)],
        row.amount,
        row.date,
        props.report.currency
      )
    ),
    empty: cash.receipts ? __("Nothing was received this month.") : UPDATE_ERP,
  };
}

/** The payments still to come in, or only those past their day. */
function owedDetails(cash: SalesMoney, overdue: boolean): CardDetails {
  const rows = overdue
    ? cash.splits.filter((row) => row.status === "Overdue")
    : cash.splits;
  return {
    title: overdue ? __("Overdue") : __("Still to collect"),
    note: overdue
      ? __("Payments past their due date, now. The oldest is first.")
      : __("Payments still to come in, now. The soonest due is first."),
    total: moneyText(
      overdue ? cash.overdue : cash.to_collect,
      props.report.currency
    ),
    rows: rows.map((row) => ({
      ...moneyRow(
        row,
        `${row.document}-${row.idx}`,
        [row.label || __("Full amount"), row.document],
        row.outstanding,
        row.due_date,
        props.report.currency
      ),
      overdue: row.status === "Overdue",
    })),
    empty: overdue ? __("Nothing is overdue.") : __("Nothing left to collect."),
  };
}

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
      details: cash.invoiced == null ? undefined : () => invoicedDetails(cash),
      icon: LucideTrophy,
      iconTone: "success" as const,
    },
    {
      label: __("Proposals value"),
      value: money(cash.proposals_value),
      sub: __("{0} proposals sent", String(cash.proposals_sent)),
      icon: LucideFileText,
      details: () => ({
        title: __("Proposals value"),
        note: __(
          "The leads sent a proposal this month, each with its latest quotation."
        ),
        total: money(cash.proposals_value),
        leads: leadsQuery(r, r.employee ?? undefined, { metric: "quotations" }),
        empty: __("No proposal was sent this month."),
      }),
    },
    {
      label: __("Collected"),
      value: money(cash.advances),
      sub: __("received this month"),
      details: () => collectedDetails(cash),
      icon: LucideHandCoins,
    },
    {
      label: __("Still to collect"),
      value: money(cash.to_collect),
      sub: __("on won deals, now"),
      details: () => owedDetails(cash, false),
      icon: LucideBanknote,
    },
    {
      label: __("Overdue"),
      value: money(cash.overdue),
      sub: __("past its due date"),
      details: () => owedDetails(cash, true),
      icon: LucideCalendarClock,
      iconTone: cash.overdue ? ("danger" as const) : ("neutral" as const),
      valueTone: cash.overdue ? ("danger" as const) : ("neutral" as const),
    },
  ];
});
</script>
