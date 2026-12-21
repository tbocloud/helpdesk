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
            :tooltip="__('Download the report as an Excel workbook')"
            :disabled="!data"
            @click="download('export_excel')"
          >
            <template #prefix
              ><LucideSheet class="size-[18px]" aria-hidden="true"
            /></template>
          </Button>
          <Button
            size="md"
            :label="__('Download PDF')"
            :tooltip="__('Download the report as a PDF')"
            :disabled="!data"
            @click="download('export_pdf')"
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
          class="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6"
          aria-busy="true"
        >
          <div
            v-for="i in 12"
            :key="i"
            class="h-28 animate-pulse rounded-xl bg-surface-gray-3"
          />
          <div
            class="col-span-full h-72 animate-pulse rounded-xl bg-surface-gray-3"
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
            @drill="openSummary"
          />
          <ProjectListSection
            v-if="shows('projects')"
            :projects="data.projects"
            @drill="openProject"
          />
          <ProjectFinanceSection
            v-if="shows('finance')"
            :report="data"
            :projects="data.projects"
            @drill="openProject"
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
          <ProjectInsightsSection
            v-if="shows('insights')"
            :report="data"
            @drill="openInsight"
            @project="openProject"
          />
        </div>
      </div>
    </div>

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
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, reactive, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFileText from "~icons/lucide/file-text";
import LucideSheet from "~icons/lucide/sheet";
import { taskRows, type TaskItem } from "./hr/hrReport";
import ProjectFinanceSection from "./project/ProjectFinanceSection.vue";
import ProjectInsightsSection from "./project/ProjectInsightsSection.vue";
import ProjectListSection from "./project/ProjectListSection.vue";
import ProjectSummarySection, {
  type SummaryDrill,
} from "./project/ProjectSummarySection.vue";
import ProjectTeamSection, {
  type PersonDrill,
  type TaskPick,
} from "./project/ProjectTeamSection.vue";
import ProjectWorkloadSection from "./project/ProjectWorkloadSection.vue";
import {
  AMC,
  dateText,
  moneyText,
  PAYMENT,
  pctText,
  rangeText,
  STATE,
  STATES,
  type Filters,
  type InsightDrill,
  type ProjectReport,
  type ProjectRow,
  type TeamRow,
} from "./project/projectReport";

