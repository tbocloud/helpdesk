# Project Head report

**Reports → Project report** (`/reports/projects`): every project's status, delivery, hours
and payments, and how the people on them are doing, for a date range, with a PDF deck and an
Excel download. Requirements: "Project Head Report – Data Requirements" (7 sections) and
"Project Head Report: Developer Reference" (2026-12-29), whose slides the PDF follows.

| Part | Where |
|---|---|
| Endpoints, queries, Excel | `helpdesk/api/project_report.py` (`get_report`, `get_time_entries`, `export_pdf`, `export_excel`) |
| Rules | `helpdesk/project_report_rules.py`: what counts as due, late, over the estimate, collected, expiring. The page, the PDF and Excel all read these figures, so a number is the same everywhere |
| PDF | `helpdesk/project_report_deck.py`, drawn with `helpdesk/slide_canvas.py` on `helpdesk/templates/slides/project_report.html` |
| Page | `desk/src/pages/reports/ProjectReport.vue`; sections, table (`ReportTable`), bars (`ReportBars`) and types (`projectReport.ts`) in `desk/src/pages/reports/project/` |
| Tests | `helpdesk/tests/test_project_report.py`; `make_project_finance` and `render_project_deck` in `helpdesk/test_utils.py` |
| ERP | TBO Smart `hub_reports.get_project_finance` (its `docs/hub-leads-api.md` §2.38) |

## Who sees it

`project_report.can_see_report`: everyone who sees the whole team
(`performance.sees_everyone`: admins, Agent Managers, HR) sees every project; a **Project
Manager** sees the projects they lead (`project_lead`) or are a member of (Project User);
and whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)). Sent to the desk as
`can_see_project_report`; the route guard and the sidebar item use it. `get_time_entries`
checks the same access, and refuses a project the person can't see.

## Where the numbers come from

| Part | Source |
|---|---|
| Projects, status, type, lead, members, dates | the hub's Project (`project_type`, `project_lead`, Project User, `expected_start_date`, `expected_end_date`, `ongoing`) |
| Delivery dates | the project's sign-offs (HD Project Signoff), and the dates on the project |
| Tasks | the hub's Task (cancelled and template tasks left out); estimates are `custom_estimated_hours` |
| Hours | the hub's Timesheet Detail (draft and submitted), as entered |
| Amount, invoices, payments, terms | the ERP site (`get_project_finance`): the project's proposal quotation, and the Sales Invoices carrying one of its proposals (`tbo_proposal`) |
| AMC | the project's `amc_status` and its AMC contracts (HD Support Contract) |
| Expenses | not available: expenses aren't recorded against hub projects on the ERP site (said on the page) |

- **Status, due dates, payments and AMC are as of today. Tasks and hours stand as the range
  ended** (today while it runs): a task is done when completed by the range's last day
  (`work_calendar.done_by`), overdue when due before the day after it and not done then
  (`period_cutoff`), and hours count when logged by then. A task made after the range isn't
  in it, unless it was done or due by then (entered late). For a range that is over, the
  slides that show both say which day each is from (`Slides.dated`).
- **The range** decides the team's work (tasks due in it, hours logged in it) and which
  projects are listed (`ran_in`): those whose dates overlap it (an open project runs until
  today; a missing date is open-ended), and any other the team worked on then.
- **One hours figure.** Hours are counted as entered, not capped at the work day, so the
  projects, types, leads, people, days, timesheet matrix and time entries add up to the same
  total. (The HR report caps a day; there the rest is overtime.) Time logged on no project,
  or on a project outside the list, shows as its own line in the matrix.
- **Whoever logged time is counted**, a closed account too, so the team adds up to the
  projects. An account without a name shows as "name (no name set)", never as its email.
- **Test projects** (`exclude_from_reports`) are left out with their tasks and hours.
- Completion is done ÷ tasks **rounded down** (`done_pct`): 216 of 217 is 99%, never 100%.

## Fields and settings

On the Project (project form in the hub):

