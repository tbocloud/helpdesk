/**
 * The HR monthly report: what helpdesk.api.hr_report returns
 * (docs/hr-monthly-report.md), and how its numbers are written on the page.
 */
import type { DrillRow, Metric } from "@/components/drill";
import type { Tone } from "@/components/tone";
import type { ReviewCard } from "../ReviewCards.vue";
import type { ReportSection } from "../reportSections";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { ref } from "vue";

export type SectionKey =
  | "overview"
  | "people"
  | "leave"
  | "timeliness"
  | "metrics"
  | "review";
/** The report's sections, as the parts of helpdesk.api.hr_report.hr_deck. */
export const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "overview",
    label: __("Overview"),
    about: __("The team's totals, and how the tasks ended"),
  },
  {
    key: "people",
    label: __("Employees"),
    about: __("Each person's tasks, hours and score"),
  },
  {
    key: "leave",
    label: __("Leave"),
    about: __("Who took leave, and how many days"),
  },
  {
    key: "timeliness",
    label: __("Timeliness"),
    about: __("Work done on time, by project"),
  },
  {
    key: "metrics",
    label: __("Metrics"),
    about: __("Top performers and who needs support"),
  },
  {
    key: "review",
    label: __("Review"),
    about: __("This period against the one before"),
  },
];

/** Whether the report on screen covers a custom range, for how a change is worded. */
export const customPeriod = ref(false);

export interface Summary {
  /** active Employee records; null when neither the ERP site nor the hub has any */
  employees: number | null;
  assigned: number;
  completed: number;
  on_time: number;
  late: number;
  overdue: number;
  timely_pct: number | null;
  hours: number;
  billable_pct: number | null;
  leave_days: number;
  utilization_pct: number | null;
  compliance_pct: number | null;
  overtime: number;
  rework_pct: number | null;
  score: number | null;
  level: string | null;
}

export type Workload = "high" | "balanced" | "light" | "none" | null;

export interface Person {
  user: string;
  name: string;
  image: string | null;
  department: string | null;
  designation: string | null;
  team: string | null;
  projects: number;
  assigned: number;
  completed: number;
  on_time: number;
  late: number;
  overdue: number;
  timely_pct: number | null;
  completion_pct: number | null;
  avg_delay: number | null;
  hours: number;
  billable_hours: number;
  billable_pct: number | null;
  leave_days: number;
  leave_instances: number;
  available_hours: number;
  utilization_pct: number | null;
  compliance_pct: number | null;
  overtime: number;
  reworked: number;
  rework_pct: number | null;
  score: number | null;
  level: string | null;
  workload: Workload;
  /** null without salary access on the ERP site */
  salary: number | null;
  hour_cost: number | null;
  work_value: number | null;
}

export interface LeaveRow {
  user: string;
  name: string;
  department: string | null;
  leaves: {
    leave_type: string | null;
    from_date: string;
    to_date: string;
    days: number;
  }[];
  days: number;
  instances: number;
  balance: Record<string, number> | null;
  present: number | null;
  absent: number | null;
  half_day: number | null;
}

export interface TimelinessGroup {
  name: string;
  completed: number;
  on_time: number;
  late: number;
  overdue: number;
  timely_pct: number | null;
}

export interface TaskItem {
  name: string;
  subject: string;
  project: string | null;
  users: string[];
  people: string[];
  due: string | null;
  completed_on: string | null;
  priority: string | null;
  status: string;
  days_overdue: number | null;
  late_by: number;
}

export type Affordability = "healthy" | "tight" | "loss" | null;

export interface ProjectRow {
  project: string;
  project_name: string;
  customer: string | null;
  status: string | null;
  amount: number | null;
  billing_type: string | null;
  month_value: number | null;
  start: string | null;
  end: string | null;
  estimated_hours: number | null;
  actual_hours: number;
  month_hours: number;
  employees: string[];
  costs: { name: string; hours: number; cost: number | null }[] | null;
  cost: number | null;
  margin: number | null;
  margin_pct: number | null;
  cost_ratio: number | null;
  status_label: Affordability;
}

export interface Brief {
  user: string;
  name: string;
  department: string | null;
  score: number | null;
  level: string | null;
  completed: number;
  overdue: number;
  why?: string[];
}

