"""Health checks in the helpdesk (docs/business-health-check.md): the Business Health
Checks from the TBO website, for the people who follow them up.

Managers (Agent Manager, System Manager) see every check, make its lead and link an
existing lead by its ID. Everyone else sees only the checks whose lead they own: the
DocType's permission rule (permission_query / has_permission) holds that everywhere,
these lists included."""

import frappe
from frappe import _
from frappe.utils import cint

from helpdesk.helpdesk.doctype.business_health_check.business_health_check import (
    LEAD_MIRROR,
    can_see_all,
    mirror_on,
)
from helpdesk.integrations.crm.leads import can_use_leads
from helpdesk.utils import agent_only

DOCTYPE = "Business Health Check"
LIST_FIELDS = [
    "name",
    "business_name",
    "contact_name",
    "phone",
    "email",
    "report_link",
    "stage2_report_link",
    "erp_report_link",
    "lead",
    "lead_name",
    "lead_owner",
    "creation",
    "modified",
]
DETAIL_FIELDS = [
    *LIST_FIELDS,
    "stage2_summary",
    "erp_summary",
    "problem_summary",
    "client_note",
    "voice_note",
]
SEARCH_FIELDS = ("business_name", "contact_name", "phone", "email", "lead", "lead_name")
# which checks the list shows: every one, the ones still without a lead, or with one
LEAD_FILTERS = {"without": ["is", "not set"], "with": ["is", "set"]}
MAX_PAGE = 100


@frappe.whitelist()
@agent_only
def get_health_checks(
    search: str | None = None,
    lead: str = "all",
    start: int | str = 0,
    page_length: int | str = 50,
) -> dict:
    """The checks the person may see, newest first: {rows, total, can_see_all,
    can_make_leads}. `search` matches the business, contact, phone, email or lead;
    `lead` is "all", "with" (a lead is made) or "without"."""
    filters = {"lead": LEAD_FILTERS[lead]} if lead in LEAD_FILTERS else {}
    or_filters = None
    if search and search.strip():
        like = f"%{search.strip()}%"
        or_filters = [[field, "like", like] for field in SEARCH_FIELDS]
    rows = frappe.get_list(
        DOCTYPE,
        fields=LIST_FIELDS,
        filters=filters,
        or_filters=or_filters,
        order_by="modified desc",
        start=cint(start),
        page_length=min(max(cint(page_length), 1), MAX_PAGE),
    )
    total = frappe.get_list(
        DOCTYPE,
        fields=["count(name) as total"],
        filters=filters,
        or_filters=or_filters,
    )[0].total
    add_owner_names(rows)
    manager = can_see_all()
    return {
        "rows": rows,
        "total": total,
        "can_see_all": manager,
        "can_make_leads": manager and can_use_leads(),
    }


@frappe.whitelist()
@agent_only
def get_health_check(name: str) -> dict:
    """One check the person may see: {check, can_make_leads, can_link_lead}. For a
    manager, the lead's name and owner are read again from the ERP site first, so a
    lead given to someone else there moves the check to them here."""
    doc = frappe.get_doc(DOCTYPE, name)
    # asked without throwing, so only the plain reason below reaches the person
    if not frappe.has_permission(DOCTYPE, "read", doc):
        frappe.throw(
            _(
                "This health check isn't yours to see: its lead belongs to someone else."
            ),
            frappe.PermissionError,
        )
    manager = can_see_all()
    leads_on = can_use_leads()
    if manager and leads_on:
        doc.refresh_lead()
    check = {field: doc.get(field) for field in DETAIL_FIELDS}
    add_owner_names([check])
    return {
        "check": check,
        "can_make_leads": manager and leads_on and not doc.lead,
        "can_link_lead": manager and doc.has_permission("write"),
    }


@frappe.whitelist()
@agent_only
def get_lead_form(name: str) -> dict:
    """The New Lead form for a check: its details and the ERP site's pick lists."""
    return frappe.get_doc(DOCTYPE, name).get_lead_form()


@frappe.whitelist(methods=["POST"])
@agent_only
def create_lead(
    name: str, data: dict | str, allow_duplicate: int | str | None = 0
) -> dict:
    """The lead for a check, from the New Lead form (the DocType's create_lead)."""
    return frappe.get_doc(DOCTYPE, name).create_lead(data, allow_duplicate)


@frappe.whitelist(methods=["POST"])
@agent_only
def set_lead(name: str, lead: str | None = None) -> dict:
    """Link a lead that already exists by its ID (or clear it): its name and owner are
    read from the ERP site on save. Needs write permission on the check."""
    doc = frappe.get_doc(DOCTYPE, name)
    doc.lead = (lead or "").strip() or None
    doc.save()
    return {field: doc.get(field) for field in ("lead", "lead_name", "lead_owner")}


@frappe.whitelist()
@agent_only
def find_leads(search: str | None = None) -> dict:
    """Leads to link to a check, from the hub's copy of the ERP's leads: up to 10 whose
    name, company, phone, email or ID matches `search`. Managers only. {leads, mirror}:
    `mirror` is False when this site has no copy, so the page asks for the ID instead.
    """
    if not can_see_all():
        frappe.throw(
            _("Only managers link leads to health checks."), frappe.PermissionError
        )
    if not mirror_on():
        return {"leads": [], "mirror": False}
    text = (search or "").strip()
    if len(text) < 2:
        return {"leads": [], "mirror": True}
    like = f"%{text}%"
    leads = frappe.get_all(
        LEAD_MIRROR,
        or_filters=[
            [field, "like", like]
            for field in ("name", "lead_name", "company_name", "mobile_no", "email_id")
        ],
        fields=["name", "lead_name", "company_name", "lead_owner", "tbo_stage"],
        order_by="erp_modified desc",
        limit_page_length=10,
    )
    add_owner_names(leads)
    return {"leads": leads, "mirror": True}


def add_owner_names(rows: list) -> None:
    """Each row's lead owner by name, where they have a user here (else their email)."""
    owners = {row.get("lead_owner") for row in rows if row.get("lead_owner")}
    names = (
        dict(
            frappe.get_all(
                "User",
                filters={"name": ["in", list(owners)]},
                fields=["name", "full_name"],
                as_list=True,
            )
        )
        if owners
        else {}
    )
    for row in rows:
        owner = row.get("lead_owner")
        row["lead_owner_name"] = (names.get(owner) or owner) if owner else None
