"""A task's timer, kept day by day, inside the work day.

Every stretch the timer runs (Start to Pause, or to the task leaving In progress, going on
hold or being completed) is saved as an HD Task Time Session, clipped to the work windows
(helpdesk.work_hours: nothing before the day starts, at lunch, after it ends or on a day
off), so the time knows the day it was worked and never exceeds it. Completing the task
offers those days with their hours (`completion_days`), and the timesheet gets one row per
day (tasky.api.complete_task). A person can run several timers at once, and a scheduler job
pauses every timer when a window closes (`stop_timers_outside_work_hours`).
See docs/workspace-pages.md, "Hours by day".
"""

from datetime import date, datetime
from itertools import pairwise

import frappe
from frappe import _
from frappe.query_builder.functions import Date, IfNull, Sum
from frappe.utils import (
    add_to_date,
    cint,
    flt,
    get_datetime,
    getdate,
    now,
    now_datetime,
)

from helpdesk.work_calendar import day_off_reason
from helpdesk.work_hours import (
    clip_to_windows,
    day_label,
    day_limit,
    hours_between,
    in_work_window,
    max_hours,
    work_windows,
)

SESSION = "HD Task Time Session"
# banked time with no sessions behind it (from before sessions were kept) below this is rounding
UNTRACKED_MIN_HOURS = 0.05
# slack for hours kept to two decimals
TOLERANCE = 0.01
# working days back hours may be typed in for, until HD Work Settings says otherwise
DEFAULT_HAND_ENTRY_DAYS = 7
# how far back the search for those days goes without a task, whose creation bounds it
MANUAL_LOG_MAX_DAYS = 366


def record_session(
    task: str, start, end=None, user: str | None = None, settled: bool = False
) -> float:
    """Save the timer's stretch from `start` to `end` (now), one row per work window it
    touched, and return the hours kept. Time outside the work day is not kept, and neither
    is time beyond what the day has left for the person (`day_left`).

    `settled` keeps it for the record without offering it at completion: a stretch that
    ended with the task cancelled was never banked, as before sessions were kept."""
    start = get_datetime(start)
    end = get_datetime(end) if end else now_datetime()
    user = user or frappe.session.user
    kept = 0.0
    for piece_start, piece_end in clip_to_windows(start, end):
        left = day_left(user, piece_start.date())
        if left < TOLERANCE:
            continue
        if hours_between((piece_start, piece_end)) > left:
            piece_end = add_to_date(piece_start, hours=left)
        hours = round(hours_between((piece_start, piece_end)), 2)
        frappe.get_doc(
            {
                "doctype": SESSION,
                "task": task,
                "user": user,
                "started_at": piece_start,
                "ended_at": piece_end,
                "hours": hours,
                "logged": 1 if settled else 0,
            }
        ).insert(ignore_permissions=True)
        kept += hours
    return round(kept, 2)


def counted_hours(start, end=None) -> float:
    """The hours of the stretch that fall in the work day, before any daily cap."""
    pieces = clip_to_windows(start, end or now_datetime())
    return round(sum(hours_between(p) for p in pieces), 2)


def timesheet_hours(user: str, day) -> float:
    """Hours in the person's draft and submitted timesheets on `day`, without approved
    overtime, which has its own sheet (docs/overtime.md)."""
    log = frappe.qb.DocType("Timesheet Detail")
    sheet = frappe.qb.DocType("Timesheet")
    logged = (
        frappe.qb.from_(log)
        .join(sheet)
        .on(sheet.name == log.parent)
        .select(Sum(log.hours))
        .where(
            (log.parenttype == "Timesheet")
            & (sheet.docstatus < 2)
            & (sheet.owner == user)
            & (IfNull(sheet.overtime_sheet, "") == "")
            & (Date(log.from_time) == getdate(day))
        )
        .run()[0][0]
    )
    return flt(logged)


