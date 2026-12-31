"""How long a task should take, and asking when it takes longer (docs/task-time.md).

Every open task has an expected time: its estimate, or, when no one gave one, the hours the AI
works out from finished tasks like it and its text, knowing the team works with AI tools
(`expected_hours`, never the estimate itself: hours over an *estimate* wait for the project
manager at completion, which a guess must not cause).

While a task's timer runs, passing a step of that time writes an HD Task Time Warning: at 80% a
quiet reminder, from 100% a question in the hub that stays until the person says what is taking
the time, and at 150% the project's lead or manager is told with that reason. "The expected time
is too short" asks the manager to agree the hours the person proposes.
"""

import statistics
from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, get_fullname, now_datetime

from helpdesk.ai_engine import call_haiku
from helpdesk.helpdesk.doctype.hd_task_time_warning.hd_task_time_warning import (
    TOO_SHORT,
)
from helpdesk.tasky.permissions import can_decide_extra_hours
from helpdesk.tasky.time_sessions import counted_hours, pause_timer, timer_user

WARNING = "HD Task Time Warning"
OPEN_STATUSES = ("Open", "Working", "Pending Review", "On Hold")
STEPS = (80, 100, 150, 200, 300)
ASK_FROM = 100
TELL_FROM = 150
# a few minutes past a short task's time are not worth a question
MIN_OVER = 0.25
# the manager is told without a reason once the person has had this long to give one
WAIT_FOR_REASON_MINUTES = 30
FILL_AT_ONCE = 20
FILL_TIMEOUT = 900
MIN_HOURS, MAX_HOURS = 0.25, 40
# finished tasks needed before their median says anything
ENOUGH_TASKS = 3
EXAMPLES = 15

TASK_FIELDS = [
    "name",
    "subject",
    "project",
    "status",
    "_assign",
    "custom_estimated_hours",
    "expected_hours",
    "expected_note",
    "custom_actual_hours",
    "custom_timer_start",
    "custom_timer_user",
]

EXPECT_PROMPT = """You say how many hours of focused work a task should take one person at TBO,
an ERPNext implementation, mobile app and digital marketing company. The team works with AI
tools such as Claude for code, queries, reports, documents, copy and research, so count the time
the work takes with them, not by hand. Meetings, calls, on-site visits, data checks with a
customer and testing take as long as they always did. Rely first on the hours finished tasks
like this one really took; go by the task's text when none is alike. Be realistic, not harsh:
include reading the request, testing and handing over. Answer with JSON only:
{"hours": <number>, "reason": "<one short, plain sentence that names what it is based on>"}"""


def enabled() -> bool:
    return bool(
        cint(frappe.db.get_single_value("HD Work Settings", "task_time_warnings"))
    )


# --- what a task should take ----------------------------------------------------------


def expected_of(task) -> float:
    """The task's estimate, else what the hub expects; 0 when neither is known."""
    return flt(task.get("custom_estimated_hours")) or flt(task.get("expected_hours"))


def taken_of(task) -> float:
    """Hours on the task so far, the timer's running stretch included."""
    taken = flt(task.get("custom_actual_hours"))
    if task.get("custom_timer_start"):
        taken += counted_hours(task.get("custom_timer_start"))
    return round(taken, 2)


def finished_like(task, project_type: str | None) -> list[dict]:
    """Finished tasks of the same category (and project type, when enough of them are) with
    the hours they took, the newest first."""
    Task = frappe.qb.DocType("Task")
    Project = frappe.qb.DocType("Project")
    query = (
        frappe.qb.from_(Task)
        .left_join(Project)
        .on(Project.name == Task.project)
        .select(Task.subject, Task.custom_actual_hours.as_("hours"))
        .where((Task.status == "Completed") & (Task.custom_actual_hours > 0))
        .orderby(Task.completed_on, order=frappe.qb.desc)
        .limit(200)
    )
    if task.get("custom_category"):
        query = query.where(Task.custom_category == task.custom_category)
    if project_type:
        same_type = query.where(Project.project_type == project_type).run(as_dict=True)
        if len(same_type) >= ENOUGH_TASKS:
            return same_type
    return query.run(as_dict=True)


