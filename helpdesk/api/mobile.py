"""The TBO Smart app's API (v1): a thin layer over the hub's own functions.

Every method calls the function the web pages use (My Work, Home, tasky, tickets,
project files, follow-ups, the team views and the Scoreboard) and reshapes its
answer into the stable shapes in docs/tbo-smart-api.md; no rule is decided here
that the web decides elsewhere, so the app and the web never disagree. The same
permission checks apply: lists go through `frappe.get_list` (or the reused
function), single records are checked, and writes are POST only.

Responses are {"v": 1, "data": …}; lists add `next_cursor` and `has_more`
(pass `cursor` back for the next page). A breaking change gets a new module and
a new `v`, never a changed shape here.
"""

import html

import frappe
from frappe import _
from frappe.permissions import AUTOMATIC_ROLES
from frappe.query_builder.functions import Count
from frappe.rate_limiter import rate_limit
from frappe.utils import (
    cint,
    escape_html,
    flt,
    get_datetime,
    get_fullname,
    getdate,
    now_datetime,
    nowdate,
)

from helpdesk import competition
from helpdesk import divisions as div
from helpdesk import follow_ups, standup, task_activity
from helpdesk import team_dashboard as td
from helpdesk import team_insights
from helpdesk.api import content_tasks, home, in_progress, project_files
from helpdesk.api.content_board import user_full_names
from helpdesk.api.doc import remove_assignments
from helpdesk.api.follow_ups import check_admin
from helpdesk.api.repeat_issues import get_repeat_issues as repeat_issues_view
from helpdesk.api.team_dashboard import anchor_day, check_period, get_team_dashboard
from helpdesk.api.ticket import assign_ticket_to_agent
from helpdesk.api.work import (
    ON_HOLD,
    OPEN_TASK_FILTER,
    PENDING_REVIEW,
    TIMER_FIELDS,
    _assignees,
    can_see_overview,
    get_my_work,
    get_project_portfolio,
    get_team_workload,
    is_task_overdue,
    sla_due_soon,
)
from helpdesk.chat_messages import support_only
from helpdesk.content_team import can_work_tickets, in_content_team
from helpdesk.helpdesk.doctype.hd_notification.utils import clear
from helpdesk.helpdesk.doctype.hd_project_file.hd_project_file import SUPERSEDED
from helpdesk.helpdesk.doctype.hd_ticket.api import get_comments, get_communications
from helpdesk.tasky import api as tasky
from helpdesk.tasky.permissions import (
    can_coordinate_project,
    can_manage_project,
    can_manage_team,
    departments_headed,
    get_coordinated_projects,
    get_led_projects,
    get_managed_projects,
    get_project_team,
    is_tasky_admin,
)
from helpdesk.utils import (
    agent_only,
    assigned_names_query,
    assigned_to_filter,
    get_agents_team,
)
from helpdesk.work_calendar import leave_today
from helpdesk.work_reminders import notify_users

API_VERSION = 1
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
DEVICE = "HD Mobile Device"
PLATFORMS = ("ios", "android")
MAX_TOKEN_LENGTH = 255
MAX_NUDGE_LENGTH = 500
OPEN_TICKET_CATEGORIES = ["Open", "Paused"]
TICKET_VIEWS = ("mine", "unassigned", "team", "all-open")
NUDGE_DOCTYPES = ("Task", "HD Ticket")
MAX_BOARD_LIMIT = 50
MAX_FOCUS = 3
TREND_PERIODS = 8
# Home's sections the focus list takes tasks from, in order; held and in-review
# work waits on someone else
FOCUS_SECTIONS = ("close_first", "in_progress", "coming_up", "no_date")
# per IP address (an office shares one), per minute
REPLY_RATE_LIMIT = 60
DEVICE_RATE_LIMIT = 30
RATE_WINDOW_SECONDS = 60
TICKET_FIELDS = [
    "name",
    "subject",
    "customer",
    "contact",
    "raised_by",
    "priority",
    "status",
    "status_category",
    "agent_group",
    "response_by",
    "first_responded_on",
    "resolution_by",
    "creation",
    "_assign",
    "custom_escalation_level",
]
# the hub's task activity kinds, grouped into the app's five
ACTIVITY_KINDS = {
    "created": "status",
    "status": "status",
    "due": "status",
    "estimate": "status",
    "assigned": "assign",
    "unassigned": "assign",
    "note": "comment",
    "comment": "comment",
    "time": "time",
}
# where the app opens a document
APP_ROUTES = {
    "Task": "/task/{0}",
    "HD Ticket": "/ticket/{0}",
    "Project": "/project/{0}",
}


# --- envelope and paging -----------------------------------------------------


def _one(data) -> dict:
    return {"v": API_VERSION, "data": data}


def _page_args(cursor, limit) -> tuple[int, int]:
    start = max(cint(cursor), 0)
    limit = min(max(cint(limit) or DEFAULT_LIMIT, 1), MAX_LIMIT)
    return start, limit


def _paged(items: list, cursor, limit) -> dict:
    """One page of an already ordered list."""
    start, limit = _page_args(cursor, limit)
    has_more = len(items) > start + limit
    return {
        "v": API_VERSION,
        "data": items[start : start + limit],
        "next_cursor": start + limit if has_more else None,
        "has_more": has_more,
    }


def app_route(doctype: str | None, name) -> str | None:
    """The app screen that shows a document, or None when the app has none."""
    pattern = APP_ROUTES.get(doctype or "")
    return pattern.format(name) if pattern and name else None


def _person(user: str | None, names: dict | None = None) -> dict | None:
    if not user:
        return None
    full_name = (names or {}).get(user) if names is not None else get_fullname(user)
    return {"user": user, "full_name": full_name or user}


# --- me and home ---------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_me() -> dict:
    """Who is signed in and which parts of the app they may open."""
    return _one(_me())


@frappe.whitelist()
@agent_only
def get_home() -> dict:
    """The home screen's counts (HomeCounts)."""
    items = get_my_work()["items"]
    return _one(_counts(items, home.build_day(items)))


