# CEO report

One month of the whole business on a page: Finance, Sales, People (HR), Projects and Support,
with a slide deck. Page: **Reports → CEO report** (`/reports/ceo`, route `CeoReport`), first in
the Reports menu.

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

System Managers and Agent Managers (`helpdesk.api.ceo_report.can_see_report`, sent to the desk
as `can_see_ceo_report`): the people who already see the Finance, HR and Project reports. Each
part is read through its own report's endpoint, so that report's rule still holds, and the ERP
site still decides who sees amounts. Someone without Leads sees the reason in the Sales part.

A company role limits it like any menu item (docs/companies.md, feature `ceo-report`): an admin
whose company role was made before this page needs **CEO report** ticked in Roles &
permissions.

## What it shows

- **How each department is doing**: On track, Watch or Act now, which is the department's most
  serious note. A card opens the department's section.
- **Needs your attention** and **Going well**: every department's notes, act now first.
- **The number cards**, against the month before where there is one, with a link to the full
  report for the same month.

| Part     | Cards                                                                                                                         | From                                 |
| -------- | ----------------------------------------------------------------------------------------------------------------------------- | ------------------------------------ |
| Finance  | invoiced, collected, outstanding, payroll and expenses, net cash flow, cash and bank, **cash cover**, **invoiced per person** | `finance_report.get_report`          |
| Sales    | new leads, active pipeline, meetings, proposals (value), deals won (**share of deals decided**), follow-ups overdue           | `sales_report.get_head_report`       |
| People   | people, performance score, available hours used, tasks on time, leave, people who need support                                | `hr_report.get_report`               |
| Projects | open, delayed, average progress, need attention, overdue payments, under AMC                                                  | `project_report.get_report`          |
| Support  | new, resolved, open now, resolved within SLA                                                                                  | tickets, through `HelpdeskDashboard` |

The figures only this report has:

- **Cash cover**: the month-end cash and bank balance over **last** month's payroll and
  expenses. Last month's, because this month's are part-way. Under 3 months is Watch, under 1
  Act now (`COVER_WATCH`, `COVER_LOW`).
- **Invoiced per person**: the invoicing over the people on the month's payroll; "—" until the
  salary slips are made.
- **One client's share**: a note when one client owes 40% or more of everything outstanding.
- **Share of deals decided**: won, over won and lost in the month.

Follow-ups overdue, open tickets and a project's status are as of now, whichever month is
picked; their hints say so. The current month is part-way, so it is compared with a whole
month, as in the other reports.

## How it is built

- `get_part(part, month)` returns one department; the page asks for the five side by side, so a
  slow or refused one never holds up the rest. A refusal, or an ERP site with an older TBO
  Smart, answers `available: false` with the reason, never 0.
- The server words the cards and notes, because the slides show the same ones
  (`export_pdf`, `ceo_deck`: cover, departments, needs attention, going well, one slide a
  department with a bar chart under its cards). `sections` keeps to the departments picked in
  *Choose sections* (`docs/sales-reports.md`); only those are read, and the cover and notes are
  about them.
- Months only: the Sales Head report has no custom dates.
- Files: `helpdesk/api/ceo_report.py`, `desk/src/pages/reports/CeoReport.vue`,
  `desk/src/pages/reports/ceo/`, `helpdesk/tests/test_ceo_report.py`. The notes are drawn by
  the sales reports' `SalesObservations`.
