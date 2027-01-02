import { __ } from "@/translation";
import type { Component } from "vue";
import {
  HR_STAGES,
  hrStageRoute,
  hrStepRoute,
  type HrStepKey,
} from "@/pages/reports/hr-dashboard/hrStepRoutes";
import { OrganizationsIcon } from "../icons";
import LucideBadgeIndianRupee from "~icons/lucide/badge-indian-rupee";
import LucideBookOpen from "~icons/lucide/book-open";
import LucideBot from "~icons/lucide/bot";
import LucideBriefcase from "~icons/lucide/briefcase";
import LucideBriefcaseBusiness from "~icons/lucide/briefcase-business";
import LucideCalendarCheck from "~icons/lucide/calendar-check";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideCalendarRange from "~icons/lucide/calendar-range";
import LucideCamera from "~icons/lucide/camera";
import LucideChartColumn from "~icons/lucide/chart-column";
import LucideChartNoAxesCombined from "~icons/lucide/chart-no-axes-combined";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideClock from "~icons/lucide/clock";
import LucideContact2 from "~icons/lucide/contact-2";
import LucideFileSpreadsheet from "~icons/lucide/file-spreadsheet";
import LucideFolderKanban from "~icons/lucide/folder-kanban";
import LucideGoal from "~icons/lucide/goal";
import LucideHandshake from "~icons/lucide/handshake";
import LucideGauge from "~icons/lucide/gauge";
import LucideHeart from "~icons/lucide/heart";
import LucideHome from "~icons/lucide/home";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideIdCard from "~icons/lucide/id-card";
import LucideLayoutDashboard from "~icons/lucide/layout-dashboard";
import LucideLifeBuoy from "~icons/lucide/life-buoy";
import LucideLibrary from "~icons/lucide/library";
import LucideListTodo from "~icons/lucide/list-todo";
import LucideLogOut from "~icons/lucide/log-out";
import LucideMessageCircle from "~icons/lucide/message-circle";
import LucideMessagesSquare from "~icons/lucide/messages-square";
import LucideNewspaper from "~icons/lucide/newspaper";
import LucidePhoneCall from "~icons/lucide/phone-call";
import LucidePlane from "~icons/lucide/plane";
import LucideReceipt from "~icons/lucide/receipt";
import LucideShapes from "~icons/lucide/shapes";
import LucideSquareKanban from "~icons/lucide/square-kanban";
import LucideTarget from "~icons/lucide/target";
import LucideTicket from "~icons/lucide/ticket";
import LucideTrendingUp from "~icons/lucide/trending-up";
import LucideTrophy from "~icons/lucide/trophy";
import LucideUsers from "~icons/lucide/users";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUserRoundCog from "~icons/lucide/user-round-cog";
import LucideWallet from "~icons/lucide/wallet";
import LucideActivity from "~icons/lucide/activity";
import LucideVideo from "~icons/lucide/video";
import LucideFileChartColumn from "~icons/lucide/file-chart-column";
import LucideFileUser from "~icons/lucide/file-user";
import LucideMegaphone from "~icons/lucide/megaphone";
import LucideReceiptText from "~icons/lucide/receipt-text";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideChartPie from "~icons/lucide/chart-pie";
import LucideGlobe from "~icons/lucide/globe";
import LucideUserMinus from "~icons/lucide/user-minus";
import LucideUserCheck from "~icons/lucide/user-check";
import LucideShieldCheck from "~icons/lucide/shield-check";