def unlogged_hours(user: str, day, exclude_task: str | None = None) -> float:
    """Hours of the person's timer sessions on `day` that are in no timesheet yet."""
    session = frappe.qb.DocType(SESSION)
    query = (
        frappe.qb.from_(session)
        .select(Sum(session.hours))
        .where(
            (session.user == user)
            & (session.logged == 0)
            & (Date(session.started_at) == getdate(day))
        )
    )
    if exclude_task:
        query = query.where(session.task != exclude_task)
    return flt(query.run()[0][0])


def day_logged_hours(user: str, day, exclude_task: str | None = None) -> float:
    """What the person has on `day`: hours in their timesheets plus timer sessions not
    yet in one (apart from those of `exclude_task`, which a completion replaces)."""
    return timesheet_hours(user, day) + unlogged_hours(user, day, exclude_task)


def day_left(user: str, day, exclude_task: str | None = None) -> float:
    """Hours the person can still put on `day`: what the day holds less what they have."""
    return max(day_limit(day) - day_logged_hours(user, day, exclude_task), 0.0)


def hand_entry_days() -> int:
    """How many working days before today hours may be typed in for (HD Work Settings;
    7 until it is set, and never less than 1)."""
    days = cint(frappe.db.get_single_value("HD Work Settings", "hand_entry_days"))
    return days if days > 0 else DEFAULT_HAND_ENTRY_DAYS


def working_days_before(today, since, count: int) -> list[date]:
    """The `count` working days before `today`, latest first: Friday first on a Monday,
    the day before a holiday after it. A day counts as the daily cap counts it, by its work
    hours: a working day whose SLA lists no hours (a Saturday) is skipped. The search stops
    at `since` (the task's creation: no hours go on a day before it), so there may be
    fewer."""
    today, since = getdate(today), getdate(since)
    found = []
    day = getdate(add_to_date(today, days=-1))
    while day >= since and len(found) < count:
        if max_hours(day) > 0:
            found.append(day)
        day = getdate(add_to_date(day, days=-1))
    return found


def oldest_hand_entry_day(today, since) -> date:
    """The earliest day hours may be typed in for: the last of the `hand_entry_days`
    working days before `today` (owner's request, 2026-11-03: it used to be only the day
    before), or `today` when there are none since `since`."""
    days = working_days_before(today, since, hand_entry_days())
    return days[-1] if days else getdate(today)


def timer_allowance(tracked: float) -> float:
    """What may be logged for a day the timer recorded `tracked` hours on: the dialog offers
    it to the nearest quarter hour (never 0), so that is allowed too."""
    if tracked <= 0:
        return 0.0
    return max(tracked, round(tracked * 4) / 4, 0.25)


def check_hand_entered(task_doc, user: str, worked: list[tuple], reason: str | None):
    """Refuse hours that don't fit the days: [(date, hours)] for `task_doc` by `user`.

    A day takes at most what is left of its work hours (hours already in the person's
    timesheets and timers count). Only today and the last `hand_entry_days` working days
    can be filled in by hand; an older day only up to what the task's timer recorded on
    it, the stretch still running included (as the dialog rounds it), unless a System
    Manager gives a `reason`."""
    today = getdate()
    oldest = oldest_hand_entry_day(today, task_doc.creation)
    tracked: dict = {}
    for row in unlogged_sessions(task_doc.name):
        day = getdate(row.started_at)
        tracked[day] = tracked.get(day, 0) + flt(row.hours)
    # the stretch still running is offered by the dialog too (`completion_days`)
    if task_doc.get("custom_timer_start"):
        for piece in clip_to_windows(task_doc.custom_timer_start, now_datetime()):
            day = piece[0].date()
            tracked[day] = tracked.get(day, 0) + hours_between(piece)
    override = "System Manager" in frappe.get_roles(user) and bool(
        (reason or "").strip()
    )
    for day, hours in worked:
        label = frappe.utils.formatdate(day)
        allowed = timer_allowance(tracked.get(day, 0))
        if day < oldest and not override and hours > allowed + TOLERANCE:
            if allowed:
                frappe.throw(
                    _(
                        "{0} is too long ago to enter more hours by hand: the timer recorded {1} h on it, so you can log at most {2} h. Hours can be typed in from {3} to today."
                    ).format(
                        label,
                        f"{round(tracked[day], 2):g}",
                        f"{allowed:g}",
                        frappe.utils.formatdate(oldest),
                    )
                )
            frappe.throw(
                _(
                    "{0} is too long ago to enter hours by hand: the timer recorded nothing on it. Hours can be typed in from {1} to today; ask a System Manager for an older day."
                ).format(label, frappe.utils.formatdate(oldest))
            )
        check_day_left(user, day, hours, exclude_task=task_doc.name)


