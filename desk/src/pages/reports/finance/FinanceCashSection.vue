<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("8. Cash flow and financial position") }}
    </h2>
    <div
      class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
    >
      <dl class="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
        <div v-for="fact in facts" :key="fact.label">
          <dt class="text-ink-gray-6">{{ fact.label }}</dt>
          <dd
            class="font-mono text-base font-semibold tabular-nums"
            :class="fact.danger ? 'text-danger' : 'text-ink-gray-9'"
          >
            {{ fact.value }}
          </dd>
        </div>
      </dl>
      <FinanceTable
        :columns="COLUMNS.accounts"
        :rows="report.cash_flow.by_account"
        :currency="report.currency"
        :caption="__('Cash and bank accounts')"
        :empty="__('The ERP site has no cash or bank account.')"
      />
      <p class="text-xs text-ink-gray-6">
        {{ __("Not available") }}: {{ report.unavailable.cash_breakdown }}
        {{ report.unavailable.other_income }}
      </p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import FinanceTable from "./FinanceTable.vue";
import { COLUMNS, moneyText, type FinanceReport } from "./financeReport";

const props = defineProps<{ report: FinanceReport }>();
const headingId = useId();

const facts = computed(() => {
  const c = props.report.cash_flow;
  const money = (amount: number) => moneyText(amount, props.report.currency);
  return [
    { label: __("Opening balance"), value: money(c.opening) },
    { label: __("Cash in"), value: money(c.inflow) },
    { label: __("Cash out"), value: money(c.outflow) },
    // a negative net shows its minus sign, so the colour never stands alone
    { label: __("Net cash flow"), value: money(c.net), danger: c.net < 0 },
    { label: __("Closing balance"), value: money(c.closing) },
  ];
});
</script>