/** A page in the sidebar. The flags are the role rules; see `isNavItemVisible`. */
export interface NavItem {
  id: string;
  label: string;
  icon: Component;
  /** route name */
  to: string;
  /** other routes of the same page (detail pages), so they keep it highlighted */
  also?: string[];
  /** pages under it, folded open beneath its link (an HR step's stages) */
  children?: NavChild[];
  /** a tab of the Leads page (`?view=`); `useNavigation` decides who gets it, per the
   * rules the page itself applies */
  leadTab?: "all" | "today" | "overview" | "business" | "commission";
  /** the query the link carries; filled in for `leadTab` */
  query?: Record<string, string>;
  /** key of `helpdesk.api.sidebar.get_nav_counts` shown as the badge */
  countKey?: string;
  /** Approvals: shown to meeting approvers (`get_nav_counts` → `meeting_approver`), even
   * with nothing waiting; an approver's duty, so no company-role tick or wall hides it */
  approversOnly?: boolean;
  /** a count shown in red beside the badge: work over its target (Messages' response target) */
  alertKey?: string;
  ticketWorkersOnly?: boolean;
  /** Messages: managers and the front-desk team, while the Messages section is on */
  messagesOnly?: boolean;
  /** Customer chats: the people who work Support's tickets */
  customerChatsOnly?: boolean;
  /** Company knowledge: its editors, and the people who work Messages */
  companyKnowledgeOnly?: boolean;
  leadsOnly?: boolean;
  leadBankOnly?: boolean;
  /** Assign leads: anyone but a BD, once a department hands out call batches */
  callPlannerOnly?: boolean;
  templatesOnly?: boolean;
  overviewOnly?: boolean;
  /** Overview and Team: who sees the overview, and the Digital Marketing Head */
  teamOnly?: boolean;
  adoptionOnly?: boolean;
  /** Handover: admins, Project Managers and department heads */
  handOverOnly?: boolean;
  customerReportOnly?: boolean;
  supportHoursOnly?: boolean;
  /** Business overview and Division reports: Super Admins and division managers */
  divisionOverviewOnly?: boolean;
  hrReportOnly?: boolean;
  /** the CEO report: admins and Agent Managers */
  ceoReportOnly?: boolean;
  financeReportOnly?: boolean;
  /** the Sales Head report: Sales Heads, Sales Managers and whoever sets targets */
  salesHeadReportOnly?: boolean;
  /** the Project Head report: those who see everyone, and Project Managers */
  projectReportOnly?: boolean;
  /** Assign sales targets and Team targets: Sales Heads (and admins) and Division Admins */
  salesHeadOnly?: boolean;
  /** Sales team: Sales Heads (and admins) */
  salesTeamOnly?: boolean;
  /** Sales targets (their own): Presales Executives and Sales Users */
  ownTargetsOnly?: boolean;
  /** Sales → Dashboard: everyone with Leads but Sales Heads and Sales Managers */
  ownDashboardOnly?: boolean;
  /** the team's sales figures: anyone with Leads but a BD */
  salesManagersOnly?: boolean;
  /** Lead report: the people of a division that keeps it (KSA) */
  weeklyLeadReportOnly?: boolean;
  /** Monthly report: the Digital Marketing Head and the Digital department's heads */
  dmReportOnly?: boolean;
}

/** A page in the tree under a parent item (a saved view). */
export interface NavChild {
  id: string;
  label: string;
  icon?: Component;
  to: { name: string; query?: Record<string, string> };
  view?: any;
  onSelect?: () => void;
}

/** An item that folds open to show a tree of sub-items. */
export interface NavTree {
  id: string;
  label: string;
  icon: Component;
  children: NavChild[];
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
  trees?: NavTree[];
}

/** One icon in the rail; its groups are what the panel shows. */
export interface NavArea {
  id: string;
  label: string;
  icon: Component;
  groups: NavGroup[];
}

/** A step of the employee journey in the HR area: its page, with its stages' lists folded
 * beneath it, for the HR report's people. */
/** Record types whose full name would be cut off in the menu. */
const SHORT_NAMES: Record<string, string> = {
  "Compensatory Leave Request": __("Compensatory leave"),
  "Employee Benefit Application": __("Benefit application"),
  "Employee Benefit Claim": __("Benefit claim"),
  "Employee Other Income": __("Other income"),
  "Employee Performance Feedback": __("Performance feedback"),
  "Employee Tax Exemption Declaration": __("Tax declaration"),
  "Employee Tax Exemption Proof Submission": __("Tax proof"),
  "Full and Final Statement": __("Full and final"),
  "Salary Structure Assignment": __("Structure assignment"),
  "Shift Schedule Assignment": __("Schedule assignment"),
};

function hrStep(step: HrStepKey, label: string, icon: Component): NavItem {
  return {
    id: `hr-${step}`,
    label,
    icon,
    to: hrStepRoute(step),
    hrReportOnly: true,
    children: HR_STAGES[step].map((doctype) => ({
      id: hrStageRoute(step, doctype),
      label: SHORT_NAMES[doctype] ?? __(doctype),
      to: { name: hrStageRoute(step, doctype) },
    })),
  };
}

