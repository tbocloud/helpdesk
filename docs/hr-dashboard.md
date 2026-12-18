# HR dashboard

HR → HR dashboard (`/reports/hr-dashboard`, route `HrDashboard`): the whole employee
journey, from recruitment and onboarding to payroll, on one page, with a page for each of
its twelve steps. The owner asked for the dashboard on 2026-12-16 and, on 2026-12-18, for
it to follow their mockup (`Main.dc.html`: a dark hero, a stat row, the journey and a card
per step in four phases) with every HR workflow read from the ERP site. It sits beside the
[HR monthly report](hr-monthly-report.md), which covers one month in depth, and links to it.

The sidebar's **HR** area holds the dashboard, then the steps under their phases (**1 · Hire**:
Recruitment, Onboarding; **2 · Work**: Employees, Attendance & shifts, Leave, Timesheets;
**3 · Grow**: Performance, Training, Engagement; **4 · Pay & exit**: Expenses & advances,
Separation, Payroll), then the HR report. [Employee leave](#employee-leave) opens from the Leave
step and keeps Leave highlighted. The area moved from Reports on 2026-12-17; the old addresses
still open. Only the people below see the area.

**The backend is the ERP site.** Everything HR does (recruitment, onboarding, attendance,
leave, appraisals, training, grievances, claims, separations, payroll) is read from HRMS on
the active division's ERP site, the one its HD CRM Source names (the CRM connection without a
division): `india.teambackoffice.com` for India in production. The hub adds only what it owns:
who logged time, its mirror of approved leave and its holiday calendar. The pages are read
only; records are made and approved on the ERP site, and every listed record opens there.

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
| Onboarding, employees, attendance, training, engagement, expenses, separation | The same, through the step parts in `helpdesk/api/hr_steps.py` |
| Hours this week, holidays this month | The hub: `logged_hours` from Monday (`week_hours` in `get_dashboard`), and its holiday calendar (`holidays_between`, named holidays only) |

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
Payroll is checked against the person's salary access before the cache. Every answer
carries `erp_url`, the ERP site's address, so the step pages open records there.

Cached values are read with `expires=True`. Without it Frappe keeps a miss in the
request's local cache, and the salary answer remembered just after the miss was hidden:
someone the ERP site lets see salaries was told "Payroll is for HR Managers" whenever
their answer had expired (fixed 2026-12-18).

- **recruitment**: Job Openings with status Open (title, department, location, planned
  vacancies, posted and closing dates); their Job Applicants by status (Open, Replied,
  Hold, Accepted, Rejected) as the pipeline; Interviews scheduled from a week ago on
  (upcoming = from today, Pending or Scheduled; this week = within 7 days); Job Offers of
  the last 60 days (waiting = Awaiting Response).
- **payroll**: Salary Slips (not cancelled) starting in the last six months; the latest
  pay period (the latest start date) with gross, deductions, net, submitted vs draft, and
  gross by department, against the period before; the net pay of each period (`history`)
  and this month's Additional Salary entries (`additional`).
- **appraisals**: the Appraisal Cycle In Progress (else the latest by start date); its
  Appraisals (not cancelled) by status, the average final score and the average by
  department; those still in draft (`in_progress`) and without a self score (`self_due`);
  Goals still open past their end date (`goals_off_track`, group goals left out) and
  Employee Performance Feedback in draft (`feedback_open`).
- **leave_requests**: Leave Applications with status Open, still drafts, soonest first,
  with how long each has waited. The reason (`description`) is never read.

### The step parts (`hr_steps.py`)

Each answers `counts` (None when the site has no such doctype, so the card reads "—"), a
`chart` and the `rows` its page lists. Employee records are read whatever their status, since
exits need the ones who left. Birth years, grievance subjects and descriptions are never
passed on.

- **onboarding**: Employees joining this month; Employee Onboardings Pending or In Process,
  with the open Tasks of their projects past their expected end (`tasks_overdue`); active
  employees whose confirmation date (`final_confirmation_date`, the end of probation) is in
  the next 30 days; joiners by month for 12 months.
- **employees**: the active headcount by department; Employee Promotions and Transfers
  (submitted) since the quarter began; work anniversaries in the next 30 days (with the HR
  people's count, for the anniversaries card on the page).
- **attendance**: today's submitted Attendance (present = Present or Work From Home, absent,
  late entries) and Shift Requests in draft. The step's "Present today" is the ERP's when
  attendance was marked today, else the hub's: everyone not on leave all day.
- **training**: Training Events this month; Training Programs Scheduled; events Completed in the
  last 90 days with no Training Result (`results_due`) or no Training Feedback
  (`feedback_due`); events by month for 6 months.
- **engagement**: birthdays in the next 30 days (the day only); this month's holidays from the
  hub's calendar; Employee Grievances open (Open, Investigated) and resolved this month, by
  status.
- **expenses**: Expense Claims in draft and not rejected; Employee Advances submitted and not
  Claimed or Returned; Travel Requests in draft; Employee Loans running (the Lending app's
  `Loan`, "—" without it); this month's claims by approval status.
- **separation**: relieving dates this month; Employee Separations Pending or In Process;
  Full and Final Statements not Paid; attrition: leavers of the last 12 months against the
  headcount averaged over its two ends; exits by month for 12 months.