def _closest(subject: str, finished: list[dict]) -> list[dict]:
    """The examples whose names share the most words with this task's."""
    words = {w for w in (subject or "").lower().split() if len(w) > 3}

    def shared(row) -> int:
        return len(words & set((row.subject or "").lower().split()))

    return sorted(finished, key=shared, reverse=True)[:EXAMPLES]


def expect(task) -> dict | None:
    """{hours, note} for the task from the AI, or from the finished tasks' median when its
    answer can't be used. Raises when the AI can't be reached."""
    project = (
        frappe.db.get_value(
            "Project", task.project, ["project_type", "project_name"], as_dict=True
        )
        if task.project
        else None
    ) or frappe._dict()
    finished = finished_like(task, project.project_type)
    median = (
        statistics.median(flt(r.hours) for r in finished)
        if len(finished) >= ENOUGH_TASKS
        else None
    )
    result = call_haiku(
        EXPECT_PROMPT,
        frappe.as_json(
            {
                "task": {
                    "subject": task.subject,
                    "description": frappe.utils.strip_html(task.description or "")[
                        :1500
                    ],
                    "category": task.get("custom_category"),
                    "phase": task.get("custom_phase"),
                },
                "project": {
                    "type": project.project_type or "not set",
                    "name": project.project_name,
                },
                "finished_tasks_median_hours": median,
                "finished_tasks": [
                    {"task": r.subject, "hours": round(flt(r.hours), 2)}
                    for r in _closest(task.subject, finished)
                ],
            }
        ),
        job="task",
    )
    answer = result.get("response") if isinstance(result, dict) else None
    hours = flt(answer.get("hours")) if isinstance(answer, dict) else 0
    if hours > 0:
        note = frappe.utils.strip_html(str(answer.get("reason") or ""))[:300]
    elif median:
        hours, note = median, _("Finished tasks like this one took this long.")
    else:
        return None
    return {"hours": round(min(max(hours, MIN_HOURS), MAX_HOURS), 2), "note": note}


def set_expected(task: str) -> float:
    """Works out the task's expected hours when it has none and no estimate; returns them."""
    doc = frappe.get_doc("Task", task)
    if expected_of(doc) or doc.status not in OPEN_STATUSES:
        return expected_of(doc)
    found = expect(doc)
    if not found:
        return 0.0
    # not a change anyone made: no save, no new version
    frappe.db.set_value(
        "Task",
        doc.name,
        {"expected_hours": found["hours"], "expected_note": found["note"]},
        update_modified=False,
    )
    return found["hours"]


def queue_fill() -> None:
    """Hourly: open tasks without an estimate or expected hours get theirs."""
    from helpdesk.task_estimates import get_settings

    if enabled() and get_settings().ai_task_estimates:
        frappe.enqueue(
            "helpdesk.task_time.fill_expected",
            queue="long",
            timeout=FILL_TIMEOUT,
            job_id="helpdesk-fill-expected-hours",
            deduplicate=True,
        )


def fill_expected(limit: int = FILL_AT_ONCE) -> int:
    """The tasks being worked on first, then the newest. Stops at the first failure: the AI
    is away, and the next hour tries again. Returns how many were set."""
    Task = frappe.qb.DocType("Task")
    names = (
        frappe.qb.from_(Task)
        .select(Task.name)
        .where(
            Task.status.isin(OPEN_STATUSES)
            & (Task.custom_estimated_hours <= 0)
            & (Task.expected_hours <= 0)
        )
        .orderby(Task.status == "Working", order=frappe.qb.desc)
        .orderby(Task.creation, order=frappe.qb.desc)
        .limit(limit)
        .run(pluck=True)
    )
    done = 0
    for name in names:
        try:
            done += bool(set_expected(name))
        except Exception:  # noqa: BLE001 - providers fail in many ways; the next run tries again
            frappe.log_error(
                title="Expected task hours failed", message=frappe.get_traceback()
            )
            break
        frappe.db.commit()  # nosemgrep - each answer is paid for, so it is kept on its own
    return done


# --- noticing -------------------------------------------------------------------------


