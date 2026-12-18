"""HR's work from the hub's HR pages (docs/hr-dashboard.md, "Doing HR's work"): each record
type's own list, a form for a new record built from the ERP doctype's own fields, its Link
searches, creating the record and approving, rejecting or submitting one. Each goes to TBO Smart's hub_hr API on the ERP
site as the signed-in person, so the ERP site's roles, workflows and validations decide;
the hub keeps nothing but forgets the person's cached HR parts after a change."""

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
def get_hr_list(doctype: str) -> dict:
    """A record type's own list (TBO Smart's get_hr_list): {doctype, columns, rows, actions,
    can_create, erp_url}; erp_url opens each record on the ERP site."""
    answer = hr_call("get_hr_list", doctype=doctype)
    answer["erp_url"] = crm_client().base
    return answer


@frappe.whitelist()
def get_hr_form(doctype: str) -> dict:
    """{doctype, submittable, fields} for a new `doctype` (TBO Smart's get_hr_form)."""
    return hr_call("get_hr_form", doctype=doctype)


@frappe.whitelist()
def search_hr_link(doctype: str, txt: str = "") -> list[dict]:
    """[{value, label}] for a Link field of a form."""
    return hr_call("search_hr_link", doctype=doctype, txt=txt or "")


@frappe.whitelist(methods=["POST"])
def create_hr_record(doctype: str, values: dict | str, submit: int = 0) -> dict:
    """Create the record on the ERP site (and submit it when asked): {doctype, name, docstatus}."""
    answer = hr_call(
        "create_hr_record",
        post=True,
        doctype=doctype,
        values=frappe.parse_json(values) if isinstance(values, str) else values,
        submit=frappe.utils.cint(submit),
    )
    forget_parts()
    return answer


@frappe.whitelist(methods=["POST"])
def act_on_hr_record(
    doctype: str, name: str, action: str, reason: str | None = None
) -> dict:
    """approve, reject (with a reason) or submit a record: {doctype, name, docstatus}."""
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
