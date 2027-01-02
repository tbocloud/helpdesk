# Overtime sheets

Owner's request, 2026-12-31: past eight hours nothing could be entered at all. Time over the normal
day now goes on a sheet of its own, and the hub looks into whether it was needed.

Server: `helpdesk/overtime.py`, `helpdesk/api/task_time.py`. Screen: Timesheets > **Overtime**
(`OvertimePanel.vue`, `OvertimeSheetCard.vue`, `OvertimeDialog.vue`).

## The normal day

A day's timesheets hold **8 hours** (`work_hours.day_limit`: HD Work Settings' Most Hours a Day, or
the day's start to its end when that is shorter). The lunch break is not taken off, so someone who
worked through it can log it. The day's *target* stays the work hours without lunch (7 at 10:00 to
18:00, `max_hours`), and timers still run in work hours only.

**A task can still be completed when the day is full** (2027-01-02: people couldn't close a task
after 18:00). When today takes no more hours and no day its timer ran has room for them
(`time_sessions.nothing_left_to_log`), the Complete task dialog offers **Complete without adding
hours**, ticked to start with (`complete_task` with `without_hours`). The note goes on the task's
timeline, and the time on an overtime sheet. With any room left, hours are asked for as before.

## Asking

**Overtime sheet** takes a day (today or as far back as hours can be typed in), when it started,
the tasks with the time and what was done, and why it could not wait. Refused:

- time inside the work day, lunch included: that is what the timesheet is for
- time not worked yet, more than 12 hours, or overlapping another of the person's sheets

It is an **HD Overtime Sheet**, `Waiting`. It counts nowhere yet. The person can take it back until
it is decided.

## Deciding

The lead or managers of any of its projects, a Project Manager on their team (as for
docs/extra-hours.md) and administrators decide, never the person who asked. The projects' leads
(managers without one, else the Agent Managers) are told, with a link to the sheet.

- **Approve**, or **Approve part of it** with hours per task and a note: the approved hours become
  one submitted timesheet of the person (`Timesheet.overtime_sheet`) and count on the tasks. They
  need no second approval for being over a task's estimate.
- **Decline** needs a note.

An overtime timesheet never uses up the day's normal hours (`timesheet_hours`), counts whole in
the Scoreboard's hours (`logged_hours`), and is what the HR and Project reports show as overtime,
with older hours past the day's limit.

## Was it needed?

`look_into` runs in the background after a sheet is sent and keeps `points`, a `verdict` (Fair,
Mostly fair, Check) and a line on why. Only those who decide see them, and nothing is decided by
them. The points:

- the normal day: was it full (within half an hour of the target)?
- a task due by the next day, overdue, or urgent
- a task past one and a half times its expected time (docs/task-time.md)
- updates the person saved on the tasks in that time; none is only noted, since much work leaves
  no trace in the hub
- overtime on three or more other days in the two weeks before

The AI weighs the points with the person's reason. Without it, the points alone give the verdict.

## Tests

`helpdesk/tests/test_overtime.py`.
