/**
 * The Digital Marketing Head's monthly report: what helpdesk.api.dm_report returns
 * (docs/dm-monthly-report.md), and how its numbers are written on the page.
 */
import type { DrillRow, Metric } from "@/components/drill";
import type { Tone } from "@/components/tone";
import type { ReportSection } from "@/pages/reports/reportSections";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import { ref } from "vue";
import { formatCount, formatMoney } from "./boost";

export type SectionKey = "department" | "clients" | "team";
/** The report's sections, as the parts of helpdesk.api.dm_report.dm_deck. */
export const SECTIONS: ReportSection<SectionKey>[] = [
  {
    key: "department",
    label: __("Department"),
    about: __("Work, content, ads and leads"),
  },
  {
    key: "clients",
    label: __("Clients"),
    about: __("Each client's posts, leads and ad spend"),
  },
  {
    key: "team",
    label: __("Team"),
    about: __("Each person's tasks and performance"),
  },
];

export type Kind = "poster" | "reel" | "video";
export const KINDS: Kind[] = ["poster", "reel", "video"];
export const KIND_LABELS: Record<Kind, string> = {
  poster: __("Posters"),
  reel: __("Reels"),
  video: __("Videos"),
};

export interface Money {
  currency: string;
  amount: number;
}

export interface PlannedDelivered {
  planned: number;
  delivered: number;
}

export interface TaskCounts {
  assigned: number;
  completed: number;
  on_time: number;
  delayed: number;
  pending: number;
  overdue: number;
  completion_pct: number | null;
  on_time_pct: number | null;
}

export interface DepartmentNumbers {
  clients: number;
  campaigns: number;
  tasks: TaskCounts;
  productivity_pct: number | null;
  kinds: Record<Kind, PlannedDelivered>;
  ad_spend: Money[];
  leads: number;
  score: number | null;
  score_parts: { key: string; label: string; value: number | null }[];
}

export interface Followers {
  opening: number | null;
  closing: number | null;
  growth: number | null;
}

export interface ClientSocial {
  accounts: number;
  synced: boolean;
  platforms: { Instagram: Followers; Facebook: Followers };
  reach: number;
  views: number;
  engagements: number;
  profile_visits: number;
  link_clicks: number;
  engagement_rate: number | null;
  likes: number;
  comments: number;
  shares: number;
}

export interface ClientRow {
  customer: string;
  social: ClientSocial | null;
  leads: number;
  target: number | null;
  published: number;
  planned_total: number;
  kinds: Record<Kind, PlannedDelivered>;
  ad_spend: Money[];
  cost_per_lead: Money[];
  campaigns: {
    campaign: string;
    planned: number;
    published: number;
    on_time_pct: number | null;
    ad_spend: Money[];
  }[];
  approval: { decided: number; first_time: number; rate: number | null };
  pending: { posts: number; missed: number; tasks: number };
  score: number | null;
  on_time_pct: number | null;
}

export interface TeamRow {
  user: string;
  name: string;
  image: string | null;
  designation: string | null;
  clients: number;
  tasks: TaskCounts;
  posters: number;
  reels: number;
  videos: number;
  written: number;
  campaigns: number;
  revisions: number;
  avg_days: number | null;
  productivity_score: number | null;
  performance: number | null;
  rating: string | null;
  previous_performance: number | null;
}

export interface DmReport {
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
  insights_enabled: boolean;
  unavailable: Record<
    "expenses" | "youtube" | "google_business" | "impressions",
    string
  >;
  department: DepartmentNumbers & { previous: DepartmentNumbers };
  clients: ClientRow[];
  team: TeamRow[];
  details: Details;
}

/** What lies behind the numbers: the month's tasks, posts, boosts and campaigns. */
export interface Details {
  tasks: DetailTask[];
  posts: DetailPost[];
  boosts: DetailBoost[];
  campaigns: { customer: string | null; campaign: string }[];
  truncated: ("tasks" | "posts" | "boosts")[];
}

