// What a Content Team member (writer, designer, marketer) can open: the
// content calendar, their projects and tasks, their calendar and timesheets,
// and their own content performance.
// The content calendar's pages and its performance report: only the content
// team sees them (authStore.inContentTeam, docs/content-calendar.md)
export const CONTENT_ROUTES = new Set([
  "ContentCalendar",
  "ContentClientReport",
  "ContentDmReport",
  "ContentPlans",
  "Performance",
]);

// Hidden from DM Employees, who work on projects and content, not support
export const DM_EMPLOYEE_HIDDEN_ROUTES = new Set([
  "SupportHours",
  "CustomerReport",
  "TicketsAgent",
  "TicketAgent",
  "TicketAgentNew",
  "CustomerList",
  "Customer",
  "ContactList",
  "Contact",
  "TaskyTemplates",
  "AgentKnowledgeBase",
  "Article",
  "NewArticle",
]);

// Also hidden from ERP Employees, who are never in the content team
export const ERP_EMPLOYEE_HIDDEN_ROUTES = new Set(["WorkCalendar"]);

// Add a lead, My leads and the managers' Team page: open to every active agent whatever their
// wall, while Leads is on (authStore.canUseLeadBank, docs/lead-bank.md)
export const LEAD_BANK_ROUTES = new Set([
  "LeadBank",
  "LeadBankAdd",
  "LeadBankTeam",
]);

// All a Sales Employee opens (authStore.isSalesEmployee): an allow list, so a page
// added later stays out of their way until someone decides it's a sales page. Every
// other route goes to Leads, Home included: Home is their tasks and tickets.
const SALES_EMPLOYEE_ROUTES = new Set([
  "SalesDashboard",
  "SalesTeamDashboard",
  "Leads",
  "Lead",
  "LeadProposal",
  "LeadNewProposal",
  "LeadProposalSetup",
  "AssignLeads",
  "LeadChecklists",
  // a Sales Manager of a division (docs/companies.md)
  "DivisionOverview",
  "DivisionLeads",
  "DivisionReports",
  "SalesTargets",
  "TeamTargets",
  "SalesTeam",
  "MyTargets",
  "LeadReport",
  "SalesEmployeeReport",
  "SalesHeadReport",
  "Expenses",
  "TeamDashboard",
  "PerformanceReview",
  // their meetings, holidays and leave; the server lists them no tasks
  "WorkCalendar",
  // their own meetings (no Team view) and the meeting types, to schedule calls
  "Meetings",
  "MeetingTypes",
  "Notifications",
  "NeedsMe",
  "Invalid Page",
  // shown only to who may use it (authStore.canUseCompanyKnowledge): sales read the offers
  "CompanyKnowledge",
  ...LEAD_BANK_ROUTES,
]);

// Also a Sales Employee's when their company role ticks Tickets (authStore.canWorkTickets)
const TICKET_ROUTES = new Set([
  "TicketsAgent",
  "TicketAgent",
  "TicketAgentNew",
]);

/** Whether the Sales wall lets a page through. */
export function salesRouteOpen(name: string, canWorkTickets: boolean): boolean {
  return (
    SALES_EMPLOYEE_ROUTES.has(name) ||
    (canWorkTickets && TICKET_ROUTES.has(name))
  );
}

export const CONTENT_TEAM_ROUTES = new Set([
  // shown only when Leads is on for them (authStore.canUseLeads)
  "Leads",
  "Lead",
  "ContentCalendar",
  "ContentClientReport",
  "ContentDmReport",
  "Performance",
  "TaskyProjects",
  "TaskyProject",
  "TaskyChecklist",
  "TaskyKanban",
  "TaskyTimeline",
  "TaskyOverdue",
  "TaskyMyTasks",
  "MyWork",
  "MyBoard",
  "InProgress",
  "WorkCalendar",
  "TaskyTimesheets",
  "Notifications",
  "NeedsMe",
  // shown only to who may use it (authStore.canUseCompanyKnowledge): marketing keeps campaigns
  "CompanyKnowledge",
  ...LEAD_BANK_ROUTES,
]);
