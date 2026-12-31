"""Expected task time and overtime for the hub's screens (docs/task-time.md, docs/overtime.md)."""

import frappe
from frappe.utils import flt, sbool

from helpdesk import overtime, task_time
from helpdesk.api.performance import check_range, visible_employees
from helpdesk.utils import agent_only


@frappe.whitelist()
@agent_only
def get_time_questions() -> list[dict]:
    """The person's running tasks past their expected time that need a reason."""
    return task_time.questions_for(frappe.session.user)


@frappe.whitelist(methods=["POST"])
@agent_only
def answer_time_question(
    name: str,
    reason: str,
    note: str = "",
    proposed_hours: float | str = 0,
    stop: bool | str = False,
) -> dict:
    """What is taking the time; `stop` pauses the timer too."""
    return task_time.answer(
        frappe.session.user, name, reason, note, flt(proposed_hours), bool(sbool(stop))
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def agree_expected_time(name: str) -> dict:
    """The lead or manager makes the hours a person proposed the task's estimate."""
    return task_time.agree(frappe.session.user, name)


@frappe.whitelist()
@agent_only
def get_time_report(from_date: str, to_date: str) -> dict:
    """Expected against taken, reasons and overtime, for the people this person may see."""
    check_range(from_date, to_date)
    users = [p.user_id for p in visible_employees()]
    return {"people": task_time.report(from_date, to_date, users)}


@frappe.whitelist()
@agent_only
def get_overtime_sheets(team: bool | str = False) -> dict:
    """The person's own overtime sheets, or with `team` those they decide on."""
    return overtime.sheets_for(frappe.session.user, bool(sbool(team)))


@frappe.whitelist()
@agent_only
def get_overtime_form() -> dict:
    """The days and tasks a new overtime sheet can take."""
    return overtime.form_for(frappe.session.user)


@frappe.whitelist(methods=["POST"])
@agent_only
def submit_overtime(
    work_date: str, from_time: str, tasks: list | str, reason: str
) -> dict:
    """A new overtime sheet, waiting for a manager."""
    return overtime.submit(
        frappe.session.user, work_date, from_time, frappe.parse_json(tasks), reason
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def withdraw_overtime(name: str) -> dict:
    return overtime.withdraw(frappe.session.user, name)


@frappe.whitelist(methods=["POST"])
@agent_only
def decide_overtime(
    name: str,
    approve: bool | str,
    hours: dict | str | None = None,
    note: str = "",
) -> dict:
    """Approve it, part of it (`hours`: {row: hours}), or decline it."""
    return overtime.decide(
        frappe.session.user,
        name,
        bool(sbool(approve)),
        frappe.parse_json(hours) if hours else None,
        note,
    )
