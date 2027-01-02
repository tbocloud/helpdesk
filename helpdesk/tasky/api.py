"""Tasky API — checklist-driven project management on ERPNext Project/Task."""

import json
from collections import Counter

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.utils import cint

from helpdesk import task_activity, task_time
from helpdesk.api.content_board import user_full_names
from helpdesk.api.project_files import file_counts
from helpdesk.api.task_attachments import attachment_counts
from helpdesk.github_sync import get_pull_requests
from helpdesk.helpdesk.doctype.project.project import DELIVERY_DATES
from helpdesk.tasky import extra_hours
from helpdesk.tasky.new_assignments import (
    assignment_states,
    notify_given_tasks,
    told_by_caller,
)
from helpdesk.tasky.permissions import (
    MANAGER_PROJECT_ROLE,
    can_add_tasks,
    can_bring_in_people,
    can_coordinate_project,
    can_decide_extra_hours,
    can_handle_credentials,
    can_manage_project,
    can_move_task,
    can_rate_task,
    can_see_project_access,
    can_use_templates,
    check_can_take_content_task,
    get_assigners,
    get_creators,
    is_assigner,
    is_project_owner,
    is_tasky_admin,
    sees_all_tasks,
)
from helpdesk.tasky.time_sessions import (
    begin_timer,
    check_hand_entered,
    check_manual_log,
    completion_days,
    counted_hours,
    day_progress,
    first_start_on,
    manual_log_days,
    mark_logged,
    nothing_left_to_log,
    pause_timer,
    record_session,
)
from helpdesk.utils import (
    add_assignment,
    aggregate,
    assigned_to_filter,
    only_active,
    remove_assignment,
)

# member roles a project lead is rotated among
LEAD_ROTATION_ROLES = ("Developer",)
ON_HOLD = "On Hold"
PENDING_REVIEW_STATUS = "Pending Review"
TASK_DONE = ("Completed", "Cancelled")
# what task lists select so a held task shows why, since when and who held it
TASK_HOLD_FIELDS = ["hold_reason", "hold_note", "hold_since", "hold_by"]
# how many projects Recent projects keeps per person
RECENT_PROJECTS = 8
# the most one completion may log; longer work belongs on a manual timesheet
MAX_HOURS_PER_COMPLETION = 24
# a day logged without a timer stretch to say when it began starts here
DEFAULT_DAY_START = "09:00:00"
# a template task goes to a project member with this role (round robin), else to anyone
CATEGORY_TO_ROLE = {
    "Functional": "Functional Consultant",
    "Development": "Developer",
    "DevOps": "DevOps Engineer",
    "Support": "Support Engineer",
    "Digital Marketing": "Digital Marketing Specialist",
    "Social Media": "Social Media Executive",
    "Content Writing": "Content Writer / Copywriter",
    "Graphic Design": "Graphic Designer",
    "Video": "Videographer cum Editor",
    "Motion Graphics": "Motion Graphics Artist / Animator",
    "Coordination": "Project Coordinator",
}


def _is_overdue(task, today) -> bool:
    """The Overdue page's rule, for a task row fetched with its timer fields."""
    # helpdesk.api.work imports this module, so it's imported here, not at the top
    from helpdesk.api.work import is_task_overdue

    deadline = frappe.utils.getdate(task.exp_end_date) if task.exp_end_date else None
    return is_task_overdue(task, deadline, today)


# what each project dashboard tile counts; the counts and the checklist's
# `?status=` filter both come from these, so a tile's number is its list's length
DASHBOARD_STAT_RULES = {
    "completed": lambda t, today: t.status == "Completed",
    "in_progress": lambda t, today: t.status == "Working",
    "pending": lambda t, today: t.status == "Open",
    "reviewing": lambda t, today: t.status == PENDING_REVIEW_STATUS,
    "on_hold": lambda t, today: t.status == ON_HOLD,
    "rescheduled": lambda t, today: (t.slip_count or 0) > 0,
    "cancelled": lambda t, today: t.status == "Cancelled",
    "overdue": _is_overdue,
}


def _resolve_project(project, ptype="read"):
    """Find project by name or project_name and check the user may `ptype` it."""
    name = (
        project
        if frappe.db.exists("Project", project)
        else frappe.db.get_value("Project", {"project_name": project}, "name")
    )
    if not name:
        frappe.throw(_("Project not found: {0}").format(project))
    frappe.has_permission("Project", ptype, name, throw=True)
    return name


def _task_dict(doc):
    """as_dict() leaves out `_assign`, which the frontend needs for assignees."""
    data = doc.as_dict()
    data["_assign"] = frappe.db.get_value("Task", doc.name, "_assign")
    return data


def hold_by_names(tasks) -> dict[str, str]:
    """Full names of whoever put these tasks on hold, from one User query for the list."""
    return user_full_names({t.get("hold_by") for t in tasks if t.get("hold_by")})


def hold_by_name(user: str | None, names: dict[str, str] | None = None) -> str | None:
    """`names` comes from hold_by_names() for a list; a single task looks the user up."""
    if not user:
        return None
    if names is None:
        return frappe.utils.get_fullname(user)
    return names.get(user) or user


def _format_tasks(tasks) -> list[dict]:
    """_format_task for a list, with the holders' names fetched once."""
    names = hold_by_names(tasks)
    return [_format_task(t, names) for t in tasks]


# the board's columns of work still to do; finished ones keep their own order per person
ACTIVE_COLUMNS = ("Open", "Working", "Pending Review", ON_HOLD)


def by_person(tasks: list[dict], by_due: bool = True) -> list[dict]:
    """Formatted tasks person by person, for a project's Checklist and Board: each
    person's tasks together, people A-Z by name (a task with several assignees goes
    under the first, the one its row shows), tasks with no one last. Each person's
    tasks by due date, soonest first and undated last; `by_due` False keeps the order
    they came in instead (a finished column's latest first)."""

    def key(task):
        name = (task.get("assigned_to_name") or task.get("assigned_to") or "").lower()
        due = str(task.get("due_date") or "") if by_due else ""
        return (
            not task.get("assigned_to"),
            name,
            task.get("assigned_to") or "",
            not due,
            due,
        )

    # sorted() is stable: ties keep the order they came in
    return sorted(tasks, key=key)


def _format_task(task, hold_names: dict[str, str] | None = None):
    """Normalize a Task dict for frontend consumption.

    Lists pass `hold_names` (see _format_tasks) so held tasks don't look up User one by one.
    """
    assign_raw = task.pop("_assign", None) or ""
    try:
        assigned = json.loads(assign_raw)
    except (json.JSONDecodeError, TypeError):
        assigned = []
    return {
        **task,
        "category": task.get("custom_category") or "",
        "phase": task.get("custom_phase") or "",
        "module": task.get("custom_module") or "",
        "estimated_hours": task.get("custom_estimated_hours") or 0,
        "actual_hours": task.get("custom_actual_hours") or 0,
        "start_date": task.get("exp_start_date"),
        "due_date": task.get("exp_end_date"),
        "assigned_to": assigned[0] if assigned else None,
        # cached per request, so a board of tasks doesn't query User per card
        "assigned_to_name": frappe.utils.get_fullname(assigned[0])
        if assigned
        else None,
        "assignees": assigned,
        "custom_timer_start": task.get("custom_timer_start"),
        "custom_timer_elapsed": task.get("custom_timer_elapsed") or 0,
        "is_key": bool(task.get("is_key")),
        "hd_ticket": task.get("hd_ticket"),
        "hold_reason": task.get("hold_reason"),
        "hold_note": task.get("hold_note"),
        "hold_since": task.get("hold_since"),
        "hold_by": task.get("hold_by"),
        "hold_by_name": hold_by_name(task.get("hold_by"), hold_names),
        "hold_days_total": task.get("hold_days_total") or 0,
        "is_milestone": bool(task.get("is_milestone")),
        "ai_estimated": bool(task.get("ai_estimated")),
        "estimate_note": task.get("estimate_note"),
        # hours over the estimate waiting for the project manager (tasky.extra_hours)
        "extra_hours": task.get("extra_hours") or 0,
        "extra_hours_reason": task.get("extra_hours_reason"),
        "extra_hours_by": task.get("extra_hours_by"),
        "extra_hours_by_name": frappe.utils.get_fullname(task.get("extra_hours_by"))
        if task.get("extra_hours_by")
        else None,
        "ai_description": bool(task.get("custom_ai_description")),
        "slip_count": task.get("slip_count") or 0,
        "escalation_level": task.get("escalation_level") or 0,
        **_dependency_info(task.get("depends_on_task")),
    }


def _dependency_info(depends_on: str | None) -> dict:
    """What the task waits on, and whether that's still open (the UI shows a lock)."""
    if not depends_on:
        return {"depends_on_task": None, "depends_on_subject": None, "blocked": False}
    dep = frappe.db.get_value("Task", depends_on, ["subject", "status"], as_dict=True)
    return {
        "depends_on_task": depends_on,
        "depends_on_subject": dep.subject if dep else None,
        "blocked": bool(dep) and dep.status not in ("Completed", "Cancelled"),
    }


def add_assigners(tasks: list[dict]) -> list[dict]:
    """Add who assigned each task (`assigned_by`, `assigned_by_name`), who created it
    (`created_by`, `created_by_name`: for a content post's task, the post's creator) and
    whether the viewer may move it to another project (`can_move`).

    Takes formatted tasks (name, project, status, assignees); a few queries for
    the whole list, plus one permission lookup per project.
    """
    user = frappe.session.user
    assigners = get_assigners(
        {t["name"]: t["assignees"][0] for t in tasks if t.get("assignees")}
    )
    creators = get_creators([t["name"] for t in tasks])
    names = user_full_names({*assigners.values(), *creators.values()})
    manages = {}
    for t in tasks:
        by = assigners.get(t["name"])
        t["assigned_by"] = by
        t["assigned_by_name"] = names.get(by, by) if by else None
        creator = creators.get(t["name"])
        t["created_by"] = creator
        t["created_by_name"] = names.get(creator, creator) if creator else None
        project = t.get("project")
        if not project or t.get("status") in TASK_DONE:
            t["can_move"] = False
            continue
        if project not in manages:
            manages[project] = can_manage_project(project)
        t["can_move"] = manages[project] or is_assigner(
            by, t.get("assignees") or [], user
        )
    return tasks


@frappe.whitelist()
def complete_task(
    task: str,
    hours_worked: float | str | None = None,
    notes: str | None = None,
    for_review: bool | str | None = False,
    days: str | list | None = None,
    backdate_reason: str | None = None,
    extra_hours_reason: str | None = None,
    without_hours: bool | str | None = False,
) -> dict:
    """Complete a task and log the time spent on it to the user's timesheet.

    Hours and a note are required, except `without_hours` once the day is full
    (`nothing_left_to_log`): the note then goes on the task's timeline, and the time on an
    overtime sheet (docs/overtime.md). `days` ([{date, hours}]) puts each day's hours on
    its own date; without it, `hours_worked` goes on today. The timesheet is part of
    the completion: if it can't be saved, the task stays as it was. `for_review` sends
    it to the lead for review on any project, not only those that ask for a review.

    A day holds at most the work day's hours (helpdesk.work_hours), counting what the person
    already has on it; hours entered by hand are for today and the last working days
    (HD Work Settings' `hand_entry_days`, 7 by default) only, or an older
    day with a `backdate_reason` from a System Manager (`check_hand_entered`).

    Hours over the task's estimate need `extra_hours_reason`: only those within it are
    logged now, the rest wait for the project manager and the task goes to review
    (helpdesk.tasky.extra_hours). `extra_hours` in the answer is what waits.
    """
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("write")
    user = frappe.session.user
    if doc.status == "Completed":
        frappe.throw(_("This task is already completed."))
    if frappe.utils.sbool(without_hours):
        if not nothing_left_to_log(completion_days(doc)):
            frappe.throw(_("Enter the hours you worked on this task."))
        worked = []
    elif days:
        worked = _completion_days(doc, days)
    else:
        worked = [(frappe.utils.getdate(), _completion_hours(hours_worked))]
    check_hand_entered(doc, user, worked, backdate_reason)
    notes = _completion_notes(notes)
    worked = extra_hours.carry(doc, worked, user)
    now, waiting = extra_hours.split(doc, worked)
    if waiting:
        reason = extra_hours.require_reason(
            extra_hours_reason,
            round(sum(h for _day, h in waiting), 2),
            frappe.utils.flt(doc.custom_estimated_hours),
        )
    hours = round(sum(h for _day, h in now), 2)
    today = frappe.utils.getdate()
    within = dict(now)

    frappe.db.savepoint("complete_task")
    try:
        # the stretch still running is a session of its own, which the days start from
        if doc.custom_timer_start:
            record_session(doc.name, doc.custom_timer_start)
        # each day is one stretch: its hours within the estimate first, the held ones after
        starts = {day: _day_start(doc.name, day, h, today) for day, h in worked}
        if waiting:
            held_starts = {
                day: frappe.utils.add_to_date(starts[day], hours=within.get(day, 0))
                for day, _h in waiting
            }
            extra_hours.hold(doc, waiting, held_starts, reason, notes, user)
        else:
            extra_hours.clear(doc)
        _mark_completed(doc, hours, frappe.utils.sbool(for_review) or bool(waiting))
        timesheets = _log_completion_time(doc, now, notes, starts)
        if not worked:
            # no timesheet to carry the note
            doc.add_comment(
                "Info",
                frappe.utils.escape_html(
                    _("Done without hours, as the day was full: {0}").format(notes)
                ),
            )
    except Exception:
        # undo the status change too, so the task never completes without its time
        frappe.db.rollback(save_point="complete_task")
        raise
    return {
        **_format_task(_task_dict(doc)),
        # one per day worked; the first (and the status: Draft if any couldn't be
        # submitted) also as before, for the mobile app. None when every hour is over
        # the estimate and waits.
        "timesheets": [ts.name for ts in timesheets],
        "timesheet": timesheets[0].name if timesheets else None,
        "timesheet_status": (
            "Draft" if any(ts.status == "Draft" for ts in timesheets) else "Submitted"
        ),
        "draft_timesheets": [ts.name for ts in timesheets if ts.status == "Draft"],
        "hours_logged": hours,
        "extra_hours": frappe.utils.flt(doc.get("extra_hours")),
    }


