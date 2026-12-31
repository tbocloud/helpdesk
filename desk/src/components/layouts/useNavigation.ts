import { currentView, useView } from "@/composables/useView";
import { featureOpen } from "./companyFeatures";
import {
  CONTENT_ROUTES,
  CONTENT_TEAM_ROUTES,
  DM_EMPLOYEE_HIDDEN_ROUTES,
  ERP_EMPLOYEE_HIDDEN_ROUTES,
  salesRouteOpen,
} from "@/pages/content/contentTeam";
import { batchesOn } from "@/pages/leads/callBatches";
import { leadOptions, loadLeadOptions } from "@/pages/leads/leads";
import { useAuthStore } from "@/stores/auth";
import { useSidebarStore } from "@/stores/sidebar";
import { __ } from "@/translation";
import { getIcon, isCustomerPortal } from "@/utils";
import { createResource } from "frappe-ui";
import { computed, watch } from "vue";
import { useRoute } from "vue-router";
import LucideBookmark from "~icons/lucide/bookmark";
import {
  agentNavAreas,
  customerNavAreas,
  type NavArea,
  type NavChild,
  type NavItem,
} from "./navigation";

/**
 * What the sidebar shows this person, and where they are in it. The role and
 * department rules live here, once: a page someone can't use never appears.
 */