@frappe.whitelist()
@agent_only
def get_home_bundle() -> dict:
    """Everything the app shows at launch in one request: me, the home counts and the
    first page of the user's tasks. The action plan follows as its own request
    (get_action_plan), because writing it may take the AI a few seconds."""
    items = get_my_work()["items"]
    tasks = _task_rows([i for i in items if i["kind"] == "task"])
    return _one(
        {
            "me": _me(),
            "counts": _counts(items, home.build_day(items)),
            "tasks": _paged(tasks, 0, DEFAULT_LIMIT),
        }
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def get_action_plan(refresh: bool = False) -> dict:
    """Today's plan (helpdesk.api.home.get_action_plan), each step with the app
    screen it opens. POST like the web call, since it may ask the AI."""
    plan = home.get_action_plan(refresh=refresh)
    return _one(
        {
            "steps": [
                {
                    "id": f"s{index}",
                    "text": step["text"],
                    "detail": "",
                    "route": app_route("Task", step.get("task")),
                }
                for index, step in enumerate(plan["steps"], start=1)
            ],
            "generated_at": plan.get("generated_at"),
            "source": plan.get("source"),
            "stale": bool(plan.get("stale")),
            "reason": plan.get("reason"),
        }
    )


def _me() -> dict:
    user = frappe.session.user
    info = frappe.db.get_value("User", user, ["full_name", "user_image"], as_dict=True)
    manager = can_see_overview(user)
    return {
        "user": user,
        "full_name": (info and info.full_name) or user,
        "image": info and info.user_image,
        "roles": sorted(set(frappe.get_roles(user)) - set(AUTOMATIC_ROLES)),
        "is_agent": True,
        "is_manager": manager,
        "can": {
            "team": manager,
            "projects_health": manager,
            "sla_summary": manager,
            "escalations": is_tasky_admin(user),
            "approvals": bool(_review_projects(user)),
        },
        "departments": _departments(user),
        "teams": sorted(t.team_name for t in get_agents_team()),
        "capabilities": capabilities(user),
        # docs/tbo-smart-api.md, Divisions: the app's ERP site, currency, time zone
        # and switcher follow this; the server narrows every list to it as well
        "division": div.mobile_divisions(user),
        "view": "management" if _manages_any(user) else "employee",
        "time_zone": frappe.utils.get_system_timezone(),
    }


def _manages_any(user: str) -> bool:
    """Whether the user has anything to manage in the app: a team, reviews to sign off,
    or a manager role in their division."""
    return (
        is_tasky_admin(user)
        or can_see_overview(user)
        or bool(_review_projects(user))
        or div.is_division_manager(user)
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def switch_division(division: str | None = None) -> dict:
    """Work in another division (helpdesk.divisions.set_active_division decides who may:
    Super Admins any or "All divisions", managers among the divisions they manage;
    everyone else is refused). Answers with get_me, for the app to follow."""
    div.set_active_division(division or None)
    div.log_activity(
        _("Switched to {0} (TBO Smart)").format(division or _("All divisions")),
        division or None,
    )
    return _one(_me())


def capabilities(user: str) -> dict:
    """What the app shows the user, from their real roles and project powers; the
    one place the app's tabs and actions are decided (docs/tbo-smart-api.md,
    Capabilities). Each flag reuses the check the hub itself enforces."""
    headed = departments_headed(user)
    return {
        "tickets": can_work_tickets(user),
        "content": in_content_team(user),
        "manage_team": can_manage_team(user),
        "approve_reviews": bool(_review_projects(user)),
        "scoreboard": True,
        "admin": is_tasky_admin(user),
        "departments_headed": headed,
        "projects_managed": _managed_open_projects(user),
    }


def _managed_open_projects(user: str) -> list[str]:
    """Open projects the user runs as a manager or lead (can_manage_project); admins
    manage every project, which `admin` says."""
    mine = set(get_managed_projects(user)) | set(get_led_projects(user))
    if not mine:
        return []
    project = frappe.qb.DocType("Project")
    return (
        frappe.qb.from_(project)
        .select(project.name)
        .where(project.name.isin(list(mine)) & (project.status == "Open"))
        .orderby(project.name)
        .run(pluck=True)
    )


def _review_projects(user: str) -> set[str]:
    """Projects whose tasks the user signs off (home._approvals reads the same)."""
    return (
        set(get_managed_projects(user))
        | set(get_led_projects(user))
        | set(get_coordinated_projects(user))
    )


def _departments(user: str) -> list[str]:
    """The departments of the open projects the user is on or leads."""
    project = frappe.qb.DocType("Project")
    member = frappe.qb.DocType("Project User")
    return sorted(
        frappe.qb.from_(project)
        .left_join(member)
        .on((member.parent == project.name) & (member.parenttype == "Project"))
        .select(project.custom_department)
        .distinct()
        .where(
            (project.status == "Open")
            & project.custom_department.isnotnull()
            & ((member.user == user) | (project.project_lead == user))
        )
        .run(pluck=True)
    )


def _counts(items: list[dict], day: dict) -> dict:
    tasks = [i for i in items if i["kind"] == "task"]
    return {
        "open_tickets": sum(i["kind"] == "ticket" for i in items),
        "awaiting_reply": day["replies"]["count"],
        "tasks_open": len(tasks),
        "tasks_due_today": day["summary"]["due_today"],
        "tasks_overdue": sum(t["is_overdue"] for t in tasks),
        "tasks_on_hold": day["summary"]["on_hold"],
        "tasks_in_review": day["summary"]["in_review"],
        "escalated_to_head": sum(t["escalation_level"] >= 2 for t in tasks),
        "approvals": day["approvals"]["count"],
        "unread_notifications": _unread_count(),
    }


# --- tasks ---------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_tasks(
    group: str | None = None, cursor: int | str | None = None, limit: int | str = 20
) -> dict:
    """The user's open tasks (My Work), overdue first; `group` keeps one of overdue,
    today, upcoming, on_hold or in_review."""
    tasks = _task_rows([i for i in get_my_work()["items"] if i["kind"] == "task"])
    if group:
        tasks = [t for t in tasks if t["group"] == group]
    return _paged(tasks, cursor, limit)


@frappe.whitelist()
@agent_only
def get_task(task: str) -> dict:
    """One task with its description and activity, for anyone who may read it."""
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def start_task(task: str) -> dict:
    """Start the task, or resume its paused timer when it's already in progress."""
    frappe.has_permission("Task", "write", str(task), throw=True)
    if frappe.db.get_value("Task", str(task), "status") == "Working":
        tasky.start_timer(task)
    else:
        tasky.move_task(task, "Working")
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def pause_task(task: str) -> dict:
    """Pause the timer; the task stays in progress with its time banked."""
    frappe.has_permission("Task", "write", str(task), throw=True)
    tasky.stop_timer(task)
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def complete_task(
    task: str,
    hours_worked: float | str,
    notes: str,
    extra_hours_reason: str | None = None,
) -> dict:
    """Complete with the hours and a note, logged to the user's timesheet. Hours over the
    task's estimate need `extra_hours_reason` and wait for the project manager."""
    frappe.has_permission("Task", "write", str(task), throw=True)
    tasky.complete_task(
        task,
        hours_worked=hours_worked,
        notes=notes,
        extra_hours_reason=extra_hours_reason,
    )
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def hold_task(task: str, reason: str, note: str = "") -> dict:
    frappe.has_permission("Task", "write", str(task), throw=True)
    tasky.hold_task(task, reason, note)
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def resume_task(task: str, extend_due_date: bool = True) -> dict:
    frappe.has_permission("Task", "write", str(task), throw=True)
    tasky.resume_task(task, extend_due_date=extend_due_date)
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def hand_over_task(task: str, teammate: str, reason: str) -> dict:
    """Pass the task to a teammate. The task may leave the user's view, so only its
    name and the new assignee come back."""
    frappe.has_permission("Task", "read", str(task), throw=True)
    tasky.hand_over_task(task, teammate, reason)
    return _one({"task": str(task), "handed_to": _person(teammate)})


@frappe.whitelist(methods=["POST"])
@agent_only
def request_help(
    task: str,
    teammate: str,
    task_name: str,
    description: str = "",
    due_date: str | None = None,
) -> dict:
    """Ask a teammate for something the task needs: they get a new task and this one
    waits on it."""
    frappe.has_permission("Task", "read", str(task), throw=True)
    result = tasky.request_help(task, teammate, task_name, description, due_date)
    return _one({"task": _task_detail(task), "help_task": result["help_task"]["name"]})


@frappe.whitelist(methods=["POST"])
@agent_only
def review_task(
    task: str, approve: bool, note: str = "", rating: str | None = None
) -> dict:
    """Sign off a task waiting for review, optionally with its quality rating, or
    send it back with what still needs doing."""
    frappe.has_permission("Task", "read", str(task), throw=True)
    if approve:
        tasky.approve_task(task, rating or None)
    else:
        tasky.send_back_task(task, note)
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def rate_task(task: str, rating: str | None = None) -> dict:
    """Rate a completed task Needs rework, Good or Excellent (none clears it). For
    whoever assigned or reviews it and its department's heads, never its doers."""
    # read first: nobody learns another division's (or person's) task from the answer
    frappe.has_permission("Task", "read", str(task), throw=True)
    tasky.rate_task(task, rating or None)
    return _one(_task_detail(task))


@frappe.whitelist(methods=["POST"])
@agent_only
def add_task_comment(task: str, content: str) -> dict:
    """Comment on a task anyone who can see it may comment on."""
    frappe.has_permission("Task", "read", str(task), throw=True)
    item = task_activity.add_comment(task, content)
    return _one(_activity_item(item, 0))


@frappe.whitelist()
@agent_only
def get_teammates(task: str | None = None) -> dict:
    """Active agents to hand over to or ask for help; for a task, its project's team
    unless the user may give it to anyone (its manager or lead)."""
    users = tasky.get_users()
    # never people of another division (docs/divisions.md): the active one's members
    scope = div.team_scope(frappe.session.user)
    if scope is not None:
        users = [u for u in users if u.name in scope]
    if task:
        doc = frappe.get_doc("Task", str(task))
        doc.check_permission("read")
        if doc.project and not can_manage_project(doc.project):
            team = set(get_project_team(doc.project))
            users = [u for u in users if u.name in team]
    away = leave_today()
    return _one(
        [
            {
                "user": u.name,
                "full_name": u.full_name or u.name,
                "image": u.user_image,
                "on_leave": u.name in away,
            }
            for u in users
            if u.name != frappe.session.user
        ]
    )


def _task_rows(items: list[dict]) -> list[dict]:
    """My Work's task items in the app's shape, with timers and customers in two queries."""
    names = [i["name"] for i in items]
    timers = (
        {
            row.name: row
            for row in frappe.get_list(
                "Task",
                filters={"name": ("in", names)},
                fields=["name", *TIMER_FIELDS, "custom_actual_hours"],
                limit_page_length=len(names),
            )
        }
        if names
        else {}
    )
    customers = _project_customers({i["project"] for i in items})
    today = str(getdate(nowdate()))
    rows = []
    for item in items:
        row = timers.get(item["name"]) or frappe._dict()
        rows.append(
            _task_shape(
                {
                    **item,
                    "subject": item["title"],
                    "customer": customers.get(item["project"]),
                    "timer_start": row.custom_timer_start,
                    "timer_elapsed": row.custom_timer_elapsed,
                    "actual_hours": row.custom_actual_hours,
                    "estimated_hours": row.custom_estimated_hours,
                },
                today,
            )
        )
    return rows


def _task_detail(task: str) -> dict:
    """tasky.get_task_detail (which checks read permission) in the app's shape, with
    the description and the task's activity."""
    detail = frappe._dict(tasky.get_task_detail(task))
    today = getdate(nowdate())
    deadline = getdate(detail.exp_end_date) if detail.exp_end_date else None
    project = (
        frappe.db.get_value(
            "Project", detail.project, ["project_name", "customer"], as_dict=True
        )
        if detail.project
        else None
    ) or frappe._dict()
    on_hold = detail.status == ON_HOLD
    row = _task_shape(
        {
            **detail,
            "project_name": project.project_name,
            "customer": project.customer,
            "deadline": str(deadline) if deadline else None,
            "is_overdue": is_task_overdue(detail, deadline, today),
            "hold_days": (
                (today - getdate(detail.hold_since)).days
                if on_hold and detail.hold_since
                else None
            ),
            "waiting_on": detail.depends_on_subject if detail.blocked else None,
            "risks": [],
            "can_approve": detail.status == PENDING_REVIEW
            and can_coordinate_project(detail.project),
            "timer_start": detail.custom_timer_start,
            "timer_elapsed": detail.custom_timer_elapsed,
            "actual_hours": detail.actual_hours,
            "estimated_hours": detail.estimated_hours,
        },
        str(today),
    )
    activity = task_activity.get_activity(task)["items"]
    return {
        **row,
        "description": detail.description or "",
        "activity": [_activity_item(item, i) for i, item in enumerate(activity)],
        "pull_requests": detail.pull_requests or [],
        # its weight and quality on the Scoreboard, and whether the user may rate it
        "quality": detail.quality,
    }


def _task_shape(t: dict, today: str) -> dict:
    """The app's Task, from a My Work item or a task detail merged with timer fields."""
    status = t["status"]
    on_hold = status == ON_HOLD
    level = t.get("escalation_level") or 0
    assigned_by = t.get("assigned_by")
    return {
        "name": t["name"],
        "subject": t["subject"],
        "project": t.get("project"),
        "project_name": t.get("project_name"),
        "customer": t.get("customer"),
        # the ticket the task came from, for the desktop's task chat (Phase 23, C12)
        "hd_ticket": t.get("hd_ticket"),
        "status": status,
        "group": _task_group(status, t.get("is_overdue"), t.get("deadline"), today),
        "exp_end_date": t.get("deadline"),
        "is_overdue": bool(t.get("is_overdue")),
        "is_key": bool(t.get("is_key")),
        "is_milestone": bool(t.get("is_milestone")),
        "priority": t.get("priority"),
        "assignees": t.get("assignees") or [],
        "assigned_by": (
            {"user": assigned_by, "full_name": t.get("assigned_by_name") or assigned_by}
            if assigned_by
            else None
        ),
        "hold_reason": t.get("hold_reason") if on_hold else None,
        "hold_note": t.get("hold_note") if on_hold else None,
        "hold_days": t.get("hold_days"),
        "escalation": (
            {"level": level, "label": follow_ups.level_labels().get(level)}
            if level
            else None
        ),
        "timer": _timer(status, t),
        "expected_hours": flt(t.get("estimated_hours")) or None,
        "waiting_on": t.get("waiting_on"),
        "risks": t.get("risks") or [],
        "can_approve": bool(t.get("can_approve")),
    }


def _task_group(status: str, is_overdue, deadline: str | None, today: str) -> str:
    if status == ON_HOLD:
        return "on_hold"
    if status == PENDING_REVIEW:
        return "in_review"
    if is_overdue:
        return "overdue"
    if deadline == today:
        return "today"
    return "upcoming"


def _timer(status: str, t: dict) -> dict:
    """Running while Working with a start time; paused while Working without one."""
    running = status == "Working" and bool(t.get("timer_start"))
    state = "running" if running else "paused" if status == "Working" else "idle"
    return {
        "state": state,
        "started_at": str(t["timer_start"]) if running else None,
        "logged_hours": round(flt(t.get("actual_hours")), 2),
    }


def _activity_item(item: dict, index: int) -> dict:
    """A task activity item (helpdesk.task_activity) with the app's kind; the hub's
    own kind and values stay in `type` and `data`, for the app to word."""
    data = {
        k: v
        for k, v in item.items()
        if k not in ("kind", "at", "by", "by_name", "text")
    }
    return {
        "id": item.get("name") or f"{item['kind']}-{index}",
        "at": item["at"],
        "who": item.get("by_name") or item.get("by"),
        "kind": ACTIVITY_KINDS.get(item["kind"], "status"),
        "type": item["kind"],
        "text": item.get("text"),
        "data": data,
    }


@frappe.whitelist()
@agent_only
def get_focus(limit: int | str = MAX_FOCUS) -> dict:
    """The 1–3 tasks to do now, in Home's order: close first (overdue, due today, key
    work in progress), then in progress, coming up and without a date."""
    limit = min(max(cint(limit) or MAX_FOCUS, 1), MAX_FOCUS)
    tasks = [i for i in get_my_work()["items"] if i["kind"] == "task"]
    groups = home._task_groups(tasks, getdate(nowdate()))
    picked = [(key, t) for key in FOCUS_SECTIONS for t in groups[key]][:limit]
    rows = _task_rows([t for _key, t in picked])
    return _one(
        [{**row, "focus": key} for row, (key, _task) in zip(rows, picked, strict=True)]
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def quick_add_task(
    project: str,
    subject: str,
    due_date: str | None = None,
    assignee: str | None = None,
    estimated_hours: float | str | None = None,
) -> dict:
    """Add a task to a project the user may add tasks to (tasky.add_task checks
    can_add_tasks, and a due date or an estimate), given to `assignee` or, by default,
    the user."""
    task = tasky.add_task(
        project,
        subject,
        assigned_to=(assignee or "").strip() or frappe.session.user,
        due_date=due_date or None,
        estimated_hours=estimated_hours or 0,
    )
    return _one(_task_detail(task["name"]))


@frappe.whitelist(methods=["POST"])
@agent_only
def snooze_follow_up(item: str, until: str, reason: str) -> dict:
    """The assignee acknowledges today's reminder on their task or ticket (`item` is
    "Task:TASK-…" or "HD Ticket:123", as in get_escalations) with a reason: their own
    reminders about it stop until `until`. L2+ escalations and SLA breaches can't be
    snoozed (follow_ups.snooze)."""
    doctype, _sep, name = str(item or "").partition(":")
    if doctype not in NUDGE_DOCTYPES or not name:
        frappe.throw(_("Snooze a task or a ticket."))
    result = follow_ups.snooze(frappe.session.user, doctype, name, until, reason)
    return _one({"item": f"{doctype}:{name}", **result})


@frappe.whitelist()
@agent_only
def get_my_stats(period: str = "week") -> dict:
    """The user's own Scoreboard line for this period and the TREND_PERIODS before
    it, oldest first: done, on time, hours and score (score() each time)."""
    check_period(period)
    user = frappe.session.user
    today = getdate(nowdate())
    periods = td.recent_periods(period, TREND_PERIODS, today)
    trend = []
    for index, (start, end) in enumerate(periods):
        current = index == len(periods) - 1
        data = td.collect(start, end, with_overdue=current, today=today)
        stats = td.tally(data, lambda r: True)[True].get(user) or td.blank()
        trend.append(
            {
                "start": str(start),
                "end": str(end),
                "label": td.period_label(period, start, end),
                "done": stats["tasks"],
                "weighted_work": round(stats["weight"], 1),
                "on_time": stats["on_time"],
                "dated": stats["dated"],
                "on_time_pct": td.pct(stats["on_time"], stats["dated"]),
                "key": stats["key"],
                "hours": round(stats["hours"], 1),
                "overdue": stats["overdue"] if current else None,
                "score": td.score(stats, period)["score"],
            }
        )
    return _one(
        {
            "period": period,
            "current": trend[-1],
            "previous": trend[-2],
            "trend": trend,
        }
    )


def _project_customers(projects: set) -> dict:
    projects = [p for p in projects if p]
    if not projects:
        return {}
    return dict(
        frappe.get_all(
            "Project",
            filters={"name": ("in", projects)},
            fields=["name", "customer"],
            as_list=True,
        )
    )


# --- tickets -------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_tickets(
    view: str = "mine",
    search: str | None = None,
    cursor: int | str | None = None,
    limit: int | str = 20,
) -> dict:
    """Open and paused tickets the user can see: `mine`, `unassigned`, `team` (their
    HD Teams) or `all-open`, the soonest SLA deadline first."""
    if view not in TICKET_VIEWS:
        frappe.throw(_("Unknown ticket view: {0}").format(view))
    user = frappe.session.user
    filters = {"status_category": ("in", OPEN_TICKET_CATEGORIES)}
    # Meta's chats are worked in the Messages section, not among Support's tickets
    support_only(filters)
    if view == "mine":
        filters["name"] = assigned_to_filter("HD Ticket", user, finished=False)
    elif view == "team":
        filters["agent_group"] = (
            "in",
            [t.team_name for t in get_agents_team()] or [""],
        )
    search = (search or "").strip()
    if search.isdigit():
        names = filters.get("name", ("in", [search]))[1]
        filters["name"] = ("in", [n for n in names if str(n) == search] or [""])
    elif search:
        filters["subject"] = ("like", f"%{search}%")
    rows = _ticket_rows(filters)
    if view == "unassigned":
        rows = [r for r in rows if not r["assignees"]]
    rows.sort(key=lambda r: (r["sla_due"] is None, r["sla_due"] or ""))
    return _paged(rows, cursor, limit)


@frappe.whitelist()
@agent_only
def get_ticket(ticket: str | int) -> dict:
    """One ticket with its conversation: the emails and the agents' internal notes."""
    return _one(_ticket_detail(ticket))


@frappe.whitelist(methods=["POST"])
@agent_only
@rate_limit(limit=REPLY_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def reply_ticket(
    ticket: str | int, message: str, attachments: list[str] | None = None
) -> dict:
    """Reply to the customer, as the agent page does (HD Ticket.reply_via_agent).
    `message` is plain text; `attachments` are File names the user uploaded."""
    doc = frappe.get_doc("HD Ticket", str(ticket))
    doc.check_permission("write")
    files = _own_files(attachments)
    doc.reply_via_agent(_text_to_html(message), to=doc.raised_by, attachments=files)
    return _one(_ticket_detail(ticket))


@frappe.whitelist(methods=["POST"])
@agent_only
@rate_limit(limit=REPLY_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def comment_ticket(ticket: str | int, message: str) -> dict:
    """An internal note on the ticket (HD Ticket.new_comment); customers never see it."""
    doc = frappe.get_doc("HD Ticket", str(ticket))
    doc.check_permission("write")
    doc.new_comment(_text_to_html(message))
    return _one(_ticket_detail(ticket))


@frappe.whitelist(methods=["POST"])
@agent_only
def set_ticket_status(ticket: str | int, status: str) -> dict:
    """Move the ticket to one of the enabled HD Ticket Statuses."""
    doc = frappe.get_doc("HD Ticket", str(ticket))
    doc.check_permission("write")
    if status not in _ticket_statuses():
        frappe.throw(_("Unknown ticket status: {0}").format(status))
    doc.status = status
    doc.save()
    return _one(_ticket_detail(ticket))


@frappe.whitelist(methods=["POST"])
@agent_only
def assign_ticket(ticket: str | int, agent: str) -> dict:
    """Give the ticket to one agent: they are assigned, anyone else is taken off."""
    doc = frappe.get_doc("HD Ticket", str(ticket))
    doc.check_permission("write")
    others = [u for u in _assignees(doc.get("_assign")) if u != agent]
    assign_ticket_to_agent(doc.name, agent)
    if others:
        remove_assignments("HD Ticket", doc.name, others)
    return _one(_ticket_detail(ticket))


def _ticket_rows(filters: dict) -> list[dict]:
    tickets = frappe.get_list(
        "HD Ticket", filters=filters, fields=TICKET_FIELDS, limit_page_length=0
    )
    names = user_full_names(
        {u for t in tickets for u in _assignees(t._assign)} - {None}
    )
    now = now_datetime()
    return [_ticket_row(t, names, now) for t in tickets]


def _ticket_row(t, names: dict, now) -> dict:
    """The SLA due is the first response deadline until the first reply, then the
    resolution deadline; the clock only runs while the ticket is in an Open status."""
    responding = bool(t.response_by and not t.first_responded_on)
    due = _when(t.response_by if responding else t.resolution_by)
    running = t.status_category == "Open"
    assignees = _assignees(t._assign)
    return {
        "name": str(t.name),
        "subject": t.subject,
        "customer": t.customer,
        "contact": t.contact or t.raised_by,
        "raised_by": t.raised_by,
        "priority": t.priority,
        "status": t.status,
        "status_category": t.status_category,
        "sla_due": str(due) if due else None,
        "sla_kind": ("first_response" if responding else "resolution") if due else None,
        "sla_breached": bool(due and running and due < now),
        "sla_due_soon": bool(running and sla_due_soon(due, now)),
        "assigned_to": assignees[0] if assignees else None,
        "assignees": [_person(u, names) for u in assignees],
        "team": t.agent_group,
        "opened_at": str(t.creation),
        # an Open-category status waits on the agent, a Paused one on someone else
        "awaiting_reply": running,
        "escalation_level": t.get("custom_escalation_level") or 0,
    }


def _when(value):
    # get_datetime(None) is now, so an empty deadline must stay None
    return get_datetime(value) if value else None


def _ticket_detail(ticket) -> dict:
    name = str(ticket)
    frappe.has_permission("HD Ticket", "read", name, throw=True)
    rows = _ticket_rows({"name": name})
    if not rows:
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    conversation = [
        _message(
            c.name,
            "agent" if c.sent_or_received == "Sent" else "customer",
            c.user,
            c.communication_date or c.creation,
            c.content,
            c.attachments,
        )
        for c in get_communications(name)
    ] + [
        _message(c.name, "note", c.user, c.creation, c.content, c.attachments)
        for c in get_comments(name)
    ]
    conversation.sort(key=lambda m: m["at"])
    customer = rows[0]["customer"]
    # who owns the customer's tickets (docs/ticket-owners.md)
    owner = (
        frappe.db.get_value("HD Customer", customer, "ticket_owner")
        if customer
        else None
    )
    return {
        **rows[0],
        "customer_owner": _person(owner),
        "conversation": conversation,
        "statuses": _ticket_statuses(),
    }


def _message(name, kind: str, user: dict, at, content, attachments) -> dict:
    return {
        "id": name,
        "kind": kind,
        "author": (user or {}).get("name") or (user or {}).get("email"),
        "author_email": (user or {}).get("email"),
        "at": str(get_datetime(at)),
        "body": task_activity.plain_text(content),
        "body_html": content or "",
        "attachments": [
            {"name": f.name, "file_name": f.file_name, "file_url": f.file_url}
            for f in attachments or []
        ],
    }


def _ticket_statuses() -> list[str]:
    # `order` is a reserved word: v15 needs it backticked in order_by and v16 rejects
    # backticks there, so sort here
    rows = frappe.get_all(
        "HD Ticket Status", filters={"enabled": 1}, fields=["name", "order"]
    )
    return [row.name for row in sorted(rows, key=lambda row: row.order or 0)]


def _own_files(files: list[str] | None) -> list[str]:
    """Files the user uploaded themselves: the only ones they may send with a reply."""
    files = [str(f) for f in frappe.parse_json(files or []) if f]
    if not files:
        return []
    own = set(
        frappe.get_all(
            "File",
            filters={"name": ("in", files), "owner": frappe.session.user},
            pluck="name",
        )
    )
    if missing := [f for f in files if f not in own]:
        frappe.throw(
            _("Attach only files you uploaded: {0}").format(", ".join(missing)),
            frappe.PermissionError,
        )
    return files


def _text_to_html(text: str) -> str:
    text = (text or "").strip()
    if not text:
        frappe.throw(_("Write a message first."))
    return escape_html(text).replace("\n", "<br>")


# --- stand-up ------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_my_standup(date: str | None = None) -> dict:
    """The user's stand-up for `date` (today), as on /helpdesk/standup
    (helpdesk.standup): the stored one, else today's draft from their work, unsaved."""
    return _one(_standup_routes(standup.my_standup(frappe.session.user, date)))


@frappe.whitelist(methods=["POST"])
@agent_only
def save_standup(values: dict | str) -> dict:
    """Today's stand-up as edited: linked items kept or removed, text items, notes
    and "I need help". Its status doesn't change."""
    values = frappe.parse_json(values) or {}
    return _one(_standup_routes(standup.save(frappe.session.user, values)))


@frappe.whitelist(methods=["POST"])
@agent_only
def submit_standup(values: dict | str | None = None) -> dict:
    """save_standup, then Submitted."""
    values = frappe.parse_json(values) or {}
    return _one(_standup_routes(standup.save(frappe.session.user, values, True)))


@frappe.whitelist()
@agent_only
def get_team_standup(team: str | None = None, date: str | None = None) -> dict:
    """A department's stand-ups for a day: the team view for its heads, leads and
    managers (`can_lead`), its summary for its own members; others get 403."""
    view = standup.team_standup(frappe.session.user, team or None, date)
    _narrow_standup(view)
    for person in view["people"]:
        _standup_routes({"standup": person})
    for blocker in view["blockers"]:
        blocker["app_route"] = app_route(
            blocker["reference_doctype"], blocker["reference_name"]
        )
    return _one(view)


def _narrow_standup(view: dict):
    """Only people of the user's division; and for someone who leads no one there, only
    their own stand-up (an employee never reads a colleague's)."""
    user = frappe.session.user
    scope = div.team_scope(user)
    # the stand-up's own rule decides who leads the department (heads, leads, managers)
    leads = bool(view.get("can_lead"))
    keep = scope if leads else {user}
    if keep is None:
        return
    people = [p for p in view.get("people") or [] if p.get("user") in keep]
    blockers = [b for b in view.get("blockers") or [] if b.get("user") in keep]
    view["people"], view["blockers"] = people, blockers
    view["needs_help"] = [p["full_name"] for p in people if p.get("needs_help")]
    view["on_leave"] = [p for p in view.get("on_leave") or [] if p.get("user") in keep]
    if view.get("counts"):
        view["counts"] = {
            "people": len(people),
            "submitted": sum(p.get("status") == standup.SUBMITTED for p in people),
            "pending": sum(p.get("status") == standup.DRAFT for p in people),
            "auto": sum(p.get("status") == standup.AUTO_POSTED for p in people),
            "blockers": len(blockers),
        }
    if not leads:
        # the department's content and summary are the team's, not the employee's
        view["content_today"] = None


def _standup_routes(view: dict) -> dict:
    """Each item also says which app screen opens it."""
    for section in standup.SECTIONS:
        for entry in (view.get("standup") or {}).get(section) or []:
            entry["app_route"] = app_route(
                entry["reference_doctype"], entry["reference_name"]
            )
    return view


# --- projects and files --------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_projects(
    status: str = "Open", cursor: int | str | None = None, limit: int | str = 20
) -> dict:
    """Projects the user can see (tasky.get_projects), with their role, their own open
    tasks and the files marked for them."""
    projects = [p for p in tasky.get_projects() if not status or p.status == status]
    names = [p.name for p in projects]
    roles = _my_project_roles(names)
    open_tasks = _my_open_tasks_by_project(names)
    for_you = _files_for_me_by_project(names)
    return _paged(
        [
            {
                "name": p.name,
                "project_name": p.project_name or p.name,
                "customer": p.customer,
                "department": p.department,
                "status": p.status,
                "my_role": roles.get(p.name)
                or (
                    _("Project Lead") if p.project_lead == frappe.session.user else None
                ),
                "lead": _person(p.project_lead, {p.project_lead: p.project_lead_name})
                if p.project_lead
                else None,
                "open_tasks": open_tasks.get(p.name, 0),
                "files": p.file_count,
                "for_you": for_you.get(p.name, 0),
                "expected_end_date": str(p.expected_end_date)
                if p.expected_end_date
                else None,
            }
            for p in projects
        ],
        cursor,
        limit,
    )


@frappe.whitelist()
@agent_only
def get_project_files(
    project: str, folder: str | None = None, for_me: bool = False
) -> dict:
    """One folder of a project's files (the top level by default) and its subfolders,
    as the Files page lists them; `for_me` lists the files for the user from every
    folder."""
    data = project_files.list_project_files(project, folder=folder, for_me=for_me)
    current = data["folder"]
    hiding = data["hiding_superseded"]
    return _one(
        {
            "project": project,
            "folder": (
                {
                    "name": current["name"],
                    "folder_name": current["folder_name"],
                    "path": _folder_path(current["path"]),
                }
                if current
                else None
            ),
            "folders": [
                {
                    "name": f["name"],
                    "folder_name": f["folder_name"],
                    "file_count": f["file_count"],
                    "folder_count": f["folder_count"],
                    "for_you": f["is_for_me"] or f["for_me_via_parent"],
                    "status": f["status"],
                }
                for f in data["folders"]
                if not for_me
                and f["parent_folder"] == (folder or None)
                and not (
                    hiding and (f["status"] == SUPERSEDED or f["superseded_via_parent"])
                )
            ],
            "files": [_project_file(f) for f in data["files"]],
            "superseded_hidden": data["superseded_hidden"],
            "can_upload": data["can_upload"],
        }
    )


@frappe.whitelist()
@agent_only
def get_file(project: str, file: str) -> dict:
    """A project file to open: Markdown and text come with their content; anything else
    with its (private, permission-checked) URL to download with the bearer token."""
    # the user may read the project, and the file is attached to it
    project = project_files._check_read(project)
    file_doc = project_files._get_project_file(project, file)
    is_text = (file_doc.file_name or "").lower().endswith(project_files.TEXT_EXTENSIONS)
    text = (
        project_files.get_project_file_text(project, file_doc.name)["content"]
        if is_text
        else None
    )
    return _one(
        {
            "name": file_doc.name,
            "file_name": file_doc.file_name,
            "file_url": file_doc.file_url,
            "size": file_doc.file_size,
            "kind": _extension(file_doc.file_name),
            "text": text,
        }
    )


def _project_file(f: dict) -> dict:
    return {
        "name": f["name"],
        "file_name": f["file_name"],
        "file_url": f["file_url"],
        "folder": _folder_path(f["folder_path"]),
        "folder_id": f["folder"],
        "kind": _extension(f["file_name"]),
        "size": f["file_size"],
        "modified": str(f["creation"]),
        "uploaded_by": f["uploaded_by_name"],
        "for_you": bool(f["is_for_me"] or f["shared_via_folder"]),
        "status": f["status"],
        "status_note": f["status_note"],
        "can_preview": (f["file_name"] or "")
        .lower()
        .endswith(project_files.TEXT_EXTENSIONS),
    }


def _folder_path(path: list[dict]) -> str:
    return "/".join(p["folder_name"] for p in path or [])


def _extension(file_name: str | None) -> str:
    name = (file_name or "").lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


def _my_project_roles(projects: list[str]) -> dict:
    if not projects:
        return {}
    return dict(
        frappe.get_all(
            "Project User",
            filters={
                "parenttype": "Project",
                "parent": ("in", projects),
                "user": frappe.session.user,
            },
            fields=["parent", "custom_role"],
            as_list=True,
        )
    )


def _my_open_tasks_by_project(projects: list[str]) -> dict:
    if not projects:
        return {}
    task = frappe.qb.DocType("Task")
    return dict(
        frappe.qb.from_(task)
        .select(task.project, Count(task.name))
        .where(
            task.project.isin(projects)
            & task.status.notin(OPEN_TASK_FILTER[1])
            & task.name.isin(assigned_names_query("Task", frappe.session.user))
        )
        .groupby(task.project)
        .run()
    )


def _files_for_me_by_project(projects: list[str]) -> dict:
    """Current files marked for the user, per project (a folder's "For" not counted)."""
    if not projects:
        return {}
    record = frappe.qb.DocType(project_files.PROJECT_FILE)
    row = frappe.qb.DocType(project_files.PROJECT_FILE_USER)
    return dict(
        frappe.qb.from_(row)
        .join(record)
        .on(
            (record.name == row.parent) & (row.parenttype == project_files.PROJECT_FILE)
        )
        .select(record.project, Count(row.name))
        .where(
            (row.user == frappe.session.user)
            & (record.status != SUPERSEDED)
            & record.project.isin(projects)
        )
        .groupby(record.project)
        .run()
    )


# --- notifications -------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_notifications(
    cursor: int | str | None = None,
    limit: int | str = 20,
    unread_only: bool = False,
) -> dict:
    """The user's own notifications (the web's bell), newest first."""
    start, limit = _page_args(cursor, limit)
    filters = {"user_to": frappe.session.user}
    if frappe.utils.sbool(unread_only):
        filters["read"] = 0
    rows = frappe.qb.get_query(
        "HD Notification",
        fields=[
            "name",
            "creation",
            "read",
            "user_from",
            "user_to",
            "notification_type",
            "reference_ticket",
            "reference_comment",
            "reference_doctype",
            "reference_name",
            "link",
            "message",
        ],
        filters=filters,
        order_by="creation desc",
        limit=limit + 1,
        offset=start,
    ).run(as_dict=True)
    items = [
        notification_item(frappe.get_doc({"doctype": "HD Notification", **row}))
        for row in rows[:limit]
    ]
    has_more = len(rows) > limit
    return {
        "v": API_VERSION,
        "data": items,
        "next_cursor": start + limit if has_more else None,
        "has_more": has_more,
        "unread": _unread_count(),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def mark_notifications_read(names: list[str] | str) -> dict:
    """Mark the user's own notifications read: a list of names, or "all"."""
    if names == "all":
        clear()
    else:
        names = [str(n) for n in frappe.parse_json(names) or [] if n]
        if names:
            notice = frappe.qb.DocType("HD Notification")
            (
                frappe.qb.update(notice)
                .set(notice.read, 1)
                .where(
                    (notice.user_to == frappe.session.user)
                    & notice.name.isin(names)
                    & (notice.read == 0)
                )
            ).run()
    return _one({"unread": _unread_count()})


def notification_item(doc) -> dict:
    """An HD Notification as the app lists it and pushes it: the same words chat
    uses (first line the title, the rest the body) and where it opens."""
    text = html.unescape(doc.chat_text() or "").strip()
    title, _sep, body = text.partition("\n")
    doctype = doc.reference_doctype or ("HD Ticket" if doc.reference_ticket else None)
    reference = doc.reference_name or doc.reference_ticket
    return {
        "name": doc.name,
        "site": "hub",
        "type": doc.notification_type,
        "title": title or _(doc.notification_type),
        "body": body.strip(),
        "at": str(doc.creation) if doc.creation else None,
        "read": bool(cint(doc.read)),
        "doctype": doctype,
        "reference": str(reference) if reference else None,
        "route": doc.chat_path(),
        "app_route": app_route(doctype, reference),
        "from": _person(doc.user_from),
    }


def _unread_count() -> int:
    return frappe.db.count(
        "HD Notification", {"user_to": frappe.session.user, "read": 0}
    )


# --- devices -------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@agent_only
@rate_limit(limit=DEVICE_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def register_device(token: str, platform: str, app_version: str | None = None) -> dict:
    """Register (or refresh) this phone's push token for the signed-in user. Call it
    at every launch; a token signed in by someone else before moves to this user."""
    token = (token or "").strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        frappe.throw(_("Send the push token from the device."))
    platform = (platform or "").strip().lower()
    if platform not in PLATFORMS:
        frappe.throw(_("Platform must be ios or android."))
    user = frappe.session.user
    existing = frappe.db.get_value(
        DEVICE, {"token": token}, ["name", "user"], as_dict=True
    )
    if existing and existing.user != user:
        # the phone changed hands: its token now belongs to whoever signed in on it
        frappe.delete_doc(DEVICE, existing.name, ignore_permissions=True)
        existing = None
    values = {
        "platform": platform,
        "app_version": (app_version or "").strip()[:140] or None,
        "last_seen": now_datetime(),
    }
    if existing:
        doc = frappe.get_doc(DEVICE, existing.name)
        doc.update(values)
        # the user's own device row, found by its user above
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc(
            {"doctype": DEVICE, "user": user, "token": token, **values}
        ).insert(ignore_permissions=True)
    return _one(
        {
            "name": doc.name,
            "platform": doc.platform,
            "token_type": doc.token_type,
            "app_version": doc.app_version,
            "last_seen": str(doc.last_seen),
        }
    )


@frappe.whitelist(methods=["POST"])
@agent_only
@rate_limit(limit=DEVICE_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def unregister_device(token: str) -> dict:
    """Stop pushes to this phone (sign-out). Only the user's own token is removed."""
    name = frappe.db.get_value(
        DEVICE, {"token": (token or "").strip(), "user": frappe.session.user}
    )
    if name:
        frappe.delete_doc(DEVICE, name, ignore_permissions=True)
    return _one({"removed": bool(name)})


# --- managers ------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_team() -> dict:
    """Each person's open work and leave today (helpdesk.api.work.get_team_workload,
    for project managers, leads and admins)."""
    workload = get_team_workload()
    away = leave_today()
    users = [p["user"] for p in workload["people"]]
    images = (
        dict(
            frappe.get_all(
                "User",
                filters={"name": ("in", users)},
                fields=["name", "user_image"],
                as_list=True,
            )
        )
        if users
        else {}
    )
    return _one(
        {
            "people": [
                {
                    "user": p["user"],
                    "full_name": p["full_name"],
                    "image": images.get(p["user"]),
                    "on_leave": p["on_leave"],
                    "leave": away.get(p["user"]),
                    "open_tasks": p["open"],
                    "working": p["working"],
                    "in_review": p["review"],
                    "on_hold": p["on_hold"],
                    "overdue": p["overdue"],
                    "due_this_week": p["due_this_week"],
                    "done_this_week": p["done_this_week"],
                    "tickets": p["tickets"],
                    "sla_breached": p["sla_breached"],
                    "working_on": p["working_on"],
                    "next_due": p["next_due"],
                }
                for p in workload["people"]
            ],
            "totals": workload["totals"],
        }
    )


@frappe.whitelist()
@agent_only
def get_team_member(
    user: str, cursor: int | str | None = None, limit: int | str = 20
) -> dict:
    """One person's open tasks, for the people who may see their work (get_my_work)."""
    tasks = _task_rows(
        [i for i in get_my_work(user=user)["items"] if i["kind"] == "task"]
    )
    return _paged(tasks, cursor, limit)


@frappe.whitelist()
@agent_only
def get_in_progress(
    group_by: str = "project",
    department: str | None = None,
    customer: str | None = None,
    person: str | None = None,
    only_overdue: bool | int | str = False,
    hide_on_hold: bool | int | str = False,
) -> dict:
    """Everything started, in lanes, as the web's In progress page shows it
    (helpdesk.api.in_progress): the people who run projects see their projects'
    tasks, everyone else their own; content posts only for the content team."""
    return _one(
        in_progress.get_in_progress(
            group_by=group_by,
            department=department,
            customer=customer,
            person=person,
            only_overdue=only_overdue,
            hide_on_hold=hide_on_hold,
        )
    )


@frappe.whitelist()
@agent_only
def get_content_tasks(
    start: str,
    end: str,
    customer: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    person: str | None = None,
) -> dict:
    """The content calendar's Tasks view for posts going live between two dates
    (helpdesk.api.content_tasks): content writers, designers and marketers get their
    own tasks, the content leads every content task; outside the content team, 403."""
    return _one(
        content_tasks.get_content_tasks(
            start=start,
            end=end,
            customer=customer,
            channel=channel,
            status=status,
            person=person,
        )
    )


@frappe.whitelist()
@agent_only
def get_escalations(cursor: int | str | None = None, limit: int | str = 20) -> dict:
    """Work escalated to L2 or above (helpdesk.follow_ups), for System and Agent
    Managers, like Overview → Follow-ups."""
    check_admin()
    rows = []
    for f in follow_ups.escalations():
        row = follow_ups._row(f)
        rows.append(
            {
                "id": f"{f.doctype}:{f.name}",
                "kind": "task" if f.doctype == "Task" else "ticket",
                "doctype": f.doctype,
                "ref": str(f.name),
                "title": row["title"],
                "owners": row["owners"],
                "level": row["level"],
                "level_label": row["level_label"],
                "days": row["days"],
                "severity": row["severity"],
                "reason": row["text"],
                "route": row["link"],
                "app_route": app_route(f.doctype, f.name),
            }
        )
    return _paged(rows, cursor, limit)


@frappe.whitelist(methods=["POST"])
@agent_only
def nudge(doctype: str, name: str | int, message: str) -> dict:
    """Ping whoever owns a task or ticket (the bell, plus chat or email), and note it on
    the item. Admins may nudge anything; a project's manager, lead or coordinator its
    tasks."""
    if doctype not in NUDGE_DOCTYPES:
        frappe.throw(_("Only tasks and tickets can be nudged."))
    doc = frappe.get_doc(doctype, str(name))
    doc.check_permission("read")
    if not (
        is_tasky_admin() or (doctype == "Task" and can_coordinate_project(doc.project))
    ):
        frappe.throw(
            _("Only managers and the project's lead or coordinator can nudge."),
            frappe.PermissionError,
        )
    message = (message or "").strip()
    if not message:
        frappe.throw(_("Write what you need from them."))
    if len(message) > MAX_NUDGE_LENGTH:
        frappe.throw(_("Keep it under {0} characters.").format(MAX_NUDGE_LENGTH))
    owners = _assignees(frappe.db.get_value(doctype, doc.name, "_assign"))
    if not owners:
        frappe.throw(_("Nobody is assigned to it yet. Reassign it instead."))
    me = frappe.session.user
    title = doc.get("subject")
    notify_users(
        owners,
        doctype,
        doc.name,
        _("{0} nudged you on {1}: {2}").format(get_fullname(me), title, message),
        user_from=me,
        once=False,
    )
    doc.add_comment(
        "Info",
        escape_html(_("Nudged by {0}: {1}").format(get_fullname(me), message)),
    )
    return _one({"notified": [_person(u) for u in owners]})


@frappe.whitelist(methods=["POST"])
@agent_only
def reassign(doctype: str, name: str | int, to: str, reason: str = "") -> dict:
    """Give an escalated task to someone else (tasky.hand_over_task, with the reason)
    or a ticket to another agent (assign_ticket)."""
    if doctype == "Task":
        return hand_over_task(str(name), to, reason)
    if doctype == "HD Ticket":
        return assign_ticket(name, to)
    frappe.throw(_("Only tasks and tickets can be reassigned."))


@frappe.whitelist()
@agent_only
def get_approvals() -> dict:
    """Tasks waiting for the user's review (Home's Approvals), for the managers, leads
    and coordinators of their projects."""
    user = frappe.session.user
    if not _review_projects(user):
        frappe.throw(
            _("Only a project's manager, lead or coordinator reviews its tasks."),
            frappe.PermissionError,
        )
    items = home._approvals(user)
    names = user_full_names({a for i in items for a in i["assignees"]})
    return _one(
        [
            {
                "id": i["name"],
                "kind": "review",
                "ref": i["name"],
                "title": i["title"],
                "who": ", ".join(names.get(a, a) for a in i["assignees"]),
                "detail": i["project_name"],
                "project": i["project"],
                "due": i["deadline"],
                "is_overdue": i["is_overdue"],
            }
            for i in items
        ]
    )


@frappe.whitelist()
@agent_only
def get_projects_health() -> dict:
    """The open projects the user runs (helpdesk.api.work.get_project_portfolio):
    progress, open and overdue work and the next milestone."""
    portfolio = get_project_portfolio("Open")
    return _one(
        [
            {
                "name": c["name"],
                "project_name": c["project_name"],
                "customer": c["customer"],
                "lead": _person(c["lead"], {c["lead"]: c.get("lead_name")})
                if c["lead"]
                else None,
                "progress": c["progress"],
                "counts": c["counts"],
                "overdue": c["counts"]["overdue"],
                "expected_end_date": c["expected_end_date"],
                "next_milestone": (
                    {
                        "title": c["next_milestone"]["subject"],
                        "due": c["next_milestone"]["due"],
                        "is_overdue": c["next_milestone"]["is_overdue"],
                    }
                    if c["next_milestone"]
                    else None
                ),
            }
            for c in portfolio["projects"]
        ]
    )


@frappe.whitelist()
@agent_only
def get_sla_summary() -> dict:
    """Open tickets against their SLA (Home's company tickets), for the people who see
    the overview."""
    if not can_see_overview():
        frappe.throw(
            _("Only project managers, leads and admins see the ticket summary."),
            frappe.PermissionError,
        )
    tickets = home._open_tickets()
    summary = home._ticket_summary(tickets)
    now = now_datetime()
    unassigned = [t for t in tickets if not _assignees(t._assign)]
    oldest = min(unassigned, key=lambda t: cint(t.name), default=None)
    return _one(
        {
            "open": summary["open"],
            "new_today": summary["new_today"],
            "breached": summary["sla_breached"],
            "first_reply_overdue": summary["first_reply_overdue"],
            "breaching_soon": sum(
                1
                for t in tickets
                if t.status_category == "Open"
                and sla_due_soon(_when(t.resolution_by), now)
            ),
            "unassigned": summary["unassigned"],
            "waiting_on_customer": summary["waiting_on_customer"],
            "oldest_unassigned": (
                _ticket_rows({"name": oldest.name})[0] if oldest else None
            ),
        }
    )


@frappe.whitelist()
@agent_only
def get_scoreboard(
    period: str = "week",
    department: str | None = None,
    group: str | None = None,
    day: str | None = None,
) -> dict:
    """The Scoreboard (helpdesk.api.team_dashboard), which every agent sees: the
    champion, the user's own line, the leaders and the departments with their
    groups, for the whole team, a department or a department group. `day` picks a
    past period (e.g. any day of last month); a closed period shows the champions
    stored when it closed."""
    board = get_team_dashboard(period, department, group, day)
    user = frappe.session.user
    people = board["people"]
    mine = next((p for p in people if p["user"] == user), None)
    start, end = board["period"]["start"], board["period"]["end"]
    return _one(
        {
            "period": period,
            "period_label": td.period_label(period, start, end),
            "range": {"start": start, "end": end},
            "department": board["department"],
            "group": board["group"],
            "groups": board["access"]["groups"],
            "closed": board["period"]["closed"],
            "champion": board["champion"],
            "previous_champion": board["previous_champion"],
            "months": board["months"],
            "me": (
                {**_score_line(mine), "of": len(people), "breakdown": mine["breakdown"]}
                if mine
                else None
            ),
            "leaders": [_score_line(p) for p in people[:10]],
            "departments": [
                {
                    "department": d["department"],
                    "kind": d["kind"],
                    "parent": d["parent"],
                    "people": d["people"],
                    "done": d["tasks"],
                    "weighted_work": d["weight"],
                    "on_time_pct": d["on_time_pct"],
                    "overdue": d["overdue"],
                    "hours": d["hours"],
                    "champion": (d["champion"] or {}).get("name"),
                    # work on leads (the CRM department under Sales); None without any
                    "sales": d.get("sales"),
                }
                for d in board["departments"]
            ],
        }
    )


def _score_line(p: dict) -> dict:
    return {
        "user": p["user"],
        "full_name": p["name"],
        "image": p["image"],
        "department": p["department"],
        "rank": p["rank"],
        "score": p["score"],
        "tasks_done": p["tasks"],
        "weighted_work": p["weight"],
        "key_tasks": p["key"],
        "on_time_pct": p["on_time_pct"],
        "hours": p["hours"],
        "overdue": p["overdue"],
        "sales": p.get("sales"),
    }


@frappe.whitelist()
@agent_only
def get_competition(
    period: str = "week", limit: int | str = 10, day: str | None = None
) -> dict:
    """The Compete screen (helpdesk.competition): the user's rank and its change, the
    whole team's and each department's leaders, streaks, personal bests, badges, the
    weekly challenge and how to move up. The boards are public, as on the web.
    `day` picks a past period's boards (e.g. any day of last month)."""
    check_period(period)
    limit = min(max(cint(limit) or 10, 1), MAX_BOARD_LIMIT)
    today = getdate(nowdate())
    anchor = anchor_day(day, today)
    tasks = _task_rows([i for i in get_my_work()["items"] if i["kind"] == "task"])
    return _one(
        competition.competition(
            frappe.session.user, period, limit, today, tasks, day=anchor
        )
    )


@frappe.whitelist()
@agent_only
def get_insights(period: str = "week", department: str | None = None) -> dict:
    """Management insights (helpdesk.team_insights), read-only: KPI tiles against the
    previous period, an 8-period trend, risks, workload and a short summary. For
    admins (every department) and department heads (theirs); others get 403."""
    check_period(period)
    return _one(
        team_insights.insights(
            frappe.session.user, period, department or None, getdate(nowdate())
        )
    )


@frappe.whitelist()
@agent_only
def get_repeat_issues(period: str = "week", department: str | None = None) -> dict:
    """The Scoreboard's repeat issues (helpdesk.repeat_issues), as on the web: the
    same issues tickets and tasks keep raising per customer, read-only. Every agent,
    past the DM/ERP walls like the Scoreboard; `access` says which web actions the
    user could take."""
    return _one(_narrow_repeat_issues(repeat_issues_view(period, department or None)))


def _narrow_repeat_issues(view: dict) -> dict:
    """Leaves out the tasks of projects in divisions the user doesn't see, the people
    outside their division, and the issues left with nothing (tickets aren't divided,
    docs/divisions.md)."""
    user = frappe.session.user
    if div.is_super_admin(user) and not div.active_division(user):
        return view
    if not div.divisions_on():
        return view
    task_names = {
        i["name"]
        for c in view.get("customers") or []
        for cl in c.get("clusters") or []
        for i in cl.get("items") or []
        if i.get("kind") == "task"
    }
    visible = (
        set(
            frappe.get_list(
                "Task",
                filters={"name": ("in", list(task_names))},
                pluck="name",
                limit_page_length=0,
            )
        )
        if task_names
        else set()
    )
    scope = div.team_scope(user)
    customers = []
    for c in view.get("customers") or []:
        clusters = []
        for cl in c.get("clusters") or []:
            cl["items"] = [
                i
                for i in cl.get("items") or []
                if i.get("kind") != "task" or i["name"] in visible
            ]
            if scope is not None:
                cl["people"] = [
                    p for p in cl.get("people") or [] if p.get("user") in scope
                ]
            if cl["items"]:
                clusters.append(cl)
        if clusters:
            customers.append({**c, "clusters": clusters})
    view["customers"] = customers
    return view