/** Recruitment: its record types' lists, and the letters a job offer can go in. */
function recruitmentStep(): NavItem {
  const item = hrStep(
    "recruitment",
    __("Recruitment"),
    LucideBriefcaseBusiness
  );
  const children = [...(item.children ?? [])];
  const after = children.findIndex((c) => c.label === __("Job Offer"));
  children.splice(after + 1, 0, {
    id: "HrLetterTemplates",
    label: __("Offer letters"),
    to: { name: "HrLetterTemplates" },
  });
  return { ...item, also: ["HrLetterTemplate"], children };
}

/** Leave: its dashboard, the calendar (HrLeaveCalendar) first, its record types' lists, and every employee's balances (HrLeave)
 * and the monthly leave report (HrLeaveReport) after the allocations. */
function leaveStep(): NavItem {
  const item = hrStep("leave", __("Leave"), LucidePlane);
  const children = [...(item.children ?? [])];
  const after = children.findIndex((c) => c.label === __("Leave Allocation"));
  children.splice(
    after + 1,
    0,
    { id: "HrLeave", label: __("Leave balances"), to: { name: "HrLeave" } },
    {
      id: "HrLeaveReport",
      label: __("Monthly leave report"),
      to: { name: "HrLeaveReport" },
    }
  );
  children.unshift({
    id: "HrLeaveCalendar",
    label: __("Leave calendar"),
    to: { name: "HrLeaveCalendar" },
  });
  return { ...item, children };
}