@frappe.whitelist()
def log_partial_work(task: str, days: str | list, notes: str | None = None) -> dict:
    """Log the hours worked so far on a task that isn't finished, as complete_task does
    (one timesheet per day, the same checks), and leave its status as it is.

    The timer stops: its time is in the timesheets now, so the next completion offers
    only what is tracked after this. Hours over the estimate are refused here: going over it
    needs the project manager's approval, which only completing asks for
    (helpdesk.tasky.extra_hours).
    """
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("write")
    if doc.status in TASK_DONE:
        frappe.throw(_("This task is closed, so no more hours can be logged on it."))
    worked = _completion_days(doc, days)
    check_hand_entered(doc, frappe.session.user, worked, None)
    notes = _completion_notes(notes)
    now, waiting = extra_hours.split(doc, worked)
    if waiting:
        frappe.throw(
            _(
                "That goes {0} h over the {1} h estimate. Log the hours within it, or complete the task to send the extra hours to the project manager."
            ).format(
                f"{round(sum(h for _day, h in waiting), 2):g}",
                f"{frappe.utils.flt(doc.custom_estimated_hours):g}",
            )
        )
    hours = round(sum(h for _day, h in now), 2)
    today = frappe.utils.getdate()

    frappe.db.savepoint("log_partial_work")
    try:
        if doc.custom_timer_start:
            record_session(doc.name, doc.custom_timer_start)
        starts = {day: _day_start(doc.name, day, h, today) for day, h in now}
        _settle_timer(doc, hours)
        doc.save()
        timesheets = _log_completion_time(doc, now, notes, starts, completed=False)
    except Exception:
        frappe.db.rollback(save_point="log_partial_work")
        raise
    return {
        **_format_task(_task_dict(doc)),
        "timesheets": [ts.name for ts in timesheets],
        "timesheet": timesheets[0].name,
        "timesheet_status": (
            "Draft" if any(ts.status == "Draft" for ts in timesheets) else "Submitted"
        ),
        "draft_timesheets": [ts.name for ts in timesheets if ts.status == "Draft"],
        "hours_logged": hours,
    }


def _completion_hours(value: float | str | None) -> float:
    try:
        hours = float(value)
    except (TypeError, ValueError):
        hours = 0
    # also refuses NaN, which compares false with everything
    if not hours > 0:
        frappe.throw(_("Enter the hours you worked on this task."))
    if hours > MAX_HOURS_PER_COMPLETION:
        frappe.throw(
            _(
                "You can log at most {0} hours when completing a task. Log longer work on a timesheet."
            ).format(MAX_HOURS_PER_COMPLETION)
        )
    return round(hours, 2)


@frappe.whitelist()
def get_completion_days(task: str) -> dict:
    """The hours to offer when completing the task: {today, yesterday, days: [{date, hours,
    from_time}], left: {date: hours still free that day}}, one entry in `days` per day its
    timer ran (helpdesk.tasky.time_sessions.completion_days); with `estimate`, the hours
    already `logged` and the person's hours still waiting from a completion sent back
    (`waiting`, `waiting_reason`), so the dialog can ask why before going over it.
    `nothing_left`: it can be completed `without_hours`."""
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("read")
    mine = doc.get("extra_hours_by") == frappe.session.user
    days = completion_days(doc)
    return {
        **days,
        "nothing_left": nothing_left_to_log(days),
        "estimate": frappe.utils.flt(doc.get("custom_estimated_hours")),
        "logged": extra_hours.logged_before(doc),
        "waiting": frappe.utils.flt(doc.get("extra_hours")) if mine else 0,
        "waiting_reason": doc.get("extra_hours_reason") if mine else None,
    }


def _completion_days(task_doc, value: str | list) -> list[tuple]:
    """[(date, hours)] from the dialog's rows, earliest first: each day once, not in the
    future, not before the task was created, at most a day's worth of hours."""
    rows = frappe.parse_json(value) if isinstance(value, str) else value
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        frappe.throw(_("Send the hours as a list of days, each with a date and hours."))
    created = frappe.utils.getdate(task_doc.creation)
    worked: dict = {}
    for row in rows or []:
        hours = frappe.utils.flt(row.get("hours"))
        if not hours > 0:
            continue
        day = _worked_day(row.get("date"), created)
        label = frappe.utils.formatdate(day)
        if day in worked:
            frappe.throw(
                _("{0} is listed twice. Put that day's hours in one row.").format(label)
            )
        if hours > MAX_HOURS_PER_COMPLETION:
            frappe.throw(
                _("{0}: a day has at most {1} hours.").format(
                    label, MAX_HOURS_PER_COMPLETION
                )
            )
        worked[day] = round(hours, 2)
    if not worked:
        frappe.throw(_("Enter the hours you worked on this task."))
    return sorted(worked.items())


def _worked_day(value, task_created=None):
    """The date hours were worked on: not in the future, nor before their task existed."""
    raw = str(value or "").strip()
    try:
        # getdate("") would quietly mean today
        day = frappe.utils.getdate(raw) if raw else None
    except Exception:
        day = None
    if not day:
        frappe.throw(_("Pick the date for each day's hours."))
    label = frappe.utils.formatdate(day)
    if day > frappe.utils.getdate():
        frappe.throw(
            _("{0} hasn't come yet; log hours only for days you worked.").format(label)
        )
    if task_created and day < task_created:
        frappe.throw(
            _("{0} is before this task was created ({1}).").format(
                label, frappe.utils.formatdate(task_created)
            )
        )
    return day


def _completion_notes(value: str | None) -> str:
    notes = str(value or "").strip()
    if not notes:
        frappe.throw(_("Add a note on what was done."))
    return notes


def _mark_completed(doc, hours: float, for_review: bool = False):
    """Set Completed (the controller may route it to review), or Pending Review
    when asked, and stop the timer (`_settle_timer`)."""
    if for_review:
        doc.status = PENDING_REVIEW_STATUS
        doc.flags.review_requested = True
    else:
        doc.status = "Completed"
    _settle_timer(doc, hours)
    doc.save()


def _settle_timer(doc, hours: float):
    """Stop the timer and count the `hours` being logged in actual hours (the caller
    recorded its running stretch). Pausing the timer already added its time to actual
    hours, and the hours logged now cover that time, so it is swapped out rather than
    counted twice."""
    counted = frappe.utils.flt(doc.custom_timer_elapsed)
    doc.custom_actual_hours = (
        max(frappe.utils.flt(doc.custom_actual_hours) - counted, 0) + hours
    )
    doc.custom_timer_start = None
    doc.custom_timer_user = None
    doc.custom_timer_elapsed = 0


def _log_completion_time(
    task_doc, worked: list[tuple], notes: str, starts: dict, completed: bool = True
) -> list:
    """Insert and submit the user's timesheets for the completed task: one timesheet per day
    worked ([(date, hours)]), so each shows only that day's hours, starting at `starts`.

    A day starts when its timer first ran; today without a timer ends now (as before), and
    another day without one starts at 09:00 (`_day_start`). An insert failure propagates.
    A submit failure leaves that timesheet as a Draft (logged, and reported through its
    status) rather than losing the time.
    """
    today = frappe.utils.getdate()
    timesheets = [
        _log_day(
            task_doc,
            day,
            hours,
            notes,
            today,
            from_time=starts.get(day),
            completed=completed,
        )
        for day, hours in worked
    ]
    # a timer day taken out in the dialog is settled too, so it isn't offered again
    mark_logged(task_doc.name, None)
    return timesheets


def _day_start(task: str | None, day, hours: float, today):
    """When the day's time log starts: its timer's first start (09:00 for a day without a
    timer; today without one ends now), moved earlier where needed so the log ends by now
    (today) or midnight (another day), and never before the day began."""
    now = frappe.utils.now_datetime()
    day_begins = frappe.utils.get_datetime(f"{day} 00:00:00")
    ends_by = now if day == today else frappe.utils.add_days(day_begins, 1)
    start = (task and first_start_on(task, day)) or (
        frappe.utils.add_to_date(now, hours=-hours)
        if day == today
        else frappe.utils.get_datetime(f"{day} {DEFAULT_DAY_START}")
    )
    latest = frappe.utils.add_to_date(ends_by, hours=-hours)
    return max(min(start, latest), day_begins)


def _log_day(
    task_doc,
    day,
    hours: float,
    notes: str,
    today,
    user=None,
    from_time=None,
    completed: bool = True,
):
    """One day's timesheet for `user` (the signed-in person; for approved extra hours,
    whoever worked them), starting at `from_time` or the day's start (`_day_start`).
    `completed` marks the time log as the task's finishing work (not for hours logged
    while it goes on: log_partial_work)."""
    user = user or frappe.session.user
    from_time = from_time or _day_start(task_doc.name, day, hours, today)
    ts = frappe.get_doc(
        {
            "doctype": "Timesheet",
            # a Data field of 140: a task's subject can be that long on its own
            "title": _("Task: {0}").format(task_doc.subject)[:140],
            "employee": frappe.db.get_value("Employee", {"user_id": user}, "name"),
            "time_logs": [
                {
                    "task": task_doc.name,
                    "project": task_doc.project,
                    "from_time": from_time,
                    "hours": hours,
                    "description": notes,
                    "completed": 1 if completed else 0,
                }
            ],
        }
    )
    # The user's own timesheet for a task they were just allowed to complete;
    # that check is the permission decision, whatever their Timesheet role says.
    ts.flags.ignore_permissions = True
    ts.insert()
    if user != frappe.session.user:
        # reports and permissions take a timesheet's owner as whose time it is, and
        # insert makes the approver the owner of the hours they approved
        ts.db_set("owner", user, update_modified=False)
    mark_logged(task_doc.name, ts.name, day)

    frappe.db.savepoint("complete_task_timesheet_submit")
    try:
        ts.submit()
    except Exception:
        # keep the draft (the time is recorded) and report it through timesheet_status
        frappe.db.rollback(save_point="complete_task_timesheet_submit")
        frappe.log_error(
            title=f"Timesheet submit failed for {ts.name}",
            message=frappe.get_traceback(),
        )
        ts.reload()
    return ts


def _compute_due_date(project_start, phase_order, task_sort_order):
    """Compute start and end dates based on project start + phase delay + task stagger."""
    if not project_start:
        return None, None
    from datetime import timedelta

    base = project_start
    if isinstance(base, str):
        base = frappe.utils.get_datetime(base)
    phase_days = phase_order * 7
    start = base + timedelta(days=phase_days + (task_sort_order or 0))
    end = start + timedelta(days=3)
    if hasattr(start, "date"):
        start = start.date()
    if hasattr(end, "date"):
        end = end.date()
    return start, end


@frappe.whitelist()
def create_project(
    project_name: str,
    expected_start_date: str | None = None,
    expected_end_date: str | None = None,
    members: str | list = "[]",
    customer: str | None = None,
    project_lead: str | None = None,
    review_before_done: bool = False,
    project_type: str | None = None,
    department: str | None = None,
    ongoing: bool = False,
):
    """Create a new ERPNext Project with optional team members and lead."""
    import json

    existing = frappe.db.get_value("Project", {"project_name": project_name}, "name")
    if existing:
        frappe.throw(_("Project with this name already exists: {0}").format(existing))

    members_list = (
        json.loads(str(members)) if isinstance(members, str) else (members or [])
    )

    doc = frappe.get_doc(
        {
            "doctype": "Project",
            "project_name": project_name,
            "customer": customer or None,
            "expected_start_date": expected_start_date or None,
            "expected_end_date": expected_end_date or None,
            "status": "Open",
            "review_before_done": 1 if review_before_done else 0,
            "project_type": project_type or None,
            "custom_department": _pick_department(department),
            "ongoing": cint(ongoing),
        }
    )
    for m in members_list:
        doc.append(
            "users",
            {
                "user": m.get("user", ""),
                "custom_role": m.get("custom_role", ""),
            },
        )
    if frappe.session.user not in [u.user for u in doc.users]:
        doc.append(
            "users", {"user": frappe.session.user, "custom_role": MANAGER_PROJECT_ROLE}
        )
    if project_lead:
        if project_lead not in [u.user for u in doc.users]:
            doc.append("users", {"user": project_lead, "custom_role": "Developer"})
        doc.project_lead = project_lead
    doc.insert()
    return {
        "name": doc.name,
        "project_name": doc.project_name,
        "customer": doc.customer,
        "status": doc.status,
        "department": doc.custom_department,
    }


