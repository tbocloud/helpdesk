"""HR's work from the hub's HR pages (docs/hr-dashboard.md, "Doing HR's work"): each record
type's own list with its filters, any record's own page laid out as the ERP desk's form
(every field the person may read) to create, change, submit, cancel, amend or delete it and
run its workflow, its Link searches, fetched values and files, and approving or rejecting
from a list. Each goes to TBO Smart's hub_hr API on the ERP site as the signed-in person, so
the ERP site's roles, permissions, workflows and validations decide; the hub keeps nothing
but forgets the person's cached HR parts after a change."""

import frappe
from frappe import _
from frappe.utils import cstr, today

from helpdesk import recruitment_emails
from helpdesk.api.hr_dashboard import forget_parts, not_deployed_message
from helpdesk.api.hr_report import require_access
from helpdesk.api.leads import send_file
from helpdesk.company_roles import require_action
from helpdesk.divisions import crm_client
from helpdesk.integrations.crm import leavers
from helpdesk.integrations.crm.leads import (
    HR_API,
    LeadsForbiddenError,
    LeadsNotDeployedError,
    call,
    call_if_deployed,
    download,
)

M365_API = "tbo_smart.api.microsoft365"
# what the hub keeps itself about a hiring record, named like it: {ERP doctype: hub doctype}
HUB_RECORDS = {"Job Offer": "HD Job Offer Letter", "Interview": "HD Interview Email"}


def hr_call(method: str, post: bool = False, **params):
    require_access("hr-steps")
    try:
        return call(method, post=post, api=HR_API, **params)
    except LeadsNotDeployedError:
        not_deployed()


def not_deployed():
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
def search_hr_link(
    doctype: str, txt: str = "", filters: dict | str | None = None
) -> list[dict]:
    """[{value, label}] for a Link field of a form or a list's filter; `filters` narrow them
    to those that fit the form (an applicant's own job offers)."""
    return hr_call(
        "search_hr_link", doctype=doctype, txt=txt or "", filters=as_json(filters)
    )


@frappe.whitelist(methods=["POST"])
def act_on_hr_record(
    doctype: str, name: str, action: str, reason: str | None = None
) -> dict:
    """approve, reject (with a reason) or submit a record, or `complete` a submitted
    onboarding: {doctype, name, docstatus}."""
    require_action("hr-steps", "edit")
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


@frappe.whitelist()
def get_hr_doc(
    doctype: str,
    name: str | None = None,
    from_doctype: str | None = None,
    from_name: str | None = None,
) -> dict:
    """A record for its page, or a new one without `name` (made from `from_doctype`
    `from_name` when given: an Employee from its onboarding, a Job Offer from its applicant):
    {doctype, doc, tabs, children, submittable, named_by_hand, title_field, permissions,
    workflow, erp_url}, the desk form's layout with every field the person may read (TBO Smart's get_hr_doc)."""
    if offers_applicant(doctype, from_doctype) and not name:
        return new_job_offer(from_name)
    return read_hr_doc(doctype, name, from_doctype, from_name)


def read_hr_doc(
    doctype: str,
    name: str | None = None,
    from_doctype: str | None = None,
    from_name: str | None = None,
) -> dict:
    answer = hr_call(
        "get_hr_doc",
        doctype=doctype,
        name=name or "",
        from_doctype=from_doctype or "",
        from_name=from_name or "",
    )
    return with_erp_url(answer)


# what the offer letters say, where HRMS starts an offer at its own 30
NOTICE_DAYS = 90


def offers_applicant(doctype: str, from_doctype: str | None) -> bool:
    """A Job Offer made from a Job Applicant: filled here, as TBO Smart maps no such record."""
    return (from_doctype, doctype) == ("Job Applicant", "Job Offer")


