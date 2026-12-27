// What a company role lets someone open (docs/companies.md, "Roles & permissions"). The
// features are the menu's items, by id (helpdesk.company_roles.SECTIONS); a few items share
// one feature. An item or route of no feature isn't limited by company roles.
import {
  CONTENT_TEAM_ROUTES,
  DM_EMPLOYEE_HIDDEN_ROUTES,
  salesRouteOpen,
} from "@/pages/content/contentTeam";
import { agentNavAreas } from "./navigation";

export interface FeaturePermission {
  open: number;
  create?: number;
  edit?: number;
  delete?: number;
  scope?: "own" | "company" | "";
}
export type CompanyPermissions = Record<string, FeaturePermission>;

const SHARED: Record<string, string> = {
  board: "my-work",
  calendar: "my-work",
  // the Meetings page on the meetings waiting for my approval
  "meeting-approvals": "all-meetings",
  "lead-bank-add": "lead-bank",
  "team-targets": "sales-targets",
};
const HR_OWN = new Set(["hr-dashboard", "hr-report", "hr-recruitment-report"]);

/** The feature a menu item belongs to. */
export function featureOf(id: string): string {
  if (SHARED[id]) return SHARED[id];
  if (id.startsWith("hr-") && !HR_OWN.has(id)) return "hr-steps";
  return id;
}

/** Whether the company role opens the menu item; true when no role limits them. */
export function featureOpen(
  permissions: CompanyPermissions | null,
  id: string
): boolean {
  return !permissions || !!permissions[featureOf(id)]?.open;
}

let routes: Map<string, Set<string>> | null = null;

/** route name → the features of the menu items that lead there */
function routeFeatures(): Map<string, Set<string>> {
  if (routes) return routes;
  routes = new Map();
  const add = (name: string | undefined, feature: string) => {
    if (!name) return;
    if (!routes!.has(name)) routes!.set(name, new Set());
    routes!.get(name)!.add(feature);
  };
  for (const area of agentNavAreas) {
    for (const group of area.groups) {
      for (const item of group.items) {
        const feature = featureOf(item.id);
        add(item.to, feature);
        item.also?.forEach((name) => add(name, feature));
        item.children?.forEach((child) => add(child.to.name, feature));
      }
    }
  }
  return routes;
}

/** Whether the company role opens a route: one of its menu items' features is open. Home
 * always opens, so nobody is left with nowhere to land. */
export function routeOpen(
  permissions: CompanyPermissions | null,
  name: string | undefined
): boolean {
  if (!permissions || !name || name === "Home") return true;
  const features = routeFeatures().get(name);
  return !features || [...features].some((f) => !!permissions[f]?.open);
}

// a job's wall that keeps whole pages out (helpdesk.company_role_limits.RoleFacts.walls)
export type RoleWall = "sales" | "dm" | "content";
const WALL_HIDES: Record<RoleWall, (name: string) => boolean> = {
  sales: (name) => !salesRouteOpen(name, true),
  dm: (name) => DM_EMPLOYEE_HIDDEN_ROUTES.has(name),
  content: (name) => !CONTENT_TEAM_ROUTES.has(name),
};

/** The wall that keeps every page of a feature hidden even when it is ticked, if any. */
export function hiddenByWall(
  walls: RoleWall[],
  feature: string
): RoleWall | undefined {
  const names = [...routeFeatures()]
    .filter(([, features]) => features.has(feature))
    .map(([name]) => name);
  if (!names.length) return undefined;
  return walls.find((wall) => names.every(WALL_HIDES[wall]));
}
