# HR monthly report

HR → HR report (`/reports/hr`, route `HrReport`): every active agent's tasks, time,
leave and cost for one month (or a custom date range) against the period before, with a PDF. It follows the
"HR Department Monthly Performance Report" template (74 items in 7 sections). Its siblings
are the Digital Marketing report ([dm-monthly-report.md](dm-monthly-report.md)) and the
Finance report ([finance-monthly-report.md](finance-monthly-report.md)), each its own item
under Reports in the sidebar. Today's HR at a glance (leave, hiring, payroll, anniversaries)
is the HR dashboard ([hr-dashboard.md](hr-dashboard.md)), which links here.

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

`hr_report.can_see_report` = `performance.sees_everyone`: tasky admins, System Managers,
Agent Managers, HR Managers and HR Users (`can_see_hr_report` in `auth.get_user`,
`canSeeHrReport` in the store; the route, the sidebar item and both endpoints check it).

The ERP site decides the rest, as the signed-in person (`acting_user`):

- the ERP part at all: HR Manager, HR User or System Manager there;
- leave reasons are never shown: the hub leaves out the reason the ERP site sends, for
  everyone (the owner, 2026-12-15);
- salaries and everything priced from them (project cost, margin, salary vs value of
  work): HR Manager or System Manager there (`access.salaries`).

Without them the page and the PDF say "Restricted" / "HR only", never 0.

## Where the numbers come from