def check_day_left(user: str, day, hours: float, exclude_task: str | None = None):
    """Refuse `hours` over what the person can still put on `day` (`day_left`)."""
    left = day_left(user, day, exclude_task)
    if hours <= left + TOLERANCE:
        return
    label = frappe.utils.formatdate(day)
    if not day_limit(day):
        frappe.throw(
            _(
                "{0} is not a working day. Time worked on it goes on an overtime sheet, in Timesheets."
            ).format(label)
        )
    frappe.throw(
        _(
            "{0}: you can log at most {1} h more. A working day is {2} h, and you have {3} h on it already. Time past that goes on an overtime sheet, in Timesheets."
        ).format(
            label,
            f"{round(left, 2):g}",
            f"{day_limit(day):g}",
            f"{round(day_limit(day) - left, 2):g}",
        )
    )


def manual_log_days(user: str) -> dict:
    """The days the Log time dialog takes: {today, oldest, left}. `left` is {date: hours
    the person can still put on it} for today and the last `hand_entry_days` working days."""
    today = getdate()
    back = working_days_before(
        today, add_to_date(today, days=-MANUAL_LOG_MAX_DAYS), hand_entry_days()
    )
    return {
        "today": str(today),
        "oldest": str(back[-1] if back else today),
        "left": {str(day): round(day_left(user, day), 2) for day in [today, *back]},
    }


def check_manual_log(user: str, day, hours: float):
    """Refuse a manual timesheet's `hours` on a day too long ago or already full."""
    today = getdate()
    oldest = oldest_hand_entry_day(today, add_to_date(today, days=-MANUAL_LOG_MAX_DAYS))
    if day < oldest:
        frappe.throw(
            _(
                "{0} is too long ago to log time on. Hours can be typed in from {1} to today."
            ).format(frappe.utils.formatdate(day), frappe.utils.formatdate(oldest))
        )
    check_day_left(user, day, hours)


def timer_user(task: dict) -> str | None:
    """Whose timer it is: who started it, else the task's only assignee."""
    if task.get("custom_timer_user"):
        return task["custom_timer_user"]
    assignees = frappe.parse_json(task.get("_assign") or "[]")
    return assignees[0] if len(assignees) == 1 else None


def pause_timer(task: str, user: str | None = None, end=None) -> float:
    """Pause the task's timer: save its stretch (to `end`, now by default) and bank the
    hours; the task stays in progress. Returns the hours banked (0 when it wasn't running)."""
    start, actual, paused = frappe.db.get_value(
        "Task",
        task,
        ["custom_timer_start", "custom_actual_hours", "custom_timer_elapsed"],
    )
    if not start:
        return 0.0
    hours = record_session(task, start, end, user=user)
    frappe.db.set_value(
        "Task",
        task,
        {
            "custom_timer_start": None,
            "custom_timer_user": None,
            "custom_actual_hours": flt(actual) + hours,
            "custom_timer_elapsed": flt(paused) + hours,
        },
    )
    return hours


def begin_timer(task: str, user: str, strict: bool = True) -> None:
    """Start the task's timer for the person; their other running timers keep running (people
    work several tasks at once). Outside the work day it is refused (`strict`) or left
    paused."""
    if not in_work_window(now_datetime()):
        if strict:
            frappe.throw(
                _(
                    "The work day is over. Timers run during work hours only, so start it again when you resume."
                )
            )
        return
    frappe.db.set_value(
        "Task", task, {"custom_timer_start": now(), "custom_timer_user": user}
    )


