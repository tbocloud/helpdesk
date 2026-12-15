/**
 * The Sales Employee and Sales Head reports: what helpdesk.api.sales_report returns
 * (docs/sales-reports.md), and the links from its figures to the leads behind them.
 */
import type { Tone } from "@/components/tone";
import { formatMoney } from "@/pages/content/boost";
import type { RouteLocationRaw } from "vue-router";

export { monthLabel } from "@/pages/content/dmReport";

export interface Summary {
  total: number;
  active: number;
  interested: number;
  follow_up: number;
  not_responding: number;
  lost: number;
  won_now: number;
  new: number;
  meetings: number;
  proposals: number;
  won: number;
  won_value: number;
  overdue: number;
  stale: number;
  stale_days: number;
}

export type Previous = Pick<
  Summary,
  "new" | "meetings" | "proposals" | "won" | "won_value"
>;

export interface StageRow {
  stage: string;
  type: string;
  color: string;
  count: number;
  share: number | null;
}

export interface LeadRow {
  name: string;
  organization: string;
  contact: string;
  mobile: string;
  owner: string | null;
  owner_name: string;
  stage: string;
  next_follow_up: string | null;
}

export interface ClientGroup {
  stage: string;
  count: number;
  rows: LeadRow[];
}

export interface TrackerRow extends LeadRow {
  first_meeting: boolean;
  proposal_sent: boolean;
  remark: string | null;
}

export interface Tracker {
  rows: TrackerRow[];
  meetings: number;
  proposals: number;
  remarks_for: number;
}

export interface Observation {
  text: string;
  tone: Exclude<Tone, "neutral" | "info"> | null;
}

interface Report {
  month: string;
  first: string;
  last: string;
  to_date: string;
  previous_month: string;
  months: string[];
  currency: string;
  summary: Summary;
  previous: Previous | null;
  pipeline: StageRow[];
  clients: ClientGroup[] | null;
  tracker: Tracker | null;
  observations: Observation[];
  /** a part the ERP site refused, by part, with its message */
  errors: Record<string, string>;
}

export interface EmployeeReport extends Report {
  kind: "employee";
  employee: string;
  employee_name: string;
  /** the people a manager may pick; empty for a salesperson */
  people: { user: string; full_name: string }[];
  /** this person's targets for the month: one entry, or none when nothing was set */
  targets: PersonTargets[] | null;
}

export interface TargetRow {
  criterion: string;
  value_type: "Amount" | "Number" | "Percent" | "Text";
  target: number | string | null;
  achieved: number | null;
  percent: number | null;
  kpi_status: string;
  behind: boolean;
}

export interface PersonTargets {
  user: string;
  full_name: string;
  state: string;
  reason: string | null;
  assigned_by_name: string | null;
  criteria: TargetRow[];
}

export interface TeamRow {
  user: string;
  full_name: string;
  new: number;
  contacted: number;
  open: number;
  meetings: number;
  proposals: number;
  won: number;
  won_value: number;
  targets: { reached: number; counted: number } | null;
}

export interface HeadReport extends Report {
  kind: "head";
  money: {
    proposals_sent: number;
    proposals_value: number;
    won: number;
    won_value: number;
    advances: number;
    to_collect: number;
    overdue: number;
  } | null;
  revenue:
    | { user: string; full_name: string; won: number; won_value: number }[]
    | null;
  targets: PersonTargets[] | null;
  team: TeamRow[];
}

export type SalesReport = EmployeeReport | HeadReport;

/** The month as the Leads list's own dates, so a figure opens exactly its leads. */
export function monthQuery(report: Report) {
  return { period: "custom", from: report.first, to: report.to_date };
}

/** The Leads list behind one of the month's numbers, for one person or everyone. */
export function metricLink(
  report: Report,
  metric: string,
  owner?: string
): RouteLocationRaw {
  return {
    name: "Leads",
    query: { view: "all", metric, ...monthQuery(report), owner },
  };
}

/** The Leads list at one stage, now. */
export function stageLink(stage: string, owner?: string): RouteLocationRaw {
  return { name: "Leads", query: { view: "all", stage, owner } };
}

export function leadLink(name: string): RouteLocationRaw {
  return { name: "Lead", params: { leadId: name } };
}

export function moneyText(amount: number | null | undefined, currency: string) {
  return amount == null ? "—" : formatMoney(amount, currency);
}

export function shareText(share: number | null) {
  return share == null ? "—" : `${Math.round(share)}%`;
}

/** The ERP site's stage colours as the theme's chart colours. */
const STAGE_ACCENTS: Record<string, string> = {
  gray: "var(--ink-gray-5)",
  blue: "var(--cc-blue)",
  orange: "var(--cc-orange)",
  cyan: "var(--cc-cyan)",
  teal: "var(--cc-cyan)",
  violet: "var(--cc-violet)",
  green: "var(--cc-green)",
  amber: "var(--cc-amber)",
  red: "var(--cc-red)",
};

export function stageAccent(color: string) {
  return STAGE_ACCENTS[color] ?? "var(--cc-blue)";
}
