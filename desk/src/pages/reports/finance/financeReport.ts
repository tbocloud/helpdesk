/**
 * The Finance monthly report: what helpdesk.api.finance_report returns
 * (docs/finance-monthly-report.md), and how its figures are written on the page.
 */
import type { Metric } from "@/components/drill";
import { __ } from "@/translation";
import type { ReviewCard } from "../ReviewCards.vue";
import type { ReportSection } from "../reportSections";
import { dayjs } from "frappe-ui";
import { formatCount, formatMoney } from "@/pages/content/boost";

export type SectionKey =
  | "summary"
  | "receivables"
  | "billing"
  | "costs"
  | "cash"
  | "review";
/** The report's sections, as the parts of helpdesk.api.finance_report.finance_deck. */
export const SECTIONS: ReportSection<SectionKey>[] = [
  { key: "summary", label: __("Summary"), about: __("The period's totals") },
  {
    key: "receivables",
    label: __("Receivables"),
    about: __("Who owes what, and expected collections"),
  },
  {
    key: "billing",
    label: __("Quotes & invoices"),
    about: __("Quotations and invoices raised"),
  },
  {
    key: "costs",
    label: __("Payroll & expenses"),
    about: __("Salaries, spending and unpaid supplier bills"),
  },
  {
    key: "cash",
    label: __("Cash flow"),
    about: __("Money in and out, and account balances"),
  },
  {
    key: "review",
    label: __("Review"),
    about: __("This period against the one before"),
  },
];

export type Bucket = "not_due" | "0_30" | "31_60" | "61_90" | "90_plus";
export const BUCKETS: Bucket[] = [
  "not_due",
  "0_30",
  "31_60",
  "61_90",
  "90_plus",
];
export const BUCKET_LABELS: Record<Bucket, string> = {
  not_due: __("Not due"),
  "0_30": __("1–30 days"),
  "31_60": __("31–60 days"),
  "61_90": __("61–90 days"),
  "90_plus": __("90+ days"),
};

export interface Summary {
  quotation_value: number;
  quotations: number;
  invoiced: number;
  invoices: number;
  advances: number;
  collected: number;
  outstanding: number;
  expected_collections: number;
  expenses: number;
  payroll: number;
  payables: number;
  opening_balance: number;
  closing_balance: number;
  net_cash_flow: number;
}

export interface Receivable {
  customer: string;
  /** the client's name (the ERP site sends it from TBO Smart v1.39.1; else absent) */
  customer_name?: string;
  invoiced: number;
  collected: number;
  outstanding: number;
  buckets: Partial<Record<Bucket, number>>;
  oldest_due: string | null;
}

export interface Quotation {
  name: string;
  customer: string;
  customer_name?: string;
  date: string;
  grand_total: number;
  status: string;
  group: "accepted" | "pending" | "lost" | null;
}

export interface Invoice {
  name: string;
  customer: string;
  customer_name?: string;
  posting_date: string;
  due_date: string | null;
  grand_total: number;
  outstanding_amount: number;
  status: string;
  group: "paid" | "partly_paid" | "unpaid" | "credit" | null;
}

export interface CountAmount {
  count: number;
  amount: number;
}

export type Row = Record<string, unknown>;

export interface FinanceReport {
  available: boolean;
  message?: string;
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
  unavailable: Record<string, string>;
  /** the active division whose ERP site the figures are from; null on "All divisions" */
  division: string | null;
  /** "All companies": no figures (`available` is false), a company has to be picked */
  all_divisions: boolean;
  currency: string;
  company: string | null;
  access: { salaries: boolean };
  summary: Summary;
  previous: Partial<Summary>;
  receivables: Receivable[];
  forecast: {
    customer: string;
    customer_name?: string;
    invoice: string;
    due_date: string | null;
    amount: number;
  }[];
  quotations: Quotation[];
  invoices: Invoice[];
  quotation_counts: Record<
    "all" | "accepted" | "pending" | "lost",
    CountAmount
  >;
  invoice_counts: Record<
    "all" | "paid" | "partly_paid" | "unpaid" | "credit",
    CountAmount
  >;
  payroll: {
    by_department: {
      department: string;
      employees: number;
      gross: number;
      net: number;
    }[];
    rows: Row[] | null;
  };
  expenses: {
    by_category: { category: string; amount: number; budget: number | null }[];
    claims: number;
    purchase_invoices: number;
  };
  payables: {
    supplier: string;
    supplier_name?: string;
    invoice: string;
    due_date: string | null;
    outstanding: number;
  }[];
  cash_flow: {
    inflow: number;
    outflow: number;
    net: number;
    opening: number;
    closing: number;
    by_account: { account: string; opening: number; closing: number }[];
  };
  /** section 9: per summary its figures this month and last month */
  review: ReviewCard<ReviewDrill>[];
}

/** What a review row opens (helpdesk.api.finance_report.review). */
export type ReviewDrill =
  | "invoices"
  | "collected"
  | "outstanding"
  | "late"
  | "very_late"
  | "expected"
  | "payroll"
  | "expenses"
  | "payables"
  | "accounts";

