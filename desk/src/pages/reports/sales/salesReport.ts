/**
 * The Sales Employee and Sales Head reports: what helpdesk.api.sales_report returns
 * (docs/sales-reports.md), and the links from its figures to the leads behind them.
 */
import type { Tone } from "@/components/tone";
import { formatMoney } from "@/pages/content/boost";
import type { MoneySplit } from "@/pages/leads/leads";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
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
  /** lost in the month; `lost` is the leads in a lost stage now */
  lost_month: number;
  overdue: number;
  stale: number;
  stale_days: number;
}

export type Previous = Pick<
  Summary,
  "new" | "meetings" | "proposals" | "won" | "lost_month"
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
  /** the department it is about (the CEO report) */
  source?: string;
}

interface Report {
  /** only the number cards and the stages: the rest is still to be read */
  brief: boolean;
  month: string;
  first: string;
  last: string;
  to_date: string;
  previous_month: string;
  /** the last day of a month that is over: its stages were asked for as they stood then */
  stages_asked: string | null;
  /** the day the stage figures stand on; null: today (this month, or an older ERP site) */
  stages_on: string | null;
  months: string[];
  currency: string;
  summary: Summary;
  previous: Previous | null;
  /** the month's money for everyone (head) or this person (employee); null when the ERP
   * site didn't count it */
  money: SalesMoney | null;
  pipeline: StageRow[];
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
  /** what was invoiced on their leads this month (the revenue); null when not counted */
  invoiced: number | null;
  targets: { reached: number; counted: number } | null;
}

interface MoneyLead {
  lead: string;
  lead_name?: string | null;
  company_name?: string | null;
  owner_name?: string | null;
}

/** An invoice posted in the month, at the lead's share of it. */
export interface InvoiceRow extends MoneyLead {
  invoice: string;
  date: string;
  amount: number;
}

/** A receipt posted in the month, against an order or an invoice. */
export interface ReceiptRow extends MoneyLead {
  receipt: string;
  date: string;
  mode?: string | null;
  document: string;
  amount: number;
}

/** What a number card opens: the rows its number adds up. */
export interface CardDetails {
  title: string;
  /** what the rows are, in a sentence */
  note: string;
  /** the card's own number, as it shows it */
  total: string;
  rows: DetailRow[];
  /** shown when there are no rows */
  empty: string;
}

export interface DetailRow {
  key: string;
  title: string;
  sub?: string;
  value: string;
  /** under the value, e.g. a date */
  when?: string;
  overdue?: boolean;
  to?: RouteLocationRaw;
}

export interface SalesMoney {
  proposals_sent: number;
  proposals_value: number;
  won: number;
  /** Sales Invoices posted this month: the revenue; null from an older TBO Smart */
  invoiced: number | null;
  /** paid this month: what a won deal is worth, never the won value typed at Closed - Won */
  advances: number;
  to_collect: number;
  overdue: number;
  /** the payments `to_collect` adds up, soonest due first */
  splits: MoneySplit[];
  /** what `invoiced` and `advances` add up; null from an older TBO Smart */
  invoices: InvoiceRow[] | null;
  receipts: ReceiptRow[] | null;
}

/** The leads one person owns with a follow-up overdue now. */
export interface OverdueOwner {
  /** null: the leads nobody owns */
  user: string | null;
  full_name: string;
  /** all their open leads; null for the leads nobody owns */
  open: number | null;
  overdue: number;
}

export interface HeadReport extends Report {
  kind: "head";
  /** each salesperson with something invoiced this month, most first */
  revenue:
    | { user: string; full_name: string; won: number; invoiced: number }[]
    | null;
  /** most overdue first; null when the ERP site didn't count them */
  overdue_owners: OverdueOwner[] | null;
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

/** When the stage figures stand: "on 30 Apr 2026" for a month that is over, else "today". */
export function stagesWhen(report: Report) {
  return report.stages_on
    ? __("on {0}", dayjs(report.stages_on).format("D MMM YYYY"))
    : __("today");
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

/** A money row as its card's details list it: the client, who sells to them, the document. */
export function moneyRow(
  row: MoneyLead,
  key: string,
  about: (string | null | undefined)[],
  amount: number,
  date: string | null,
  currency: string
): DetailRow {
  return {
    key: `${key}-${row.lead}`,
    title: row.company_name || row.lead_name || row.lead,
    sub: [row.owner_name, ...about].filter(Boolean).join(" · "),
    value: moneyText(amount, currency),
    when: date ? dayjs(date).format("D MMM YYYY") : __("On milestone"),
    to: leadLink(row.lead),
  };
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
