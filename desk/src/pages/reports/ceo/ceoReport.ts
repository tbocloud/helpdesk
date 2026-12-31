/**
 * The CEO report: what helpdesk.api.ceo_report returns (docs/ceo-report.md), and the
 * icon and the full report behind each part. The server words every card and note, since
 * the slides show the same ones.
 */
import type { Tone } from "@/components/tone";
import {
  ticketsLink,
  type TicketCondition,
} from "@/pages/ticket/ticketFilters";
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
  /** the cards and charts with nothing to show this month, and why */
  missing: { label: string; reason: string }[];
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

/** One section of a department's own report, for the month. */
function reportSection(
  key: PartKey,
  section: string,
  query: Record<string, string> = {}
): (month: string) => RouteLocationRaw {
  const { link } = PARTS.find((p) => p.key === key)!;
  return (month) => {
    const to = link(month) as { name: string; query: Record<string, string> };
    return { ...to, query: { ...to.query, section, ...query } };
  };
}

/** The Leads list behind a sales figure: the month's, or as of now. */
function leadsBehind(metric: string, inMonth = true) {
  return (month: string, source?: string): RouteLocationRaw => {
    const last = dayjs(`${month}-01`).endOf("month");
    const today = dayjs();
    return {
      name: "Leads",
      query: {
        view: "all",
        metric,
        source,
        ...(inMonth
          ? {
              period: "custom",
              from: `${month}-01`,
              to: (last.isAfter(today) ? today : last).format("YYYY-MM-DD"),
            }
          : {}),
      },
    };
  };
}

/** The month's tickets, by the day of `field`. */
function ticketsIn(field: string, more: TicketCondition[] = []) {
  return (month: string): RouteLocationRaw =>
    ticketsLink([
      [field, ">=", `${month}-01`],
      [field, "<", dayjs(`${month}-01`).add(1, "month").format("YYYY-MM-DD")],
      ...more,
    ]);
}
const RESOLVED: TicketCondition = ["status_category", "=", "Resolved"];

/** What each number card opens, by its key: the records it counts where a list can show
 * just those, else the section of the report it is read from. */
const CARD_LINKS: Record<
  string,
  (month: string, value: string) => RouteLocationRaw
> = {
  invoiced: reportSection("finance", "billing"),
  collected: reportSection("finance", "receivables"),
  outstanding: reportSection("finance", "receivables"),
  costs: reportSection("finance", "costs"),
  net_cash: reportSection("finance", "cash"),
  cash: reportSection("finance", "cash"),
  cover: reportSection("finance", "cash"),
  per_person: reportSection("finance", "costs"),
  new_leads: (month) => leadsBehind("new")(month),
  // a past month's pipeline is kept by stage only, so the report shows it
  pipeline: (month) =>
    month === dayjs().format("YYYY-MM")
      ? leadsBehind("open", false)(month)
      : reportSection("sales", "pipeline")(month),
  meetings: (month) => leadsBehind("meetings")(month),
  proposals: (month) => leadsBehind("quotations")(month),
  won: (month) => leadsBehind("won")(month),
  follow_ups: (month) => leadsBehind("overdue", false)(month),
  people: reportSection("people", "people"),
  score: reportSection("people", "people"),
  utilization: reportSection("people", "people"),
  on_time: reportSection("people", "timeliness"),
  leave: reportSection("people", "leave"),
  need_support: reportSection("people", "metrics"),
  open: reportSection("projects", "projects"),
  delayed: reportSection("projects", "projects", { status: "delayed" }),
  progress: reportSection("projects", "projects"),
  attention: reportSection("projects", "insights"),
  payments: reportSection("projects", "finance"),
  amc: reportSection("projects", "amc"),
  tickets: ticketsIn("creation"),
  resolved: ticketsIn("resolution_date", [RESOLVED]),
  open_tickets: () => ticketsLink([["status_category", "=", "Open"]]),
  sla: ticketsIn("creation", [RESOLVED]),
  source_leads: (month) => leadsBehind("new")(month),
  // the leads with no source can't be listed apart
  best_source: (month, value) =>
    leadsBehind("new")(month, value === __("No source") ? undefined : value),
  published: reportSection("marketing", "clients"),
  posts_on_time: reportSection("marketing", "clients"),
};

export const cardLink = (card: CeoCard, month: string) =>
  CARD_LINKS[card.key]?.(month, card.value);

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