def step_reached(expected: float, taken: float) -> int | None:
    """The highest step `taken` has passed."""
    if expected <= 0:
        return None
    reached = [s for s in STEPS if taken * 100 >= expected * s]
    if reached and reached[-1] >= ASK_FROM and taken - expected < MIN_OVER:
        reached = [s for s in reached if s < ASK_FROM]
    return reached[-1] if reached else None


def same_hours(a: float, b: float) -> bool:
    return abs(flt(a) - flt(b)) < 0.005


def hours_text(hours: float) -> str:
    """1 h 10 min"""
    minutes = round(flt(hours) * 60)
    whole, rest = divmod(minutes, 60)
    if not whole:
        return _("{0} min").format(rest)
    return _("{0} h {1} min").format(whole, rest) if rest else _("{0} h").format(whole)


def running_tasks(user: str | None = None) -> list[dict]:
    filters = {"custom_timer_start": ("is", "set"), "status": "Working"}
    if user:
        filters["custom_timer_user"] = user
    return frappe.get_all(
        "Task", filters=filters, fields=TASK_FIELDS, limit_page_length=0
    )


def note_step(task: dict) -> None:
    """Writes a warning when the running task passed a step it has none for, and says so."""
    user, expected = timer_user(task), expected_of(task)
    taken = taken_of(task)
    step = step_reached(expected, taken)
    if not user or not step:
        return
    # a changed estimate starts over: its steps are other hours
    known = frappe.get_all(
        WARNING,
        filters={"task": task["name"], "user": user},
        fields=["step", "expected_hours"],
    )
    if any(
        row.step >= step and same_hours(row.expected_hours, expected) for row in known
    ):
        return
    frappe.get_doc(
        {
            "doctype": WARNING,
            "task": task["name"],
            "project": task["project"],
            "user": user,
            "step": step,
            "expected_hours": expected,
            "taken_hours": taken,
        }
    ).insert(ignore_permissions=True)
    _tell_person(task, user, step, expected, taken)


def _tell_person(task, user: str, step: int, expected: float, taken: float) -> None:
    from helpdesk.work_reminders import notify_users

    if step < ASK_FROM:
        text = _("{0} of the {1} expected are used: {2}")
    else:
        text = _("{0} so far, {1} expected. Say what is taking the time: {2}")
    notify_users(
        [user],
        "Task",
        task["name"],
        text.format(hours_text(taken), hours_text(expected), task["subject"]),
        once=False,
        # in the hub and on their phone: an email would arrive after the moment has passed
        chat_or_email=False,
    )


def watch() -> None:
    """Every five minutes: running timers against their expected time, and the managers of
    those far over it."""
    if not enabled():
        return
    for task in running_tasks():
        note_step(task)
    tell_managers()


def managers_of(task: str, but: str) -> list[str]:
    return [
        u for u in frappe.get_doc("Task", task).leads_or_managers() if u and u != but
    ]


def tell_managers() -> None:
    """The far-over tasks nobody was told about yet: with the reason as soon as there is one,
    without it once the person has had half an hour."""
    rows = frappe.get_all(
        WARNING,
        filters={"step": (">=", TELL_FROM), "manager_told": 0},
        fields=["name", "task", "user", "expected_hours", "taken_hours", "creation"],
    )
    for row in rows:
        reason = latest_reason(row.task, row.user)
        waited = (now_datetime() - get_datetime(row.creation)).total_seconds() / 60
        if reason or waited >= WAIT_FOR_REASON_MINUTES:
            _tell_manager(row, reason)


def _tell_manager(row, reason) -> None:
    from helpdesk.work_reminders import notify_users

    text = _("{0} has spent {1} on {2}, {3} expected. {4}").format(
        get_fullname(row.user),
        hours_text(row.taken_hours),
        frappe.db.get_value("Task", row.task, "subject"),
        hours_text(row.expected_hours),
        _("They say: {0}").format(reason_text(reason))
        if reason
        else _("They haven't said why yet."),
    )
    notify_users(managers_of(row.task, row.user), "Task", row.task, text, once=False)
    frappe.db.set_value(WARNING, row.name, "manager_told", 1, update_modified=False)


