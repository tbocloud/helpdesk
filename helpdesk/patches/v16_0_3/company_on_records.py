"""Records get a company (docs/companies.md, "A record's company").

Projects are left as they are: a project's people need not be in its lead's company, and
moving it would hide it from them. A task takes its project's; one outside a
company's project takes the company of whoever it is open for, else of whoever made it.
A ticket takes the company of whoever it is open for, else of the agent who made it. A
timesheet takes its time logs' project company, else its employee's, else its maker's.
A meeting takes its ticket's or task's, else its organiser's. Only empty companies are
filled, except a task in a company's project, which always follows the project. Records
whose people are in no company stay without one: everyone sees those.
"""

import frappe

from helpdesk.divisions import divisions_on, memberships

FIRST_COMPANY: dict[str, str | None] = {}


def execute():
    for doctype in ("Task", "Timesheet", "HD Meeting", "HD Ticket"):
        frappe.reload_doctype(doctype)
    if not divisions_on():
        return
    FIRST_COMPANY.clear()
    fill_tasks()
    fill_tickets()
    fill_timesheets()
    fill_meetings()


def first_company(*people: str | None) -> str | None:
    """The company of the first of `people` who is in one."""
    for person in people:
        if not person:
            continue
        if person not in FIRST_COMPANY:
            FIRST_COMPANY[person] = next(iter(memberships(person)), None)
        if FIRST_COMPANY[person]:
            return FIRST_COMPANY[person]
    return None


def open_assignee(doctype: str, name: str) -> str | None:
    return frappe.db.get_value(
        "ToDo",
        {"reference_type": doctype, "reference_name": name, "status": "Open"},
        "allocated_to",
        order_by="creation asc",
    )


def set_company(doctype: str, name: str, company: str | None):
    if company:
        frappe.db.set_value(doctype, name, "division", company, update_modified=False)


def without_company(doctype: str, fields: list[str]) -> list[dict]:
    return frappe.get_all(
        doctype,
        filters={"division": ("is", "not set")},
        fields=["name", *fields],
    )


def fill_tasks():
    frappe.db.sql(
        """update `tabTask` t join `tabProject` p on t.`project` = p.`name`
        set t.`division` = p.`division` where ifnull(p.`division`, '') != ''"""
    )
    for row in without_company("Task", ["owner"]):
        set_company(
            "Task", row.name, first_company(open_assignee("Task", row.name), row.owner)
        )


def fill_tickets():
    for row in without_company("HD Ticket", ["owner"]):
        set_company(
            "HD Ticket",
            row.name,
            first_company(open_assignee("HD Ticket", row.name), row.owner),
        )


def fill_timesheets():
    for row in without_company("Timesheet", ["employee", "owner"]):
        projects = frappe.get_all(
            "Timesheet Detail",
            {"parent": row.name, "parenttype": "Timesheet", "project": ("is", "set")},
            pluck="project",
        )
        company = next(
            (
                c
                for c in (
                    frappe.db.get_value("Project", p, "division") for p in projects
                )
                if c
            ),
            None,
        )
        user = row.employee and frappe.db.get_value("Employee", row.employee, "user_id")
        set_company("Timesheet", row.name, company or first_company(user, row.owner))


def fill_meetings():
    for row in without_company(
        "HD Meeting", ["reference_doctype", "reference_name", "scheduled_by", "owner"]
    ):
        about = (
            row.reference_doctype
            and row.reference_name
            and frappe.db.get_value(
                row.reference_doctype, row.reference_name, "division"
            )
        )
        set_company(
            "HD Meeting",
            row.name,
            about or first_company(row.scheduled_by, row.owner),
        )
