<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Finance monthly report')"
      :subtitle="
        __(
          'Till date and the month: quotations, revenue, expense and profit by department, invoices, what is owed and cash, from the ERP site.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="__('Choose the pages and download them as a PDF')"
          :disabled="!data?.available"
          aria-haspopup="dialog"
          @click="choosing = true"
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
          v-else-if="data?.available"
          class="flex flex-col gap-5 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <FinanceSlide
            v-for="slide in slides"
            :key="slide.id"
            :slide="slide"
          />
        </div>
      </div>
    </div>

    <ChoosePagesDialog
      v-model:open="choosing"
      method="helpdesk.api.finance_director.export_pdf"
      :params="periodParams()"
      :sections="SECTIONS"
      :shown="shown"
      @show="showSections"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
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
import ChoosePagesDialog from "./ChoosePagesDialog.vue";
import FinanceSlide from "./finance/FinanceSlide.vue";
import {
  monthLabel,
  SECTIONS,
  type FinanceReport,
} from "./finance/financeReport";
import { useReportSections } from "./reportSections";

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
/** The period the page and the PDF share, so the download matches the screen. */
function periodParams(): Record<string, string> {
  return month.value === CUSTOM
    ? { from_date: customFrom.value, to_date: customTo.value }
    : { month: month.value };
}

const report = createResource({
  url: "helpdesk.api.finance_director.get_report",
  makeParams: periodParams,
  auto: true,
});
const data = computed(() => report.data as FinanceReport | undefined);

const {
  section,
  shown,
  shows,
  showSections,
  tabs: sectionOptions,
  sectionQuery,
} = useReportSections(SECTIONS);
/** The slides of the sections shown. */
const slides = computed(() =>
  data.value?.available
    ? data.value.slides.filter((slide) => shows(slide.section))
    : []
);
const choosing = ref(false);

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

watch([month, customFrom, customTo, sectionQuery], () => {
  router.replace({
    query: {
      month: month.value,
      ...(month.value === CUSTOM
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      ...sectionQuery.value,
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
</script>
