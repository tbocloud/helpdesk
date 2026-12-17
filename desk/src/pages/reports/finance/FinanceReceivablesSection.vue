<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("2. Receivables and collections by client") }}
    </h2>
    <div class="rounded-xl border border-outline-gray-2 bg-surface-base p-4">
      <FinanceTable
        :columns="columns"
        :rows="rows"
        :currency="report.currency"
        :caption="__('Receivables by client')"
        :empty="__('No client owes anything.')"
        clickable
        @select="openClient"
      />
      <p class="mt-3 text-xs text-ink-gray-6">
        {{ __("Not available") }}: {{ report.unavailable.follow_up }}
      </p>
    </div>

    <h2 :id="forecastId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("3. Expected collections this month") }}
    </h2>
    <div
      class="flex flex-col gap-3 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    >
      <p class="text-sm text-ink-gray-7">
        {{ __("Total expected") }}:
        <span class="font-mono font-semibold tabular-nums text-ink-gray-9">{{
          moneyText(report.summary.expected_collections, report.currency)
        }}</span>
      </p>
      <FinanceTable
        :columns="COLUMNS.forecast"
        :rows="report.forecast"
        :currency="report.currency"
        :caption="__('Expected collections')"
        :empty="__('No collections are expected this month.')"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import FinanceTable from "./FinanceTable.vue";
import {
  BUCKET_LABELS,
  BUCKETS,
  COLUMNS,
  monthLabel,
  moneyText,
  receivableRows,
  type Column,
  type Drill,
  type FinanceReport,
  type Receivable,
  type Row,
} from "./financeReport";

const props = defineProps<{ report: FinanceReport }>();
const emit = defineEmits<{ drill: [drill: Drill] }>();
const headingId = useId();
const forecastId = useId();

// the summary columns, then the ageing buckets, then the oldest due date
const columns = computed<Column[]>(() => [
  ...COLUMNS.receivables.slice(0, 4),
  ...BUCKETS.map((key) => ({
    key: `bucket_${key}`,
    label: BUCKET_LABELS[key],
    kind: "money" as const,
  })),
  COLUMNS.receivables[5],
]);

const rows = computed(() =>
  receivableRows(props.report).map((row) => ({
    ...row,
    ...Object.fromEntries(
      BUCKETS.map((key) => [
        `bucket_${key}`,
        (row as unknown as Receivable).buckets[key] ?? 0,
      ])
    ),
  }))
);

function openClient(row: Row) {
  const r = row as unknown as Receivable;
  const money = (amount: number) => moneyText(amount, props.report.currency);
  emit("drill", {
    title: r.customer_name || r.customer,
    subtitle: [
      r.customer_name && r.customer_name !== r.customer ? r.customer : null,
      __("Statement for {0}", monthLabel(props.report.month)),
    ]
      .filter(Boolean)
      .join(" · "),
    facts: [
      { label: __("Invoiced"), value: money(r.invoiced) },
      { label: __("Collected"), value: money(r.collected) },
      { label: __("Outstanding"), value: money(r.outstanding) },
      ...BUCKETS.map((key) => ({
        label: BUCKET_LABELS[key],
        value: money(r.buckets[key] ?? 0),
      })),
    ],
    columns: COLUMNS.invoices,
    rows: props.report.invoices.filter((i) => i.customer === r.customer),
    empty: __("No invoice to this client this month."),
  });
}
</script>