export function useNavigation() {
  const route = useRoute();
  const authStore = useAuthStore();
  const sidebarStore = useSidebarStore();
  const { pinnedViews } = useView();

  // Counts of work waiting on the agent (open tickets / tasks assigned to them)
  const navCounts = createResource({
    url: "helpdesk.api.sidebar.get_nav_counts",
    auto: !isCustomerPortal.value,
  });

  // The Leads page's own rules for its tabs (pages/leads/Leads.vue): a BD sees Today's
  // calls, their leads, Follow-up and Commission, nothing of the team's. The options come
  // from the CRM site; until they arrive a BD is told by their role.
  watch(
    () => !isCustomerPortal.value && authStore.canUseLeads,
    (on) => on && loadLeadOptions(),
    { immediate: true }
  );
  const isBd = computed(() => leadOptions.data?.is_bd ?? authStore.isSalesBd);
  const hasBatches = computed(() => batchesOn(leadOptions.data));
  // Today's calls: for members of a department with call batches, but not Presales Executives
  const todaysCalls = computed(
    () => hasBatches.value && !authStore.hideTodaysCalls
  );
  // the ERP site decides who may plan (a Sales Manager, a head); a BD never does
  // a department's viewer watches Assign leads even as a BD
  const canPlanCalls = computed(
    () =>
      !!leadOptions.data?.departments?.some(
        (d) =>
          d.call_batches_enabled &&
          (!isBd.value || d.is_viewer || isTicked("assign-leads"))
      )
  );
  const canViewBusiness = computed(() => !!leadOptions.data?.can_view_business);
  // the team's figures: not for a BD, nor a Division Sales User (docs/companies.md)
  const seesTeam = computed(
    () => !isBd.value && !authStore.isDivisionSalesUser
  );

  // the company role ticks the item: its tick decides, not the person's job
  function isTicked(id: string) {
    return (
      !!authStore.companyPermissions &&
      featureOpen(authStore.companyPermissions, id)
    );
  }

  function isLeadTabVisible(item: NavItem) {
    const ticked = isTicked(item.id);
    switch (item.leadTab) {
      case "today":
        return todaysCalls.value;
      case "all":
        // a BD with Today's calls has it in its place
        return ticked || !(isBd.value && todaysCalls.value);
      case "overview":
        return ticked || seesTeam.value;
      case "business":
        return (ticked || seesTeam.value) && canViewBusiness.value;
      default:
        return true;
    }
  }

  // the tab the Leads page opens on when the URL names none
  function defaultLeadTab() {
    if (isBd.value) {
      if (todaysCalls.value) return "today";
      return hasBatches.value ? "mine" : "call_today";
    }
    if (authStore.isSalesEmployee && todaysCalls.value) return "today";
    return seesTeam.value ? "overview" : "all";
  }

  // the department walls (docs/departments.md)
  function isPastWalls(to: string) {
    return (
      (authStore.inContentTeam || !CONTENT_ROUTES.has(to)) &&
      (!authStore.isErpOnly || !ERP_EMPLOYEE_HIDDEN_ROUTES.has(to)) &&
      (!authStore.isDmEmployee || !DM_EMPLOYEE_HIDDEN_ROUTES.has(to)) &&
      (!authStore.isSalesEmployee ||
        salesRouteOpen(to, authStore.canWorkTickets)) &&
      (!authStore.isContentTeam || CONTENT_TEAM_ROUTES.has(to))
    );
  }

  function isItemVisible(item: NavItem) {
    if (isCustomerPortal.value) return true;
    if (item.approversOnly) return !!navCounts.data?.meeting_approver;
    const ticked = isTicked(item.id);
    return (
      featureOpen(authStore.companyPermissions, item.id) &&
      (ticked || isPastWalls(item.to)) &&
      (!item.leadTab || isLeadTabVisible(item)) &&
      (!item.ticketWorkersOnly || ticked || authStore.canWorkTickets) &&
      (!item.messagesOnly || authStore.canUseMessages) &&
      (!item.customerChatsOnly || authStore.canUseCustomerChats) &&
      (!item.companyKnowledgeOnly || authStore.canUseCompanyKnowledge) &&
      (!item.leadsOnly || authStore.canUseLeads) &&
      (!item.leadBankOnly || authStore.canUseLeadBank) &&
      (!item.callPlannerOnly || canPlanCalls.value) &&
      (!item.templatesOnly || authStore.canUseTemplates) &&
      (!item.overviewOnly || ticked || authStore.canSeeOverview) &&
      (!item.teamOnly || authStore.canSeeTeam) &&
      (!item.adoptionOnly || authStore.canSeeAdoption) &&
      (!item.handOverOnly || authStore.canHandOver) &&
      (!item.customerReportOnly || authStore.canSeeCustomerReport) &&
      (!item.supportHoursOnly || authStore.canSeeSupportHours) &&
      (!item.divisionOverviewOnly || authStore.canViewDivisionOverview) &&
      (!item.hrReportOnly || authStore.canSeeHrReport) &&
      (!item.ceoReportOnly || authStore.canSeeCeoReport) &&
      (!item.financeReportOnly || authStore.canSeeFinanceReport) &&
      (!item.salesHeadReportOnly || authStore.canSeeSalesHeadReport) &&
      (!item.projectReportOnly || authStore.canSeeProjectReport) &&
      (!item.salesHeadOnly || authStore.canAssignSalesTargets) &&
      (!item.salesTeamOnly || authStore.canManageSalesTeam) &&
      (!item.ownTargetsOnly || authStore.hasSalesTargets) &&
      (!item.weeklyLeadReportOnly || authStore.hasWeeklyLeadReport) &&
      (!item.dmReportOnly || authStore.canSeeDmReport) &&
      (!item.salesManagersOnly || ticked || seesTeam.value) &&
      (!item.ownDashboardOnly || authStore.hasOwnSalesDashboard)
    );
  }

  // saved views are ticket views: a salesperson has them only with Tickets
  const savedViews = computed<NavChild[]>(() =>
    (authStore.isSalesEmployee && !authStore.canWorkTickets) ||
    isCustomerPortal.value
      ? []
      : (pinnedViews.value || []).map((view: any) => ({
          id: view.name,
          label: view.label,
          icon: getIcon(view.icon),
          to: { name: view.route_name, query: { view: view.name } },
          view,
          onSelect: () => {
            currentView.value = { label: view.label, icon: view.icon };
          },
        }))
  );

  // "Leads" opens the list; a BD's plain link lands on their own default tab
  function withQuery(item: NavItem): NavItem {
    if (!item.leadTab) return item;
    if (item.leadTab === "all") {
      if (!isBd.value) return { ...item, query: { view: "all" } };
      // a BD with Today's calls opens on them, so their list is a tab of its own
      return todaysCalls.value ? { ...item, query: { view: "mine" } } : item;
    }
    return { ...item, query: { view: item.leadTab } };
  }

  // Role flags and the CRM options change rarely, so this is worked out when they do and
  // not on every route change: the route only moves `active`.
  const areas = computed<NavArea[]>(() => {
    const source = isCustomerPortal.value ? customerNavAreas : agentNavAreas;
    // only the people in sales get the Sales area, and whoever's company role ticks its pages
    return source
      .filter(
        (area) =>
          area.id !== "sales" ||
          authStore.inSales ||
          !!authStore.companyPermissions
      )
      .map((area) => ({
        ...area,
        groups: area.groups
          .map((group, index) => ({
            ...group,
            items: group.items.filter(isItemVisible).map(withQuery),
            trees:
              area.id === "support" && index === 0 && savedViews.value.length
                ? [
                    {
                      id: "saved-views",
                      label: __("Saved views"),
                      icon: LucideBookmark,
                      children: savedViews.value,
                    },
                  ]
                : [],
          }))
          .filter((group) => group.items.length || group.trees.length),
      }))
      .filter((area) => area.groups.length);
  });

  // Several items can share the Leads page, told apart by their tab. The page drops the
  // tab from the URL when it is the one it opens on, so that one is assumed. The list
  // item also keeps the tabs no other item owns (My leads, Call today, Follow-up).
  const OWN_LEAD_TABS = ["today", "overview", "business", "commission"];
  function isOnItem(item: NavItem, name: string, view?: string) {
    if (item.also?.includes(name)) return true;
    if (item.to !== name) return false;
    // a page's own view (Meetings → Approvals) is its item's; the page's plain item
    // keeps the rest
    if (!item.leadTab && item.query?.view) return view === item.query.view;
    if (!item.leadTab) return true;
    const tab = view || defaultLeadTab();
    return item.leadTab === "all"
      ? !OWN_LEAD_TABS.includes(tab)
      : item.leadTab === tab;
  }

  // The page the route belongs to: a saved view wins over its list page, and a
  // detail page (a ticket, a project tab) keeps its list page highlighted.
  const active = computed<{
    areaId: string;
    itemId: string;
    treeId?: string;
    /** the item whose sub-pages hold the page */
    foldId?: string;
  } | null>(() => {
    const view = route.query.view as string | undefined;
    const name = route.name as string;
    for (const area of areas.value) {
      for (const group of area.groups) {
        for (const tree of group.trees || []) {
          if (view && tree.children.some((child) => child.id === view)) {
            return { areaId: area.id, itemId: view, treeId: tree.id };
          }
        }
      }
    }
    for (const area of areas.value) {
      for (const group of area.groups) {
        const item = group.items.find((i) => isOnItem(i, name, view));
        // an item with pages under it opens to show them
        if (item)
          return {
            areaId: area.id,
            itemId: item.id,
            foldId: item.children?.length ? item.id : undefined,
          };
        for (const parent of group.items) {
          const child = parent.children?.find((c) => c.to.name === name);
          if (child)
            return { areaId: area.id, itemId: child.id, foldId: parent.id };
        }
      }
    }
    return null;
  });

  // A deep link or any navigation shows the area the page belongs to, and opens
  // (never closes) the tree holding it. Picking another area by hand sticks
  // until the next navigation.
  watch(
    () => `${String(route.name)}|${route.query.view}|${active.value?.areaId}`,
    () => {
      if (!active.value) return;
      sidebarStore.selectedAreaId = active.value.areaId;
      if (active.value.treeId) {
        sidebarStore.setTreeOpen(active.value.treeId, true);
      }
      if (active.value.foldId) {
        sidebarStore.setFoldOpen(active.value.foldId, true);
      }
    },
    { immediate: true }
  );

  watch(
    () => [route.name, route.query.view],
    () => {
      if (!isCustomerPortal.value) navCounts.reload();
    }
  );

  const selectedArea = computed(
    () =>
      areas.value.find((area) => area.id === sidebarStore.selectedAreaId) ||
      areas.value[0]
  );

  return { areas, active, selectedArea, navCounts };
}
