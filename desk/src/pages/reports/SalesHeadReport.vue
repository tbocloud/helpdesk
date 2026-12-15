<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Sales Head report')"
      :subtitle="
        __(
          'The sales team\'s month: sales, targets, each person\'s performance and the pipeline, from the ERP site.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          variant="solid"
          :label="__('Download slides')"
          :tooltip="__('Download this report as a slide deck (PDF)')"
          :disabled="!data"
          @click="download"
        >
          <template #prefix
            ><LucidePresentation class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-6 px-4 pb-8 pt-4 md:px-8">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-3">
          <div class="w-48">
            <FormControl
              v-model="month"
              type="select"
              size="md"
              :aria-label="__('Reporting month')"
              :options="monthOptions"
            />
          </div>
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="section"
              :aria-label="__('Sections')"
              :options="sectionOptions"
            />
          </div>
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
            class="h-28 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-3 lg:col-span-4"
          />
        </div>
        <div
          v-else-if="data"
          class="flex flex-col gap-8 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <SalesTiles v-if="shows('summary')" :report="data" />
          <SalesMoneySection
            v-if="shows('sales')"
            :report="data"
            :error="data.errors.money || data.errors.revenue"
          />
          <SalesTargetsSection
            v-if="shows('targets')"
            :people="data.targets"
            :currency="data.currency"
            :error="data.errors.targets"
          />
          <SalesTeamSection
            v-if="shows('team')"
            :team="data.team"
            :currency="data.currency"
            :month="data.month"
          />
          <SalesStagesSection v-if="shows('pipeline')" :report="data" />
          <SalesClientsSection
            v-if="shows('pipeline')"
            :groups="data.clients ?? []"
            :pipeline="data.pipeline"
            :error="data.errors.clients"
            :today="!!data.stages_on"
            show-owner
          />
          <SalesTrackerSection
            v-if="shows('pipeline')"
            :tracker="data.tracker"
            :error="data.errors.tracker"
            show-owner
          />
          <SalesObservations
            v-if="shows('summary')"
            :observations="data.observations"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucidePresentation from "~icons/lucide/presentation";
import SalesClientsSection from "./sales/SalesClientsSection.vue";
import SalesMoneySection from "./sales/SalesMoneySection.vue";
import SalesObservations from "./sales/SalesObservations.vue";
import SalesStagesSection from "./sales/SalesStagesSection.vue";
import SalesTargetsSection from "./sales/SalesTargetsSection.vue";
import SalesTeamSection from "./sales/SalesTeamSection.vue";
import SalesTiles from "./sales/SalesTiles.vue";
import SalesTrackerSection from "./sales/SalesTrackerSection.vue";
import { monthLabel, type HeadReport } from "./sales/salesReport";

type Section = "all" | "summary" | "sales" | "targets" | "team" | "pipeline";
const SECTIONS: Section[] = [
  "all",
  "summary",
  "sales",
  "targets",
  "team",
  "pipeline",
];

const route = useRoute();
const router = useRouter();

const month = ref(
  /^\d{4}-\d{2}$/.test(String(route.query.month))
    ? String(route.query.month)
    : dayjs().format("YYYY-MM")
);
const section = ref<Section>(
  SECTIONS.includes(route.query.section as Section)
    ? (route.query.section as Section)
    : "all"
);

const report = createResource({
  url: "helpdesk.api.sales_report.get_head_report",
  makeParams: () => ({ month: month.value }),
  auto: true,
});
const data = computed(() => report.data as HeadReport | undefined);

watch([month, section], () => {
  router.replace({ query: { month: month.value, section: section.value } });
});
watch(month, () => report.reload());

const monthOptions = computed(() =>
  (data.value?.months ?? [month.value]).map((m) => ({
    label: monthLabel(m),
    value: m,
  }))
);

const sectionOptions = computed(() => [
  { value: "all", label: __("All sections") },
  { value: "summary", label: __("Summary") },
  { value: "sales", label: __("Sales") },
  {
    value: "targets",
    label: __("Targets"),
    count: data.value?.targets?.length ?? null,
  },
  { value: "team", label: __("Team"), count: data.value?.team.length ?? null },
  { value: "pipeline", label: __("Pipeline") },
]);

const shows = (key: Exclude<Section, "all">) =>
  section.value === "all" || section.value === key;

function download() {
  window.open(
    `/api/method/helpdesk.api.sales_report.export_head_pdf?${new URLSearchParams(
      { month: month.value }
    )}`,
    "_blank"
  );
}
</script>
