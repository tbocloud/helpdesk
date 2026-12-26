<template>
  <!-- the lead's money on the ERP site, all time (TBO Smart hub-leads-api.md §2.8.1, docs/leads.md Billing) -->
  <section
    class="rounded-xl border border-outline-gray-2 bg-surface-base"
    :aria-labelledby="titleId"
  >
    <div
      class="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b border-outline-gray-2 px-4 py-3"
    >
      <h2 :id="titleId" class="text-base font-semibold text-ink-gray-9">
        {{ __("Billing") }}
      </h2>
      <span class="text-sm text-ink-gray-6">{{
        __("From the ERP site, since the first quotation")
      }}</span>
    </div>

    <div class="flex flex-col gap-4 p-4">
      <dl class="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <div
          v-for="figure in figures"
          :key="figure.label"
          class="flex min-w-0 flex-col gap-0.5"
        >
          <dt class="text-xs text-ink-gray-6">{{ figure.label }}</dt>
          <dd
            class="truncate font-mono text-lg tabular-nums text-ink-gray-9"
            :title="money(figure.value, billing.currency)"
          >
            {{ money(figure.value, billing.currency, true) }}
          </dd>
          <dd
            class="flex min-w-0 items-center gap-1 text-xs"
            :class="figure.alert ? 'text-danger' : 'text-ink-gray-6'"
          >
            <LucideCircleAlert
              v-if="figure.alert"
              class="size-3.5 shrink-0"
              aria-hidden="true"
            />
            <span class="truncate">{{ figure.sub }}</span>
          </dd>
        </div>
      </dl>

      <!-- where the quoted (or ordered) value stands: received, owed, overdue, not invoiced -->
      <div v-if="parts.length" class="flex flex-col gap-2">
        <div
          class="flex h-2 overflow-hidden rounded-full bg-surface-gray-3"
          role="img"
          :aria-label="parts.map((p) => `${p.label} ${p.amount}`).join(', ')"
        >
          <span
            v-for="part in parts"
            :key="part.key"
            :class="part.fill"
            :style="{ width: `${part.width}%` }"
          />
        </div>
        <ul
          class="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-gray-7"
          role="list"
        >
          <li
            v-for="part in parts"
            :key="part.key"
            class="flex items-center gap-1.5"
          >
            <span
              class="size-2 shrink-0 rounded-full"
              :class="part.fill"
              aria-hidden="true"
            />
            {{ part.label }}
            <span class="font-mono tabular-nums text-ink-gray-9">{{
              part.amount
            }}</span>
          </li>
        </ul>
      </div>

      <p v-if="!billing.invoices.length" class="text-p-sm text-ink-gray-6">
        {{
          billing.ordered
            ? __("Nothing invoiced on the order yet.")
            : __(
                "No invoices yet. They show here once the quotation becomes a Sales Order and is invoiced."
              )
        }}
      </p>
      <ul
        v-else
        role="list"
        class="divide-y divide-outline-gray-2 overflow-hidden rounded-lg border border-outline-gray-2"
        :aria-label="__('Invoices')"
      >
        <li v-for="invoice in billing.invoices" :key="invoice.name">
          <!-- the whole row opens the invoice's details; the ERP desk link is in there -->
          <button
            type="button"
            class="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5 text-left transition-colors hover:bg-surface-gray-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-highlight"
            aria-haspopup="dialog"
            :aria-label="__('See invoice {0}', invoice.name)"
            @click="shown = invoice"
          >
            <div class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="truncate font-mono text-sm text-ink-gray-8">{{
                invoice.name
              }}</span>
              <span class="text-xs tabular-nums text-ink-gray-6">
                {{ dayjs(invoice.posting_date).format("D MMM YYYY") }}
                <template v-if="invoice.due_date">
                  ·
                  <span :class="invoice.overdue ? 'text-danger' : ''">{{
                    __("due {0}", dayjs(invoice.due_date).format("D MMM YYYY"))
                  }}</span>
                </template>
              </span>
            </div>
            <TaskyBadge
              :label="statusLook(invoice.status).label"
              :tone="statusLook(invoice.status).tone"
              :icon="statusLook(invoice.status).icon"
            />
            <div class="flex w-32 flex-col items-end gap-0.5 text-right">
              <span class="font-mono text-sm tabular-nums text-ink-gray-9">{{
                money(invoice.amount, billing.currency)
              }}</span>
              <span
                v-if="invoice.outstanding > 0"
                class="font-mono text-xs tabular-nums"
                :class="invoice.overdue ? 'text-danger' : 'text-ink-gray-6'"
                >{{
                  __("{0} owed", money(invoice.outstanding, billing.currency))
                }}</span
              >
            </div>
            <LucideChevronRight
              class="size-4 shrink-0 text-ink-gray-4"
              aria-hidden="true"
            />
          </button>
        </li>
      </ul>
    </div>
    <LeadInvoiceDialog
      :open="!!shown"
      :invoice="shown"
      :currency="billing.currency"
      @update:open="(value) => !value && (shown = null)"
    />
  </section>
</template>

<script setup lang="ts">
import { money, statusLook } from "@/components/invoicing/invoices";
import TaskyBadge from "@/components/TaskyBadge.vue";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { computed, ref, useId } from "vue";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideCircleAlert from "~icons/lucide/circle-alert";
import LeadInvoiceDialog from "./LeadInvoiceDialog.vue";
import type { LeadBilling, LeadInvoice } from "./leads";

const props = defineProps<{ billing: LeadBilling }>();

const titleId = useId();
/** the invoice whose details are open */
const shown = ref<LeadInvoice | null>(null);

const figures = computed(() => {
  const b = props.billing;
  const count = b.invoices.length;
  return [
    {
      label: __("Quoted"),
      value: b.quoted,
      sub: b.ordered
        ? __("Ordered {0}", money(b.ordered, b.currency, true))
        : __("No order yet"),
    },
    {
      label: __("Invoiced"),
      value: b.invoiced,
      sub: count
        ? count === 1
          ? __("1 invoice")
          : __("{0} invoices", String(count))
        : __("Not invoiced yet"),
    },
    {
      label: __("Received"),
      value: b.received,
      sub: __("Advances and invoice payments"),
    },
    {
      label: __("Outstanding"),
      value: b.outstanding,
      sub: b.overdue
        ? __("{0} overdue", money(b.overdue, b.currency, true))
        : __("Nothing overdue"),
      alert: b.overdue > 0,
    },
  ];
});

/** The bar's parts, against the ordered (else quoted) value; empty while there is nothing to show. */
const parts = computed(() => {
  const b = props.billing;
  const rows = [
    {
      key: "received",
      label: __("Received"),
      value: b.received,
      fill: "bg-success",
    },
    {
      key: "owed",
      label: __("Invoiced, not paid"),
      value: b.outstanding - b.overdue,
      fill: "bg-info",
    },
    {
      key: "overdue",
      label: __("Overdue"),
      value: b.overdue,
      fill: "bg-danger",
    },
    {
      key: "to_invoice",
      label: __("Still to invoice"),
      value: b.to_invoice,
      fill: "bg-surface-gray-5",
    },
  ].filter((row) => row.value > 0);
  const whole = Math.max(
    b.ordered || b.quoted,
    rows.reduce((sum, row) => sum + row.value, 0)
  );
  if (!whole) return [];
  return rows.map((row) => ({
    ...row,
    width: (row.value / whole) * 100,
    amount: money(row.value, b.currency, true),
  }));
});
</script>
