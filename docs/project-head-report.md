# Project Head report

**Reports → Project report** (`/reports/projects`): every project's status, progress, hours
and payments, and how the people on them are doing, for a date range, with a PDF and an
Excel download. Requirement: "Project Head Report – Data Requirements" (7 sections).

- Backend: `helpdesk/api/project_report.py` (`get_report`, `export_pdf`, `export_excel`).
- PDF: a slide deck (`project_deck`), on the shared slide templates (*The download* in
  `docs/sales-reports.md`).
- Page: `desk/src/pages/reports/ProjectReport.vue`, its sections in
  `desk/src/pages/reports/project/` and its types in `project/projectReport.ts`.
- Tests: `helpdesk/tests/test_project_report.py`; fixture `make_project_finance` in
  `helpdesk/test_utils.py`.
- ERP: TBO Smart `hub_reports.get_project_finance` (its `docs/hub-leads-api.md` §2.38).

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)).

`project_report.can_see_report`: everyone who sees the whole team
(`performance.sees_everyone`: admins, Agent Managers, HR) sees every project; a **Project
Manager** sees the projects they lead (`project_lead`) or are a member of (Project User).
Sent to the desk as `can_see_project_report`; the route guard and the sidebar item use it.

## Where the numbers come from

| Part | Source |
|---|---|
| Projects, status, manager, members, dates | the hub's Project (`project_lead`, Project User, `expected_start_date`, `expected_end_date`) |
| Tasks | the hub's Task (cancelled and template tasks left out); estimates are `custom_estimated_hours` |
| Hours | the hub's Timesheet Detail (draft and submitted) |
| Amount, invoices, payments | the ERP site (`get_project_finance`): the project's proposal quotation, and the Sales Invoices carrying one of its proposals (`tbo_proposal`) |
| Expenses | not available: expenses aren't recorded against hub projects on the ERP site (said on the page and in the PDF) |

A project's **status and payments are as of today**. Its **tasks and hours stand as the range
ended** (today while it runs, 2026-12-15): a task is done when completed by the range's last day
(`work_calendar.done_by`), overdue when due before the day after it and not done then
(`period_cutoff`), and hours count when logged by then; a task completed later reads Open. The
**range** decides the team's work: tasks due in it and hours logged in it (the HR report's
`HrMonth`, run for any range as `ProjectPeriod`), and each project's "In range" hours.
It also decides **which projects are listed** (`ran_in`, 2026-12-18): those whose start and
expected end overlap the range (an open project runs until today, however late; a missing
date is open-ended), and any other the team worked on then (a task due or done in it, or
hours logged in it). A completed project that ended before the range, or one starting after
it, is left out of the list, the counts and the downloads; the filters still offer it.

## 1. Overall project summary

Each project gets one report status (`state_of`), so the counts add up to the total:

| Status | Rule |
|---|---|
| Completed / On hold / Cancelled | as the project says |
| Delayed | open and past its expected end date |
| Not started (`pending`) | open, no task done and no hour ever logged |
| Active | any other open project |

Tiles: total, each status, **need attention**, **over estimate** (more hours logged than
its tasks' estimates) and **overdue payments**. Each tile opens the projects behind it.
The AMC counts have their own section (*4. AMC overview*).

## 2. Project-wise performance

Per project: name and client, manager (`project_lead`), the team (members plus everyone
assigned a task), start and expected end (days late when delayed), tasks total / done /
pending / overdue, completion % (done ÷ tasks), estimated vs actual hours (red when over),
hours in the range. A project opens its facts, the time each person ever gave it (and in
the range), its overdue tasks and its invoices, with **Download this project's report**.

## 3. Payment & collection overview

Requirement (2026-12-21): fully paid and pending payment projects, the total received and
pending, and per project the quotation, received, pending and a status of Fully paid /
Partially paid / Pending.

From the ERP site: project amount (the quotation), invoiced, received, outstanding (invoiced
and unpaid), overdue, still to invoice (a fixed price less what is invoiced; monthly projects
are invoiced month by month) and the next due date. **Pending** (`pending_amount`) is what is
still to collect against the quotation: outstanding plus still to invoice; it is unknown ("—")
for a monthly project not invoiced yet. A project with no invoice yet has no invoiced,
received, outstanding or overdue figure: they read "—", not ₹0.00, and so does a total tile
when no project has the figure (2026-12-15).

Payment status (`payment_figures`), against the quotation: **Fully paid** (nothing pending),
**Partially paid** (something received, something pending), **Pending** (nothing received
yet); none without a quotation or an invoice. Overdue money isn't a status: the pending
figure says "₹… overdue" under it, in red, and it counts in *Overdue payments*.

Tiles: **fully paid projects**, **pending payment projects** (`pending_payments`: something
pending), quotation total, **total amount received**, **total pending amount**, overdue. The
table: quotation, received, pending, payment status, next due. On an older ERP site or a
refusal every figure is N/A with the reason, never 0.

## 4. AMC overview

Requirement (2026-12-21): total, active and expired AMC projects, AMC revenue, and per
project its AMC start, expiry and amount. As of today, whatever the range.

- From the project's AMC status (`Project.amc_status`, kept in step with its AMC contracts:
  docs/support-contracts.md, *AMC on projects*) and its AMC contracts, cancelled ones left out
  (`amc_contracts`). Each project row carries `amc_status` and `amc` (`amc_figures`), from its
  contract that ends last: contract, start, end, `days_left` (below 0 once ended), `running`
  (Active and today in its dates), `value` (its contract value), `revenue` (the value of all
  its AMC contracts, renewals included) and `currency` (the contract's, else the site's
  default). `amc` is null for a status set by hand with no contract.
