# CEO report

One month of the whole business on a page: Sales, Accounts, HR, Projects, Support and
Marketing, with the Scoreboard's top performers and a slide deck. Page: **Reports → CEO report** (`/reports/ceo`, route `CeoReport`), first in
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

Every figure is read for the picked month when the page opens; nothing is stored or made up. A
figure a source can't give is never 0: a card or chart with nothing to show is left out, on the
page and the slides, and its tab names it with the reason (`missing`, "Nothing to show this
month"; the owner, 2026-12-30).

**Every number card opens what it counts** (`CARD_LINKS` in `ceoReport.ts`; the owner,
2026-12-30): the Leads or Tickets list with the month's own filter where a list can show just
those records, else the section of the department's report the figure is read from.

**Someone who left is never named** (the owner, 2026-12-30): a disabled account or a deactivated
agent (`only_active` in `helpdesk/utils.py`) is dropped from the top performers, champions, top
sellers and people who need support, and the next person takes the place. Their work still
counts in the totals, and the Scoreboard page itself still lists them.

**Overview** tab:

- **How each department is doing**: a ring with the department's headline figure in its own
  colour, and On track, Watch or Act now, which is its most serious note. It opens the tab.
- **Money**: invoiced, collected, net cash flow and cash cover.
- **Top performers** (`get_scoreboard`): the Scoreboard's first three, the best of each
  department from the same ranking, and this year's champion of each month. Only people who did
  enough work to be ranked, and only the best: no low place is sent. A champion is fixed when
  the month closes, so work edited later can move the podium and not the champion; the page
  says so. The Scoreboard doesn't count tickets, hiring or collections, so HR, Accounts and
  Support have no top performers (the owner, 2026-12-30).
- **Across the business**: money, new lead to won, money owed by age, customer health, projects
  by status and leads by source.
- **Against the month before**: every card with a figure for both months. Percentages change by
  points.

**A tab for each department**: its ring and status with a link to the full report for the same
month, its number cards, its charts, and *What stands out* (the notes behind its status). Sales
has a podium of the top sellers by deals won. *Choose pages* shows just the picked ones.
There is no "Needs your attention" on the page (the owner), nor on the slides.

| Part (key) | Ring | Cards | Charts | From |
| --- | --- | --- | --- | --- |
| Sales | deals won of those decided | new leads, active pipeline, meetings, proposals (value), deals won, follow-ups overdue | new lead to won, pipeline by stage, why deals were lost | `sales_report.get_head_report` and the overview it starts from |
| Accounts (`finance`) | invoicing collected | invoiced, collected, outstanding, payroll and expenses, net cash flow, cash and bank, **cash cover**, **invoiced per person** | money, owed by age, top clients, costs | `finance_report.get_report` |
| HR (`people`) | performance score | people, performance score, available hours used, tasks on time, leave, people who need support | tasks, people and hours by department, leave by type, hiring | `hr_report.get_report`, `hr_recruitment.get_report` |
| Projects | average progress | open, delayed, average progress, need attention, overdue payments, under AMC | by status, most delayed | `project_report.get_report` |
| Support | resolved within SLA | new, resolved, open now, resolved within SLA | tickets, by week, by type, customer health | tickets, through `HelpdeskDashboard`; `customer_health` |
| Marketing | published client posts on time | new leads, best source, client posts published and on time | leads and wins by source, client posts | the leads overview's `by_source`; `dm_report.get_report` |

Marketing joins two reports with readers of their own: whoever may see only one gets that half,
with the reason in place of the other. Ad spend is the clients', so there is no cost of a lead.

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

## The slides

*Download slides* is the page as a PDF (the owner, 2026-12-31: the two must look the same and
say the same). `helpdesk/ceo_report_deck.py` places the page's own blocks, in its light-theme
colours and its order, and `templates/slides/ceo_report.html` draws them: the letterhead cover,
the Overview's blocks, then each department's tab. The Overview's slides are pages of
their own in *Choose pages* (`docs/sales-reports.md`): kept or removed whichever departments are
picked, and ticked at first only when the page shows every department.

- A change to a block, colour, icon or the Overview's picks on the page is made there too.
- Every block has a known height, worked out from its words: blocks fill a slide from the top
  and one that doesn't fit starts the next, so nothing runs into the foot or off the slide.
- The icons are Lucide's, in `templates/slides/icons.html`. The page's Geist font is not on the
  server, so the slides use its own sans font.

## How it is built

- `get_part(part, month)` returns one department; the page asks for the six side by side, so a
  slow or refused one never holds up the rest. A refusal, or an ERP site with an older TBO
  Smart, answers `available: false` with the reason, never 0.
- The server words the cards and notes, because the slides show the same ones
  (`export_pdf`; see *The slides*). `pages` keeps to the slides picked in *Choose pages*
  (`docs/sales-reports.md`). The cover then names the departments it holds, and shows only
  their figures.
- Each answer says its `month`, and the page shows only the picked month's: changing it drops
  the requests still on their way, so a slow old month can't land on the new one.
- `charts` are worded by the server too, for the page and the slides.
- Not built, with no data to go by: goals for the year (only monthly sales targets are kept) and
  projects' past months (only today's status is kept).
- Months only: the Sales Head report has no custom dates.
- Files: `helpdesk/api/ceo_report.py`, `desk/src/pages/reports/CeoReport.vue`,
  `desk/src/pages/reports/ceo/`, `helpdesk/tests/test_ceo_report.py`. Reused:
  `SalesObservations` (notes), `ReportBars`, `ReportTable`, `DonutChart`, `TargetRing`, and
  `PersonPodium`, shared with the sales targets' Scoreboard.
