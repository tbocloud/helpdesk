/**
 * The Client report's shapes and helpers: the social numbers from
 * helpdesk.api.client_report (docs/client-report.md), the periods, and why an account's
 * numbers are missing.
 */
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";

export type Platform = "Facebook" | "Instagram";
export type SeriesField =
  | "reach"
  | "views"
  | "engagements"
  | "follows"
  | "unfollows"
  | "messages";
export type Period =
  | "last_28_days"
  | "this_week"
  | "last_week"
  | "this_month"
  | "last_month"
  | "custom";
export type Tone = "good" | "attention" | "info";

export interface Account {
  project: string;
  facebook_page_name: string | null;
  instagram_username: string | null;
  insights_allowed: boolean;
  insights_synced_on: string | null;
  insights_error: string | null;
  can_sync: boolean;
  messages_allowed: boolean;
}
export interface Totals {
  reach: number;
  views: number;
  engagements: number;
  profile_visits: number;
  link_clicks: number;
  messages: number;
  net_follows: number;
}
export interface ContentTotals {
  posts: number;
  videos: number;
  video_views: number;
  likes: number;
  comments: number;
  shares: number;
  saves: number;
}
export interface PlatformSummary {
  platform: Platform;
  current: Totals;
  previous: Totals | null;
  followers: number | null;
  follows_counted: boolean;
  followers_before: number | null;
  content: ContentTotals;
  engagement_rate: number | null;
  /** why this platform can't give a number, by field */
  unavailable: Partial<Record<string, string>>;
}
export interface Post {
  name: string;
  platform: Platform;
  kind: string | null;
  posted_on: string;
  caption: string | null;
  permalink: string | null;
  thumbnail_url: string | null;
  reach: number;
  views: number;
  reactions: number;
  comments: number;
  shares: number;
  saves: number;
  interactions: number;
  content_post: string | null;
  insights_note: string | null;
}
export interface Social {
  platforms: PlatformSummary[];
  days: string[];
  series: Record<Platform, Record<SeriesField, number[]>>;
  posts: Post[];
  /** the period's posts, most interactions first */
  by_engagement: Post[];
  formats: FormatRate[];
  best_times: BestTimes;
  audience: Partial<Record<Platform, Audience>>;
  audience_unavailable: Partial<Record<Platform, string>>;
  content: ContentTotals;
  engagement_rate: number | null;
  unavailable: Partial<Record<string, string>>;
}
export interface FormatRate {
  platform: Platform;
  kind: string;
  posts: number;
  reach: number;
  interactions: number;
  /** interactions per person reached, in percent */
  rate: number;
}
export interface BestTimes {
  since: string;
  slot_hours: number;
  /** weekday 0 = Monday; slot 0 = from midnight, in `slot_hours` */
  slots: { weekday: number; slot: number; posts: number; rate: number }[];
}
/** followers by value: age ("18-24"), gender ("F", "M", "U") and city */
export type Audience = Partial<
  Record<"age" | "gender" | "city", Record<string, number>>
>;
export interface Calendar {
  summary: {
    posts: number;
    published: number;
    missed: number;
    upcoming: number;
    on_time_pct: number | null;
  };
  approvals: Record<string, number>;
  tasks: { pending: number; overdue: number };
}
export interface ClientReport {
  insights_enabled: boolean;
  clients: { customer: string; accounts: number }[];
  selected: string | null;
  report: ClientReportData | null;
}
/** One client's report for a period (client_report.build). */
export interface ClientReportData {
  accounts: Account[];
  social: Social | null;
  calendar: Calendar;
  highlights: { tone: Tone; text: string }[];
}

export interface AccountNotice {
  project: string;
  name: string;
  tone: "info" | "attention";
  text: string;
  /** the fix is on the project's Meta tab */
  fix: boolean;
}

// weeks run Monday to Sunday, whatever dayjs's locale says
export function mondayOf(day: dayjs.Dayjs) {
  return day.subtract((day.day() + 6) % 7, "day").startOf("day");
}
export function periodRange(
  period: Exclude<Period, "custom">
): [string, string] {
  const today = dayjs();
  const [from, to] = {
    last_28_days: [today.subtract(28, "day"), today.subtract(1, "day")],
    this_week: [mondayOf(today), mondayOf(today).add(6, "day")],
    last_week: [
      mondayOf(today).subtract(7, "day"),
      mondayOf(today).subtract(1, "day"),
    ],
    this_month: [today.startOf("month"), today.endOf("month")],
    last_month: [
      today.subtract(1, "month").startOf("month"),
      today.subtract(1, "month").endOf("month"),
    ],
  }[period];
  return [from.format("YYYY-MM-DD"), to.format("YYYY-MM-DD")];
}

export function accountName(a: Account) {
  return [
    a.facebook_page_name,
    a.instagram_username && `@${a.instagram_username}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** What stops each account's numbers, one line each. */
export function accountNotices(accounts: Account[]): AccountNotice[] {
  return accounts.flatMap((a) => {
    const notice = (tone: AccountNotice["tone"], text: string, fix = false) => [
      { project: a.project, name: accountName(a), tone, text, fix },
    ];
    if (!a.insights_allowed)
      return notice(
        "attention",
        __(
          "the client hasn't allowed Meta to share these numbers. Connect Meta again from the project and allow the insights permissions."
        ),
        true
      );
    if (a.insights_error) return notice("attention", a.insights_error);
    if (!a.insights_synced_on)
      return notice(
        "info",
        __(
          "the first sync is running: the last 90 days arrive in a few minutes. Reload then."
        )
      );
    return [];
  });
}

// the fewest people a day must reach for its engagement rate to be drawn
export const MIN_RATE_REACH = 20;
