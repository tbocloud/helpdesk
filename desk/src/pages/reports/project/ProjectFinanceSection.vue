<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <div class="flex flex-col gap-1">
      <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
        {{ __("3. Payment & collection overview") }}
      </h2>
      <p class="text-p-sm text-ink-gray-6">
        {{
          __(
            "From the ERP site: the project's quotation, and the invoices made from its proposal. Pending is what is still to collect against the quotation: invoiced and unpaid, and not invoiced yet."
          )
        }}
      </p>
    </div>

    <p
      v-if="!report.erp.available"
      class="flex items-start gap-2 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-p-sm text-ink-gray-7"
      role="status"
    >
      <LucideInfo
        class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
        aria-hidden="true"
      />
      {{
        __(
          "Payments come from the ERP site, which didn't answer: {0}",
          report.erp.reason ?? ""
        )
      }}
    </p>

    <template v-else>
      <dl class="grid grid-cols-2 gap-3 lg:grid-cols-3 2xl:grid-cols-6">
        <div
          v-for="fact in totals"
          :key="fact.label"
          class="rounded-xl border border-outline-gray-2 bg-surface-base p-4"
        >
          <dt class="text-xs text-ink-gray-6">{{ fact.label }}</dt>
          <dd
            class="font-mono text-lg font-semibold tabular-nums"
            :class="fact.danger ? 'text-danger' : 'text-ink-gray-9'"
          >
            {{ fact.value }}
          </dd>
        </div>
      </dl>
      <div
        class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      >
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead
            class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <tr>
              <th scope="col" class="h-11 px-3 pl-4">{{ __("Project") }}</th>
              <th scope="col" class="px-3 text-right">
                {{ __("Quotation") }}
              </th>
              <th scope="col" class="px-3 text-right">
                {{ __("Received") }}
              </th>
              <th scope="col" class="px-3 text-right">{{ __("Pending") }}</th>
              <th scope="col" class="px-3">{{ __("Payment status") }}</th>
              <th scope="col" class="px-3 pr-4">{{ __("Next due") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="p in projects"
              :key="p.project"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <th scope="row" class="px-3 py-2.5 pl-4 font-normal">
                <button
                  type="button"
                  aria-haspopup="dialog"
                  class="rounded text-left font-medium text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="emit('drill', p.project)"
                >
                  {{ p.project_name }}
                </button>
              </th>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ money(p.amount) }}
              </td>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ money(p.received) }}
              </td>
              <td class="px-3 text-right font-mono tabular-nums">
                {{ money(p.pending_amount) }}
                <div
                  v-if="p.overdue_amount"
                  class="text-xs font-medium text-danger"
                >
                  {{ __("{0} overdue", money(p.overdue_amount)) }}
                </div>
              </td>
              <td class="px-3">
                <span
                  v-if="p.payment_status"
                  class="inline-flex rounded-full px-2 py-0.5 text-xs font-medium"
                  :class="TONE_CLASSES[PAYMENT[p.payment_status].tone]"
                  >{{ PAYMENT[p.payment_status].label }}</span
                >
                <span v-else class="text-xs text-ink-gray-5">{{
                  __("No quotation or invoice")
                }}</span>
              </td>
              <td
                class="px-3 pr-4 text-xs"
                :class="p.overdue_amount ? 'text-danger' : 'text-ink-gray-7'"
              >
                {{ dateText(p.next_due) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
    <p class="text-xs text-ink-gray-6">
      {{ __("Not available") }}: {{ report.erp.expenses }}
    </p>
  </section>
</template>

<script setup lang="ts">
import { TONE_CLASSES } from "@/components/tone";
import { __ } from "@/translation";
import { computed, useId } from "vue";
import LucideInfo from "~icons/lucide/info";
import {
  dateText,
  moneyText,
  PAYMENT,
  type ProjectReport,
  type ProjectRow,
} from "./projectReport";

const props = defineProps<{
  report: ProjectReport;
  projects: ProjectRow[];
}>();
const emit = defineEmits<{ drill: [project: string] }>();
const headingId = useId();

const money = (amount: number | null) =>
  moneyText(amount, props.report.currency);

const totals = computed(() => {
  // null when no project has the figure: the tile reads "—", not 0
  const sum = (key: keyof ProjectRow) => {
    const known = props.projects.filter((p) => p[key] != null);
    return known.length
      ? known.reduce((total, p) => total + Number(p[key]), 0)
      : null;
  };
  const overdue = sum("overdue_amount");
  const s = props.report.summary;
  return [
    { label: __("Fully paid projects"), value: String(s.fully_paid) },
    {
      label: __("Pending payment projects"),
      value: String(s.pending_payments),
    },
    { label: __("Quotation total"), value: money(sum("amount")) },
    { label: __("Total amount received"), value: money(sum("received")) },
    { label: __("Total pending amount"), value: money(sum("pending_amount")) },
    {
      label: __("Overdue"),
      value: money(overdue),
      danger: (overdue ?? 0) > 0,
    },
  ];
});
</script>