def latest_reason(task: str, user: str):
    rows = frappe.get_all(
        WARNING,
        filters={"task": task, "user": user, "reason": ("is", "set")},
        fields=["reason", "note"],
        order_by="answered_on desc",
        limit=1,
    )
    return rows[0] if rows else None


def reason_text(row) -> str:
    return f"{_(row.reason)}: {row.note}" if row.note else _(row.reason)


# --- the question ---------------------------------------------------------------------


def questions_for(user: str) -> list[dict]:
    """The person's running tasks past their expected time without a reason for the step they
    are at, the furthest over first."""
    if not enabled():
        return []
    asked = []
    for task in running_tasks(user):
        note_step(task)
        expected = expected_of(task)
        rows = frappe.get_all(
            WARNING,
            filters={"task": task["name"], "user": user, "step": (">=", ASK_FROM)},
            fields=["name", "step", "reason", "expected_hours"],
            order_by="creation desc, step desc",
            limit=1,
        )
        if not rows or rows[0].reason:
            continue
        # the estimate was raised since: there is nothing to explain any more
        if not same_hours(rows[0].expected_hours, expected):
            continue
        taken = taken_of(task)
        asked.append(
            {
                "name": rows[0].name,
                "task": task["name"],
                "subject": task["subject"],
                "project": task["project"],
                "project_name": frappe.get_cached_value(
                    "Project", task["project"], "project_name"
                )
                if task["project"]
                else None,
                "expected": expected,
                "taken": taken,
                "over": round(taken - expected, 2),
                "basis": None
                if flt(task["custom_estimated_hours"])
                else task["expected_note"],
            }
        )
    return sorted(asked, key=lambda q: q["taken"] / q["expected"], reverse=True)


def answer(
    user: str,
    name: str,
    reason: str,
    note: str = "",
    proposed_hours: float = 0,
    stop: bool = False,
) -> dict:
    """What is taking the time. `stop` pauses the task's timer too."""
    from helpdesk.tasky.api import notify_task_list
    from helpdesk.work_reminders import notify_users

    doc = frappe.get_doc(WARNING, name)
    if doc.user != user:
        frappe.throw(
            _("Only the person working on it can answer."), frappe.PermissionError
        )
    if doc.reason:
        frappe.throw(_("This is answered already."))
    if not reason:
        frappe.throw(_("Choose what is taking the time."))
    task = frappe.get_doc("Task", doc.task)
    task.check_permission("write")
    doc.reason = reason
    doc.note = note
    doc.proposed_hours = round(flt(proposed_hours), 2)
    doc.taken_hours = taken_of(task)
    doc.answered_on = now_datetime()
    doc.save(ignore_permissions=True)
    task.add_comment(
        "Info",
        frappe.utils.escape_html(
            _("{0} spent, {1} expected. {2}").format(
                hours_text(doc.taken_hours),
                hours_text(doc.expected_hours),
                reason_text(doc),
            )
        ),
    )
    if doc.reason == TOO_SHORT:
        notify_users(
            managers_of(doc.task, user),
            "Task",
            doc.task,
            _("{0} says this needs {1}, not {2}: {3}").format(
                get_fullname(user),
                hours_text(doc.proposed_hours),
                hours_text(doc.expected_hours),
                task.subject,
            ),
            once=False,
        )
    if doc.step >= TELL_FROM and not doc.manager_told:
        _tell_manager(doc, doc)
    if stop and task.custom_timer_start and timer_user(task.as_dict()) == user:
        pause_timer(task.name, user)
        notify_task_list(task.name)
    return {"name": doc.name}


def agree(user: str, name: str) -> dict:
    """The project's lead or manager makes the proposed hours the task's estimate. The task is
    left out of the time figures: what it was measured by was wrong."""
    from helpdesk.work_reminders import notify_users

    doc = frappe.get_doc(WARNING, name)
    if doc.reason != TOO_SHORT or doc.agreed_by:
        frappe.throw(_("There are no proposed hours waiting on this."))
    if doc.user == user or not can_decide_extra_hours(doc.project, user):
        frappe.throw(
            _("Only the project's manager or lead can agree the hours."),
            frappe.PermissionError,
        )
    task = frappe.get_doc("Task", doc.task)
    task.custom_estimated_hours = doc.proposed_hours
    task.save(ignore_permissions=True)
    doc.db_set("agreed_by", user, update_modified=False)
    notify_users(
        [doc.user],
        "Task",
        task.name,
        _("{0} is agreed for {1}.").format(
            hours_text(doc.proposed_hours), task.subject
        ),
        once=False,
    )
    return {"estimated_hours": doc.proposed_hours}


