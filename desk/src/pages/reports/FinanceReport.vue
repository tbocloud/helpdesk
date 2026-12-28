<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Finance monthly report')"
      :subtitle="
        __(
          'Quotations, invoices, collections, payroll, expenses, payables and cash for a month or a date range, from the ERP site.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="__('Download this report as a PDF')"
          :disabled="!data?.available"
          @click="downloadPdf"
        >
          <template #prefix
            ><LucideFileText class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-4 px-4 pb-8 pt-4 md:px-8">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-3">
          <div class="w-48">
            <FormControl
              v-model="month"
              type="select"
              size="md"
              :aria-label="__('Reporting period')"
              :options="monthOptions"
            />
          </div>
          <template v-if="month === CUSTOM">
            <div class="w-40">
              <FormControl
                v-model="customFrom"
                type="date"
                size="md"
                :aria-label="__('From')"
              />
            </div>
            <div class="w-40">
              <FormControl
                v-model="customTo"
                type="date"
                size="md"
                :aria-label="__('To')"
              />
            </div>
            <p v-if="!rangeReady" class="text-sm text-danger" role="alert">
              {{ __("Pick a start date and an end date on or after it.") }}
            </p>
          </template>
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="section"
              :aria-label="__('Sections')"
              :options="sectionOptions"
            />
          </div>
          <p v-if="data?.available" class="text-sm text-ink-gray-6">
            <template v-if="data.division"
              >{{ __("{0} company", data.division) }} ·
            </template>
            <template v-if="data.company">{{ data.company }} · </template>
            {{
              data.custom
                ? __("{0}, compared with {1}", data.label, data.previous_label)
                : __("Compared with {0}", data.previous_label)
            }}
          </p>
        </div>

        <div
          v-if="report.error"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ errorText(report.error, __("Couldn't load the report.")) }}
          <Button size="sm" :label="__('Retry')" @click="report.reload()" />
        </div>

        <div
          v-else-if="report.loading && !data"
          class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          aria-busy="true"
        >
          <div
            v-for="i in 8"
            :key="i"
            class="h-32 animate-pulse rounded-xl bg-surface-gray-5"
          />
          <div
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-5 lg:col-span-4"
          />
        </div>

        <!-- "All companies" (each keeps its own books), or an older TBO Smart on the ERP site -->
        <div
          v-else-if="data && !data.available"
          class="flex items-start gap-3 rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3.5 text-sm text-ink-gray-7"
          role="status"
        >
          <LucideInfo
            class="mt-0.5 size-4 shrink-0 text-ink-gray-6"
            aria-hidden="true"
          />
          <div class="flex flex-col gap-3">
            {{ data.message }}
            <div v-if="data.all_divisions" class="flex flex-wrap gap-2">
              <Button
                v-for="d in companies"
                :key="d.name"
                size="md"
                :label="d.division_name"
                :disabled="switching"
                @click="pickCompany(d.name)"
              />
            </div>
          </div>
        </div>

        <div
          v-else-if="data"
          class="flex flex-col gap-6 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <FinanceSummarySection
            v-if="shows('summary')"
            :report="data"
            @drill="openDrill"
          />
          <FinanceReceivablesSection
            v-if="shows('receivables')"
            :report="data"
            @drill="openDrill"
          />
          <FinanceBillingSection
            v-if="shows('billing')"
            :report="data"
            @drill="openDrill"
          />
          <FinanceCostsSection v-if="shows('costs')" :report="data" />
          <FinanceCashSection v-if="shows('cash')" :report="data" />
          <FinanceReviewSection
            v-if="shows('review')"
            :report="data"
            @drill="openReview"
          />
        </div>
      </div>
    </div>

    <SlideOver
      v-model:open="drillOpen"
      :title="drill?.title ?? ''"
      :subtitle="drill?.subtitle"
      :copy-text="
        drill && drillMetric
          ? metricSummary(drill.title, drill.subtitle, drillMetric)
          : undefined
      "
    >
      <div v-if="drill && data" class="flex flex-col gap-6">
        <DrillSummary v-if="drillMetric" :metric="drillMetric" />
        <section>
          <h3 class="mb-2 text-sm font-semibold text-ink-gray-8">
            {{ __("Details") }}
          </h3>
          <FinanceTable
            :columns="drill.columns"
            :rows="drill.rows"
            :currency="data.currency"
            :caption="drill.title"
            :empty="drill.empty"
          />
        </section>
      </div>
    </SlideOver>
  </div>
</template>

