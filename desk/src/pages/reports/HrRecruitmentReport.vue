<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Recruitment report')"
      :subtitle="
        __(
          'What HR did in recruitment in a month or a date range: vacancies, applicants, interviews, offers and joiners, against the period before.'
        )
      "
    >
      <template #right-header>
        <div class="flex items-center gap-2">
          <Button
            size="md"
            :label="__('Excel')"
            :tooltip="
              __('Choose the sections and download them as an Excel workbook')
            "
            :disabled="!data"
            aria-haspopup="dialog"
            @click="choose('excel')"
          >
            <template #prefix
              ><LucideSheet class="size-[18px]" aria-hidden="true"
            /></template>
          </Button>
          <Button
            size="md"
            :label="__('Download PDF')"
            :tooltip="__('Choose the sections and download them as a PDF')"
            :disabled="!data"
            aria-haspopup="dialog"
            @click="choose('pdf')"
          >
            <template #prefix
              ><LucideFileText class="size-[18px]" aria-hidden="true"
            /></template>
          </Button>
        </div>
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
          <p v-if="data" class="text-sm text-ink-gray-6">
            {{
              data.custom
                ? __("{0}, compared with {1}", data.label, data.previous_label)
                : __("Compared with {0}", data.previous_label)
            }}
          </p>
        </div>

        <div
          v-if="failure"
          class="flex items-center justify-between gap-3 rounded-xl bg-danger-soft px-4 py-3.5 text-[13px] text-danger"
          role="alert"
        >
          {{ failure }}
          <Button size="sm" :label="__('Retry')" @click="report.reload()" />
        </div>

        <p
          v-else-if="report.data?.missing"
          class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
          role="status"
        >
          <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {{ report.data.missing }}
        </p>

        <div
          v-else-if="report.loading && !data"
          class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          aria-busy="true"
        >
          <div
            v-for="i in 8"
            :key="i"
            class="h-28 animate-pulse rounded-xl bg-surface-gray-5"
          />
          <div
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-5 lg:col-span-4"
          />
        </div>

        <div
          v-else-if="data"
          class="flex flex-col gap-4 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <div
            v-if="shows('summary')"
            class="grid grid-cols-2 gap-3 lg:grid-cols-4"
          >
            <StatTile v-for="tile in tiles" :key="tile.label" v-bind="tile" />
          </div>

          <div
            v-if="shows('summary')"
            class="grid grid-cols-1 gap-4 lg:grid-cols-2"
          >
            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              aria-labelledby="rec-stages"
            >
              <div class="flex flex-col gap-0.5">
                <h2
                  id="rec-stages"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("From applicant to joiner") }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{
                    __("How far the period's recruitment got at each stage.")
                  }}
                </p>
              </div>
              <ul class="flex flex-col gap-3" role="list">
                <li
                  v-for="stage in stages"
                  :key="stage.label"
                  class="grid grid-cols-[9rem_1fr_3rem] items-center gap-3 text-sm"
                >
                  <span class="text-ink-gray-7">{{ stage.label }}</span>
                  <span
                    class="h-2.5 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full bg-brand"
                      :style="{ width: `${barWidth(stage.count, stageTop)}%` }"
                    />
                  </span>
                  <span
                    class="text-right font-mono font-semibold tabular-nums text-ink-gray-9"
                    >{{ stage.count }}</span
                  >
                </li>
              </ul>
            </section>

            <section
              class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
              aria-labelledby="rec-sources"
            >
              <div class="flex flex-col gap-0.5">
                <h2
                  id="rec-sources"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{ __("Applicants by source") }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{ __("Where this period's applicants came from.") }}
                </p>
              </div>
              <p
                v-if="!data.by_source.length"
                class="py-6 text-center text-p-sm text-ink-gray-6"
              >
                {{ __("No applicants in this period.") }}
              </p>
              <ul v-else class="flex flex-col gap-3" role="list">
                <li
                  v-for="s in data.by_source"
                  :key="s.source ?? ''"
                  class="grid grid-cols-[9rem_1fr_3rem] items-center gap-3 text-sm"
                >
                  <span class="truncate text-ink-gray-7">{{
                    s.source || __("Not given")
                  }}</span>
                  <span
                    class="h-2.5 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full bg-brand"
                      :style="{
                        width: `${barWidth(
                          s.applicants,
                          data.summary.applicants
                        )}%`,
                      }"
                    />
                  </span>
                  <span
                    class="text-right font-mono font-semibold tabular-nums text-ink-gray-9"
                    >{{ s.applicants }}</span
                  >
                </li>
              </ul>
            </section>
          </div>

          <section
            v-for="table in summaryTables"
            :key="table.id"
            class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
            :aria-labelledby="table.id"
          >
            <div class="flex flex-col gap-0.5 p-4 pb-3">
              <h2
                :id="table.id"
                class="text-base font-semibold text-ink-gray-9"
              >
                {{ table.title }}
              </h2>
              <p class="text-p-sm text-ink-gray-6">{{ table.note }}</p>
            </div>
            <RecruitmentTable
              :columns="table.columns"
              :rows="table.rows"
              :caption="table.title"
              :empty="table.empty"
            />
          </section>

          <section
            v-if="recordTabs.length"
            class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-base"
            aria-labelledby="rec-records"
          >
            <div class="flex flex-col gap-3 p-4 pb-3">
              <div class="flex flex-col gap-0.5">
                <h2
                  id="rec-records"
                  class="text-base font-semibold text-ink-gray-9"
                >
                  {{
                    recordTabs.length > 1
                      ? __("This period's records")
                      : recordTabs[0].label
                  }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{
                    recordTabs.length > 1
                      ? __(
                          "Every applicant, interview, offer and joiner of the period. Open one to see it in full."
                        )
                      : __("Open one to see it in full.")
                  }}
                </p>
              </div>
              <div
                v-if="recordTabs.length > 1"
                class="max-w-full overflow-x-auto"
              >
                <ViewTabs
                  v-model="records"
                  :aria-label="__('Records')"
                  :options="recordTabs"
                />
              </div>
            </div>
            <RecruitmentTable
              :columns="recordTable.columns"
              :rows="recordTable.rows"
              :caption="recordTable.title"
              :empty="recordTable.empty"
            />
          </section>
        </div>
      </div>
    </div>

    <ChooseSectionsDialog
      v-model:open="choosing"
      :kind="kind"
      :sections="SECTIONS"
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
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFileSignature from "~icons/lucide/file-signature";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import LucidePercent from "~icons/lucide/percent";
import LucideSheet from "~icons/lucide/sheet";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUsers from "~icons/lucide/users";
import ChooseSectionsDialog from "./ChooseSectionsDialog.vue";
import { recordRoute } from "./hr-dashboard/hrRecord";
import {
  change,
  customPeriod,
  monthLabel,
  numberText,
  pctText,
} from "./hr/hrReport";
import RecruitmentTable, {
  type RecruitmentColumn,
} from "./hr/RecruitmentTable.vue";
import {
  sectionParams,
  useReportSections,
  type ReportSection,
} from "./reportSections";

