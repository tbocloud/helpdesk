<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('Project report')"
      :subtitle="
        __(
          'Every project\'s status, progress, hours and payments, and how the people on them are doing.'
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
        <!-- the range, then what narrows the projects -->
        <div class="flex flex-wrap items-end gap-3">
          <div class="w-36">
            <FormControl
              v-model="period"
              type="select"
              size="md"
              :aria-label="__('Period')"
              :options="periodOptions"
            />
          </div>
          <template v-if="period === 'custom'">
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
          </template>
          <div v-for="f in filterControls" :key="f.key" class="w-44">
            <FormControl
              v-model="filters[f.key]"
              type="select"
              size="md"
              :aria-label="f.label"
              :options="f.options"
            />
          </div>
          <Button
            v-if="narrowedBy"
            size="md"
            variant="ghost"
            :label="__('Clear filters')"
            @click="clearFilters"
          />
        </div>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-3">
          <div class="max-w-full overflow-x-auto">
            <ViewTabs
              v-model="section"
              :aria-label="__('Sections')"
              :options="sectionOptions"
            />
          </div>
          <p v-if="data" class="text-sm text-ink-gray-6">
            {{ rangeText(data.from_date, data.to_date) }}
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
          class="grid grid-cols-2 gap-3 lg:grid-cols-5"
          aria-busy="true"
        >
          <div
            v-for="i in 10"
            :key="i"
            class="h-28 animate-pulse rounded-xl bg-surface-gray-5"
          />
          <div
            class="col-span-2 h-72 animate-pulse rounded-xl bg-surface-gray-5 lg:col-span-5"
          />
        </div>

        <div
          v-else-if="data"
          class="flex flex-col gap-6 transition-opacity"
          :class="report.loading ? 'opacity-60' : ''"
          :aria-busy="report.loading"
        >
          <ProjectSummarySection
            v-if="shows('summary')"
            :report="data"
            @drill="openDrill"
          />
          <ProjectGroupsSection
            v-if="shows('summary')"
            :report="data"
            @project="openProject"
            @filter="(key, value) => (filters[key] = value)"
          />
          <ProjectListSection
            v-if="shows('projects')"
            :report="data"
            @drill="openProject"
          />
          <ProjectInsightsSection
            v-if="shows('insights')"
            :report="data"
            @drill="openDrill"
            @project="openProject"
            @decision="openDecision"
          />
          <ProjectDeliverySection
            v-if="shows('delivery')"
            :report="data"
            @drill="openDrill"
            @project="openProject"
          />
          <ProjectTasksSection
            v-if="shows('tasks')"
            :report="data"
            @project="openProject"
          />
          <ProjectHoursSection
            v-if="shows('hours')"
            :report="data"
            @project="openProject"
            @entries="openEntries"
          />
          <ProjectFinanceSection
            v-if="shows('finance')"
            :report="data"
            @drill="openDrill"
            @project="openProject"
          />
          <ProjectAmcSection
            v-if="shows('amc')"
            :report="data"
            @drill="openDrill"
            @project="openProject"
          />
          <ProjectTeamSection
            v-if="shows('team')"
            :people="data.people"
            @drill="openPerson"
          />
          <ProjectWorkloadSection
            v-if="shows('workload')"
            :report="data"
            @drill="(user) => openPerson({ user })"
          />
        </div>
      </div>
    </div>

    <ChooseSectionsDialog
      v-model:open="choosing"
      :kind="kind"
      :shown="shown"
      :offered="offered"
      @show="showSections"
      @download="downloadSections"
    />

    <SlideOver
      v-model:open="drillOpen"
      :title="drill?.title ?? ''"
      :subtitle="drill?.subtitle"
      :copy-text="
        drill?.metric
          ? metricSummary(drill.title, drill.subtitle, drill.metric)
          : undefined
      "
    >
      <div v-if="drill" class="flex flex-col gap-6">
        <DrillSummary v-if="drill.metric" :metric="drill.metric" />
        <Button
          v-if="drill.download"
          class="self-start"
          :label="drill.download.label"
          @click="download('export_pdf', drill.download.params)"
        >
          <template #prefix
            ><LucideFileText class="size-4" aria-hidden="true"
          /></template>
        </Button>
        <section v-for="list in drill.lists" :key="list.title">
          <h3 class="mb-1 text-sm font-semibold text-ink-gray-8">
            {{ list.title }}
          </h3>
          <DrillList :rows="list.rows" />
        </section>
      </div>
    </SlideOver>
  </div>
</template>

<script setup lang="ts">
import DrillList from "@/components/DrillList.vue";
import DrillSummary from "@/components/DrillSummary.vue";
import { metricSummary, type DrillRow, type Metric } from "@/components/drill";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SlideOver from "@/components/SlideOver.vue";
import type { Tone } from "@/components/tone";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl, toast } from "frappe-ui";
import { computed, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFileText from "~icons/lucide/file-text";
import LucideSheet from "~icons/lucide/sheet";
import { taskRows, type TaskItem } from "./hr/hrReport";
import ChooseSectionsDialog from "./project/ChooseSectionsDialog.vue";
import ProjectAmcSection from "./project/ProjectAmcSection.vue";
import ProjectDeliverySection from "./project/ProjectDeliverySection.vue";
import ProjectFinanceSection from "./project/ProjectFinanceSection.vue";
import ProjectGroupsSection from "./project/ProjectGroupsSection.vue";
import ProjectHoursSection, {
  type EntriesDrill,
} from "./project/ProjectHoursSection.vue";
import ProjectInsightsSection from "./project/ProjectInsightsSection.vue";
import ProjectListSection from "./project/ProjectListSection.vue";
import ProjectSummarySection, {
  type SummaryDrill,
} from "./project/ProjectSummarySection.vue";
import ProjectTasksSection from "./project/ProjectTasksSection.vue";
import ProjectTeamSection, {
  type PersonDrill,
  type TaskPick,
} from "./project/ProjectTeamSection.vue";
import ProjectWorkloadSection from "./project/ProjectWorkloadSection.vue";
import {
  AMC_GROUP,
  amcNote,
  dateText,
  dueNow,
  hoursText,
  isOpen,
  moneyText,
  PAYMENT,
  pctText,
  PHASE,
  rangeText,
  SECTION,
  SECTIONS,
  STATE,
  STATES,
  type AmcDrill,
  type AttentionDrill,
  type Decision,
  type Filters,
  type FinanceDrill,
  type Phase,
  type ProjectReport,
  type ProjectRow,
  type SectionKey,
  type TimeEntry,
} from "./project/projectReport";

// one section, all of them, or the ones picked in the dialog
type Section = SectionKey | "all" | "picked";
type Period = "day" | "week" | "month" | "custom";
const FILTER_KEYS = [
  "status",
  "project",
  "customer",
  "member",
  "manager",
  "department",
  "project_type",
] as const;

const route = useRoute();
const router = useRouter();
const query = (key: string) =>
  typeof route.query[key] === "string" ? (route.query[key] as string) : "";
const isDate = (value: string) => /^\d{4}-\d{2}-\d{2}$/.test(value);

const period = ref<Period>(
  (["day", "week", "month", "custom"] as Period[]).includes(
    query("period") as Period
  )
    ? (query("period") as Period)
    : "month"
);
const customFrom = ref(
  isDate(query("from"))
    ? query("from")
    : dayjs().startOf("month").format("YYYY-MM-DD")
);
const customTo = ref(
  isDate(query("to")) ? query("to") : dayjs().format("YYYY-MM-DD")
);
const filters = reactive<Record<keyof Filters, string>>(
  Object.fromEntries(FILTER_KEYS.map((k) => [k, query(k)])) as Record<
    keyof Filters,
    string
  >
);
const isSection = (key: string): key is SectionKey =>
  (SECTIONS as readonly string[]).includes(key);
const picked = ref<SectionKey[]>(
  query("sections").split(",").filter(isSection)
);
const section = ref<Section>(
  isSection(query("section"))
    ? (query("section") as SectionKey)
    : query("section") === "picked" && picked.value.length
    ? "picked"
    : "all"
);

/** The range the period picks: today, this week (Monday on), this month, or custom. */
const range = computed(() => {
  const today = dayjs();
  if (period.value === "day")
    return { from: today.format("YYYY-MM-DD"), to: today.format("YYYY-MM-DD") };
  if (period.value === "week") {
    const monday = today.subtract((today.day() + 6) % 7, "day");
    return {
      from: monday.format("YYYY-MM-DD"),
      to: monday.add(6, "day").format("YYYY-MM-DD"),
    };
  }
  if (period.value === "month")
    return {
      from: today.startOf("month").format("YYYY-MM-DD"),
      to: today.endOf("month").format("YYYY-MM-DD"),
    };
  return { from: customFrom.value, to: customTo.value };
});

const params = computed(() => ({
  from_date: range.value.from,
  to_date: range.value.to,
  ...Object.fromEntries(FILTER_KEYS.map((k) => [k, filters[k] || undefined])),
}));

const report = createResource({
  url: "helpdesk.api.project_report.get_report",
  makeParams: () => params.value,
  auto: true,
});
const data = computed(() => report.data as ProjectReport | undefined);

watch(
  [period, customFrom, customTo, section, picked, () => ({ ...filters })],
  () => {
    router.replace({
      query: {
        period: period.value,
        ...(period.value === "custom"
          ? { from: customFrom.value, to: customTo.value }
          : {}),
        section: section.value,
        ...(section.value === "picked"
          ? { sections: picked.value.join(",") }
          : {}),
        ...Object.fromEntries(
          FILTER_KEYS.filter((k) => filters[k]).map((k) => [k, filters[k]])
        ),
      },
    });
  }
);
watch(params, (next, before) => {
  if (JSON.stringify(next) === JSON.stringify(before)) return;
  if (isDate(next.from_date) && isDate(next.to_date)) reload();
});

let asked = 0;
/** Drops the answer still on its way, so a slow one for the filters before can't
 * replace the one for these. */
async function reload() {
  const ask = ++asked;
  report.abort();
  await report.promise?.catch(() => {});
  if (ask === asked) report.reload();
}

const periodOptions = [
  { label: __("Today"), value: "day" },
  { label: __("This week"), value: "week" },
  { label: __("This month"), value: "month" },
  { label: __("Custom dates"), value: "custom" },
];

const filterControls = computed(() => {
  const o = data.value?.options;
  const all = (label: string) => ({ label, value: "" });
  return [
    {
      key: "status" as const,
      label: __("Project status"),
      options: [
        all(__("All statuses")),
        ...STATES.map((s) => ({ label: STATE[s].label, value: s })),
      ],
    },
    {
      key: "project" as const,
      label: __("Project"),
      options: [all(__("All projects")), ...(o?.projects ?? [])],
    },
    {
      key: "customer" as const,
      label: __("Client"),
      options: [
        all(__("All clients")),
        ...(o?.customers ?? []).map((c) => ({ label: c, value: c })),
      ],
    },
    {
      key: "member" as const,
      label: __("Team member"),
      options: [all(__("All team members")), ...(o?.members ?? [])],
    },
    {
      key: "manager" as const,
      label: __("Project lead"),
      options: [all(__("All project leads")), ...(o?.managers ?? [])],
    },
    // only where projects have a type, or one is picked
    ...(o?.types.length || filters.project_type
      ? [
          {
            key: "project_type" as const,
            label: __("Project type"),
            options: [
              all(__("All types")),
              ...(o?.types ?? []).map((t) => ({ label: __(t), value: t })),
            ],
          },
        ]
      : []),
    // only where people have a department, or one is picked
    ...(o?.departments.length || filters.department
      ? [
          {
            key: "department" as const,
            label: __("Department"),
            options: [
              all(__("All departments")),
              ...(o?.departments ?? []).map((d) => ({ label: d, value: d })),
            ],
          },
        ]
      : []),
  ];
});
const narrowedBy = computed(() => FILTER_KEYS.some((k) => filters[k]));
function clearFilters() {
  for (const k of FILTER_KEYS) filters[k] = "";
}

const sectionCount = computed<Partial<Record<SectionKey, number>>>(() => {
  const d = data.value;
  if (!d) return {};
  return {
    projects: d.projects.length,
    insights: d.summary.attention,
    tasks: d.open_tasks.length,
    amc: d.summary.under_amc,
    team: d.people.filter((p) => p.assigned || p.hours).length,
  };
});
const sectionOptions = computed(() => [
  { value: "all", label: __("All sections") },
  ...(picked.value.length
    ? [{ value: "picked", label: __("Picked"), count: picked.value.length }]
    : []),
  ...SECTIONS.map((key) => ({
    value: key,
    label: SECTION[key].label,
    count: sectionCount.value[key] ?? null,
  })),
]);
const shown = computed<SectionKey[]>(() =>
  section.value === "all"
    ? [...SECTIONS]
    : section.value === "picked"
    ? picked.value
    : [section.value]
);
const shows = (key: SectionKey) => shown.value.includes(key);

function showSections(keys: SectionKey[]) {
  const all = keys.length === SECTIONS.length;
  picked.value = all ? [] : keys;
  section.value = all ? "all" : "picked";
}

// --- downloads: the picked sections of the report as filtered ---

const choosing = ref(false);
const kind = ref<"pdf" | "excel">("pdf");
function choose(what: "pdf" | "excel") {
  kind.value = what;
  choosing.value = true;
}
/** One project's or one person's PDF has slides for these sections only
 * (helpdesk.project_report_deck). */
const PROJECT_PDF: SectionKey[] = [
  "summary",
  "delivery",
  "tasks",
  "hours",
  "finance",
  "amc",
  "workload",
];
const PERSON_PDF: SectionKey[] = ["summary", "tasks", "hours", "workload"];
const offered = computed<SectionKey[]>(() => {
  const d = data.value;
  if (kind.value === "pdf" && d) {
    if (d.filters.project && d.projects.length === 1) return PROJECT_PDF;
    if (d.filters.member && d.people.length) return PERSON_PDF;
  }
  return [...SECTIONS];
});
function downloadSections(keys: SectionKey[]) {
  download(
    kind.value === "pdf" ? "export_pdf" : "export_excel",
    keys.length === offered.value.length ? {} : { sections: keys.join(",") }
  );
}

function download(method: string, extra: Record<string, string> = {}) {
  const query = new URLSearchParams(
    Object.entries({ ...params.value, ...extra }).filter(
      (entry): entry is [string, string] => !!entry[1]
    )
  );
  window.open(
    `/api/method/helpdesk.api.project_report.${method}?${query}`,
    "_blank"
  );
}

// --- drill-downs: the projects, people or tasks behind a figure, in the side panel ---

interface Drill {
  title: string;
  subtitle?: string;
  metric?: Metric;
  lists: { title: string; rows: DrillRow[] }[];
  /** a PDF of just this project or person */
  download?: { label: string; params: Record<string, string> };
}

const drillOpen = ref(false);
const drill = shallowRef<Drill | null>(null);
function show(next: Drill) {
  drill.value = next;
  drillOpen.value = true;
}

const money = (amount: number | null) =>
  moneyText(amount, data.value?.currency ?? null);

function projectRows(
  projects: ProjectRow[],
  value: (p: ProjectRow) => string = (p) => STATE[p.state].label,
  tone: (p: ProjectRow) => Tone = (p) => STATE[p.state].tone
): DrillRow[] {
  return projects.map((p) => ({
    key: p.project,
    title: p.project_name,
    meta:
      p.attention.join(" · ") ||
      [p.customer, p.manager_name].filter(Boolean).join(" · ") ||
      __("No client"),
    value: value(p),
    tone: tone(p),
  }));
}

const count = (n: number, tag: string, rule: string): Metric => ({
  value: String(n),
  tag,
  rule,
});

function openList(
  title: string,
  metric: Metric,
  listTitle: string,
  rows: DrillRow[]
) {
  const d = data.value!;
  show({
    title,
    subtitle: rangeText(d.from_date, d.to_date),
    metric,
    lists: [{ title: listTitle, rows }],
  });
}

// what each card opens: the rule in words, which projects, and the figure beside each
interface ProjectsDrill {
  title: string;
  rule: string;
  pick: (p: ProjectRow) => boolean;
  value?: (p: ProjectRow) => string;
  tone?: Tone;
  /** the card's own number, when it isn't how many projects there are */
  figure?: (d: ProjectReport) => { value: string; tag?: string };
  /** the largest first */
  size?: (p: ProjectRow) => number;
}
const dueIn = (p: ProjectRow, first: number, last: number) =>
  p.days_left != null && p.days_left >= first && p.days_left <= last;
const progress = (p: ProjectRow) =>
  p.days_late
    ? __("{0} days late", String(p.days_late))
    : pctText(p.completion_pct);
const left = (p: ProjectRow) => __("{0} days left", String(p.days_left));
const tasksOf =
  (key: keyof ProjectRow["tasks"], label: string) => (p: ProjectRow) =>
    `${p.tasks[key]} ${label}`;
const contract = (p: ProjectRow) =>
  p.amc_group ? AMC_GROUP[p.amc_group].label : "";
const hoursOfEstimate = (p: ProjectRow) =>
  __("{0} of {1} h", hoursText(p.actual_hours), hoursText(p.estimated_hours));

/** A Payments card: the projects with that money, the most first. */
const moneyDrill = (
  title: string,
  rule: string,
  amount: (p: ProjectRow) => number | null,
  total: (pay: ProjectReport["payments"]) => number,
  tone?: Tone
): ProjectsDrill => ({
  title,
  rule,
  pick: (p) => !!amount(p),
  value: (p) => money(amount(p)),
  tone,
  figure: (d) => ({ value: money(total(d.payments)) }),
  size: (p) => amount(p) ?? 0,
});
const phaseDrill = (phase: Phase, rule: string): ProjectsDrill => ({
  title: PHASE[phase].label,
  rule,
  pick: (p) => p.delivery?.phase === phase,
  value: (p) =>
    p.delivery!.went_live
      ? __("live {0}", dateText(p.delivery!.went_live))
      : p.delivery!.go_live_planned
      ? __("go-live {0}", dateText(p.delivery!.go_live_planned))
      : __("no go-live date"),
  tone: PHASE[phase].tone,
});
const AMC_RUNNING = ["active", "in_90", "in_60", "in_30"];

type CardDrill =
  | SummaryDrill
  | AttentionDrill
  | Phase
  | FinanceDrill
  | AmcDrill;
const DRILLS: Record<CardDrill, ProjectsDrill> = {
  total: {
    title: __("Total projects"),
    rule: __("Every project you can see that matches the filters."),
    pick: () => true,
  },
  active: {
    title: STATE.active.label,
    rule: __("Open, within its dates, and work has started."),
    pick: (p) => p.state === "active",
  },
  pending: {
    title: STATE.pending.label,
    rule: __("Open, with no task done and no time logged yet."),
    pick: (p) => p.state === "pending",
  },
  delayed: {
    title: STATE.delayed.label,
    rule: __("Open and past its expected end date."),
    pick: (p) => p.state === "delayed",
    tone: "danger",
  },
  on_hold: {
    title: STATE.on_hold.label,
    rule: __("Set on hold by its lead."),
    pick: (p) => p.state === "on_hold",
  },
  completed: {
    title: STATE.completed.label,
    rule: __("Marked completed."),
    pick: (p) => p.state === "completed",
  },
  cancelled: {
    title: STATE.cancelled.label,
    rule: __("Marked cancelled."),
    pick: (p) => p.state === "cancelled",
  },
  due_7: {
    title: __("Due in 7 days"),
    rule: __("Open projects whose end date is today or in the next 7 days."),
    pick: (p) => dueIn(p, 0, 7),
    value: left,
    tone: "warning",
  },
  due_30: {
    title: __("Due in 8–30 days"),
    rule: __("Open projects whose end date is 8 to 30 days away."),
    pick: (p) => dueIn(p, 8, 30),
    value: left,
  },
  late_30: {
    title: __("Late by 1–30 days"),
    rule: __("Delayed projects, up to 30 days past the end date."),
    pick: (p) => p.days_late > 0 && p.days_late <= 30,
    tone: "danger",
  },
  late_over_30: {
    title: __("Late by over 30 days"),
    rule: __("Delayed projects, more than 30 days past the end date."),
    pick: (p) => p.days_late > 30,
    tone: "danger",
  },
  no_end_date: {
    title: __("No end date"),
    rule: __(
      "Open projects without an end date that aren't marked as ongoing."
    ),
    pick: (p) => isOpen(p) && !p.end && !p.ongoing,
  },
  done_still_open: {
    title: __("Tasks done, still open"),
    rule: __("Every task is done and the project is still open: close it."),
    pick: (p) => isOpen(p) && p.completion_pct === 100,
    tone: "success",
  },
  attention: {
    title: __("Projects needing attention"),
    rule: __(
      "Open projects past their end date, with an overdue payment, several overdue tasks, or well over their estimated hours, and projects whose AMC has expired."
    ),
    pick: (p) => !!p.attention.length,
    value: (p) => STATE[p.state].label,
    tone: "danger",
  },
  with_overdue_tasks: {
    title: __("With overdue tasks"),
    rule: __("Projects with tasks past their due date and not done."),
    pick: (p) => !!p.tasks.overdue,
    value: tasksOf("overdue", __("overdue")),
    tone: "danger",
  },
  over_estimate: {
    title: __("Over estimated hours"),
    rule: __("More hours logged on the project than its tasks' estimates."),
    pick: (p) => p.over_estimate_pct != null,
    value: hoursOfEstimate,
    tone: "warning",
  },
  against_estimate: {
    title: __("Hours against estimate"),
    rule: __(
      "All the hours logged on the projects that have an estimate, against those estimates. Hours on a task without an estimate count too, so estimate every task."
    ),
    pick: (p) => !!p.estimated_hours,
    value: hoursOfEstimate,
    figure: ({ summary: { over_estimate_pct: over } }) => ({
      value: over == null ? "—" : `${over > 0 ? "+" : ""}${over}%`,
    }),
    size: (p) => p.actual_hours - p.estimated_hours,
  },
  open_completion: {
    title: __("Average completion"),
    rule: __(
      "The average share of tasks done on the open projects that have tasks, the least complete first."
    ),
    pick: (p) => isOpen(p) && p.completion_pct != null,
    value: (p) => pctText(p.completion_pct),
    figure: (d) => ({ value: pctText(d.summary.open_completion_pct) }),
    size: (p) => -p.completion_pct!,
  },
  implementation: phaseDrill(
    "implementation",
    __("Being built: UAT hasn't started.")
  ),
  uat: phaseDrill(
    "uat",
    __("The customer is testing: UAT has started and isn't signed off.")
  ),
  go_live_pending: phaseDrill(
    "go_live_pending",
    __("UAT is signed off and the project isn't live yet.")
  ),
  live: phaseDrill("live", __("Went live.")),
  pay_quoted: moneyDrill(
    __("Quotation total"),
    __("The quotations of the projects, from the ERP site."),
    (p) => p.amount,
    (pay) => pay.amount
  ),
  pay_received: moneyDrill(
    __("Received"),
    __("What came in on the projects' invoices."),
    (p) => p.received,
    (pay) => pay.received,
    "success"
  ),
  pay_overdue: moneyDrill(
    __("Overdue"),
    __("Invoiced, unpaid and past the due date."),
    (p) => p.overdue_amount,
    (pay) => pay.overdue,
    "danger"
  ),
  pay_due: moneyDrill(
    __("Due"),
    __("Invoiced and unpaid, not past the due date."),
    dueNow,
    (pay) => pay.due,
    "warning"
  ),
  pay_not_due: moneyDrill(
    __("Not due yet"),
    __("The part of the quotations still to invoice."),
    (p) => p.to_invoice,
    (pay) => pay.not_due
  ),
  pay_balance: moneyDrill(
    __("Balance to collect"),
    __("Invoiced and unpaid, and not invoiced yet."),
    (p) => p.pending_amount,
    (pay) => pay.pending
  ),
  no_lead: {
    title: __("No project lead"),
    rule: __("Projects without a lead: name one for each."),
    pick: (p) => !p.manager,
    value: (p) => STATE[p.state].label,
  },
  overdue_payments: {
    title: __("Payment overdue"),
    rule: __("Projects with an invoice still owed past its due date."),
    pick: (p) => !!p.overdue_amount,
    value: (p) => money(p.overdue_amount),
    tone: "danger",
    figure: (d) =>
      d.payments.linked
        ? {
            value: String(d.payments.overdue_projects),
            tag: __("projects"),
          }
        : { value: __("No data") },
  },
  with_tasks: {
    title: __("Tasks by project"),
    rule: __("Projects with tasks, and how many of them are done."),
    pick: (p) => !!p.tasks.total,
    value: (p) =>
      __("{0} of {1} done", String(p.tasks.completed), String(p.tasks.total)),
  },
  with_pending_tasks: {
    title: __("Pending tasks by project"),
    rule: __("Projects with tasks not done yet, overdue ones included."),
    pick: (p) => !!p.tasks.pending,
    value: tasksOf("pending", __("pending")),
  },
  estimated: {
    title: __("Estimated hours by project"),
    rule: __("Projects whose tasks have estimated hours."),
    pick: (p) => !!p.estimated_hours,
    value: (p) => __("{0} h", hoursText(p.estimated_hours)),
  },
  with_hours: {
    title: __("Actual hours by project"),
    rule: __("Projects with time logged on them, over the whole project."),
    pick: (p) => !!p.actual_hours,
    value: (p) => __("{0} h", hoursText(p.actual_hours)),
  },
  under_amc: {
    title: __("Under AMC"),
    rule: __("Projects under AMC, whether a contract is running or not."),
    pick: (p) => !!p.amc_group,
    value: contract,
  },
  active_amc: {
    title: __("Active AMC contracts"),
    rule: __("Projects with an Active AMC contract whose dates include today."),
    pick: (p) => AMC_RUNNING.includes(p.amc_group ?? ""),
    value: contract,
  },
  expiring: {
    title: __("AMC expiring in 90 days"),
    rule: __("Running contracts that end in the next 90 days."),
    pick: (p) => ["in_90", "in_60", "in_30"].includes(p.amc_group ?? ""),
    value: contract,
    tone: "warning",
  },
  amc_expired: {
    title: __("Expired AMC"),
    rule: __(
      "Projects whose AMC contracts have all ended: talk to the client about renewing."
    ),
    pick: (p) => p.amc_group === "expired",
    value: contract,
    tone: "danger",
  },
  no_contract: {
    title: __("Under AMC without a contract"),
    rule: __("Marked under AMC, with no contract running today."),
    pick: (p) => p.amc_group === "none",
    value: contract,
  },
};

function openDrill(what: CardDrill) {
  const d = data.value;
  if (!d) return;
  const view = DRILLS[what];
  const list = d.projects.filter(view.pick);
  const { size } = view;
  if (size) list.sort((a, b) => size(b) - size(a));
  openList(
    view.title,
    view.figure
      ? { ...view.figure(d), rule: view.rule }
      : count(list.length, __("projects"), view.rule),
    __("The projects"),
    projectRows(list, view.value ?? progress, () => view.tone ?? "neutral")
  );
}

/** The projects or people behind a decision. */
function openDecision(decision: Decision) {
  const d = data.value;
  if (!d) return;
  const projects = d.projects.filter((p) =>
    decision.projects.includes(p.project)
  );
  const people = d.people.filter((p) => decision.people.includes(p.user));
  const tasks = d.open_tasks.filter((t) =>
    t.users.some((user) => decision.people.includes(user))
  );
  show({
    title: decision.title,
    subtitle: decision.decision,
    metric: {
      value: String(
        people.length ? tasks.length : projects.length || d.projects.length
      ),
      tag: people.length ? __("open tasks") : __("projects"),
      rule: decision.text,
    },
    lists: [
      ...(projects.length
        ? [{ title: __("The projects"), rows: projectRows(projects, progress) }]
        : []),
      ...(people.length
        ? [
            {
              title: __("Their open tasks"),
              rows: tasks.map((t) => ({
                key: t.name,
                title: t.subject || t.name,
                meta: [t.project_name, __("due {0}", dateText(t.due))].join(
                  " · "
                ),
                value:
                  t.group === "overdue"
                    ? __("{0} days overdue", String(-(t.days_left ?? 0)))
                    : t.status,
                tone: (t.group === "overdue" ? "danger" : "neutral") as Tone,
              })),
            },
          ]
        : []),
    ],
  });
}

const entries = createResource({
  url: "helpdesk.api.project_report.get_time_entries",
  onError: (error: unknown) =>
    toast.error(errorText(error, __("Couldn't load the time entries."))),
});

/** The time entries behind a cell or a row of the timesheet matrix. */
async function openEntries({ project, member }: EntriesDrill) {
  const d = data.value;
  if (!d) return;
  const sheet = d.timesheets.rows.find((r) => (r.project ?? "") === project);
  const person = d.people.find((p) => p.user === member);
  let found: TimeEntry[];
  try {
    found = await entries.submit({
      from_date: d.from_date,
      to_date: d.to_date,
      project,
      member,
    });
  } catch {
    return;
  }
  // narrowed to a member or a department, the matrix counts only its people
  const rows = found.filter((e) => d.timesheets.people.includes(e.user));
  openList(
    [sheet?.project_name ?? __("No project"), person?.name]
      .filter(Boolean)
      .join(" · "),
    {
      value: hoursText(rows.reduce((sum, e) => sum + e.hours, 0)),
      tag: __("hours"),
      rule: __("Time logged in the timesheets in the chosen dates."),
    },
    __("Time entries"),
    rows.map((e) => ({
      key: e.name,
      title: e.task || e.note || __("No task"),
      meta: [
        dateText(e.day),
        person ? "" : e.name_of_person,
        e.task ? e.note : "",
      ]
        .filter(Boolean)
        .join(" · "),
      value: __("{0} h", hoursText(e.hours)),
      tone: "neutral",
    }))
  );
}

/** Planned and actual dates on the way to go-live. */
function deliveryFacts(p: ProjectRow): string[][] {
  const d = p.delivery;
  if (!d) return [];
  const planned = (plan: string | null, done: string | null) =>
    done
      ? __("done {0}, planned {1}", dateText(done), dateText(plan))
      : __("planned {0}", dateText(plan));
  return [
    [__("Phase"), PHASE[d.phase].label],
    [__("Implementation end"), dateText(d.implementation_end)],
    [__("UAT sign-off"), planned(d.uat_planned, d.uat_signed)],
    [__("Go-live"), planned(d.go_live_planned, d.went_live)],
  ];
}

function openProject(name: string) {
  const d = data.value;
  const p = d?.projects.find((x) => x.project === name);
  if (!d || !p) return;
  const facts = [
    [__("Status"), STATE[p.state].label],
    [__("Client"), p.customer || "—"],
    [__("Project lead"), p.manager_name || __("Not set")],
    [__("Project type"), p.project_type ? __(p.project_type) : __("Not set")],
    [__("Start"), dateText(p.start)],
    [
      __("Expected end"),
      p.ongoing
        ? __("Ongoing")
        : p.days_late
        ? __("{0}, {1} days late", dateText(p.end), String(p.days_late))
        : dateText(p.end),
    ],
    [
      __("Tasks"),
      __(
        "{0} done, {1} pending, {2} overdue",
        String(p.tasks.completed),
        String(p.tasks.pending),
        String(p.tasks.overdue)
      ),
    ],
    [
      __("Hours"),
      __(
        "{0} of {1} estimated",
        hoursText(p.actual_hours),
        p.estimated_hours ? hoursText(p.estimated_hours) : "—"
      ),
    ],
    [__("Hours in range"), hoursText(p.range_hours)],
    ...deliveryFacts(p),
    ...(p.amc_group
      ? [
          [
            __("AMC"),
            [contract(p), p.amc?.contract_name, amcNote(p)]
              .filter(Boolean)
              .join(" · "),
          ],
        ]
      : []),
    ...(p.payment_status
      ? [
          [__("Quotation amount"), money(p.amount)],
          [__("Received"), money(p.received)],
          [__("Pending"), money(p.pending_amount)],
          [__("Overdue"), money(p.overdue_amount)],
          [__("Payment status"), PAYMENT[p.payment_status].label],
          [__("Next due"), dateText(p.next_due)],
        ]
      : [[__("Payments"), __("No payment data")]]),
  ].map(([label, value]) => ({ label, value }));
  show({
    title: p.project_name,
    subtitle: [p.customer, rangeText(d.from_date, d.to_date)]
      .filter(Boolean)
      .join(" · "),
    metric: {
      value: pctText(p.completion_pct),
      tag: __("complete"),
      rule: p.attention.length
        ? __("Needs attention: {0}.", p.attention.join(", "))
        : __("Share of its tasks that are done."),
      facts,
    },
    download: {
      label: __("Download this project's report"),
      params: { project: p.project },
    },
    lists: [
      {
        title: __("The people on it"),
        rows: p.contributions.map((c) => ({
          key: c.user,
          title: c.name,
          meta: [
            c.role ? __(c.role) : "",
            __("{0} of {1} tasks done", String(c.completed), String(c.tasks)),
            c.overdue ? __("{0} overdue", String(c.overdue)) : "",
            __("{0} h in the chosen dates", hoursText(c.range_hours)),
          ]
            .filter(Boolean)
            .join(" · "),
          value: __("{0} h", hoursText(c.hours)),
          tone: "neutral" as Tone,
        })),
      },
      { title: __("Overdue tasks"), rows: taskRows(p.overdue_tasks) },
      ...(p.terms.length
        ? [
            {
              title: __("Payment terms"),
              rows: p.terms.map((t) => ({
                key: t.term,
                title: t.term,
                meta: __("{0} received", money(t.received)),
                value: money(t.amount),
                tone: (t.state === "overdue"
                  ? "danger"
                  : t.state === "received"
                  ? "success"
                  : "neutral") as Tone,
              })),
            },
          ]
        : []),
      ...(p.invoices.length
        ? [
            {
              title: __("Invoices"),
              rows: p.invoices.map((inv) => ({
                key: inv.name,
                title: inv.name,
                meta: __(
                  "{0} · due {1}",
                  money(inv.grand_total),
                  dateText(inv.due_date)
                ),
                value: inv.outstanding_amount
                  ? __("{0} owed", money(inv.outstanding_amount))
                  : __("Paid"),
                tone: (inv.outstanding_amount &&
                inv.due_date &&
                dayjs(inv.due_date).isBefore(dayjs(), "day")
                  ? "danger"
                  : inv.outstanding_amount
                  ? "neutral"
                  : "success") as Tone,
              })),
            },
          ]
        : []),
    ],
  });
}

const TASK_PICKS: Record<TaskPick, (t: TaskItem) => boolean> = {
  all: () => true,
  done: (t) => t.status === "Completed",
  pending: (t) => t.status !== "Completed",
  overdue: (t) => !!t.days_overdue,
  on_time: (t) => t.status === "Completed" && !t.late_by,
  late: (t) => !!t.late_by,
};

function openPerson({ user, tasks = "all", label }: PersonDrill) {
  const d = data.value;
  const p = d?.people.find((x) => x.user === user);
  if (!d || !p) return;
  const mine = d.tasks.filter(
    (t) => t.users.includes(user) && TASK_PICKS[tasks](t)
  );
  const facts = [
    [__("Projects"), String(p.projects)],
    [
      __("Tasks done"),
      __("{0} of {1}", String(p.completed), String(p.assigned)),
    ],
    [__("Pending"), String(p.pending)],
    [__("Overdue"), String(p.overdue)],
    [__("On time / late"), `${p.on_time} / ${p.late}`],
    [__("Hours logged"), hoursText(p.hours)],
    [
      __("Estimated vs actual"),
      __(
        "{0} h estimated, {1} h logged",
        hoursText(p.estimated_hours),
        hoursText(p.task_hours)
      ),
    ],
    [__("Overtime"), __("{0} h", hoursText(p.overtime))],
  ].map(([l, value]) => ({ label: l, value }));
  show({
    title: label ? __("{0}: {1}", p.name, label) : p.name,
    subtitle: [p.department || p.team, rangeText(d.from_date, d.to_date)]
      .filter(Boolean)
      .join(" · "),
    metric: {
      value: pctText(p.completion_pct),
      tag: __("of their tasks done"),
      rule: __(
        "Tasks due in the chosen dates, and the time they logged in them."
      ),
      facts,
    },
    download: {
      label: __("Download their performance report"),
      params: { member: p.user },
    },
    lists: [{ title: label ?? __("Their tasks"), rows: taskRows(mine) }],
  });
}
</script>