<script setup lang="ts">
import DrillSummary from "@/components/DrillSummary.vue";
import { metricSummary, tileMetric, type Metric } from "@/components/drill";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SlideOver from "@/components/SlideOver.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { switchDivision } from "@/pages/divisions/divisions";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import FinanceBillingSection from "./finance/FinanceBillingSection.vue";
import FinanceCashSection from "./finance/FinanceCashSection.vue";
import FinanceCostsSection from "./finance/FinanceCostsSection.vue";
import FinanceReceivablesSection from "./finance/FinanceReceivablesSection.vue";
import FinanceReviewSection from "./finance/FinanceReviewSection.vue";
import FinanceSummarySection from "./finance/FinanceSummarySection.vue";
import FinanceTable from "./finance/FinanceTable.vue";
import {
  COLUMNS,
  monthLabel,
  overdue,
  type Drill,
  type FinanceReport,
  type Receivable,
  type ReviewDrill,
} from "./finance/financeReport";
import type { ReviewRow } from "./ReviewCards.vue";

type Section =
  | "all"
  | "summary"
  | "receivables"
  | "billing"
  | "costs"
  | "cash"
  | "review";
const SECTIONS: Section[] = [
  "all",
  "summary",
  "receivables",
  "billing",
  "costs",
  "cash",
  "review",
];

const route = useRoute();
const router = useRouter();

// the month picker's value for a custom date range
const CUSTOM = "custom";
const isDate = (value: unknown) => /^\d{4}-\d{2}-\d{2}$/.test(String(value));

const month = ref(
  /^\d{4}-\d{2}$/.test(String(route.query.month)) ||
    route.query.month === CUSTOM
    ? String(route.query.month)
    : dayjs().format("YYYY-MM")
);
const customFrom = ref(
  isDate(route.query.from)
    ? String(route.query.from)
    : dayjs().startOf("month").format("YYYY-MM-DD")
);
const customTo = ref(
  isDate(route.query.to) ? String(route.query.to) : dayjs().format("YYYY-MM-DD")
);
/** Both ends of a custom range are dates, the end not before the start. */
const rangeReady = computed(
  () =>
    isDate(customFrom.value) &&
    isDate(customTo.value) &&
    customFrom.value <= customTo.value
);
const section = ref<Section>(
  SECTIONS.includes(route.query.section as Section)
    ? (route.query.section as Section)
    : "all"
);

/** The period the page and the PDF share, so the download matches the screen. */
function periodParams(): Record<string, string> {
  return month.value === CUSTOM
    ? { from_date: customFrom.value, to_date: customTo.value }
    : { month: month.value };
}

const report = createResource({
  url: "helpdesk.api.finance_report.get_report",
  makeParams: periodParams,
  auto: true,
});
const data = computed(() => report.data as FinanceReport | undefined);

const auth = useAuthStore();
const companies = computed(() => auth.divisions.filter((d) => d.can_switch));
const switching = ref(false);
/** Works in that company everywhere, as the sidebar's switcher does: the page reloads. */
async function pickCompany(name: string) {
  switching.value = true;
  try {
    await switchDivision(name);
  } catch (error) {
    switching.value = false;
    toast.error(errorText(error, __("Couldn't switch company")));
  }
}