- Tiles: **total AMC projects** (under AMC), **active AMC projects** (under AMC with a contract
  running today; a status set by hand, or a contract still to start, isn't active),
  **expired AMC projects**, **AMC revenue** (`amc_revenue`: the contracts' value, a total per
  currency, joined with "+" when there are several). Each opens its projects; revenue lists
  them by value.
- **AMC-wise details**: each project with an AMC status, expired first, then by expiry:
  client, latest contract, start, expiry, amount and status (Expired, N days ago; Active, ends
  in N days, in the warning colour within 7 days; Under AMC with no contract running).
- An expired AMC makes a project need attention (*7. Management insights*). A project's
  panel has an AMC line.

## 5. Individual team performance

The HR report's person row for the range (projects, tasks, done, pending, overdue, on time,
late, completion %, hours, overtime, workload) plus **estimated vs actual**: the estimated
hours of their tasks due in the range against the hours they ever logged on those tasks
(`ProjectPeriod.add_estimates`). Every task figure opens those tasks; a name opens the
person, with **Download their performance report**.

The team is listed **department by department** (`department_order`: the Employee's
department, A to Z, those without one last, then by name), in the page's table under a
row per department, and in the Excel Team sheet and the PDF's team table with a Department
column (2026-12-20).

When the report is narrowed (any filter, or a Project Manager's own projects), the team's
tasks and hours are those on the kept projects, and only people with work on them are
listed; a person's overtime stays theirs (it belongs to their day, not a project).

## 6. Team workload & contribution

`workload_analysis`: most and fewest hours (top 3, fewest only with more than 3 people),
most projects, **excessive workload** (the HR report's "high": 1.5× the team's average
tasks, or more hours logged than available), **room for more** ("light": half the average
or less, or hours logged with no task due; someone with neither isn't on project work, so
isn't offered), **frequent overdue** (3+ overdue tasks). The distribution shows each
person's tasks and hours side by side.

## 7. Management insights

Three cards of figures (`insights`, shown with the shared `ReviewCards`), each row opening
the projects, people or tasks behind it:

- *Projects needing attention*: need attention now, over their estimated hours, with
  overdue tasks, past their end date, with overdue payments, with payments pending. Note:
  the first three projects to look at.
- *Team*: people with 3+ overdue tasks, who need work moved off them, who have room. Note:
  move work from the overloaded to those with room.
- *Overall progress*: open projects, their average completion, tasks due in the range done,
  done on time, hours logged.

An open project **needs attention** (`attention_reasons`) when it is past its end date, has
an overdue payment, has 3+ overdue tasks, or is more than 20% over its estimated hours.
Any project but a cancelled one also needs attention when its **AMC has expired** ("AMC
expired on …", 2026-12-21): its AMC mostly runs after the project is completed, so this
reason doesn't wait for the project to be open. The reasons are listed under the cards. The numbers come from the backend (`thresholds`),
so the page's wording follows them.

## 8. Filters and downloads

- Period: today, this week (Monday to Sunday), this month (default), custom dates (at most
  a year). Filters: project status (the report statuses above), project, client, team
  member, project manager, **department**; the options are the projects the person may
  see. All of them are in the address, so a view can be shared.
- **Department** (2026-12-20) keeps the team to the people of that department (their
  Employee's department) and the projects to those with one of them on the team (a member
  or assigned a task); like any filter, the team's tasks and hours are then those on the
  kept projects. It is offered only when someone on the visible projects has a department.
- **Download PDF** and **Excel** download the report as shown. Excel has a sheet per
  section (Summary, Projects, Time per person, Payments, AMC, Team, Daily hours, Workload,
  Insights, Tasks in range), money as numbers; Payments has each project's pending amount,
  AMC each AMC project's status, latest contract, dates, days left, amount and all its AMC
  contracts' value; it is written with openpyxl because Frappe's `make_xlsx` saves
  a write-only workbook after its first sheet.
- The PDF is a 16:9 slide deck on the company letterhead (`project_deck`). Slides: the cover
  with the filters; the summary cards (a status at 0 stays grey); projects by status (a
  ring) beside the open projects least done first; the projects that need attention, with
  why; project-wise performance; actual against estimated hours and the range's hours by
  project (bars); with the ERP site's answer, the payment & collection cards (fully paid and
  pending payment projects, total received and pending), invoiced money (received, due,
  overdue) and what each project still owes, then payments by project (quotation, invoiced,
  received, pending, overdue, status, next due), otherwise a slide saying why payments are
  missing; the AMC overview cards and the AMC-wise details (`amc_slides`); the team (tasks done and hours, bars) and its table; the workload
  findings; the management insight cards. The team slides are followed by the daily
  hours, a week (Monday to Sunday, within the range) to a table, with only those who
  logged time that week.
- **Daily logged hours** (2026-12-20, downloads only: `build(daily=True)`, `daily_hours`):
  each team member's hours on each day of the range, as entered in the time logs (draft
  and submitted), not capped at the work day as the Team figures are (there the rest is
  overtime). Once the report is narrowed they are only the hours on its projects. Excel's
  Daily hours sheet has a column per day, each person's total and each day's total.
- An individual **project report** is the PDF narrowed to that project (title "Project
  report: …"), an **employee performance report** the PDF narrowed to that team member
  (title "Employee performance: …"); both are offered in the details panel.
