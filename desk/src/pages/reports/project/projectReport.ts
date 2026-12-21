/**
 * The Project Head report: what helpdesk.api.project_report returns
 * (docs/project-head-report.md), and how its figures are written on the page.
 */
import type { Tone } from "@/components/tone";
import { formatMoney } from "@/pages/content/boost";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { ReviewCard } from "../ReviewCards.vue";
import type { Person, TaskItem } from "../hr/hrReport";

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
  active: { label: __("Active"), tone: "neutral" },
  pending: { label: __("Not started"), tone: "neutral" },
  delayed: { label: __("Delayed"), tone: "danger" },
  on_hold: { label: __("On hold"), tone: "warning" },
  completed: { label: __("Completed"), tone: "success" },
  cancelled: { label: __("Cancelled"), tone: "neutral" },
};

export type PaymentStatus =
  | "paid"
  | "partly_paid"
  | "unpaid"
  | "overdue"
  | "not_invoiced";

export const PAYMENT: Record<PaymentStatus, { label: string; tone: Tone }> = {
  paid: { label: __("Paid"), tone: "success" },
  partly_paid: { label: __("Partly paid"), tone: "neutral" },
  unpaid: { label: __("Unpaid"), tone: "neutral" },
  overdue: { label: __("Overdue"), tone: "danger" },
  not_invoiced: { label: __("Not invoiced yet"), tone: "neutral" },
};

/** What an insight row opens (helpdesk.api.project_report.insights). */
export type InsightDrill =
  | "attention"
  | "over_estimate"
  | "overdue_tasks"
  | "delayed"
  | "overdue_payments"
  | "pending_payments"
  | "frequent_overdue"
  | "overloaded"
  | "capacity"
  | "open"
  | "tasks_done"
  | "tasks_on_time"
  | "hours";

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
  attention: string[];
  amc_status: AmcStatus | null;
  /** its AMC contract that ends last, cancelled ones left out */
  amc: {
    contract: string;
    contract_name: string;
    start: string | null;
    end: string | null;
    /** below 0 once it has ended */
    days_left: number | null;
  } | null;
}

export type AmcStatus = "Under AMC" | "AMC Expired";
export const AMC: Record<AmcStatus, { label: string; tone: Tone }> = {
  "Under AMC": { label: __("Under AMC"), tone: "neutral" },
  "AMC Expired": { label: __("AMC expired"), tone: "danger" },
};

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
}

export interface ProjectReport {
  from_date: string;
  to_date: string;
  filters: Filters;
  options: {
    projects: Option[];
    customers: string[];
    managers: Option[];
    members: Option[];
    departments: string[];
  };
  currency: string | null;
  erp: { available: boolean; reason: string | null; expenses: string };
  summary: Record<State, number> & {
    total: number;
    over_estimate: number;
    overdue_tasks: number;
    overdue_payments: number;
    pending_payments: number;
    attention: number;
    under_amc: number;
    amc_expired: number;
    open_completion_pct: number | null;
  };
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
  insights: ReviewCard<InsightDrill>[];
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

export const pctText = (value: number | null | undefined) =>
  value == null ? "—" : `${value}%`;

export const dateText = (day: string | null | undefined) =>
  day ? dayjs(day).format("D MMM YYYY") : "—";

export function rangeText(from: string, to: string) {
  return from === to
    ? dateText(from)
    : __("{0} to {1}", dateText(from), dateText(to));
}
