<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("1. Monthly financial summary") }}
    </h2>
    <div
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
    >
      <FinanceTile
        v-for="item in tiles"
        :key="item.tile.label"
        :tile="item.tile"
        :drill="item.drill"
        @drill="emit('drill', $event)"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideBanknote from "~icons/lucide/banknote";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideHandCoins from "~icons/lucide/hand-coins";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideLandmark from "~icons/lucide/landmark";
import LucideReceipt from "~icons/lucide/receipt";
import LucideReceiptText from "~icons/lucide/receipt-text";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideUsers from "~icons/lucide/users";
import LucideWallet from "~icons/lucide/wallet";
import FinanceTile from "./FinanceTile.vue";
import {
  COLUMNS,
  moneyText,
  pct,
  receivableRows,
  type Drill,
  type FinanceReport,
  type Summary,
} from "./financeReport";

const props = defineProps<{ report: FinanceReport }>();
const emit = defineEmits<{ drill: [drill: Drill] }>();
const headingId = useId();

const money = (amount: number | null | undefined) =>
  moneyText(amount, props.report.currency);

/** "₹1,000 last month", with the arrow StatTile draws from the sign. */
function change(key: keyof Summary, asMoney = true) {
  const before = props.report.previous[key];
  if (before == null) return { deltaText: __("No figures last month") };
  return {
    delta: props.report.summary[key] - before,
    deltaText: __("{0} last month", asMoney ? money(before) : String(before)),
  };
}

const tiles = computed(() => {
  const r = props.report;
  const s = r.summary;
  const collectedPct = pct(s.collected, s.invoiced);
  const owing = receivableRows(r).filter((row) => Number(row.outstanding) > 0);
  const accounts: Drill = {
    title: __("Cash and bank accounts"),
    columns: COLUMNS.accounts,
    rows: r.cash_flow.by_account,
    empty: __("The ERP site has no cash or bank account."),
  };
  return [
    {
      tile: {
        label: __("Quotation value"),
        value: money(s.quotation_value),
        sub: __("{0} quotations", String(s.quotations)),
        icon: LucideFileText,
        ...change("quotation_value"),
      },
      drill: {
        title: __("Quotations"),
        columns: COLUMNS.quotations,
        rows: r.quotations,
        empty: __("No quotation this month."),
      },
    },
    {
      tile: {
        label: __("Invoices raised"),
        value: String(s.invoices),
        sub: __("this month"),
        icon: LucideReceiptText,
        ...change("invoices", false),
      },
      drill: {
        title: __("Invoices raised"),
        columns: COLUMNS.invoices,
        rows: r.invoices,
        empty: __("No invoice this month."),
      },
    },
    {
      tile: {
        label: __("Amount invoiced"),
        value: money(s.invoiced),
        sub: __("billed this month"),
        icon: LucideReceipt,
        ...change("invoiced"),
      },
      drill: {
        title: __("Amount invoiced"),
        columns: COLUMNS.invoices,
        rows: r.invoices,
        empty: __("No invoice this month."),
      },
    },
    {
      tile: {
        label: __("Advances received"),
        value: money(s.advances),
        sub: __("paid before an invoice"),
        icon: LucideHandCoins,
        ...change("advances"),
      },
    },
    {
      tile: {
        label: __("Amount collected"),
        value: money(s.collected),
        sub:
          collectedPct == null
            ? __("nothing invoiced this month")
            : __("{0}% of the month's invoicing", String(collectedPct)),
        icon: LucideCircleCheck,
        iconTone: "success",
        meter: collectedPct,
        tone: "success",
        ...change("collected"),
      },
      drill: {
        title: __("Collected by client"),
        columns: COLUMNS.receivables,
        rows: receivableRows(r),
        empty: __("No client paid this month."),
      },
    },
    {
      tile: {
        label: __("Outstanding"),
        value: money(s.outstanding),
        sub: __("{0} clients owe", String(owing.length)),
        icon: LucideHourglass,
        iconTone: "info",
        ...change("outstanding"),
      },
      drill: {
        title: __("Outstanding by client"),
        columns: COLUMNS.receivables,
        rows: owing,
        empty: __("No client owes anything."),
      },
    },
    {
      tile: {
        label: __("Expected collections"),
        value: money(s.expected_collections),
        sub: __("due this month"),
        icon: LucideCalendarClock,
        iconTone: "info",
        ...change("expected_collections"),
      },
      drill: {
        title: __("Expected collections"),
        columns: COLUMNS.forecast,
        rows: r.forecast,
        empty: __("No collections are expected this month."),
      },
    },
    {
      tile: {
        label: __("Expenses"),
        value: money(s.expenses),
        sub: __("claims and purchase bills"),
        icon: LucideWallet,
        ...change("expenses"),
      },
      drill: {
        title: __("Expenses by category"),
        columns: COLUMNS.expenses,
        rows: r.expenses.by_category,
        empty: __("No expense this month."),
      },
    },
    {
      tile: {
        label: __("Payroll"),
        value: money(s.payroll),
        sub: r.access.salaries
          ? __("by department and person")
          : __("by department; salaries are restricted"),
        icon: LucideUsers,
        ...change("payroll"),
      },
      drill: {
        title: __("Payroll by department"),
        columns: COLUMNS.payroll,
        rows: r.payroll.by_department,
        empty: __("No payroll this month."),
      },
    },
    {
      tile: {
        label: __("Payables"),
        value: money(s.payables),
        sub: __("unpaid supplier bills"),
        icon: LucideBanknote,
        ...change("payables"),
      },
      drill: {
        title: __("Payables"),
        columns: COLUMNS.payables,
        rows: r.payables,
        empty: __("No supplier bill is waiting to be paid."),
      },
    },
    {
      tile: {
        label: __("Net cash flow"),
        value: money(s.net_cash_flow),
        sub: __(
          "{0} in, {1} out",
          money(r.cash_flow.inflow),
          money(r.cash_flow.outflow)
        ),
        icon: LucideTrendingUp,
        valueTone: s.net_cash_flow < 0 ? "danger" : "neutral",
        ...change("net_cash_flow"),
      },
      drill: accounts,
    },
    {
      tile: {
        label: __("Cash and bank"),
        value: money(s.closing_balance),
        sub: __("{0} at the start of the month", money(s.opening_balance)),
        icon: LucideLandmark,
        ...change("closing_balance"),
      },
      drill: accounts,
    },
  ];
});
</script>
