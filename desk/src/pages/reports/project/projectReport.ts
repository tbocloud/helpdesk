/**
 * The Project Head report: what helpdesk.api.project_report returns
 * (docs/project-head-report.md), and how its figures are written on the page.
 */
import type { Tone } from "@/components/tone";
import type { AmcStatus } from "@/composables/supportHours";
import { formatMoney } from "@/pages/content/boost";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { Person, TaskItem } from "../hr/hrReport";
import type { ReportSection } from "../reportSections";

export type SectionKey =
  | "summary"
  | "projects"
  | "insights"
  | "delivery"
  | "tasks"
  | "hours"
  | "finance"
  | "amc"
  | "team"
  | "workload";
/** The report's sections, as helpdesk.project_report_rules.SECTIONS. */
export const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "summary",
    label: __("Summary"),
    about: __("Status, types and leads"),
  },
  {
    key: "projects",
    label: __("Projects"),
    about: __("The full project list"),
  },
  {
    key: "insights",
    label: __("Attention"),
    about: __("Projects at risk and decisions"),
  },
  {
    key: "delivery",
    label: __("Delivery"),
    about: __("UAT and go-live dates"),
  },
  {
    key: "tasks",
    label: __("Due tasks"),
    about: __("Open and overdue tasks"),
  },
  {
    key: "hours",
    label: __("Hours"),
    about: __("Estimates and timesheets"),
  },
  {
    key: "finance",
    label: __("Payments"),
    about: __("Received, overdue and due"),
  },
  { key: "amc", label: __("AMC"), about: __("Contracts and renewals") },
  {
    key: "team",
    label: __("Team"),
    about: __("Each person's tasks and hours"),
  },
  {
    key: "workload",
    label: __("Workload"),
    about: __("Who has too much work, and who has room"),
  },
];

export type State =
  | "active"
  | "pending"
  | "delayed"
  | "on_hold"
  | "completed"
  | "cancelled";
export const STATES: State[] = [
  "active",
  "pending",
  "delayed",
  "on_hold",
  "completed",
  "cancelled",
];

export const STATE: Record<State, { label: string; tone: Tone }> = {
  active: { label: __("Active"), tone: "info" },
  pending: { label: __("Not started"), tone: "neutral" },
  delayed: { label: __("Delayed"), tone: "danger" },
  on_hold: { label: __("On hold"), tone: "warning" },
  completed: { label: __("Completed"), tone: "success" },
  cancelled: { label: __("Cancelled"), tone: "neutral" },
};

/** Against the quotation (helpdesk.project_report_rules.payment_status). */
export type PaymentStatus = "paid" | "partly_paid" | "advance" | "pending";

export const PAYMENT: Record<PaymentStatus, { label: string; tone: Tone }> = {
  paid: { label: __("Fully collected"), tone: "success" },
  partly_paid: { label: __("Partly collected"), tone: "warning" },
  advance: { label: __("Advance collected"), tone: "info" },
  pending: { label: __("Not collected"), tone: "danger" },
};

export type Phase = "implementation" | "uat" | "go_live_pending" | "live";
export const PHASE: Record<Phase, { label: string; tone: Tone }> = {
  implementation: { label: __("Implementation"), tone: "info" },
  uat: { label: __("In UAT"), tone: "warning" },
  go_live_pending: { label: __("Go-live pending"), tone: "danger" },
  live: { label: __("Live"), tone: "success" },
};

/** Planned against actual dates (helpdesk.project_report_rules.delivery_figures). */
export interface Delivery {
  implementation_end: string | null;
  implementation_days: number | null;
  uat_start: string | null;
  uat_planned: string | null;
  uat_signed: string | null;
  /** days behind the plan, below 0 while the step is still to come */
  uat_days_late: number | null;
  go_live_planned: string | null;
  went_live: string | null;
  go_live_days_late: number | null;
  phase: Phase;
}

export interface TimelineBar {
  kind: "implementation" | "uat" | "go_live" | "live" | "plain" | "late";
  from: string;
  to: string;
}

export interface PaymentTerm {
  term: string;
  /** a project's own term: where it stands, what is wrong with it first */
  state?: "received" | "overdue" | "due" | "not_due";
  amount: number;
  received: number;
  overdue: number;
  due: number;
  not_due: number;
}

