<template>
  <div class="flex flex-col gap-6">
    <section class="flex flex-col gap-3" :aria-labelledby="payrollId">
      <h2 :id="payrollId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("5. Payroll") }}
      </h2>
      <div
        class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <FinanceTable
          :columns="COLUMNS.payroll"
          :rows="report.payroll.by_department"
          :currency="report.currency"
          :caption="__('Payroll by department')"
          :empty="__('No payroll in this period.')"
        />
        <FinanceTable
          v-if="report.payroll.rows"
          :columns="COLUMNS.salaries"
          :rows="report.payroll.rows"
          :currency="report.currency"
          :caption="__('Salaries')"
          :empty="__('No salary slip in this period.')"
        />
        <p v-else class="flex items-center gap-1.5 text-sm text-ink-gray-6">
          <LucideLock class="size-4 shrink-0" aria-hidden="true" />
          {{
            __(
              "Salaries by person are restricted to HR Managers and System Managers on the ERP site."
            )
          }}
        </p>
        <p class="text-xs text-ink-gray-6">
          {{ __("Not available") }}: {{ report.unavailable.payroll_by_project }}
          {{ report.unavailable.statutory }}
        </p>
      </div>
    </section>

    <section class="flex flex-col gap-3" :aria-labelledby="expensesId">
      <h2 :id="expensesId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("6. Expenses") }}
      </h2>
      <div
        class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
      >
        <dl class="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
          <div v-for="fact in expenseFacts" :key="fact.label">
            <dt class="text-ink-gray-6">{{ fact.label }}</dt>
            <dd class="font-mono font-semibold tabular-nums text-ink-gray-9">
              {{ fact.value }}
            </dd>
          </div>
        </dl>
        <FinanceTable
          :columns="COLUMNS.expenses"
          :rows="report.expenses.by_category"
          :currency="report.currency"
          :caption="__('Expenses by category')"
          :empty="__('No expense in this period.')"
        />
        <p class="text-xs text-ink-gray-6">
          {{ __("Not available") }}: {{ report.unavailable.expense_rows }}
        </p>
      </div>
    </section>

    <section class="flex flex-col gap-3" :aria-labelledby="payablesId">
      <h2 :id="payablesId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("7. Payables and upcoming payments") }}
      </h2>
      <div class="rounded-xl border border-outline-gray-2 bg-surface-base p-4">
        <FinanceTable
          :columns="COLUMNS.payables"
          :rows="report.payables"
          :currency="report.currency"
          :caption="__('Payables')"
          :empty="__('No supplier bill is waiting to be paid.')"
        />
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideLock from "~icons/lucide/lock";
import FinanceTable from "./FinanceTable.vue";
import { COLUMNS, moneyText, type FinanceReport } from "./financeReport";

const props = defineProps<{ report: FinanceReport }>();
const payrollId = useId();
const expensesId = useId();
const payablesId = useId();

const expenseFacts = computed(() => {
  const e = props.report.expenses;
  const money = (amount: number) => moneyText(amount, props.report.currency);
  const budgeted = e.by_category.filter((c) => c.budget != null);
  const budget = budgeted.reduce((sum, c) => sum + (c.budget ?? 0), 0);
  const spent = budgeted.reduce((sum, c) => sum + c.amount, 0);
  return [
    // the ERP site counts the claims and bills; their amounts are in the categories
    {
      label: __("Expense claims"),
      value:
        e.claims === 1 ? __("1 claim") : __("{0} claims", String(e.claims)),
    },
    {
      label: __("Purchase bills"),
      value:
        e.purchase_invoices === 1
          ? __("1 bill")
          : __("{0} bills", String(e.purchase_invoices)),
    },
    {
      label: __("Budget vs spent"),
      value: budgeted.length
        ? __("{0} of {1}", money(spent), money(budget))
        : __("No budget set"),
    },
  ];
});
</script>