def _pick_department(department: str | None) -> str | None:
    """The department to save on a project; Project.validate refuses a newly picked inactive one."""
    return (department or "").strip() or None


@frappe.whitelist()
def generate_checklist(project: str, template: str):
    """Clone template tasks into ERPNext Project + Tasks."""
    project = _resolve_project(str(project), "write")
    template_name = str(template)

    if not frappe.db.exists("HD Task Template", template_name):
        frappe.throw(_("Template not found"))

    template_doc = frappe.get_doc("HD Task Template", template_name)
    template_doc.check_permission("read")

    project_users = frappe.get_all(
        "Project User", {"parent": project}, ["user", "custom_role"]
    )
    project_start = frappe.db.get_value("Project", project, "expected_start_date")

    # Collect distinct phase names in order
    phases_seen = []
    for ttask in template_doc.tasks:
        if ttask.phase_name and ttask.phase_name not in phases_seen:
            phases_seen.append(ttask.phase_name)

    role_pool = {}
    for u in project_users:
        role = u.get("custom_role") or "Common"
        if role not in role_pool:
            role_pool[role] = []
        role_pool[role].append(u["user"])

    role_counter = {}
    all_users = [u["user"] for u in project_users]

    def pick_user(category):
        role = CATEGORY_TO_ROLE.get(category, "Common")
        pool = role_pool.get(role, [])
        if pool:
            idx = role_counter.get(role, 0) % len(pool)
            user = pool[idx]
            role_counter[role] = idx + 1
            return user
        if all_users:
            idx = role_counter.get("__all__", 0) % len(all_users)
            user = all_users[idx]
            role_counter["__all__"] = idx + 1
            return user
        return None

    given = Counter()
    for ttask in template_doc.tasks:
        task_start, task_end = _compute_due_date(
            project_start,
            (
                phases_seen.index(ttask.phase_name)
                if ttask.phase_name in phases_seen
                else 0
            ),
            ttask.sort_order,
        )

        task_doc = frappe.get_doc(
            {
                "doctype": "Task",
                "subject": ttask.task_name,
                "project": project,
                "description": ttask.description or "",
                "custom_category": ttask.category,
                "custom_phase": ttask.phase_name or "",
                "custom_module": ttask.module_name or "",
                "custom_estimated_hours": ttask.estimated_hours or 0,
                "priority": ttask.default_priority or "Medium",
                "status": "Open",
                "exp_start_date": task_start,
                "exp_end_date": task_end,
            }
        )
        task_doc.insert()
        user = pick_user(ttask.category)
        # one notice per person for the whole checklist, sent below
        with told_by_caller():
            _assign_user(task_doc, user)
        if user:
            given[user] += 1

    notify_given_tasks(given, project)
    return {"tasks_created": len(template_doc.tasks)}


def _is_project_member(project, user):
    return bool(
        frappe.db.exists(
            "Project User", {"parenttype": "Project", "parent": project, "user": user}
        )
    ) or (frappe.db.get_value("Project", project, "owner") == user)


def _add_member_for_assignment(project: str, user: str):
    """Assigning an agent from outside the team adds them to it as a Developer.

    Only reached by who may bring people in (`can_bring_in_people`) for an assignable agent (both
    checked by the caller); leads can't edit the project itself, hence
    ignore_permissions.
    """
    doc = frappe.get_doc("Project", project)
    doc.append("users", {"user": user, "custom_role": "Developer"})
    doc.save(ignore_permissions=True)
    doc.add_comment(
        "Info",
        _("{0} was added to the project when a task was assigned to them.").format(
            frappe.utils.escape_html(user)
        ),
    )


def require_due_or_estimate(due_date, estimated_hours) -> None:
    """A task a person creates needs a due date or an estimate, so it can be planned (an
    estimate alone lets the AI date it). Tasks the hub makes itself (content posts,
    recurring tasks, proposals, GitHub) set their own."""
    dated = bool(due_date) and str(due_date) != "null"
    if not dated and not frappe.utils.flt(estimated_hours) > 0:
        frappe.throw(_("Give the task a due date or an estimate."))


def _estimate_if_undated(task_doc):
    """No due date given: the AI sets one in the background (see helpdesk.task_estimates)."""
    from helpdesk.task_estimates import queue_estimate, should_estimate

    if should_estimate(task_doc):
        queue_estimate(task_doc)


@frappe.whitelist()
def estimate_undated_tasks(project: str) -> dict:
    """Managers, leads and coordinators: let the AI set due dates for open tasks that have none."""
    from helpdesk.task_estimates import get_settings, queue_estimate

    project = _resolve_project(str(project))
    _check_can_coordinate(project)
    if not get_settings().ai_task_estimates:
        frappe.throw(_("AI task estimates are turned off in HD Work Settings."))
    tasks = frappe.get_all(
        "Task",
        filters={
            "project": project,
            "exp_end_date": ("is", "not set"),
            "status": ("not in", ["Completed", "Cancelled", "Template"]),
        },
        pluck="name",
    )
    for name in tasks:
        queue_estimate(frappe._dict(name=name))
    return {"queued": len(tasks)}


def _assign_user(
    task_doc,
    user,
    ignore_permissions=False,
    assigned_by: str | None = None,
    note: str | None = None,
):
    """Assign an inserted Task to a user.

    Goes through a ToDo, which is what sets `_assign`; Frappe drops `_assign`
    when it is set on a document before insert. `ignore_permissions` is for
    callers that already checked the user may raise this task (ticket -> task).
    A background job passes `assigned_by` (else the session user is the assigner)
    and may pass `note`, which the assignment notification shows.
    """
    if not user:
        return
    user = str(user).strip()
    if frappe.db.exists("User", user):
        args = {"doctype": "Task", "name": task_doc.name, "assign_to": [user]}
        if assigned_by:
            args["assigned_by"] = assigned_by
        if note:
            args["description"] = note
        add_assignment(args, ignore_permissions=ignore_permissions)


def check_new_task(project: str, assigned_to: str, due_date, estimated_hours) -> None:
    """What a person's new task needs: they may add tasks to the project, it has a due date or
    an estimate, and whoever gets it is an agent on the team, or one they may bring in."""
    if not can_add_tasks(project):
        frappe.throw(
            _("Only people on this project can add tasks to it."),
            frappe.PermissionError,
        )
    require_due_or_estimate(due_date, estimated_hours)
    if not assigned_to:
        return
    if not _is_assignable(assigned_to):
        frappe.throw(_("{0} is not an active agent.").format(assigned_to))
    if not _is_project_member(project, assigned_to):
        _check_can_bring_in(project, assigned_to)


def give_new_task(task_doc, assigned_to: str) -> None:
    """Gives a task just made to someone, after `check_new_task`; they join the project's team
    when they aren't on it."""
    project = task_doc.project
    if not _is_project_member(project, assigned_to):
        _add_member_for_assignment(project, assigned_to)
    # a member may add work for a teammate; the rules above already allowed it
    _assign_user(
        task_doc, assigned_to, ignore_permissions=not can_manage_project(project)
    )


@frappe.whitelist()
def add_task(
    project: str,
    task_name: str,
    phase: str = "",
    category: str = "Functional",
    priority: str = "Medium",
    estimated_hours: float | str = 0,
    assigned_to: str = "",
    due_date: str | None = None,
    description: str = "",
    is_key: bool = False,
    is_milestone: bool = False,
    depends_on_task: str | None = None,
    ai_description: bool = False,
):
    """Add a single task to a project, optionally assigned to one of its members.

    `ai_description`: the description is an unedited "Write with AI" draft.
    """
    project = _resolve_project(str(project))
    if not str(task_name or "").strip():
        frappe.throw(_("Task name is required"))
    assigned_to = str(assigned_to or "").strip()
    check_new_task(project, assigned_to, due_date, estimated_hours)
    doc = frappe.get_doc(
        {
            "doctype": "Task",
            "subject": str(task_name).strip(),
            "description": str(description or ""),
            "project": project,
            "custom_category": str(category),
            "custom_phase": str(phase) if phase else "",
            "custom_estimated_hours": float(estimated_hours) or 0,
            "priority": str(priority),
            "status": "Open",
            "exp_end_date": due_date if due_date and due_date != "null" else None,
            "is_key": 1 if is_key else 0,
            "is_milestone": 1 if is_milestone else 0,
            "depends_on_task": depends_on_task or None,
            "custom_ai_description": 1
            if ai_description and str(description or "").strip()
            else 0,
        }
    )
    doc.insert()
    if assigned_to:
        give_new_task(doc, assigned_to)
    _estimate_if_undated(doc)
    doc.reload()
    return _format_task(_task_dict(doc))


@frappe.whitelist()
def get_my_tasks(
    project: str | None = None,
    status: str | None = None,
    limit: int = 50,
):
    """Get tasks assigned to current user."""
    filters = {"name": assigned_to_filter("Task", frappe.session.user)}
    if project:
        filters["project"] = _resolve_project(str(project))
    if status:
        filters["status"] = str(status)

    tasks = frappe.get_list(
        "Task",
        filters=filters,
        fields=[
            "name",
            "subject",
            "project",
            "custom_category",
            "custom_phase",
            "status",
            "priority",
            "exp_end_date",
            "custom_estimated_hours",
            # due today and past its estimate is overdue too (isOverdue in taskMeta.ts)
            "custom_timer_start",
            "custom_timer_elapsed",
            "is_key",
            "hd_ticket",
            *TASK_HOLD_FIELDS,
            "is_milestone",
            "slip_count",
            "escalation_level",
            "depends_on_task",
            "_assign",
        ],
        order_by="custom_phase asc",
        limit=limit,
    )
    project_names = dict(
        frappe.get_all(
            "Project",
            filters={"name": ("in", list({t.project for t in tasks if t.project}))},
            fields=["name", "project_name"],
            as_list=True,
        )
    )
    # the New / Reassigned mark until the person opens the task (tasky.new_assignments)
    states = assignment_states(frappe.session.user, [t.name for t in tasks])
    return add_assigners(
        [
            {
                **t,
                "project_name": project_names.get(t.get("project")),
                "assignment_state": states.get(t["name"]),
            }
            for t in _format_tasks(tasks)
        ]
    )


@frappe.whitelist()
def get_task_detail(task: str):
    """Get a single task with all fields."""
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("read")
    return {
        **add_assigners([_format_task(_task_dict(doc))])[0],
        "pull_requests": get_pull_requests([doc.name]).get(doc.name, []),
        "quality": task_quality_info(doc),
        "time": task_time.of_task(doc),
    }


@frappe.whitelist()
def get_task_activity(task: str) -> dict:
    """The task's history (created, assignments, changes, notes, comments, time), newest first."""
    return task_activity.get_activity(task)


@frappe.whitelist(methods=["POST"])
def add_task_comment(task: str, content: str) -> dict:
    """Comment on a task (anyone who can see it may); returns the new activity item."""
    return task_activity.add_comment(task, content)


@frappe.whitelist()
def update_task_status(task: str, status: str):
    """Update a task's status."""
    frappe.has_permission("Task", "write", str(task), throw=True)
    _reject_direct_hold(str(status))
    _reject_completion_without_time(str(status))
    return {"status": _save_status(str(task), str(status))}


def _reject_completion_without_time(new_status: str):
    """Done work goes through complete_task, which logs the hours and notes."""
    if new_status in ("Completed", PENDING_REVIEW_STATUS):
        frappe.throw(
            _(
                "Use Complete on the task so your hours and notes are saved to the timesheet."
            )
        )


def _reject_direct_hold(new_status: str):
    if new_status == ON_HOLD:
        frappe.throw(_("Use Put on hold so you can say why the task is on hold."))


def _changes_hold(task: str, new_status: str) -> bool:
    """Holds need a reason and resuming moves the due date, so they go through the controller."""
    _reject_direct_hold(new_status)
    return frappe.db.get_value("Task", task, "status") == ON_HOLD


def _save_status(task: str, status: str) -> str:
    doc = frappe.get_doc("Task", task)
    doc.status = status
    doc.save()
    return doc.status


@frappe.whitelist()
def hold_task(task: str, reason: str, note: str = "") -> dict:
    """Pause a task (e.g. a broken laptop); it stops counting as overdue until resumed."""
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("write")
    if doc.status in ("Completed", "Cancelled"):
        frappe.throw(_("Completed or cancelled tasks can't be put on hold."))
    if doc.status == ON_HOLD:
        frappe.throw(_("This task is already on hold."))
    doc.status = ON_HOLD
    doc.hold_reason = reason
    doc.hold_note = (note or "").strip()
    doc.save()
    return _format_task(_task_dict(doc))