def stop_timers_outside_work_hours() -> list[str]:
    """Scheduler job: pause every running timer whose work window (the day, or the stretch
    before lunch) has closed, at that window's end, and tell its person. A run missed at
    the close (the scheduler down overnight) still stops it there once it runs, even inside
    the next window, so the days after aren't counted as worked. Safe to run often.
    Returns the tasks paused."""
    from helpdesk.tasky.api import notify_task_list

    now_ = now_datetime()
    paused = []
    rows = frappe.get_all(
        "Task",
        filters={"custom_timer_start": ("is", "set")},
        fields=[
            "name",
            "subject",
            "custom_timer_start",
            "custom_timer_user",
            "_assign",
        ],
        limit_page_length=0,
    )
    for row in rows:
        worked = clip_to_windows(row.custom_timer_start, now_)
        if worked and worked[0][1] >= now_:
            continue  # still in the window it started in
        if not worked and in_work_window(now_):
            continue  # started ahead of the clock: nothing has closed on it
        stop_at = worked[0][1] if worked else now_
        user = timer_user(row)
        pause_timer(row.name, user, stop_at)
        paused.append(row.name)
        notify_timer_stopped(row, user, stop_at)
        notify_task_list(row.name)
    return paused


def notify_timer_stopped(task: dict, user: str | None, at) -> None:
    from helpdesk.work_reminders import notify_users

    users = [user] if user else frappe.parse_json(task.get("_assign") or "[]")
    notify_users(
        users,
        "Task",
        task["name"],
        _("Your timer on {0} stopped at {1}. Start it again when you resume.").format(
            task["subject"], day_label(at)
        ),
        once=False,
    )


def running_hours(user: str, day) -> float:
    """Hours so far on `day` of the person's timers that are still running."""
    rows = frappe.get_all(
        "Task",
        filters={"custom_timer_start": ("is", "set"), "custom_timer_user": user},
        pluck="custom_timer_start",
        limit_page_length=0,
    )
    return sum(
        hours_between(piece)
        for start in rows
        for piece in clip_to_windows(start, now_datetime())
        if piece[0].date() == getdate(day)
    )


def day_progress(user: str) -> dict:
    """The person's work day so far, for My board's progress bar.

    On a day off only {working: False, day_off} (why, in words). Otherwise `target` is the
    day's own work hours (`max_hours`: 10:00 to 18:00 less lunch is 7), `logged` what is in
    timesheets, `on_timers` what timers recorded and no timesheet has yet (as far as the
    daily cap lets it be logged) and `pace` the hours that keep up with the target by now: it
    grows evenly over the work day and waits during lunch, when `break_until` is set."""
    now_ = now_datetime()
    today = now_.date()
    target = max_hours(today)
    if not target:
        return {"working": False, "day_off": day_off_reason(today)}
    windows = work_windows(today)
    logged = timesheet_hours(user, today)
    on_timers = unlogged_hours(user, today) + running_hours(user, today)
    gone = sum(hours_between(p) for p in clip_to_windows(windows[0][0], now_))
    whole = sum(hours_between(w) for w in windows)
    resumes = [
        after[0] for before, after in pairwise(windows) if before[1] <= now_ < after[0]
    ]
    return {
        "working": True,
        "starts_at": str(windows[0][0]),
        "ends_at": str(windows[-1][1]),
        "break_until": str(resumes[0]) if resumes else None,
        "ended": now_ >= windows[-1][1],
        "target": target,
        "logged": round(logged, 2),
        "on_timers": round(min(on_timers, max(target - logged, 0)), 2),
        "pace": round(target * gone / whole, 2),
    }


