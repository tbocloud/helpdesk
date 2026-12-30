/**
 * The CEO report: what helpdesk.api.ceo_report returns (docs/ceo-report.md), and the
 * icon and the full report behind each part. The server words every card and note, since
 * the slides show the same ones.
 */
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { Component } from "vue";
import type { RouteLocationRaw } from "vue-router";
import LucideAlarmClock from "~icons/lucide/alarm-clock";
import LucideBadgeCheck from "~icons/lucide/badge-check";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideCalendarX from "~icons/lucide/calendar-x";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideFileText from "~icons/lucide/file-text";
import LucideFolderKanban from "~icons/lucide/folder-kanban";
import LucideGauge from "~icons/lucide/gauge";
import LucideHeartHandshake from "~icons/lucide/heart-handshake";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideLandmark from "~icons/lucide/landmark";
import LucideListChecks from "~icons/lucide/list-checks";
import LucideMegaphone from "~icons/lucide/megaphone";
import LucidePlane from "~icons/lucide/plane";
import LucideReceipt from "~icons/lucide/receipt";
import LucideShieldCheck from "~icons/lucide/shield-check";
import LucideTicket from "~icons/lucide/ticket";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import LucideTrophy from "~icons/lucide/trophy";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUsers from "~icons/lucide/users";
import LucideWallet from "~icons/lucide/wallet";
import type { ReportSection } from "../reportSections";
import type { Observation } from "../sales/salesReport";

export type PartKey =
  | "sales"
  | "finance"
  | "people"
  | "projects"
  | "support"
  | "marketing";
export type Status = "success" | "warning" | "danger";

export interface CeoCard {
  key: string;
  label: string;
  value: string;
  sub: string;
  hint: string;
  tone: Status | null;
  delta: number | null;
  delta_text: string | null;
  /** the bare figures behind the change, and last month's in words; null without one */
  now: number | null;
  before: number | null;
  before_text: string | null;
}

export interface CeoChartData {
  key: string;
  title: string;
  kind: "bars" | "donut";
  rows: { label: string; value: number; text: string; tone: Tone }[];
  /** why there is nothing to draw */
  empty: string;
  note: string;
}

export interface CeoPart {
  key: PartKey;
  title: string;
  available: boolean;
  /** why there are no figures, when `available` is false */
  reason: string | null;
  status: Status | null;
  /** the department's headline figure out of 100 */
  ring: { percent: number; label: string } | null;
  cards: CeoCard[];
  notes: Observation[];
  charts: CeoChartData[];
  /** the department's best people, first first */
  top: {
    title: string;
    about: string;
    people: { user: string; name: string; value: string; sub: string }[];
  } | null;
  /** the month these figures are of */
  month: string;
  months: string[];
}

/** A part as the page asks for it. */
export interface PartRequest<T = CeoPart> {
  data?: T;
  loading: boolean;
  error?: unknown;
  reload: () => void;
}

interface Champion {
  user: string;
  name: string;
  score: number;
}

/** helpdesk.api.ceo_report.get_scoreboard: only the best are named. */
export interface CeoScoreboardData {
  month: string;
  closed: boolean;
  top: (Champion & { department: string | null })[];
  departments: (Champion & { department: string })[];
  champions: (Champion & { month: string })[];
}

/** The parts in the page's order, each with the report its figures come from. */
export const PARTS: (ReportSection<PartKey> & {
  icon: Component;
  /** the department's colour in the command center palette (theme.css) */
  color: string;
  linkLabel: string;
  link: (month: string) => RouteLocationRaw;
})[] = [
  {
    key: "sales",
    label: __("Sales"),
    about: __("Leads, meetings, proposals and wins"),
    icon: LucideTrendingUp,
    color: "var(--cc-blue)",
    linkLabel: __("Open Sales Head report"),
    link: (month) => ({ name: "SalesHeadReport", query: { month } }),
  },
  {
    key: "finance",
    label: __("Accounts"),
    about: __("Invoices, collections, costs and cash"),
    icon: LucideLandmark,
    color: "var(--cc-green)",
    linkLabel: __("Open Finance report"),
    link: (month) => ({ name: "FinanceReport", query: { month } }),
  },
  {
    key: "people",
    label: __("HR"),
    about: __("Performance, hours, leave and hiring"),
    icon: LucideUsers,
    color: "var(--cc-violet)",
    linkLabel: __("Open HR report"),
    link: (month) => ({ name: "HrReport", query: { month } }),
  },
  {
    key: "projects",
    label: __("Projects"),
    about: __("Progress, delays and payments"),
    icon: LucideFolderKanban,
    color: "var(--cc-cyan)",
    linkLabel: __("Open Project report"),
    link: (month) => ({
      name: "ProjectReport",
      query: {
        period: "custom",
        from: `${month}-01`,
        to: dayjs(`${month}-01`).endOf("month").format("YYYY-MM-DD"),
      },
    }),
  },
  {
    key: "support",
    label: __("Support"),
    about: __("Tickets, SLA and customer health"),
    icon: LucideTicket,
    color: "var(--cc-orange)",
    linkLabel: __("Open tickets"),
    link: () => ({ name: "TicketsAgent" }),
  },
  {
    key: "marketing",
    label: __("Marketing"),
    about: __("Lead sources and client posts"),
    icon: LucideMegaphone,
    color: "var(--cc-pink)",
    linkLabel: __("Open Digital Marketing report"),
    link: (month) => ({ name: "ContentDmReport", query: { month } }),
  },
];

export const STATUS_LABELS: Record<Status, string> = {
  success: __("On track"),
  warning: __("Watch"),
  danger: __("Act now"),
};

/** How a department is doing, in words; nothing until its figures are in. */
export function statusText({ data, error }: PartRequest) {
  if (error) return __("Couldn't load");
  if (!data) return __("Loading");
  return data.status ? STATUS_LABELS[data.status] : __("Not available");
}

/** By the card's key in ceo_report.py. */
export const CARD_ICONS: Record<string, Component> = {
  invoiced: LucideReceipt,
  collected: LucideCircleCheck,
  outstanding: LucideHourglass,
  costs: LucideWallet,
  net_cash: LucideTrendingUp,
  cash: LucideLandmark,
  cover: LucideShieldCheck,
  per_person: LucideUsers,
  new_leads: LucideUserPlus,
  pipeline: LucideTrendingUp,
  meetings: LucideCalendarCheck,
  proposals: LucideFileText,
  won: LucideTrophy,
  follow_ups: LucideAlarmClock,
  people: LucideUsers,
  score: LucideBadgeCheck,
  utilization: LucideGauge,
  on_time: LucideListChecks,
  leave: LucidePlane,
  need_support: LucideHeartHandshake,
  open: LucideFolderKanban,
  delayed: LucideCalendarX,
  progress: LucideGauge,
  attention: LucideTriangleAlert,
  payments: LucideReceipt,
  amc: LucideShieldCheck,
  tickets: LucideTicket,
  resolved: LucideCircleCheck,
  open_tickets: LucideHourglass,
  sla: LucideShieldCheck,
  source_leads: LucideUserPlus,
  best_source: LucideTrophy,
  published: LucideMegaphone,
  posts_on_time: LucideCalendarCheck,
};