def new_job_offer(job_applicant: str) -> dict:
    """get_hr_doc's answer for a new Job Offer, filled from the applicant and the opening
    they applied to; only fields this HRMS's Job Offer has."""
    answer = read_hr_doc("Job Offer")
    applicant = read_hr_doc("Job Applicant", job_applicant)["doc"]
    opening = applicant.get("job_title")
    opening = read_hr_doc("Job Opening", opening)["doc"] if opening else {}
    offer = answer["doc"]
    values = {
        "job_applicant": job_applicant,
        "applicant_name": applicant.get("applicant_name"),
        "applicant_email": applicant.get("email_id"),
        "designation": applicant.get("designation") or opening.get("designation"),
        "company": opening.get("company"),
        "department": opening.get("department"),
        "employment_type": opening.get("employment_type"),
        "branch": opening.get("location"),
        "offer_date": today(),
        "notice_number_of_days": NOTICE_DAYS,
    }
    offer.update({f: v for f, v in values.items() if v and f in offer})
    return answer


def check_offer_open(offer: dict):
    """A job offer marked ready to send stays as it is until it is reopened. A mark left by a
    deleted offer that had this number doesn't count (hr_hiring.kept_letter)."""
    kept = offer.get("name") and frappe.db.get_value(
        "HD Job Offer Letter", offer["name"], ["ready", "offer_created"], as_dict=True
    )
    created = cstr(offer.get("creation"))
    if kept and kept.ready and created in ("", kept.offer_created):
        frappe.throw(
            _(
                "This job offer is marked ready to send. Reopen it on its letter page to change it."
            )
        )


def check_interviewers(interview: dict):
    """A new interview names who holds it, which HRMS itself doesn't ask."""
    if not any(i.get("interviewer") for i in interview.get("interview_details") or []):
        frappe.throw(_("Add at least one interviewer."))


@frappe.whitelist(methods=["POST"])
def save_hr_doc(
    doc: dict | str,
    action: str = "Save",
    from_doctype: str | None = None,
    from_name: str | None = None,
) -> dict:
    """Save the record from its page: `action` Save, Submit or Update (a submitted record's
    fields allowed on submit); get_hr_doc's answer for it after."""
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    require_action("hr-steps", "edit" if doc.get("name") else "create")
    if doc.get("doctype") == "Job Offer" and action == "Save":
        check_offer_open(doc)
    if doc.get("doctype") == "Interview" and not doc.get("name"):
        check_interviewers(doc)
    if offers_applicant(doc.get("doctype"), from_doctype):
        # already filled as the page opened
        from_doctype = from_name = None
    answer = hr_call(
        "save_hr_doc",
        post=True,
        doc=doc,
        action=action,
        from_doctype=from_doctype or None,
        from_name=from_name or None,
    )
    forget_parts()
    if doc.get("doctype") == "Employee" and doc.get("status") == leavers.LEFT:
        leavers.run_soon()
    if doc.get("doctype") == "Interview":
        recruitment_emails.run_soon()
    return with_erp_url(answer)


@frappe.whitelist(methods=["POST"])
def act_on_hr_doc(
    doctype: str,
    name: str,
    action: str,
    workflow_action: str | None = None,
    plan_key: str | None = None,
) -> dict:
    """cancel, delete or amend a record, or apply one of its `workflow_action`s:
    get_hr_doc's answer after (amend: the new amendment, not saved yet). `plan_key` is
    get_hr_delete_plan's: all it listed is deleted."""
    require_action("hr-steps", "delete" if action == "delete" else "edit")
    answer = hr_call(
        "act_on_hr_doc",
        post=True,
        doctype=doctype,
        name=name,
        action=action,
        workflow_action=workflow_action or None,
        plan_key=plan_key or None,
    )
    if action == "delete":
        forget_hub_records(answer.get("records") or {doctype: [name]})
    forget_parts()
    if doctype == "Interview":
        recruitment_emails.run_soon()
    return with_erp_url(answer)


@frappe.whitelist()
def get_hr_delete_plan(doctype: str, name: str) -> dict | None:
    """What deleting a Job Applicant or Job Opening takes with it, by TBO Smart: {title,
    groups: [{doctype, rows: [{name, label}]}], blocked, key}; None while the ERP site's TBO
    Smart is older, and only the record itself can be deleted."""
    require_access("hr-steps")
    require_action("hr-steps", "delete")
    return call_if_deployed(
        "get_hr_delete_plan", api=HR_API, doctype=doctype, name=name
    )