| Field | Use |
|---|---|
| Ongoing, no end date (`ongoing`) | drops the end date; reads "Ongoing", never late, and isn't counted under *No end date*. Instead of a made-up end date such as 2050 |
| Leave out of reports (`exclude_from_reports`) | test and demo projects |
| Delivery dates | `implementation_end_date`, `uat_start_date`, `uat_planned_signoff`, `uat_signoff_date`, `planned_go_live`, `go_live_date` (`project.DELIVERY_DATES`; a sign-off can't be before UAT starts) |
| Project type | required for a new project; includes "Internal" |

**Settings → Tasks → Project report** (HD Work Settings): `attention_overdue_tasks` (3) and
`attention_over_estimate_pct` (25).

## The rules

| What | Rule |
|---|---|
| Completed / On hold / Cancelled | as the project says |
| Delayed | open and past its end date |
| Not started (`pending`) | open, no task done and no hour ever logged |
| Active ("In progress" on the cards) | any other open project |
| Due in 7 / in 8–30 days | open, by its end date |
| Late by 1–30 / over 30 days | the delayed ones, split |
| No end date | open, without one and not ongoing |
| Tasks done, still open | open with every task done |
| Over estimated hours | has an estimate, and more hours logged than it |
| Needs attention | open and past its end date, with an overdue payment, `attention_overdue_tasks` or more overdue tasks, or `attention_over_estimate_pct`% or more over its estimate; any project but a cancelled one when its AMC has expired (an AMC mostly runs after the project is completed) |
| Open task groups | overdue, due today, due in 7 days, later, **no due date** |
| Workload | open tasks against the team's average: heavy at 1.5×, or with more hours than available; light at half. Project leads are never listed as having room |
| Frequent overdue | 3+ overdue tasks |

The status cards add up to the total; the other cards can overlap.

**Delivery** (`delivery_figures`, `timeline`): a signed sign-off counts before the date typed
on the project; a plan is the project's, else the sign-off's. UAT is signed once all of the
project's UAT sign-offs are. Phases: Implementation, In UAT, Go-live pending (UAT signed),
Live. The build ends the day before UAT unless its end is set. A step past its plan and not
done runs on to today. A project without delivery dates shows its start to end, then red.

**Payments** (`payment_figures`, `payment_summary`): received + overdue + due + not due yet
is the quotation. *Pending* is what is still to collect: invoiced and unpaid, and not
invoiced yet; unknown for a monthly project not invoiced yet. A project with no invoice
reads "—", not 0. Status: **Fully collected**, **Partly collected**, **Advance collected**
(no more than its first term came in), **Not collected**. Terms (`split_terms`) are covered
in order: what came in, then overdue, then due. They need `terms` ([{term, portion, amount}])
in `get_project_finance`'s answer; an ERP site that doesn't send them has no terms table.
When no project has an amount or invoice the page says **No payment data**; when the ERP
site doesn't answer, it says why.

**AMC** (`amc_group`): by the contract that ends last. Active, expires in 61–90 / 31–60 /
0–30 days (still active), expired, or no contract running. *Under AMC* counts them all.

**Decisions** (`decisions`): finished projects still open, projects ending within 30 days
less than 80% done, estimates passed, projects without a lead, people with frequent overdue
tasks, payments to link, AMC contracts to make. Each names its projects or people.

## The page

Filters: period (today, this week, this month, custom up to a year), project status, project,
client, team member, project lead, project type, department. They are in the address, so a
view can be shared. A department keeps the team to its people and the projects to those with
one of them on the team; types and departments are offered only when somebody has one. Once
narrowed, the team's tasks and hours are those on the kept projects.

Sections: Summary (status ring, how the delayed ones grew, four groups of cards; completion,
types, leads), Projects, Attention (and decisions), Delivery, Due tasks, Hours, Payments,
AMC, Team, Workload (and the daily contribution grid). Every table sorts by its headings.
Every number card opens what is behind it: its projects with their share of the number, or,
under Due tasks, the task list narrowed to it (`DRILLS` in `ProjectReport.vue`); a type or a
lead narrows the report to it; a project or person opens their panel, with their own PDF; a
figure in the timesheet matrix opens its time entries. Changing a filter drops the request
still running, so a slow answer for the filters before never replaces the newer one.

## Downloads

Both buttons open **Choose sections** (`ChooseSectionsDialog.vue`, shared by the reports: `docs/sales-reports.md`), with the sections on the page
ticked. It downloads the ticked ones of the report as filtered (`sections=summary,hours`,
`rules.SECTIONS`; none is all, an unknown one is refused), or shows just those on the page: a
**Picked** tab, kept in the address. A PDF without the Summary starts with a title slide. One
project's or person's PDF has no slides for some sections; the dialog doesn't offer those. In
Excel, the project list comes with Projects and with Attention.

- **PDF**: 16:9 slides on the company letterhead, all on one grid (52 px margins, 15 px gaps).
  Long lists run on to further slides, "(1 of 3)"; due tasks stop after 5 slides and say how
  many more there are. A slide without data says so. The payment terms slide shows only when
  the ERP site sends terms.
- Narrowed to one project it is the **project report**; to one member the **employee
  performance report**. Both are also offered in the details panel.
- **Excel**: Summary, Projects, Project types, Project leads, Project members, Delivery, Open
  tasks, Payments, Payment terms, AMC, Team, Timesheets, Time entries (5,000 at most), Daily
  hours, Workload, Decisions, Tasks in range. Numbers are numbers. Written with openpyxl:
  Frappe's `make_xlsx` saves a write-only workbook after its first sheet.

wkhtmltopdf, for whoever changes the slides: it has no flex or grid, drops an image that
reaches past the page, and draws 1 px strokes unevenly, so `slide_canvas` places everything
by coordinates and draws lines and cards as filled shapes.