The salary access answer from the dashboard call is kept per person for 10 minutes
(`hr_dashboard:salaries:<user>`), so the payroll part needn't ask the ERP again; without
it, the part asks `get_hr_data` itself.

## The page

`desk/src/pages/reports/HrDashboard.vue`, built from `desk/src/pages/reports/hr-dashboard/`.
The steps are defined once in `hrSteps.ts` (phase, icon, figures, chart, page tables and the
ERPNext doctypes); `hrStepRoutes.ts` holds their order and route names for the router and
the sidebar; `useHrData.ts` reads the dashboard call and the parts and runs Refresh.

- **Hero** (`HrHero.vue`): the date and division ("All divisions" for someone over all of
  them), the title and a line on what the page is for, Refresh and **Monthly HR report**,
  and a chip for each thing worth a look today, each a link to its step: people at work,
  leave requests to approve (amber, with an icon), timesheets not logged on a working day,
  work anniversaries coming up. A chip with nothing to count is left out.
- **Tiles**: open roles (vacancies and applicants), employees, present today (out of everyone
  listed, with a meter), on leave today, leave to approve, timesheets logged today (with a
  meter). Each opens its step.
- **Employee journey** (`HrJourney.vue`): the twelve steps in order, numbered in their phase's
  colour, each a link to its page; "—" means no records on the ERP site yet.
- **Phases**: Hire (violet), Work (cyan), Grow (blue), Pay & exit (green), each a pill with a
  line under it and its steps' cards (`HrStepCard.vue`): the step number and name, **Open**,
  four figures ("—" when the site has no such doctype), a chart (`HrMiniChart.vue`: bars, a
  column a month, or one bar in parts with its legend), and the ERPNext module and doctypes it
  covers. A card whose part can't be read says why in place of its chart, with Retry.

| Step | Figures | Chart |
| --- | --- | --- |
| 01 Recruitment | open job openings, applicants, interviews this week, offers waiting | hiring funnel |
| 02 Onboarding | joining this month, onboarding in progress, tasks overdue, probation ending in 30 days | joiners by month |
| 03 Employees | active, promotions and transfers this quarter, anniversaries in 30 days | headcount by department |
| 04 Attendance & shifts | present, absent and late today, shift requests waiting | today: present, half day, on leave |
| 05 Leave | leave days and people on leave this month, waiting approval, starting in 30 days | waiting vs starting |
| 06 Timesheets | logged today, not logged yet, hours this week and this month (the hub's) | logged vs not logged |
| 07 Performance | appraisals in progress, self-appraisals due, goals off track, feedback open | appraisals by status |
| 08 Training | events this month, programmes running, results and feedback to record | events by month |
| 09 Engagement | birthdays in 30 days, holidays this month, grievances open and resolved this month | grievances by status |
| 10 Expenses & advances | claims pending, advances outstanding, travel requests pending, employee loans | this month's claims by status |
| 11 Separation | exits this month, separations in progress, full and final pending, attrition | exits by month |
| 12 Payroll (salary access only) | net and gross pay of the latest period, draft slips, additional salary entries | net pay of the last 6 periods |

The mockup's "Overtime hours this month" became shift requests waiting (Overtime Slip is only
in the newest HRMS) and "Billable hours this week" hours this month (hub time logs have no
billable flag). Its "This month" button is left out: the page always shows today and this month.

### The step pages

`/hr/<step>` (route `HrStep:<step>`, `HrStep.vue`, which keys `hr-dashboard/HrStepPage.vue` by
the step since the router reuses the component between steps). Each shows the step's figures
as tiles, its chart, then:

- the dashboard's former detail card where there was one: Recruitment (vacancies, interviews,
  offers), Attendance (today's ring and who is away), Leave (upcoming, this month, waiting
  approval, per person, and the link to Employee leave), Timesheets (by department),
  Performance (scores and the appraisal cycle), Payroll (the period against the last),
  Employees (work anniversaries);
- the records behind it (`HrRecordsTable.vue`, 20 at a time, then **Show all**), each opening
  on the ERP site in a new tab: onboardings, joiners and probations; active employees,
  promotions and transfers; today's attendance and shift requests; training events;
  birthdays, holidays and open grievances (raised by, type, date and status only); pending
  claims and advances; separations and exits.

Every chart has its numbers in words beside it or as its accessible name. The phone view
stacks the cards and the journey scrolls sideways. All states: skeletons, an error with Retry,
the ERP notice, each part's own states, empty tables.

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
and `doctype_fields` on FakeCRM; `make_hrms_rows` and `make_hrms_journey_rows` in
`helpdesk/test_utils.py`): access,
today's leave and logged time, upcoming leave, balances for people without leave, an
employee without a hub account, employee leave with and without the ERP site, no salaries in the department rows,
anniversaries (and the leap day and first-year rules), the notice once and only to HR
people, recruitment, payroll only with salary access, the appraisal cycle in progress,
leave waiting without reasons, a site without HRMS or access, the cache and Refresh, the
roles; and each journey step: onboarding, employees without birth dates, attendance,
training follow-up, engagement without birth years or grievance subjects, expenses,
separation and attrition, goals, feedback and self-appraisals, payroll history and
additional salary, and dashes for a step whose doctypes the site lacks.
