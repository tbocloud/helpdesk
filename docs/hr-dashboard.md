# HR dashboard

HR → HR dashboard (`/reports/hr-dashboard`, route `HrDashboard`): the whole employee
journey, from recruitment and onboarding to payroll, on one page, with a page for each of
its eleven steps. The owner asked for the dashboard on 2026-12-16 and, on 2026-12-18, for
it to follow their mockup (`Main.dc.html`: a dark hero, a stat row, the journey and a card
per step in four phases) with every HR workflow read from the ERP site. It sits beside the
[HR monthly report](hr-monthly-report.md), which covers one month in depth, and links to it.

The sidebar's **HR** area holds the dashboard, then the steps under their phases (**Hire**:
Recruitment, Onboarding; **Work**: Employees, Attendance & shifts, Leave, Timesheets;
**Grow**: Performance, Engagement; **Pay & exit**: Expenses & advances,
Separation, Payroll), then the HR report and the Recruitment report
([hr-recruitment-report.md](hr-recruitment-report.md)). Each step folds open (its chevron) to its
**stages**, the ERP record types HR works on in it, each with its own list (see
[Stage lists](#stage-lists)); a step opens itself when you are on it or one of its stages, and
otherwise stays folded until you open it; opening one folds the other (`NavItem.children`,
`sidebarStore.isFoldOpen`). A long list shows its first six pages and **N more**. The highlight
glides to the open page (`components/layouts/useSlidingPill.ts`). The top of the menu names the
signed-in person, with the title and picture of their Employee record on the ERP site
(`helpdesk/api/my_employee.py`, kept 12 hours). In the
folded sidebar the step's icon stays lit on its stages. Leave's step page is the
[Leave dashboard](#leave-dashboard); the [Leave calendar](#leave-calendar) comes first among
its stages, and **Leave balances** ([Employee leave](#employee-leave)) after Leave Allocation. The area moved from Reports on 2026-12-17; the old addresses
still open. Only the people below see the area.

**The backend is the ERP site.** Everything HR does (recruitment, onboarding, attendance,
leave, appraisals, grievances, claims, separations, payroll) is read from HRMS on
the one ERP site, the CRM connection's, which holds every company; the pages show the active
company's employees and records (docs/companies.md). The hub adds only what it owns:
who logged time, its mirror of approved leave and its holiday calendar. HRMS is read, and
HR's work done, through TBO Smart's HR API on that site (`tbo_smart.api.hub_hr`, its
docs/hub-leads-api.md §2.39) as the signed-in person, so the ERP site's own roles and
permissions decide what each person sees and may do. Every listed record opens there.

**Which employees.** The owner asked on 2026-12-18 for the HR pages to show employees as the
ERP site's permissions allow. `get_hr_data` lists only the Employees the person may read there
(their role permissions and User Permissions, e.g. one company or department), and the leave,
balances, attendance and salaries that follow are only theirs; the hub's leave mirror (today
and the next 30 days) shows only those people too. The stage lists and step parts were already
read as the person (`frappe.get_list`).
Training was taken off the journey on 2026-12-18 at the owner's request.

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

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
| Today, leave this month, upcoming leave | HD Leave (the ERP site's approved leave, synced hourly; `integrations/crm/holidays.py`), for the listed employees only. Today also takes from `get_hr_data` anyone HD Leave lacks: an employee without a hub account, or leave approved since the last sync. Reasons are never passed on |
| Logged time today | `team_dashboard.logged_hours(today, today)` |
| Employees, departments, joining dates, leave balances | TBO Smart `hub_reports.get_hr_data`, through `hr_report.erp_data`, as the signed-in person: the HR report's call; only the Employees the ERP site lets them read |
| Timesheets and scores by department | `HrMonth.person_rows` for this month (the HR report's rules), grouped by department, else the person's first HD Team, else "No department" |
| Recruitment, payroll, appraisals, leave waiting for approval | HRMS on the ERP site, read by `hr_dashboard.get_part` through TBO Smart's `hub_hr.get_hr_rows` as the signed-in person (`leads.call`, the CRM connection) |
| Onboarding, employees, attendance, engagement, expenses, separation | The same, through the step parts in `helpdesk/api/hr_steps.py` |
| Hours this week, holidays this month | The hub: `logged_hours` from Monday (`week_hours` in `get_dashboard`), and its holiday calendar (`holidays_between`, named holidays only) |

Without the ERP site the page still shows the hub's part (today, leave, timesheets, scores)
with a notice saying why the rest is missing. With no Employee records the headcount is the
active agents and the anniversaries card says there are no joining dates. Agents have no
department in the hub, so without the ERP everyone is under "No department".

### The ERP parts (`get_part`)

Each part is its own request, so a slow or refused one never holds up the page; each
card shows a skeleton, then its data or the reason (`HrPartState.vue`): an error with
Retry, "HRMS isn't installed" (`get_hr_rows` answers `{missing: true}`), "The ERP site
didn't allow this" (a 403: the person lacks HR Manager, HR User or System Manager there),
or "The ERP site needs the latest TBO Smart for the HR pages" (its TBO Smart has no
`hub_hr`, or not the call made). The stage lists, forms and decisions (`hr_actions.hr_call`)
say the same, not `call`'s Leads wording. `HrSite.rows` sends the fields and filters as JSON; TBO Smart answers only the
fields the site has, since HRMS versions differ, and never private text (reasons,
descriptions, grievance details, bank and pay details). A part is kept in Redis for 5
minutes per person and company (`hr_dashboard:<part>:<division>:<user>`), since each
person's answer is what the ERP site lets them read; **Refresh** (`hr_dashboard.refresh`)
and every create or decision from the hub clear the person's own (`forget_parts`); other
people's are read again within the 5 minutes. Until 2026-12-18 the parts were read with the
connection's API user over REST.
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
- **employees**: the active headcount by department and the work anniversaries in the next
  30 days (with the HR people's count, for the anniversaries card on the page). Promotions and
  transfers were taken off on 2026-12-18 at the owner's request.
- **attendance**: today's submitted Attendance (present = Present or Work From Home, absent,
  late entries) and Shift Requests in draft. The step's "Absent today" is not the ERP's
  Absent attendance but the people on approved leave all day today (`today_status.on_leave`,
  from the Leave Applications the hub mirrors); half days count as present. The step's "Present today" is the ERP's when
  attendance was marked today, else the hub's: everyone listed who signed in to the hub today
  (`User.last_active` today, which Frappe sets at sign-in and while a session is in use) and
  isn't on leave all day. Clicking it opens the ERP's "Attendance marked today" table when
  attendance was marked, else the Today card (`?show=card:presence`) with its **Present today**
  and **Not present today** lists open (asked for on 2026-12-19).
- **Today card** (`HrTodayCard.vue`, on a working day): the ring of logged time, not logged
  yet, half day and on leave, with who is present at its centre ("N present of M", the same
  rule as the figure). Under who is on leave, three lists of names, each folded:
  `today_status.present_people` (a half day who signed in is marked so),
  `today_status.not_present_people` (everyone else not on leave; an employee the hub only
  knows from the ERP site is marked "no hub account", since they can't sign in), and no time
  logged yet, whose count matches the ring and says how many employees without a hub account
  it holds but can't name. The step's "Today's attendance" bar splits everyone by the same
  rule: present, not present, half day, on leave. Until 2026-12-19 the centre and the bar
  counted everyone not on leave as present, so they disagreed with the figure.
- **engagement**: birthdays in the next 30 days (the day only); this month's holidays from the
  hub's calendar; Employee Grievances open (Open, Investigated) and resolved this month, by
  status.
- **expenses**: Expense Claims in draft and not rejected; Employee Advances submitted and not
  Claimed or Returned; Travel Requests in draft; Employee Loans running (the Lending app's
  `Loan`, "—" without it); this month's claims by approval status.
- **separation**: relieving dates this month; Employee Separations Pending or In Process;
  Full and Final Statements not Paid; attrition: leavers of the last 12 months against the
  headcount averaged over its two ends; exits by month for 12 months.

The salary access answer from the dashboard call is kept per person and company for 10
minutes (`cache_key("salaries")`, cleared by Refresh), so the payroll part needn't ask the
ERP again; without it, the part asks `get_hr_data` itself. Only an answer is kept: an ERP
site that failed or is too old to say is asked again, rather than hiding payroll for the
10 minutes (found in the 2026-12-18 review).

## The page

`desk/src/pages/reports/HrDashboard.vue`, built from `desk/src/pages/reports/hr-dashboard/`.
The steps are defined once in `hrSteps.ts` (phase, icon, figures, chart, page tables and the
ERPNext doctypes); `hrStepRoutes.ts` holds their order and route names for the router and
the sidebar; `useHrData.ts` reads the dashboard call and the parts and runs Refresh.

- **Hero** (`HrHero.vue`): the date and company ("All companies" for someone over all of
  them), the title and a line on what the page is for, Refresh and **Monthly HR report**,
  and a chip for each thing worth a look today, each a link to its step: people at work,
  leave requests to approve (amber, with an icon), timesheets not logged on a working day,
  work anniversaries coming up. A chip with nothing to count is left out.
- **Tiles**: open roles (vacancies and applicants), employees, present today (those listed
  who signed in to the hub today and aren't on leave all day, out of everyone listed, with a
  meter; `today_status.present`; it opens the Attendance step's Today card with who is present
  and who isn't), on leave today, leave to approve, timesheets logged today (with a
  meter). Each opens its step.
- **Employee journey** (`HrJourney.vue`): the eleven steps in order, numbered in their phase's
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
| 03 Employees | active employees, anniversaries in 30 days | headcount by department |
| 04 Attendance & shifts | present, absent and late today, shift requests waiting | today: present, half day, on leave |
| 05 Leave | leave days and people on leave this month, waiting approval, starting in 30 days | waiting vs starting |
| 06 Timesheets | logged today, not logged yet, hours this week and this month (the hub's) | logged vs not logged |
| 07 Performance | appraisals in progress, self-appraisals due, goals off track, feedback open | appraisals by status |
| 08 Engagement | birthdays in 30 days, holidays this month, grievances open and resolved this month | grievances by status |
| 09 Expenses & advances | claims pending, advances outstanding, travel requests pending, employee loans | this month's claims by status |
| 10 Separation | exits this month, separations in progress, full and final pending, attrition | exits by month |
| 11 Payroll (salary access only) | net and gross pay of the latest period, draft slips, additional salary entries | net pay of the last 6 periods |

The mockup's "Overtime hours this month" became shift requests waiting (Overtime Slip is only
in the newest HRMS) and "Billable hours this week" hours this month (hub time logs have no
billable flag). Its "This month" button is left out: the page always shows today and this month.

### The step pages

`/hr/<step>` (route `HrStep:<step>`, `HrStep.vue`, which keys `hr-dashboard/HrStepPage.vue` by
the step since the router reuses the component between steps; Leave opens the
[Leave dashboard](#leave-dashboard) instead). Each shows the step's figures as tiles, its
chart, then:

- the dashboard's former detail card where there was one: Recruitment (vacancies, interviews,
  offers), Attendance (today's ring and who is away), Timesheets (by department),
  Performance (scores and the appraisal cycle), Payroll (the period against the last),
  Employees (work anniversaries);
- the records behind it (`HrRecordsTable.vue`, 20 at a time, then **Show all**), each opening
  on the ERP site in a new tab: onboardings, joiners and probations; active employees;
  today's attendance and shift requests;
  birthdays, holidays and open grievances (raised by, type, date and status only); pending
  claims and advances, travel requests and employee loans; separations, exits and unpaid
  full and final statements.

**Every figure opens what it counts.** A tile on a step page, and a figure box on the
dashboard's step card, links to the step's page with `?show=<target>` (`Figure.show` in
`hrSteps.ts`): a table's key, `chart`, or `card` for the detail card, with `:<tab>` for its
tab; Leave's figures open a section of the Leave dashboard (`month`, `balances`, `requests`,
`upcoming`). The page
scrolls to the target once its data is in, focuses it and rings it briefly in the highlight
orange; clicking the same figure again opens it again.

### Doing HR's work from the hub

The owner asked on 2026-12-18 for all HR work to be done from the hub: one generic form, and
approve, reject and submit as the signed-in person. `helpdesk/api/hr_actions.py` passes each
to TBO Smart's `hub_hr` on the ERP site (`leads.call`, the HR people of
`require_access` only), which acts as the person: their roles, the doctype's workflow and
HRMS's validations decide, exactly as on the desk. The hub keeps nothing.

- **New** (the step page's header, a menu when the step has more than one stage, `HR_STAGES`
  in `hrStepRoutes.ts`; a stage list's **New <doctype>**; the Leave dashboard's New) opens the
  doctype's own record page, new (`/hr/record/<doctype>/new`, see "A record's own page"
  below): every field the person may fill, laid out as the desk's form. Since 2026-12-19 this
  replaces the dialog that asked only the required and listed fields (`get_hr_form` and
  `create_hr_record` are no longer called; TBO Smart keeps them for older hubs).

  | Step | Stages (the sidebar; what New creates) | Setup (the step page's Setup card) |
  | --- | --- | --- |
  | Recruitment | Staffing Plan, Job Requisition, Job Opening, Job Applicant, Employee Referral, Interview Type, Interview, Interview Feedback, Job Offer, Appointment Letter | Interview Round, Job Applicant Source, Offer Term, Job Offer Term Template, Appointment Letter Template |
  | Onboarding | Employee Onboarding, Employee | Employee Onboarding Template |
  | Employees | Employee, Employee Promotion, Employee Transfer, Employee Skill Map | Department, Designation, Branch, Employee Grade, Employment Type, Employee Group, Skill, Identification Document Type, Employee Health Insurance |
  | Attendance & shifts | Attendance, Employee Checkin, Attendance Request, Shift Request, Shift Assignment, Shift Schedule, Shift Schedule Assignment | Shift Type, Shift Location |
  | Leave | Leave Application, Leave Allocation, Leave Policy Assignment, Compensatory Leave Request, Leave Encashment, Leave Policy, Holiday List | Leave Type, Leave Period, Leave Block List |
  | Performance | Appraisal Cycle, Appraisal, Goal, Employee Performance Feedback | Appraisal Template, KRA, Employee Feedback Criteria |
  | Engagement | Employee Grievance, Training Program, Training Event, Training Feedback, Training Result | Grievance Type |
  | Expenses & advances | Expense Claim, Employee Advance, Travel Request, Vehicle Log | Expense Claim Type, Purpose of Travel, Vehicle Service Item |
  | Separation | Employee Separation, Exit Interview, Full and Final Statement, Gratuity | Employee Separation Template, Gratuity Rule |
  | Payroll | Payroll Entry, Salary Slip, Salary Structure, Salary Structure Assignment, Additional Salary, Employee Incentive, Retention Bonus, Employee Benefit Application, Employee Benefit Claim, Employee Tax Exemption Declaration, Employee Tax Exemption Proof Submission, Employee Other Income, Salary Withholding | Salary Component, Payroll Period, Income Tax Slab, Employee Tax Exemption Category, Employee Tax Exemption Sub Category |

  Phase 2 (2026-12-19) brought in every HRMS v15 doctype but the system ones (Leave Ledger
  Entry, PWA Notification, Daily Work Summary and its group, and Leave Control Panel and other
  single doctypes). The payroll doctypes and Gratuity are for HR Manager and System Manager
  only (TBO Smart's `PAY_DOCTYPES`): anyone else's list or record says so. A stage list and a
  setup list are the same page (`HrStagePage.vue`, `hrListsOf` in `hrStepRoutes.ts`); setup
  lists stay out of the sidebar, which keeps to the day-to-day work, and are reached from the
  step page's **Setup** card. Interview Type is the exception: it is a stage, just before
  Interview (owner, 2026-12-28).

- **Approve / Reject / Submit** on each waiting record (`HrRecordActions.vue`,
  `act_on_hr_record`; `Table.actions`): leave waiting for approval (the Leave dashboard),
  shift requests waiting and expense claims pending (approve, reject), travel requests pending
  (submit: HRMS gives them no approval). A rejection asks for a reason, kept on the record.
  Leave, claims and advances go through the TBO Smart mobile app's approval path, a Shift
  Request takes Approved or Rejected and is submitted, anything else follows its workflow.
- **Onboarding as on the desk** (asked for on 2026-12-18). An Employee Onboarding created here
  takes its template's activities when it has none (the desk's form copies them in as the
  template is picked; TBO Smart's `save_hr_doc` does it here), so submitting it makes the
  project and tasks. A submitted onboarding's row in its list has **Create employee** while it
  has none: a new Employee's record page opens filled from the onboarding
  (`/hr/record/Employee/new?from_doctype=Employee Onboarding&from_name=…`; `get_hr_doc` with
  `from_doctype` and `from_name`, HRMS's `make_employee`, refused until the tasks needed first
  are done), saved the same way, and HRMS links the new Employee back. **Mark completed** (`act_on_hr_record` action
  `complete`, the desk's Mark as Completed) shows while it is Pending or In Process.
- After a change the page reads the step again (Refresh).

### A record's own page

`/hr/record/<doctype>/<name>` (route `HrRecord`; `<name>` `new` for a record not saved yet;
`HrRecord.vue` keys `hr-dashboard/HrRecordPage.vue` by doctype). The owner asked on 2026-12-19
for every ERPNext HR operation to work in the hub with all its fields (phase 1 of 2: this
page; phase 2 adds the HR doctypes the hub doesn't reach yet). Every stage list's and step
table's record ID opens it (the small icon beside it still opens the record on the ERP site).

- **The form** (`HrRecordForm.vue`, `HrRecordSection.vue`, `HrRecordField.vue`) is the desk's,
  from TBO Smart's `get_hr_doc` (`hr_actions.get_hr_doc`): its tabs, its sections (a folding
  one starts folded, as on the desk) and their columns side by side, and every field the
  person may read on the ERP site (field permission levels apply; hidden fields and those that
  need the desk's own scripts, such as buttons and HTML, are left out). A Job Opening's
  "Application Web Form Route" and "Publish Applications Received" aren't shown either
  (`hrRecord.ts` `UNUSED_FIELDS`; owner, 2026-12-26 and 2026-12-28): people apply on the careers
  site, which never shows how many applied, not on an ERP web form; its Route
  shows as "Website link", the opening's page there (`HrCareersLink.vue`). The desk's conditions
  (`depends_on`, `mandatory_depends_on`, `read_only_depends_on`, `eval:` expressions included)
  show, require and lock fields as on the desk (`hrRecord.ts` `holds`; an expression that reads
  what only the desk has, such as the person's ERP roles, shows its field). Every field type
  has its input: text, numbers, dates and times, Select, Check, Link and Dynamic Link (searched
  on the ERP site, `HrLinkField.vue`, once the field is opened; one that already holds a value
  looks up its label as the form opens, two fields at a time (`inTurn.ts`), so a long form can't
  take every worker of both sites; a search the ERP site refuses says why in the field's own
  list, not in a toast), Text Editor, Rating, Duration, and **Attach**
  (`HrAttachField.vue`: a private file of at most 10 MB sent to the ERP site,
  `attach_hr_file`, and opened through the hub, `hr_file`, so it opens without signing in
  there). A field fetched from a link (`fetch_from`, an employee's name) fills as the link is
  picked (`get_hr_link_values`) and empties with it. Tables (`HrRecordTable.vue`) show the
  desk grid's columns; a row opens to all its fields; **Add a row** starts one with the desk's
  defaults, and rows can be removed. A Link field to a small setup record keeps **New
  <doctype>** (`HrRecordDialog.vue`, the same form in a dialog, then picked). A doctype named by
  hand asks its name first.
- **An Employee's photo and profile** (asked for on 2026-12-27, redesigned on 2026-12-30). A
  saved employee's page opens with the dark `bg-hero` panel (`HrEmployeeHero.vue`), over every
  tab: the photo, name, status, designation, **Send email** (company email, else personal),
  employee ID, department, branch and time with us (to the relieving date once Left). The page
  header then holds only the way back and the actions. HRMS draws its Profile tab with a Vue
  component of the desk (`hrms.employee_profile`); the hub draws its own there
  (`HrEmployeeProfile.vue`): cards for the job details, the manager (a link to their page) and
  contact, only what the person may read. A field still empty that they may change shows
  **Add**, which opens its tab with the cursor in it. Any other `Vue Component` field, and a
  section or tab left with nothing to show (a new employee's Profile), is left out. The
  **photo** is changed or removed with the camera button on it, or among the Details, then saved
  with the record: a JPG, PNG or WebP (`useHrFile.ts` sends it, for the panel and
  `HrAttachField.vue`, which shows an Attach Image field's picture). It needs TBO Smart's API
  v1.59: the desk hides the field, and an older one neither sends nor saves it, so the photo
  doesn't show. Going to another record with unsaved changes asks first, as leaving does.
- **What can be done** follows `permissions` and `workflow` from the ERP site: **Save** a new
  record or a changed draft, **Submit** a saved draft, **Update** a submitted record's fields
  allowed on submit; under ⋯ **Cancel** (asks first), **Amend** a cancelled one (a new draft
  amending it, saved as a new record), **Open on the ERP site** and **Delete** (asks first; an
  applicant or an opening shows what goes with it, "Deleting an applicant or an opening");
  with a workflow its actions sit in **Actions** instead of Submit and Cancel. **Actions** also
  holds the desk form's buttons a record needs (TBO Smart's `DOC_METHODS`,
  `run_hr_doc_method`): a Payroll Entry's Get Employees (draft), Create Salary Slips and Submit
  Salary Slips (submitted); an Appraisal Cycle's Get Employees, Create Appraisals and Complete
  Cycle; a Shift Type's Mark Attendance. What HRMS says as one runs shows as the toast; they
  show only with no unsaved change. The state shows
  beside them (Not saved, Draft, Submitted, Cancelled, or the workflow's state). Fields that
  can't be changed show their values. Saving checks the required fields that show first and
  names those still empty; the ERP site's refusal shows above the form; a record changed on
  the ERP site since the page read it is refused there, so nothing is overwritten. Leaving
  with unsaved changes asks first. After a new record is saved the address becomes its name.
- **Private text**: a leave reason or grievance detail shows on the record's page to whoever
  may read it on the ERP site, as on the desk (decided on 2026-12-19); lists and dashboards
  still leave it out. Pay and bank details (CTC, salary mode, bank account, IBAN and the like)
  show only to HR Manager and System Manager, and anyone else's save leaves them as they are.
- **Microsoft 365, then the hub account** (an Employee's page only, asked for on 2026-12-26).
  Both sit inside the form's **User Details** section, above its fields (the section holding `user_id`; it opens
  by itself on an Employee, through `HrRecordForm`'s `section` slot and `extendedBy`; above the
  form if the person can't read that field), one row each (`HrAccountRow.vue`; the hub account
  on top once it can be made, as HR's next step, then Microsoft 365), with its
  button in the row, decided on 2026-12-27 so HR finds them where the employee's user is:
  - **Create Microsoft 365 account** (`HrMicrosoft365Account.vue`): the employee's Microsoft 365
    account from TBO Smart's `tbo_smart.api.microsoft365` (its `docs/microsoft-365.md`;
    `docs/hub-leads-api.md` §2.40, v1.55), through `hr_actions.get_m365_account`,
    `create_m365_account` and `refresh_m365_status` as the person. The card shows only when the
    ERP site answers: not when the feature is off there, its TBO Smart is older, or the person
    may neither create nor see an account (a refusal reads as "nothing to show", not an error).
    With an account it shows the email and **Active** or **License pending** (with **Refresh
    status**, for when IT assigns the license by hand). The button (HR Manager on the ERP site,
    an active employee) opens a dialog with the username pre-filled (`suggestion`, the first
    name) and the domain beside it. A taken username, a deleted account with it, no free
    Business Basic seat or Microsoft's refusal shows in the dialog, with nothing made. Once
    made, the dialog shows the email and the **temporary password once** (copy button; it
    doesn't close on an outside click, and the hub keeps the password nowhere), a warning when
    the license couldn't be assigned or the seat is in an expired or unpaid subscription, and
    the page reads the employee again (their company email is now the account), keeping what
    was typed and not saved (`useHrRecord.reread`).
    An employee whose **User ID** is already on the Microsoft 365 domain gets no button (asked for
    on 2026-12-29): the row names that email instead. Their account was made outside this page, so
    the ERP site has no Microsoft ID for it and still answers `can_create`; no license status
    shows, as it isn't known, and the Hub account row stays hidden.
  - **Create user** (`HrHubAccount.vue`, `HrCreateUserDialog.vue`; the design "Create user
    by role", Idea 2): shows once the Microsoft 365 account exists, and the button once its
    license is Active (the email to set a password goes to that mailbox). It makes the
    employee's hub account and ERP user at once, in one step, and fills User ID; **Create ERP
    user** does the second for a hub account without one. See employee-onboarding.md, "From the
    Employee record".
- States: a skeleton while it loads, an error with Retry, the ERP site's refusal, a table with
  no rows yet.

### Hiring from an applicant

Asked for on 2026-12-26: the pages of a Job Applicant, an Interview and a Job Offer lead from
one to the next with buttons in the header (`HrHiringActions.vue`, shown while nothing is
unsaved). `hr_hiring.get_applicant_hiring` reads the applicant's interviews that aren't cancelled
and their open offer (TBO Smart's `get_hr_rows`); every record is made and saved with
`save_hr_doc`, so HRMS's own checks apply.

- **Schedule interview** (a Job Applicant not Accepted or Rejected, as on the desk;
  `HrScheduleInterviewDialog.vue`, a `HrInterviewRound.vue` each): the round, date, from and to
  times, **Online or offline** (online asks the meeting link, offline the place), interviewers
  and notes. Online or offline, the link and the place are TBO Smart's own fields on the
  Interview (HRMS has none); an ERP site on an older TBO Smart hasn't them and isn't asked. They
  go in the interview emails. The round is an Interview Type (HRMS 16; an Interview Round
  before it), and picking one shows what it is about (skills, expected rating, designation,
  description) and fills in its interviewers. At least one interviewer is needed (owner,
  2026-12-28; HRMS doesn't ask, so `save_hr_doc` refuses a new interview without one). Times are
  picked and shown with AM or PM here and on every other HR page (`TIME_FORMAT`): a browser's own
  time box follows the computer's clock, so many showed none. One round is needed; **Add round** gives up to
  three in all, counting those the applicant has. With three or more, one more can still be
  scheduled at a time. Said before HRMS would refuse it: a round for another designation, a
  round the applicant already has, an end before the start. Rounds are saved one after another:
  if one is refused, those before it are kept and it stays open with the reason.
- **Open interview** once there is one; with several, a menu names each (round, date, status).
- **Reschedule** (an Interview's page, while it is a Pending draft; `HrRescheduleDialog.vue`):
  a new date and times, and link or place, saved on the interview (TBO Smart v1.57: HRMS refuses
  new times in a plain save). HRMS's own reschedule email isn't sent, as it is only sent by its
  desk button; Settings → Recruitment emails sends **Interview moved**
  ([recruitment-emails.md](recruitment-emails.md)).
- **Create job offer** once an interview is **Cleared** (on it and on the applicant), or **Open
  job offer** when there is one not rejected or cancelled. The new Job Offer's page opens filled
  with the applicant's name, email and designation and their opening's company, department,
  employment type and branch, dated today (`hr_actions.new_job_offer`: the hub fills it, as TBO
  Smart maps only an onboarding to an Employee), and is saved from there.
- **Generate job offer** (a saved Job Offer) opens `/hr/job-offer/<name>/letter`
  (`HrJobOfferLetter.vue`), laid out as a lead's proposal pages: back and a breadcrumb in the
  header, the offer's details on the left as titled cards one under another (the ERP form's
  tabs, `HrRecordForm`'s `cards`), and its letter on the right, redrawn as they change. **Save
  changes**, then **Download PDF**. The form's print settings (letter head, print format) are
  left out here, as the letter uses the hub's letterhead; they are on the offer's own page.
  Going to a field scrolls the letter to the part it fills, level with the field and tinted, and
  a redraw keeps it there; the letters' templates name those fields in `data-field`. A field the
  letter doesn't show leaves it still.
  The letter shows whole and scrolls with the page, so none of it is cut off (owner,
  2026-12-28). Only one over twice the page's height scrolls in a box of its own, or
  it couldn't stay beside the fields.
  The page starts on the letter for the offer's designation or department
  (`hr_hiring.letter_for`): one of HR's own (below) when its **Used for** words match, else one of
  the three built in. The **Letter** field picks another while the offer is an open draft, and says
  why when it can't; the pick is kept once the text is saved or the offer is marked ready:
  - **Standard**, for every role that isn't one of the two below: HR's own offer letter (owner,
    2026-12-29, in place of the hub's earlier one). Compensation, probation, working hours, role,
    notice and acceptance start as `job_offer_letter_standard.md` has them. Its **Role &
    responsibilities** starts empty, as HR's file only had an accountant's duties: HR writes them
    for each offer, the page says so, and the offer can't be marked ready without them.
  - **Accounts**, for "accounts", "accountant", "accounting", "finance" or "financial" (not an
    "Account Manager"): the same letter with the accountant's duties of HR's file
    (`job_offer_letter_accounts_duties.md`).
  - **Sales**, for "sales" or "business development": HR's letter for sales people (2026-12-27),
    with their duties, incentives, leave and confidentiality (`job_offer_letter_sales.md`).
  All are one template (`helpdesk/templates/hr/job_offer_letter.html`), on the hub's default Letter
  Head on every page, for the preview (`hr_hiring.preview_job_offer`) and the PDF
  (`job_offer_pdf`). The offer fills the name, designation, company, dates, monthly salary (HRMS's
  gross pay, else a twelfth of the CTC; in rupees unless the offer has a currency), probation,
  notice, weekly off, validity, further terms and the salary break-up; a needed value still empty
  prints as a blank line, and the working hours are the letter's own text. HR's file asks for a
  signed copy; the letter also names the email's link, where the applicant accepts. A new offer
  starts at 90 days' notice as the letters say, where HRMS starts at 30. It is signed for by
  whoever makes the PDF, as HR Administrator, with room to sign by hand. Pay shows only to who may
  read it on the ERP site.
- **Editing the letter's text** (owner, 2026-12-28), for one offer, on the left of the letter page
  as a proposal's sections are (the same `ProposalBlocks.vue`): each section opens to its heading
  and text, and can be switched off, moved, removed, added or reset to the standard text;
  **Reset all** puts the whole letter back. The clauses' numbers follow. The
  text is typed as a proposal's, and `{position}`, `{monthly salary}` and the like fill in from the
  offer, so a later change of salary still reaches a clause HR reworded; a paragraph naming a
  value the offer leaves empty is left out (`helpdesk/offer_letter_text.py`). What is typed is
  escaped. **Save changes** keeps it with the letter picked (`hr_offer_email.save_offer_text`, on
  HD Job Offer Letter `texts`), only where it differs from the standard text; the PDF and the
  email use it. It locks with the offer: ready to send, or sent. The letter's header, signature,
  acknowledgement and salary table aren't edited here.

#### HR's own letters

Asked for on 2026-12-28. **HR → Recruitment → Offer letters** (`/hr/offer-letters`,
`HrLetterTemplates.vue`) lists the letters: the three built in, then HR's own (**HD Offer Letter
Template**). **New letter** starts from Standard and **Copy** from any letter
(`HrLetterTemplate.vue`): its name, what it is **used for**, whether it is **in use**, and its
sections, edited as on an offer, beside a preview with example details
(`helpdesk/api/hr_offer_letters.py`).

- Every letter has the one design and the same `{placeholders}`; only HR's own leave the sales
  targets and incentives out of the acknowledgement. The built-in letters aren't edited here.
- One that keeps an empty **Role & responsibilities** section, as a copy of Standard does, leaves
  the duties to each offer, which can't be marked ready without them.
- **Used for** is words, separated by commas, matched whole in the designation or department, so
  "Intern" isn't found in "International"; the longest match wins. HR's letters go before the
  built-in rule, and two in use can't have the same words. They are words rather than links as
  designations are the ERP site's.
- Saving refuses a `{placeholder}` the letter can't fill in, as it would print as typed.
- Marking an offer ready, or sending it, holds the letter's text on the offer
  (`HDJobOfferLetter.keep_text`), so editing the letter later doesn't change that offer.
  Reopening it lets it follow the letter again.
- One an offer uses can't be deleted, only turned off. Who may create, edit and delete follows
  the company role's ticks for "Hire, work, grow, pay and exit".

#### Sending the offer

Asked for on 2026-12-27 (`helpdesk/api/hr_offer_email.py`; buttons in `HrJobOfferLetter.vue`):

- **Mark ready** makes a draft offer read-only and keeps the letter picked (none
  picked, the role decides it when it is sent); **Reopen**, in the
  same place, makes it editable again. Meanwhile `save_hr_doc` refuses a change from any hub page.
  The mark is the hub's (**HD Job Offer Letter**, one per offer): HRMS 16 puts a draft back to
  "Draft" whatever status it is given, and a submit can't be taken back. The ERP desk doesn't
  know the mark. HRMS gives the last offer's number again once that offer is deleted, so the mark,
  the emails and the applicant's link are kept with when the offer was made (`offer_created`), and one made later
  under the same number starts afresh.
- **Send email**, once it is ready, opens the email (`HrSendOfferDialog.vue`) with the
  applicant's address, a subject and a message to change; the letter goes as a PDF. Sending
  submits a draft offer on the ERP site, attaches the PDF to it there, and sets it to
  "Awaiting Response". The email is only queued once the ERP site took all of that; if it
  refuses a later step, the offer can be submitted already but nothing is sent, and sending
  again carries on from there. It is sent from the account in Settings → Recruitment emails, and
  replies go to that page's address, else to whoever sent it. **Send again** until it is answered.
- **Sent to the applicant** (`HrOfferEmails.vue`, on the letter page and the Job Offer's page):
  each email's address, time, sender and subject, and **View sent offer**, the PDF that went,
  read from the ERP site by those who may read it there.
- **Mark accepted**, beside Send email once the offer is ready: HR's own word that the applicant
  accepted by email, on a call or on a signed copy. An offer never emailed is submitted first.
  **Mark rejected**, beside it, does the same when they said no or the offer is withdrawn
  (`mark_answer`). Both ask first; nobody is emailed, and the applicant's page then says the offer
  is closed, not that they declined it. The page shows who answered and when, unless the status
  was changed on the form or the ERP desk, which don't tell the hub.
  On a phone these, Download PDF and Send again are in the ⋯ menu.
- The applicant's answer is the offer's **Status**, the one field that can change after it is
  sent, by the applicant (below), Mark accepted, Mark rejected or the form. **Accepted** shows **Create employee** (`HrOfferEmployeeButton.vue`): a new Employee
  filled from the offer by TBO Smart (`MAPPERS`, v1.57), then **Open employee** (found by its
  offer on HRMS 16, by its applicant before it).

#### The applicant's page

Asked for on 2026-12-27. The offer's email ends with a link to `/job-offer?token=…`
(`helpdesk/www/job-offer.html`, `helpdesk/api/job_offer_portal.py`), which needs no login:

- **The offer**: position, company, dates and the letter as it was last sent, then **Accept
  offer** or **Decline** (asked once more). The offer's status on the ERP site becomes Accepted or
  Rejected, and HRMS marks the applicant the same. It can't be answered after `offer_valid_till`.
- **Personal details**, once it is accepted, however it was: name, gender, date of birth, contact,
  addresses, emergency contact and, if they like, bank and tax. They go straight to **TBO Joining
  Details** on the ERP site (TBO Smart v1.58, `save_joining_details`) and fill the Employee made
  from the offer or its onboarding. The hub keeps only when they arrived, and the page never shows
  them again, so someone else opening the link reads none of them.
- **Offer accepted** (`HrOfferAnswer.vue`, on the letter page and the Job Offer's page): who
  accepted it and when, whether the details arrived, **View details** (the ERP site's record; bank
  name and account only for the salary roles), and **Send details link**, an email of its own for an
  offer accepted without the page. Sending it again opens the form once more, and what is sent then
  replaces it. Not once the employee is made.
- **The link** is a random token; only its hash is kept (HD Job Offer Letter). It works for 30
  days, 30 more from accepting, and a newer link replaces it. It stops with the offer it was sent
  for, whose number HRMS can give to another once it is deleted. Calls are limited per link.
- The ERP site needs a person to act as, and the applicant isn't one: their answer and details are
  taken **on behalf of whoever sent the link** (`link_sent_by`), who needs their HR role there
  still; else the applicant is asked to try later or reply, the reason is in the Error Log, and
  sending the link again as someone else mends it. That person is emailed on each answer, without
  any of the details. Before TBO Smart v1.58 everything but sending the details works.

### Deleting an applicant or an opening

Asked for on 2026-12-28. The ERP site refuses to delete a record others link to, so an applicant
once interviewed, or an opening once applied for, could never be deleted from the hub. **Delete**
on a Job Applicant's or Job Opening's page now deletes all that was made while hiring
(`HrDeleteDialog.vue`; `hr_actions.get_hr_delete_plan`, then `act_on_hr_doc` with its `plan_key`;
TBO Smart v1.64):

- An applicant goes with their interviews, interview feedback, job offers, the personal details
  they filled in and the files attached to any of these; an opening with all of that for each of
  its applicants. The dialog lists every record first. For an opening its title has to be typed,
  as many people can go at once.
- **Someone hired is kept**: when an Employee was made from any of the applicants, nothing can be
  deleted and the dialog names the employee.
- **All or nothing**: the ERP site deletes them in one go, so a refusal (an appointment letter or
  an onboarding still linked, no permission) leaves everything as it was and the dialog says why.
  It is refused too when the records changed since they were listed (someone applied meanwhile);
  the list is read again. More than TBO Smart's limit of records at once is refused.
- Who may delete is the ERP site's rule (HRMS 16: HR Manager), besides the hub's Delete action on
  this page. HRMS lets only interviewers delete feedback; it goes with its interview.
- The hub's own records of a deleted job offer and interview (HD Job Offer Letter, HD Interview
  Email) are deleted with them, so the applicant's link stops working. No email is sent: cancel an
  interview first if people should hear of it.
- The ERP site keeps its usual copy of what was deleted in **Deleted Document**, where a System
  Manager can restore it, or delete it for good when a person asks for their data to be erased.
- With an older TBO Smart only the record itself is deleted, as before.

### Stage lists

`/hr/<step>/<stage>` (route `HrStage:<step>:<stage>`, e.g. `/hr/recruitment/job-opening`;
`HrStage.vue` keys `hr-dashboard/HrStagePage.vue` by step and stage), asked for by the owner on
2026-12-18 so every step's stages sit under it in the sidebar. The page is one record type's
own list from the ERP site (`hr_actions.get_hr_list`, TBO Smart's `get_hr_list`): its latest
100 the person may read, newest first; the record's ID (opening its record page, with an icon
to open it on the ERP site), then the
doctype's title, the fields HRMS lists and its status (at most six, never private text).
**New <doctype>** (its record page, new) when the person may create it there; a draft row has the doctype's
actions (Approve and Reject where it has an approval, else Submit where it is submittable),
and a submitted row what it offers after (`done_actions`, see onboarding above).

**Rows** (asked for on 2026-12-31): on every HR page, a row or list line that stands for a record
or a person opens it from a click anywhere on it, not only on its ID or name (`rowClick.ts`):
these lists, the leave approvals, the leave report (the Employee), Employee leave and the
department hours (which unfold), a form's child rows, the offer letters, the recruitment and
anniversary cards, and the HR and recruitment reports. Links and buttons in a row keep their own
action, Cmd or Ctrl opens a new tab, and dragging over text to copy it opens nothing. Totals and
charts have no record, so they neither light up nor open.

**Filters** (asked for on 2026-12-18) sit above the list and are asked of the ERP site, so they
reach past the latest 100: a search in the ID and title, a filter for each Select column (its
options) and Link column (a record searched as in a form), and the state (draft, submitted,
cancelled) for a submittable doctype; **Clear filters** drops them. TBO Smart takes filters
only on the list's own columns and docstatus, so private text can't be probed.
Its header links back to the step. States: a skeleton, an error with Retry, "the ERP site
hasn't …" for a doctype not installed there, and an empty list.

Every chart has its numbers in words beside it or as its accessible name. The phone view
stacks the cards and the journey scrolls sideways. All states: skeletons, an error with Retry,
the ERP notice, each part's own states, empty tables.

## Leave dashboard

HR → Leave (`/hr/leave`, `hr-dashboard/HrLeaveDashboard.vue`; `hr_leave.get_leave_dashboard`),
asked for on 2026-12-18 from the owner's mockup. Its hero says who is out today (of the
headcount, with who is at work; the card opens the Attendance step's today card,
`/hr/attendance?show=card`, asked for on 2026-12-19) with **Review N requests** (scrolls to the approvals) and
Refresh; then three tiles: on leave today, taken this month (against last month) and waiting
approval (the oldest). Each opens a panel naming the people it counts (asked for on
2026-12-23): who is out, with their leave type and the day they are back (`HrOutTodayList.vue`,
the Today card's list too); who took leave this month, the most days first, with each leave's
dates and type (`month.per_person`; a leave across months counts only its days in this one); and
the applications waiting, with **Approve or reject**, which goes to the approvals below (both
`HrLeavePeopleList.vue`). The next 30 days, average balance and sick leave share tiles were
removed on 2026-12-23 at the owner's request; their sections stay. `?show=<section>` (`month`,
`balances`, `requests`, `upcoming`), from the HR dashboard's Leave card, scrolls to a section. Then:

- **Leave taken by month**, January to this month (days of approved leave, a leave across
  months shared out by its calendar days) and **Leave by type** this year (a ring and its
  figures).
- **A calendar** of people on leave each working day, darker the more, holidays marked H,
  weekly offs faint, today ringed; it steps through the year and the next 30 days. **Full
  calendar** opens the [Leave calendar](#leave-calendar).
- **Leave by department** this month (days and people) and **Average balance left** per leave
  type: days left per employee against the average allocated, from the Leave Allocations in
  force today (TBO Smart's `get_hr_rows`; without them only the days left), and all types
  together.
- **Waiting for approval** (the `leave_requests` part) with each employee's balance of that
  type, Approve and Reject; five, then **View all**.
- **Coming up: next 30 days**, a time line of approved leave per person in its type's colour.

Each leave type keeps one `--cc-*` colour across the page, in the order of the year's most
taken. The year's leave is `get_hr_data` from 1 January to today (the hub's mirror, of the listed
employees only, without the ERP site, with a notice); the leave ahead is HD Leave. Reasons are never passed on. **New**
creates Leave Application, Leave Allocation, Compensatory Leave Request or Leave Encashment.

## Leave calendar

HR → Leave → Leave calendar (`/hr/leave-calendar`, route `HrLeaveCalendar`,
`hr-dashboard/HrLeaveCalendarPage.vue`; `hr_leave.get_leave_calendar`), asked for on
2026-12-30 with a design the owner approved (soft colours). A month at a time, past or ahead:

- **The month** (`HrLeaveMonth.vue`): a bar per leave across its working days, with the
  person's initials and name, in its type's colour; dashed while it waits for approval, ½ for
  a half day. A bar breaks at days off, which a leave doesn't count; a leave with
  no working day on the hub's calendar (another holiday list applies) shows on its days off. Three lines a week, then
  **+N more**. Holidays are gray and named, today is ringed, Sundays are narrow.
- **Details** (`HrLeaveDetails.vue`), beside the month (under it below 1280 px): clicking a
  name shows the dates, duration, the day they return, applied on, approver, today's balance of
  that type, and who else of the department is on leave on those dates, with
  Approve and Reject while it waits, and a link to the application. Clicking a day or
  **+N more** lists everyone away. Never the reason: it stays on the application. They return on
  the first working day no other approved leave of theirs covers (a half day alone: the same
  day); for this and the department, leave is read 92 days either side of the month
  (`CALENDAR_MARGIN`).
- **Hero**: who is on approved leave today, and the requests waiting (the `leave_requests`
  part), which opens the Leave dashboard's approvals. Light here (`hero-soft`).
- **Filters**: an employee search, the department, and the month's leave types with counts.
- **A phone** lists the days with someone away instead of the grid.
- **Source**: Leave Applications, Approved and submitted or Open drafts, read live with
  `get_hr_rows` as the signed-in person, so the ERP site decides whose leave they see.
  Balances come apart (`get_leave_balances`), so the month doesn't wait for them. Without the
  ERP site: a notice, and the approved leave in HD Leave of the listed employees; an empty
  month then says the hub has none saved, not that no one is on leave.
- **Colours**: `--leave-1…6` in `theme.css`. Casual, sick, privilege (earned, annual) and
  unpaid leave keep theirs (`leaveTones`); other types take the rest in turn.

## Employee leave

HR → Leave → Leave balances (`/reports/hr-leave`, route `HrLeave`, `desk/src/pages/reports/HrLeave.vue`;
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
- Read only here: leave is applied for on the Leave dashboard's **New** and approved in its
  Waiting for approval.
- **Monthly report** in the header opens the monthly leave report.

## Monthly leave report

HR → Leave → Monthly leave report (`/reports/hr-leave-report`, route `HrLeaveReport`,
`desk/src/pages/reports/HrLeaveReport.vue`; `helpdesk.api.hr_leave.get_leave_report`), asked for
on 2026-12-19: one month's leave for every employee, in one table.

- **Filters**: the month (the last 12, `?month=2026-12`) and one employee or all
  (`?employee=`, the staff key; the page filters itself, so changing it doesn't ask the ERP
  site again).
- **Figures**: employees, how many took leave in the month, and the days taken.
- **Columns**: the employee and department; the month's leave, a line each (dates · type ·
  days, earliest first); the month's days; the days taken from 1 January to the month's end;
  the days left of each leave type anyone has (— without an allocation); and the total left.
- **Source**: `get_hr_data` asked twice, because it counts a leave's days inside the period it
  is asked for (without holidays): for the month, which gives the month's days and the
  balances on its last day, and from 1 January to the month's end for the year (one ask in
  January). In the month under way the period ends today, so a balance is today's and never
  includes leave not yet taken.
- Without the ERP site a notice says so and the days and balances read "—", never 0.
- **Download PDF** (`hr_leave.export_leave_report`, with `employee` when one is picked): the
  reports' 16:9 slide deck (`helpdesk/report_slides.py`): a cover with the three figures, then
  the table, eight employees a slide, each one's leave dates under their days.
- **Sections**: Summary (the three figures), Leave taken and Balances (the table's columns), as
  tabs and in *Choose sections* (`docs/sales-reports.md`; `hr_leave.REPORT_SECTIONS`). In the
  PDF the Summary is the cover's figures.

## Employee leave balance report

**Download leave report** in the Leave dashboard's hero (`HrLeaveReportDialog.vue`;
`helpdesk.api.hr_leave_balance`), asked for on 2027-01-02: a PDF for HR with each employee's
entitlement and balance, a row per employee and leave type, in the reports' slide deck: a cover
with the totals, then the table, each slide holding the rows that fit (`slide_pages` counts their
height, as a slide cuts off what runs past it).

- **Columns**: Sl. No., employee ID, name, department, designation, branch, leave type, opening
  balance, allocated, taken, pending, balance and year.
- **Filters**: from and to date (this calendar year at first; a year at most, and not starting
  after today), employee, department, branch, designation, leave type, approval status and
  leave status. `get_filters` gives their choices as the dialog opens.
- **Opening**: for an allocation already running when the period starts, what was left the day
  before; otherwise the days the period's first allocation carried forward. **Allocated** is the
  new days of the allocations starting in the period, without those carried forward.
- **Taken** and **balance** are as of the to date, or today while the period still runs, so a
  balance never counts leave not yet taken. **Pending** is the open applications of the whole
  period, also those ahead. The balance is the ERP site's own, so expired, encashed or monthly
  earned days can make it differ from opening + allocated − taken.
- A leave type without an allocation (leave without pay) reads — for opening, allocated and
  balance. Someone with no leave at all still has a row.
- **Approval status** (open, approved, rejected) and **leave status** (upcoming, on leave now,
  completed) keep the rows with an application like that in the period, one application having
  both; they don't change a row's figures, so its balance stays the real one. Leave status alone
  passes over rejected leave.
- **Source**: `get_hr_data` for the period (employees, leave taken, balances) and, when an
  allocation was already running, for the day before it; branches, Leave Allocations and Leave
  Applications with `get_hr_rows`; all as the signed-in person. Without the ERP site there is no
  PDF: the dialog says why. No reasons for leave.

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

**Days ahead** (asked for on 2026-12-18; set in Settings → Recruitment emails since 2026-12-27,
[recruitment-emails.md](recruitment-emails.md)): each HR Manager (not HR Users) also gets one
notice when an anniversary is up to `remind_hr_days` away (7 by default, 0 for on the day only):
"Omid Other (Sales) completes 2 years at work in 7 days, on Fri 25 Dec: joined 25-12-2024.",
once per employee and year (`work-anniversary-soon:<employee>:<year>`). A day the job missed
still gets it within those days, with the days left.

**By email** (asked for on 2026-12-18): both notices are also emailed, unless the person turned
email notifications off, with the editable wording "Work anniversary coming up" and "Work
anniversary today" (`send_notice`, `recruitment_emails.send`): the employee's designation,
department, the date, when they joined and a link to the dashboard. The HD Notification itself
goes by chat only when HD Chat Settings is on and skips its own plain email, so each person gets
one email. If no email account sends, the bell and chat notices still go and the error is logged.

**The employee's wish** (2026-12-27, off by default): with "Wish the employee on the day" on, the
employee gets "Happy work anniversary" on the day, once (`wish`), even when no one has an HR
role.

An anniversary is the joining day in a later year: none in the year someone joined; a 29
February joiner's is 28 February in other years (`anniversary_on`).

#### The appointment letter

Asked for on 2026-12-29, from HR's eight appointment letters (`HrAppointmentLetter.vue`,
`helpdesk/api/hr_appointment.py`). **Generate appointment letter** on an accepted Job Offer, or
**Appointment letter** on its letter page, opens `/hr/job-offer/<name>/appointment-letter`: laid
out as the offer's letter page, with the same text editor (`HrLetterText.vue`), live letter
(`HrLetterPreview.vue`) and template.

- **Which letter**: HR's files are one text (`templates/hr/appointment_letter/standard.md`) with
  each role's own duties and performance evaluation (a file per role beside it): Accountant,
  Content Writer, Digital Marketer, ERP Consultant, Frappe Developer, Graphic Designer, Project
  Coordinator, and Videographer & Editor. The designation picks one
  (`offer_letter_text.appointment_role`; an accounts department makes it the accountant's), and
  the **Letter** field another. Any other role, sales too, starts on **Standard**, whose duties
  and evaluation are empty: HR writes the duties, and it can't be sent without them.
- **Its values** are the accepted offer's: name, designation, company, dates, salary, probation,
  weekly off and notice. A sent offer can't change, so the letter has a **Date of joining** of its
  own, needed before it is sent; anything else is changed in its text.
- **Save changes** and **Send email** need the offer accepted and the person allowed to change it
  on the ERP site. There is no Mark ready: the offer is already fixed, and a corrected letter is
  sent the same way (**Send again**). The PDF is attached to the Job Offer on the ERP site and
  goes by email with no link, as HR's letter asks for a signed copy back. **Sent to the
  applicant** lists each email with the letter that went.
- The hub keeps all this on the offer's HD Job Offer Letter (`appointment_*`). HRMS's own
  Appointment Letter record isn't made: it needs a template of its own there, and holds none of
  the salary, probation or notice.

### The experience certificate

Asked for on 2026-12-29, in HR's own wording (`HrExperienceCertificate.vue`,
`helpdesk/api/hr_experience.py`, `templates/hr/experience_certificate.html`). **Experience
certificate** on the page of an Employee saved as **Left** opens
`/hr/employee/<name>/experience-certificate`: its details on the left and the certificate on the
right, on the site's default Letter Head, header and footer (`letter_head_page.css`, shared with
the offer and appointment letters).

- **Its values** are the Employee's: name, designation, date of joining and relieving date (the
  last working date). It isn't made while one is missing, or for anyone not Left. HR sets only
  the **certificate date** (today to start with) and the **title** (Mr., Ms. or Mrs., from the
  employee's salutation, else their gender; left out when neither says). The wording is fixed and
  names Team Back Office International, whichever company the employee is under.
- **Download PDF** saves nothing on the ERP site. **Save to employee** attaches the PDF to the Employee on the ERP
  site, and **Send email** does that and emails it, to their personal email to start with, as the
  company mailbox closes when they leave. The attached PDFs are the record of what was issued;
  the hub keeps only the serial number. Both need edit access here and to the Employee there.

#### HR's signature and the company seal

Asked for on 2026-12-30. **Settings → Letter signature** (`LetterSignature.vue`,
`helpdesk/api/hr_letter_settings.py`) holds one signature and one seal, a PNG or JPG each. They
print side by side in the space above **HR Department** on the experience certificate: in the
preview, the PDF, the saved copy and the email.

- Admins, Agent Managers and HR Managers (`can_onboard`) set them. The certificate's page links
  there with **Add signature and seal**.
- **Include signature and seal** on the certificate is ticked to start with; without it the space
  stays blank to sign by hand. Only those who can edit in HR's steps (`hr-steps`), who can save and
  send the certificate, get them printed; the server leaves them out for anyone else.
- They are kept as data URIs in the Single **HD HR Letter Settings**, not as Files, so a signature
  has no address to open and moving files to the bucket doesn't touch it. The upload is turned
  upright, made at most 800 px and saved again as a PNG, which drops a photo's metadata.
- A PDF holds its own copy, so changing or removing an image leaves what was issued as it was.
  Issuing a certificate again uses the images set then.

### Letters' serial numbers

Asked for on 2026-12-29. An appointment letter is numbered `TBO/AL/26/0001` and an experience
certificate `TBO/EL/26/0001`: 26 is the current year, and each letter counts from 0001 again every
year. The number is the ID of an **HD Letter Number** (`hd_letter_number.py`), the register of
what was issued.

- It is given when the letter is first issued: downloaded or sent, or a certificate saved to the
  employee. The preview shows `TBO/EL/26/____` until then, so looking uses up no number. An
  appointment letter gets none before its offer is accepted.
- A job offer or an employee keeps its number, so a corrected or resent letter has the same one,
  also in a later year. A new record that got a deleted one's ID gets its own (`record_created`).
- A download is a GET, which Frappe doesn't commit: `issue_number` asks for it
  (`frappe.local.flags.commit`).

## Tests

`helpdesk/tests/test_hr_dashboard.py` (FakeCRM's `hr_rows` stand in for HRMS, answered to
`get_hr_rows` by `FakeCRM.hr_answer`; `make_hrms_rows` and `make_hrms_journey_rows` in
`helpdesk/test_utils.py`): access,
today's leave and logged time, upcoming leave, balances for people without leave, an
employee without a hub account, employee leave with and without the ERP site, no salaries in the department rows,
anniversaries (and the leap day and first-year rules), the notice once and only to HR
people, the week-ahead notice once and only to HR Managers, both emailed with chat on, the days
ahead as set (and none at 0), the emails' own wording, the employee's wish once and only when on, recruitment, payroll only with salary access, the appraisal cycle in progress,
leave waiting without reasons, a site without HRMS or access, reads through TBO Smart as
the person, an older TBO Smart, the cache and Refresh, the roles; HR's work through TBO
Smart as the person, a decision forgetting the parts, a stage list with the ERP address,
lists' filters and new records made from another passed through, a record page's workflow
action, desk buttons, fetched values and files passed through, and HR's work only for HR;
an applicant deleted with its plan and the hub's own records, and no plan from an older TBO Smart;
an applicant's interviews and open offer, a job offer filled from the applicant, the offer
letter (only what is filled in, nothing run), an accountant's duties, not ready before its duties
are written, its text edited for one offer, and its PDF; the appointment letter for each role,
edited and sent only once the offer is accepted; the experience certificate only for someone who
left, saved on their record and emailed, with HR's signature and seal when asked and allowed;
who sets those, and what they may be; the letters' serial numbers, counted apart and again each
year; a new interview refused without an interviewer;
an employee's Microsoft 365 account read, created and refreshed through TBO Smart as the
person, no card without the feature, an older TBO Smart or the role, and a refusal's reason
(the hub account made from the record: `test_employee_onboarding.py`);
the Leave dashboard with and without allocations, the leave balance report's figures,
filters, choices and refusals, and leave only for the employees the ERP
lists; and each journey step: onboarding, employees without birth dates, attendance,
engagement without birth years or grievance subjects, expenses,
separation and attrition, goals, feedback and self-appraisals, payroll history and
additional salary, and dashes for a step whose doctypes the site lacks.