@frappe.whitelist()
def resume_task(task: str, extend_due_date: bool = True) -> dict:
    """End a hold; by default the days on hold are added to the due date."""
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("write")
    if doc.status != ON_HOLD:
        frappe.throw(_("This task isn't on hold."))
    doc.status = doc.hold_previous_status or "Open"
    doc.flags.extend_due_date = bool(extend_due_date)
    doc.save()
    return _format_task(_task_dict(doc))


@frappe.whitelist()
def request_help(
    task: str,
    teammate: str,
    task_name: str,
    description: str = "",
    due_date: str | None = None,
    estimated_hours: float | str | None = None,
) -> dict:
    """The assignee asks a teammate for something their task needs (a due date or an
    estimate is required, as for any task).

    The teammate gets a new task in the same project and the asking task waits
    on it, so it shows as blocked until the help is done. The lead is told.
    """
    from helpdesk.work_reminders import notify_users

    doc = _get_own_task(task)
    require_due_or_estimate(due_date, estimated_hours)
    teammate = _teammate(doc, teammate)
    if teammate == frappe.session.user:
        frappe.throw(_("Pick a teammate to ask, not yourself."))
    _check_no_open_dependency(doc)
    if not _is_on_team(doc.project, teammate):
        _add_member_for_assignment(doc.project, teammate)

    helper = frappe.get_doc(
        {
            "doctype": "Task",
            "subject": _required_task_name(task_name),
            "description": str(description or ""),
            "project": doc.project,
            "custom_category": doc.custom_category,
            "custom_phase": doc.custom_phase,
            "priority": doc.priority,
            "status": "Open",
            "exp_end_date": _help_due_date(doc, due_date),
            "custom_estimated_hours": frappe.utils.flt(estimated_hours) or 0,
        }
    )
    # developers can't create tasks; _get_own_task checked this one is theirs
    helper.insert(ignore_permissions=True)
    with told_by_caller():  # "needs your help" below says it
        _assign_user(helper, teammate, ignore_permissions=True)
    _estimate_if_undated(helper)

    doc.depends_on_task = helper.name
    doc.save()

    asker = _full_name(frappe.session.user)
    helper.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("{0} asked for this to finish {1}: {2}").format(
                asker, doc.name, doc.subject
            )
        ),
    )
    doc.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("Waiting on {0} ({1}), asked of {2} by {3}").format(
                helper.name, helper.subject, _full_name(teammate), asker
            )
        ),
    )
    notify_users(
        [teammate],
        "Task",
        helper.name,
        _("{0} needs your help: {1}").format(asker, helper.subject),
    )
    notify_users(
        [
            u
            for u in doc.leads_or_managers()
            if u not in (frappe.session.user, teammate)
        ],
        "Task",
        doc.name,
        _("{0} asked {1} for help, so {2} waits on it").format(
            asker, _full_name(teammate), doc.subject
        ),
    )
    helper.reload()
    return {
        "task": _format_task(_task_dict(doc)),
        "help_task": _format_task(_task_dict(helper)),
    }


@frappe.whitelist(methods=["POST"])
def hand_over_task(task: str, teammate: str, reason: str) -> dict:
    """The assignee passes their task to a teammate and says why.

    Whoever gave it out stays its assigner, so it leaves the hander's lists (unless
    they gave it out or created it); the teammate, the lead and the assigner are told.
    """
    from helpdesk.work_reminders import notify_users

    doc = _get_own_task(task)
    reason = (reason or "").strip()
    if not reason:
        frappe.throw(_("Say why you're handing it over."))
    teammate = _teammate(doc, teammate)
    previous = doc.assignees()
    if teammate in previous:
        frappe.throw(_("{0} already has this task.").format(_full_name(teammate)))
    if doc.custom_timer_start:
        frappe.throw(_("Stop the timer first, so your time on it is saved."))

    giver = frappe.session.user
    # an assignee hands over only their own share; a lead hands over the whole task
    leaving = [giver] if giver in previous else previous
    assigner = get_assigners({doc.name: leaving[0]}).get(doc.name) if leaving else None
    post = _content_post_for_hand_over(doc, leaving)
    with told_by_caller():  # "handed you a task" below says it
        _reassign(
            doc,
            leaving,
            teammate,
            ignore_permissions=True,
            assigned_by=assigner or giver,
        )
    if post:
        _hand_over_content_part(post, doc.content_role, leaving, teammate)
    doc.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("Handed over by {0}: {1}").format(_full_name(giver), reason)
        ),
    )

    giver_name = _full_name(giver)
    notify_users(
        [teammate],
        "Task",
        doc.name,
        _("{0} handed you a task: {1}").format(giver_name, doc.subject),
    )
    notify_users(
        [
            u
            for u in dict.fromkeys([*doc.leads_or_managers(), assigner])
            if u and u not in (giver, teammate)
            # the reason and subject go only to people who may still read the task
            and frappe.has_permission("Task", "read", doc=doc, user=u)
        ],
        "Task",
        doc.name,
        _("{0} handed {1} to {2}: {3}").format(
            giver_name, doc.subject, _full_name(teammate), reason
        ),
    )
    return _format_task(_task_dict(doc))


def _content_post_for_hand_over(doc, leaving: list[str]):
    """A content task's post, checked before anything changes: the post decides who
    has the task, so whoever hands it over must be on the part it stands for."""
    if not doc.get("content_post"):
        return None
    post = frappe.get_doc("HD Content Post", doc.content_post)
    if not set(leaving) & post.people_on_part(doc.content_role):
        frappe.throw(
            _(
                "This task follows the content post's team, which you aren't on. Ask a DM Coordinator to change the post's team."
            )
        )
    return post


def _hand_over_content_part(post, content_role: str, leaving: list[str], teammate: str):
    """Put the teammate in the hander's place on the content post, so the post's next
    save doesn't hand the task back. The task is already reassigned, so the post
    skips its task sync; the hander can't edit posts, hence ignore_permissions."""
    post.replace_on_part(content_role, leaving, teammate)
    post.flags.skip_task_sync = True
    post.save(ignore_permissions=True)


def _get_own_task(task: str):
    """An open project task the caller is assigned to, or coordinates."""
    doc = frappe.get_doc("Task", str(task))
    if frappe.session.user not in doc.assignees() and not can_coordinate_project(
        doc.project
    ):
        frappe.throw(
            _(
                "Only the task's assignee or the project's lead or coordinator can do this."
            ),
            frappe.PermissionError,
        )
    if not doc.project:
        frappe.throw(_("Only tasks in a project can do this."))
    if doc.status in TASK_DONE:
        frappe.throw(_("This task is already closed."))
    return doc


def _teammate(doc, user: str) -> str:
    """An active agent on the task's project; leads and managers may pick anyone, and
    a content post's task may go to anyone (the department walls still apply)."""
    user = str(user or "").strip()
    if not user:
        frappe.throw(_("Pick a teammate."))
    if not _is_assignable(user):
        frappe.throw(_("{0} is not an active agent.").format(user))
    if doc.get("content_post"):
        # before anything is reassigned or anyone notified
        check_can_take_content_task(user)
    if (
        not doc.get("content_post")
        and not _is_on_team(doc.project, user)
        and not can_bring_in_people(doc.project)
    ):
        frappe.throw(
            _(
                "Pick someone on the project team. The project lead can add other people."
            )
        )
    return user


def _is_on_team(project: str, user: str) -> bool:
    return _is_project_member(project, user) or (
        frappe.db.get_value("Project", project, "project_lead") == user
    )


def _check_no_open_dependency(doc):
    """A task waits on one other task; an open one has to stay."""
    if not doc.depends_on_task:
        return
    dependency = frappe.db.get_value(
        "Task", doc.depends_on_task, ["status", "subject"], as_dict=True
    )
    if dependency and dependency.status not in TASK_DONE:
        frappe.throw(
            _(
                "This task already waits on {0} ({1}). Ask the project lead to change that first."
            ).format(doc.depends_on_task, dependency.subject)
        )


def _help_due_date(doc, due_date: str | None) -> str | None:
    """None lets the AI estimate it; a date must fit before the asking task is due."""
    if not due_date or due_date == "null":
        return None
    day = frappe.utils.getdate(due_date)
    if day < frappe.utils.getdate(frappe.utils.nowdate()):
        frappe.throw(_("The date can't be in the past."))
    if doc.exp_end_date and day > frappe.utils.getdate(doc.exp_end_date):
        frappe.throw(
            _(
                "Pick a date on or before {0}, when your task is due. Ask the project lead if your task needs more time."
            ).format(frappe.utils.formatdate(doc.exp_end_date))
        )
    return str(day)


def _full_name(user: str) -> str:
    return frappe.db.get_value("User", user, "full_name") or user


def _get_managed_task(task: str):
    """A task whose project the caller coordinates (plans, reviews, edits its tasks)."""
    doc = frappe.get_doc("Task", str(task))
    _check_can_coordinate(doc.project)
    return doc


def _get_reviewed_task(task: str):
    """A task the caller may decide in review: with hours over its estimate waiting,
    those are the project manager's (tasky.extra_hours.require_manager), which a Project
    Manager on the team may decide without coordinating the project; otherwise one whose
    project the caller coordinates."""
    doc = frappe.get_doc("Task", str(task))
    if frappe.utils.flt(doc.get("extra_hours")):
        extra_hours.require_manager(doc)
        # checked here: a Project Manager on the team has no write on others' tasks
        doc.flags.ignore_permissions = True
    else:
        _check_can_coordinate(doc.project)
    return doc


def _check_can_coordinate(project: str | None):
    if not can_coordinate_project(project):
        frappe.throw(
            _("Only the project's manager, lead or coordinator can do this."),
            frappe.PermissionError,
        )


def _check_can_bring_in(project: str, user: str):
    """Giving a task to someone outside the team adds them to it, which is the
    project manager's or lead's call (and the Digital Marketing Head's); coordinators
    and members pick from the team."""
    if not can_bring_in_people(project):
        frappe.throw(
            _(
                "{0} isn't on this project. Ask the project's manager or lead to add them."
            ).format(user),
            frappe.PermissionError,
        )


@frappe.whitelist()
def update_task_plan(
    task: str,
    due_date: str | None = None,
    reason: str = "",
    is_key: bool | None = None,
    is_milestone: bool | None = None,
    depends_on_task: str | None = None,
    clear_dependency: bool = False,
) -> dict:
    """Leads, managers and coordinators reschedule, flag and link tasks; moving a date later needs a reason."""
    doc = _get_managed_task(task)
    if due_date and str(due_date) != str(doc.exp_end_date or ""):
        later = doc.exp_end_date and frappe.utils.getdate(
            due_date
        ) > frappe.utils.getdate(doc.exp_end_date)
        if later and not (reason or "").strip():
            frappe.throw(_("Say why the due date is moving later."))
        doc.exp_end_date = due_date
        doc.flags.slip_reason = (reason or "").strip()
    if is_key is not None:
        doc.is_key = 1 if is_key else 0
    if is_milestone is not None:
        doc.is_milestone = 1 if is_milestone else 0
    if clear_dependency:
        doc.depends_on_task = None
    elif depends_on_task:
        doc.depends_on_task = depends_on_task
    doc.save()
    return _format_task(_task_dict(doc))


@frappe.whitelist()
def update_task(
    task: str,
    task_name: str | None = None,
    description: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    phase: str | None = None,
    estimated_hours: float | str | None = None,
    assigned_to: str | None = None,
    ai_description: bool | None = None,
) -> dict:
    """Edit a task's details. Leads, managers and coordinators change anything; its assignee only the description.

    `ai_description`: the description sent is an unedited "Write with AI" draft.

    Only the fields passed change. Dates, key, milestone and dependency go through
    update_task_plan, which asks why a due date moves later.
    """
    doc = frappe.get_doc("Task", str(task))
    details = {
        "task_name": task_name,
        "priority": priority,
        "category": category,
        "phase": phase,
        "estimated_hours": estimated_hours,
        "assigned_to": assigned_to,
    }
    _check_can_edit(doc, details)

    if task_name is not None:
        doc.subject = _required_task_name(task_name)
    if description is not None:
        doc.description = str(description)
        if ai_description and doc.description.strip():
            doc.custom_ai_description = 1
            doc.flags.ai_description = True
    if priority is not None:
        doc.priority = _task_option("priority", str(priority), _("Priority"))
    if category is not None:
        doc.custom_category = (
            _task_option("custom_category", str(category), _("Category"))
            if str(category)
            else ""
        )
    if phase is not None:
        doc.custom_phase = str(phase).strip()
    if estimated_hours is not None:
        doc.custom_estimated_hours = _estimated_hours(estimated_hours)
    new_assignee = None if assigned_to is None else str(assigned_to).strip()
    if new_assignee and not _is_assignable(new_assignee):
        frappe.throw(_("{0} is not an active agent.").format(new_assignee))

    previous_assignees = doc.assignees()
    # saved before reassigning: save() writes the loaded `_assign` back, which
    # would undo the ToDo changes below
    doc.save()
    if new_assignee is not None:
        _reassign(doc, previous_assignees, new_assignee)
    return _format_task(_task_dict(doc))


