"""What a tick on a company role can't give by itself (docs/companies.md, "What a tick can't
give").

A ticked page opens: every page's own rule lets the tick through (`company_roles.ticked`).
What is left isn't the hub's to give, or belongs to another box, and Settings → Roles &
permissions says so next to the page:

- `off`: the page is switched off for everyone (in Settings, or for this company);
- `needs`: it opens, but shows everything only with another tick, or a role on the ERP site.

This explains and enforces nothing. Change a page's rule there and its line here together.
"""

import frappe
from frappe import _

from helpdesk import chat_messages
from helpdesk.api import customer_chats
from helpdesk.company_roles import (
    FEATURES,
    LEADS_PAGES,
    derived_role,
    erp_sales_role,
    job_roles,
)
from helpdesk.content_team import PRESALES_EXECUTIVE_ROLE
from helpdesk.divisions import DIVISION, DIVISION_SALES_USER
from helpdesk.integrations.crm.leads import leads_on

OFF, NEEDS = "off", "needs"

# pages that list projects or their tasks, which follow the Projects box (`project_query`)
NEED_PROJECTS = {"my-work", "in-progress", "project-status"}
ERP_NEEDS = {
    "hr-dashboard": "The ERP site shows only what the person's HR role there allows.",
    "hr-steps": "The ERP site shows only what the person's HR role there allows.",
    "hr-report": "The ERP site shows only what the person's HR role there allows.",
    "hr-recruitment-report": "The ERP site shows only what the person's HR role there allows.",
    "finance-report": "The ERP site shows only what the person's Accounts role there allows.",
    "todays-calls": "Shows only to departments that work in call batches.",
    "assign-leads": "Shows only to people the ERP site lets plan calls.",
    "leads-business": "Shows only to people with the TBO Management role on the ERP site.",
}


# each part of the CEO report keeps its own report's access (`ceo_report.read_part`)
CEO_PARTS = {"finance-report", "hr-report", "project-report", "sales-head-report"}


def role_limits(
    permissions: dict,
    team: str = "",
    is_super: bool = False,
    division: str | None = None,
) -> dict[str, dict]:
    """{feature: {kind, reason}} of a role of `division` with these checkboxes, saved or not.
    A feature that isn't ticked is answered as if it were, so the reason shows before it
    is ticked."""
    switched_off = off_pages(division)
    limits = {}
    for key in FEATURES:
        ticks = permissions
        if not (permissions.get(key) or {}).get("open"):
            ticks = {**permissions, key: {"open": 1}}
        if key in switched_off:
            limits[key] = {"kind": OFF, "reason": switched_off[key]}
        elif reason := needs(key, ticks, team, is_super):
            limits[key] = {"kind": NEEDS, "reason": reason}
    return limits


def off_pages(division: str | None) -> dict[str, str]:
    """The pages switched off for everyone, with where to switch them on."""
    off = {}
    if not leads_on():
        reason = _("Leads is switched off in Settings → CRM.")
        off.update({key: reason for key in LEADS_PAGES | {"lead-bank"}})
    elif not (
        division and frappe.db.get_value(DIVISION, division, "weekly_lead_report")
    ):
        off["weekly-lead-report"] = _("This company doesn't keep the lead report.")
    if not chat_messages.enabled():
        off["messages"] = _("Messages is switched off in Settings → TBO Chat.")
    if not customer_chats.enabled():
        off["customer-chats"] = _(
            "Customer chats is switched off in Settings → TBO Chat."
        )
    return off


def needs(key: str, permissions: dict, team: str, is_super: bool) -> str | None:
    opened = {k for k, v in permissions.items() if v.get("open")}
    if key in NEED_PROJECTS and "projects" not in opened:
        return _("Tick Projects and tasks too, or it lists no project's work.")
    if key == "ceo-report" and not CEO_PARTS <= opened:
        return _("Each part shows only with its own report ticked too.")
    if key in ERP_NEEDS:
        return _(ERP_NEEDS[key])
    if key in LEADS_PAGES and not erp_sales_role(permissions):
        return _("Tick Leads too, or the ERP site gives them no leads to show.")
    if key == "my-targets" and not (
        PRESALES_EXECUTIVE_ROLE in job_roles(permissions, team, is_super)
        or derived_role(permissions, is_super) == DIVISION_SALES_USER
    ):
        return _("Only people with the Sales User role can be given targets.")
    if key == "content-calendar" and is_super:
        return _("Opens to read: changing posts needs a role of its own.")
    return None