export interface DetailTask {
  name: string;
  subject: string;
  project: string | null;
  customer: string | null;
  users: string[];
  due: string | null;
  completed_on: string | null;
  done: boolean;
  on_time: boolean;
  delayed: boolean;
  overdue: boolean;
  kind: Kind | "written" | null;
  /** what the task counts as made, by its role (helpdesk.api.dm_report.made_kind) */
  made: Kind | "written" | null;
  revisions: number;
}

export interface DetailPost {
  name: string;
  title: string;
  customer: string | null;
  kind: Kind | "written";
  publish_on: string;
  timing: "On time" | "Late" | "Missed" | "Upcoming";
  campaign: string;
  changes: number;
}

export interface DetailBoost {
  name: string;
  customer: string | null;
  post: string | null;
  status: string;
  start_date: string;
  end_date: string | null;
  currency: string;
  spend: number;
}

/** What a drill-down lists, picked by the tile or row that opened it. */
export type DrillSpec = {
  title: string;
  customer?: string;
  /** the StatTile's props when a tile was clicked: its figure and last month's */
  tile?: Record<string, unknown>;
  /** a table cell's figure and what it counts */
  metric?: Metric;
} & (
  | {
      what: "tasks";
      state?:
        | "completed"
        | "pending"
        | "overdue"
        | "delayed"
        | "on_time"
        | "reworked";
      user?: string;
      /** finished tasks that made this (a person's posters designed, reels edited, …) */
      kind?: Kind | "written";
    }
  | { what: "posts"; kind?: Kind; delivered?: boolean; campaign?: string }
  | { what: "boosts" }
  | { what: "campaigns" }
  | { what: "clients"; by: "leads" | "spend" | "all" }
);

export interface Drill {
  title: string;
  subtitle: string;
  rows: DrillRow[];
  /** the list was cut short on the server (Details.truncated) */
  partial: boolean;
}

const dateText = (day: string | null) =>
  day ? dayjs(day).format("D MMM") : "—";

function taskState(t: DetailTask): { value: string; tone: Tone } {
  if (t.overdue) return { value: __("Overdue"), tone: "danger" };
  if (t.delayed) return { value: __("Late"), tone: "warning" };
  if (t.on_time) return { value: __("On time"), tone: "success" };
  if (t.done) return { value: __("Done"), tone: "success" };
  return { value: __("Pending"), tone: "neutral" };
}

const TIMING: Record<DetailPost["timing"], { value: string; tone: Tone }> = {
  "On time": { value: __("On time"), tone: "success" },
  Late: { value: __("Late"), tone: "warning" },
  Missed: { value: __("Missed"), tone: "danger" },
  Upcoming: { value: __("Upcoming"), tone: "neutral" },
};

const KIND_NAMES: Record<string, string> = {
  poster: __("Poster"),
  reel: __("Reel"),
  video: __("Video"),
  written: __("Written"),
};

const joined = (...parts: (string | null | undefined)[]) =>
  parts.filter(Boolean).join(" · ");

