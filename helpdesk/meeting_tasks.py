"""Action items in the minutes of meeting become tasks (docs/meetings.md, "Action items
become tasks").

When the organizer saves the minutes, each action item whose Responsible names TBO
staff ("Name, Designation", as the minutes print it) is given to that person as a task
in TBO Support, in the item's project, due on the action's deadline and with its
estimate. They are told at once: an email with their actions from the meeting, and a
note in TBO Support and on their phones. Saving the minutes again keeps each item's
task; a changed deadline, project or estimate changes the task. Client-side people,
and names that match nobody (or more than one person), get no task.
"""

import contextlib

import frappe
from frappe import _
from frappe.utils import (
    escape_html,
    flt,
    format_date,
    get_fullname,
    getdate,
    nowdate,
    strip_html,
)

from helpdesk.chat_notifications import helpdesk_url
from helpdesk.content_team import sales_wall
from helpdesk.tasky.new_assignments import told_by_caller
from helpdesk.tasky.permissions import is_hidden_project
from helpdesk.work_reminders import helpdesk_path, notify_users

DONE = ("Completed", "Cancelled")
SUBJECT_LENGTH = 140


def name_part(responsible: str) -> str:
    """ "Arun P S, Sales Head" -> "arun p s": the name the minutes print first."""
    return (responsible or "").split(",", 1)[0].strip().casefold()


def staff_by_name(meeting) -> dict[str, str]:
    """{name (casefolded): user} for whoever can be given an action: the meeting's own
    staff first, then every active employee (HD Agent). A name two people share maps to
    None, so neither is picked by guess."""
    found: dict[str, str | None] = {}

    def add(name: str | None, user: str):
        key = (name or "").strip().casefold()
        if not key:
            return
        if key in found and found[key] != user:
            found[key] = None
        else:
            found[key] = user

    in_meeting = meeting.staff_users()
    for user in in_meeting:
        add(get_fullname(user), user)
    # the meeting's people win over namesakes elsewhere in the company
    taken = dict(found)
    rows = frappe.get_all(
        "HD Agent",
        filters={"is_active": 1},
        fields=["user", "agent_name"],
    )
    enabled = set(
        frappe.get_all(
            "User",
            filters={"name": ("in", [r.user for r in rows] or [""]), "enabled": 1},
            pluck="name",
        )
    )
    for row in rows:
        if (
            row.user in enabled
            and (row.agent_name or "").strip().casefold() not in taken
        ):
            add(row.agent_name, row.user)
    return {key: user for key, user in found.items() if user}


def link_tasks(meeting, minutes, earlier: list[dict]):
    """Before the minutes are saved: each action item gets the person it names and
    keeps the task an earlier save made for the same action and person (`earlier`:
    the action items as they were)."""
    people = staff_by_name(meeting)
    kept = {
        (row["action"].strip().casefold(), row["responsible_user"]): row["task"]
        for row in earlier
        if row.get("task") and row.get("responsible_user") and row.get("action")
    }
    for item in minutes.action_items:
        item.responsible_user = people.get(name_part(item.responsible))
        item.task = (
            kept.get(((item.action or "").strip().casefold(), item.responsible_user))
            if item.responsible_user
            else None
        )
        if item.task and not frappe.db.exists("Task", item.task):
            item.task = None


def give_tasks(meeting, minutes) -> tuple[dict[str, list], list[dict]]:
    """After the minutes are saved: a task for each action item that names someone and
    has none yet, and a changed deadline, project or estimate for those that do. The people given new tasks
    are told (an email at once, a note in TBO Support and on their phones).

    A task ERPNext refuses (a deadline after its project's end, say) is left out: the
    minutes stay saved, and the next save tries again. Returns ({user: [action items
    given]}, [{action, responsible, reason} for each refused], for the organizer)."""
    given: dict[str, list] = {}
    refused: list[dict] = []
    for item in minutes.action_items:
        if not item.responsible_user:
            continue
        if item.task:
            _update_task(item)
            continue
        if not can_take_task(item, item.responsible_user):
            # no task (a Sales Employee takes none), but they still hear about it
            given.setdefault(item.responsible_user, []).append(item)
            continue
        savepoint = f"meeting_task_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            task = _new_task(meeting, item)
        except frappe.ValidationError as e:
            # a commit on the way (an email sent at once) drops the savepoint
            with contextlib.suppress(Exception):
                frappe.db.rollback(save_point=savepoint)
            # the organizer is told in the reply, not by the error's own message
            frappe.clear_last_message()
            refused.append(
                {
                    "action": item.action,
                    "responsible": item.responsible,
                    "reason": _refusal(e),
                }
            )
            continue
        item.db_set("task", task, update_modified=False)
        given.setdefault(item.responsible_user, []).append(item)
    for user, items in given.items():
        _tell(meeting, user, items)
    return given, refused


def _refusal(error: Exception) -> str:
    if isinstance(error, frappe.exceptions.InvalidDates):
        return _("The deadline is outside the project's dates.")
    return strip_html(str(error)) or _("The task could not be made.")


def task_project(meeting) -> str | None:
    """The project the minutes' action items start in (each picks its own): the
    meeting's own, else that of the task it is about; none for any other meeting."""
    if meeting.get("project"):
        return meeting.project
    if meeting.reference_doctype == "Task" and meeting.reference_name:
        return frappe.db.get_value("Task", meeting.reference_name, "project")
    return None


