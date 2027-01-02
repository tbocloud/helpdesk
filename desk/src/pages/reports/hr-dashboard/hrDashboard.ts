/** The HR dashboard's data (helpdesk.api.hr_dashboard) and its formatting. */
import type { Tone } from "@/components/tone";
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { RouteLocationRaw } from "vue-router";

export {
  LEVEL_LABELS,
  LEVEL_TONES,
  moneyText,
  numberText,
  pctText,
} from "../hr/hrReport";

export type Level = "Excellent" | "Good" | "Average" | "Needs improvement";
export const LEVELS: Level[] = [
  "Excellent",
  "Good",
  "Average",
  "Needs improvement",
];

/** A score's level: helpdesk.api.dm_report.RATINGS. */
export function levelOf(score: number | null): Level | null {
  if (score == null) return null;
  if (score >= 90) return "Excellent";
  if (score >= 75) return "Good";
  if (score >= 60) return "Average";
  return "Needs improvement";
}

/** A level's colour in the bars that set the levels side by side (Good apart from
 * Excellent), always with the level's name beside it or on hover. */
export const LEVEL_BAR_TONES: Record<Level | "Not rated", Tone> = {
  Excellent: "success",
  Good: "info",
  Average: "warning",
  "Needs improvement": "danger",
  "Not rated": "neutral",
};

export type LeaveToday = {
  user: string;
  name: string;
  department: string | null;
  designation: string | null;
  leave_type: string | null;
  from_date: string;
  to_date: string;
  half_day: boolean;
  back_on: string;
};

export type UpcomingLeave = {
  user: string;
  name: string;
  department: string | null;
  leave_type: string | null;
  from_date: string;
  to_date: string;
  days: number;
  starts_in: number;
};

export type Member = {
  user: string;
  name: string;
  designation: string | null;
  hours: number;
  available_hours: number;
  utilization_pct: number | null;
  compliance_pct: number | null;
  score: number | null;
  level: Level | null;
  leave_days: number;
  overtime: number;
  completed: number;
  assigned: number;
  overdue: number;
  today: number;
};

export type LevelCounts = Record<Level | "Not rated", number>;

export type Department = {
  department: string;
  people: number;
  hours: number;
  available_hours: number;
  utilization_pct: number | null;
  compliance_pct: number | null;
  score: number | null;
  overtime: number;
  on_leave_today: number;
  logged_today: number;
  levels: LevelCounts;
  members: Member[];
};

export type PersonBrief = {
  user: string;
  name: string;
  department: string | null;
  score: number | null;
  level: Level | null;
  completed: number;
  overdue: number;
  why?: string[];
};

export type Anniversary = {
  employee: string;
  user: string | null;
  name: string;
  department: string | null;
  designation: string | null;
  date_of_joining: string;
  date: string;
  years: number;
  in_days: number;
};

export type Dashboard = {
  today: string;
  working_day: boolean;
  month: string;
  erp: {
    available: boolean;
    reason: string | null;
    salaries?: boolean;
    employees_from: "erp" | "hub" | null;
  };
  currency: string | null;
  headcount: number;
  /** hours the listed people logged from Monday to today */
  week_hours: number;
  today_status: {
    /** Listed people who signed in to the hub today and aren't on leave all day. */
    present: number;
    /** by name; a half day who signed in is present */
    present_people: TodayPerson[];
    /** everyone else not on leave, an employee without a hub account included */
    not_present_people: TodayPerson[];
    on_leave: number;
    half_day: number;
    logged: number;
    not_logged: number;
    people_on_leave: LeaveToday[];
    not_logged_people: {
      user: string;
      name: string;
      department: string | null;
    }[];
  };
  leave: {
    days: number;
    people: number;
    by_type: { label: string; days: number }[];
    by_department: { label: string; days: number }[];
    per_person: {
      user: string;
      name: string;
      department: string | null;
      days: number;
      instances: number;
      balance: Record<string, number> | null;
    }[];
    upcoming: UpcomingLeave[];
    balances_from_erp: boolean;
  };
  departments: Department[];
  performance: {
    score: number | null;
    rated: number;
    levels: LevelCounts;
    top: PersonBrief[];
    support: PersonBrief[];
  };
  anniversaries: {
    available: boolean;
    reason: string | null;
    rows: Anniversary[];
  };
  hr_people: number;
};