def unlogged_sessions(task: str) -> list:
    """The task's timer stretches not yet in a timesheet, earliest first."""
    session = frappe.qb.DocType(SESSION)
    return (
        frappe.qb.from_(session)
        .select(session.name, session.started_at, session.ended_at, session.hours)
        .where(session.task == task)
        .where(session.logged == 0)
        .orderby(session.started_at)
        .run(as_dict=True)
    )


def completion_days(task_doc, user: str | None = None) -> dict:
    """The hours to offer when completing the task: {today, yesterday, oldest, days, left}.

    `days` has one entry per day it was worked: {date, hours, from_time (the day's first
    start, or None)}, from the unlogged sessions, the stretch still running (inside the work
    day) and any banked time that has no sessions behind it (tracked before sessions were
    kept), which goes on today. `oldest` is the earliest day hours may be typed in for
    (`oldest_hand_entry_day`). `left` is {date: hours the person can still put on that
    day} for those days, today and the working days back to `oldest` ("x h left today").
    """
    user = user or frappe.session.user
    days: dict[str, dict] = {}

    def add(day: str, hours: float, starts_at=None):
        entry = days.setdefault(day, {"date": day, "hours": 0.0, "from_time": None})
        entry["hours"] += hours
        if starts_at and (not entry["from_time"] or starts_at < entry["from_time"]):
            entry["from_time"] = starts_at

    sessions = unlogged_sessions(task_doc.name)
    for row in sessions:
        add(str(getdate(row.started_at)), flt(row.hours), get_datetime(row.started_at))
    if task_doc.get("custom_timer_start"):
        for piece in clip_to_windows(task_doc.custom_timer_start, now_datetime()):
            add(str(piece[0].date()), hours_between(piece), piece[0])
    untracked = flt(task_doc.get("custom_timer_elapsed")) - sum(
        flt(r.hours) for r in sessions
    )
    if untracked >= UNTRACKED_MIN_HOURS:
        add(str(getdate()), untracked)

    today = getdate()
    back = working_days_before(today, task_doc.creation, hand_entry_days())
    yesterday = back[0] if back else today
    oldest = back[-1] if back else today
    shown = {str(today), *(str(d) for d in back), *days}
    # the site's today, so the dialog checks dates against the same day the server does
    return {
        "today": str(today),
        "yesterday": str(yesterday),
        "oldest": str(oldest),
        "days": [
            {
                "date": e["date"],
                "hours": round(e["hours"], 2),
                "from_time": str(e["from_time"]) if e["from_time"] else None,
            }
            for e in sorted(days.values(), key=lambda e: e["date"])
            if round(e["hours"], 2) > 0
        ],
        "left": {
            day: round(day_left(user, day, exclude_task=task_doc.name), 2)
            for day in sorted(shown)
        },
    }


def nothing_left_to_log(days: dict) -> bool:
    """Whether a completion has no hours it could log, from `completion_days`: today is full
    (or a day off) and no day the timer ran has room for its hours. The task can then be
    completed without hours; the time worked goes on an overtime sheet."""
    left = days["left"]
    return left[days["today"]] <= TOLERANCE and not any(
        min(day["hours"], left[day["date"]]) > TOLERANCE for day in days["days"]
    )


def first_start_on(task: str, day) -> datetime | None:
    """When the task's timer first started on `day`, among its unlogged sessions."""
    day = getdate(day)
    starts = [
        get_datetime(r.started_at)
        for r in unlogged_sessions(task)
        if getdate(r.started_at) == day
    ]
    return min(starts) if starts else None


def mark_logged(task: str, timesheet: str | None, day=None) -> None:
    """The task's sessions (on `day`, when given) are in this timesheet now, so a later
    completion starts afresh."""
    session = frappe.qb.DocType(SESSION)
    query = (
        frappe.qb.update(session)
        .set(session.logged, 1)
        .set(session.timesheet, timesheet)
        .where(session.task == task)
        .where(session.logged == 0)
    )
    if day:
        query = query.where(Date(session.started_at) == frappe.utils.getdate(day))
    query.run()