watch([month, customFrom, customTo, section], () => {
  router.replace({
    query: {
      month: month.value,
      ...(month.value === CUSTOM
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      section: section.value,
    },
  });
});
watch([month, customFrom, customTo], () => {
  if (month.value !== CUSTOM || rangeReady.value) report.reload();
});

const monthOptions = computed(() => [
  ...(data.value?.months ?? (month.value === CUSTOM ? [] : [month.value])).map(
    (m) => ({ label: monthLabel(m), value: m })
  ),
  { label: __("Custom dates"), value: CUSTOM },
]);

const sectionOptions = computed(() => [
  { value: "all", label: __("All sections") },
  { value: "summary", label: __("Summary") },
  {
    value: "receivables",
    label: __("Receivables"),
    count: data.value?.available ? data.value.receivables.length : null,
  },
  { value: "billing", label: __("Quotes & invoices") },
  { value: "costs", label: __("Payroll & expenses") },
  { value: "cash", label: __("Cash flow") },
  { value: "review", label: __("Review") },
]);

const shows = (key: Exclude<Section, "all">) =>
  section.value === "all" || section.value === key;

const drill = ref<Drill | null>(null);
const drillOpen = ref(false);
const drillMetric = computed<Metric | null>(() => {
  const d = drill.value;
  if (!d) return null;
  // a review row and a tile bring their figure and last month's; a client or a list,
  // its own figures
  if (d.metric) return d.metric;
  if (d.tile)
    return {
      ...tileMetric(
        d.tile,
        data.value?.custom ? data.value.previous_label : undefined
      ),
      facts: d.facts,
    };
  return d.facts?.length
    ? {
        value: d.facts[0].value,
        tag: d.facts[0].label,
        facts: d.facts.slice(1),
      }
    : { value: String(d.rows.length), tag: __("in this period") };
});
function openDrill(next: Drill) {
  drill.value = next;
  drillOpen.value = true;
}

/** A review row: its figure in words, and the invoices, clients or accounts behind it. */
function openReview(row: ReviewRow<ReviewDrill>) {
  const d = data.value;
  if (!d || !row.drill) return;
  // the clients, with their overdue total for the table, largest `key` first
  const clients = (
    keep: (r: Receivable) => boolean,
    key: "collected" | "outstanding" | "overdue"
  ) =>
    d.receivables
      .filter(keep)
      .map((r) => ({ ...r, overdue: overdue(r) }))
      .sort((a, b) => b[key] - a[key]);
  const owing = (r: Receivable) => r.outstanding > 0;
  const views: Record<
    ReviewDrill,
    Pick<Drill, "columns" | "rows" | "empty"> & { rule: string }
  > = {
    invoices: {
      rule: __(
        "Sales invoices raised in this period, with what is still owed on each."
      ),
      columns: COLUMNS.invoices,
      rows: d.invoices,
      empty: __("No invoice was raised in this period."),
    },
    collected: {
      rule: __(
        "What clients paid in this period, set against what they were invoiced. Biggest payers first."
      ),
      columns: COLUMNS.receivables,
      rows: clients(() => true, "collected"),
      empty: __("No client paid anything in this period."),
    },
    outstanding: {
      rule: __("What each client still owes on open invoices. Largest first."),
      columns: COLUMNS.receivables,
      rows: clients(owing, "outstanding"),
      empty: __("No client owes anything."),
    },
    late: {
      rule: __(
        "Clients with an invoice more than 60 days past its due date. Most overdue first."
      ),
      columns: COLUMNS.receivables,
      rows: clients(
        (r) => owing(r) && overdue(r, ["61_90", "90_plus"]) > 0,
        "overdue"
      ),
      empty: __("No client is more than 60 days overdue."),
    },
    very_late: {
      rule: __(
        "Of everything clients owe, the share that is more than 90 days past due. These are the clients behind it."
      ),
      columns: COLUMNS.receivables,
      rows: clients((r) => owing(r) && overdue(r, ["90_plus"]) > 0, "overdue"),
      empty: __("Nothing is more than 90 days overdue."),
    },
    expected: {
      rule: __(
        "Client invoices falling due in this period that are not paid yet."
      ),
      columns: COLUMNS.forecast,
      rows: d.forecast,
      empty: __("No invoice falls due in this period."),
    },
    payroll: d.payroll.rows
      ? {
          rule: __("The period's salary slips, per person."),
          columns: COLUMNS.salaries,
          rows: d.payroll.rows,
          empty: __("No salary slip in this period."),
        }
      : {
          rule: __(
            "The period's salary slips by department. Salaries by person are restricted to HR Managers and System Managers on the ERP site."
          ),
          columns: COLUMNS.payroll,
          rows: d.payroll.by_department,
          empty: __("No payroll in this period."),
        },
    expenses: {
      rule: __(
        "Expense claims and purchase bills in this period by category, against the budget where one is set."
      ),
      columns: COLUMNS.expenses,
      rows: d.expenses.by_category,
      empty: __("No expense in this period."),
    },
    payables: {
      rule: __("Supplier bills still waiting to be paid."),
      columns: COLUMNS.payables,
      rows: d.payables,
      empty: __("No supplier bill is waiting to be paid."),
    },
    accounts: {
      rule: __(
        "The cash and bank accounts the balance is made of, at the start and end of the period."
      ),
      columns: COLUMNS.accounts,
      rows: d.cash_flow.by_account,
      empty: __("The ERP site has no cash or bank account."),
    },
  };
  const { rule, ...view } = views[row.drill];
  openDrill({
    title: row.label,
    subtitle: d.label,
    metric: {
      value: row.value,
      rule,
      previous: row.previous
        ? d.custom
          ? __("{0}: {1}", d.previous_label, row.previous)
          : __("Last month: {0}", row.previous)
        : undefined,
    },
    ...view,
  });
}

function downloadPdf() {
  const params = new URLSearchParams(periodParams());
  window.open(
    `/api/method/helpdesk.api.finance_report.export_pdf?${params}`,
    "_blank"
  );
}
</script>