type Row = Record<string, unknown>;
type Figure =
  | "openings"
  | "new_openings"
  | "closed_openings"
  | "vacancies"
  | "applicants"
  | "interviews"
  | "interviewed"
  | "cleared"
  | "interview_rejected"
  | "interview_waiting"
  | "offers"
  | "accepted"
  | "offer_declined"
  | "offer_waiting"
  | "acceptance_pct"
  | "joined";

interface RecruitmentReport {
  month: string;
  custom: boolean;
  label: string;
  previous_label: string;
  months: string[];
  summary: Record<Figure, number | null>;
  previous: Record<Figure, number | null>;
  by_opening: Row[];
  by_recruiter: Row[];
  by_source: { source: string | null; applicants: number }[];
  applicants: Row[];
  interviews: Row[];
  offers: Row[];
  joined: Row[];
}

const RECORDS = ["applicants", "interviews", "offers", "joined"] as const;
type Records = typeof RECORDS[number];

type SectionKey = "summary" | "vacancies" | "recruiters" | Records;
/** The sections, as helpdesk.api.hr_recruitment.SECTIONS. */
const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "summary",
    label: __("Summary"),
    about: __("Key numbers, stages and sources"),
  },
  {
    key: "vacancies",
    label: __("By vacancy"),
    about: __("What came of each open vacancy"),
  },
  {
    key: "recruiters",
    label: __("By recruiter"),
    about: __("Who recorded what in HR"),
  },
  {
    key: "applicants",
    label: __("Applicants"),
    about: __("Everyone who applied"),
  },
  {
    key: "interviews",
    label: __("Interviews"),
    about: __("Each interview and its result"),
  },
  {
    key: "offers",
    label: __("Offers"),
    about: __("Each offer and its answer"),
  },
  { key: "joined", label: __("Joined"), about: __("New employees") },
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
const pickedRecords = ref<Records>(
  RECORDS.includes(route.query.records as Records)
    ? (route.query.records as Records)
    : "applicants"
);

/** The list open in the records card: the one picked there, else the first on the page. */
const records = computed<Records>({
  get: () =>
    shows(pickedRecords.value)
      ? pickedRecords.value
      : RECORDS.find(shows) ?? pickedRecords.value,
  set: (value) => (pickedRecords.value = value),
});