export const agentNavAreas: NavArea[] = [
  {
    id: "home",
    label: __("Home"),
    icon: LucideHome,
    groups: [
      {
        items: [
          { id: "home", label: __("Home"), icon: LucideHome, to: "Home" },
          // the async daily stand-up (docs/standup.md)
          {
            id: "standup",
            label: __("Stand-up"),
            icon: LucideMessagesSquare,
            to: "Standup",
          },
          // their own numbers and the champions; the server decides the rest
          {
            id: "scoreboard",
            label: __("Scoreboard"),
            icon: LucideTrophy,
            to: "TeamDashboard",
          },
          // their own week; leads and management also their people's (docs/performance-review.md)
          {
            id: "performance-review",
            label: __("Performance review"),
            icon: LucideGauge,
            to: "PerformanceReview",
          },
        ],
      },
    ],
  },
  {
    id: "work",
    label: __("Work"),
    icon: LucideBriefcase,
    groups: [
      {
        label: __("My work"),
        items: [
          {
            id: "my-work",
            label: __("My Work"),
            icon: LucideListTodo,
            to: "MyWork",
            also: ["TaskyMyTasks"],
            countKey: "my_work",
          },
          // meetings waiting for this person's approval: always there for an approver,
          // the Meetings page on them, each with Approve or reject (docs/meetings.md)
          {
            id: "meeting-approvals",
            label: __("Approvals"),
            icon: LucideShieldCheck,
            to: "Meetings",
            query: { view: "approvals" },
            countKey: "meeting_approvals",
            approversOnly: true,
          },
          // the person's own tasks from every project, as a board
          {
            id: "board",
            label: __("Board"),
            icon: LucideSquareKanban,
            to: "MyBoard",
          },
          // what's started across projects and content; members see their own
          {
            id: "in-progress",
            label: __("In progress"),
            icon: LucideActivity,
            to: "InProgress",
          },
          {
            id: "calendar",
            label: __("Calendar"),
            icon: LucideCalendarClock,
            to: "WorkCalendar",
          },
          {
            id: "timesheets",
            label: __("Timesheets"),
            icon: LucideClock,
            to: "TaskyTimesheets",
          },
        ],
      },
      {
        label: __("Projects"),
        items: [
          {
            id: "projects",
            label: __("Projects"),
            icon: LucideFolderKanban,
            to: "TaskyProjects",
            also: [
              "TaskyProject",
              "TaskyChecklist",
              "TaskyKanban",
              "TaskyTimeline",
              "TaskyOverdue",
              "TaskyRecurring",
              "TaskyFiles",
              "TaskyCredentials",
              "TaskyMeta",
              "TaskySocial",
              "TaskyAds",
              "TaskyCommission",
              "TaskySignoffs",
              "TaskySignoff",
            ],
          },
          // everyone may open it; the server gives members the projects they are on
          {
            id: "project-status",
            label: __("Project status"),
            icon: LucideGauge,
            to: "ProjectStatus",
          },
          {
            id: "templates",
            label: __("Templates"),
            icon: LucideClipboardList,
            to: "TaskyTemplates",
            templatesOnly: true,
          },
        ],
      },
      {
        label: __("Team"),
        items: [
          {
            id: "overview",
            label: __("Overview"),
            icon: LucideLayoutDashboard,
            to: "WorkOverview",
            teamOnly: true,
          },
          {
            id: "team",
            label: __("Team"),
            icon: LucideUsers,
            to: "TeamWorkload",
            teamOnly: true,
          },
          {
            id: "adoption",
            label: __("Adoption"),
            icon: LucideActivity,
            to: "Adoption",
            adoptionOnly: true,
          },
          {
            id: "handover",
            label: __("Handover"),
            icon: LucideUserMinus,
            to: "EmployeeHandover",
            handOverOnly: true,
          },
        ],
      },
    ],
  },
  // internal meetings with the team, and the meetings from tickets and tasks
  {
    id: "meetings",
    label: __("Meetings"),
    icon: LucideVideo,
    groups: [
      {
        items: [
          {
            id: "all-meetings",
            label: __("All meetings"),
            icon: LucideCalendarRange,
            to: "Meetings",
          },
          {
            id: "meeting-types",
            label: __("Meeting types"),
            icon: LucideShapes,
            to: "MeetingTypes",
          },
        ],
      },
    ],
  },
  {
    id: "support",
    label: __("Support"),
    icon: LucideLifeBuoy,
    groups: [
      {
        items: [
          // WhatsApp, Instagram, Facebook and the website chat (phase 32, docs/messages.md)
          {
            id: "messages",
            label: __("Messages"),
            icon: LucideMessagesSquare,
            to: "Messages",
            also: ["MessagesWaiting"],
            countKey: "messages",
            alertKey: "messages_overdue",
            messagesOnly: true,
          },
          {
            id: "tickets",
            label: __("Tickets"),
            icon: LucideTicket,
            to: "TicketsAgent",
            also: ["TicketAgent", "TicketAgentNew"],
            countKey: "tickets",
            ticketWorkersOnly: true,
          },
          // customers' ERP chats, live while the AI talks (phase 32, docs/messages.md)
          {
            id: "customer-chats",
            label: __("Customer chats"),
            icon: LucideMessageCircle,
            to: "CustomerChats",
            countKey: "customer_chats",
            customerChatsOnly: true,
          },
          // agents: Copilot's runs, approvals, releases, sites and known issues (Phase 10)
          {
            id: "copilot-board",
            label: __("Copilot board"),
            icon: LucideBot,
            to: "CopilotBoard",
            ticketWorkersOnly: true,
          },
          {
            id: "knowledge-base",
            label: __("Knowledge base"),
            icon: LucideBookOpen,
            to: "AgentKnowledgeBase",
            also: ["Article", "NewArticle", "SearchAgent"],
          },
          // TBO's own facts for the AI's replies: offers, prices, vacancies (phase 33)
          {
            id: "company-knowledge",
            label: __("Company knowledge"),
            icon: LucideLibrary,
            to: "CompanyKnowledge",
            companyKnowledgeOnly: true,
          },
        ],
      },
    ],
  },
  {
    id: "sales",
    label: __("Sales"),
    icon: LucideHandshake,
    groups: [
      {
        items: [
          // a salesperson's own day: calls, leads, targets and follow-ups (docs/sales-dashboard.md)
          {
            id: "sales-dashboard",
            label: __("Dashboard"),
            icon: LucideGauge,
            to: "SalesDashboard",
            leadsOnly: true,
            ownDashboardOnly: true,
          },
          // their own targets for the month, set by a Sales Head (docs/sales-targets.md)
          {
            id: "my-targets",
            label: __("Sales targets"),
            icon: LucideGoal,
            to: "MyTargets",
            ownTargetsOnly: true,
          },
          // the batch of calls for today; only for people whose department hands them out
          {
            id: "todays-calls",
            label: __("Today's calls"),
            icon: LucidePhoneCall,
            to: "Leads",
            leadTab: "today",
            leadsOnly: true,
          },
          // sales leads, live from the CRM site (docs/leads.md)
          {
            id: "leads",
            label: __("Leads"),
            icon: LucideHandshake,
            to: "Leads",
            also: [
              "Lead",
              "FindProspects",
              "LeadNewProposal",
              "LeadProposalSetup",
              "LeadProposal",
            ],
            leadTab: "all",
            leadsOnly: true,
          },
          // the Lead Bank: every active agent adds leads by photo (docs/lead-bank.md)
          {
            id: "lead-bank-add",
            label: __("Add a lead"),
            icon: LucideCamera,
            to: "LeadBankAdd",
            leadBankOnly: true,
          },
          {
            id: "lead-bank",
            label: __("My leads"),
            icon: LucideHandshake,
            to: "LeadBank",
            also: ["LeadBankTeam"],
            leadBankOnly: true,
          },
          // the discovery checklists filled in at first meetings (docs/lead-checklists.md)
          {
            id: "lead-checklists",
            label: __("Checklists"),
            icon: LucideClipboardList,
            to: "LeadChecklists",
            leadsOnly: true,
          },
          {
            id: "lead-commission",
            label: __("Commission"),
            icon: LucideBadgeIndianRupee,
            to: "Leads",
            leadTab: "commission",
            leadsOnly: true,
          },
          // the week's leads in the KSA template, with filters (docs/weekly-lead-report.md)
          {
            id: "weekly-lead-report",
            label: __("Lead report"),
            icon: LucideCalendarCheck,
            to: "LeadReport",
            weeklyLeadReportOnly: true,
          },
          // a salesperson's month and the team's, with slide decks (docs/sales-reports.md)
          {
            id: "sales-employee-report",
            label: __("Sales report"),
            icon: LucideFileChartColumn,
            to: "SalesEmployeeReport",
            leadsOnly: true,
          },
          {
            id: "sales-head-report",
            label: __("Sales Head report"),
            icon: LucideChartNoAxesCombined,
            to: "SalesHeadReport",
            salesHeadReportOnly: true,
          },
          // expense claims on the ERP site: claim and approve (docs/expenses.md)
          {
            id: "expenses",
            label: __("Expenses"),
            icon: LucideReceipt,
            to: "Expenses",
            leadsOnly: true,
          },
        ],
      },
      {
        label: __("Team"),
        items: [
          // the team's calls, pipeline and targets in one page (docs/sales-dashboard.md)
          {
            id: "sales-team-dashboard",
            label: __("Team dashboard"),
            icon: LucideGauge,
            to: "SalesTeamDashboard",
            leadsOnly: true,
            salesManagersOnly: true,
          },
          {
            id: "leads-overview",
            label: __("Overview"),
            icon: LucideLayoutDashboard,
            to: "Leads",
            leadTab: "overview",
            leadsOnly: true,
          },
          {
            id: "leads-business",
            label: __("Business"),
            icon: LucideChartColumn,
            to: "Leads",
            leadTab: "business",
            leadsOnly: true,
          },
          // each month's targets for the presales and sales people (docs/sales-targets.md)
          {
            id: "sales-targets",
            label: __("Assign sales targets"),
            icon: LucideTarget,
            to: "SalesTargets",
            salesHeadOnly: true,
          },
          // how everyone is doing against them, person by person and target by target
          {
            id: "team-targets",
            label: __("Team targets"),
            icon: LucideChartNoAxesCombined,
            to: "TeamTargets",
            salesHeadOnly: true,
          },
          // the sales and presales people: add, change roles, remove (docs/sales-team.md)
          {
            id: "sales-team",
            label: __("Sales team"),
            icon: LucideUsers,
            to: "SalesTeam",
            salesTeamOnly: true,
          },
          // who is handed which product and how many calls per slot (docs/leads.md)
          {
            id: "assign-leads",
            label: __("Assign leads"),
            icon: LucideUserRoundCog,
            to: "AssignLeads",
            leadsOnly: true,
            callPlannerOnly: true,
          },
        ],
      },
    ],
  },
  {
    id: "content",
    label: __("Content"),
    icon: LucideCalendarDays,
    groups: [
      {
        items: [
          {
            id: "content-calendar",
            label: __("Content"),
            icon: LucideCalendarDays,
            to: "ContentCalendar",
            also: ["ContentClientReport", "ContentPlans"],
          },
          {
            id: "performance",
            label: __("Performance"),
            icon: LucideChartColumn,
            to: "Performance",
          },
        ],
      },
    ],
  },
  {
    id: "people",
    label: __("People"),
    icon: LucideUsers,
    groups: [
      {
        items: [
          {
            id: "customers",
            label: __("Customers"),
            icon: OrganizationsIcon,
            to: "CustomerList",
            also: ["Customer"],
          },
          {
            id: "contacts",
            label: __("Contacts"),
            icon: LucideContact2,
            to: "ContactList",
            also: ["Contact"],
          },
        ],
      },
    ],
  },
  // the HR dashboard, the employee journey's steps by phase and the month's report
  // (docs/hr-dashboard.md)
  {
    id: "hr",
    label: __("HR"),
    icon: LucideIdCard,
    groups: [
      {
        items: [
          {
            id: "hr-dashboard",
            label: __("HR dashboard"),
            icon: LucideLayoutDashboard,
            to: "HrDashboard",
            hrReportOnly: true,
          },
        ],
      },
      {
        label: __("Hire"),
        items: [
          recruitmentStep(),
          hrStep("onboarding", __("Onboarding"), LucideUserPlus),
        ],
      },
      {
        label: __("Work"),
        items: [
          hrStep("employees", __("Employees"), LucideUsers),
          hrStep("attendance", __("Attendance & shifts"), LucideClock),
          leaveStep(),
          hrStep("timesheets", __("Timesheets"), LucideCalendarCheck),
        ],
      },
      {
        label: __("Grow"),
        items: [
          hrStep("performance", __("Performance"), LucideTrendingUp),
          hrStep("engagement", __("Engagement"), LucideHeart),
        ],
      },
      {
        label: __("Pay & exit"),
        items: [
          hrStep("expenses", __("Expenses & advances"), LucideReceipt),
          hrStep("separation", __("Separation"), LucideLogOut),
          hrStep("payroll", __("Payroll"), LucideWallet),
        ],
      },
      {
        items: [
          {
            id: "hr-report",
            label: __("HR report"),
            icon: LucideFileUser,
            to: "HrReport",
            hrReportOnly: true,
          },
          {
            id: "hr-recruitment-report",
            label: __("Recruitment report"),
            icon: LucideUserCheck,
            to: "HrRecruitmentReport",
            hrReportOnly: true,
          },
        ],
      },
    ],
  },
  {
    id: "reports",
    label: __("Reports"),
    icon: LucideChartColumn,
    groups: [
      {
        items: [
          // every department's month on one page (docs/ceo-report.md)
          {
            id: "ceo-report",
            label: __("CEO report"),
            icon: LucideBriefcaseBusiness,
            to: "CeoReport",
            ceoReportOnly: true,
          },
          // across divisions (docs/companies.md)
          {
            id: "divisions",
            label: __("Companies"),
            icon: LucideBuilding2,
            to: "DivisionsHome",
            also: ["DivisionDashboard"],
            divisionOverviewOnly: true,
          },
          {
            id: "business-overview",
            label: __("Business overview"),
            icon: LucideGlobe,
            to: "DivisionOverview",
            divisionOverviewOnly: true,
          },
          {
            id: "lead-status",
            label: __("Lead status"),
            icon: LucideChartPie,
            to: "DivisionLeads",
            divisionOverviewOnly: true,
          },
          {
            id: "division-reports",
            label: __("Company reports"),
            icon: LucideFileChartColumn,
            to: "DivisionReports",
            divisionOverviewOnly: true,
          },
          {
            id: "dm-report",
            label: __("Digital Marketing report"),
            icon: LucideMegaphone,
            to: "ContentDmReport",
            dmReportOnly: true,
          },
          {
            id: "finance-report",
            label: __("Finance report"),
            icon: LucideReceiptText,
            to: "FinanceReport",
            financeReportOnly: true,
          },
          {
            id: "project-report",
            label: __("Project report"),
            icon: LucideFolderKanban,
            to: "ProjectReport",
            projectReportOnly: true,
          },
          {
            id: "summaries",
            label: __("Summaries"),
            icon: LucideNewspaper,
            to: "WorkSummaries",
            also: ["WorkSummary"],
            overviewOnly: true,
          },
          {
            id: "customer-report",
            label: __("Customer report"),
            icon: LucideFileSpreadsheet,
            to: "CustomerReport",
            customerReportOnly: true,
          },
          {
            id: "support-hours",
            label: __("Support hours"),
            icon: LucideHourglass,
            to: "SupportHours",
            supportHoursOnly: true,
          },
        ],
      },
    ],
  },
];

export const customerNavAreas: NavArea[] = [
  {
    id: "support",
    label: __("Support"),
    icon: LucideLifeBuoy,
    groups: [
      {
        items: [
          {
            id: "tickets",
            label: __("Tickets"),
            icon: LucideTicket,
            to: "TicketsCustomer",
            also: ["TicketCustomer", "TicketNew"],
          },
          {
            id: "knowledge-base",
            label: __("Knowledge base"),
            icon: LucideBookOpen,
            to: "CustomerKnowledgeBase",
            also: ["Articles", "ArticlePublic"],
          },
        ],
      },
    ],
  },
];