def of_task(doc) -> dict:
    """What the task's details show: {expected, estimated, taken, basis, answers}."""
    rows = frappe.get_all(
        WARNING,
        filters={"task": doc.name, "reason": ("is", "set")},
        fields=[
            "name",
            "user",
            "reason",
            "note",
            "expected_hours",
            "taken_hours",
            "proposed_hours",
            "agreed_by",
            "answered_on",
        ],
        order_by="answered_on desc",
    )
    for row in rows:
        row.by = get_fullname(row.user)
        row.can_agree = (
            row.reason == TOO_SHORT
            and not row.agreed_by
            and row.user != frappe.session.user
            and can_decide_extra_hours(doc.project)
        )
    return {
        "expected": expected_of(doc),
        "estimated": bool(flt(doc.custom_estimated_hours)),
        "taken": taken_of(doc),
        "basis": doc.get("expected_note"),
        "answers": rows,
    }


# --- performance ----------------------------------------------------------------------


def report(start, end, users: list[str]) -> list[dict]:
    """Per person: what their tasks finished in the period were expected to take, what they
    took, the reason given most, and their overtime. A shared task counts in equal parts. Left
    out: tasks without an expected time or hours, and those whose time was agreed too short."""
    from helpdesk import overtime

    wanted = set(users)
    if not wanted:
        return []
    tasks = frappe.get_all(
        "Task",
        filters={
            "status": "Completed",
            "completed_on": ("between", [str(start), str(end)]),
            "custom_actual_hours": (">", 0),
        },
        fields=[
            "name",
            "_assign",
            "custom_estimated_hours",
            "expected_hours",
            "custom_actual_hours",
        ],
        limit_page_length=0,
    )
    answers = frappe.get_all(
        WARNING,
        filters={
            "answered_on": ("between", [f"{start} 00:00:00", f"{end} 23:59:59"]),
            "reason": ("is", "set"),
        },
        fields=["user", "reason"],
        limit_page_length=0,
    )
    too_short = set(
        frappe.get_all(WARNING, filters={"agreed_by": ("is", "set")}, pluck="task")
    )
    people = defaultdict(lambda: {"tasks": 0, "over": 0, "expected": 0.0, "taken": 0.0})
    for task in tasks:
        expected = expected_of(task)
        assigned = frappe.parse_json(task._assign or "[]")
        if not expected or not assigned or task.name in too_short:
            continue
        for user in wanted.intersection(assigned):
            row = people[user]
            row["tasks"] += 1
            row["over"] += flt(task.custom_actual_hours) > expected
            row["expected"] += expected / len(assigned)
            row["taken"] += flt(task.custom_actual_hours) / len(assigned)
    reasons = defaultdict(Counter)
    for row in answers:
        reasons[row.user][row.reason] += 1
    extra = overtime.totals(start, end)
    rows = []
    for user in wanted:
        if user not in people and user not in reasons and user not in extra:
            continue
        row = people[user]
        given = reasons[user].most_common(1)
        rows.append(
            {
                "user": user,
                "full_name": get_fullname(user),
                "tasks": row["tasks"],
                "over": row["over"],
                "expected": round(row["expected"], 2),
                "taken": round(row["taken"], 2),
                "percent": round(row["taken"] * 100 / row["expected"])
                if row["expected"]
                else None,
                "overtime_asked": extra.get(user, {}).get("asked", 0),
                "overtime_approved": extra.get(user, {}).get("approved", 0),
                "reason": given[0][0] if given else None,
                "reason_count": given[0][1] if given else 0,
            }
        )
    return sorted(rows, key=lambda r: (-(r["percent"] or 0), r["full_name"]))