def _check_can_edit(doc, details: dict):
    """Managers, leads and coordinators edit everything; the assignee may only rewrite
    the description. Only managers and leads give it to someone outside the team."""
    if can_coordinate_project(doc.project):
        new_assignee = str(details.get("assigned_to") or "").strip()
        if (
            new_assignee
            and doc.project
            and not doc.get("content_post")
            and not _is_on_team(doc.project, new_assignee)
        ):
            _check_can_bring_in(doc.project, new_assignee)
        return
    if frappe.session.user not in doc.assignees():
        frappe.throw(_("You can't edit this task."), frappe.PermissionError)
    if any(value is not None for value in details.values()):
        frappe.throw(
            _(
                "Only the project's manager, lead or coordinator can change this. You can edit the description."
            ),
            frappe.PermissionError,
        )


def _required_task_name(task_name: str) -> str:
    task_name = str(task_name).strip()
    if not task_name:
        frappe.throw(_("Task name is required"))
    return task_name


def _task_option(fieldname: str, value: str, label: str) -> str:
    """The value, if it's one of the Task select field's options."""
    options = [
        o
        for o in (frappe.get_meta("Task").get_options(fieldname) or "").split("\n")
        if o
    ]
    if value not in options:
        frappe.throw(
            _("{0} must be one of: {1}").format(label, ", ".join(options)),
        )
    return value


def _estimated_hours(value: float | str) -> float:
    try:
        hours = float(value or 0)
    except (TypeError, ValueError):
        frappe.throw(_("Estimated hours must be a number."))
    if hours < 0:
        frappe.throw(_("Estimated hours can't be negative."))
    return hours


def _reassign(
    doc,
    previous: list[str],
    new_assignee: str,
    ignore_permissions: bool = False,
    assigned_by: str | None = None,
):
    """Hand the task to `new_assignee` ("" = nobody) through ToDos.

    Going through assign_to keeps `_assign` in step, cancels the old assignee's
    ToDo and sends the new one Frappe's assignment notification.
    `ignore_permissions` is for an assignee handing their own task over: once
    their ToDo is cancelled they can no longer read it to assign the next person.
    `assigned_by` keeps the original assigner on a hand-over (else the session user).
    """
    new = [new_assignee] if new_assignee else []
    if set(previous) == set(new):
        return
    if (
        new_assignee
        and doc.project
        # a content post's people work on the content calendar without joining its team
        and not doc.get("content_post")
        and not _is_on_team(doc.project, new_assignee)
    ):
        _add_member_for_assignment(doc.project, new_assignee)
    for user in previous:
        if user not in new:
            # the caller manages the project or hands over their own task (checked by the caller)
            remove_assignment("Task", doc.name, user, ignore_permissions=True)
    if new_assignee and new_assignee not in previous:
        _assign_user(
            doc,
            new_assignee,
            ignore_permissions=ignore_permissions,
            assigned_by=assigned_by,
        )

    doc.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("Reassigned from {0} to {1} by {2}").format(
                ", ".join(_full_name(u) for u in previous) or _("nobody"),
                _full_name(new_assignee) if new_assignee else _("nobody"),
                _full_name(frappe.session.user),
            )
        ),
    )


@frappe.whitelist()
def approve_task(
    task: str,
    rating: str | None = None,
    approve_extra_hours: bool | str | None = False,
) -> dict:
    """The lead, a manager or a coordinator signs off a reviewed task, optionally
    with its quality rating (Needs rework, Good, Excellent). `quality` in the
    answer says whether the approver may still rate it, so a one-click Approve
    can offer the rating afterwards.

    A task with hours over its estimate waiting is approved only by the project's
    manager or lead, or a Project Manager on its team, and only with
    `approve_extra_hours` (from the task's dialog, where the explanation shows): the
    hours are logged for whoever worked them."""
    doc = _get_reviewed_task(task)
    if doc.status != "Pending Review":
        frappe.throw(_("Only tasks waiting for review can be approved."))
    frappe.db.savepoint("approve_task")
    try:
        if frappe.utils.flt(doc.get("extra_hours")):
            _approve_extra_hours(doc, frappe.utils.sbool(approve_extra_hours))
        doc.status = "Completed"
        if rating:
            _check_can_rate(doc)
            doc.set_quality_rating(rating)
        doc.save()
    except Exception:
        # the extra hours' timesheets go with the approval, or not at all
        frappe.db.rollback(save_point="approve_task")
        raise
    doc.add_comment("Info", _("Approved."))
    return {**_format_task(_task_dict(doc)), "quality": task_quality_info(doc)}


def _approve_extra_hours(doc, confirmed: bool) -> None:
    """Log the hours over the estimate on their own days for whoever worked them and
    count them on the task (in memory: the caller saves)."""
    from helpdesk.work_reminders import notify_users

    extra = frappe.utils.flt(doc.extra_hours)
    if not confirmed:
        frappe.throw(
            _(
                "This task asks for {0} h over its estimate. Open it to read why, then approve or decline them."
            ).format(f"{extra:g}")
        )
    worker = doc.extra_hours_by
    notes = extra_hours.notes(doc)
    today = frappe.utils.getdate()
    starts = extra_hours.held_starts(doc)
    for day, hours in extra_hours.held(doc):
        _log_day(doc, day, hours, notes, today, user=worker, from_time=starts.get(day))
    doc.custom_actual_hours = frappe.utils.flt(doc.custom_actual_hours) + extra
    doc.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("{0} h over the estimate approved by {1}.").format(
                f"{extra:g}", _full_name(frappe.session.user)
            )
        ),
    )
    if worker and worker != frappe.session.user:
        notify_users(
            [worker],
            "Task",
            doc.name,
            _("Your {0} h over the estimate were approved: {1}").format(
                f"{extra:g}", doc.subject
            ),
        )
    extra_hours.clear(doc)


@frappe.whitelist(methods=["POST"])
def decline_extra_hours(task: str, note: str) -> dict:
    """The project's manager or lead (or a Project Manager on its team) declines the
    hours over a reviewed task's estimate, saying why: they are never logged, and the
    task completes with the hours within it. Whoever asked is told."""
    from helpdesk.work_reminders import notify_users

    doc = _get_reviewed_task(task)
    if doc.status != PENDING_REVIEW_STATUS:
        frappe.throw(_("Only tasks waiting for review can be decided."))
    extra_hours.require_waiting(doc)
    note = (note or "").strip()
    if not note:
        frappe.throw(_("Say why the extra hours aren't approved."))
    extra = frappe.utils.flt(doc.extra_hours)
    worker = doc.extra_hours_by
    extra_hours.clear(doc)
    doc.status = "Completed"
    doc.save()
    doc.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("{0} h over the estimate declined by {1}: {2}").format(
                f"{extra:g}", _full_name(frappe.session.user), note
            )
        ),
    )
    if worker and worker != frappe.session.user:
        notify_users(
            [worker],
            "Task",
            doc.name,
            _("Your {0} h over the estimate were not approved ({1}): {2}").format(
                f"{extra:g}", note, doc.subject
            ),
        )
    return _format_task(_task_dict(doc))


@frappe.whitelist(methods=["POST"])
def rate_task(task: str, rating: str | None = None) -> dict:
    """Give a completed task its quality rating (Needs rework, Good, Excellent),
    or clear it with no `rating`. Optional and never needed to close a task. For
    whoever assigned it, the project's managers, lead and coordinators, its
    department's heads and admins; never the people who did it."""
    from helpdesk.team_dashboard import clear_cache

    doc = frappe.get_doc("Task", str(task))
    _check_can_rate(doc)
    if doc.status != "Completed":
        frappe.throw(_("Rate a task once it's completed."))
    doc.set_quality_rating(rating)
    # can_rate_task is the permission decision: a department head may rate a
    # task they couldn't edit
    doc.flags.ignore_permissions = True
    doc.save()
    clear_cache()
    return task_quality_info(doc)


def _check_can_rate(doc):
    if not can_rate_task(doc):
        frappe.throw(
            _(
                "Only whoever assigned or reviews this task, or its department's head, can rate it. Nobody rates their own work."
            ),
            frappe.PermissionError,
        )


def task_quality_info(doc) -> dict:
    """The task's weight and quality on the Scoreboard with their reasons, its
    rating and whether the viewer may rate it."""
    from helpdesk.team_dashboard import task_score

    return {
        **task_score(doc.name),
        "rating": doc.get("quality_rating") or None,
        "rated_by": doc.get("rated_by"),
        "rated_by_name": frappe.utils.get_fullname(doc.rated_by)
        if doc.get("rated_by")
        else None,
        "rated_on": doc.get("rated_on"),
        "can_rate": doc.status in ("Completed", PENDING_REVIEW_STATUS)
        and can_rate_task(doc),
    }


@frappe.whitelist()
def send_back_task(task: str, note: str) -> dict:
    """The lead, a manager or a coordinator returns a reviewed task with what still needs doing."""
    from helpdesk.work_reminders import notify_users

    doc = _get_managed_task(task)
    if doc.status != "Pending Review":
        frappe.throw(_("Only tasks waiting for review can be sent back."))
    note = (note or "").strip()
    if not note:
        frappe.throw(_("Say what still needs doing."))
    doc.status = "Open"
    doc.save()
    doc.add_comment("Info", frappe.utils.escape_html(_("Sent back: {0}").format(note)))
    notify_users(
        [u for u in doc.assignees() if u != frappe.session.user],
        "Task",
        doc.name,
        _("Sent back on {0}: {1}").format(
            frappe.utils.formatdate(frappe.utils.nowdate()), doc.subject
        ),
    )
    return _format_task(_task_dict(doc))


@frappe.whitelist(methods=["POST"])
def move_task_to_project(task: str, project: str) -> dict:
    """Move a task made in the wrong project to another one.

    Whoever assigned it, the project's managers and lead, and admins may move it;
    its assignee may not. The target must be an open project the mover can add
    tasks to. A phase the target doesn't have and dependencies (which stay within
    one project) are cleared; the assignee keeps the task and is told.
    """
    from helpdesk.work_reminders import notify_users

    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("read")
    assignees = doc.assignees()
    assigner = (
        get_assigners({doc.name: assignees[0]}).get(doc.name) if assignees else None
    )
    if not can_move_task(doc.project, assigner, assignees):
        frappe.throw(
            _(
                "Only the person who assigned this task, or the project's manager or lead, can move it."
            ),
            frappe.PermissionError,
        )
    if doc.status in TASK_DONE:
        frappe.throw(_("Closed tasks stay in their project."))
    target = _move_target(doc, str(project))

    source = doc.project
    moved = _move_to_project(doc, target)
    # the checks above are the decision: an assigner who doesn't manage either
    # project has no write permission on a task assigned to someone else
    doc.save(ignore_permissions=True)
    moved["dependents_released"] = _release_dependents(doc.name)
    moved["not_on_team"] = _join_target_team(target, assignees)

    mover = _full_name(frappe.session.user)
    target_name = _project_label(target)
    doc.add_comment(
        "Info", frappe.utils.escape_html(_move_note(source, target_name, mover, moved))
    )
    notify_users(
        [u for u in assignees if u != frappe.session.user],
        "Task",
        doc.name,
        _("{0} moved {1} to {2}").format(mover, doc.subject, target_name),
    )
    return {**add_assigners([_format_task(_task_dict(doc))])[0], **moved}


def _move_target(doc, project: str) -> str:
    """The project to move to: another open one the caller may add tasks to."""
    target = _resolve_project(project)
    if target == doc.project:
        frappe.throw(_("The task is already in this project."))
    if not can_add_tasks(target):
        frappe.throw(
            _("You can only move it to a project you can add tasks to."),
            frappe.PermissionError,
        )
    if frappe.db.get_value("Project", target, "status") != "Open":
        frappe.throw(_("Pick an open project."))
    return target


def _move_to_project(doc, target: str) -> dict:
    """Point the task at `target`, dropping what only made sense in the old project."""
    phase = doc.custom_phase or ""
    keeps_phase = not phase or bool(
        frappe.db.exists("Task", {"project": target, "custom_phase": phase})
    )
    cleared = {
        "phase_cleared": "" if keeps_phase else phase,
        "dependency_cleared": doc.depends_on_task or "",
    }
    doc.project = target
    if not keeps_phase:
        doc.custom_phase = ""
    # a task only waits on tasks in its own project
    doc.depends_on_task = None
    return cleared


def _release_dependents(task: str) -> int:
    """Tasks left behind that waited on the moved one stop waiting on it."""
    table = frappe.qb.DocType("Task")
    dependents = (
        frappe.qb.from_(table)
        .select(table.name)
        .where(table.depends_on_task == task)
        .run(pluck=True)
    )
    for name in dependents:
        frappe.db.set_value("Task", name, "depends_on_task", None)
    return len(dependents)


def _join_target_team(target: str, assignees: list[str]) -> list[str]:
    """The assignees join the new project's team when the mover may add people
    (its managers and lead); otherwise the ones still outside it are returned."""
    outside = [u for u in assignees if not _is_on_team(target, u)]
    if not outside or not can_manage_project(target):
        return outside
    joined = [u for u in outside if _is_assignable(u)]
    for user in joined:
        _add_member_for_assignment(target, user)
    return [u for u in outside if u not in joined]


def _project_label(project: str) -> str:
    return frappe.db.get_value("Project", project, "project_name") or project


