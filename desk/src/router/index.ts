import { useScreenSize } from "@/composables/screen";
import { routeOpen, routeTicked } from "@/components/layouts/companyFeatures";
import { canViewPersona, personaInterrupt } from "@/persona";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { isCustomerPortal } from "@/utils";
import {
  CONTENT_ROUTES,
  ERP_EMPLOYEE_HIDDEN_ROUTES,
  CONTENT_TEAM_ROUTES,
  DM_EMPLOYEE_HIDDEN_ROUTES,
  LEAD_BANK_ROUTES,
  salesRouteOpen,
} from "@/pages/content/contentTeam";
import {
  hrListsOf,
  HR_STEP_KEYS,
  hrStageRoute,
  hrStepRoute,
  stageSlug,
} from "@/pages/reports/hr-dashboard/hrStepRoutes";
import { createRouter, createWebHistory } from "vue-router";
import { rememberScroll } from "./scrollMemory";
const { isMobileView } = useScreenSize();

export const LOGIN_PAGE = "/login";
const LEADS_ROUTES = new Set([
  "Leads",
  "Lead",
  "LeadProposal",
  "LeadNewProposal",
  "LeadProposalSetup",
  "AssignLeads",
  "MemberCalls",
  "LeadChecklists",
  "LeadsCalendar",
]);

// type the meta fields
declare module "vue-router" {
  interface RouteMeta {
    auth?: boolean;
    agent?: boolean;
    admin?: boolean;
    public?: boolean;
    onSuccessRoute?: string;
    parent?: string;
  }
}