export interface ProjectRow {
  project: string;
  project_name: string;
  customer: string | null;
  manager: string | null;
  manager_name: string | null;
  members: string[];
  status: string;
  state: State;
  priority: string | null;
  project_type: string | null;
  start: string | null;
  end: string | null;
  /** no end date on purpose */
  ongoing: boolean;
  /** below 0 once late; null for a closed project or one without an end date */
  days_left: number | null;
  days_late: number;
  tasks: { total: number; completed: number; pending: number; overdue: number };
  completion_pct: number | null;
  estimated_hours: number;
  actual_hours: number;
  over_estimate_pct: number | null;
  range_hours: number;
  contributions: {
    user: string;
    name: string;
    role: string | null;
    tasks: number;
    completed: number;
    pending: number;
    overdue: number;
    estimated_hours: number;
    hours: number;
    range_hours: number;
  }[];
  overdue_tasks: TaskItem[];
  /** null when the ERP site didn't answer */
  amount: number | null;
  billing_type: string | null;
  invoiced: number | null;
  received: number | null;
  outstanding: number | null;
  overdue_amount: number | null;
  to_invoice: number | null;
  /** still to collect against the quotation: invoiced and unpaid, and not invoiced yet */
  pending_amount: number | null;
  next_due: string | null;
  payment_status: PaymentStatus | null;
  invoices: {
    name: string;
    posting_date: string;
    due_date: string | null;
    grand_total: number;
    outstanding_amount: number;
    status: string;
  }[];
  terms: PaymentTerm[];
  attention: string[];
  delivery: Delivery | null;
  timeline: TimelineBar[];
  amc_status: AmcStatus | null;
  /** null for a project without an AMC */
  amc_group: AmcGroup | null;
  /** its AMC contract that ends last, cancelled ones left out */
  amc: {
    contract: string;
    contract_name: string;
    start: string | null;
    end: string | null;
    /** below 0 once it has ended */
    days_left: number | null;
    /** Active, and today is in its dates */
    running: boolean;
    value: number | null;
    /** the value of all its AMC contracts, renewals included */
    revenue: number;
    currency: string | null;
    contracts: number;
  } | null;
}

/** Where an AMC stands by its days left (helpdesk.project_report_rules.amc_group). */
export type AmcGroup =
  | "active"
  | "in_90"
  | "in_60"
  | "in_30"
  | "expired"
  | "none";

interface Money {
  currency: string | null;
  amount: number;
}

/** The HR report's person row, with the estimates this report adds. */
export interface TeamRow extends Person {
  pending: number;
  estimated_hours: number | null;
  task_hours: number;
}

export interface Option {
  value: string;
  label: string;
}

export interface Filters {
  status: State | null;
  project: string | null;
  customer: string | null;
  member: string | null;
  manager: string | null;
  department: string | null;
  project_type: string | null;
}

/** The projects of one type or one lead, added up; the last one can be "not set". */
export type Group = Record<State, number> & {
  key: string | null;
  name: string | null;
  projects: number;
  tasks: number;
  pending_tasks: number;
  overdue_tasks: number;
  estimated_hours: number;
  actual_hours: number;
  range_hours: number;
};

export type DueGroup = "overdue" | "today" | "week" | "later" | "none";

export interface OpenTask {
  name: string;
  subject: string;
  project: string;
  project_name: string;
  users: string[];
  people: string[];
  due: string | null;
  days_left: number | null;
  group: DueGroup;
  status: string;
  priority: string | null;
  estimated_hours: number | null;
  actual_hours: number;
}

export interface TimeEntry {
  name: string;
  day: string;
  user: string;
  name_of_person: string;
  project: string | null;
  project_name: string | null;
  task: string | null;
  note: string;
  hours: number;
}

export interface Decision {
  key: string;
  tone: Tone;
  title: string;
  text: string;
  decision: string;
  projects: string[];
  names: string[];
  people: string[];
}

export interface ProjectReport {
  today: string;
  from_date: string;
  to_date: string;
  filters: Filters;
  options: {
    projects: Option[];
    customers: string[];
    types: string[];
    managers: Option[];
    members: Option[];
    departments: string[];
  };
  currency: string | null;
  erp: { available: boolean; reason: string | null; expenses: string };
  summary: Record<State, number> & {
    total: number;
    due_7: number;
    due_30: number;
    late_30: number;
    late_over_30: number;
    no_end_date: number;
    done_still_open: number;
    attention: number;
    with_overdue_tasks: number;
    /** projects whose tasks have an estimate */
    estimated: number;
    over_estimate: number;
    no_lead: number;
    tasks: {
      total: number;
      completed: number;
      pending: number;
      overdue: number;
    };
    estimated_hours: number;
    actual_hours: number;
    range_hours: number;
    over_estimate_pct: number | null;
    overdue_payments: number;
    under_amc: number;
    active_amc: number;
    amc_expired: number;
    open_completion_pct: number | null;
  };
  by_type: Group[];
  by_lead: Group[];
  completion: { key: string; count: number }[];
  /** how the projects late today added up, a point per end date passed */
  delayed_growth: { date: string; count: number }[];
  payments: {
    /** projects with an amount or an invoice; 0 is "no payment data" */
    linked: number;
    amount: number;
    received: number;
    overdue: number;
    due: number;
    not_due: number;
    pending: number;
    fully: number;
    partly: number;
    advance_only: number;
    nothing: number;
    overdue_projects: number;
    pending_projects: number;
    terms: PaymentTerm[];
  };
  /** per group: how many projects, and what their latest contracts are worth */
  amc: { key: AmcGroup; count: number; value: Money[] }[];
  open_tasks: OpenTask[];
  timesheets: {
    people: string[];
    rows: {
      project: string | null;
      project_name: string | null;
      hours: Record<string, number>;
      total: number;
    }[];
    total: number;
  };
  days: { date: string; off: boolean }[];
  daily_hours: Record<string, Record<string, number>>;
  leave_days: Record<string, string[]>;
  projects: ProjectRow[];
  people: TeamRow[];
  tasks: TaskItem[];
  workload: Record<
    | "most_hours"
    | "least_hours"
    | "most_projects"
    | "overloaded"
    | "capacity"
    | "frequent_overdue",
    string[]
  >;
  decisions: Decision[];
  /** the rules' numbers (helpdesk.api.project_report), for the page's wording */
  thresholds: {
    attention_overdue_tasks: number;
    attention_over_estimate_pct: number;
    frequent_overdue: number;
  };
}

