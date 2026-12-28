"""What the hub's own rules keep from a company role, whatever is ticked
(docs/companies.md, "Blocked by a hub rule").

A role's checkboxes only narrow what its people open; many pages have a rule of their own in
the code (`helpdesk.api.auth.get_user`, the router, `useNavigation`). Settings → Roles &
permissions shows here, next to each page, when such a rule stands in the way:

- `blocked`: nobody opens it through this role as it is ticked;
- `needs`: only the ones who also have something the role can't give (an HR role, a place on
  a team).

This explains the rules and enforces nothing: a page's own check stays where it is. Change
a page's rule there and its line here together.
"""

from frappe import _

from helpdesk.company_roles import FEATURES, SECTIONS, derived_role, job_roles
from helpdesk.content_team import (
    CONTENT_TEAM_ROLE,
    DM_EMPLOYEE_ROLE,
    DM_HEAD_ROLE,
    ERP_EMPLOYEE_ROLE,
    PRESALES_EXECUTIVE_ROLE,
    SALES_EMPLOYEE_ROLE,
    SALES_HEAD_ROLE,
    SALES_ROLES,
    _in_content_team,
)
from helpdesk.divisions import (
    DIVISION_ADMIN,
    DIVISION_SALES_USER,
    ERP_SALES_ROLES,
    TEAM_ROLES,
)
from helpdesk.integrations.crm.leads import leads_on

BLOCKED, NEEDS = "blocked", "needs"

SALES_FEATURES = {
    key
    for section, features in SECTIONS
    if section == "Sales"
    for key, _label in features
}
# the pages of the Leads connection: `can_use_leads` follows the role's Leads box
NEED_LEADS = SALES_FEATURES - {
    "my-targets",
    "lead-bank",
    "sales-targets",
    "sales-team",
}
# never for someone who only sells their own leads (`useNavigation.seesTeam`)
SALES_MANAGER_PAGES = {"sales-team-dashboard", "leads-overview", "leads-business"}
# what the role can't give: the page opens only to its people who also have this
EXTRA_NEEDS = {
    "templates": "Also needs the Project Manager role on the person's user.",
    "adoption": "Also needs the TBO Management role, or coordinating a project.",
    "handover": "Also needs the Project Manager role, or heading a department.",
    "messages": "Also needs a place on a team that answers Messages.",
    "company-knowledge": "Also needs a place on a team that answers Messages, or on the knowledge editors' team.",
    "hr-dashboard": "Also needs the HR Manager or HR User role on the person's user.",
    "hr-steps": "Also needs the HR Manager or HR User role on the person's user.",
    "hr-report": "Also needs the HR Manager or HR User role on the person's user.",
    "hr-recruitment-report": "Also needs the HR Manager or HR User role on the person's user.",
    "finance-report": "Also needs the Accounts Manager or Accounts User role on the person's user.",
    "project-report": "Also needs the Project Manager or an HR role on the person's user.",
    "customer-report": "Also needs the Project Manager role on the person's user.",
    "support-hours": "Also needs the Project Manager role on the person's user.",
    "todays-calls": "Shows only to departments that work in call batches.",
    "assign-leads": "Shows only to people the ERP site lets plan calls.",
    "weekly-lead-report": "Shows only in a company that keeps the lead report.",
}


def role_limits(permissions: dict, team: str = "", is_super: bool = False) -> dict:
    """{walls, features: {feature: {kind, reason}}} of a role with these checkboxes, saved
    or not. `walls` ("sales", "dm", "content") keep whole pages out by route; the page
    applies them, as the menu does (`companyFeatures.hiddenByWall`). A feature that isn't
    ticked is answered as if it were, so the reason shows before it is ticked."""
    leads_enabled = leads_on()
    features = {}
    for key in FEATURES:
        ticked = (permissions.get(key) or {}).get("open")
        role = RoleFacts(
            permissions if ticked else {**permissions, key: {"open": 1}}, team, is_super
        )
        limit = feature_limit(key, role, leads_enabled)
        if limit:
            features[key] = {"kind": limit[0], "reason": limit[1]}
    return {
        "walls": RoleFacts(permissions, team, is_super).walls(),
        "features": features,
    }