def _move_note(source: str, target_name: str, mover: str, moved: dict) -> str:
    note = _("Moved from {0} to {1} by {2}.").format(
        _project_label(source), target_name, mover
    )
    if moved["phase_cleared"]:
        note += " " + _("Phase {0} cleared: the new project has no such phase.").format(
            moved["phase_cleared"]
        )
    if moved["dependency_cleared"]:
        note += " " + _("It no longer waits on {0}.").format(
            moved["dependency_cleared"]
        )
    if moved["dependents_released"]:
        note += " " + _("{0} task(s) in the old project no longer wait on it.").format(
            moved["dependents_released"]
        )
    return note


@frappe.whitelist()
def get_project_dashboard(project: str):
    """Get aggregate stats and phase data for the PM dashboard.

    Built from the tasks the user can see, so members get stats for their own
    tasks and managers for the whole project.
    """
    project = _resolve_project(str(project))

    tasks = frappe.get_list(
        "Task",
        filters={"project": project},
        fields=[
            "name",
            "subject",
            "custom_category",
            "custom_phase",
            "status",
            "priority",
            "exp_end_date",
            "custom_estimated_hours",
            "custom_timer_start",
            "custom_timer_elapsed",
            "is_key",
            "hd_ticket",
            *TASK_HOLD_FIELDS,
            "is_milestone",
            "slip_count",
            "escalation_level",
            "depends_on_task",
            "_assign",
            "creation",
        ],
        order_by="custom_phase asc, subject asc",
    )

    today = frappe.utils.getdate(frappe.utils.today())

    stat_tasks = {
        key: [t.name for t in tasks if rule(t, today)]
        for key, rule in DASHBOARD_STAT_RULES.items()
    }
    total_tasks = len(tasks)
    completed = len(stat_tasks["completed"])
    progress_pct = round((completed / total_tasks * 100), 1) if total_tasks > 0 else 0

    # phases in order of their first task's creation
    phase_stats = {}
    for t in sorted(tasks, key=lambda t: t.creation):
        if not t.custom_phase:
            continue
        stats = phase_stats.setdefault(
            t.custom_phase, {"total_count": 0, "completed_count": 0}
        )
        stats["total_count"] += 1
        stats["completed_count"] += t.status == "Completed"

    phases = [
        {
            "name": phase,
            "phase_name": phase,
            "total_count": st["total_count"],
            "completed_count": st["completed_count"],
            "progress_pct": round(st["completed_count"] / st["total_count"] * 100, 1),
        }
        for phase, st in phase_stats.items()
    ]

    for t in tasks:
        t.pop("creation", None)

    milestones = sorted(
        (
            {
                "name": t.name,
                "subject": t.subject,
                "status": t.status,
                "due_date": t.exp_end_date,
                "slip_count": t.slip_count or 0,
                "is_overdue": _is_overdue(t, today),
            }
            for t in tasks
            if t.is_milestone
        ),
        key=lambda m: str(m["due_date"] or "9999-12-31"),
    )

    return {
        "phases": phases,
        "milestones": milestones,
        # the Checklist lists them person by person (its unphased and filtered lists)
        "tasks": by_person(_format_tasks(tasks)),
        # the task names behind each count, for the checklist's tile filter
        "stat_tasks": stat_tasks,
        "stats": {
            "total": total_tasks,
            **{key: len(names) for key, names in stat_tasks.items()},
            "blocked": len(stat_tasks["cancelled"]),
            "completion_pct": progress_pct,
        },
    }


@frappe.whitelist()
def get_phase_tasks(project: str, phase: str):
    """Get all tasks in a phase for the given project."""
    project = _resolve_project(str(project))
    phase = str(phase)
    tasks = frappe.get_list(
        "Task",
        filters={"project": project, "custom_phase": phase},
        fields=[
            "name",
            "subject",
            "custom_category",
            "custom_phase",
            "status",
            "priority",
            "exp_end_date",
            "custom_estimated_hours",
            # due today and past its estimate is overdue too (isOverdue in taskMeta.ts)
            "custom_timer_start",
            "custom_timer_elapsed",
            "is_key",
            "hd_ticket",
            *TASK_HOLD_FIELDS,
            "is_milestone",
            "slip_count",
            "escalation_level",
            "depends_on_task",
            "_assign",
            "content_post",
        ],
        order_by="subject asc",
    )
    # person by person, each one's by due date (subject breaks ties)
    return by_person(_format_tasks(tasks))


@frappe.whitelist()
def get_kanban_tasks(project: str | None = None):
    """Tasks grouped by status for the board: one project's, or without `project` the
    current user's own tasks across every project (the sidebar's Board)."""
    if project:
        filters = {"project": _resolve_project(str(project))}
        or_filters = None
    else:
        filters = {
            "name": assigned_to_filter("Task", frappe.session.user),
            "status": ("!=", "Template"),
        }
        # finished work stays a month, so the done columns don't grow forever
        month_ago = frappe.utils.add_days(frappe.utils.nowdate(), -30)
        or_filters = {
            "status": ("not in", ["Completed", "Cancelled"]),
            "modified": (">=", month_ago),
        }
    tasks = frappe.get_list(
        "Task",
        filters=filters,
        or_filters=or_filters,
        fields=[
            "name",
            "subject",
            "project",
            "custom_category",
            "custom_phase",
            "status",
            "priority",
            "exp_end_date",
            "custom_estimated_hours",
            "is_key",
            "hd_ticket",
            *TASK_HOLD_FIELDS,
            "is_milestone",
            "slip_count",
            "escalation_level",
            "depends_on_task",
            "_assign",
            "custom_timer_start",
            "custom_timer_elapsed",
            "custom_recurring_task",
            # a content post's task may be handed to anyone (TeammatePicker)
            "content_post",
            "completed_on",
            "modified",
            # hours over the estimate waiting: Approve opens the task to decide them
            "extra_hours",
            "extra_hours_reason",
            "extra_hours_by",
        ],
        # newest work on top of each column; Completed is re-sorted below
        order_by="creation desc",
    )

    # one query for the whole board; a card shows its most recently active open PR
    open_prs = get_pull_requests([t.name for t in tasks], open_only=True)
    media = attachment_counts([t.name for t in tasks])

    columns = {
        "Open": [],
        "Working": [],
        "Pending Review": [],
        ON_HOLD: [],
        "Completed": [],
        "Cancelled": [],
    }
    # across projects each card says which one it belongs to
    project_names = (
        {}
        if project
        else dict(
            frappe.get_all(
                "Project",
                filters={"name": ("in", list({t.project for t in tasks if t.project}))},
                fields=["name", "project_name"],
                as_list=True,
            )
        )
    )
    for t in add_assigners(_format_tasks(tasks)):
        t["project_name"] = project_names.get(t.get("project"))
        status = t.get("status") or "Open"
        if status not in columns:
            status = "Open"
        prs = open_prs.get(t["name"])
        columns[status].append(
            {
                **t,
                "pull_request": prs[0] if prs else None,
                "attachment_count": media.get(t["name"], 0),
            }
        )

    # last finished first; completed_on is only a date, so same-day ties go by last change
    columns["Completed"].sort(
        key=lambda t: (str(t.get("completed_on") or ""), str(t.get("modified"))),
        reverse=True,
    )
    # a project's board reads person by person: the work to do by due date, the
    # finished columns latest first within each person. My own board stays as it was.
    if project:
        for status, cards in columns.items():
            columns[status] = by_person(cards, by_due=status in ACTIVE_COLUMNS)

    return {"columns": columns}


@frappe.whitelist()
def get_my_day() -> dict:
    """The current user's hours today against the work day, for My board's progress bar."""
    return day_progress(frappe.session.user)


@frappe.whitelist()
def search_work(query: str, limit: int = 8) -> dict:
    """Tasks and projects whose title or ID contains `query`, for the ⌘K palette.
    Goes through frappe.get_list, so a person only finds what they may read."""
    query = (query or "").strip()
    if len(query) < 2:
        return {"tasks": [], "projects": []}
    limit = min(int(limit or 8), 20)
    like = f"%{query}%"
    tasks = frappe.get_list(
        "Task",
        filters={"status": ("!=", "Template")},
        or_filters={"subject": ("like", like), "name": ("like", like)},
        fields=["name", "subject", "status", "project", "modified"],
        order_by="modified desc",
        limit=limit,
    )
    projects = frappe.get_list(
        "Project",
        or_filters={"project_name": ("like", like), "name": ("like", like)},
        fields=["name", "project_name", "status", "modified"],
        order_by="modified desc",
        limit=limit,
    )
    project_names = dict(
        frappe.get_all(
            "Project",
            filters={"name": ("in", list({t.project for t in tasks if t.project}))},
            fields=["name", "project_name"],
            as_list=True,
        )
    )
    for t in tasks:
        t["project_name"] = project_names.get(t.project)
    return {"tasks": tasks, "projects": projects}


@frappe.whitelist()
def get_templates():
    """List all available implementation templates."""
    if not can_use_templates():
        frappe.throw(
            _("Project templates are for project managers and roles with them ticked."),
            frappe.PermissionError,
        )
    return frappe.get_list(
        "HD Task Template", fields=["name", "template_name", "industry", "description"]
    )


@frappe.whitelist()
def create_template(
    template_name: str,
    industry: str = "",
    description: str = "",
    tasks: str | list = "[]",
):
    """Create a new HD Task Template with tasks."""
    import json

    tasks_list = json.loads(str(tasks)) if isinstance(tasks, str) else tasks

    existing = frappe.db.exists("HD Task Template", {"template_name": template_name})
    if existing:
        frappe.throw(_("Template '{0}' already exists").format(template_name))

    doc = frappe.get_doc(
        {
            "doctype": "HD Task Template",
            "template_name": template_name,
            "industry": industry,
            "description": description,
            "tasks": [],
        }
    )
    for t in tasks_list:
        doc.append(
            "tasks",
            {
                "task_name": t.get("task_name", ""),
                "phase_name": t.get("phase_name", ""),
                "category": t.get("category", "Functional"),
                "default_priority": t.get("default_priority", "Medium"),
                "estimated_hours": t.get("estimated_hours", 0),
            },
        )
    doc.insert()
    return {"name": doc.name, "template_name": doc.template_name}


@frappe.whitelist()
def get_template(template: str):
    """Get a single template with all tasks."""
    doc = frappe.get_doc("HD Task Template", str(template))
    doc.check_permission("read")
    return {
        "name": doc.name,
        "template_name": doc.template_name,
        "industry": doc.industry or "",
        "description": doc.description or "",
        "tasks": [
            {
                "task_name": t.task_name,
                "phase_name": t.phase_name or "",
                "category": t.category,
                "default_priority": t.default_priority,
                "estimated_hours": t.estimated_hours,
                "sort_order": t.sort_order,
            }
            for t in doc.tasks
        ],
    }


@frappe.whitelist()
def update_template(
    template: str,
    template_name: str,
    industry: str = "",
    description: str = "",
    tasks: str | list = "[]",
):
    """Update an existing HD Task Template."""
    import json

    tasks_list = json.loads(str(tasks)) if isinstance(tasks, str) else tasks
    doc = frappe.get_doc("HD Task Template", str(template))
    doc.template_name = template_name
    doc.industry = industry
    doc.description = description
    doc.tasks = []
    for t in tasks_list:
        doc.append(
            "tasks",
            {
                "task_name": t.get("task_name", ""),
                "phase_name": t.get("phase_name", ""),
                "category": t.get("category", "Functional"),
                "default_priority": t.get("default_priority", "Medium"),
                "estimated_hours": t.get("estimated_hours", 0),
            },
        )
    doc.save()
    return {"name": doc.name, "template_name": doc.template_name}


@frappe.whitelist()
def get_project_detail(project: str):
    """Get ERPNext project details."""
    project = _resolve_project(str(project))
    doc = frappe.get_doc("Project", project)
    return {
        "name": doc.name,
        "project_name": doc.project_name,
        "customer": doc.customer,
        "status": doc.status,
        "priority": doc.priority,
        "expected_start_date": (
            str(doc.expected_start_date) if doc.expected_start_date else None
        ),
        "expected_end_date": (
            str(doc.expected_end_date) if doc.expected_end_date else None
        ),
        "users": (
            [
                {"user": u.user, "full_name": u.full_name, "role": u.custom_role}
                for u in doc.users
            ]
            if doc.users
            else []
        ),
        "can_manage": can_manage_project(doc.name),
        # runs the tasks (plan, review, edit, reassign) without managing the project
        "can_coordinate": can_coordinate_project(doc.name),
        # gives tasks to people outside the team, which adds them to it
        "can_bring_in_people": can_bring_in_people(doc.name),
        # approves or declines hours over a task's estimate (docs/extra-hours.md)
        "can_decide_extra_hours": can_decide_extra_hours(doc.name),
        # False: the project's task pages show only the viewer's own tasks
        "sees_all_tasks": sees_all_tasks(doc.name),
        "can_add_tasks": can_add_tasks(doc.name),
        "can_change_lead": is_project_owner(doc.name),
        # shows the Credentials tab (docs/client-credentials.md)
        "can_handle_credentials": can_handle_credentials(doc.name),
        # shows the Access tab; passwords there need can_handle_project_access
        "can_see_project_access": can_see_project_access(doc.name),
        "project_lead": doc.project_lead,
        "project_lead_name": (
            frappe.db.get_value("User", doc.project_lead, "full_name")
            if doc.project_lead
            else None
        ),
        "review_before_done": bool(doc.review_before_done),
        "project_type": doc.project_type,
        "department": doc.custom_department,
        "amc_status": doc.amc_status,
        "ongoing": bool(doc.ongoing),
        "exclude_from_reports": bool(doc.exclude_from_reports),
        "delivery": {f: str(doc.get(f)) if doc.get(f) else "" for f in DELIVERY_DATES},
        "file_count": file_counts([doc.name]).get(doc.name, 0),
        # the sales lead it was made from (an implementation plan's project)
        "crm_lead": doc.get("custom_crm_lead"),
    }