/** A column of a table of rows: how its cells are written. */
export interface Column {
  key: string;
  label: string;
  kind?: "text" | "money" | "date" | "count";
  /** the row's field with the name to show for an ID (e.g. customer_name for C25024);
   * the ID is shown under it */
  nameKey?: string;
}

/** A cell's name and, under it, its ID when the two differ (a client or a supplier). */
export function partyText(row: Row, column: Column) {
  const id = row[column.key] == null ? "" : String(row[column.key]);
  const name =
    column.nameKey && row[column.nameKey] ? String(row[column.nameKey]) : id;
  return { name: name || "—", id: name !== id ? id : "" };
}

/** What a clicked figure opens: the rows behind it. */
export interface Drill {
  title: string;
  subtitle?: string;
  /** figures shown above the rows, e.g. a client's ageing */
  facts?: { label: string; value: string }[];
  /** the StatTile's props when a tile was clicked: its figure and last month's */
  tile?: Record<string, unknown>;
  /** a review row's figure, what it counts and last month's */
  metric?: Metric;
  columns: Column[];
  rows: Row[];
  empty: string;
}

export { monthLabel } from "@/pages/content/dmReport";

export function moneyText(amount: number | null | undefined, currency: string) {
  return amount == null ? "—" : formatMoney(amount, currency);
}

export function dateText(day: string | null | undefined) {
  return day ? dayjs(day).format("D MMM YYYY") : "—";
}

export function cellText(value: unknown, column: Column, currency: string) {
  if (value == null || value === "") return "—";
  if (column.kind === "money") return moneyText(Number(value), currency);
  if (column.kind === "date") return dateText(String(value));
  if (column.kind === "count") return formatCount(Number(value));
  return String(value);
}

export function overdue(row: Receivable, from: Bucket[] = BUCKETS.slice(1)) {
  return from.reduce((sum, key) => sum + (row.buckets[key] ?? 0), 0);
}

export const pct = (part: number, whole: number) =>
  whole ? Math.round((part * 100) / whole) : null;

/** The columns of each kind of row the report lists. */
export const COLUMNS: Record<string, Column[]> = {
  invoices: [
    { key: "name", label: __("Invoice") },
    { key: "customer", label: __("Client"), nameKey: "customer_name" },
    { key: "posting_date", label: __("Date"), kind: "date" },
    { key: "due_date", label: __("Due"), kind: "date" },
    { key: "grand_total", label: __("Value"), kind: "money" },
    { key: "outstanding_amount", label: __("Outstanding"), kind: "money" },
    { key: "status", label: __("Status") },
  ],
  quotations: [
    { key: "name", label: __("Quotation") },
    { key: "customer", label: __("Client"), nameKey: "customer_name" },
    { key: "date", label: __("Date"), kind: "date" },
    { key: "grand_total", label: __("Value"), kind: "money" },
    { key: "status", label: __("Status") },
  ],
  receivables: [
    { key: "customer", label: __("Client"), nameKey: "customer_name" },
    { key: "invoiced", label: __("Invoiced"), kind: "money" },
    { key: "collected", label: __("Collected"), kind: "money" },
    { key: "outstanding", label: __("Outstanding"), kind: "money" },
    { key: "overdue", label: __("Overdue"), kind: "money" },
    { key: "oldest_due", label: __("Oldest due"), kind: "date" },
  ],
  forecast: [
    { key: "customer", label: __("Client"), nameKey: "customer_name" },
    { key: "invoice", label: __("Invoice") },
    { key: "due_date", label: __("Due"), kind: "date" },
    { key: "amount", label: __("Expected"), kind: "money" },
  ],
  payables: [
    { key: "supplier", label: __("Supplier"), nameKey: "supplier_name" },
    { key: "invoice", label: __("Bill") },
    { key: "due_date", label: __("Due"), kind: "date" },
    { key: "outstanding", label: __("Outstanding"), kind: "money" },
  ],
  expenses: [
    { key: "category", label: __("Category") },
    { key: "amount", label: __("Spent"), kind: "money" },
    { key: "budget", label: __("Budget"), kind: "money" },
  ],
  payroll: [
    { key: "department", label: __("Department") },
    { key: "employees", label: __("Employees"), kind: "count" },
    { key: "gross", label: __("Gross"), kind: "money" },
    { key: "net", label: __("Net"), kind: "money" },
  ],
  salaries: [
    { key: "employee_name", label: __("Employee") },
    { key: "department", label: __("Department") },
    { key: "designation", label: __("Designation") },
    { key: "gross", label: __("Gross"), kind: "money" },
    { key: "net", label: __("Net"), kind: "money" },
  ],
  accounts: [
    { key: "account", label: __("Account") },
    { key: "opening", label: __("Opening"), kind: "money" },
    { key: "closing", label: __("Closing"), kind: "money" },
  ],
};

/** Receivables with their overdue total, for the tables. */
export function receivableRows(report: FinanceReport): Row[] {
  return report.receivables.map((r) => ({ ...r, overdue: overdue(r) }));
}
