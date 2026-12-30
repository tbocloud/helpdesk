<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('CEO report')"
      :subtitle="
        __(
          'The whole business in one month: finance, sales, people, projects and support.'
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

        <template v-if="section === 'all' || section === 'picked'">
          <section class="flex flex-col gap-3" :aria-labelledby="headingId">
            <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
              {{ __("How each department is doing") }}
            </h2>
            <div
              class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
            >
              <StatTile
                v-for="p in shownParts"
                :key="p.key"
                :label="p.label"
                :value="statusText(p.resource)"
                :sub="firstPoint(p.resource)"
                :icon="p.icon"
                :icon-tone="statusOf(p.resource) ?? 'info'"
                :loading="p.resource.loading && !p.resource.data"
                action
                @click="section = p.key"
              />
            </div>
          </section>
          <SalesObservations
            v-if="attention.length"
            :title="__('Needs your attention')"
            :note="__('The most serious first.')"
            :observations="attention"
          />
          <SalesObservations
            v-if="goingWell.length"
            :title="__('Going well')"
            :note="__('Worth a word to the team.')"
            :observations="goingWell"
          />
        </template>

        <template v-for="p in shownParts" :key="p.key">
          <CeoPartSection
            :title="p.label"
            :link="p.link(month)"
            :link-label="p.linkLabel"
            :part="p.resource.data"
            :loading="p.resource.loading"
            :error="p.resource.error"
            @retry="p.resource.reload()"
          />
          <SalesObservations
            v-if="section === p.key && notesOf(p).length"
            :observations="notesOf(p)"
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
import StatTile from "@/components/StatTile.vue";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, useId, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucidePresentation from "~icons/lucide/presentation";
import {
  PARTS,
  STATUS_LABELS,
  type CeoPart,
  type PartKey,
} from "./ceo/ceoReport";
import ChooseSectionsDialog from "./ChooseSectionsDialog.vue";
import CeoPartSection from "./ceo/CeoPartSection.vue";
import { sectionParams, useReportSections } from "./reportSections";
import SalesObservations from "./sales/SalesObservations.vue";
import { monthLabel, type Observation } from "./sales/salesReport";

const route = useRoute();
const router = useRouter();
const headingId = useId();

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
  allLabel: __("Whole business"),
});
const choosing = ref(false);

// one request a department, side by side, so a slow one never holds up the rest
const parts = PARTS.map((part) => ({
  ...part,
  resource: createResource({
    url: "helpdesk.api.ceo_report.get_part",
    makeParams: () => ({ part: part.key, month: month.value }),
    auto: true,
  }) as {
    data?: CeoPart;
    loading: boolean;
    error?: unknown;
    reload: () => void;
  },
}));

watch([month, sectionQuery], () => {
  router.replace({ query: { month: month.value, ...sectionQuery.value } });
});
watch(month, () => parts.forEach((p) => p.resource.reload()));

const monthOptions = computed(() =>
  (
    parts.find((p) => p.resource.data)?.resource.data?.months ?? [month.value]
  ).map((m) => ({ label: monthLabel(m), value: m }))
);
type Part = typeof parts[number];

function notesOf(part: Part): Observation[] {
  if (part.resource.error) return [];
  return (part.resource.data?.notes ?? []).map((n) => ({
    ...n,
    source: part.label,
  }));
}
const shownParts = computed(() => parts.filter((p) => shows(p.key)));
const notes = computed(() => shownParts.value.flatMap(notesOf));
const attention = computed(() => [
  ...notes.value.filter((n) => n.tone === "danger"),
  ...notes.value.filter((n) => n.tone === "warning"),
]);
const goingWell = computed(() =>
  notes.value.filter((n) => n.tone === "success")
);

/** null when it has no figures: a colour would say how it is doing. */
function statusOf({ data, error }: Part["resource"]) {
  return error ? null : data?.status ?? null;
}

function statusText(resource: Part["resource"]) {
  const status = statusOf(resource);
  return status ? STATUS_LABELS[status] : __("Not available");
}

/** The department's most serious point, or why it has no figures. */
function firstPoint({ data, error }: Part["resource"]) {
  if (error) return __("Couldn't load this part.");
  if (!data) return undefined;
  if (!data.available) return data.reason ?? undefined;
  return (
    data.notes.find((n) => n.tone === data.status)?.text ??
    __("Nothing needs attention.")
  );
}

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