@frappe.whitelist()
def get_users() -> list[dict]:
    """People who can be on a project or get a task: active agents whose account is enabled."""
    agent = frappe.qb.DocType("HD Agent")
    user = frappe.qb.DocType("User")
    return (
        frappe.qb.from_(agent)
        .join(user)
        .on(agent.user == user.name)
        .select(user.name, user.full_name, user.email, user.user_image)
        .where((agent.is_active == 1) & (user.enabled == 1))
        .orderby(user.full_name)
        .run(as_dict=True)
    )


def _is_assignable(user: str) -> bool:
    return bool(
        frappe.db.exists("HD Agent", {"user": user, "is_active": 1})
        and frappe.db.get_value("User", user, "enabled")
    )


@frappe.whitelist()
def get_projects():
    """List projects visible to the current user."""
    projects = frappe.get_list(
        "Project",
        fields=[
            "name",
            "project_name",
            "customer",
            "status",
            "expected_start_date",
            "expected_end_date",
            "priority",
            "project_lead",
            "custom_department as department",
        ],
    )
    lead_names = dict(
        frappe.get_all(
            "User",
            filters={
                "name": ("in", [p.project_lead for p in projects if p.project_lead])
            },
            fields=["name", "full_name"],
            as_list=True,
        )
    )
    files = file_counts([p.name for p in projects])
    for p in projects:
        p["file_count"] = files.get(p.name, 0)
        p["can_manage"] = can_manage_project(p["name"])
        p["can_add_tasks"] = can_add_tasks(p["name"])
        p["can_edit"] = is_project_owner(p["name"])
        p["project_lead_name"] = lead_names.get(p.project_lead)
    return projects


@frappe.whitelist(methods=["POST"])
def record_project_view(project: str) -> None:
    """Remember that the user opened a project, for Recent projects.

    Kept in Frappe's View Log (one row per person and project, its `modified`
    the last visit), so it follows the user across devices; only the latest
    RECENT_PROJECTS are kept.
    """
    project = _resolve_project(str(project))
    user = frappe.session.user
    existing = frappe.db.get_value(
        "View Log",
        {"viewed_by": user, "reference_doctype": "Project", "reference_name": project},
    )
    if existing:
        frappe.db.set_value(
            "View Log", existing, "modified", frappe.utils.now(), update_modified=False
        )
    else:
        frappe.get_doc(
            {
                "doctype": "View Log",
                "viewed_by": user,
                "reference_doctype": "Project",
                "reference_name": project,
            }
        ).insert(ignore_permissions=True)
    _trim_recent_projects(user)


def _recent_project_logs(user: str) -> list:
    log = frappe.qb.DocType("View Log")
    return (
        frappe.qb.from_(log)
        .select(log.name, log.reference_name)
        .where((log.viewed_by == user) & (log.reference_doctype == "Project"))
        .orderby(log.modified, order=Order.desc)
        .run(as_dict=True)
    )


def _trim_recent_projects(user: str):
    old = [row.name for row in _recent_project_logs(user)[RECENT_PROJECTS:]]
    if old:
        frappe.db.delete("View Log", {"name": ("in", old)})


@frappe.whitelist()
def get_recent_projects() -> list[dict]:
    """The projects the user opened lately, newest first: only those they can
    still read, so deleted projects and ones they left drop out."""
    names = list(
        dict.fromkeys(
            row.reference_name
            for row in _recent_project_logs(frappe.session.user)[:RECENT_PROJECTS]
        )
    )
    if not names:
        return []
    projects = {
        p.name: p
        for p in frappe.get_list(
            "Project",
            filters={"name": ("in", names)},
            fields=["name", "project_name", "customer", "status"],
            limit_page_length=RECENT_PROJECTS,
        )
    }
    return [projects[name] for name in names if name in projects]


@frappe.whitelist()
def update_project(
    project: str,
    project_name: str,
    customer: str | None = None,
    expected_start_date: str | None = None,
    expected_end_date: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    members: str | list | None = None,
    project_lead: str | None = None,
    review_before_done: bool | None = None,
    project_type: str | None = None,
    department: str | None = None,
    amc_status: str | None = None,
    ongoing: bool | None = None,
    exclude_from_reports: bool | None = None,
    delivery: str | dict | None = None,
):
    """Edit a project's details, members and lead. Project owners only.

    Leaving `department`, `amc_status`, `ongoing` or `exclude_from_reports` out keeps it;
    an empty one clears it. `delivery` is {field: date} for any of DELIVERY_DATES.
    """
    project = _resolve_project(str(project))
    if not is_project_owner(project):
        frappe.throw(
            _("Only the project's manager can edit it."), frappe.PermissionError
        )

    project_name = (project_name or "").strip()
    if not project_name:
        frappe.throw(_("Project name is required"))
    clash = frappe.db.get_value(
        "Project", {"project_name": project_name, "name": ("!=", project)}, "name"
    )
    if clash:
        frappe.throw(_("Another project already has this name: {0}").format(clash))

    doc = frappe.get_doc("Project", project)
    doc.project_name = project_name
    doc.customer = customer or None
    doc.expected_start_date = expected_start_date or None
    doc.expected_end_date = expected_end_date or None
    if status:
        doc.status = status
    if priority:
        doc.priority = priority
    if review_before_done is not None:
        doc.review_before_done = 1 if review_before_done else 0
    if project_type is not None:
        doc.project_type = project_type or None
    if department is not None:
        doc.custom_department = _pick_department(department)
    if amc_status is not None:
        doc.amc_status = amc_status or None
    if ongoing is not None:
        doc.ongoing = cint(ongoing)
    if exclude_from_reports is not None:
        doc.exclude_from_reports = cint(exclude_from_reports)
    if delivery is not None:
        dates = frappe.parse_json(delivery)
        doc.update({f: dates[f] or None for f in DELIVERY_DATES if f in dates})

    if members is not None:
        members_list = json.loads(members) if isinstance(members, str) else members
        doc.set("users", [])
        for m in members_list or []:
            if m.get("user"):
                doc.append(
                    "users",
                    {"user": m["user"], "custom_role": m.get("custom_role") or ""},
                )
        # an editing manager stays on the project (admins manage without being members)
        me = frappe.session.user
        if not is_tasky_admin(me) and me not in [u.user for u in doc.users]:
            doc.append("users", {"user": me, "custom_role": MANAGER_PROJECT_ROLE})

    lead = (project_lead or "").strip() or None
    if lead and lead not in [u.user for u in doc.users]:
        doc.append("users", {"user": lead, "custom_role": "Developer"})
    if lead != doc.project_lead:
        _change_lead(doc, lead)
    else:
        doc.save()
    return {"name": doc.name, "project_name": doc.project_name}


@frappe.whitelist()
def set_project_lead(project: str, user: str | None = None):
    """Make a project member the project lead (or clear it). Project owners only."""
    project = _resolve_project(str(project))
    if not is_project_owner(project):
        frappe.throw(
            _("Only the project's manager can change its lead."), frappe.PermissionError
        )
    doc = frappe.get_doc("Project", project)
    user = (user or "").strip() or None
    if user and user not in [u.user for u in doc.users]:
        frappe.throw(
            _("{0} is not a member of this project. Add them first.").format(user)
        )
    _change_lead(doc, user)
    return {"project_lead": doc.project_lead}


@frappe.whitelist()
def rotate_project_lead(project: str):
    """Hand the lead to the next developer in the member list, wrapping around."""
    project = _resolve_project(str(project))
    if not is_project_owner(project):
        frappe.throw(
            _("Only the project's manager can change its lead."), frappe.PermissionError
        )
    doc = frappe.get_doc("Project", project)
    candidates = [u.user for u in doc.users if u.custom_role in LEAD_ROTATION_ROLES]
    if not candidates:
        frappe.throw(_("Add developers to the project to rotate the lead among them."))
    current = (
        candidates.index(doc.project_lead) if doc.project_lead in candidates else -1
    )
    _change_lead(doc, candidates[(current + 1) % len(candidates)])
    return {"project_lead": doc.project_lead}


def _change_lead(doc, user):
    previous = doc.project_lead
    if previous == user:
        return
    doc.project_lead = user
    doc.save()
    name = lambda u: frappe.db.get_value("User", u, "full_name") or u  # noqa: E731
    doc.add_comment(
        "Info",
        _("Project lead changed from {0} to {1}").format(
            name(previous) if previous else _("nobody"),
            name(user) if user else _("nobody"),
        ),
    )


# === Timer ===


@frappe.whitelist(methods=["POST"])
def start_timer(task: str):
    """Resume the paused timer of a task in progress.

    Only this task's timer, and only when asked: pausing (stop_timer) keeps the
    task in Working with its time banked, and nothing else starts it again. The
    person's other running timers keep running, and outside work hours it is
    refused.
    """
    task_id = str(task)
    frappe.has_permission("Task", "write", task_id, throw=True)
    status, running = frappe.db.get_value(
        "Task", task_id, ["status", "custom_timer_start"]
    )
    if status != "Working":
        frappe.throw(_("Start the task first; its timer runs while it's in progress."))
    if not running:
        begin_timer(task_id, frappe.session.user)
        notify_task_list(task_id)
    return {"ok": 1}


@frappe.whitelist(methods=["POST"])
def stop_timer(task: str):
    """Pause the timer: bank the time so far; the task stays in progress."""
    task_id = str(task)
    frappe.has_permission("Task", "write", task_id, throw=True)
    timer_start = frappe.db.get_value("Task", task_id, "custom_timer_start")
    if not timer_start:
        return {"elapsed": 0}
    elapsed = pause_timer(task_id)
    notify_task_list(task_id)
    return {"elapsed": round(elapsed, 2)}


@frappe.whitelist()
def move_task(task: str, new_status: str):
    """Move a task column — update timer, status, elapsed. No doc.save() to prevent deadlock."""
    task_id = str(task)
    frappe.has_permission("Task", "write", task_id, throw=True)
    old_status = frappe.db.get_value("Task", task_id, "status")
    elapsed_paused = frappe.db.get_value("Task", task_id, "custom_timer_elapsed") or 0
    timer_start = frappe.db.get_value("Task", task_id, "custom_timer_start")
    actual = frappe.db.get_value("Task", task_id, "custom_actual_hours") or 0
    elapsed_this_move = 0

    if old_status == new_status:
        return {"status": old_status, "elapsed": 0}
    _reject_completion_without_time(new_status)
    if _changes_hold(task_id, new_status):
        return {"status": _save_status(task_id, new_status), "elapsed": 0}

    # Leaving Working: accumulate elapsed from running timer
    if old_status == "Working" and timer_start:
        # only Open and Pending Review bank the stretch for completion (below); cancelling
        # drops it from what completion offers, as before, but it's kept for the record
        elapsed_this_move = record_session(
            task_id,
            timer_start,
            settled=new_status not in ("Open", "Pending Review"),
        )
        frappe.db.set_value(
            "Task", task_id, {"custom_timer_start": None, "custom_timer_user": None}
        )
        frappe.db.set_value(
            "Task", task_id, "custom_actual_hours", actual + round(elapsed_this_move, 2)
        )

        # Pausing to Open or PendingReview: save elapsed so timer resumes
        if new_status in ("Open", "Pending Review"):
            frappe.db.set_value(
                "Task",
                task_id,
                "custom_timer_elapsed",
                (elapsed_paused or 0) + round(elapsed_this_move, 2),
            )

    # Entering Working: start timer (fresh or resume)
    # (outside work hours the task goes in progress with its timer paused)
    if new_status == "Working":
        begin_timer(task_id, frappe.session.user, strict=False)

    # the controller checks dependencies, review and ticket hand-back
    status = _save_status(task_id, new_status)
    return {"status": status, "elapsed": round(elapsed_this_move, 2)}


@frappe.whitelist()
def get_timer(task: str):
    """Get current timer state for a task."""
    doc = frappe.get_doc("Task", str(task))
    doc.check_permission("read")
    if not doc.custom_timer_start:
        return {"running": False, "elapsed": 0, "timer_start": None}
    elapsed = counted_hours(doc.custom_timer_start)
    return {
        "running": True,
        "elapsed": round(elapsed, 2),
        "timer_start": str(doc.custom_timer_start),
    }