class RoleFacts:
    """What the hub's rules read about someone who has this role and nothing else."""

    def __init__(self, permissions: dict, team: str, is_super: bool):
        self.opened = {k for k, v in permissions.items() if v.get("open")}
        self.jobs = job_roles(permissions, team, is_super)
        self.rule = derived_role(permissions, is_super)
        # as `content_team.is_sales_employee`
        self.sells = SALES_EMPLOYEE_ROLE in self.jobs or self.rule in ERP_SALES_ROLES
        self.is_super = is_super

    def walls(self) -> list[str]:
        walls = {
            "sales": self.sells,
            "dm": DM_EMPLOYEE_ROLE in self.jobs,
            "content": CONTENT_TEAM_ROLE in self.jobs,
        }
        return [wall for wall, on in walls.items() if on]


def feature_limit(
    key: str, role: RoleFacts, leads_enabled: bool
) -> tuple[str, str] | None:
    if key in SALES_FEATURES:
        return sales_limit(key, role, leads_enabled)
    if key == "ceo-report":
        return BLOCKED, _("Only for System Managers and Agent Managers.")
    if key in ("tickets", "copilot-board", "customer-chats"):
        return ticket_limit(key, role)
    if key in ("content-calendar", "performance", "dm-report"):
        return content_limit(key, role)
    if key in ("overview", "team", "summaries"):
        return team_limit(key, role)
    if key in EXTRA_NEEDS:
        return NEEDS, _(EXTRA_NEEDS[key])
    return None


def ticket_limit(key: str, role: RoleFacts) -> tuple[str, str] | None:
    if ERP_EMPLOYEE_ROLE in role.jobs or (key == "tickets" and role.sells):
        return None
    if key == "tickets":
        return BLOCKED, _("Only the ERP team and the Sales team: pick one as the Team.")
    return BLOCKED, _("Only the ERP team: pick it as the Team.")


def content_limit(key: str, role: RoleFacts) -> tuple[str, str] | None:
    if not _in_content_team(role.jobs):
        if role.is_super:
            return BLOCKED, _(
                "The Company Super Admin role doesn't give content: use a role of its own."
            )
        if key == "content-calendar" or "content-calendar" in role.opened:
            return BLOCKED, _("The role's Team keeps content out.")
        return BLOCKED, _("Tick Content too: this page is only for the content team.")
    if key == "dm-report" and DM_HEAD_ROLE not in role.jobs:
        return NEEDS, _(
            "Tick Approve posts too, or only the department's heads get it."
        )
    return None


def team_limit(key: str, role: RoleFacts) -> tuple[str, str] | None:
    if role.rule in TEAM_ROLES or (key != "summaries" and DM_HEAD_ROLE in role.jobs):
        return None
    return NEEDS, _(
        "Set Projects and tasks to Whole company, or only project leads and Project"
        " Managers get it."
    )


def sales_limit(
    key: str, role: RoleFacts, leads_enabled: bool
) -> tuple[str, str] | None:
    heads = SALES_HEAD_ROLE in role.jobs
    if not leads_enabled and key not in ("my-targets", "sales-targets", "sales-team"):
        return BLOCKED, _("Leads is switched off in Settings → CRM.")
    if key in NEED_LEADS and "leads" not in role.opened:
        return BLOCKED, _("Tick Leads too: this page shows only with it.")
    if key == "sales-dashboard" and heads:
        return BLOCKED, _("Sales Heads get the Team dashboard instead.")
    if key in SALES_MANAGER_PAGES and role.rule == DIVISION_SALES_USER:
        return BLOCKED, _(
            "A role with Leads and no Work pages is for salespeople, who don't see the"
            " team's figures."
        )
    if key == "sales-targets" and not (heads or role.rule == DIVISION_ADMIN):
        return BLOCKED, _("Tick Sales team too: only Sales Heads set targets.")
    if key == "sales-team" and not heads:
        return BLOCKED, _("The Company Super Admin role doesn't make a Sales Head.")
    if key == "sales-head-report" and not (heads or role.rule == DIVISION_ADMIN):
        return NEEDS, _("Tick Sales team too, or only Sales Managers get it.")
    if key in SALES_MANAGER_PAGES and SALES_EMPLOYEE_ROLE in role.jobs:
        return NEEDS, _("Only for Sales Managers and department heads.")
    if key == "my-targets" and not (
        PRESALES_EXECUTIVE_ROLE in role.jobs or role.rule == DIVISION_SALES_USER
    ):
        return NEEDS, _("Also needs the Sales User role on the person's user.")
    if key in EXTRA_NEEDS:
        return NEEDS, _(EXTRA_NEEDS[key])
    if not role.sells and not role.jobs & SALES_ROLES:
        return NEEDS, _("In the menu only for people with a sales role.")
    return None