def forget_hub_records(deleted: dict[str, list[str]]):
    """Delete the hub's own offer letters and interview emails of records just deleted."""
    for doctype, hub_doctype in HUB_RECORDS.items():
        for name in deleted.get(doctype) or []:
            frappe.delete_doc(hub_doctype, name, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def run_hr_doc_method(doctype: str, name: str, doc_method: str) -> dict:
    """Press one of the desk form's buttons the record offers (its `methods`: a payroll
    entry's Get Employees, Create and Submit Salary Slips, and the like): get_hr_doc's
    answer after, with `message` what HRMS said."""
    require_action("hr-steps", "edit")
    answer = hr_call(
        "run_hr_doc_method",
        post=True,
        doctype=doctype,
        name=name,
        doc_method=doc_method,
    )
    forget_parts()
    return with_erp_url(answer)


@frappe.whitelist()
def get_hr_link_values(doctype: str, name: str, fields: list | str) -> dict:
    """{field: value} of a linked record, for the fields a record fetches from it."""
    return hr_call(
        "get_hr_link_values",
        doctype=doctype,
        name=name,
        fields=fields if isinstance(fields, str) else frappe.as_json(fields),
    )


@frappe.whitelist(methods=["POST"])
def attach_hr_file(
    doctype: str,
    filename: str,
    content_base64: str,
    name: str | None = None,
    fieldname: str | None = None,
) -> dict:
    """Upload a private file for a record's Attach field to the ERP site: {file_url,
    file_name}."""
    return hr_call(
        "attach_hr_file",
        post=True,
        doctype=doctype,
        filename=filename,
        content_base64=content_base64,
        name=name or None,
        fieldname=fieldname or None,
    )


@frappe.whitelist()
def hr_file(file_url: str, filename: str | None = None) -> None:
    """A record's file, streamed from the ERP site, which serves it only to people who may
    read it there. `filename` is only the name the browser saves it as."""
    require_access("hr-steps")
    try:
        content, content_type = download("get_hr_file", api=HR_API, file_url=file_url)
    except LeadsNotDeployedError:
        not_deployed()
    send_file(content, content_type, filename, file_url.rsplit("/", 1)[-1])


# --- an employee's Microsoft 365 account (docs/microsoft-365.md in TBO Smart) ---------


@frappe.whitelist()
def get_m365_account(employee: str) -> dict | None:
    """The employee's Microsoft 365 account for their page: {user_id, status, email,
    suggestion, domain, license, can_create, can_refresh}, or None when the ERP site has the
    feature off, lacks it (an older TBO Smart) or lets the person do nothing with it, so the
    page shows nothing."""
    require_access()
    try:
        return call(
            "get_m365_account",
            api=M365_API,
            permission_message=m365_refused(),
            employee=employee,
        )
    except (LeadsNotDeployedError, LeadsForbiddenError):
        # frappe.throw queued the message for a toast; nothing is wrong for the person
        frappe.clear_last_message()
        return None


@frappe.whitelist(methods=["POST"])
def create_m365_account(employee: str, username: str) -> dict:
    """Create the account with Business Basic on the ERP site, which allows HR Manager only:
    {upn, user_id, status, licensed, license_error, temporary_password, grace_seat}. The
    temporary password passes through to the page once; the hub keeps nothing."""
    require_action("hr-steps", "edit")
    return m365_call("create_m365_account", employee=employee, username=username)


@frappe.whitelist(methods=["POST"])
def refresh_m365_status(employee: str) -> str:
    """Active once IT has assigned the license by hand, else License pending."""
    require_action("hr-steps", "edit")
    return m365_call("refresh_m365_status", employee=employee)


def m365_call(method: str, **params):
    require_access()
    try:
        return call(
            method,
            post=True,
            api=M365_API,
            permission_message=m365_refused(),
            **params,
        )
    except LeadsNotDeployedError:
        not_deployed()


def m365_refused() -> str:
    return _(
        "The ERP site didn't allow this: Microsoft 365 accounts need HR Manager there."
    )


def with_erp_url(answer: dict) -> dict:
    """The answer with the ERP site's address, to open the record there."""
    if isinstance(answer, dict):
        answer["erp_url"] = crm_client().base
    return answer


def as_json(value: dict | str | None) -> str:
    """A GET parameter for TBO Smart: JSON text, "{}" for none."""
    if isinstance(value, str):
        return value or "{}"
    return frappe.as_json(value or {})
