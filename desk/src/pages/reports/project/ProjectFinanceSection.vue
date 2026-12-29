<template>
  <ReportSection
    :title="__('Payments')"
    :note="
      __(
        'From the ERP site: the project\'s quotation, and the invoices made from its proposal. Received, overdue, due and not due yet add up to the quotation.'
      )
    "
  >
    <p
      v-if="notice"
      class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
      role="status"
    >
      <LucideInfo
        class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
        aria-hidden="true"
      />
      {{ notice }}
    </p>

    <template v-else>
      <div class="grid grid-cols-2 gap-3 sm:grid-cols-3 2xl:grid-cols-6">
        <StatTile
          v-for="{ drill, ...tile } in amounts"
          :key="drill"
          v-bind="tile"
          action
          @click="emit('drill', drill)"
        />
      </div>
      <ReportBars
        :title="__('Projects by payment status')"
        :rows="statuses"
        :note="
          __(
            '{0} of {1} projects have an amount or an invoice.',
            String(pay.linked),
            String(report.summary.total)
          )
        "
      />
      <ReportTable
        :caption="__('Payments by project')"
        :columns="columns"
        :rows="rows"
        :row-key="(p) => p.project"
        :total="total"
        min-width="1150px"
        opens
        @open="(p) => emit('project', p.project)"
      />
      <template v-if="pay.terms.length">
        <h3 class="text-sm font-semibold text-ink-gray-8">
          {{ __("Payments by term") }}
        </h3>
        <ReportTable
          :caption="__('Payments by term')"
          :columns="termColumns"
          :rows="pay.terms"
          :row-key="(t) => t.term"
          min-width="700px"
        />
      </template>
    </template>
    <p class="text-xs text-ink-gray-6">
      {{ __("Not available") }}: {{ report.erp.expenses }}
    </p>
  </ReportSection>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { computed } from "vue";
import LucideInfo from "~icons/lucide/info";
import {
  dateText,
  dueNow,
  moneyText,
  PAYMENT,
  wholeMoney,
  type FinanceDrill,
  type PaymentStatus,
  type PaymentTerm,
  type ProjectReport,
  type ProjectRow,
} from "./projectReport";
import ReportBars, { COLORS } from "./ReportBars.vue";
import ReportSection from "./ReportSection.vue";
import ReportTable, { type ReportColumn } from "./ReportTable.vue";

const props = defineProps<{ report: ProjectReport }>();
const emit = defineEmits<{
  drill: [what: FinanceDrill];
  project: [project: string];
}>();

const pay = computed(() => props.report.payments);
const money = (amount: number | null) =>
  moneyText(amount, props.report.currency);

const whole = (amount: number) => wholeMoney(amount, props.report.currency);

const notice = computed(() => {
  if (!props.report.erp.available)
    return __(
      "Payments come from the ERP site, which didn't answer: {0}",
      props.report.erp.reason ?? ""
    );
  return pay.value.linked
    ? ""
    : __(
        "No payment data: no project here has a quotation or an invoice linked on the ERP site."
      );
});

interface Tile {
  drill: FinanceDrill;
  label: string;
  value: string;
  sub?: string;
  valueTone?: Tone;
}
const amounts = computed<Tile[]>(() => {
  const p = pay.value;
  const share = (n: number) =>
    p.amount
      ? __("{0}% of the quotations", String(Math.round((n / p.amount) * 100)))
      : "";
  return [
    {
      drill: "pay_quoted",
      label: __("Quotation total"),
      value: whole(p.amount),
    },
    {
      drill: "pay_received",
      label: __("Received"),
      value: whole(p.received),
      sub: share(p.received),
      valueTone: p.received ? "success" : "neutral",
    },
    {
      drill: "pay_overdue",
      label: __("Overdue"),
      value: whole(p.overdue),
      sub: __("invoiced, past the due date"),
      valueTone: p.overdue ? "danger" : "neutral",
    },
    {
      drill: "pay_due",
      label: __("Due"),
      value: whole(p.due),
      sub: __("invoiced, not late"),
      valueTone: p.due ? "warning" : "neutral",
    },
    {
      drill: "pay_not_due",
      label: __("Not due yet"),
      value: whole(p.not_due),
      sub: __("still to invoice"),
    },
    {
      drill: "pay_balance",
      label: __("Balance to collect"),
      value: whole(p.pending),
      sub: share(p.pending),
    },
  ];
});

const statuses = computed(() => {
  const p = pay.value;
  const bar = (key: PaymentStatus, value: number, color: string) => ({
    key,
    name: PAYMENT[key].label,
    parts: [{ value, color }],
    text: String(value),
  });
  return [
    bar("paid", p.fully, COLORS.green),
    bar("partly_paid", p.partly, COLORS.amber),
    bar("advance", p.advance_only, COLORS.blue),
    bar("pending", p.nothing, COLORS.red),
  ];
});

// the projects with money first, the most still to collect at the top
const rows = computed(() =>
  props.report.projects
    .filter((p) => p.payment_status)
    .sort((a, b) => (b.pending_amount ?? 0) - (a.pending_amount ?? 0))
);

const amount = (
  key:
    | "amount"
    | "received"
    | "overdue_amount"
    | "to_invoice"
    | "pending_amount",
  label: string
): ReportColumn<ProjectRow> => ({
  key,
  label,
  right: true,
  value: (p) => p[key],
  text: (p) => money(p[key]),
  tone: (p) => (key === "overdue_amount" && p[key] ? "danger" : undefined),
});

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
  amount("amount", __("Quotation")),
  amount("received", __("Received")),
  amount("overdue_amount", __("Overdue")),
  {
    key: "due",
    label: __("Due"),
    right: true,
    value: dueNow,
    text: (p) => money(dueNow(p)),
  },
  amount("to_invoice", __("Not due yet")),
  amount("pending_amount", __("Balance")),
  {
    key: "status",
    label: __("Payment status"),
    value: (p) => PAYMENT[p.payment_status!].label,
    text: (p) => PAYMENT[p.payment_status!].label,
    badge: (p) => PAYMENT[p.payment_status!].tone,
  },
  {
    key: "next_due",
    label: __("Next due"),
    nowrap: true,
    value: (p) => p.next_due,
    text: (p) => dateText(p.next_due),
    tone: (p) => (p.overdue_amount ? "danger" : undefined),
  },
];
const total = computed(() => ({
  name: __("Total"),
  amount: money(pay.value.amount),
  received: money(pay.value.received),
  overdue_amount: money(pay.value.overdue),
  due: money(pay.value.due),
  to_invoice: money(pay.value.not_due),
  pending_amount: money(pay.value.pending),
}));

const part = (
  key: "amount" | "received" | "overdue" | "due" | "not_due",
  label: string
): ReportColumn<PaymentTerm> => ({
  key,
  label,
  right: true,
  value: (t) => t[key],
  text: (t) => money(t[key]),
  tone: (t) => (key === "overdue" && t.overdue ? "danger" : undefined),
});
const termColumns: ReportColumn<PaymentTerm>[] = [
  {
    key: "term",
    label: __("Term"),
    value: (t) => t.term,
    text: (t) => t.term,
  },
  part("amount", __("Amount")),
  part("received", __("Received")),
  part("overdue", __("Overdue")),
  part("due", __("Due")),
  part("not_due", __("Not due yet")),
];
</script>