| Part | Source |
| --- | --- |
| Total employees and the people listed | the active Employee records: the ERP site's (`get_hr_data` sent without `users`, so all of the active company's, docs/companies.md), else the hub's own Employee records (none today). Without either the headcount reads "—" with the reason and the people table falls back to the active agents, for their work. An Employee's hub work is found through its user; one without a hub account is listed with none. Last month's headcount: the same records that had joined by then |
| Team (team-wise timeliness) | the department, else the person's first enabled HD Team |
| Tasks | Tasks with an assignee due in the month (or, with no due date, made in it), cancelled left out: the Digital report's rule for every department |
| Hours | `team_dashboard.logged_hours` (a day never counts for more than the work day), so the report and the Scoreboard agree |
| Billable | the share of the month's logged hours with `custom_billable` |
| Overtime | per person and day, what was logged past `work_hours.day_limit(day)` (raw hours), and the approved overtime sheets (docs/overtime.md) |
| Working days | days of the month (up to today for this month) with `max_hours(day) > 0`: the hub calendar's weekly offs, Saturdays off and holidays excluded |
| Leave | HD Leave (the ERP's approved leave, mirrored), counted on working days, half days 0.5; the ERP's Leave Applications (type) when it answers; the reason given is never shown |
| Balances, attendance, salaries, project amounts | TBO Smart `hub_reports.get_hr_data` (docs/hub-leads-api.md §2.36) |

An ERP site without the method answers nothing (`call_if_deployed` → None) and the page
says the ERP needs the latest TBO Smart; a refused or unreachable one gives its reason. The
hub's own numbers show either way. The previous month is hub-only (no second ERP call).

## The formulas

- **Timely completion %** = on time ÷ (on time + late), over completed tasks with a due date.
- **Average delay** = mean days late of the tasks completed late.
- **Overdue** = tasks of the month not done by its last day and due before
  `work_calendar.period_cutoff()` (the day after its last day; today while it runs). A task is
  done when completed by the month's last day (`work_calendar.done_by`), so a past month shows
  its tasks as they were when it ended, not as they are now (2026-12-15). Projects' hours are
  those logged by the month's end. Still today's: the employee list, teams, project status,
  estimates and value.
- **Available hours** = the working days' hours less the hours of leave on them.
- **Utilization %** = hours ÷ available hours.
- **Timesheet compliance %** = working days with a timesheet ÷ working days not on leave.
- **Rework rate** = completed tasks sent back on review or reopened ÷ completed.
- **Performance score** (0–100) = average of completion %, timely % and compliance %
  (the ones that exist); none for someone with no tasks and no hours. Levels are the
  Digital report's `RATINGS`: 90 Excellent, 75 Good, 60 Average, else Needs improvement.
  The team's score averages the people who had tasks or hours.
- **Workload**: tasks against the team's average; ≥ 1.5× heavy, ≤ 0.5× light.
- **Top performers**: the 3 best scores among people with tasks. **Needs support**: score
  below 60 with tasks, or 3+ overdue; with the reasons.
- **Hour cost** = monthly gross ÷ the whole month's work hours.
- **Project cost (month)** = Σ person's hours on it × their hour cost.
- **Project value (month)**: a Monthly project's amount (the TBO Proposal's quotation
  grand total; Monthly when a quotation item's UOM is monthly); a fixed one spread over its
  expected months (`month_diff`), unknown without both dates.
- **Margin** = value − cost; **cost ratio** = cost ÷ value. Up to 70% healthy, up to 100%
  tight, above it a loss.
- **Value of work** (per person) = Σ project value × their share of its hours this month.
- **Estimated vs actual hours**: the project's tasks' `custom_estimated_hours` (every task
  but cancelled, whenever due) against all hours logged on it since it began, up to the
  month's end.

## Section 7: the review

`hr_report.review()` gives items 67–71 as a report, not prose: for each summary (overall
employee performance, attendance and leave, task completion and delay, project cost
efficiency, workload and utilization) its figures this month and last month, a tone only
where the colour says how it went (with the figure beside it), and a note only where a
figure needs a name or a reason (projects that lost money, the heaviest loads, why costs
are missing). Worked out from the numbers above, no AI. Attendance & leave shows only the
leave taken (days, on working days) against last month; the count of people on leave and the
days with a timesheet were dropped as confusing (2026-12-15). Timesheet compliance still counts
in each person's score and shows on the Overview. Items 72–74 (observations, areas to
improve, next month's priorities) are left out on purpose. The page shows a card with a
small table per summary; the PDF the same cards, three to a row.

Each row carries a `drill` key (`ReviewDrill` in `hrReport.ts`). On the page a row is a
button that opens the side panel with what is behind the figure: rows that match an
Overview tile (score, leave, tasks due, late, overdue, on time, hours) open that tile's
panel; the rest open their own list — the people rated, those rated Good or better, days
with a timesheet per person (lowest first), the finished tasks, people with work sent back,
the projects (all, costed, healthy, tight, loss; with no costs the panel says why),
available hours used, overtime and heavy loads per person. The card grid is
`desk/src/pages/reports/ReviewCards.vue`, shared with the Finance review.

## The page

`desk/src/pages/reports/HrReport.vue`, sections in `desk/src/pages/reports/hr/`
(Overview, People, Leave, Timeliness, Metrics, Review), types and formatting in
`hr/hrReport.ts`. Query: `?month=YYYY-MM&department=&employee=&section=`, or
`?month=custom&from=YYYY-MM-DD&to=YYYY-MM-DD&…` for a date range. The Projects
section was removed on request (2026-12-19); the project-wise numbers are the Project
report's. The review keeps its *Project cost efficiency* card.

### Custom date range (2026-12-20)

The month picker ends with **Custom dates**, which shows *From* and *To* date fields (the
Project report's pattern). `get_report` / `export_pdf` take `from_date` and `to_date` in
place of `month`; `report_period` (shared with the Finance report, with `previous_period`
and `period_label`, in `helpdesk/api/dm_report.py`) checks them (both given, the end not before the start, a
start that isn't in the future, at most `MAX_RANGE_DAYS` = 366 days) and the page doesn't ask
while the range is incomplete or reversed, saying so beside the fields instead.

- Everything the month counts is counted over the range: tasks due in it, timesheets,
  leave and working days (to today while it runs), and the ERP call gets the same dates.
  Tasks read as they stood on the range's last day, as for a past month.
- The comparison is the **same number of days just before** (`previous_period`):
  1–15 Dec is set against 16–30 Nov. A month is still set against the month before.
- `label` / `previous_label` name the periods ("December 2026", "1 Dec – 15 Dec 2026");
  the page, drill panels, review, metrics table and PDF use them. In a range the tiles say
  "… in the previous period" (`customPeriod` in `hrReport.ts`) and the panels "16 Nov – 30
  Nov 2026: 31 (up 4)" (`previousLine`'s `label`). Fixed wording elsewhere says "in this
  period", which reads right for both.
- Salaries are monthly, so an hour's cost always comes from the first day's whole calendar
  month; a project's month value is scaled to the range (days ÷ 30.44).
- The PDF is named `hr-report-<from>-to-<to>[-filters].pdf`.

### Filters (2026-12-19)

Beside the month: **Department** and **Employee** selects, and *Clear filters* while one is
set. Both go to the server (`get_report(month, department, employee)`), and *Download PDF*
sends the same values to `export_pdf`, so the PDF is exactly what the page shows.
`hr_report.build` narrows the report to the people picked (`pick_staff`):

- the people, leave, highlights and headcount are only theirs (the Employee records are
  narrowed too, so *Total employees* counts the picked people that had joined);
- the tasks are those with at least one picked person among their assignees
  (`HrMonth.narrow`), this month and last; a task shared with someone outside still counts,
  and team-wise timeliness groups it only under the picked people's teams;
- project rows count only the picked people's hours and cost, set against their share of
  the project's value for the month (their hours ÷ everyone's hours on it), so the cost
  ratio stays fair; *value of work* still shares a project's value over everyone's hours.

The options come back in `filters` (`departments`, `employees` with each one's department),
built from everyone, not the filtered set. Picking a department narrows the employee list,
and clears a picked employee from another department. People without a department are
reached through the employee filter. An employee value is the staff key: the user, or
`employee:<id>` for an Employee without a hub account. Departments come from the ERP's
Employee records, so without them the department list is empty. The Overview's *Employees by
department / role* card (item 2) has a department filter: on *All departments* each
department is a row with its headcount and a bar (a click picks it); with one picked, its
roles are the rows, and *All departments* goes back. The owner found the old run-on list of
roles unreadable (2026-12-14). Every tile (the owner asked on 2026-12-18 that all number
cards be clickable: Timeliness' *Completed* and the Metrics tiles, *Timesheet compliance*
listing each person's share, lowest first, joined them) and names open
`SlideOver` with `DrillList` rows: the tasks behind a count, a person's figures and tasks. All states: loading, error with retry, the ERP
notice, empty sections.

## PDF

`export_pdf(month, department, employee, from_date, to_date, pages, outline)` sends a **slide deck** (16:9, on the shared slide templates; see *The download* in `docs/sales-reports.md`): `hr_deck` in
`helpdesk/api/hr_report.py` builds it with `report_slides.Deck`. Slides: the cover; At a
glance (eight number cards with last month under each); how the month's tasks ended (a ring:
on time, late, done without a due date, overdue, still open) beside the team's rates against
last month; people (score and hours bars); the employee table; timeliness by project (bars); leave taken
(bars); highlights (top performers and who needs support, with
why); the review cards. Every sentence is worded in Python. When filtered, the cover says
so ("Department: X · Employee: Y.") and the file name carries it
(`hr-report-2026-12-delivery-archana.pdf`). The projects table was dropped with the
Projects section (2026-12-19).

`pages` keeps to the slides picked in *Choose pages* (`docs/sales-reports.md`): Overview is
At a glance and how the tasks ended, Employees the people bars and table, Metrics the
highlights. Timeliness and Leave have a slide each (2027-01-02; they shared
one), so each section can be added or removed on its own.

## Tests

`helpdesk/tests/test_hr_report.py` (FakeCRM for the ERP; `make_hr_data` in
`helpdesk/test_utils.py`): access, a person's tasks/time/leave, unrated idle people, an
older ERP, salary-priced project cost and value of work, restricted salaries, the review,
the filters (department, employee, a department with nobody) and the filtered PDF, a
custom range (its days, the period before, refusing a reversed or half range, its PDF), the
slide deck (`render_deck` in `helpdesk/test_utils.py` renders one).


## The drill-down panel

Every number that opens `SlideOver` shows the same plain panel (shared by the three monthly
reports: `desk/src/components/drill.ts`, `DrillSummary.vue`, `DrillList.vue`): the title and
month; the number with a few words beside it; one sentence on what it counts; "Last month: X
(up/down Y)"; for a person or a project a short list of their figures; then the rows behind
the number under a plain heading ("The overdue tasks", "Hours per person"). The footer has
Copy (the panel as text) and Close. No badges, bars or "metric / calculation rule" tables:
people found those hard to read.
