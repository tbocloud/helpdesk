"""HR's work from the hub's HR pages (docs/hr-dashboard.md, "Doing HR's work"): each record
type's own list with its filters, a form for a new record built from the ERP doctype's own
fields (or mapped from another record), its Link searches, creating the record and
approving, rejecting or submitting one. Each goes to TBO Smart's hub_hr API on the ERP site
as the signed-in person, so the ERP site's roles, permissions, workflows and validations
decide; the hub keeps nothing but forgets the person's cached HR parts after a change."""

import frappe

from helpdesk.api.hr_dashboard import HR_API, forget_parts, not_deployed_message
from helpdesk.api.hr_report import require_access
from helpdesk.divisions import crm_client
from helpdesk.integrations.crm.leads import LeadsNotDeployedError, call


def hr_call(method: str, post: bool = False, **params):
    require_access()
    try:
        return call(method, post=post, api=HR_API, **params)
    except LeadsNotDeployedError:
        # call's message speaks of Leads; this is an HR page
        frappe.clear_last_message()
        frappe.throw(not_deployed_message(), exc=LeadsNotDeployedError)


@frappe.whitelist()
def get_hr_list(
    doctype: str, filters: dict | str | None = None, search: str | None = None
) -> dict:
    """A record type's own list (TBO Smart's get_hr_list): {doctype, columns, rows, actions,
    submittable, can_create, erp_url}, narrowed by `filters` ({column: value}) and `search`;
    erp_url opens each record on the ERP site."""
    answer = hr_call(
        "get_hr_list",
        doctype=doctype,
        filters=as_json(filters),
        search=search or "",
    )
    answer["erp_url"] = crm_client().base
    return answer


@frappe.whitelist()
def get_hr_form(
    doctype: str, from_doctype: str | None = None, from_name: str | None = None
) -> dict:
    """{doctype, submittable, fields} for a new `doctype` (TBO Smart's get_hr_form), filled
    from `from_doctype` `from_name` when it is made from that record (an Employee from its
    onboarding)."""
    return hr_call(
        "get_hr_form",
        doctype=doctype,
        from_doctype=from_doctype or "",
        from_name=from_name or "",
    )


@frappe.whitelist()
def search_hr_link(
    doctype: str, txt: str = "", filters: dict | str | None = None
) -> list[dict]:
    """[{value, label}] for a Link field of a form or a list's filter; `filters` narrow them
    to those that fit the form (an applicant's own job offers)."""
    return hr_call(
        "search_hr_link", doctype=doctype, txt=txt or "", filters=as_json(filters)
    )


@frappe.whitelist(methods=["POST"])
def create_hr_record(
    doctype: str,
    values: dict | str,
    submit: int = 0,
    from_doctype: str | None = None,
    from_name: str | None = None,
) -> dict:
    """Create the record on the ERP site (and submit it when asked), made from `from_doctype`
    `from_name` when given: {doctype, name, docstatus}."""
    answer = hr_call(
        "create_hr_record",
        post=True,
        doctype=doctype,
        values=frappe.parse_json(values) if isinstance(values, str) else values,
        submit=frappe.utils.cint(submit),
        from_doctype=from_doctype or None,
        from_name=from_name or None,
    )
    forget_parts()
    return answer


@frappe.whitelist(methods=["POST"])
def act_on_hr_record(
    doctype: str, name: str, action: str, reason: str | None = None
) -> dict:
    """approve, reject (with a reason) or submit a record, or `complete` a submitted
    onboarding: {doctype, name, docstatus}."""
    answer = hr_call(
        "act_on_hr_record",
        post=True,
        doctype=doctype,
        name=name,
        action=action,
        reason=reason,
    )
    forget_parts()
    return answer


def as_json(value: dict | str | None) -> str:
    """A GET parameter for TBO Smart: JSON text, "{}" for none."""
    if isinstance(value, str):
        return value or "{}"
    return frappe.as_json(value or {})