const SECTIONS = [
  "all",
  "summary",
  "projects",
  "finance",
  "team",
  "workload",
  "insights",
] as const;
type Section = typeof SECTIONS[number];
type Period = "day" | "week" | "month" | "custom";
const FILTER_KEYS = [
  "status",
  "project",
  "customer",
  "member",
  "manager",
  "department",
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
const section = ref<Section>(
  SECTIONS.includes(query("section") as Section)
    ? (query("section") as Section)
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

watch([period, customFrom, customTo, section, () => ({ ...filters })], () => {
  router.replace({
    query: {
      period: period.value,
      ...(period.value === "custom"
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      section: section.value,
      ...Object.fromEntries(
        FILTER_KEYS.filter((k) => filters[k]).map((k) => [k, filters[k]])
      ),
    },
  });
});
watch(params, (next, before) => {
  if (JSON.stringify(next) === JSON.stringify(before)) return;
  if (isDate(next.from_date) && isDate(next.to_date)) report.reload();
});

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
      label: __("Project manager"),
      options: [all(__("All managers")), ...(o?.managers ?? [])],
    },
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

const sectionOptions = computed(() => [
  { value: "all", label: __("All sections") },
  { value: "summary", label: __("Summary") },
  {
    value: "projects",
    label: __("Projects"),
    count: data.value?.projects.length ?? null,
  },
  { value: "finance", label: __("Payments") },
  {
    value: "team",
    label: __("Team"),
    count: data.value?.people.length ?? null,
  },
  { value: "workload", label: __("Workload") },
  { value: "insights", label: __("Insights") },
]);
const shows = (key: Exclude<Section, "all">) =>
  section.value === "all" || section.value === key;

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

function personRows(
  people: TeamRow[],
  value: (p: TeamRow) => string,
  tone: (p: TeamRow) => Tone = () => "neutral"
): DrillRow[] {
  return people.map((p) => ({
    key: p.user,
    title: p.name,
    meta: [p.department || p.team, p.designation].filter(Boolean).join(" · "),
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

function openSummary(what: SummaryDrill) {
  const d = data.value;
  if (!d) return;
  if (what === "attention") return openInsight("attention");
  if (what === "over_estimate") return openInsight("over_estimate");
  if (what === "overdue_payments") return openInsight("overdue_payments");
  if (what === "under_amc" || what === "amc_expired") return openAmc(what);
  const rules: Record<string, string> = {
    total: __("Every project you can see that matches the filters."),
    active: __("Open, within its dates, and work has started."),
    pending: __("Open, with no task done and no time logged yet."),
    delayed: __("Open and past its expected end date."),
    on_hold: __("Set on hold by its manager."),
    completed: __("Marked completed."),
    cancelled: __("Marked cancelled."),
  };
  const list =
    what === "total" ? d.projects : d.projects.filter((p) => p.state === what);
  openList(
    what === "total" ? __("Total projects") : STATE[what].label,
    count(list.length, __("projects"), rules[what]),
    __("The projects"),
    projectRows(
      list,
      (p) =>
        p.days_late
          ? __("{0} days late", String(p.days_late))
          : pctText(p.completion_pct),
      (p) => (p.days_late ? "danger" : "neutral")
    )
  );
}

/** When a project's AMC contract ends or ended; "—" without one. */
function amcEndText(p: ProjectRow) {
  const days = p.amc?.days_left;
  if (!p.amc?.end || days == null) return "—";
  if (days < 0)
    return __("ended {0}, {1} days ago", dateText(p.amc.end), String(-days));
  if (days === 0) return __("ends today, {0}", dateText(p.amc.end));
  return __("ends {0}, in {1} days", dateText(p.amc.end), String(days));
}

function openAmc(what: "under_amc" | "amc_expired") {
  const d = data.value!;
  const expired = what === "amc_expired";
  const list = d.projects
    .filter((p) => p.amc_status === (expired ? "AMC Expired" : "Under AMC"))
    .sort((a, b) => (a.amc?.end ?? "").localeCompare(b.amc?.end ?? ""));
  openList(
    expired ? __("AMC expired") : __("Under AMC"),
    count(
      list.length,
      __("projects"),
      expired
        ? __(
            "Projects whose AMC contracts have all ended: talk to the client about renewing."
          )
        : __("Projects with an AMC contract running now.")
    ),
    __("The projects"),
    list.map((p) => ({
      key: p.project,
      title: p.project_name,
      meta: [
        p.customer,
        p.amc?.contract_name ?? __("No AMC contract"),
        p.manager_name,
      ]
        .filter(Boolean)
        .join(" · "),
      value: amcEndText(p),
      tone: (expired
        ? "danger"
        : (p.amc?.days_left ?? Infinity) <= 7
        ? "warning"
        : "neutral") as Tone,
    }))
  );
}

function openProject(name: string) {
  const d = data.value;
  const p = d?.projects.find((x) => x.project === name);
  if (!d || !p) return;
  const facts = [
    [__("Status"), STATE[p.state].label],
    [__("Client"), p.customer || "—"],
    [__("Manager"), p.manager_name || "—"],
    [__("Start"), dateText(p.start)],
    [
      __("Expected end"),
      p.days_late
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
        String(p.actual_hours),
        String(p.estimated_hours || "—")
      ),
    ],
    [__("Hours in range"), String(p.range_hours)],
    ...(p.amc_status
      ? [
          [
            __("AMC"),
            [AMC[p.amc_status].label, p.amc?.contract_name, amcEndText(p)]
              .filter((x) => x && x !== "—")
              .join(" · "),
          ],
        ]
      : []),
    ...(d.erp.available
      ? [
          [__("Project amount"), money(p.amount)],
          [__("Received"), money(p.received)],
          [__("Outstanding"), money(p.outstanding)],
          [
            __("Payment status"),
            p.payment_status ? PAYMENT[p.payment_status].label : "—",
          ],
          [__("Next due"), dateText(p.next_due)],
        ]
      : []),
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
        title: __("Time each person gave it"),
        rows: p.contributions.map((c) => ({
          key: c.user,
          title: c.name,
          meta: __("{0} h in the chosen dates", String(c.range_hours)),
          value: __("{0} h", String(c.hours)),
          tone: "neutral" as Tone,
        })),
      },
      { title: __("Overdue tasks"), rows: taskRows(p.overdue_tasks) },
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
    [__("Tasks done"), `${p.completed} of ${p.assigned}`],
    [__("Pending"), String(p.pending)],
    [__("Overdue"), String(p.overdue)],
    [__("On time / late"), `${p.on_time} / ${p.late}`],
    [__("Hours logged"), String(p.hours)],
    [
      __("Estimated vs actual"),
      __(
        "{0} h estimated, {1} h logged",
        String(p.estimated_hours ?? "—"),
        String(p.task_hours)
      ),
    ],
    [__("Overtime"), __("{0} h", String(p.overtime))],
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

function openInsight(what: InsightDrill) {
  const d = data.value;
  if (!d) return;
  const open = d.projects.filter((p) =>
    ["active", "pending", "delayed"].includes(p.state)
  );
  const people = (users: string[]) =>
    users
      .map((u) => d.people.find((p) => p.user === u))
      .filter(Boolean) as TeamRow[];
  const done = d.tasks.filter(TASK_PICKS.done);
  const views: Record<InsightDrill, () => void> = {
    attention: () => {
      const list = d.projects.filter((p) => p.attention.length);
      openList(
        __("Projects needing attention now"),
        count(
          list.length,
          __("projects"),
          __(
            "Open projects past their end date, with an overdue payment, several overdue tasks, or well over their estimated hours, and projects whose AMC has expired."
          )
        ),
        __("The projects and why"),
        projectRows(
          list,
          (p) => STATE[p.state].label,
          () => "danger"
        )
      );
    },
    over_estimate: () => {
      const list = d.projects
        .filter((p) => p.over_estimate_pct)
        .sort(
          (a, b) => (b.over_estimate_pct ?? 0) - (a.over_estimate_pct ?? 0)
        );
      openList(
        __("Projects over their estimated hours"),
        count(
          list.length,
          __("projects"),
          __(
            "More hours logged on the project than its tasks were estimated at."
          )
        ),
        __("The projects"),
        projectRows(
          list,
          (p) =>
            __(
              "{0} of {1} h",
              String(p.actual_hours),
              String(p.estimated_hours)
            ),
          () => "warning"
        )
      );
    },
    overdue_tasks: () => {
      const list = open.filter((p) => p.tasks.overdue);
      openList(
        __("Projects with delayed deliverables"),
        count(
          list.length,
          __("projects"),
          __("Open projects with tasks past their due date and not done.")
        ),
        __("The projects"),
        projectRows(
          list,
          (p) => __("{0} overdue", String(p.tasks.overdue)),
          () => "danger"
        )
      );
    },
    delayed: () => openSummary("delayed"),
    overdue_payments: () => {
      const list = d.projects.filter((p) => p.overdue_amount);
      openList(
        __("Projects with overdue payments"),
        count(
          list.length,
          __("projects"),
          d.erp.available
            ? __("Projects with an invoice still owed past its due date.")
            : __(
                "Payments come from the ERP site, which didn't answer: {0}",
                d.erp.reason ?? ""
              )
        ),
        __("The projects"),
        projectRows(
          list,
          (p) => money(p.overdue_amount),
          () => "danger"
        )
      );
    },
    pending_payments: () => {
      const list = d.projects.filter((p) => p.outstanding);
      openList(
        __("Projects with payments pending"),
        count(
          list.length,
          __("projects"),
          d.erp.available
            ? __("Projects with an invoice not fully paid yet.")
            : __(
                "Payments come from the ERP site, which didn't answer: {0}",
                d.erp.reason ?? ""
              )
        ),
        __("The projects"),
        projectRows(list, (p) => money(p.outstanding))
      );
    },
    frequent_overdue: () =>
      openList(
        __("People with frequent overdue tasks"),
        count(
          d.workload.frequent_overdue.length,
          __("people"),
          __(
            "People with {0} or more tasks past their due date and not done.",
            String(d.thresholds.frequent_overdue)
          )
        ),
        __("The people"),
        personRows(
          people(d.workload.frequent_overdue),
          (p) => __("{0} overdue", String(p.overdue)),
          () => "danger"
        )
      ),
    overloaded: () =>
      openList(
        __("People who need work moved off them"),
        count(
          d.workload.overloaded.length,
          __("people"),
          __(
            "One and a half times the team's average number of tasks, or more hours than they have available."
          )
        ),
        __("The people"),
        personRows(
          people(d.workload.overloaded),
          (p) => __("{0} tasks", String(p.assigned)),
          () => "warning"
        )
      ),
    capacity: () =>
      openList(
        __("People with room for more"),
        count(
          d.workload.capacity.length,
          __("people"),
          __(
            "Half the team's average number of tasks or fewer, or time logged with no task due."
          )
        ),
        __("The people"),
        personRows(people(d.workload.capacity), (p) =>
          __("{0} tasks", String(p.assigned))
        )
      ),
    open: () =>
      openList(
        __("Open projects"),
        count(
          open.length,
          __("projects"),
          __(
            "Active, not started and delayed projects, with how far along each is."
          )
        ),
        __("The projects"),
        projectRows(
          [...open].sort(
            (a, b) => (a.completion_pct ?? -1) - (b.completion_pct ?? -1)
          ),
          (p) => pctText(p.completion_pct)
        )
      ),
    tasks_done: () =>
      openList(
        __("Tasks done"),
        count(
          done.length,
          __("of {0} tasks", String(d.tasks.length)),
          __("Tasks due in the chosen dates that are marked done.")
        ),
        __("The tasks"),
        taskRows(done)
      ),
    tasks_on_time: () => {
      const onTime = d.tasks.filter(TASK_PICKS.on_time);
      openList(
        __("Done on time"),
        count(onTime.length, __("tasks"), __("Tasks done by their due date.")),
        __("The tasks"),
        taskRows(onTime)
      );
    },
    hours: () =>
      openList(
        __("Hours logged"),
        count(
          Math.round(d.people.reduce((sum, p) => sum + p.hours, 0) * 10) / 10,
          __("hours"),
          __("Time logged in timesheets in the chosen dates.")
        ),
        __("Per person"),
        personRows(
          [...d.people]
            .filter((p) => p.hours)
            .sort((a, b) => b.hours - a.hours),
          (p) => __("{0} h", String(p.hours))
        )
      ),
  };
  views[what]();
}
</script>