/** The rows behind a tile or row of the report, in words. */
export function buildDrill(spec: DrillSpec, report: DmReport): Drill {
  const d = report.details;
  const ofClient = (c: string | null) => !spec.customer || c === spec.customer;
  const names = Object.fromEntries(report.team.map((p) => [p.user, p.name]));
  let rows: DrillRow[] = [];
  let partial = false;

  if (spec.what === "tasks") {
    partial = d.truncated.includes("tasks");
    rows = d.tasks
      .filter(
        (t) =>
          ofClient(t.customer) &&
          (!spec.user || t.users.includes(spec.user)) &&
          (!spec.kind || (t.done && t.made === spec.kind)) &&
          (spec.state === "completed"
            ? t.done
            : spec.state === "pending"
            ? !t.done
            : spec.state === "overdue"
            ? t.overdue
            : spec.state === "delayed"
            ? t.delayed
            : spec.state === "on_time"
            ? t.on_time
            : spec.state === "reworked"
            ? t.revisions > 0
            : true)
      )
      .map((t) => ({
        key: t.name,
        title: t.subject || t.name,
        meta: joined(
          t.customer,
          t.users.map((u) => names[u] || u).join(", "),
          __("due {0}", dateText(t.due)),
          t.completed_on ? __("done {0}", dateText(t.completed_on)) : null
        ),
        ...taskState(t),
      }));
  } else if (spec.what === "posts") {
    partial = d.truncated.includes("posts");
    rows = d.posts
      .filter(
        (p) =>
          ofClient(p.customer) &&
          (!spec.kind || p.kind === spec.kind) &&
          (!spec.delivered || ["On time", "Late"].includes(p.timing)) &&
          (!spec.campaign ||
            p.campaign.toLowerCase() === spec.campaign.toLowerCase())
      )
      .map((p) => ({
        key: p.name,
        title: p.title || p.name,
        meta: joined(
          p.customer,
          KIND_NAMES[p.kind],
          dateText(p.publish_on),
          p.campaign
        ),
        ...TIMING[p.timing],
      }));
  } else if (spec.what === "boosts") {
    partial = d.truncated.includes("boosts");
    const titles = Object.fromEntries(d.posts.map((p) => [p.name, p.title]));
    rows = d.boosts
      .filter((b) => ofClient(b.customer))
      .map((b) => ({
        key: b.name,
        title: (b.post && titles[b.post]) || b.post || b.name,
        meta: joined(
          b.customer,
          `${dateText(b.start_date)} – ${dateText(b.end_date)}`,
          b.status
        ),
        value: formatMoney(b.spend, b.currency),
        tone: "neutral",
      }));
  } else if (spec.what === "campaigns") {
    rows = d.campaigns
      .filter((c) => ofClient(c.customer))
      .map((c) => ({
        key: `${c.customer}|${c.campaign}`,
        title: c.campaign,
        meta: c.customer || "—",
        value: "",
        tone: "neutral",
      }));
  } else {
    const by = spec.by;
    rows = report.clients
      .filter((c) =>
        by === "leads" ? c.leads : by === "spend" ? c.ad_spend.length : true
      )
      .map((c) => ({
        key: c.customer,
        title: c.customer,
        meta:
          by === "leads" && c.cost_per_lead.length
            ? __("{0} a lead", moneyText(c.cost_per_lead))
            : __("{0} of {1} posts published", c.published, c.planned_total),
        value:
          by === "leads"
            ? __("{0} leads", countText(c.leads))
            : by === "spend"
            ? moneyText(c.ad_spend)
            : countText(c.planned_total),
        tone: "neutral",
      }));
  }

  return {
    title: spec.title,
    subtitle: joined(
      spec.customer,
      report.label,
      __("{0} items", countText(rows.length))
    ),
    rows,
    partial,
  };
}

/** Whether the report on screen covers a custom range, for how a change is worded. */
export const customPeriod = ref(false);

/** "12 last month", or "12 in the previous period" for a custom range. */
export function beforeText(value: string) {
  return customPeriod.value
    ? __("{0} in the previous period", value)
    : __("{0} last month", value);
}

export const monthLabel = (month: string) =>
  dayjs(`${month}-01`).format("MMMM YYYY");

/** Every currency's amount, or "—" when nothing was spent. */
export function moneyText(amounts: Money[]) {
  return amounts.length
    ? amounts.map((m) => formatMoney(m.amount, m.currency)).join(" + ")
    : "—";
}

export function countText(n: number | null | undefined) {
  return n == null ? "—" : formatCount(n);
}

/** A signed change, e.g. "+120" or "−8"; "—" when either end is unknown. */
export function growthText(n: number | null | undefined) {
  if (n == null) return "—";
  return n > 0 ? `+${formatCount(n)}` : n < 0 ? `−${formatCount(-n)}` : "0";
}