export function moneyText(
  amount: number | null | undefined,
  currency: string | null
) {
  if (amount == null) return "—";
  return currency ? formatMoney(amount, currency) : amount.toLocaleString();
}

/** An amount without its decimals, for a card. */
export const wholeMoney = (amount: number, currency: string | null) =>
  amount.toLocaleString(undefined, {
    maximumFractionDigits: 0,
    ...(currency ? { style: "currency", currency } : {}),
  });

/** Hours with one decimal, so a column of them lines up. */
export const hoursText = (value: number | null | undefined) =>
  value == null
    ? "—"
    : value.toLocaleString(undefined, {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      });

export const isOpen = (p: ProjectRow) =>
  ["active", "pending", "delayed"].includes(p.state);

export function daysLeftText(p: ProjectRow) {
  if (p.days_left == null) return "—";
  return p.days_left < 0
    ? __("{0} late", (-p.days_left).toLocaleString())
    : p.days_left.toLocaleString();
}

export const pctText = (value: number | null | undefined) =>
  value == null ? "—" : `${value}%`;

export const dateText = (day: string | null | undefined) =>
  day ? dayjs(day).format("D MMM YYYY") : "—";

export function rangeText(from: string, to: string) {
  return from === to
    ? dateText(from)
    : __("{0} to {1}", dateText(from), dateText(to));
}

/** Money that can be in several currencies: a total for each. */
export function moneyTotals(values: Money[]) {
  const totals = new Map<string | null, number>();
  for (const v of values)
    totals.set(v.currency, (totals.get(v.currency) ?? 0) + v.amount);
  return [...totals]
    .map(([currency, amount]) => wholeMoney(amount, currency))
    .join(" + ");
}

/** What an Attention card opens. */
export type AttentionDrill =
  | "attention"
  | "delayed"
  | "with_overdue_tasks"
  | "against_estimate"
  | "open_completion";

/** What a Payments card opens: the projects its amount adds up from. */
export type FinanceDrill =
  | "pay_quoted"
  | "pay_received"
  | "pay_overdue"
  | "pay_due"
  | "pay_not_due"
  | "pay_balance";

/** Invoiced and unpaid, not late yet. */
export const dueNow = (p: ProjectRow) =>
  p.outstanding == null ? null : p.outstanding - (p.overdue_amount ?? 0);

/** What an AMC overview tile opens. */
export type AmcDrill =
  | "under_amc"
  | "active_amc"
  | "expiring"
  | "amc_expired"
  | "no_contract";

export const AMC_GROUP: Record<AmcGroup, { label: string; tone: Tone }> = {
  active: { label: __("Active"), tone: "success" },
  in_90: { label: __("Expires in 61–90 days"), tone: "warning" },
  in_60: { label: __("Expires in 31–60 days"), tone: "warning" },
  in_30: { label: __("Expires in 0–30 days"), tone: "danger" },
  expired: { label: __("Expired"), tone: "danger" },
  none: { label: __("No contract"), tone: "neutral" },
};

/** When a project's AMC ends or ended, in words. */
export function amcNote(p: ProjectRow) {
  const { start, end, days_left: days, running } = p.amc ?? {};
  if (days != null && days < 0)
    return __("ended {0}, {1} days ago", dateText(end), String(-days));
  if (running && days != null)
    return days
      ? __("ends {0}, in {1} days", dateText(end), String(days))
      : __("ends today");
  return start && dayjs(start).isAfter(dayjs(), "day")
    ? __("starts {0}", dateText(start))
    : __("no AMC contract running");
}
