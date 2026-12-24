<template>
  <div class="flex h-full flex-col">
    <LayoutHeader
      :title="__('HR monthly report')"
      :subtitle="
        __(
          'Every agent\'s tasks, time, leave and cost for a month or a date range, against the period before.'
        )
      "
    >
      <template #right-header>
        <Button
          size="md"
          :label="__('Download PDF')"
          :tooltip="
            filtered
              ? __('Download the report as filtered here, as a PDF')
              : __('Download this report as a PDF')
          "
          :disabled="!data"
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
          <div class="w-48">
            <FormControl
              v-model="department"
              type="select"
              size="md"
              :aria-label="__('Department')"
              :options="departmentOptions"
            />
          </div>
          <div class="w-56">
            <FormControl
              v-model="employee"
              type="select"
              size="md"
              :aria-label="__('Employee')"
              :options="employeeOptions"
            />
          </div>
          <Button
            v-if="filtered"
            size="md"
            variant="ghost"
            :label="__('Clear filters')"
            @click="clearFilters"
          />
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
          <p
            v-if="!data.erp.available"
            class="flex items-start gap-2 rounded-xl bg-info-soft px-4 py-3 text-p-sm text-info"
            role="status"
          >
            <LucideInfo class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {{
              __(
                "Tasks, timesheets and leave are the hub's. Departments, leave balances, attendance, salaries and project amounts come from the ERP site, which didn't answer: {0}",
                data.erp.reason ?? ""
              )
            }}
          </p>
          <HrOverviewSection
            v-if="shows('overview')"
            :report="data"
            @drill="openOverview"
          />
          <HrPeopleSection
            v-if="shows('people')"
            :people="data.people"
            @drill="openPerson"
          />
          <HrLeaveSection
            v-if="shows('leave')"
            :rows="data.leaves"
            :erp="data.erp"
          />
          <HrTimelinessSection
            v-if="shows('timeliness')"
            :summary="data.summary"
            :timeliness="data.timeliness"
            @drill="openOverview"
            @review="openReview"
          />
          <HrMetricsSection
            v-if="shows('metrics')"
            :report="data"
            @drill="openPerson"
            @review="openReview"
          />
          <HrReviewSection
            v-if="shows('review')"
            :review="data.review"
            :label="data.label"
            :previous-label="data.previous_label"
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
        drill?.metric
          ? metricSummary(drill.title, drill.subtitle, drill.metric)
          : undefined
      "
    >
      <div v-if="drill" class="flex flex-col gap-6">
        <DrillSummary v-if="drill.metric" :metric="drill.metric" />
        <section v-if="drill.rows.length || !drill.metric">
          <h3 class="mb-1 text-sm font-semibold text-ink-gray-8">
            {{ drill.listTitle ?? __("Details") }}
          </h3>
          <DrillList :rows="drill.rows" />
        </section>
      </div>
    </SlideOver>
  </div>
</template>