export interface HrReport {
  /** the first day's month, for the month picker */
  month: string;
  /** a custom date range rather than a calendar month */
  custom: boolean;
  first: string;
  last: string;
  /** "December 2026", or "1 Dec – 15 Dec 2026" for a range */
  label: string;
  /** the period compared with: the month before, or as many days just before */
  previous_label: string;
  months: string[];
  /** what the report is narrowed to, and what it can be narrowed to */
  filters: {
    department: string | null;
    /** a staff key: the user, or "employee:<id>" without a hub account */
    employee: string | null;
    employee_name: string | null;
    departments: string[];
    employees: { value: string; label: string; department: string | null }[];
  };
  currency: string | null;
  erp: {
    available: boolean;
    reason: string | null;
    salaries?: boolean;
    working_days?: number;
    /** where the headcount came from */
    employees_from: "erp" | "hub" | null;
  };
  summary: Summary;
  previous: Summary;
  by_department: {
    department: string;
    count: number;
    roles: { designation: string; count: number }[];
  }[];
  people: Person[];
  leaves: LeaveRow[];
  timeliness: {
    by_team: TimelinessGroup[];
    by_project: TimelinessGroup[];
    overdue: TaskItem[];
    on_time: TaskItem[];
    late: TaskItem[];
  };
  projects: ProjectRow[];
  highlights: { top: Brief[]; support: Brief[] };
  /** items 67–71: per summary its figures this month and last month */
  review: ReviewCard<ReviewDrill>[];
}

/** What a review row opens in the side panel (helpdesk.api.hr_report.review). */
export type ReviewDrill =
  | "score"
  | "rated"
  | "good"
  | "leave"
  | "assigned"
  | "completed"
  | "late"
  | "overdue"
  | "timely"
  | "rework"
  | "projects"
  | "costed"
  | "healthy"
  | "tight"
  | "loss"
  | "utilization"
  | "compliance"
  | "hours"
  | "overtime"
  | "heavy";

export { monthLabel } from "@/pages/content/dmReport";

export const pctText = (value: number | null | undefined) =>
  value == null ? "—" : `${value}%`;

export const numberText = (value: number | null | undefined) =>
  value == null ? "—" : value.toLocaleString();

export const dateText = (day: string | null) =>
  day ? dayjs(day).format("D MMM") : "—";

export function moneyText(value: number | null, currency: string | null) {
  if (value == null) return "—";
  return new Intl.NumberFormat(undefined, {
    style: currency ? "currency" : "decimal",
    currency: currency || undefined,
    maximumFractionDigits: 0,
  }).format(value);
}

/** The Digital report's levels (helpdesk.api.dm_report.RATINGS), and their tones. */
export const LEVEL_TONES: Record<string, Tone> = {
  Excellent: "success",
  Good: "success",
  Average: "warning",
  "Needs improvement": "danger",
};

export const LEVEL_LABELS: Record<string, string> = {
  Excellent: __("Excellent"),
  Good: __("Good"),
  Average: __("Average"),
  "Needs improvement": __("Needs improvement"),
};

export const WORKLOAD: Record<
  Exclude<Workload, null>,
  { label: string; tone: Tone }
> = {
  high: { label: __("Heavy"), tone: "warning" },
  balanced: { label: __("Balanced"), tone: "neutral" },
  light: { label: __("Light"), tone: "info" },
  none: { label: __("No tasks"), tone: "neutral" },
};

export const AFFORDABILITY: Record<
  Exclude<Affordability, null>,
  { label: string; tone: Tone }
> = {
  healthy: { label: __("Healthy"), tone: "success" },
  tight: { label: __("Tight"), tone: "warning" },
  loss: { label: __("Loss"), tone: "danger" },
};

/** A change against last month (or the period before a custom range), for a
 * StatTile: `higherIsBetter` colours it. */
export function change(
  now: number | null,
  before: number | null,
  higherIsBetter = true,
  unit = ""
) {
  if (now == null || before == null || now === before) {
    return before == null ? {} : { deltaText: beforeText(before, unit) };
  }
  const better = now > before === higherIsBetter;
  return {
    delta: now - before,
    deltaText: beforeText(before, unit),
    deltaTone: (better ? "success" : "danger") as Tone,
  };
}

function beforeText(before: number, unit: string) {
  return customPeriod.value
    ? __("{0}{1} in the previous period", String(before), unit)
    : __("{0}{1} last month", String(before), unit);
}

export function taskRows(tasks: TaskItem[]): DrillRow[] {
  return tasks.map((t) => ({
    key: t.name,
    title: t.subject || t.name,
    meta: [t.project, t.people.join(", "), __("due {0}", dateText(t.due))]
      .filter(Boolean)
      .join(" · "),
    ...(t.days_overdue
      ? {
          value: __("{0} days overdue", String(t.days_overdue)),
          tone: "danger" as Tone,
        }
      : t.late_by
      ? {
          value: __("{0} days late", String(t.late_by)),
          tone: "warning" as Tone,
        }
      : t.completed_on
      ? {
          value: __("done {0}", dateText(t.completed_on)),
          tone: "success" as Tone,
        }
      : { value: t.status, tone: "neutral" as Tone }),
  }));
}

export interface Drill {
  title: string;
  subtitle?: string;
  metric?: Metric;
  /** the heading over the rows, e.g. "The overdue tasks" */
  listTitle?: string;
  rows: DrillRow[];
}
