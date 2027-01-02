/**
 * The Finance monthly report: the slides helpdesk.api.finance_director returns
 * (docs/finance-monthly-report.md), every figure already worded there, so the page and
 * the PDF show the same.
 */
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { ReportSection } from "../reportSections";

export type SectionKey =
  | "overview"
  | "quotations"
  | "books"
  | "invoices"
  | "owed"
  | "cash"
  | "review";
/** The report's sections, as the slides' `section`. */
export const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "overview",
    label: __("Overview"),
    about: __("Till date and this month"),
  },
  {
    key: "quotations",
    label: __("Quotations"),
    about: __("By department and this month's list"),
  },
  {
    key: "books",
    label: __("Revenue & expense"),
    about: __("Profit, expense by type and the month's expense entries"),
  },
  {
    key: "invoices",
    label: __("Invoices"),
    about: __("Invoices raised and collected"),
  },
  {
    key: "owed",
    label: __("Receivables & payables"),
    about: __("Ageing, outstanding clients and suppliers, pending bills"),
  },
  {
    key: "cash",
    label: __("Cash flow"),
    about: __("Money in and out, and account balances"),
  },
  {
    key: "review",
    label: __("Review"),
    about: __("This month against last month and till date"),
  },
];

export type Tone = "good" | "info" | "warn" | "bad";

export interface Cell {
  text: string;
  badge: Tone | null;
  tone: "good" | "bad" | null;
  dot: string | null;
  bold: boolean;
  muted: boolean;
  /** a bar that long (a percentage) in place of words */
  bar: number | null;
}

export interface TableBlock {
  kind: "table";
  span: number;
  title: string | null;
  note: string | null;
  columns: { label: string; weight: number; align: "" | "r" }[];
  rows: Cell[][];
  total: Cell[] | null;
  empty: string | null;
  /** a small table in its own card, as on the overview slides */
  plain?: boolean;
  compact?: boolean;
}

export interface Tile {
  label: string;
  value: string;
  sub: string;
  bar: number | null;
  strong: boolean;
}

export interface BarRow {
  label: string;
  parts: { share: number; color: string }[];
  text: string;
}

export interface Key {
  label: string;
  color: string;
}

export type Block =
  | { kind: "tiles"; span: number; tiles: Tile[] }
  | {
      kind: "mix";
      span: number;
      title: string;
      empty: string | null;
      groups: {
        label: string;
        summary: string;
        converted: string;
        rate: string;
        bars: { share: number; color: string; text: string }[];
      }[];
      split: {
        label: string;
        total: string;
        parts: { label: string; share: number; color: string; text: string }[];
      };
    }
  | {
      kind: "bars";
      span: number;
      title: string;
      legend: Key[];
      rows: BarRow[];
      empty: string | null;
      table?: TableBlock;
    }
  | {
      kind: "columns";
      span: number;
      title: string;
      legend: Key[];
      labels: string[];
      ticks: { value: number; label: string }[];
      series: { color: string; values: number[]; texts: string[] }[];
      empty: string | null;
    }
  | TableBlock
  | {
      kind: "ageing";
      span: number;
      title: string;
      total: string;
      counted: string;
      bands: {
        label: string;
        color: string;
        count: string;
        amount: string;
        share: number;
        share_text: string;
      }[];
    }
  | {
      kind: "review";
      span: number;
      title: string;
      labels: string[];
      rows: {
        label: string;
        now: string;
        before: string;
        till: string;
        tones?: ("good" | "bad" | null)[];
      }[];
    }
  | {
      kind: "follow";
      span: number;
      title: string;
      lines: { lead: string; text: string }[];
    };

export interface Slide {
  id: string;
  section: SectionKey;
  title: string;
  note: string;
  rows: { blocks: Block[] }[];
}

interface Scope {
  month: string;
  custom: boolean;
  first: string;
  last: string;
  label: string;
  previous_label: string;
  months: string[];
  /** the active company's name, on a site with companies */
  division: string | null;
  all_divisions: boolean;
}

export type FinanceReport =
  | (Scope & { available: false; message: string })
  | (Scope & {
      available: true;
      currency: string;
      company: string;
      slides: Slide[];
    });

export function monthLabel(month: string) {
  return dayjs(`${month}-01`).format("MMMM YYYY");
}
