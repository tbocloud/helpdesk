<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('CEO report')"
      :subtitle="
        __(
          'The whole business in one month: every department and its top performers.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          variant="solid"
          :label="__('Download slides')"
          :tooltip="
            __('Choose the sections and download them as a slide deck (PDF)')
          "
          aria-haspopup="dialog"
          @click="choosing = true"
        >
          <template #prefix
            ><LucidePresentation class="size-[18px]" aria-hidden="true"
          /></template>
        </Button>
      </template>
    </LayoutHeader>

    <div class="relative min-h-0 flex-1 overflow-y-auto">
      <div class="flex w-full flex-col gap-8 px-4 pb-8 pt-4 md:px-8">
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

        <CeoHero
          v-if="section === 'all' || section === 'picked'"
          :parts="shownParts"
          @open="section = $event"
        />

        <template v-if="section === 'all'">
          <section class="flex flex-col gap-3" :aria-labelledby="moneyId">
            <h2 :id="moneyId" class="text-lg font-semibold text-ink-gray-9">
              {{ __("Money") }}
            </h2>
            <CeoPartState v-slot="{ data }" :request="part('finance').resource">
              <CeoCards
                :cards="data.cards.filter((c) => MONEY_CARDS.includes(c.key))"
                :month="data.month"
              />
            </CeoPartState>
          </section>

          <CeoScoreboard :request="scoreboard" />

          <section
            v-if="overviewCharts.length"
            class="flex flex-col gap-3"
            :aria-labelledby="chartsId"
          >
            <h2 :id="chartsId" class="text-lg font-semibold text-ink-gray-9">
              {{ __("Across the business") }}
            </h2>
            <div class="grid gap-4 lg:grid-cols-2">
              <CeoChart
                v-for="{ chart, color } in overviewCharts"
                :key="chart.key"
                :chart="chart"
                :color="color"
              />
            </div>
          </section>

          <CeoComparison
            :parts="
              parts.map((p) => ({ label: p.label, data: p.resource.data }))
            "
          />
        </template>

        <template v-else>
          <CeoPartSection
            v-for="p in shownParts"
            :key="p.key"
            :title="p.label"
            :color="p.color"
            :link="opensReport(p.key) ? p.link(month) : undefined"
            :link-label="p.linkLabel"
            :request="p.resource"
          />
        </template>
      </div>
    </div>

    <ChooseSectionsDialog
      v-model:open="choosing"
      kind="pdf"
      :sections="PARTS"
      :shown="shown"
      @show="showSections"
      @download="download"
    />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, reactive, ref, useId, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucidePresentation from "~icons/lucide/presentation";
import CeoCards from "./ceo/CeoCards.vue";
import CeoChart from "./ceo/CeoChart.vue";
import CeoComparison from "./ceo/CeoComparison.vue";
import CeoHero from "./ceo/CeoHero.vue";
import CeoPartSection from "./ceo/CeoPartSection.vue";
import CeoPartState from "./ceo/CeoPartState.vue";
import {
  PARTS,
  type CeoPart,
  type CeoScoreboardData,
  type PartKey,
  type PartRequest,
} from "./ceo/ceoReport";
import CeoScoreboard from "./ceo/CeoScoreboard.vue";
import ChooseSectionsDialog from "./ChooseSectionsDialog.vue";
import { sectionParams, useReportSections } from "./reportSections";
import { monthLabel } from "./sales/salesReport";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const moneyId = useId();
const chartsId = useId();

// what the Overview shows of the departments: the cards and charts that sum each up
const MONEY_CARDS = ["invoiced", "collected", "net_cash", "cover"];
const OVERVIEW_CHARTS: [PartKey, string][] = [
  ["finance", "money"],
  ["sales", "funnel"],
  ["finance", "owed"],
  ["support", "health"],
  ["projects", "states"],
  ["marketing", "sources"],
];

const month = ref(
  /^\d{4}-\d{2}$/.test(String(route.query.month))
    ? String(route.query.month)
    : dayjs().format("YYYY-MM")
);
const {
  section,
  shown,
  shows,
  showSections,
  tabs: sectionOptions,
  sectionQuery,
} = useReportSections(PARTS, {
  allLabel: __("Overview"),
});
const choosing = ref(false);

/**
 * A request about the picked month. Another month's answer is never shown as this one's:
 * its figures go when the month changes, and one still on its way is dropped.
 */
function monthRequest<T extends { month: string }>(
  url: string,
  params: Record<string, string> = {}
): PartRequest<T> {
  const resource = createResource({
    url,
    makeParams: () => ({ ...params, month: month.value }),
    auto: true,
  });
  return reactive({
    data: computed<T | undefined>(() =>
      resource.data?.month === month.value ? resource.data : undefined
    ),
    loading: computed<boolean>(() => resource.loading),
    error: computed<unknown>(() => resource.error),
    reload: () => {
      resource.abort();
      resource.reload();
    },
  }) as PartRequest<T>;
}

// one request a department, side by side, so a slow one never holds up the rest
const parts = PARTS.map((part) => ({
  ...part,
  resource: monthRequest<CeoPart>("helpdesk.api.ceo_report.get_part", {
    part: part.key,
  }),
}));
const scoreboard = monthRequest<CeoScoreboardData>(
  "helpdesk.api.ceo_report.get_scoreboard"
);

watch([month, sectionQuery], () => {
  router.replace({ query: { month: month.value, ...sectionQuery.value } });
});
watch(month, () => {
  parts.forEach((p) => p.resource.reload());
  scoreboard.reload();
});

// kept while another month loads, so the picker never empties
const months = ref([month.value]);
watch(
  () => parts.find((p) => p.resource.data)?.resource.data?.months,
  (offered) => offered && (months.value = offered)
);
const monthOptions = computed(() =>
  months.value.map((m) => ({ label: monthLabel(m), value: m }))
);
const shownParts = computed(() => parts.filter((p) => shows(p.key)));
const part = (key: PartKey) => parts.find((p) => p.key === key)!;
const overviewCharts = computed(() =>
  OVERVIEW_CHARTS.flatMap(([key, name]) => {
    const { resource, color } = part(key);
    if (resource.error || !resource.data) return [];
    return resource.data.charts
      .filter((chart) => chart.key === name)
      .map((chart) => ({ chart, color }));
  })
);

/** The Digital report has readers of its own; the others open for whoever sees this one. */
const opensReport = (key: PartKey) =>
  key !== "marketing" || authStore.canSeeDmReport;

function download(keys: PartKey[]) {
  window.open(
    `/api/method/helpdesk.api.ceo_report.export_pdf?${new URLSearchParams({
      month: month.value,
      ...sectionParams(keys, PARTS),
    })}`,
    "_blank"
  );
}
</script>