/** The period the page and the downloads share, so they match the screen. */
function periodParams(): Record<string, string> {
  return month.value === CUSTOM
    ? { from_date: customFrom.value, to_date: customTo.value }
    : { month: month.value };
}

const report = createResource({
  url: "helpdesk.api.hr_recruitment.get_report",
  makeParams: periodParams,
  auto: true,
});
const data = computed(() => {
  const d = report.data;
  return d && !d.error && !d.missing ? (d as RecruitmentReport) : undefined;
});
const {
  section,
  shown,
  shows,
  showSections,
  tabs: sectionOptions,
  sectionQuery,
} = useReportSections(SECTIONS, {
  counts: () => ({
    applicants: data.value?.applicants.length,
    interviews: data.value?.interviews.length,
    offers: data.value?.offers.length,
    joined: data.value?.joined.length,
  }),
});
const failure = computed(() =>
  report.error
    ? errorText(report.error, __("Couldn't load the report."))
    : report.data?.error ?? null
);

watch([month, customFrom, customTo, records, sectionQuery], () => {
  router.replace({
    query: {
      month: month.value,
      ...(month.value === CUSTOM
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      records: records.value,
      ...sectionQuery.value,
    },
  });
});
watch([month, customFrom, customTo], () => {
  if (month.value !== CUSTOM || rangeReady.value) report.reload();
});
// change() words its comparison for a month or a range
watch(data, (d) => (customPeriod.value = Boolean(d?.custom)), {
  immediate: true,
});

const monthOptions = computed(() => [
  ...(data.value?.months ?? (month.value === CUSTOM ? [] : [month.value])).map(
    (m) => ({ label: monthLabel(m), value: m })
  ),
  { label: __("Custom dates"), value: CUSTOM },
]);

const count = (key: Figure) => data.value?.summary[key] ?? 0;

const tiles = computed(() => {
  const d = data.value!;
  const s = d.summary;
  const p = d.previous;
  // more recruitment isn't better or worse in itself, so only acceptance is coloured
  const neutral = (key: Figure) => ({
    ...change(s[key], p[key]),
    deltaTone: "neutral" as const,
  });
  return [
    {
      label: __("Vacancies open"),
      value: numberText(s.openings),
      sub: __(
        "{0} new · {1} closed",
        String(s.new_openings),
        String(s.closed_openings)
      ),
      icon: LucideBriefcaseBusiness,
      ...neutral("openings"),
    },
    {
      label: __("Posts to fill"),
      value: numberText(s.vacancies),
      sub: __("planned in the open vacancies"),
      icon: LucideUsers,
      ...neutral("vacancies"),
    },
    {
      label: __("Applicants"),
      value: numberText(s.applicants),
      sub: __("received in this period"),
      icon: LucideUserPlus,
      ...neutral("applicants"),
    },
    {
      label: __("Interviews scheduled"),
      value: numberText(s.interviews),
      sub: __("{0} applicants interviewed", String(s.interviewed)),
      icon: LucideCalendarCheck,
      ...neutral("interviews"),
    },
    {
      label: __("Interview results"),
      value: numberText(s.cleared),
      sub: __(
        "cleared · {0} rejected · {1} awaiting",
        String(s.interview_rejected),
        String(s.interview_waiting)
      ),
      icon: LucideCircleCheck,
      iconTone: "success" as const,
      ...neutral("cleared"),
    },
    {
      label: __("Offers made"),
      value: numberText(s.offers),
      sub: __(
        "{0} accepted · {1} declined · {2} awaiting",
        String(s.accepted),
        String(s.offer_declined),
        String(s.offer_waiting)
      ),
      icon: LucideFileSignature,
      ...neutral("offers"),
    },
    {
      label: __("Offer acceptance"),
      value: pctText(s.acceptance_pct),
      sub: __("of the period's offers"),
      icon: LucidePercent,
      ...change(s.acceptance_pct, p.acceptance_pct, true, "%"),
    },
    {
      label: __("Joined"),
      value: numberText(s.joined),
      sub: __("new employees in this period"),
      icon: LucideUserPlus,
      iconTone: "success" as const,
      ...neutral("joined"),
    },
  ];
});

const stages = computed(() => [
  { label: __("Applicants"), count: count("applicants") },
  { label: __("Interviewed"), count: count("interviewed") },
  { label: __("Offered"), count: count("offers") },
  { label: __("Accepted"), count: count("accepted") },
  { label: __("Joined"), count: count("joined") },
]);
const stageTop = computed(() => Math.max(...stages.value.map((s) => s.count)));
const barWidth = (value: number, top: number) =>
  top ? Math.max((value * 100) / top, value ? 2 : 0) : 0;

const linkTo =
  (doctype: string, key = "name") =>
  (row: Row) =>
    row[key] ? recordRoute(doctype, String(row[key])) : null;

const summaryTables = computed(() => {
  const d = data.value!;
  const counts = (keys: [string, string][]): RecruitmentColumn[] =>
    keys.map(([key, label]) => ({ key, label, num: true }));
  const tables = [
    {
      section: "vacancies" as const,
      id: "rec-by-vacancy",
      title: __("By vacancy"),
      note: __("Each vacancy open in this period and what came of it."),
      empty: __("No vacancy was open in this period."),
      rows: d.by_opening.map((r) => ({
        ...r,
        title: r.title ?? __("No vacancy"),
      })),
      columns: [
        {
          key: "title",
          label: __("Vacancy"),
          link: linkTo("Job Opening", "opening"),
        },
        { key: "department", label: __("Department") },
        { key: "status", label: __("Status"), status: true },
        ...counts([
          ["vacancies", __("Posts")],
          ["applicants", __("Applicants")],
          ["interviews", __("Interviews")],
          ["offers", __("Offers")],
          ["accepted", __("Accepted")],
          ["joined", __("Joined")],
        ]),
      ],
    },
    {
      section: "recruiters" as const,
      id: "rec-by-recruiter",
      title: __("By recruiter"),
      note: __(
        "Who in HR recorded the period's applicants, interviews and offers on the ERP site."
      ),
      empty: __("Nothing was recorded in this period."),
      rows: d.by_recruiter.map((r) => ({
        ...r,
        name: r.name ?? __("Unknown"),
      })),
      columns: [
        { key: "name", label: __("Recorded by") },
        ...counts([
          ["applicants", __("Applicants")],
          ["interviews", __("Interviews")],
          ["offers", __("Offers")],
          ["accepted", __("Accepted")],
        ]),
      ],
    },
  ];
  return tables.filter((table) => shows(table.section));
});

const recordTabs = computed(() =>
  sectionOptions.value.filter(
    (tab) =>
      (RECORDS as readonly string[]).includes(tab.value) &&
      shows(tab.value as Records)
  )
);

const recordTable = computed(() => {
  const d = data.value!;
  const by = (label: string): RecruitmentColumn => ({ key: "by", label });
  const tables: Record<
    Records,
    { title: string; empty: string; columns: RecruitmentColumn[] }
  > = {
    applicants: {
      title: __("Applicants"),
      empty: __("No applicants in this period."),
      columns: [
        {
          key: "applicant_name",
          label: __("Applicant"),
          link: linkTo("Job Applicant"),
        },
        { key: "opening", label: __("Vacancy") },
        { key: "source", label: __("Source") },
        { key: "status", label: __("Status"), status: true },
        { key: "date", label: __("Applied on"), date: true },
        by(__("Recorded by")),
      ],
    },
    interviews: {
      title: __("Interviews"),
      empty: __("No interviews in this period."),
      columns: [
        {
          key: "applicant_name",
          label: __("Applicant"),
          link: linkTo("Interview"),
        },
        { key: "opening", label: __("Vacancy") },
        { key: "round", label: __("Round") },
        { key: "date", label: __("Date"), date: true },
        { key: "time", label: __("Time") },
        { key: "status", label: __("Status"), status: true },
        by(__("Scheduled by")),
      ],
    },
    offers: {
      title: __("Offers"),
      empty: __("No offers in this period."),
      columns: [
        {
          key: "applicant_name",
          label: __("Applicant"),
          link: linkTo("Job Offer"),
        },
        { key: "designation", label: __("Designation") },
        { key: "opening", label: __("Vacancy") },
        { key: "date", label: __("Offer date"), date: true },
        { key: "status", label: __("Status"), status: true },
        by(__("Made by")),
      ],
    },
    joined: {
      title: __("Joined"),
      empty: __("Nobody joined in this period."),
      columns: [
        {
          key: "employee_name",
          label: __("Employee"),
          link: linkTo("Employee"),
        },
        { key: "designation", label: __("Designation") },
        { key: "department", label: __("Department") },
        { key: "opening", label: __("Vacancy") },
        { key: "date", label: __("Joined on"), date: true },
      ],
    },
  };
  return { ...tables[records.value], rows: d[records.value] };
});

const choosing = ref(false);
const kind = ref<"pdf" | "excel">("pdf");
function choose(what: "pdf" | "excel") {
  kind.value = what;
  choosing.value = true;
}
function download(keys: SectionKey[]) {
  const params = new URLSearchParams({
    ...periodParams(),
    ...sectionParams(keys, SECTIONS),
  });
  window.open(
    `/api/method/helpdesk.api.hr_recruitment.export_${kind.value}?${params}`,
    "_blank"
  );
}
</script>
