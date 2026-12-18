/**
 * The employee journey (docs/hr-dashboard.md): eleven steps in four phases, each with the
 * figures and chart of its dashboard card and page, the tables its page lists, and the
 * ERPNext doctypes it reads. One definition serves the dashboard, the step pages and the
 * sidebar's order.
 */
import { __ } from "@/translation";
import { dayjs } from "frappe-ui";
import type { Component } from "vue";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideClock from "~icons/lucide/clock";
import LucideHeart from "~icons/lucide/heart";
import LucideLogOut from "~icons/lucide/log-out";
import LucidePlane from "~icons/lucide/plane";
import LucideReceipt from "~icons/lucide/receipt";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUsers from "~icons/lucide/users";
import LucideWallet from "~icons/lucide/wallet";
import {
  moneyText,
  type Appraisals,
  type Dashboard,
  type LeaveRequests,
  type Payroll,
  type Recruitment,
  type StepPart,
} from "./hrDashboard";
import type { HrStepKey } from "./hrStepRoutes";
import type { PartState } from "./useHrData";

export type Accent = "violet" | "cyan" | "blue" | "green";
export type PhaseKey = "hire" | "work" | "grow" | "exit";

export const PHASES: {
  key: PhaseKey;
  label: string;
  description: string;
  accent: Accent;
}[] = [
  {
    key: "hire",
    label: __("Hire"),
    description: __("Bring people in"),
    accent: "violet",
  },
  {
    key: "work",
    label: __("Work"),
    description: __("Day-to-day time and attendance"),
    accent: "cyan",
  },
  {
    key: "grow",
    label: __("Grow"),
    description: __("Develop and look after people"),
    accent: "blue",
  },
  {
    key: "exit",
    label: __("Pay & exit"),
    description: __("Claims, exits and the monthly payroll run"),
    accent: "green",
  },
];

export const phaseOf = (key: PhaseKey) => PHASES.find((p) => p.key === key)!;

/** What a step reads: the hub's dashboard call and its ERP parts. */
export type StepContext = {
  dash: Dashboard | null;
  parts: Record<string, PartState>;
};

/**
 * A figure on a step's card and page; null reads "—" (no records on the ERP site yet).
 * `show` is what it opens on the step's page: a table's key, "chart", or "card" (the
 * step's detail card), with ":<tab>" for the card's tab.
 */
export type Figure = {
  label: string;
  value: string | number | null;
  show: string;
};

export type ChartItem = {
  label: string;
  value: number;
  /** the value as the chart writes it, when not a plain count */
  text?: string;
  /** split charts: the part's colour, always named in the legend */
  tone?: "success" | "warning" | "info" | "neutral";
};

export type Chart = {
  title: string;
  caption: string;
  /** bars: one row each; months: a column a month; split: one bar in parts */
  kind: "bars" | "months" | "split";
  items: ChartItem[];
  /** said when there is nothing to draw */
  empty: string;
};

export type Column = {
  key: string;
  label: string;
  kind?: "date" | "datetime" | "money" | "yes";
};

/** What HR may do to a waiting record from the hub (TBO Smart's act_on_hr_record). */
export type RecordAction = "approve" | "reject" | "submit";

export type Table = {
  key: string;
  title: string;
  empty: string;
  /** opens each row on the ERP site; the record's name is `id` (default "name") */
  doctype?: string;
  id?: string;
  columns: Column[];
  /** the buttons each row has, for records still waiting on a decision */
  actions?: RecordAction[];
};

export type Step = {
  key: HrStepKey;
  number: number;
  phase: PhaseKey;
  label: string;
  icon: Component;
  /** the ERP part it reads, if any */
  part?: string;
  /** whether it needs the hub's dashboard call */
  hub?: boolean;
  /** the ERPNext module and doctypes it covers, for its card's footer */
  module: string;
  doctypes: string[];
  figures: (ctx: StepContext) => Figure[];
  chart: (ctx: StepContext) => Chart;
  tables?: Table[];
  /** the ERP doctypes HR creates from this step's page (TBO Smart's create_hr_record) */
  creates?: string[];
};

/** A step part's data when it answered (not an error, not missing). */
function data<T = StepPart>(ctx: StepContext, part: string): T | null {
  const d = ctx.parts[part]?.data;
  return d && !d.error && !d.missing && !d.restricted ? (d as T) : null;
}

