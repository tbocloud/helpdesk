"""An employee whose status on the ERP site is Left loses the hub
(docs/tbo-crm-integration.md, "Employees who left").

Their User is disabled (which ends their sessions and revokes their tokens) and their
agent deactivated, which takes them out of every people picker and rotation. Their past
work, team and company rows stay, so reports still count it and an admin can undo it.
"""

import frappe
from frappe import _

from helpdesk import offboarding
from helpdesk.automation import automation_user
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.integrations.crm.holidays import hub_users, match_user

LEFT = "Left"
REASON = "Left on the ERP site"
ERROR_TITLE = "Removing employees who left failed"
JOB = "helpdesk.integrations.crm.leavers.run"
EMAIL_FIELDS = ("user_id", "company_email", "prefered_email")


def run():
    """Every 15 minutes, and as soon as HR sets Left in the hub."""
    if not is_on():
        return
    try:
        employees = CRMClient.from_settings().employee_statuses()
    except CRMError as e:
        frappe.log_error(title=ERROR_TITLE, message=str(e))
        return
    removed = [person for person in leavers(employees) if remove(person)]
    offboarding.notify_managers(
        removed,
        _("Disabled after leaving the company: {0}. Hand over their open work."),
        link="/handover",
    )


def run_soon():
    if is_on():
        frappe.enqueue(
            JOB, job_id="crm-leavers", deduplicate=True, enqueue_after_commit=True
        )


def is_on() -> bool:
    settings = frappe.get_cached_doc("HD CRM Settings")
    return bool(settings.enabled and settings.get("disable_left_employees"))


def leavers(employees: list[dict]) -> list[dict]:
    """The enabled hub users whose employee record says Left. Someone who also has a
    record that isn't Left (rehired, or moved to another company) stays. System Managers
    are included, since HR recorded that they left."""
    # disabled users too, so a record never falls through to a second address of theirs
    users = hub_users()
    left, staying = set(), set()
    for employee in employees:
        if employee.get("status") == LEFT:
            left.add(match_user(employee, users))
        else:
            emails = (employee.get(field) for field in EMAIL_FIELDS)
            staying |= {users.get((email or "").strip().lower()) for email in emails}
    gone = left - staying - offboarding.ALWAYS_PROTECTED - {automation_user(), None}
    if not gone:
        return []
    return [
        {"user": u.name, "full_name": u.full_name or u.name, "reason": REASON}
        for u in frappe.qb.get_query(
            "User",
            fields=["name", "full_name"],
            filters={"name": ("in", sorted(gone)), "enabled": 1},
            order_by="name asc",
        ).run(as_dict=True)
    ]


def remove(person: dict) -> bool:
    """Both or neither; one person's failure is logged and the others go on."""
    frappe.db.savepoint("crm_leaver")
    try:
        offboarding.disable(person)
        if frappe.db.get_value("HD Agent", person["user"], "is_active"):
            agent = frappe.get_doc("HD Agent", person["user"])
            agent.is_active = 0
            agent.save(ignore_permissions=True)
        return True
    except Exception:  # noqa: BLE001 - logged, and tried again on the next run
        frappe.db.rollback(save_point="crm_leaver")
        frappe.log_error(title=ERROR_TITLE)
        return False