<script setup lang="ts">
import DrillList from "@/components/DrillList.vue";
import DrillSummary from "@/components/DrillSummary.vue";
import {
  metricSummary,
  previousLine,
  type DrillRow,
  type Metric,
} from "@/components/drill";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SlideOver from "@/components/SlideOver.vue";
import type { Tone } from "@/components/tone";
import ViewTabs from "@/components/ViewTabs.vue";
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, dayjs, FormControl } from "frappe-ui";
import { computed, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFileText from "~icons/lucide/file-text";
import LucideInfo from "~icons/lucide/info";
import HrLeaveSection from "./hr/HrLeaveSection.vue";
import HrMetricsSection from "./hr/HrMetricsSection.vue";
import HrOverviewSection, {
  type OverviewDrill,
} from "./hr/HrOverviewSection.vue";
import HrPeopleSection from "./hr/HrPeopleSection.vue";
import HrReviewSection from "./hr/HrReviewSection.vue";
import HrTimelinessSection from "./hr/HrTimelinessSection.vue";
import {
  AFFORDABILITY,
  LEVEL_LABELS,
  LEVEL_TONES,
  monthLabel,
  moneyText,
  numberText,
  pctText,
  taskRows,
  type Drill,
  type HrReport,
  type Person,
  type ProjectRow,
  type ReviewDrill,
  customPeriod,
} from "./hr/hrReport";

const SECTIONS = [
  "all",
  "overview",
  "people",
  "leave",
  "timeliness",
  "metrics",
  "review",
] as const;
type Section = typeof SECTIONS[number];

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

// "" is everyone: a select can't hold null
const department = ref(String(route.query.department ?? ""));
const employee = ref(String(route.query.employee ?? ""));
const filtered = computed(() => Boolean(department.value || employee.value));

/** The period and filters the page and the PDF share, so the download matches the
 * screen. */
function filterParams() {
  return {
    ...(month.value === CUSTOM
      ? { from_date: customFrom.value, to_date: customTo.value }
      : { month: month.value }),
    ...(department.value ? { department: department.value } : {}),
    ...(employee.value ? { employee: employee.value } : {}),
  };
}

const report = createResource({
  url: "helpdesk.api.hr_report.get_report",
  makeParams: filterParams,
  auto: true,
});
const data = computed(() => report.data as HrReport | undefined);
watch(data, (d) => (customPeriod.value = Boolean(d?.custom)));

watch([month, customFrom, customTo, section, department, employee], () => {
  router.replace({
    query: {
      month: month.value,
      ...(month.value === CUSTOM
        ? { from: customFrom.value, to: customTo.value }
        : {}),
      ...(department.value ? { department: department.value } : {}),
      ...(employee.value ? { employee: employee.value } : {}),
      section: section.value,
    },
  });
});
watch([month, customFrom, customTo, department, employee], () => {
  if (month.value !== CUSTOM || rangeReady.value) report.reload();
});

// a person outside the picked department would leave the report empty
watch(department, (picked) => {
  const person = data.value?.filters.employees.find(
    (e) => e.value === employee.value
  );
  if (picked && person && person.department !== picked) employee.value = "";
});

function clearFilters() {
  department.value = "";
  employee.value = "";
}

const departmentOptions = computed(() => [
  { label: __("All departments"), value: "" },
  ...(data.value?.filters.departments ?? []).map((d) => ({
    label: d,
    value: d,
  })),
]);

const employeeOptions = computed(() => [
  { label: __("All employees"), value: "" },
  ...(data.value?.filters.employees ?? [])
    .filter((e) => !department.value || e.department === department.value)
    .map(({ label, value }) => ({ label, value })),
]);

const monthOptions = computed(() => [
  ...(data.value?.months ?? (month.value === CUSTOM ? [] : [month.value])).map(
    (m) => ({ label: monthLabel(m), value: m })
  ),
  { label: __("Custom dates"), value: CUSTOM },
]);

const sectionOptions = computed(() => [
  { value: "all", label: __("All sections") },
  { value: "overview", label: __("Overview") },
  {
    value: "people",
    label: __("Employees"),
    count: data.value?.people.length ?? null,
  },
  {
    value: "leave",
    label: __("Leave"),
    count: data.value?.leaves.length ?? null,
  },
  { value: "timeliness", label: __("Timeliness") },
  { value: "metrics", label: __("Metrics") },
  { value: "review", label: __("Review") },
]);

const shows = (key: Exclude<Section, "all">) =>
  section.value === "all" || section.value === key;

// --- drill-downs: the rows behind a number, in the side panel ---

const drillOpen = ref(false);
const drill = shallowRef<Drill | null>(null);

function show(next: Drill) {
  drill.value = next;
  drillOpen.value = true;
}

function personRows(
  people: Person[],
  value: (p: Person) => string,
  tone: (p: Person) => Tone = () => "neutral"
): DrillRow[] {
  return people.map((p) => ({
    key: p.user,
    title: p.name,
    meta:
      [p.department || p.team, p.designation].filter(Boolean).join(" · ") ||
      __("No department"),
    value: value(p),
    tone: tone(p),
  }));
}

/** The panel's top: the figure, what it counts and last month. */
function metric(
  now: number | null,
  before: number | null,
  rule: string,
  options: { percent?: boolean; tag?: string } = {}
): Metric {
  const text = (v: number | null) =>
    options.percent ? pctText(v) : numberText(v);
  return {
    value: text(now),
    tag: options.tag,
    rule,
    previous: previousLine(
      now,
      before,
      (v) => text(v),
      data.value?.custom ? data.value.previous_label : undefined
    ),
  };
}

function openOverview(what: OverviewDrill) {
  const d = data.value;
  if (!d) return;
  const s = d.summary;
  const p = d.previous;
  const byDesc = (key: (p: Person) => number | null) =>
    [...d.people].sort((a, b) => (key(b) ?? -1) - (key(a) ?? -1));
  const allTasks = () => [
    ...d.timeliness.overdue,
    ...d.timeliness.late,
    ...d.timeliness.on_time,
  ];
  const views: Record<OverviewDrill, () => Drill> = {
    people: () => ({
      title: __("Total employees"),
      metric: metric(
        s.employees,
        p.employees,
        s.employees == null
          ? __(
              "Counted from active Employee records, which come from the ERP site. It didn't answer: {0}",
              d.erp.reason ?? ""
            )
          : d.erp.employees_from === "erp"
          ? __("Active Employee records on the ERP site.")
          : __("Active Employee records on the hub."),
        { tag: s.employees == null ? undefined : __("people") }
      ),
      listTitle:
        s.employees == null ? __("Active agents meanwhile") : __("The people"),
      rows: personRows(d.people, (x) => __("{0} tasks", String(x.assigned))),
    }),
    assigned: () => ({
      title: __("Tasks assigned"),
      metric: metric(
        s.assigned,
        p.assigned,
        __("Tasks due in this period that someone was given."),
        { tag: __("tasks") }
      ),
      listTitle: __("Tasks with a result"),
      rows: taskRows(allTasks()),
    }),
    on_time: () => ({
      title: __("Tasks completed"),
      metric: metric(
        s.completed,
        p.completed,
        __("Tasks due in this period that are marked done."),
        { tag: __("done, {0} on time", String(s.on_time)) }
      ),
      listTitle: __("Done on time"),
      rows: taskRows(d.timeliness.on_time),
    }),
    late: () => ({
      title: __("Completed late"),
      metric: metric(
        s.late,
        p.late,
        __("Tasks that were done, but after their due date."),
        { tag: __("tasks") }
      ),
      listTitle: __("The late tasks"),
      rows: taskRows(d.timeliness.late),
    }),
    overdue: () => ({
      title: __("Overdue"),
      metric: metric(
        s.overdue,
        p.overdue,
        __(
          "Tasks not done and past their due date as the period ended (today while it runs)."
        ),
        { tag: __("tasks") }
      ),
      listTitle: __("The overdue tasks"),
      rows: taskRows(d.timeliness.overdue),
    }),
    timely: () => ({
      title: __("Timely completion"),
      metric: metric(
        s.timely_pct,
        p.timely_pct,
        __(
          "Of the tasks finished in this period, how many were finished by their due date."
        ),
        {
          percent: true,
          tag: __("{0} on time, {1} late", String(s.on_time), String(s.late)),
        }
      ),
      listTitle: __("The finished tasks"),
      rows: taskRows([...d.timeliness.late, ...d.timeliness.on_time]),
    }),
    hours: () => ({
      title: __("Timesheet hours"),
      metric: metric(
        s.hours,
        p.hours,
        __("Time logged in timesheets in this period."),
        { tag: __("hours") }
      ),
      listTitle: __("Hours per person"),
      rows: personRows(
        byDesc((x) => x.hours).filter((x) => x.hours),
        (x) => __("{0} h", String(x.hours))
      ),
    }),
    billable: () => ({
      title: __("Billable hours"),
      metric: metric(
        s.billable_pct,
        p.billable_pct,
        __("How much of the logged time can be billed to a client."),
        { percent: true }
      ),
      listTitle: __("Billable hours per person"),
      rows: personRows(
        byDesc((x) => x.billable_hours).filter((x) => x.hours),
        (x) => __("{0} of {1} h", String(x.billable_hours), String(x.hours))
      ),
    }),
    leave: () => ({
      title: __("Leave taken"),
      metric: metric(
        s.leave_days,
        p.leave_days,
        __(
          "Days of approved leave on working days. A half day counts as half."
        ),
        { tag: __("days, {0} people", String(d.leaves.length)) }
      ),
      listTitle: __("Who was on leave"),
      rows: d.leaves.map((row) => ({
        key: row.user,
        title: row.name,
        meta: row.leaves
          .map((l) => `${l.leave_type || __("Leave")} ${l.days}`)
          .join(" · "),
        value: __("{0} days", String(row.days)),
        tone: "neutral" as Tone,
      })),
    }),
    score: () => ({
      title: __("Performance level"),
      metric: metric(
        s.score,
        p.score,
        __(
          "A mark out of 100 for the team: how much work got done, how much was on time, and whether timesheets were filled in."
        ),
        { tag: s.level ? LEVEL_LABELS[s.level] ?? s.level : undefined }
      ),
      listTitle: __("Each person's mark"),
      rows: personRows(
        byDesc((x) => x.score).filter((x) => x.score != null),
        (x) => `${LEVEL_LABELS[x.level ?? ""] ?? ""} ${x.score}`,
        (x) => LEVEL_TONES[x.level ?? ""] ?? "neutral"
      ),
    }),
  };
  show({ subtitle: d.label, ...views[what]() });
}

/** A review row: the same panel as its tile where there is one, else its own list. */
function openReview(what: ReviewDrill) {
  const d = data.value;
  if (!d) return;
  const shared: Partial<Record<ReviewDrill, OverviewDrill>> = {
    score: "score",
    leave: "leave",
    assigned: "assigned",
    late: "late",
    overdue: "overdue",
    timely: "timely",
    hours: "hours",
  };
  if (shared[what]) return openOverview(shared[what]!);

  const s = d.summary;
  const p = d.previous;
  const rated = d.people.filter((x) => x.score != null);
  const byDesc = (list: Person[], key: (p: Person) => number | null) =>
    [...list].sort((a, b) => (key(b) ?? -1) - (key(a) ?? -1));
  const marks = (list: Person[]) =>
    personRows(
      byDesc(list, (x) => x.score),
      (x) => `${LEVEL_LABELS[x.level ?? ""] ?? ""} ${x.score}`,
      (x) => LEVEL_TONES[x.level ?? ""] ?? "neutral"
    );
  const costed = d.projects.filter((x) => x.cost_ratio != null);
  const noCosts = !costed.length
    ? d.erp.available
      ? __("Project costs need salary access on the ERP site.")
      : __("Project costs need the ERP site: {0}", d.erp.reason ?? "")
    : undefined;
  const byStatus = (status: ProjectRow["status_label"]) =>
    costed.filter((x) => x.status_label === status);
  const count = (n: number, tag: string, rule: string): Metric => ({
    value: numberText(n),
    tag,
    rule,
  });

  const views: Record<string, () => Drill> = {
    rated: () => ({
      title: __("People with work"),
      metric: count(
        rated.length,
        __("people"),
        __(
          "People who had tasks due or logged time in this period, so they could be given a mark."
        )
      ),
      listTitle: __("Each person's mark"),
      rows: marks(rated),
    }),
    good: () => {
      const good = rated.filter((x) => (x.score ?? 0) >= 75);
      return {
        title: __("Rated Good or Excellent"),
        metric: count(
          good.length,
          __("of {0} people", String(rated.length)),
          __("People whose mark in this period is 75 or more out of 100.")
        ),
        listTitle: __("The people"),
        rows: marks(good),
      };
    },
    completed: () => ({
      title: __("Completed"),
      metric: metric(
        s.completed,
        p.completed,
        __("Tasks due in this period that are marked done, on time or late."),
        {
          tag: __("{0} on time, {1} late", String(s.on_time), String(s.late)),
        }
      ),
      listTitle: __("The finished tasks"),
      rows: taskRows([...d.timeliness.late, ...d.timeliness.on_time]),
    }),
    rework: () => ({
      title: __("Had to be redone"),
      metric: metric(
        s.rework_pct,
        p.rework_pct,
        __("Of the finished tasks, how many were sent back to be done again."),
        { percent: true }
      ),
      listTitle: __("People with work sent back"),
      rows: personRows(
        byDesc(
          d.people.filter((x) => x.reworked),
          (x) => x.reworked
        ),
        (x) => __("{0} tasks", String(x.reworked)),
        () => "warning"
      ),
    }),
    projects: () => ({
      title: __("Projects worked on"),
      metric: count(
        d.projects.length,
        __("projects"),
        __("Projects someone logged time on in this period.")
      ),
      listTitle: __("The projects"),
      rows: projectRows(d.projects),
    }),
    costed: () => ({
      title: __("Projects with costs"),
      metric: count(
        costed.length,
        __("projects"),
        noCosts ??
          __(
            "Projects with both an amount and logged hours, so their cost can be set against what they earn."
          )
      ),
      listTitle: __("The projects"),
      rows: projectRows(costed),
    }),
    healthy: () => ({
      title: __("Healthy projects"),
      metric: count(
        byStatus("healthy").length,
        __("projects"),
        noCosts ??
          __(
            "The team's time cost 70% or less of what the project earned in this period."
          )
      ),
      listTitle: __("The projects"),
      rows: projectRows(byStatus("healthy")),
    }),
    tight: () => ({
      title: __("Tight projects"),
      metric: count(
        byStatus("tight").length,
        __("projects"),
        noCosts ??
          __(
            "The team's time cost between 70% and 100% of what the project earned in this period."
          )
      ),
      listTitle: __("The projects"),
      rows: projectRows(byStatus("tight")),
    }),
    loss: () => ({
      title: __("Projects at a loss"),
      metric: count(
        byStatus("loss").length,
        __("projects"),
        noCosts ??
          __(
            "The team's time cost more than the project earned in this period."
          )
      ),
      listTitle: __("The projects"),
      rows: projectRows(byStatus("loss")),
    }),
    utilization: () => ({
      title: __("Available hours used"),
      metric: metric(
        s.utilization_pct,
        p.utilization_pct,
        __(
          "Hours logged against the hours each person could work in this period, leave taken off."
        ),
        { percent: true }
      ),
      listTitle: __("Per person"),
      rows: personRows(
        byDesc(d.people, (x) => x.utilization_pct),
        (x) =>
          __(
            "{0} · {1} of {2} h",
            pctText(x.utilization_pct),
            String(x.hours),
            String(x.available_hours)
          )
      ),
    }),
    compliance: () => ({
      title: __("Timesheet compliance"),
      metric: metric(
        s.compliance_pct,
        p.compliance_pct,
        __("Working days with a timesheet, out of each person's working days."),
        { percent: true }
      ),
      listTitle: __("Per person"),
      rows: personRows(
        [...d.people]
          .filter((x) => x.compliance_pct != null)
          .sort((a, b) => (a.compliance_pct ?? 0) - (b.compliance_pct ?? 0)),
        (x) => pctText(x.compliance_pct),
        (x) => ((x.compliance_pct ?? 0) < 50 ? "warning" : "neutral")
      ),
    }),
    overtime: () => ({
      title: __("Overtime hours"),
      metric: metric(
        s.overtime,
        p.overtime,
        __("Time logged past the length of the work day."),
        { tag: __("hours") }
      ),
      listTitle: __("Per person"),
      rows: personRows(
        byDesc(
          d.people.filter((x) => x.overtime),
          (x) => x.overtime
        ),
        (x) => __("{0} h", String(x.overtime))
      ),
    }),
    heavy: () => {
      const heavy = d.people.filter((x) => x.workload === "high");
      return {
        title: __("People with a heavy load"),
        metric: count(
          heavy.length,
          __("people"),
          __(
            "People given at least one and a half times the team's average number of tasks."
          )
        ),
        listTitle: __("The people"),
        rows: personRows(
          byDesc(heavy, (x) => x.assigned),
          (x) => __("{0} tasks", String(x.assigned)),
          () => "warning"
        ),
      };
    },
  };
  show({ subtitle: d.label, ...views[what]() });
}

function projectRows(projects: ProjectRow[]): DrillRow[] {
  const d = data.value!;
  return projects.map((x) => {
    const status = x.status_label ? AFFORDABILITY[x.status_label] : null;
    return {
      key: x.project,
      title: x.project_name,
      meta: [x.customer, __("{0} h in this period", String(x.month_hours))]
        .filter(Boolean)
        .join(" · "),
      value:
        x.cost != null
          ? [moneyText(x.cost, d.currency), status?.label]
              .filter(Boolean)
              .join(" · ")
          : __("{0} h", String(x.month_hours)),
      tone: status?.tone ?? "neutral",
    };
  });
}

function openPerson(user: string) {
  const d = data.value;
  const p = d?.people.find((x) => x.user === user);
  if (!d || !p) return;
  const mine = (list: HrReport["timeliness"]["overdue"]) =>
    list.filter((t) => t.users.includes(user));
  const facts = [
    [__("Tasks done"), `${p.completed} of ${p.assigned}`],
    [__("On time"), pctText(p.timely_pct)],
    [__("Late"), numberText(p.late)],
    [__("Overdue"), numberText(p.overdue)],
    [__("Hours logged"), numberText(p.hours)],
    [__("Days with a timesheet"), pctText(p.compliance_pct)],
    [__("Leave"), __("{0} days", String(p.leave_days))],
    ...(p.salary != null
      ? [
          [__("Salary"), moneyText(p.salary, d.currency)],
          [__("Value of their work"), moneyText(p.work_value, d.currency)],
        ]
      : []),
  ].map(([label, value]) => ({ label, value }));
  show({
    title: p.name,
    subtitle: [
      [p.department || p.team, p.designation].filter(Boolean).join(" · "),
      d.label,
    ]
      .filter(Boolean)
      .join(" · "),
    metric: {
      value: p.score == null ? "—" : `${p.score} / 100`,
      tag: p.level
        ? LEVEL_LABELS[p.level] ?? p.level
        : __("nothing to rate yet"),
      rule: __(
        "Their mark: how much of their work got done, how much was on time, and whether they filled in timesheets."
      ),
      facts,
    },
    listTitle: __("Their tasks"),
    rows: taskRows([
      ...mine(d.timeliness.overdue),
      ...mine(d.timeliness.late),
      ...mine(d.timeliness.on_time),
    ]),
  });
}

function downloadPdf() {
  const params = new URLSearchParams(filterParams());
  window.open(
    `/api/method/helpdesk.api.hr_report.export_pdf?${params}`,
    "_blank"
  );
}
</script>