const counted = (ctx: StepContext, part: string, key: string) =>
  data(ctx, part)?.counts?.[key] ?? null;

const monthItems = (chart: StepPart["chart"]): ChartItem[] =>
  (chart ?? []).map((m) => ({
    label: dayjs(`${m.month}-01`).format("MMM"),
    value: m.value,
  }));

const barItems = (chart: StepPart["chart"]): ChartItem[] =>
  (chart ?? []).map((r) => ({ label: r.label ?? "", value: r.value }));

/** The people at work today: everyone listed but those on leave all day. */
export function atWork(dash: Dashboard | null) {
  if (!dash) return null;
  const t = dash.today_status;
  return t.logged + t.not_logged + t.half_day;
}

const employee: Column = { key: "employee_name", label: __("Employee") };
const department: Column = { key: "department", label: __("Department") };
const designation: Column = { key: "designation", label: __("Designation") };
const status: Column = { key: "status", label: __("Status") };

export const STEPS: Step[] = [
  {
    key: "recruitment",
    number: 1,
    phase: "hire",
    label: __("Recruitment"),
    icon: LucideBriefcaseBusiness,
    part: "recruitment",
    module: __("ERPNext · Recruitment"),
    creates: [
      "Job Requisition",
      "Job Opening",
      "Job Applicant",
      "Interview",
      "Job Offer",
    ],
    doctypes: [
      "Staffing Plan",
      "Job Requisition",
      "Job Opening",
      "Job Applicant",
      "Interview",
      "Interview Feedback",
      "Job Offer",
      "Appointment Letter",
    ],
    figures: (ctx) => {
      const t = data<Recruitment>(ctx, "recruitment")?.totals;
      return [
        {
          show: "card",
          label: __("Open job openings"),
          value: t?.openings ?? null,
        },
        { show: "card", label: __("Applicants"), value: t?.applicants ?? null },
        {
          show: "card",
          label: __("Interviews this week"),
          value: t?.interviews_this_week ?? null,
        },
        {
          show: "card",
          label: __("Offers waiting"),
          value: t?.offers_waiting ?? null,
        },
      ];
    },
    chart: (ctx) => {
      const r = data<Recruitment>(ctx, "recruitment");
      return {
        title: __("Hiring funnel"),
        caption: __("Now"),
        kind: "bars",
        items: r
          ? [
              { label: __("Job openings"), value: r.totals.openings },
              { label: __("Applicants"), value: r.totals.applicants },
              {
                label: __("Interviews"),
                value: r.totals.interviews_upcoming,
              },
              { label: __("Job offers"), value: r.offers.length },
            ]
          : [],
        empty: __("Fills in from Job Opening records"),
      };
    },
  },
  {
    key: "onboarding",
    number: 2,
    phase: "hire",
    label: __("Onboarding"),
    icon: LucideUserPlus,
    part: "onboarding",
    module: __("ERPNext · Employee lifecycle"),
    creates: ["Employee Onboarding", "Employee"],
    doctypes: [
      "Employee Onboarding",
      "Employee Onboarding Template",
      "Employee Skill Map",
    ],
    figures: (ctx) => [
      {
        show: "joiners",
        label: __("Joining this month"),
        value: counted(ctx, "onboarding", "joining"),
      },
      {
        show: "onboarding",
        label: __("Onboarding in progress"),
        value: counted(ctx, "onboarding", "in_progress"),
      },
      {
        show: "onboarding",
        label: __("Onboarding tasks overdue"),
        value: counted(ctx, "onboarding", "tasks_overdue"),
      },
      {
        show: "probation",
        label: __("Probation ending in 30 days"),
        value: counted(ctx, "onboarding", "probation_ending"),
      },
    ],
    chart: (ctx) => ({
      title: __("Joiners by month"),
      caption: __("Last 12 months"),
      kind: "months",
      items: monthItems(data(ctx, "onboarding")?.chart),
      empty: __("Fills in from Employee joining dates"),
    }),
    tables: [
      {
        key: "onboarding",
        title: __("Onboarding under way"),
        empty: __("No onboarding under way."),
        doctype: "Employee Onboarding",
        columns: [
          employee,
          department,
          designation,
          { key: "date_of_joining", label: __("Joins"), kind: "date" },
          status,
          { key: "tasks_overdue", label: __("Tasks overdue") },
        ],
      },
      {
        key: "joiners",
        title: __("Joining this month"),
        empty: __("No one joins this month."),
        doctype: "Employee",
        id: "employee",
        columns: [
          employee,
          department,
          designation,
          { key: "date_of_joining", label: __("Joins"), kind: "date" },
        ],
      },
      {
        key: "probation",
        title: __("Probation ending in 30 days"),
        empty: __("No probation ends in the next 30 days."),
        doctype: "Employee",
        id: "employee",
        columns: [
          employee,
          department,
          { key: "date_of_joining", label: __("Joined"), kind: "date" },
          {
            key: "confirmation_date",
            label: __("Confirmation"),
            kind: "date",
          },
        ],
      },
    ],
  },
  {
    key: "employees",
    number: 3,
    phase: "work",
    label: __("Employees"),
    icon: LucideUsers,
    part: "employees",
    module: __("ERPNext · Employee lifecycle"),
    creates: ["Employee"],
    doctypes: ["Employee", "Department", "Designation"],
    figures: (ctx) => [
      {
        show: "employees",
        label: __("Active employees"),
        value: counted(ctx, "employees", "active"),
      },
      {
        show: "card",
        label: __("Anniversaries in 30 days"),
        value: counted(ctx, "employees", "anniversaries"),
      },
    ],
    chart: (ctx) => ({
      title: __("Headcount by department"),
      caption: __("Active"),
      kind: "bars",
      items: barItems(data(ctx, "employees")?.chart),
      empty: __("Needs Department set on each Employee"),
    }),
    tables: [
      {
        key: "employees",
        title: __("Active employees"),
        empty: __("No active Employee records on the ERP site."),
        doctype: "Employee",
        id: "employee",
        columns: [
          employee,
          department,
          designation,
          { key: "date_of_joining", label: __("Joined"), kind: "date" },
        ],
      },
    ],
  },
  {
    key: "attendance",
    number: 4,
    phase: "work",
    label: __("Attendance & shifts"),
    icon: LucideClock,
    part: "attendance",
    hub: true,
    module: __("ERPNext · Shift & attendance"),
    creates: [
      "Attendance",
      "Attendance Request",
      "Shift Request",
      "Shift Assignment",
    ],
    doctypes: [
      "Attendance",
      "Employee Checkin",
      "Attendance Request",
      "Shift Type",
      "Shift Assignment",
      "Shift Request",
    ],
    figures: (ctx) => {
      const marked = counted(ctx, "attendance", "marked");
      return [
        {
          // attendance marked on the ERP site, else the hub's: everyone not on leave
          show: "card",
          label: __("Present today"),
          value: marked
            ? counted(ctx, "attendance", "present")
            : atWork(ctx.dash),
        },
        {
          show: "today",
          label: __("Absent today"),
          value: counted(ctx, "attendance", "absent"),
        },
        {
          show: "today",
          label: __("Late entries today"),
          value: counted(ctx, "attendance", "late"),
        },
        {
          show: "shift_requests",
          label: __("Shift requests waiting"),
          value: counted(ctx, "attendance", "shift_requests"),
        },
      ];
    },
    chart: (ctx) => {
      const t = ctx.dash?.today_status;
      return {
        title: __("Today's attendance"),
        caption: ctx.dash
          ? __("{0} employees", String(ctx.dash.headcount))
          : "",
        kind: "split",
        items: t
          ? [
              {
                label: __("Present"),
                value: t.logged + t.not_logged,
                tone: "success",
              },
              { label: __("Half day"), value: t.half_day, tone: "warning" },
              { label: __("On leave"), value: t.on_leave, tone: "info" },
            ]
          : [],
        empty: __("Fills in from today's leave and timesheets"),
      };
    },
    tables: [
      {
        key: "today",
        title: __("Attendance marked today"),
        empty: __("No attendance marked on the ERP site today."),
        doctype: "Attendance",
        columns: [
          employee,
          department,
          status,
          { key: "shift", label: __("Shift") },
          { key: "late_entry", label: __("Late"), kind: "yes" },
          { key: "early_exit", label: __("Left early"), kind: "yes" },
        ],
      },
      {
        key: "shift_requests",
        title: __("Shift requests waiting"),
        empty: __("No shift requests waiting."),
        doctype: "Shift Request",
        actions: ["approve", "reject"],
        columns: [
          employee,
          department,
          { key: "shift_type", label: __("Shift") },
          { key: "from_date", label: __("From"), kind: "date" },
          { key: "to_date", label: __("To"), kind: "date" },
        ],
      },
    ],
  },
  {
    key: "leave",
    number: 5,
    phase: "work",
    label: __("Leave"),
    icon: LucidePlane,
    part: "leave_requests",
    hub: true,
    module: __("ERPNext · Leaves"),
    creates: [
      "Leave Application",
      "Leave Allocation",
      "Compensatory Leave Request",
    ],
    doctypes: [
      "Leave Application",
      "Leave Allocation",
      "Leave Policy",
      "Leave Type",
      "Compensatory Leave Request",
      "Leave Encashment",
      "Holiday List",
    ],
    figures: (ctx) => [
      {
        show: "card:month",
        label: __("Leave days this month"),
        value: ctx.dash?.leave.days ?? null,
      },
      {
        show: "card:balances",
        label: __("People on leave this month"),
        value: ctx.dash?.leave.people ?? null,
      },
      {
        show: "card:requests",
        label: __("Waiting approval"),
        value: data<LeaveRequests>(ctx, "leave_requests")?.rows.length ?? null,
      },
      {
        show: "card:upcoming",
        label: __("Starting in 30 days"),
        value: ctx.dash?.leave.upcoming.length ?? null,
      },
    ],
    chart: (ctx) => {
      const waiting = data<LeaveRequests>(ctx, "leave_requests")?.rows.length;
      const upcoming = ctx.dash?.leave.upcoming.length;
      return {
        title: __("Leave requests"),
        caption: __("Leave Application"),
        kind: "bars",
        items:
          waiting == null && upcoming == null
            ? []
            : [
                { label: __("Waiting approval"), value: waiting ?? 0 },
                { label: __("Starting in 30 days"), value: upcoming ?? 0 },
              ],
        empty: __("Fills in from Leave Application records"),
      };
    },
  },
  {
    key: "timesheets",
    number: 6,
    phase: "work",
    label: __("Timesheets"),
    icon: LucideCalendarCheck,
    hub: true,
    module: __("Hub · Projects"),
    doctypes: ["Timesheet", "Project", "Task"],
    figures: (ctx) => [
      {
        show: "card",
        label: __("Logged today"),
        value: ctx.dash?.today_status.logged ?? null,
      },
      {
        show: "card",
        label: __("Not logged yet"),
        value: ctx.dash?.today_status.not_logged ?? null,
      },
      {
        show: "card",
        label: __("Hours this week"),
        value: ctx.dash?.week_hours ?? null,
      },
      {
        show: "card",
        label: __("Hours this month"),
        value: ctx.dash
          ? Math.round(ctx.dash.departments.reduce((s, d) => s + d.hours, 0))
          : null,
      },
    ],
    chart: (ctx) => {
      const t = ctx.dash?.today_status;
      return {
        title: __("Timesheets today"),
        caption: ctx.dash
          ? __("{0} employees", String(t!.logged + t!.not_logged))
          : "",
        kind: "split",
        items: t
          ? [
              { label: __("Logged"), value: t.logged, tone: "success" },
              { label: __("Not logged"), value: t.not_logged, tone: "neutral" },
            ]
          : [],
        empty: __("Fills in from today's timesheets"),
      };
    },
  },
  {
    key: "performance",
    number: 7,
    phase: "grow",
    label: __("Performance"),
    icon: LucideTrendingUp,
    part: "appraisals",
    hub: true,
    module: __("ERPNext · Performance"),
    creates: ["Appraisal", "Goal", "Employee Performance Feedback"],
    doctypes: [
      "Appraisal Cycle",
      "Appraisal",
      "Goal",
      "KRA",
      "Appraisal Template",
      "Employee Performance Feedback",
    ],
    figures: (ctx) => {
      const a = data<Appraisals>(ctx, "appraisals");
      return [
        {
          show: "card",
          label: __("Appraisals in progress"),
          value: a ? a.in_progress ?? 0 : null,
        },
        {
          show: "card",
          label: __("Self-appraisals due"),
          value: a ? a.self_due ?? 0 : null,
        },
        {
          show: "card",
          label: __("Goals off track"),
          value: a?.goals_off_track ?? null,
        },
        {
          show: "card",
          label: __("Feedback requests open"),
          value: a?.feedback_open ?? null,
        },
      ];
    },
    chart: (ctx) => ({
      title: __("Appraisals by status"),
      caption: __("Current cycle"),
      kind: "bars",
      items: Object.entries(
        data<Appraisals>(ctx, "appraisals")?.by_status ?? {}
      ).map(([label, value]) => ({ label, value })),
      empty: __("Fills in once an Appraisal Cycle is started"),
    }),
  },
  {
    key: "engagement",
    number: 8,
    phase: "grow",
    label: __("Engagement"),
    icon: LucideHeart,
    part: "engagement",
    module: __("ERPNext · Employee lifecycle"),
    creates: ["Employee Grievance"],
    doctypes: [
      "Employee Grievance",
      "Grievance Type",
      "Holiday List",
      "Daily Work Summary",
    ],
    figures: (ctx) => [
      {
        show: "birthdays",
        label: __("Birthdays in 30 days"),
        value: counted(ctx, "engagement", "birthdays"),
      },
      {
        show: "holidays",
        label: __("Holidays this month"),
        value: counted(ctx, "engagement", "holidays"),
      },
      {
        show: "grievances",
        label: __("Open grievances"),
        value: counted(ctx, "engagement", "grievances_open"),
      },
      {
        show: "chart",
        label: __("Grievances resolved this month"),
        value: counted(ctx, "engagement", "grievances_resolved"),
      },
    ],
    chart: (ctx) => ({
      title: __("Grievances by status"),
      caption: __("Open vs resolved"),
      kind: "bars",
      items: barItems(data(ctx, "engagement")?.chart),
      empty: __("Fills in from Employee Grievance records"),
    }),
    tables: [
      {
        key: "birthdays",
        title: __("Birthdays in the next 30 days"),
        empty: __("No birthdays in the next 30 days."),
        columns: [
          employee,
          department,
          { key: "date", label: __("Birthday"), kind: "date" },
        ],
      },
      {
        key: "holidays",
        title: __("Holidays this month"),
        empty: __("No holidays this month."),
        columns: [
          { key: "date", label: __("Date"), kind: "date" },
          { key: "description", label: __("Holiday") },
        ],
      },
      {
        key: "grievances",
        title: __("Open grievances"),
        empty: __("No open grievances."),
        doctype: "Employee Grievance",
        columns: [
          { key: "employee_name", label: __("Raised by") },
          { key: "grievance_type", label: __("Type") },
          { key: "date", label: __("Raised on"), kind: "date" },
          status,
        ],
      },
    ],
  },
  {
    key: "expenses",
    number: 9,
    phase: "exit",
    label: __("Expenses & advances"),
    icon: LucideReceipt,
    part: "expenses",
    module: __("ERPNext · Expense claims"),
    creates: ["Expense Claim", "Employee Advance", "Travel Request"],
    doctypes: ["Expense Claim", "Employee Advance", "Travel Request", "Loan"],
    figures: (ctx) => [
      {
        show: "claims",
        label: __("Expense claims pending"),
        value: counted(ctx, "expenses", "claims_pending"),
      },
      {
        show: "advances",
        label: __("Advances outstanding"),
        value: counted(ctx, "expenses", "advances_outstanding"),
      },
      {
        show: "travel",
        label: __("Travel requests pending"),
        value: counted(ctx, "expenses", "travel_pending"),
      },
      {
        show: "loans",
        label: __("Active employee loans"),
        value: counted(ctx, "expenses", "loans"),
      },
    ],
    chart: (ctx) => ({
      title: __("Claims by status"),
      caption: __("This month"),
      kind: "bars",
      items: barItems(data(ctx, "expenses")?.chart),
      empty: __("Fills in from Expense Claim records"),
    }),
    tables: [
      {
        key: "claims",
        title: __("Expense claims pending"),
        empty: __("No expense claims waiting."),
        doctype: "Expense Claim",
        actions: ["approve", "reject"],
        columns: [
          employee,
          department,
          { key: "date", label: __("Posted"), kind: "date" },
          { key: "amount", label: __("Claimed"), kind: "money" },
          status,
        ],
      },
      {
        key: "advances",
        title: __("Advances outstanding"),
        empty: __("No advances outstanding."),
        doctype: "Employee Advance",
        columns: [
          employee,
          department,
          { key: "date", label: __("Posted"), kind: "date" },
          { key: "amount", label: __("Outstanding"), kind: "money" },
          status,
        ],
      },
      {
        key: "travel",
        title: __("Travel requests pending"),
        empty: __("No travel requests waiting."),
        doctype: "Travel Request",
        actions: ["submit"],
        columns: [
          employee,
          { key: "travel_type", label: __("Type") },
          { key: "purpose", label: __("Purpose") },
        ],
      },
      {
        key: "loans",
        title: __("Active employee loans"),
        empty: __("No employee loans running."),
        doctype: "Loan",
        columns: [employee, status],
      },
    ],
  },
  {
    key: "separation",
    number: 10,
    phase: "exit",
    label: __("Separation"),
    icon: LucideLogOut,
    part: "separation",
    module: __("ERPNext · Employee lifecycle"),
    creates: ["Employee Separation", "Full and Final Statement"],
    doctypes: [
      "Employee Separation",
      "Exit Interview",
      "Full and Final Statement",
    ],
    figures: (ctx) => {
      const attrition = counted(ctx, "separation", "attrition_pct");
      return [
        {
          show: "exits",
          label: __("Exits this month"),
          value: counted(ctx, "separation", "exits"),
        },
        {
          show: "separations",
          label: __("Separations in progress"),
          value: counted(ctx, "separation", "in_progress"),
        },
        {
          show: "settlements",
          label: __("Full and final pending"),
          value: counted(ctx, "separation", "settlements_due"),
        },
        {
          show: "exits",
          label: __("Attrition, last 12 months"),
          value: attrition == null ? null : `${attrition}%`,
        },
      ];
    },
    chart: (ctx) => ({
      title: __("Exits by month"),
      caption: __("Last 12 months"),
      kind: "months",
      items: monthItems(data(ctx, "separation")?.chart),
      empty: __("Fills in from Employee relieving dates"),
    }),
    tables: [
      {
        key: "separations",
        title: __("Separations in progress"),
        empty: __("No separations under way."),
        doctype: "Employee Separation",
        columns: [
          employee,
          department,
          designation,
          { key: "date", label: __("Resigned"), kind: "date" },
          status,
        ],
      },
      {
        key: "exits",
        title: __("Exits in the last 12 months"),
        empty: __("No one left in the last 12 months."),
        doctype: "Employee",
        id: "employee",
        columns: [
          employee,
          department,
          designation,
          { key: "relieving_date", label: __("Left on"), kind: "date" },
        ],
      },
      {
        key: "settlements",
        title: __("Full and final pending"),
        empty: __("No full and final settlements waiting."),
        doctype: "Full and Final Statement",
        columns: [employee, status],
      },
    ],
  },
  {
    key: "payroll",
    number: 11,
    phase: "exit",
    label: __("Payroll"),
    icon: LucideWallet,
    part: "payroll",
    module: __("ERPNext · Payroll"),
    creates: ["Additional Salary", "Salary Structure Assignment"],
    doctypes: [
      "Salary Structure",
      "Salary Structure Assignment",
      "Payroll Entry",
      "Salary Slip",
      "Additional Salary",
    ],
    figures: (ctx) => {
      const p = data<Payroll>(ctx, "payroll");
      return [
        {
          show: "card",
          label: __("Net pay, latest period"),
          value: p?.period ? moneyText(p.period.net, p.currency) : null,
        },
        {
          show: "card",
          label: __("Gross pay, latest period"),
          value: p?.period ? moneyText(p.period.gross, p.currency) : null,
        },
        {
          show: "card",
          label: __("Draft salary slips"),
          value: p?.period?.draft ?? null,
        },
        {
          show: "card",
          label: __("Additional salary entries"),
          value: p?.additional ?? null,
        },
      ];
    },
    chart: (ctx) => {
      const p = data<Payroll>(ctx, "payroll");
      return {
        title: __("Net pay by month"),
        caption: __("Last 6 periods"),
        kind: "months",
        items: (p?.history ?? []).map((h) => ({
          label: dayjs(h.start).format("MMM"),
          value: h.net,
          text: moneyText(h.net, p!.currency),
        })),
        empty: __("Fills in once Salary Slips are submitted"),
      };
    },
  },
];

export const stepOf = (key: HrStepKey) => STEPS.find((s) => s.key === key)!;

/** "Step 03". */
export const stepNumber = (step: Step) =>
  __("Step {0}", String(step.number).padStart(2, "0"));

/** Every ERP part the steps read. */
export const STEP_PARTS = [
  ...new Set(STEPS.flatMap((s) => (s.part ? [s.part] : []))),
];
