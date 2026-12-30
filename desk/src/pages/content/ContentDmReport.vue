<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Digital Marketing monthly report')"
      :subtitle="
        __(
          'The Digital department, each client and each person on the team, for a month or a date range, against the period before.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="
            client
              ? __(
                  'Choose the sections and download them, with {0}\'s Client report, as a PDF',
                  [client]
                )
              : __('Choose the sections and download them as a PDF')
          "
          :disabled="!data"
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
          <div class="w-56">
            <FormControl
              v-model="client"
              type="select"
              size="md"
              :aria-label="__('Client')"
              :options="clientOptions"
            />
          </div>
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="section"
              :aria-label="__('Sections')"
              :options="sectionOptions"
            />
          </div>
          <p v-if="data" class="text-sm text-ink-gray-6">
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

        <div
          v-else-if="data"
          class="flex flex-col gap-6 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <DmDepartmentSection
            v-if="shows('department')"
            :department="data.department"
            :unavailable="data.unavailable"
            :customer="client || undefined"
            @drill="openDrill"
          />
          <DmClientsSection
            v-if="shows('clients')"
            :clients="shownClients"
            :unavailable="data.unavailable"
            :insights-enabled="data.insights_enabled"
            :customer="client || undefined"
            @drill="openDrill"
          />
          <DmClientReport
            v-if="shows('clients') && client && data"
            :from="data.first"
            :to="data.last"
            :customer="client"
          />
          <DmTeamSection
            v-if="shows('team')"
            :team="data.team"
            @drill="openDrill"
          />
        </div>
      </div>
    </div>

    <ChooseSectionsDialog
      v-model:open="choosing"
      kind="pdf"
      :sections="SECTIONS"
      :shown="shown"
      @show="showSections"
      @download="downloadPdf"
    />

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
      <div v-if="drill" class="flex flex-col gap-6">
        <DrillSummary v-if="drillMetric" :metric="drillMetric" />
        <section>
          <h3 class="mb-1 text-sm font-semibold text-ink-gray-8">
            {{ __("Details") }}
          </h3>
          <DrillList :rows="drill.rows" :partial="drill.partial" />
        </section>
      </div>
    </SlideOver>
  </div>
</template>

<script setup lang="ts">
import DrillList from "@/components/DrillList.vue";
import DrillSummary from "@/components/DrillSummary.vue";
import { metricSummary, tileMetric, type Metric } from "@/components/drill";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SlideOver from "@/components/SlideOver.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import ChooseSectionsDialog from "@/pages/reports/ChooseSectionsDialog.vue";
import {
  sectionParams,
  useReportSections,
} from "@/pages/reports/reportSections";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFileText from "~icons/lucide/file-text";
import DmClientReport from "./components/dm-report/DmClientReport.vue";
import DmClientsSection from "./components/dm-report/DmClientsSection.vue";
import DmDepartmentSection from "./components/dm-report/DmDepartmentSection.vue";
import DmTeamSection from "./components/dm-report/DmTeamSection.vue";
import {
  buildDrill,
  customPeriod,
  monthLabel,
  SECTIONS,
  type DmReport,
  type Drill,
  type DrillSpec,
  type SectionKey,
} from "./dmReport";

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
// one client, or "" for all of them (Section 2 only, with the client's Meta insights;
// Sections 1 and 3 stay department-wide)
const client = ref(String(route.query.client ?? ""));

const report = createResource({
  url: "helpdesk.api.dm_report.get_report",
  makeParams: periodParams,
  auto: true,
});
const data = computed(() => report.data as DmReport | undefined);
const {
  section,
  shown,
  shows,
  showSections,
  tabs: sectionOptions,
  sectionQuery,
} = useReportSections(SECTIONS, {
  counts: () => ({
    clients: data.value ? shownClients.value.length : null,
    team: data.value?.team.length,
  }),
});
const choosing = ref(false);
watch(data, (d) => (customPeriod.value = Boolean(d?.custom)));

watch([month, customFrom, customTo, sectionQuery, client], () => {
  router.replace({
    query: {
      month: month.value,
      ...(month.value === CUSTOM
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      ...sectionQuery.value,
      ...(client.value ? { client: client.value } : {}),
    },
  });
});

const clientOptions = computed(() => [
  { label: __("All clients"), value: "" },
  ...(data.value?.clients ?? []).map((c) => ({
    label: c.customer,
    value: c.customer,
  })),
  // a client from the address that this month doesn't have
  ...(client.value &&
  data.value &&
  !data.value.clients.some((c) => c.customer === client.value)
    ? [{ label: client.value, value: client.value }]
    : []),
]);
const shownClients = computed(() =>
  (data.value?.clients ?? []).filter(
    (c) => !client.value || c.customer === client.value
  )
);

const drillOpen = ref(false);
const drill = shallowRef<Drill | null>(null);
const drillMetric = shallowRef<Metric | null>(null);
function openDrill(spec: DrillSpec) {
  if (!data.value) return;
  const built = buildDrill(spec, data.value);
  drill.value = built;
  // a table cell or a tile brings its figure (a tile also last month's); a name or a
  // list, how many it holds
  drillMetric.value =
    spec.metric ??
    (spec.tile
      ? tileMetric(
          spec.tile,
          data.value.custom ? data.value.previous_label : undefined
        )
      : { value: String(built.rows.length), tag: __("in this period") });
  drillOpen.value = true;
}
watch([month, customFrom, customTo], () => {
  if (month.value !== CUSTOM || rangeReady.value) report.reload();
});

const monthOptions = computed(() => [
  ...(data.value?.months ?? (month.value === CUSTOM ? [] : [month.value])).map(
    (m) => ({ label: monthLabel(m), value: m })
  ),
  { label: __("Custom dates"), value: CUSTOM },
]);

function downloadPdf(keys: SectionKey[]) {
  const params = new URLSearchParams({
    ...periodParams(),
    ...sectionParams(keys, SECTIONS),
  });
  if (client.value) params.set("customer", client.value);
  window.open(
    `/api/method/helpdesk.api.dm_report.export_pdf?${params}`,
    "_blank"
  );
}
</script>