/** A chip on the dashboard's hero: a count worth a look today, linking to its step. */
export type HeroChip = {
  count: number | string;
  text: string;
  to: RouteLocationRaw;
  /** something waiting on HR: amber, with an icon */
  attention?: boolean;
};

/** What every ERP part may answer instead of its data. */
export type PartProblem = {
  error?: string;
  missing?: string;
  restricted?: boolean;
};

export type Recruitment = PartProblem & {
  openings: {
    name: string;
    job_title: string | null;
    designation: string | null;
    department: string | null;
    location: string | null;
    employment_type: string | null;
    vacancies: number | null;
    applicants: number;
    by_status: Record<string, number>;
    posted_on: string | null;
    closes_on: string | null;
    days_open: number | null;
  }[];
  pipeline: Record<string, number>;
  upcoming_interviews: Interview[];
  recent_results: Interview[];
  offers: {
    name: string;
    applicant_name: string | null;
    designation: string | null;
    status: string | null;
    offer_date: string;
  }[];
  totals: {
    openings: number;
    vacancies: number;
    applicants: number;
    interviews_this_week: number;
    interviews_upcoming: number;
    offers_waiting: number;
    offers_accepted: number;
  };
};

export type Interview = {
  name: string;
  applicant_name: string;
  job_opening: string | null;
  designation: string | null;
  interview_round: string | null;
  scheduled_on: string;
  from_time: string | null;
  to_time: string | null;
  status: string | null;
};

export type PayTotals = { gross: number; deductions: number; net: number };

export type Payroll = PartProblem & {
  currency: string | null;
  period:
    | (PayTotals & {
        start: string;
        end: string | null;
        slips: number;
        submitted: number;
        draft: number;
      })
    | null;
  previous: (PayTotals & { start: string; slips: number }) | null;
  /** the net pay of the last six periods, oldest first */
  history?: { start: string; net: number }[];
  /** this month's Additional Salary entries; null without the doctype */
  additional?: number | null;
  by_department: {
    department: string;
    people: number;
    gross: number;
    net: number;
  }[];
};

export type Appraisals = PartProblem & {
  cycle: {
    name: string;
    title: string;
    start_date: string | null;
    end_date: string | null;
    status: string | null;
  } | null;
  count?: number;
  in_progress?: number;
  self_due?: number;
  /** null when the site has no Goal / Employee Performance Feedback */
  goals_off_track: number | null;
  feedback_open: number | null;
  by_status?: Record<string, number>;
  average?: number | null;
  by_department?: { department: string; average: number; rated: number }[];
  rows?: {
    employee: string;
    employee_name: string | null;
    department: string | null;
    designation: string | null;
    status: string | null;
    final_score: number | null;
  }[];
};

export type LeaveRequests = PartProblem & {
  rows: {
    name: string;
    employee: string;
    employee_name: string | null;
    department: string | null;
    leave_type: string | null;
    from_date: string;
    to_date: string;
    days: number;
    half_day: number;
    posting_date: string | null;
    waiting_days: number | null;
  }[];
};

/**
 * An employee journey step read from HRMS (helpdesk.api.hr_steps): its card's counts
 * (null when the ERP site has no such doctype), its chart and its page's rows.
 */
export type StepPart = PartProblem & {
  counts: Record<string, number | null>;
  chart?: { label?: string; month?: string; value: number }[];
  rows: Record<string, Record<string, any>[]>;
  anniversaries?: Dashboard["anniversaries"];
  hr_people?: number;
  /** the ERP site, to open a record there */
  erp_url?: string;
};

/** One employee on HR → Employee leave (helpdesk.api.hr_leave). */
export type EmployeeLeave = {
  user: string;
  name: string;
  department: string | null;
  designation: string | null;
  away: LeaveToday | null;
  upcoming: UpcomingLeave[];
  /** this year's leave up to today, latest first */
  leaves: {
    leave_type: string | null;
    from_date: string;
    to_date: string;
    days: number;
  }[];
  /** null when the ERP site didn't answer */
  taken: number | null;
  balance: Record<string, number>;
};

