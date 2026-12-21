<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("4. Quotations and invoices") }}
    </h2>
    <div
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
    >
      <FinanceTile
        v-for="item in tiles"
        :key="item.tile.label"
        :tile="item.tile"
        :drill="item.drill"
        @drill="emit('drill', $event)"
      />
    </div>
    <p class="text-xs text-ink-gray-6">
      {{ __("Not available") }}: {{ report.unavailable.proforma }}
    </p>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LucideCircleX from "~icons/lucide/circle-x";
import LucideFilePen from "~icons/lucide/file-pen";
import LucideFileText from "~icons/lucide/file-text";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideReceiptText from "~icons/lucide/receipt-text";
import LucideUndo2 from "~icons/lucide/undo-2";
import LucideCircleDashed from "~icons/lucide/circle-dashed";
import FinanceTile from "./FinanceTile.vue";
import {
  COLUMNS,
  moneyText,
  pct,
  type CountAmount,
  type Drill,
  type FinanceReport,
  type Invoice,
  type Quotation,
} from "./financeReport";

const props = defineProps<{ report: FinanceReport }>();
const emit = defineEmits<{ drill: [drill: Drill] }>();
const headingId = useId();

function tile(
  label: string,
  counts: CountAmount,
  icon: unknown,
  drill: Drill,
  extra: Record<string, unknown> = {}
) {
  return {
    tile: {
      label,
      value: String(counts.count),
      sub: moneyText(counts.amount, props.report.currency),
      icon,
      ...extra,
    },
    drill,
  };
}

function quotations(title: string, group?: Quotation["group"]): Drill {
  return {
    title,
    columns: COLUMNS.quotations,
    rows: props.report.quotations.filter((q) => !group || q.group === group),
    empty: __("No quotation here in this period."),
  };
}

function invoices(title: string, group?: Invoice["group"]): Drill {
  return {
    title,
    columns: COLUMNS.invoices,
    rows: props.report.invoices.filter((i) => !group || i.group === group),
    empty: __("No invoice here in this period."),
  };
}

const tiles = computed(() => {
  const q = props.report.quotation_counts;
  const i = props.report.invoice_counts;
  const accepted = pct(q.accepted.count, q.all.count);
  return [
    tile(
      __("Quotations created"),
      q.all,
      LucideFileText,
      quotations(__("Quotations created"))
    ),
    tile(
      __("Quotations accepted"),
      q.accepted,
      LucideCircleCheck,
      quotations(__("Quotations accepted"), "accepted"),
      {
        iconTone: "success",
        meter: accepted,
        tone: "success",
        deltaText:
          accepted == null
            ? undefined
            : __("{0}% acceptance", String(accepted)),
      }
    ),
    tile(
      __("Quotations pending"),
      q.pending,
      LucideFilePen,
      quotations(__("Quotations pending"), "pending"),
      { iconTone: "info" }
    ),
    tile(
      __("Quotations lost or expired"),
      q.lost,
      LucideCircleX,
      quotations(__("Quotations lost or expired"), "lost")
    ),
    tile(
      __("Invoices raised"),
      i.all,
      LucideReceiptText,
      invoices(__("Invoices raised"))
    ),
    tile(
      __("Invoices paid"),
      i.paid,
      LucideCircleCheck,
      invoices(__("Invoices paid"), "paid"),
      { iconTone: "success" }
    ),
    tile(
      __("Invoices partly paid"),
      i.partly_paid,
      LucideCircleDashed,
      invoices(__("Invoices partly paid"), "partly_paid"),
      { iconTone: "info" }
    ),
    tile(
      __("Invoices unpaid or overdue"),
      i.unpaid,
      i.unpaid.count ? LucideCircleAlert : LucideHourglass,
      invoices(__("Invoices unpaid or overdue"), "unpaid"),
      { iconTone: i.unpaid.count ? "danger" : "neutral" }
    ),
    tile(
      __("Credit notes and cancelled"),
      i.credit,
      LucideUndo2,
      invoices(__("Credit notes and cancelled"), "credit")
    ),
  ];
});
</script>
