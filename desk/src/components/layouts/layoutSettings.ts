import LucideActivity from "~icons/lucide/activity";
import LucideContact2 from "~icons/lucide/contact-2";
import LucideTicket from "~icons/lucide/ticket";
import LucideBookOpen from "~icons/lucide/book-open";
import { OrganizationsIcon } from "../icons";
import LucideHome from "~icons/lucide/home";
import LucideFolderKanban from "~icons/lucide/folder-kanban";
import LucideListTodo from "~icons/lucide/list-todo";
import LucideSquareKanban from "~icons/lucide/square-kanban";
import LucideLayoutDashboard from "~icons/lucide/layout-dashboard";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideClock from "~icons/lucide/clock";
import LucideCalendarDays from "~icons/lucide/calendar-days";
import LucideChartColumn from "~icons/lucide/chart-column";
import LucideNewspaper from "~icons/lucide/newspaper";
import LucideUsers from "~icons/lucide/users";
import LucideFileSpreadsheet from "~icons/lucide/file-spreadsheet";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideHourglass from "~icons/lucide/hourglass";
import LucideTrophy from "~icons/lucide/trophy";
import LucideActivity from "~icons/lucide/activity";
import LucideMessagesSquare from "~icons/lucide/messages-square";
import LucideHandshake from "~icons/lucide/handshake";
import LucideHeartPulse from "~icons/lucide/heart-pulse";
import LucideBot from "~icons/lucide/bot";
import LucideCamera from "~icons/lucide/camera";
import { __ } from "@/translation";

export const agentPortalSidebarOptions = [
  {
    label: __("Home"),
    icon: LucideHome,
    to: "Home",
    tone: "blue",
    section: "Workspace",
  },
  {
    label: __("Overview"),
    icon: LucideLayoutDashboard,
    to: "WorkOverview",
    tone: "blue",
    section: "Workspace",
    overviewOnly: true,
  },
  // everyone: what's started across projects and content; members see their own
  {
    label: __("In progress"),
    icon: LucideActivity,
    to: "InProgress",
    tone: "blue",
    section: "Workspace",
  },
  // everyone: the async daily stand-up (docs/standup.md)
  {
    label: __("Stand-up"),
    icon: LucideMessagesSquare,
    to: "Standup",
    tone: "blue",
    section: "Workspace",
  },
  // agents: Copilot's runs, approvals, releases, sites and known issues (Phase 10)
  {
    label: __("Copilot board"),
    icon: LucideBot,
    to: "CopilotBoard",
    tone: "purple",
    section: "Workspace",
    ticketWorkersOnly: true,
  },
  // everyone: their own numbers and the champions; the server decides the rest
  {
    label: __("Scoreboard"),
    icon: LucideTrophy,
    to: "TeamDashboard",
    tone: "blue",
    section: "Workspace",
  },
  {
    label: __("Team"),
    icon: LucideUsers,
    to: "TeamWorkload",
    tone: "teal",
    section: "Workspace",
    overviewOnly: true,
  },
  {
    label: __("Adoption"),
    icon: LucideActivity,
    to: "Adoption",
    tone: "teal",
    section: "Workspace",
    adoptionOnly: true,
  },
  {
    label: __("Summaries"),
    icon: LucideNewspaper,
    to: "WorkSummaries",
    tone: "teal",
    section: "Workspace",
    overviewOnly: true,
  },
  {
    label: __("Customer report"),
    icon: LucideFileSpreadsheet,
    to: "CustomerReport",
    tone: "teal",
    section: "Workspace",
    customerReportOnly: true,
  },
  {
    label: __("Support hours"),
    icon: LucideHourglass,
    to: "SupportHours",
    tone: "orange",
    section: "Workspace",
    customerReportOnly: true,
  },
  {
    label: __("Tickets"),
    icon: LucideTicket,
    to: "TicketsAgent",
    tone: "orange",
    section: "Workspace",
    countKey: "tickets",
    ticketWorkersOnly: true,
  },
  // sales leads, live from the CRM site, when Leads is on for them (docs/leads.md)
  {
    label: __("Leads"),
    icon: LucideHandshake,
    to: "Leads",
    tone: "teal",
    section: "Workspace",
    leadsOnly: true,
  },
  // Business Health Checks from the TBO website: managers see every one, others the
  // checks of the leads they own (docs/business-health-check.md)
  {
    label: __("Health checks"),
    icon: LucideHeartPulse,
    to: "HealthChecks",
    tone: "teal",
    section: "Workspace",
    leadsOnly: true,
  },
  // the Lead Bank: every active agent adds leads by photo (docs/lead-bank.md)
  {
    label: __("Add a lead"),
    icon: LucideCamera,
    to: "LeadBankAdd",
    tone: "teal",
    section: "Workspace",
    leadBankOnly: true,
  },
  {
    label: __("My leads"),
    icon: LucideHandshake,
    to: "LeadBank",
    tone: "teal",
    section: "Workspace",
    leadBankOnly: true,
  },
  {
    label: __("Projects"),
    icon: LucideFolderKanban,
    to: "TaskyProjects",
    tone: "purple",
    section: "Workspace",
  },
  {
    label: __("My Work"),
    icon: LucideListTodo,
    to: "MyWork",
    tone: "purple",
    section: "Workspace",
    countKey: "my_work",
  },
  {
    // the person's own tasks from every project, as a board
    label: __("Board"),
    icon: LucideSquareKanban,
    to: "MyBoard",
    tone: "purple",
    section: "Workspace",
  },
  {
    label: __("Calendar"),
    icon: LucideCalendarClock,
    to: "WorkCalendar",
    tone: "green",
    section: "Workspace",
  },
  {
    label: __("Timesheets"),
    icon: LucideClock,
    to: "TaskyTimesheets",
    tone: "green",
    section: "Workspace",
  },
  {
    label: __("Performance"),
    icon: LucideChartColumn,
    to: "Performance",
    tone: "blue",
    section: "Workspace",
  },
  {
    label: __("Content"),
    icon: LucideCalendarDays,
    to: "ContentCalendar",
    tone: "purple",
    section: "Workspace",
  },
  {
    label: __("Customers"),
    icon: OrganizationsIcon,
    to: "CustomerList",
    tone: "blue",
    section: "Directory",
  },
  {
    label: __("Contacts"),
    icon: LucideContact2,
    to: "ContactList",
    tone: "teal",
    section: "Directory",
  },
  {
    label: __("Templates"),
    icon: LucideClipboardList,
    to: "TaskyTemplates",
    tone: "purple",
    section: "Directory",
    projectManagerOnly: true,
  },
  {
    label: __("Knowledge base"),
    icon: LucideBookOpen,
    to: "AgentKnowledgeBase",
    tone: "green",
    section: "Directory",
  },
];

export const customerPortalSidebarOptions = [
  {
    label: __("Tickets"),
    icon: LucideTicket,
    to: "TicketsCustomer",
  },
  {
    label: __("Knowledge base"),
    icon: LucideBookOpen,
    to: "CustomerKnowledgeBase",
  },
];