def can_take_task(item, user: str) -> bool:
    """Nobody gives a Sales Employee without Projects ticked a task, nor a task in a department their team
    keeps out of (the same rules as assigning one by hand)."""
    return not sales_wall("projects", user=user) and not is_hidden_project(
        item.project, user
    )


def _new_task(meeting, item) -> str:
    organizer = meeting.scheduled_by or frappe.session.user
    subject = " ".join((item.action or "").split())
    if len(subject) > SUBJECT_LENGTH:
        subject = subject[: SUBJECT_LENGTH - 1].rstrip() + "…"
    task = frappe.get_doc(
        {
            "doctype": "Task",
            "subject": subject,
            "description": _description(meeting, item),
            "project": item.project,
            "status": "Open",
            "priority": "Medium",
            "exp_end_date": item.deadline,
            "custom_estimated_hours": flt(item.estimated_hours),
        }
    )
    # the organizer may not add tasks to the project; the minutes allow it
    task.insert(ignore_permissions=True)
    _assign(task.name, item.responsible_user, organizer, subject)
    return task.name


def _assign(task: str, user: str, organizer: str, subject: str):
    """The task to `user`, through a ToDo as every assignment is (it sets `_assign`).

    Inserted directly rather than through assign_to: that also queues Frappe's own
    "assigned a new task" email, and the person already gets the meeting's email with
    their actions (`_tell`); `told_by_caller` keeps the hub's own notice out for the
    same reason."""
    with told_by_caller():
        frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": user,
                "reference_type": "Task",
                "reference_name": task,
                "description": subject,
                "status": "Open",
                "priority": "Medium",
                "date": nowdate(),
                "assigned_by": organizer,
            }
        ).insert(ignore_permissions=True)


def _description(meeting, item) -> str:
    link = helpdesk_url(helpdesk_path(meeting.doctype, meeting.name))
    return '<p>{0}</p><p>{1}</p><p><a href="{2}">{3}</a></p>'.format(
        escape_html(item.action or ""),
        escape_html(
            _("From the minutes of the meeting {0} on {1}, organised by {2}.").format(
                meeting.subject,
                format_date(meeting.starts_on, "d MMM yyyy"),
                get_fullname(meeting.scheduled_by) if meeting.scheduled_by else "",
            )
        ),
        escape_html(link),
        escape_html(_("Open the meeting")),
    )


def _update_task(item):
    """A changed deadline, project or estimate changes the task, while it is still open."""
    task = frappe.db.get_value(
        "Task",
        item.task,
        ["exp_end_date", "status", "project", "custom_estimated_hours"],
        as_dict=True,
    )
    if not task or task.status in DONE:
        return
    changes = {}
    if item.deadline and (
        not task.exp_end_date or getdate(task.exp_end_date) != getdate(item.deadline)
    ):
        changes["exp_end_date"] = item.deadline
    if item.project and item.project != task.project:
        changes["project"] = item.project
    if flt(item.estimated_hours) != flt(task.custom_estimated_hours):
        changes["custom_estimated_hours"] = flt(item.estimated_hours)
    if changes:
        frappe.db.set_value("Task", item.task, changes)


def _tell(meeting, user: str, items: list):
    """An email at once with the person's new actions from this meeting, and a note for
    each in TBO Support and on their phones. The organizer, giving themself an action,
    isn't told."""
    organizer = meeting.scheduled_by
    if user == organizer:
        return
    who = get_fullname(organizer) if organizer else _("The organizer")
    for item in items:
        if item.task:
            notify_users(
                [user],
                "Task",
                item.task,
                _("{0} gave you an action from the meeting {1}: {2} (by {3})").format(
                    who,
                    meeting.subject,
                    item.action,
                    format_date(item.deadline, "d MMM"),
                ),
                notification_type="Assignment",
                user_from=organizer,
                once=False,
                chat_or_email=False,
            )
    email = frappe.db.get_value("User", user, "email")
    meeting.send_email(
        [email],
        _("Action items for you: {0}").format(meeting.subject),
        _("{0} gave you these actions in the minutes of the meeting {1}:").format(
            who, meeting.subject
        ),
        "Meeting action items not emailed",
        extra_html=_actions_html(items),
    )


def _actions_html(items: list) -> str:
    rows = []
    for item in items:
        task = (
            ' · <a href="{0}">{1}</a>'.format(
                escape_html(helpdesk_url(helpdesk_path("Task", item.task))),
                escape_html(_("Open the task")),
            )
            if item.task
            else ""
        )
        details = [_("by {0}").format(format_date(item.deadline, "d MMM yyyy"))]
        if item.project:
            details.append(
                frappe.db.get_value("Project", item.project, "project_name")
                or item.project
            )
        if flt(item.estimated_hours):
            details.append(_("about {0} h").format(f"{flt(item.estimated_hours):g}"))
        rows.append(
            "<li><b>{0}</b> · {1}{2}</li>".format(
                escape_html(item.action or ""),
                escape_html(" · ".join(details)),
                task,
            )
        )
    return "<ul>{0}</ul>".format("".join(rows))