// Pages that render inside the portal chrome; PortalRoot picks the agent or
// customer shell from the session.
const portalRoutes = [
  // Agent Portal Routes
  {
    path: "",
    redirect: "/home",
  },
  {
    path: "/home",
    name: "Home",
    component: () => import("@/pages/home/Home.vue"),
  },

  {
    path: "/tickets",
    name: "TicketsAgent",
    component: () => import("@/pages/ticket/Tickets.vue"),
    // System / Agent Managers, the ERP team and Sales roles with Tickets ticked
    // (docs/departments.md)
    beforeEnter: () => useAuthStore().canWorkTickets || { name: "Home" },
  },
  {
    path: "/tickets/:ticketId",
    name: "TicketAgent",
    component: () =>
      import(`@/pages/ticket/${handleMobileView("TicketAgent")}.vue`),
    props: true,
  },
  {
    path: "/tickets/new/:templateId?",
    name: "TicketAgentNew",
    component: () => import("@/pages/ticket/TicketNew.vue"),
    props: true,
    beforeEnter: () => useAuthStore().canWorkTickets || { name: "Home" },
    meta: {
      onSuccessRoute: "TicketAgent",
      parent: "TicketsAgent",
    },
  },
  // everyone: what waits for them, and the news (docs/needs-me.md)
  {
    path: "/needs-me",
    name: "NeedsMe",
    component: () => import("@/pages/needs-me/NeedsMe.vue"),
  },
  // every notice, read ones too
  {
    path: "/notifications",
    name: "Notifications",
    component: () => import("@/pages/MobileNotifications.vue"),
  },
  {
    path: "/kb",
    name: "AgentKnowledgeBase",
    component: () => import("@/pages/knowledge-base/KnowledgeBaseAgent.vue"),
  },
  {
    path: "/search",
    name: "SearchAgent",
    component: () => import("@/pages/SearchAgent.vue"),
    meta: { auth: true },
  },
  {
    path: "/kb/articles/:articleId",
    name: "Article",
    component: () => import("@/pages/knowledge-base/Article.vue"),
    props: true,
  },
  {
    path: "/articles/new/:id",
    name: "NewArticle",
    component: () => import("@/pages/knowledge-base/NewArticle.vue"),
    props: true,
  },
  {
    path: "/customers",
    name: "CustomerList",
    component: () => import("@/pages/customer/Customers.vue"),
  },
  {
    path: "/customers/:id",
    name: "Customer",
    component: () => import("@/pages/customer/Customer.vue"),
    props: true,
  },
  {
    path: "/contacts",
    name: "ContactList",
    component: () => import("@/pages/contact/Contacts.vue"),
  },
  {
    path: "/contacts/:id",
    name: "Contact",
    component: () => import("@/pages/contact/Contact.vue"),
    props: true,
  },
  {
    path: "/agents",
    name: "AgentList",
    redirect: "/tickets",
  },
  {
    path: "/teams",
    name: "Teams",
    redirect: "/tickets",
  },
  {
    path: "/teams/:teamId",
    name: "Team",
    redirect: "/tickets",
  },
  {
    path: "/dashboard",
    name: "Dashboard",
    redirect: "/home",
  },
  {
    path: "/content",
    name: "ContentCalendar",
    component: () => import("@/pages/content/ContentCalendar.vue"),
  },
  // a client's social numbers and calendar delivery (docs/client-report.md)
  {
    path: "/content/client-report",
    name: "ContentClientReport",
    component: () => import("@/pages/content/ContentClientReport.vue"),
  },
  // the Digital Marketing Head's monthly report (docs/dm-monthly-report.md)
  {
    path: "/content/monthly-report",
    name: "ContentDmReport",
    component: () => import("@/pages/content/ContentDmReport.vue"),
    beforeEnter: () => useAuthStore().canSeeDmReport || { name: "Home" },
  },
  // the Reach report's and the Delivery report's old addresses
  { path: "/content/reach", redirect: { name: "ContentClientReport" } },
  { path: "/content/report", redirect: { name: "ContentClientReport" } },
  {
    path: "/content/plans",
    name: "ContentPlans",
    component: () => import("@/pages/content/ContentPlans.vue"),
  },
  // sales leads, live from the CRM site (docs/leads.md)
  {
    path: "/leads",
    name: "Leads",
    component: () => import("@/pages/leads/Leads.vue"),
  },
  // each day's follow-ups and meetings, a month at a time
  {
    path: "/leads/calendar",
    name: "LeadsCalendar",
    component: () => import("@/pages/leads/LeadsCalendar.vue"),
  },
  {
    path: "/leads/prospects",
    name: "FindProspects",
    component: () => import("@/pages/leads/FindProspects.vue"),
  },
  // managers and heads: who is handed which product and how many calls per slot
  {
    path: "/leads/assign",
    name: "AssignLeads",
    component: () => import("@/pages/leads/AssignLeads.vue"),
  },
  {
    path: "/leads/assign/calls/:user",
    name: "MemberCalls",
    component: () => import("@/pages/leads/MemberCalls.vue"),
    props: true,
  },
  // the discovery checklists filled in at first meetings (docs/lead-checklists.md)
  {
    path: "/leads/checklists",
    name: "LeadChecklists",
    component: () => import("@/pages/leads/LeadChecklists.vue"),
  },
  {
    path: "/leads/:leadId",
    name: "Lead",
    component: () => import("@/pages/leads/Lead.vue"),
    props: true,
  },
  {
    path: "/leads/:leadId/proposals/new",
    name: "LeadNewProposal",
    component: () => import("@/pages/leads/NewProposal.vue"),
    props: true,
  },
  // the first page again for a draft proposal: its Update saves and regenerates it
  {
    path: "/leads/:leadId/proposals/:proposalId/setup",
    name: "LeadProposalSetup",
    component: () => import("@/pages/leads/NewProposal.vue"),
    props: true,
  },
  {
    path: "/leads/:leadId/proposals/:proposalId",
    name: "LeadProposal",
    component: () => import("@/pages/leads/Proposal.vue"),
    props: true,
  },
  // the central and per-division overview and reports (docs/companies.md)
  {
    path: "/divisions",
    name: "DivisionsHome",
    component: () => import("@/pages/divisions/DivisionsHome.vue"),
    beforeEnter: () =>
      useAuthStore().canViewDivisionOverview || { name: "Home" },
  },
  {
    path: "/divisions/:division",
    name: "DivisionDashboard",
    component: () => import("@/pages/divisions/DivisionDashboard.vue"),
    props: true,
    beforeEnter: () =>
      useAuthStore().canViewDivisionOverview || { name: "Home" },
  },
  {
    path: "/business-overview",
    name: "DivisionOverview",
    component: () => import("@/pages/divisions/DivisionOverview.vue"),
    beforeEnter: () =>
      useAuthStore().canViewDivisionOverview || { name: "Home" },
  },
  {
    path: "/lead-status",
    name: "DivisionLeads",
    component: () => import("@/pages/divisions/DivisionLeads.vue"),
    beforeEnter: () =>
      useAuthStore().canViewDivisionOverview || { name: "Home" },
  },
  {
    path: "/division-reports",
    name: "DivisionReports",
    component: () => import("@/pages/divisions/DivisionReports.vue"),
    beforeEnter: () =>
      useAuthStore().canViewDivisionOverview || { name: "Home" },
  },
  // the sales dashboards, live from the ERP site (docs/sales-dashboard.md): a salesperson's own
  // day (not for Sales Heads or Sales Managers), and the team's for anyone but a BD (the
  // server refuses both)
  {
    path: "/sales/dashboard",
    name: "SalesDashboard",
    component: () => import("@/pages/sales-dashboard/SalesDashboard.vue"),
    beforeEnter: () => {
      const auth = useAuthStore();
      return (
        (auth.canUseLeads && auth.hasOwnSalesDashboard) || { name: "Home" }
      );
    },
  },
  {
    path: "/sales/team-dashboard",
    name: "SalesTeamDashboard",
    component: () => import("@/pages/sales-dashboard/SalesTeamDashboard.vue"),
    beforeEnter: () => useAuthStore().canUseLeads || { name: "Home" },
  },
  // each month's targets: a Sales Head sets them, the people read theirs (docs/sales-targets.md)
  {
    path: "/sales-targets",
    name: "SalesTargets",
    component: () => import("@/pages/sales-targets/SalesTargets.vue"),
    beforeEnter: () => useAuthStore().canAssignSalesTargets || { name: "Home" },
  },
  {
    path: "/team-targets",
    name: "TeamTargets",
    component: () => import("@/pages/sales-targets/TeamTargets.vue"),
    beforeEnter: () => useAuthStore().canAssignSalesTargets || { name: "Home" },
  },
  // the sales team a Sales Head adds to, changes and removes from (docs/sales-team.md)
  {
    path: "/sales-team",
    name: "SalesTeam",
    component: () => import("@/pages/sales-team/SalesTeam.vue"),
    beforeEnter: () => useAuthStore().canManageSalesTeam || { name: "Home" },
  },
  {
    path: "/my-targets",
    name: "MyTargets",
    component: () => import("@/pages/sales-targets/MyTargets.vue"),
    beforeEnter: () => useAuthStore().hasSalesTargets || { name: "Home" },
  },
  // a division's salespeople's leads of the week, with filters (docs/weekly-lead-report.md)
  {
    path: "/lead-report",
    name: "LeadReport",
    component: () => import("@/pages/weekly-lead-report/WeeklyLeadReport.vue"),
    beforeEnter: () => useAuthStore().hasWeeklyLeadReport || { name: "Home" },
  },
  // expense claims on the ERP site: claim and approve (docs/expenses.md)
  {
    path: "/expenses",
    name: "Expenses",
    component: () => import("@/pages/expenses/Expenses.vue"),
    beforeEnter: () => useAuthStore().canUseLeads || { name: "Home" },
  },
  // the Lead Bank: any active agent adds leads by photo and sees their own (docs/lead-bank.md)
  {
    path: "/lead-bank",
    name: "LeadBank",
    component: () => import("@/pages/lead-bank/LeadBank.vue"),
  },
  {
    path: "/lead-bank/new",
    name: "LeadBankAdd",
    component: () => import("@/pages/lead-bank/LeadBankAdd.vue"),
  },
  {
    path: "/lead-bank/team",
    name: "LeadBankTeam",
    component: () => import("@/pages/lead-bank/LeadBankTeam.vue"),
  },
  {
    path: "/projects",
    name: "TaskyProjects",
    component: () => import("@/pages/tasky/Projects.vue"),
  },
  {
    path: "/templates",
    name: "TaskyTemplates",
    component: () => import("@/pages/tasky/Templates.vue"),
    beforeEnter: () => useAuthStore().canUseTemplates || { name: "Home" },
  },
  {
    path: "/projects/:projectId",
    name: "TaskyProject",
    component: () => import("@/pages/tasky/PMDashboard.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/checklist",
    name: "TaskyChecklist",
    component: () => import("@/pages/tasky/Checklist.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/kanban",
    name: "TaskyKanban",
    component: () => import("@/pages/tasky/Kanban.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/timeline",
    name: "TaskyTimeline",
    component: () => import("@/pages/tasky/Timeline.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/overdue",
    name: "TaskyOverdue",
    component: () => import("@/pages/tasky/Overdue.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/recurring",
    name: "TaskyRecurring",
    component: () => import("@/pages/tasky/ProjectRecurring.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/files",
    name: "TaskyFiles",
    component: () => import("@/pages/tasky/ProjectFiles.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/credentials",
    name: "TaskyCredentials",
    component: () => import("@/pages/tasky/ProjectCredentials.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/access",
    name: "TaskyAccess",
    component: () => import("@/pages/tasky/ProjectAccess.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/meta",
    name: "TaskyMeta",
    component: () => import("@/pages/tasky/ProjectMeta.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/social",
    name: "TaskySocial",
    component: () => import("@/pages/tasky/ProjectSocial.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/ads",
    name: "TaskyAds",
    component: () => import("@/pages/tasky/ProjectAds.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/commission",
    name: "TaskyCommission",
    component: () => import("@/pages/tasky/ProjectCommission.vue"),
    props: true,
  },
  {
    path: "/projects/:projectId/signoff",
    name: "TaskySignoffs",
    component: () => import("@/pages/tasky/ProjectSignoffs.vue"),
    props: true,
  },
  {
    // a new sign-off prepared in full (Edit in full page, docs/project-signoff.md)
    path: "/projects/:projectId/signoff/new",
    name: "TaskySignoffNew",
    component: () => import("@/pages/tasky/SignoffEditor.vue"),
    props: (route) => ({
      projectId: route.params.projectId,
      uat: route.query.uat === "1",
    }),
  },
  {
    path: "/projects/:projectId/signoff/:signoffId",
    name: "TaskySignoff",
    component: () => import("@/pages/tasky/ProjectSignoff.vue"),
    props: true,
  },
  {
    path: "/my-board",
    name: "MyBoard",
    component: () => import("@/pages/tasky/Kanban.vue"),
  },
  {
    path: "/my-tasks",
    name: "TaskyMyTasks",
    component: () => import("@/pages/tasky/MyTasks.vue"),
  },
  {
    path: "/my-work",
    name: "MyWork",
    component: () => import("@/pages/work/MyWork.vue"),
  },
  // everyone may open it: the server gives members their own work only
  {
    path: "/in-progress",
    name: "InProgress",
    component: () => import("@/pages/work/InProgress.vue"),
  },
  // everyone: their own stand-up; the server decides who gets the team view
  {
    path: "/standup",
    name: "Standup",
    component: () => import("@/pages/standup/Standup.vue"),
  },
  // the Messages section: WhatsApp, Instagram, Facebook and the website chat (docs/messages.md);
  // the server checks again on every call
  {
    path: "/messages",
    name: "Messages",
    component: () => import("@/pages/messages/Messages.vue"),
    beforeEnter: () => useAuthStore().canUseMessages || { name: "Home" },
  },
  // every chat waiting for a person, the longest wait first
  {
    path: "/messages/waiting",
    name: "MessagesWaiting",
    component: () => import("@/pages/messages/MessagesWaiting.vue"),
    beforeEnter: () => useAuthStore().canUseMessages || { name: "Home" },
  },
  // the Messages report per purpose and channel (phase 34): managers; the server checks again
  {
    path: "/messages/report",
    name: "MessagesReport",
    component: () => import("@/pages/messages/MessagesReport.vue"),
    beforeEnter: () => {
      const auth = useAuthStore();
      return (
        (auth.canUseMessages && (auth.isAdmin || auth.isManager)) || {
          name: "Messages",
        }
      );
    },
  },
  // Support → Customer chats: customers' ERP chats, live (docs/messages.md, step 6)
  {
    path: "/customer-chats",
    name: "CustomerChats",
    component: () => import("@/pages/customer-chats/CustomerChats.vue"),
    beforeEnter: () => useAuthStore().canUseCustomerChats || { name: "Home" },
  },
  // TBO's own facts for the AI's replies (phase 33, docs/messages.md); the server checks again
  {
    path: "/company-knowledge",
    name: "CompanyKnowledge",
    component: () => import("@/pages/company-knowledge/CompanyKnowledge.vue"),
    beforeEnter: () =>
      useAuthStore().canUseCompanyKnowledge || { name: "Home" },
  },
  // agents: all of Copilot's work on one page; each sees what their permissions allow (docs/tbo-copilot.md)
  {
    path: "/copilot",
    name: "CopilotBoard",
    component: () => import("@/pages/copilot/CopilotBoard.vue"),
  },
  {
    path: "/overview",
    name: "WorkOverview",
    component: () => import("@/pages/work/Overview.vue"),
    beforeEnter: () => useAuthStore().canSeeTeam || { name: "Home" },
  },
  // everyone may open it: their own numbers and the champions, more for heads
  {
    path: "/team-dashboard",
    name: "TeamDashboard",
    component: () => import("@/pages/work/TeamDashboard.vue"),
  },
  // everyone may open it: their own week, their people's for leads and management
  {
    path: "/performance-review",
    name: "PerformanceReview",
    component: () => import("@/pages/work/PerformanceReview.vue"),
  },
  // everyone may open it; the server decides whose numbers they see
  {
    path: "/performance",
    name: "Performance",
    component: () => import("@/pages/performance/Performance.vue"),
  },
  {
    path: "/team",
    name: "TeamWorkload",
    component: () => import("@/pages/work/Team.vue"),
    beforeEnter: () => useAuthStore().canSeeTeam || { name: "Home" },
  },
  {
    path: "/handover",
    name: "EmployeeHandover",
    component: () => import("@/pages/work/EmployeeHandover.vue"),
    beforeEnter: () => useAuthStore().canHandOver || { name: "Home" },
  },
  {
    path: "/adoption",
    name: "Adoption",
    component: () => import("@/pages/work/Adoption.vue"),
    beforeEnter: () => useAuthStore().canSeeAdoption || { name: "Home" },
  },
  // everyone may open it: the server gives members the projects they are on
  {
    path: "/project-status",
    name: "ProjectStatus",
    component: () => import("@/pages/work/ProjectStatus.vue"),
  },
  // not guarded like Overview: project managers without the Overview get
  // weekly reminders linking here, and the server filters what each user sees
  {
    path: "/work-summaries",
    name: "WorkSummaries",
    component: () => import("@/pages/work/WorkSummaries.vue"),
  },
  {
    path: "/calendar",
    name: "WorkCalendar",
    component: () => import("@/pages/work/WorkCalendar.vue"),
  },
  // the team's meetings: cards, filters, starting them and their minutes (?meeting= opens one)
  {
    path: "/meetings",
    name: "Meetings",
    component: () => import("@/pages/meetings/Meetings.vue"),
  },
  {
    path: "/meetings/types",
    name: "MeetingTypes",
    component: () => import("@/pages/meetings/MeetingTypes.vue"),
  },
  {
    path: "/customer-report",
    name: "CustomerReport",
    component: () => import("@/pages/work/CustomerReport.vue"),
    beforeEnter: () => useAuthStore().canSeeCustomerReport || { name: "Home" },
  },
  // every department's month on one page (docs/ceo-report.md)
  {
    path: "/reports/ceo",
    name: "CeoReport",
    component: () => import("@/pages/reports/CeoReport.vue"),
    beforeEnter: () => useAuthStore().canSeeCeoReport || { name: "Home" },
  },
  // the HR and Finance monthly reports (docs/hr-monthly-report.md, docs/finance-monthly-report.md)
  {
    path: "/reports/hr",
    name: "HrReport",
    component: () => import("@/pages/reports/HrReport.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // the month's recruitment (docs/hr-recruitment-report.md)
  {
    path: "/reports/hr-recruitment",
    name: "HrRecruitmentReport",
    component: () => import("@/pages/reports/HrRecruitmentReport.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // today's HR at a glance (docs/hr-dashboard.md)
  {
    path: "/reports/hr-dashboard",
    name: "HrDashboard",
    component: () => import("@/pages/reports/HrDashboard.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // the employee journey, one page per step (docs/hr-dashboard.md)
  ...HR_STEP_KEYS.map((step) => ({
    path: `/hr/${step}`,
    name: hrStepRoute(step),
    component: () => import("@/pages/reports/HrStep.vue"),
    props: { step },
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  })),
  // each step's stages and setup, one list page per ERP record type
  ...HR_STEP_KEYS.flatMap((step) =>
    hrListsOf(step).map((doctype) => ({
      path: `/hr/${step}/${stageSlug(doctype)}`,
      name: hrStageRoute(step, doctype),
      component: () => import("@/pages/reports/HrStage.vue"),
      props: { step, doctype },
      beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
    }))
  ),
  // any HR record's own page, laid out as its ERP desk form (docs/hr-dashboard.md)
  {
    path: "/hr/record/:doctype/:name",
    name: "HrRecord",
    component: () => import("@/pages/reports/HrRecord.vue"),
    props: (route) => ({
      doctype: route.params.doctype,
      name: route.params.name,
      fromDoctype: route.query.from_doctype || undefined,
      fromName: route.query.from_name || undefined,
    }),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // a job offer's letter: its form beside the live letter (docs/hr-dashboard.md)
  {
    path: "/hr/job-offer/:name/letter",
    name: "HrJobOfferLetter",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrJobOfferLetter.vue"),
    props: true,
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // the letters a job offer can go in, and HR's own ones (docs/hr-dashboard.md)
  {
    path: "/hr/offer-letters",
    name: "HrLetterTemplates",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrLetterTemplates.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  {
    path: "/hr/offer-letters/:name",
    name: "HrLetterTemplate",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrLetterTemplate.vue"),
    props: (route) => ({
      name: route.params.name,
      start: route.query.start || undefined,
    }),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // the appointment letter of an accepted job offer, laid out the same
  {
    path: "/hr/job-offer/:name/appointment-letter",
    name: "HrAppointmentLetter",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrAppointmentLetter.vue"),
    props: true,
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // the experience certificate of an employee who left (docs/hr-dashboard.md)
  {
    path: "/hr/employee/:name/experience-certificate",
    name: "HrExperienceCertificate",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrExperienceCertificate.vue"),
    props: true,
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // who is on leave each day of a month (docs/hr-dashboard.md)
  {
    path: "/hr/leave-calendar",
    name: "HrLeaveCalendar",
    component: () =>
      import("@/pages/reports/hr-dashboard/HrLeaveCalendarPage.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // every employee's leave balances and leave (docs/hr-dashboard.md)
  {
    path: "/reports/hr-leave",
    name: "HrLeave",
    component: () => import("@/pages/reports/HrLeave.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  // one month's leave and balances per employee, with a PDF (docs/hr-dashboard.md)
  {
    path: "/reports/hr-leave-report",
    name: "HrLeaveReport",
    component: () => import("@/pages/reports/HrLeaveReport.vue"),
    beforeEnter: () => useAuthStore().canSeeHrReport || { name: "Home" },
  },
  {
    path: "/reports/finance",
    name: "FinanceReport",
    component: () => import("@/pages/reports/FinanceReport.vue"),
    beforeEnter: () => useAuthStore().canSeeFinanceReport || { name: "Home" },
  },
  // the sales reports (docs/sales-reports.md): a salesperson's month and the team's
  {
    path: "/reports/sales",
    name: "SalesEmployeeReport",
    component: () => import("@/pages/reports/SalesEmployeeReport.vue"),
    beforeEnter: () => useAuthStore().canUseLeads || { name: "Home" },
  },
  {
    path: "/reports/sales-head",
    name: "SalesHeadReport",
    component: () => import("@/pages/reports/SalesHeadReport.vue"),
    beforeEnter: () => useAuthStore().canSeeSalesHeadReport || { name: "Home" },
  },
  // the Project Head report (docs/project-head-report.md)
  {
    path: "/reports/projects",
    name: "ProjectReport",
    component: () => import("@/pages/reports/ProjectReport.vue"),
    beforeEnter: () => useAuthStore().canSeeProjectReport || { name: "Home" },
  },
  {
    path: "/support-hours",
    name: "SupportHours",
    component: () => import("@/pages/work/SupportHours.vue"),
    // the same people the server lets in (helpdesk.api.support_contracts)
    beforeEnter: () => useAuthStore().canSeeSupportHours || { name: "Home" },
  },
  {
    path: "/work-summary/:name",
    name: "WorkSummary",
    component: () => import("@/pages/work/WorkSummary.vue"),
    props: true,
  },
  {
    path: "/timesheets",
    name: "TaskyTimesheets",
    component: () => import("@/pages/tasky/Timesheets.vue"),
  },
  {
    path: "/call-logs",
    name: "CallLogs",
    component: () => import("@/pages/call-logs/CallLogs.vue"),
  },

  // Customer Portal Routes
  {
    path: "/my-tickets",
    name: "TicketsCustomer",
    component: () => import("@/pages/ticket/Tickets.vue"),
    meta: {
      public: true,
      auth: true,
    },
  },
  {
    path: "/my-tickets/:ticketId",
    name: "TicketCustomer",
    component: () => import("@/pages/ticket/TicketCustomer.vue"),
    meta: {
      public: true,
      auth: true,
    },
    props: true,
  },
  {
    path: "/my-tickets/new",
    name: "TicketNew",
    component: () => import("@/pages/ticket/TicketNew.vue"),
    props: true,
    meta: {
      onSuccessRoute: "TicketCustomer",
      parent: "TicketsCustomer",
      public: true,
      auth: true,
    },
  },
  {
    path: "/kb-public",
    name: "CustomerKnowledgeBase",
    component: () => import("@/pages/knowledge-base/KnowledgeBaseCustomer.vue"),
    meta: {
      public: true,
      auth: true,
    },
  },
  {
    path: "/kb-public/:categoryId",
    name: "Articles",
    component: () => import("@/pages/knowledge-base/Articles.vue"),
    props: true,
    meta: {
      public: true,
      auth: true,
    },
  },
  {
    path: "/kb-public/articles/:articleId",
    name: "ArticlePublic",
    component: () => import("@/pages/knowledge-base/Article.vue"),
    props: true,
    meta: {
      public: true,
      auth: true,
    },
  },

  // Additonal routes
  {
    path: "/:pathMatch(.*)*",
    name: "Invalid Page",
    component: () => import("@/pages/InvalidPage.vue"),
  },
];

const routes = [
  // Renders bare — no portal chrome.
  {
    path: "/onboarding",
    name: "Persona",
    component: () => import("@/pages/PersonaForm.vue"),
    beforeEnter: () => canViewPersona(useAuthStore()) || { name: "Home" },
  },
  {
    path: "/",
    component: () => import("@/roots/PortalRoot.vue"),
    children: portalRoutes,
  },
];

const handleMobileView = (componentName: string) => {
  return isMobileView.value ? `Mobile${componentName}` : componentName;
};

export const router = createRouter({
  history: createWebHistory("/helpdesk/"),
  routes,
});

rememberScroll(router);

// A deploy renames the page chunks, so a tab opened before it asks for files that are
// gone. Load the page fresh instead; the session flag stops a loop if the file is
// really missing.
const STALE_RELOAD_KEY = "hd-stale-chunk-reload";
router.onError((error, to) => {
  const stale =
    /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module/i.test(
      error?.message || ""
    );
  if (!stale) return;
  let reloaded = false;
  try {
    reloaded = sessionStorage.getItem(STALE_RELOAD_KEY) === to.fullPath;
    sessionStorage.setItem(STALE_RELOAD_KEY, to.fullPath);
  } catch {
    // no storage: still reload once, below
  }
  if (!reloaded) window.location.assign(router.resolve(to).href);
});
router.afterEach(() => {
  try {
    sessionStorage.removeItem(STALE_RELOAD_KEY);
  } catch {
    // ignore
  }
});

router.beforeEach(async (to, _, next) => {
  const authStore = useAuthStore();
  isCustomerPortal.value = to.meta.public || false;
  if (authStore.isLoggedIn) {
    await authStore.init();
  }

  const permissions = authStore.companyPermissions;
  // the meetings waiting for my approval (the sidebar's Approvals): an approver's duty,
  // so it opens whatever the role ticks or the walls hold back; the server lists only
  // their own, and the page then shows only that card (docs/meetings.md)
  const approvals = to.name === "Meetings" && to.query.view === "approvals";
  // a page the company role ticks opens past the department walls below
  const ticked = approvals || routeTicked(permissions, String(to.name));
  // where a wall sends its people: the first of `names` open to them, else Home itself,
  // so a role that ticks neither can't be sent round in circles
  const land = (...names: string[]) => {
    const name = names.find((n) => routeOpen(permissions, n)) || "Home";
    if (name === to.name) next();
    else next({ name });
  };

  const interrupt = personaInterrupt(to, authStore);
  if (interrupt) return next(interrupt);

  if (!authStore.isLoggedIn) {
    const redirectURL = to.fullPath !== "/" ? to.fullPath : "";

    window.location.href =
      LOGIN_PAGE +
      (redirectURL ? `?redirect-to=/helpdesk${redirectURL}` : "/helpdesk");
  } else if (!to.meta.public && !authStore.hasDeskAccess) {
    next({ name: "TicketsCustomer" });
  } else if (
    !to.meta.public &&
    !approvals &&
    !routeOpen(permissions, String(to.name))
  ) {
    // the page isn't open to their role in the active company
    next({ name: "Home" });
  } else if (
    LEAD_BANK_ROUTES.has(String(to.name)) &&
    !authStore.canUseLeadBank
  ) {
    next({ name: "Home" });
  } else if (!to.meta.public && !ticked && authStore.isSalesEmployee) {
    // salespeople see the sales screens, and whatever else their role ticks; the
    // Scoreboard when Leads is off
    const name = String(to.name);
    const allowed =
      salesRouteOpen(name, authStore.canWorkTickets) &&
      (!LEADS_ROUTES.has(name) || authStore.canUseLeads);
    if (allowed) next();
    else if (authStore.canUseLeads) land("Leads", "TeamDashboard");
    else land("TeamDashboard");
  } else if (
    !to.meta.public &&
    !ticked &&
    authStore.isContentTeam &&
    !CONTENT_TEAM_ROUTES.has(String(to.name))
  ) {
    // writers and designers land on the content calendar, not tickets
    land("ContentCalendar");
  } else if (
    !ticked &&
    authStore.isDmEmployee &&
    DM_EMPLOYEE_HIDDEN_ROUTES.has(String(to.name))
  ) {
    // DM Employees work on projects and content, not support
    next({ name: "Home" });
  } else if (
    !ticked &&
    !authStore.inContentTeam &&
    CONTENT_ROUTES.has(String(to.name))
  ) {
    // the content calendar is only for its team
    next({ name: "Home" });
  } else if (
    !ticked &&
    authStore.isErpOnly &&
    ERP_EMPLOYEE_HIDDEN_ROUTES.has(String(to.name))
  ) {
    next({ name: "Home" });
  } else if (LEADS_ROUTES.has(String(to.name)) && !authStore.canUseLeads) {
    next({ name: "Home" });
  } else if (to.name === "TicketAgent" && !authStore.isAgent) {
    const ticketId = to.params.ticketId;
    next({
      name: "TicketCustomer",
      params: { ticketId },
    });
  } else {
    next();
  }
});

router.afterEach(async (to) => {
  if (to.meta.public) return;
  const { users } = useUserStore();
  if (!users?.fetched) {
    await users.fetch();
  }
});
