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
import { previousLine } from "@/components/drill";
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
  monthLabel,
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

/** A tile's panel: the figure, what it counts (the tile's hint) and last month's in
 * the same units, over the rows behind it. */
function opens(
  key: keyof Summary,
  tile: { value: string; hint: string },
  drill: Omit<Drill, "subtitle" | "metric">,
  asMoney = true
): Drill {
  return {
    ...drill,
    subtitle: monthLabel(props.report.month),
    metric: {
      value: tile.value,
      rule: tile.hint,
      previous: previousLine(
        props.report.summary[key],
        props.report.previous[key],
        asMoney ? money : String
      ),
    },
  };
}

const tiles = computed(() => {
  const r = props.report;
  const s = r.summary;
  const collectedPct = pct(s.collected, s.invoiced);
  const owing = receivableRows(r).filter((row) => Number(row.outstanding) > 0);
  const accounts = {
    columns: COLUMNS.accounts,
    rows: r.cash_flow.by_account,
    empty: __("The ERP site has no cash or bank account."),
  };

  const quotation = {
    label: __("Quotation value"),
    value: money(s.quotation_value),
    sub:
      s.quotations === 1
        ? __("1 quotation")
        : __("{0} quotations", String(s.quotations)),
    hint: __(
      "The total of the quotations submitted on the ERP site with a date in this month, to clients and to leads, whatever has happened to them since."
    ),
    icon: LucideFileText,
    ...change("quotation_value"),
  };
  const invoicesRaised = {
    label: __("Invoices raised"),
    value: String(s.invoices),
    sub: __("this month"),
    hint: __(
      "How many sales invoices were submitted on the ERP site with a posting date in this month. Credit notes aren't counted."
    ),
    icon: LucideReceiptText,
    ...change("invoices", false),
  };
  const invoiced = {
    label: __("Amount invoiced"),
    value: money(s.invoiced),
    sub: __("billed this month"),
    hint: __(
      "The total of this month's sales invoices, tax included, in the company's currency. Credit notes aren't taken off."
    ),
    icon: LucideReceipt,
    ...change("invoiced"),
  };
  const advances = {
    label: __("Advances received"),
    value: money(s.advances),
    sub: __("paid before an invoice"),
    hint: __(
      "The part of this month's client payments that isn't set against any invoice yet."
    ),
    icon: LucideHandCoins,
    ...change("advances"),
  };
  const collected = {
    label: __("Amount collected"),
    value: money(s.collected),
    sub:
      collectedPct == null
        ? __("no invoices this month to compare with")
        : __("{0}% of the month's invoicing", String(collectedPct)),
    hint: __(
      "Client payments received this month (payment entries dated in the month), whichever invoice they pay. The bar compares them with this month's invoicing."
    ),
    icon: LucideCircleCheck,
    iconTone: "success",
    meter: collectedPct,
    tone: "success",
    ...change("collected"),
  };
  const outstanding = {
    label: __("Outstanding"),
    value: money(s.outstanding),
    sub:
      owing.length === 1
        ? __("1 client owes")
        : __("{0} clients owe", String(owing.length)),
    hint: __(
      "What clients still owed at the end of the month on invoices raised by then, whatever month they were raised in. Payments made after the month don't change it."
    ),
    icon: LucideHourglass,
    iconTone: "info",
    ...change("outstanding"),
  };
  const expected = {
    label: __("Expected collections"),
    value: money(s.expected_collections),
    sub: __("due this month"),
    hint: __(
      "Invoices falling due this month that were still unpaid at its end. Invoices overdue from earlier months are under Outstanding."
    ),
    icon: LucideCalendarClock,
    iconTone: "info",
    ...change("expected_collections"),
  };
  const expenses = {
    label: __("Expenses"),
    value: money(s.expenses),
    sub: __("claims and purchase bills"),
    hint: __(
      "Approved expense claims plus purchase bills for services and other non-stock items, dated in this month, by category."
    ),
    icon: LucideWallet,
    ...change("expenses"),
  };
  const payroll = {
    label: __("Payroll"),
    value: money(s.payroll),
    sub: r.access.salaries
      ? __("by department and person")
      : __("by department; salaries are restricted"),
    hint: __(
      "Gross pay on the submitted salary slips whose pay period ends in this month. It stays 0 until this month's slips are made."
    ),
    icon: LucideUsers,
    ...change("payroll"),
  };
  const payables = {
    label: __("Payables"),
    value: money(s.payables),
    sub: __("unpaid supplier bills"),
    hint: __(
      "What was still owed to suppliers at the end of the month on purchase bills entered by then."
    ),
    icon: LucideBanknote,
    ...change("payables"),
  };
  const netCash = {
    label: __("Net cash flow"),
    value: money(s.net_cash_flow),
    sub: __(
      "{0} in, {1} out",
      money(r.cash_flow.inflow),
      money(r.cash_flow.outflow)
    ),
    hint: __(
      "Money paid into the cash and bank accounts this month less money paid out of them, from the ledger."
    ),
    icon: LucideTrendingUp,
    valueTone: s.net_cash_flow < 0 ? "danger" : "neutral",
    ...change("net_cash_flow"),
  };
  const cashAndBank = {
    label: __("Cash and bank"),
    value: money(s.closing_balance),
    sub: __("{0} at the start of the month", money(s.opening_balance)),
    hint: __(
      "The balance of all cash and bank accounts at the end of the month, from the ledger."
    ),
    icon: LucideLandmark,
    ...change("closing_balance"),
  };

  return [
    {
      tile: quotation,
      drill: opens("quotation_value", quotation, {
        title: __("Quotations"),
        columns: COLUMNS.quotations,
        rows: r.quotations,
        empty: __("No quotation this month."),
      }),
    },
    {
      tile: invoicesRaised,
      drill: opens(
        "invoices",
        invoicesRaised,
        {
          title: __("Invoices raised"),
          columns: COLUMNS.invoices,
          rows: r.invoices,
          empty: __("No invoice this month."),
        },
        false
      ),
    },
    {
      tile: invoiced,
      drill: opens("invoiced", invoiced, {
        title: __("Amount invoiced"),
        columns: COLUMNS.invoices,
        rows: r.invoices,
        empty: __("No invoice this month."),
      }),
    },
    { tile: advances },
    {
      tile: collected,
      drill: opens("collected", collected, {
        title: __("Collected by client"),
        columns: COLUMNS.receivables,
        rows: receivableRows(r),
        empty: __("No client paid this month."),
      }),
    },
    {
      tile: outstanding,
      drill: opens("outstanding", outstanding, {
        title: __("Outstanding by client"),
        columns: COLUMNS.receivables,
        rows: owing,
        empty: __("No client owes anything."),
      }),
    },
    {
      tile: expected,
      drill: opens("expected_collections", expected, {
        title: __("Expected collections"),
        columns: COLUMNS.forecast,
        rows: r.forecast,
        empty: __("No collections are expected this month."),
      }),
    },
    {
      tile: expenses,
      drill: opens("expenses", expenses, {
        title: __("Expenses by category"),
        columns: COLUMNS.expenses,
        rows: r.expenses.by_category,
        empty: __("No expense this month."),
      }),
    },
    {
      tile: payroll,
      drill: opens("payroll", payroll, {
        title: __("Payroll by department"),
        columns: COLUMNS.payroll,
        rows: r.payroll.by_department,
        empty: __("No payroll this month."),
      }),
    },
    {
      tile: payables,
      drill: opens("payables", payables, {
        title: __("Payables"),
        columns: COLUMNS.payables,
        rows: r.payables,
        empty: __("No supplier bill is waiting to be paid."),
      }),
    },
    {
      tile: netCash,
      drill: opens("net_cash_flow", netCash, {
        title: __("Cash and bank accounts"),
        ...accounts,
      }),
    },
    {
      tile: cashAndBank,
      drill: opens("closing_balance", cashAndBank, {
        title: __("Cash and bank accounts"),
        ...accounts,
      }),
    },
  ];
});
</script>