def notify_task_list(task: str):
    """Frappe's `list_update` for a Task changed without a save (its timer, its
    assignment), as a save sends it: open In progress and Overview pages reload.
    Sent once per request after the commit, and the pages debounce it."""
    frappe.publish_realtime(
        "list_update",
        {"doctype": "Task", "name": task, "user": frappe.session.user},
        # the doctype's room: only sockets allowed to read Task joined it
        doctype="Task",
        after_commit=True,
    )


def notify_task_assignment(doc, method=None):
    """ToDo hook: an assignment given, handed over or removed changes the task's
    `_assign` without saving the task."""
    if doc.reference_type == "Task" and doc.reference_name:
        notify_task_list(doc.reference_name)


@frappe.whitelist()
def get_my_timesheets(
    limit: int = 20,
    team: bool = False,
    agent: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    project: str | None = None,
):
    """My timesheets with project info; `team` shows everyone's that a lead or manager may see.

    `agent` narrows the team view to one person; `from_date` / `to_date` to when it was
    logged; `project` to the timesheets with time on that project.
    """
    # get_list applies the timesheet permission rules: a lead sees the
    # timesheets on their projects, admins see all
    timesheets = frappe.get_list(
        "Timesheet",
        filters=_timesheet_filters(team, agent, from_date, to_date, project),
        fields=[
            "name",
            "title",
            "status",
            "total_hours",
            "creation",
            "modified",
            "owner",
        ],
        order_by="modified desc",
        limit_page_length=frappe.utils.cint(limit) or 20,
        # a date filter joins the time logs; one row per timesheet
        distinct=True,
    )
    names = {}
    for ts in timesheets:
        projects = frappe.db.sql(
            """
            SELECT DISTINCT td.project
            FROM `tabTimesheet Detail` td
            WHERE td.parent = %s AND td.project IS NOT NULL AND td.project != ''
            LIMIT 3
        """,
            ts["name"],
            as_dict=True,
        )
        ts["projects"] = [p["project"] for p in projects]
        if ts["projects"]:
            proj_name = frappe.db.get_value(
                "Project", ts["projects"][0], "project_name"
            )
            ts["project_name"] = proj_name
        if ts.owner not in names:
            names[ts.owner] = _full_name(ts.owner)
        ts["owner_name"] = names[ts.owner]
    return timesheets


@frappe.whitelist()
def get_timesheet_agents() -> list[dict]:
    """The active people with a timesheet the lead or manager may see, for the team filter."""
    _timesheet_filters(team=True)
    owners = frappe.get_list(
        "Timesheet", fields=["owner"], distinct=True, limit_page_length=0
    )
    people = [
        {"user": o.user, "full_name": _full_name(o.user)}
        for o in only_active([frappe._dict(user=o.owner) for o in owners])
    ]
    return sorted(people, key=lambda p: p["full_name"].lower())


@frappe.whitelist()
def export_timesheets(
    file_format: str = "xlsx",
    view: bool = False,
    team: bool = False,
    agent: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    project: str | None = None,
):
    """The time logs on screen as a report, person by person with their totals and the
    total hours: an Excel workbook (`xlsx`) or a PDF (`pdf`), shown in the browser when
    `view` is set. Same filters and permission rules as the list."""
    from helpdesk.tasky import timesheet_report

    timesheet_report.send(
        file_format,
        frappe.utils.cint(view),
        team,
        agent,
        from_date,
        to_date,
        project,
    )


@frappe.whitelist()
def get_timesheet_summary(
    team: bool = False,
    agent: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    project: str | None = None,
) -> dict:
    """Hours in the time logs on screen: in total, by person and by project.

    Counts each time log in the chosen dates, not each timesheet's total, so a
    timesheet spanning several projects or days splits correctly.
    """
    sheets = _visible_timesheets(
        team, agent, from_date, to_date, ["name", "owner"], project
    )
    rows = (
        frappe.get_all(
            "Timesheet Detail",
            filters=_time_log_filters(sheets, from_date, to_date, project),
            fields=["parent", "project", aggregate("sum", "hours", "hours")],
            group_by="parent, project",
        )
        if sheets
        else []
    )
    by_person, by_project = {}, {}
    for row in rows:
        hours = frappe.utils.flt(row.hours)
        owner = sheets[row.parent].owner
        by_person[owner] = by_person.get(owner, 0) + hours
        by_project[row.project or ""] = by_project.get(row.project or "", 0) + hours
    project_names = _names_of("Project", "project_name", set(by_project))
    people = [
        {"user": user, "full_name": _full_name(user), "hours": round(hours, 2)}
        for user, hours in by_person.items()
    ]
    projects = [
        {
            "project": project or None,
            "project_name": project_names.get(project) if project else None,
            "hours": round(hours, 2),
        }
        for project, hours in by_project.items()
    ]
    return {
        "hours": round(sum(by_person.values()), 2),
        "people": sorted(people, key=lambda p: (-p["hours"], p["full_name"].lower())),
        "projects": sorted(projects, key=lambda p: (-p["hours"], p["project"] or "")),
    }


# the By day view reads every log in the period; keep the period and the page small
TIMESHEET_DAYS_MAX_RANGE = 62
TIMESHEET_DAYS_MAX_LOGS = 2000


@frappe.whitelist()
def get_timesheet_days(
    from_date: str,
    to_date: str,
    team: bool = False,
    agent: str | None = None,
    project: str | None = None,
) -> dict:
    """The time logs in the chosen dates, person by person and day by day, with the
    project, task, hours and work notes of each: a log of the work, not a scorecard.

    People come in name order and days in date order; only days with time logged appear.
    The same permission rules as the list apply (`_timesheet_filters`, then
    `timesheet_query` through get_list). More than `TIMESHEET_DAYS_MAX_LOGS` logs
    returns `too_many` instead of a partial picture.
    """
    start, end = frappe.utils.getdate(from_date), frappe.utils.getdate(to_date)
    if end < start:
        frappe.throw(_("The From date must be on or before the To date."))
    if frappe.utils.date_diff(end, start) >= TIMESHEET_DAYS_MAX_RANGE:
        frappe.throw(
            _("Pick up to {0} days at a time.").format(TIMESHEET_DAYS_MAX_RANGE)
        )
    period = {"from_date": str(start), "to_date": str(end)}
    sheets = _visible_timesheets(
        team, agent, from_date, to_date, ["name", "owner"], project
    )
    logs = (
        frappe.get_all(
            "Timesheet Detail",
            filters=_time_log_filters(sheets, from_date, to_date, project),
            fields=["parent", "from_time", "hours", "project", "task", "description"],
            order_by="from_time asc",
            limit_page_length=TIMESHEET_DAYS_MAX_LOGS + 1,
        )
        if sheets
        else []
    )
    if len(logs) > TIMESHEET_DAYS_MAX_LOGS:
        return {**period, "too_many": True, "hours": None, "people": []}

    days_by_person = {}
    for log in logs:
        owner = sheets[log.parent].owner
        day = str(frappe.utils.getdate(log.from_time))
        entries = days_by_person.setdefault(owner, {}).setdefault(day, {})
        entry = entries.setdefault(
            (log.project or "", log.task or ""),
            {"project": log.project, "task": log.task, "hours": 0, "notes": []},
        )
        entry["hours"] += frappe.utils.flt(log.hours)
        note = _plain_note(log.description)
        if note and note not in entry["notes"]:
            entry["notes"].append(note)

    projects = _names_of("Project", "project_name", {log.project for log in logs})
    tasks = _names_of("Task", "subject", {log.task for log in logs})
    names = user_full_names(set(days_by_person))
    people = []
    for user, days in days_by_person.items():
        person_days = []
        for day in sorted(days):
            entries = list(days[day].values())
            for entry in entries:
                entry["hours"] = round(entry["hours"], 2)
                entry["project_name"] = projects.get(entry["project"])
                entry["task_subject"] = tasks.get(entry["task"])
            person_days.append(
                {
                    "date": day,
                    "hours": round(sum(e["hours"] for e in entries), 2),
                    "entries": entries,
                }
            )
        people.append(
            {
                "user": user,
                "full_name": names.get(user, user),
                "hours": round(sum(d["hours"] for d in person_days), 2),
                "days": person_days,
            }
        )
    people.sort(key=lambda p: p["full_name"].lower())
    return {
        **period,
        "too_many": False,
        "hours": round(sum(p["hours"] for p in people), 2),
        "people": people,
    }


def _visible_timesheets(
    team, agent, from_date, to_date, fields: list, project=None
) -> dict:
    """Every timesheet the viewer may see under the filters, by name."""
    return {
        ts.name: ts
        for ts in frappe.get_list(
            "Timesheet",
            filters=_timesheet_filters(team, agent, from_date, to_date, project),
            fields=fields,
            limit_page_length=0,
            distinct=True,
        )
    }


def _time_log_filters(sheets: dict, from_date=None, to_date=None, project=None) -> dict:
    """Only the time logs in the chosen dates (and project), from timesheets the viewer
    may see. A cancelled timesheet's logs are cancelled too and never count."""
    filters = {
        "parent": ["in", list(sheets)],
        "parenttype": "Timesheet",
        "docstatus": ["!=", 2],
    }
    log_range = _log_date_range(from_date, to_date)
    if log_range:
        filters["from_time"] = log_range
    if project:
        filters["project"] = project
    return filters


def _timesheet_filters(
    team=False, agent=None, from_date=None, to_date=None, project=None
) -> list:
    """Filters for the timesheets list; only leads and managers see the team's."""
    from helpdesk.api.work import can_see_overview

    team = frappe.utils.cint(team)
    if team and not can_see_overview():
        frappe.throw(
            _("Only project leads and managers can see the team's timesheets."),
            frappe.PermissionError,
        )
    filters = []
    if not team:
        filters.append(["Timesheet", "owner", "=", frappe.session.user])
    elif agent:
        filters.append(["Timesheet", "owner", "=", agent])
    log_range = _log_date_range(from_date, to_date)
    if log_range:
        # the day the work was done, not when the timesheet was saved
        filters.append(["Timesheet Detail", "from_time", *log_range])
    if project:
        filters.append(["Timesheet Detail", "project", "=", project])
    return filters


def _plain_note(text: str | None) -> str:
    """A time log's work note as plain text: its html tags dropped, entities decoded."""
    import html

    return html.unescape(frappe.utils.strip_html(text or "")).strip()


def _log_date_range(from_date=None, to_date=None) -> list | None:
    """A [operator, value] filter on a time log's start for the chosen dates."""
    start = f"{frappe.utils.getdate(from_date)} 00:00:00" if from_date else None
    end = f"{frappe.utils.getdate(to_date)} 23:59:59" if to_date else None
    if start and end:
        return ["between", [start, end]]
    if start:
        return [">=", start]
    if end:
        return ["<=", end]
    return None


def _names_of(doctype: str, field: str, names: set) -> dict:
    names = [n for n in names if n]
    if not names:
        return {}
    return dict(
        frappe.get_all(
            doctype,
            filters={"name": ["in", names]},
            fields=["name", field],
            as_list=True,
        )
    )


@frappe.whitelist()
def get_project_tasks(project: str):
    """Get all active tasks in a project for dropdown."""
    project = _resolve_project(str(project))
    return frappe.get_list(
        "Task",
        filters={"project": project, "status": ("not in", ["Completed", "Cancelled"])},
        fields=["name", "subject"],
        order_by="subject asc",
    )


@frappe.whitelist()
def get_manual_log_days() -> dict:
    """The days the Log time dialog takes and the hours left on each (`manual_log_days`)."""
    return manual_log_days(frappe.session.user)


@frappe.whitelist()
def create_timesheet(
    title: str,
    project: str | None = None,
    task: str | None = None,
    hours: float | str = 0,
    notes: str = "",
    billable: bool | int | str = True,
    date: str | None = None,
):
    """Manually create a timesheet for work done on `date` (today without one), within the
    day's limit (`check_manual_log`). Non-billable time doesn't use up a customer's support
    hours."""
    if task:
        frappe.has_permission("Task", "read", task, throw=True)
    if project:
        _resolve_project(str(project))
    hours = round(frappe.utils.flt(hours), 2)
    if not hours > 0:
        frappe.throw(_("Enter the hours you worked."))
    today = frappe.utils.getdate()
    created = task and frappe.utils.getdate(
        frappe.db.get_value("Task", task, "creation")
    )
    day = _worked_day(date, created) if date else today
    check_manual_log(frappe.session.user, day, hours)
    employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")
    ts = frappe.get_doc(
        {
            "doctype": "Timesheet",
            "title": title,
            "employee": employee,
            "time_logs": [
                {
                    "task": task,
                    "project": project,
                    "from_time": _day_start(task, day, hours, today),
                    "hours": hours,
                    "description": notes,
                    "custom_billable": int(frappe.utils.sbool(billable)),
                }
            ],
        }
    )
    ts.flags.ignore_mandatory = True
    ts.insert()
    try:
        ts.submit()
    except Exception:  # noqa: BLE001 - keep the draft timesheet, but say why it wasn't submitted
        frappe.log_error(
            title=f"Timesheet submit failed for {ts.name}",
            message=frappe.get_traceback(),
        )
    return {
        "name": ts.name,
        "title": title,
        "total_hours": hours,
        "status": ts.status,
    }