export type EmployeeLeaveList = {
  today: string;
  year: number;
  erp: { available: boolean; reason: string | null };
  leave_types: string[];
  people: EmployeeLeave[];
};

export type TodayPerson = {
  user: string;
  name: string;
  department: string | null;
  half_day: boolean;
  /** false for an employee the hub only knows from the ERP site */
  has_account: boolean;
};

/** helpdesk.api.hr_leave.get_leave_report: one month's leave for each employee. */
export type LeaveReport = {
  /** the Employee filter: those who still work here */
  employees: { value: string; label: string; department: string | null }[];
  /** "2026-12" */
  month: string;
  months: string[];
  /** the day the balances are of: the month's last, or today in the month under way */
  as_of: string;
  erp: { available: boolean; reason: string | null };
  leave_types: string[];
  people: {
    key: string;
    /** their Employee record, when the ERP site's is known */
    employee: string | null;
    name: string;
    department: string | null;
    /** the month's leave, earliest first; days are those inside the month */
    leaves: EmployeeLeave["leaves"];
    /** null when the ERP site didn't answer */
    taken: number | null;
    taken_year: number | null;
    balance: Record<string, number>;
    total_left: number | null;
  }[];
};

/** "Today", "Tomorrow", "in 3 days". */
export function inDays(days: number) {
  if (days === 0) return __("Today");
  if (days === 1) return __("Tomorrow");
  return __("in {0} days", String(days));
}

/** "Mon 18 Dec". */
export const dayText = (day: string | null) =>
  day ? dayjs(day).format("ddd D MMM") : "—";

/** "18 Dec" or "18–20 Dec" or "30 Dec – 2 Jan". */
export function rangeText(from: string, to: string) {
  const a = dayjs(from);
  const b = dayjs(to);
  if (a.isSame(b, "day")) return a.format("D MMM");
  if (a.isSame(b, "month")) return `${a.format("D")}–${b.format("D MMM")}`;
  return `${a.format("D MMM")} – ${b.format("D MMM")}`;
}

export const daysText = (days: number) =>
  days === 1
    ? __("1 day")
    : days === 0.5
    ? __("half a day")
    : __("{0} days", String(days));

export const yearsText = (years: number) =>
  years === 1 ? __("1 year") : __("{0} years", String(years));

/** Width of a bar against the largest, at least a sliver when there is anything. */
export function barWidth(value: number, largest: number) {
  if (!value || !largest) return 0;
  return Math.max(4, Math.round((value * 100) / largest));
}

/** The appraisal and applicant statuses HRMS uses, in pipeline order. */
export const APPLICANT_STAGES = [
  "Open",
  "Replied",
  "Hold",
  "Accepted",
  "Rejected",
];

/** A day of the Leave dashboard's calendar: people on leave, or why it is off. */
export type LeaveDay = {
  date: string;
  people: number;
  off: "weekly" | "holiday" | null;
  holiday: string | null;
};

/** The Leave dashboard (helpdesk.api.hr_leave.get_leave_dashboard). */
export type LeaveDashboard = {
  today: string;
  erp: { available: boolean; reason: string | null };
  headcount: number | null;
  out_today: LeaveToday[];
  by_month: { month: string; days: number }[];
  by_type: { label: string; days: number }[];
  month: {
    days: number;
    people: number;
    last_month_days: number | null;
    by_department: { label: string; days: number; people: number }[];
    /** who took it, the most days first; days are those inside the month */
    per_person: {
      key: string;
      name: string;
      department: string | null;
      days: number;
      leaves: EmployeeLeave["leaves"];
    }[];
  };
  calendar: LeaveDay[];
  upcoming: UpcomingLeave[];
  balances: {
    types: {
      leave_type: string;
      people: number;
      left: number;
      allocated: number | null;
    }[];
    total: number | null;
  };
  /** {employee: {leave type: days left}} */
  employee_balances: Record<string, Record<string, number>>;
};

/** The --cc-* colours leave types take, in the order of the year's most taken. */
export const LEAVE_COLOURS = [
  "blue",
  "green",
  "amber",
  "violet",
  "pink",
  "cyan",
  "orange",
  "red",
] as const;
