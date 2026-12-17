# HR dashboard

HR → HR dashboard (`/reports/hr-dashboard`, route `HrDashboard`): who is in today,
leave, recruitment, payroll, timesheets and performance by department, and work
anniversaries, on one page. The owner asked for it on 2026-12-16. It sits beside the
[HR monthly report](hr-monthly-report.md), which covers one month in depth, and links to it.

The sidebar's **HR** area holds this page, [Employee leave](#employee-leave) and the HR
report. They moved there from Reports on 2026-12-17, when the owner asked for an HR section;
the addresses stayed the same, so old links and notices still open. Only the people below
see the area.

## Who sees it

The HR report's people (`hr_report.can_see_report`: tasky admins, System Managers, Agent
Managers, HR Managers and HR Users; `canSeeHrReport` in the store for the route and the
menu item). **Payroll** shows only to someone the ERP site lets see salaries
(`access.salaries` in `get_hr_data`, the HR report's rule); the others see "Payroll is
for HR Managers".

**HR Manager** and **HR User** are created on migrate (`hr_dashboard.ensure_roles`,
called from `helpdesk.setup.after_migrate`) so they can be given; before 2026-12-16 the
code named them but no site had them. They are also who gets the anniversary notices.
An HR Manager also invites employees ([employee-onboarding.md](employee-onboarding.md)).

## Where the numbers come from

| Part | Source |
| --- | --- |
| Today, leave this month, upcoming leave | HD Leave (the ERP site's approved leave, synced hourly; `integrations/crm/holidays.py`). Today also takes from `get_hr_data` anyone HD Leave lacks: an employee without a hub account, or leave approved since the last sync. Reasons are never passed on |
| Logged time today | `team_dashboard.logged_hours(today, today)` |
| Employees, departments, joining dates, leave balances | TBO Smart `hub_reports.get_hr_data`, through `hr_report.erp_data`, as the signed-in person: the HR report's call |
| Timesheets and scores by department | `HrMonth.person_rows` for this month (the HR report's rules), grouped by department, else the person's first HD Team, else "No department" |
| Recruitment, payroll, appraisals, leave waiting for approval | HRMS on the ERP site, read by `hr_dashboard.get_part` through the division's ERP connection (`crm_client`) as its API user |

Without the ERP site the page still shows the hub's part (today, leave, timesheets, scores)
with a notice saying why the rest is missing. With no Employee records the headcount is the
active agents and the anniversaries card says there are no joining dates. Agents have no
department in the hub, so without the ERP everyone is under "No department".

### The ERP parts (`get_part`)

Each part is its own request, so a slow or refused one never holds up the page; each
card shows a skeleton, then its data or the reason (`HrPartState.vue`): an error with
Retry, "HRMS isn't installed" (the doctype isn't on the site: `doctype_fields` is empty),
or "may not read" (403 for the API user). `HrSite.rows` asks only for the fields the site
has, since HRMS versions differ. A part is kept in Redis for 5 minutes per division
(`hr_dashboard:<part>:<division>`); **Refresh** (`hr_dashboard.refresh`) clears them.
Payroll is checked against the person's salary access before the cache.

- **recruitment**: Job Openings with status Open (title, department, location, planned
  vacancies, posted and closing dates); their Job Applicants by status (Open, Replied,
  Hold, Accepted, Rejected) as the pipeline; Interviews scheduled from a week ago on
  (upcoming = from today, Pending or Scheduled; this week = within 7 days); Job Offers of
  the last 60 days (waiting = Awaiting Response).
- **payroll**: Salary Slips (not cancelled) starting in the last two months; the latest
  pay period (the latest start date) with gross, deductions, net, submitted vs draft, and
  gross by department, against the period before.
- **appraisals**: the Appraisal Cycle In Progress (else the latest by start date); its
  Appraisals (not cancelled) by status, the average final score and the average by
  department.
- **leave_requests**: Leave Applications with status Open, still drafts, soonest first,
  with how long each has waited. The reason (`description`) is never read.

The salary access answer from the dashboard call is kept per person for 10 minutes
(`hr_dashboard:salaries:<user>`), so the payroll part needn't ask the ERP again; without
it, the part asks `get_hr_data` itself.

## The page

`desk/src/pages/reports/HrDashboard.vue`, cards in `desk/src/pages/reports/hr-dashboard/`,
types and formatting in `hrDashboard.ts`. Each card has its own `--cc-*` colour (top edge
and icon square, `HrCard.vue`): Today cyan, Leave amber, Recruitment violet, Anniversaries
pink, Timesheets blue, Performance orange, Payroll green.

- **Tiles**: employees, on leave today (half days included), open roles, interviews this
  week, net pay ("HR only" without salary access), anniversaries in the next 30 days.
- **Today**: a ring of the team (logged time, not logged yet, half day, on leave; each
  colour named with its count in the legend), who is on leave with the type and the day
  they are back (the next working day after the leave), and who hasn't logged time yet.
  On a day off it says so.
- **Leave**: Upcoming (the next 30 days, a date block each, "in 3 days"), This month (days
  by type and by department as bars), Waiting approval (the ERP part; waiting 3+ days in
  amber), Per person (everyone, with the days taken this month and each leave type's balance
  at the month's end). "All employees" opens Employee leave.
- **Recruitment**: five figures, the applicant pipeline as one bar with its legend, the
  open vacancies (posts, applicants, closing date in amber within a week), the interviews
  ahead (today's date block in brand) and the offers.
- **Work anniversaries**: today's set apart with a cake, then the next 30 days with the
  years and the date; a line on who gets the notices, or that no one has an HR role yet.
- **Timesheets by department**: a table: people, hours logged against hours available
  (utilization bar), timesheets kept (amber under 80%), logged today out of those not on
  leave, the average score as a level badge, and the mix of levels as a bar. A row opens
  its people: hours, timesheets kept, today's hours and their level.
- **Performance review**: the team's work score as a ring with its level, the count at
  each level, the top performers and who needs support (`hr_report.highlights`); beside it
  the appraisal cycle: status, appraisals, average final score, by status and by
  department.
- **Payroll**: net pay on its own row, gross and deductions, each against the last period
  in words ("Up 3% on November": a change in pay is neither good nor bad, so no colour),
  slips submitted against all, drafts in amber, gross by department.

Every chart has its numbers in words beside it or as its accessible name. The phone view
stacks the cards; the leave views scroll sideways and the header's report link becomes an
icon. All states: the page skeleton, an error with Retry, the ERP notice, each part's own
states, empty lists.

## Employee leave

HR → Employee leave (`/reports/hr-leave`, route `HrLeave`, `desk/src/pages/reports/HrLeave.vue`;
`helpdesk.api.hr_leave.get_employee_leave`): one row per active employee, whoever took leave or
not, for the same people as the dashboard.

- **Columns**: the employee and department, today (on leave with the type, or a half day), the
  days left of each leave type anyone has (— without an allocation), the days taken this
  calendar year, and the next leave. A row opens the employee's leave: what is ahead, then
  this year's, latest first.
- **Views** (`?view=`): all employees, on leave today, leave in the next 30 days, each with
  its count; a search by name and a department filter.
- **Source**: `get_hr_data` from 1 January to today, so a balance is today's. The dashboard asks
  for the whole month, so its balance can be lower by leave already approved for later this
  month. The leave ahead is HD Leave, so it needs a hub account.
- Without the ERP site a notice says so; today and the leave ahead still show, and balances
  and days taken read "—", never 0 (the hub mirrors only the last 30 days of leave).
- Read only: leave is applied for and approved on the ERP site.

## Work anniversary notices

`hr_dashboard.notify_work_anniversaries`, daily at 09:00 (`hooks.py`): when the CRM
connection is on and someone has HR Manager or HR User (enabled), it reads the active
Employees from the ERP site through the CRM connection (`CRMClient.from_settings`, as the
leave sync does, since a job has no signed-in person) and, for each one whose work
anniversary is today, sends every HR person an HD Notification (Reminder, via
`work_reminders.new_notification`, so the bell, chat and phone push follow the usual
rules): "Omid Other (Sales) completes 2 years at work today: joined 16-12-2024.", linking
to the dashboard. `dedupe_key` `work-anniversary:<employee>:<year>` sends one per person a
year, however often the job runs.

An anniversary is the joining day in a later year: none in the year someone joined; a 29
February joiner's is 28 February in other years (`anniversary_on`).

## Tests

`helpdesk/tests/test_hr_dashboard.py` (FakeCRM's `hr_rows` stand in for HRMS, `get_list`
and `doctype_fields` on FakeCRM; `make_hrms_rows` in `helpdesk/test_utils.py`): access,
today's leave and logged time, upcoming leave, balances for people without leave, an
employee without a hub account, employee leave with and without the ERP site, no salaries in the department rows,
anniversaries (and the leap day and first-year rules), the notice once and only to HR
people, recruitment, payroll only with salary access, the appraisal cycle in progress,
leave waiting without reasons, a site without HRMS or access, the cache and Refresh, and
the roles.
