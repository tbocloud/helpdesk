/**
 * The Sales Employee and Sales Head reports: what helpdesk.api.sales_report returns
 * (docs/sales-reports.md), and the links from its figures to the leads behind them.
 */
import type { Tone } from "@/components/tone";
import { formatMoney } from "@/pages/content/boost";
import type { LeadRow as ListedLead, MoneySplit } from "@/pages/leads/leads";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { RouteLocationRaw } from "vue-router";
import type { ReportSection } from "../reportSections";

export { monthLabel } from "@/pages/content/dmReport";

export type SectionKey = "summary" | "sales" | "targets" | "team" | "pipeline";
/** The Sales Head report's sections, as helpdesk.api.sales_report.HEAD_SECTIONS. */
export const HEAD_SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "summary",
    label: __("Summary"),
    about: __("Key numbers, follow-ups and observations"),
  },
  { key: "sales", label: __("Sales"), about: __("What was invoiced and paid") },
  {
    key: "targets",
    label: __("Targets"),
    about: __("Each target against what was reached"),
  },
  { key: "team", label: __("Team"), about: __("Each salesperson's month") },
  {
    key: "pipeline",
    label: __("Pipeline"),
    about: __("Leads by stage, meetings and proposals"),
  },
];

/** The Sales report's, as helpdesk.api.sales_report.EMPLOYEE_SECTIONS. */
export const EMPLOYEE_SECTIONS = HEAD_SECTIONS.filter((s) =>
  ["summary", "targets", "pipeline"].includes(s.key)
);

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
  /** null: everyone's month */
  employee: string | null;
  employee_name: string;
  /** the people a manager may pick; empty for a salesperson */
  people: { user: string; full_name: string }[];
  currency: string;
  summary: Summary;
  previous: Previous | null;
  /** the month's money, for everyone or the one person; null when the ERP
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
  /** this person's targets for the month (one entry, or none when nothing was set), or
   * everyone's */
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

/** The leads a number card counts, as the Leads page's own address asks for them. */
export interface LeadsQuery {
  metric?: string;
  stage?: string;
  owner?: string;
  period?: string;
  from?: string;
  to?: string;
  /** the won and lost stages, whose leads need no follow-up any more */
  closed: string[];
}

/** What a number card opens: the rows its number adds up, or the leads it counts. */
export interface CardDetails {
  title: string;
  /** what the rows are, in a sentence */
  note: string;
  /** the card's own number, as it shows it */
  total: string;
  rows?: DetailRow[];
  /** read from the ERP site when the card opens, in place of `rows` */
  leads?: LeadsQuery;
  /** shown when there are no rows */
  empty: string;
}

export interface DetailRow {
  key: string;
  /** whose it is: their initials beside the row */
  person?: string;
  title: string;
  sub?: string;
  /** who has it, a line under `sub` */
  who?: string;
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
  /** most overdue first; null for one person's report, or when the ERP site didn't count
   * them */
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

/** What a card's panel asks the Leads list for: one of the month's numbers, a stage, or
 * every lead. */
export function leadsQuery(
  report: Report,
  owner?: string,
  only: { metric?: string; stage?: string } = {}
): LeadsQuery {
  return {
    ...only,
    ...(only.metric ? monthQuery(report) : {}),
    owner,
    closed: report.pipeline
      .filter((row) => ["Won", "Lost"].includes(row.type))
      .map((row) => row.stage),
  };
}

/** The same leads on the Leads page. */
export function leadsLink({ closed, ...query }: LeadsQuery): RouteLocationRaw {
  return { name: "Leads", query: { view: "all", ...query } };
}

/** A lead as its card's panel lists it: the client, who has it, who to speak to, its stage
 * and next follow-up. */
export function leadDetail(row: ListedLead, query: LeadsQuery): DetailRow {
  const title = row.company_name || row.lead_name || row.name;
  const owner = row.owner_name || row.lead_owner || __("No owner");
  const quote = query.metric === "quotations" ? row.latest_quotation : null;
  const day =
    row.next_follow_up && !query.closed.includes(row.tbo_stage ?? "")
      ? dayjs(row.next_follow_up)
      : null;
  const overdue = !!day?.isBefore(dayjs(), "day");
  const date = day?.format("D MMM YYYY");
  return {
    key: row.name,
    // one salesperson's report needs no initials on every row
    person: query.owner ? undefined : owner,
    title,
    sub: [
      row.lead_name !== title ? row.lead_name : null,
      row.mobile_no,
      quote?.grand_total
        ? __(
            "latest quotation {0}",
            formatMoney(quote.grand_total, quote.currency)
          )
        : null,
    ]
      .filter(Boolean)
      .join(" · "),
    who: [
      __("Lead owner: {0}", owner),
      // an older TBO Smart doesn't say who has it
      row.assigned_to &&
        __("Assigned to: {0}", row.assigned_to.join(", ") || __("nobody")),
    ]
      .filter(Boolean)
      .join(" · "),
    value: row.tbo_stage ?? "",
    when: date && (overdue ? date : __("Follow-up {0}", date)),
    overdue,
    to: leadLink(row.name),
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
    person: row.owner_name || undefined,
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
