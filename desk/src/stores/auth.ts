import type { CompanyPermissions } from "@/components/layouts/companyFeatures";
import type { Division } from "@/pages/divisions/divisions";
import { LOGIN_PAGE, router } from "@/router";
import { call, createResource } from "frappe-ui";
import { defineStore } from "pinia";
import { computed, ComputedRef, Ref, ref } from "vue";

const URI_LOGIN = "login";
const URI_LOGOUT = "logout";
/** A lead's remarks that didn't save (pages/leads/leads.ts): only for the person who typed them. */
export const UNSAVED_NOTE_PREFIX = "hd-lead-unsaved-note:";
// a person's unsaved lead checklist answers, per division (whose ERP site numbers its own leads)
export const CHECKLIST_DRAFTS_PREFIX = "hd-lead-checklist-drafts:";
// before they were per person: one shared key, still cleared at log out
const OLD_CHECKLIST_DRAFTS = "lead-checklist-drafts";
const URI_USER_INFO = "helpdesk.api.auth.get_user";

/**
 * This is supposed to be the entry point of authentication. This will be
 * called from router itself. Hence the router instance from `useRouter()` will
 * not be available. All Authentication related logic should go in this file.
 * Some of these might contain async methods, beware. */
export const useAuthStore = defineStore("auth", () => {
  const userInfo = createResource({
    url: URI_USER_INFO,
  });
  const init = async () => {
    if (userInfo.fetched) return;
    await userInfo.fetch();
  };
  const reloadUser = userInfo.reload;

  const user__ = computed(() => userInfo.data || {});
  const hasDeskAccess: ComputedRef<boolean> = computed(
    () => user__.value.has_desk_access
  );
  const isAdmin: ComputedRef<boolean> = computed(() => user__.value.is_admin);
  const isAgent: ComputedRef<boolean> = computed(() => user__.value.is_agent);
  const hasAgentRecord: ComputedRef<boolean> = computed(
    () => user__.value.has_agent_record
  );
  const isManager: ComputedRef<boolean> = computed(
    () => user__.value.is_manager
  );
  const isProjectManager: ComputedRef<boolean> = computed(
    () => user__.value.is_project_manager
  );
  const canSeeOverview: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_overview
  );
  // the Overview and Team pages and a team member's My Work: who sees the overview, and
  // the Digital Marketing Head (helpdesk.api.work.can_see_team)
  const canSeeTeam: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_team
  );
  // sees every meeting and its minutes: the Meetings page opens on the team's
  const isMeetingsAdmin: ComputedRef<boolean> = computed(
    () => !!user__.value.is_meetings_admin
  );
  // the Adoption page: managers and project coordinators (helpdesk.adoption)
  // hands a leaving person's work over (helpdesk.api.employee_handover)
  const canHandOver: ComputedRef<boolean> = computed(
    () => !!user__.value.can_hand_over
  );
  const canSeeAdoption: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_adoption
  );
  // writers, designers and marketers who only work on content
  const isContentTeam: ComputedRef<boolean> = computed(
    () => !!user__.value.is_content_team
  );
  // approves content posts after the client does (System Managers can too)
  const isDmHead: ComputedRef<boolean> = computed(
    () => !!user__.value.is_dm_head
  );
  // DM Coordinators, managers and System Managers; everyone else only attaches files
  const canEditContent: ComputedRef<boolean> = computed(
    () => !!user__.value.can_edit_content
  );
  // the Digital Marketing Head's monthly report (docs/dm-monthly-report.md)
  const canSeeDmReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_dm_report
  );
  // an HR Manager who is no admin: Settings → Employees and Invite employees
  // (docs/employee-onboarding.md); admins have Agents and Invite Agents
  const isHrOnboarding: ComputedRef<boolean> = computed(
    () => !!user__.value.can_onboard && !isAdmin.value && !isManager.value
  );
  // the HR and Finance monthly reports (docs/hr-monthly-report.md, docs/finance-monthly-report.md)
  const canSeeHrReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_hr_report
  );
  const canSeeFinanceReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_finance_report
  );
  // the CEO report (docs/ceo-report.md)
  const canSeeCeoReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_ceo_report
  );
  // the Sales Head report (docs/sales-reports.md)
  const canSeeSalesHeadReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_sales_head_report
  );
  // the Project Head report (docs/project-head-report.md)
  const canSeeProjectReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_project_report
  );
  // the only people who see the content calendar and content performance
  const inContentTeam: ComputedRef<boolean> = computed(
    () => !!user__.value.in_content_team
  );
  // ERP Employees: no work Calendar, and no Digital department (server side)
  const isErpOnly: ComputedRef<boolean> = computed(
    () => !!user__.value.is_erp_only
  );
  // DM Employees: no tickets, customers, contacts, templates, KB or reports
  const isDmEmployee: ComputedRef<boolean> = computed(
    () => !!user__.value.is_dm_employee
  );
  // Sales Employees: the sales screens only (salesRouteOpen), docs/departments.md
  const isSalesEmployee: ComputedRef<boolean> = computed(
    () => !!user__.value.is_sales_employee
  );
  // a Sales Employee who is no manager: Leads shows them Today's calls and their own leads;
  // a department head is told apart by the Leads options (is_bd)
  const isSalesBd: ComputedRef<boolean> = computed(
    () => !!user__.value.is_sales_bd
  );
  // Sales → Dashboard is a salesperson's own day: not for Sales Heads or Sales Managers
  const hasOwnSalesDashboard: ComputedRef<boolean> = computed(
    () => !!user__.value.has_own_sales_dashboard
  );
  // the Tickets list and New ticket: System / Agent Managers, the ERP team and Sales roles
  // with Tickets ticked
  const canWorkTickets: ComputedRef<boolean> = computed(
    () => !!user__.value.can_work_tickets
  );
  // the Messages section: managers and the front-desk team (docs/messages.md)
  const canUseMessages: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_messages
  );
  // Support → Customer chats: the people who work Support's tickets
  const canUseCustomerChats: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_customer_chats
  );
  // Company knowledge: the people who work Messages read it; managers and the knowledge
  // editors' team change it (docs/messages.md, company knowledge)
  const canUseCompanyKnowledge: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_company_knowledge
  );
  const canEditCompanyKnowledge: ComputedRef<boolean> = computed(
    () => !!user__.value.can_edit_company_knowledge
  );
  // the Leads page, live from the CRM site (docs/leads.md)
  const canUseLeads: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_leads
  );
  // Add a lead and My leads: every active agent while Leads is on (docs/lead-bank.md)
  const canUseLeadBank: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_lead_bank
  );
  // divisions the person may switch to, the active one, and what they may do with them
  // (docs/companies.md); the server enforces every one of these
  const divisions: ComputedRef<Division[]> = computed(
    () => user__.value.divisions || []
  );
  const activeDivision: ComputedRef<string | null> = computed(
    () => user__.value.active_division || null
  );
  const isSuperAdmin: ComputedRef<boolean> = computed(
    () => !!user__.value.is_super_admin
  );
  const canManageDivisions: ComputedRef<boolean> = computed(
    () => !!user__.value.can_manage_divisions
  );
  // a Super Admin, or anyone in several divisions (divisions.can_switch_division)
  const canSwitchDivision: ComputedRef<boolean> = computed(
    () => !!user__.value.can_switch_division
  );
  // a Division Admin of the active company is a Sales Manager on the ERP site
  // (divisions.ERP_SALES_ROLES), so they set up its lead departments; a Group Admin isn't
  const isActiveDivisionAdmin: ComputedRef<boolean> = computed(
    () =>
      canUseLeads.value &&
      divisions.value.find((d) => d.name === activeDivision.value)?.role ===
        "Division Admin"
  );
  // a Division Sales User of the active division works their own and allocated leads and
  // sees none of the team's figures (docs/companies.md)
  const isDivisionSalesUser: ComputedRef<boolean> = computed(
    () =>
      !isSuperAdmin.value &&
      divisions.value.find((d) => d.name === activeDivision.value)?.role ===
        "Division Sales User"
  );
  const canViewDivisionOverview: ComputedRef<boolean> = computed(
    () => !!user__.value.can_view_division_overview
  );
  // what the active company's role lets them open and do, by feature (the menu ids of
  // company_roles.SECTIONS); null when no company role limits them
  const companyPermissions: ComputedRef<CompanyPermissions | null> = computed(
    () => user__.value.company_permissions || null
  );
  // Settings → Roles & permissions: Super Admins and Company Super Admins
  const canManageCompanyRoles: ComputedRef<boolean> = computed(
    () => !!user__.value.can_manage_company_roles
  );
  // where the overview and reports open: the active division when its figures are theirs
  const overviewDivision: ComputedRef<string | null> = computed(
    () => user__.value.overview_division || null
  );
  // the Sales area of the sidebar: sales, presales and their heads and managers only
  const inSales: ComputedRef<boolean> = computed(() => !!user__.value.in_sales);
  // Sales targets: Sales Heads set each month's targets (docs/sales-targets.md)
  const canAssignSalesTargets: ComputedRef<boolean> = computed(
    () => !!user__.value.can_assign_sales_targets
  );
  // Sales targets (their own): Presales Executives and Sales Users read theirs
  // Sales team: Sales Heads only; a Division Admin sets targets but not the team's roles
  const canManageSalesTeam: ComputedRef<boolean> = computed(
    () => !!user__.value.can_manage_sales_team
  );
  const hasSalesTargets: ComputedRef<boolean> = computed(
    () => !!user__.value.has_sales_targets
  );
  // Sales → Lead report, in a division that keeps it (docs/weekly-lead-report.md)
  const hasWeeklyLeadReport: ComputedRef<boolean> = computed(
    () => !!user__.value.has_weekly_lead_report
  );
  // Presales Executives don't get Today's calls: no sidebar item, no pill, never the landing tab
  const hideTodaysCalls: ComputedRef<boolean> = computed(
    () => !!user__.value.hide_todays_calls
  );
  // the server allows the same people (helpdesk.api.customer_report, support_contracts)
  const canSeeCustomerReport: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_customer_report
  );
  const canSeeSupportHours: ComputedRef<boolean> = computed(
    () => !!user__.value.can_see_support_hours
  );
  // Project templates (helpdesk.tasky.permissions.can_use_templates)
  const canUseTemplates: ComputedRef<boolean> = computed(
    () => !!user__.value.can_use_templates
  );
  // managers, Project Managers and department heads set customers' ticket owners
  const canSetTicketOwner: ComputedRef<boolean> = computed(
    () => !!user__.value.can_set_ticket_owner
  );
  const telephonyInstalled: ComputedRef<boolean> = computed(
    () => !!user__.value.telephony_installed
  );
  const userId: ComputedRef<string> = computed(() => user__.value.user_id);
  const userImage: ComputedRef<string> = computed(
    () => user__.value.user_image
  );
  const userFirstName: ComputedRef<string> = computed(
    () => user__.value.user_first_name
  );
  const userName: ComputedRef<string> = computed(() => user__.value.user_name);
  const username: ComputedRef<string> = computed(() => user__.value.username);
  const availability: ComputedRef<string> = computed(
    () => user__.value.availability || ""
  );
  const availabilityChangedOn: ComputedRef<string> = computed(
    () => user__.value.availability_changed_on || ""
  );
  const timezone: ComputedRef<string> = computed(() => user__.value.time_zone);
  const language: ComputedRef<string> = computed(() => user__.value.language);
  const userTeams: ComputedRef<string[]> = computed(
    () => user__.value.user_teams
  );
  const personaCaptured: ComputedRef<boolean> = computed(
    () => !!user__.value.persona_captured
  );
  // chime with a new ticket's notice (Settings → Preferences, default off)
  const newTicketSound: ComputedRef<boolean> = computed(
    () => !!user__.value.new_ticket_sound
  );

  function sessionUser() {
    const cookies = new URLSearchParams(document.cookie.split("; ").join("&"));
    let _sessionUser = cookies.get("user_id");
    if (_sessionUser === "Guest") {
      _sessionUser = null;
    }
    return _sessionUser;
  }
  const user: Ref<string> = ref(sessionUser());
  const isLoggedIn: ComputedRef<boolean> = computed(() => !!user.value);
  const login = createResource({
    url: URI_LOGIN,
    onError() {
      throw new Error("Invalid email or password");
    },
    onSuccess() {
      user.value = sessionUser();
      login.reset();
      router.replace({ path: "/" });
    },
  });

  function logout() {
    user.value = null;
    dropSignedInDrafts();
    call(URI_LOGOUT).then(() => {
      window.location.href = LOGIN_PAGE;
    });
  }

  function dropSignedInDrafts() {
    try {
      Object.keys(localStorage)
        .filter(
          (key) =>
            key.startsWith(UNSAVED_NOTE_PREFIX) ||
            key.startsWith(CHECKLIST_DRAFTS_PREFIX) ||
            key === OLD_CHECKLIST_DRAFTS
        )
        .forEach((key) => localStorage.removeItem(key));
    } catch {}
  }

  return {
    hasDeskAccess,
    init,
    isAdmin,
    isAgent,
    hasAgentRecord,
    isManager,
    isProjectManager,
    canSeeOverview,
    canSeeTeam,
    isMeetingsAdmin,
    canSeeAdoption,
    canHandOver,
    canSeeCustomerReport,
    canSeeSupportHours,
    canUseTemplates,
    canSetTicketOwner,
    isContentTeam,
    isDmHead,
    canEditContent,
    canSeeDmReport,
    canSeeHrReport,
    isHrOnboarding,
    canSeeFinanceReport,
    canSeeCeoReport,
    canSeeSalesHeadReport,
    canSeeProjectReport,
    inContentTeam,
    isErpOnly,
    isDmEmployee,
    isSalesEmployee,
    isSalesBd,
    hasOwnSalesDashboard,
    canWorkTickets,
    canUseMessages,
    canUseCustomerChats,
    canUseCompanyKnowledge,
    canEditCompanyKnowledge,
    canUseLeads,
    canUseLeadBank,
    divisions,
    activeDivision,
    isSuperAdmin,
    canManageDivisions,
    canSwitchDivision,
    isActiveDivisionAdmin,
    isDivisionSalesUser,
    canViewDivisionOverview,
    companyPermissions,
    canManageCompanyRoles,
    overviewDivision,
    canAssignSalesTargets,
    canManageSalesTeam,
    hasSalesTargets,
    hasWeeklyLeadReport,
    inSales,
    hideTodaysCalls,
    telephonyInstalled,
    isLoggedIn,
    login,
    reloadUser,
    userFirstName,
    userId,
    userImage,
    userName,
    username,
    availability,
    availabilityChangedOn,
    timezone,
    language,
    userTeams,
    personaCaptured,
    newTicketSound,
    user,
    logout,
  };
});
