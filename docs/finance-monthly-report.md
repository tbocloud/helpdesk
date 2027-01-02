# Finance monthly report

The Finance department's report for one month (or a custom date range), against the
period before, with a PDF.
Page: **Reports → Finance report** (`/reports/finance`, route `FinanceReport`), next to the
Digital Marketing and HR reports in the sidebar.

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

- The hub opens the page for Tasky admins (System Manager, Administrator) and the
  `FINANCE_ROLES`: Agent Manager, Accounts Manager, Accounts User
  (`helpdesk.api.finance_report.can_see_report`, sent to the desk as
  `can_see_finance_report`).
- The figures come from the ERP site, read **as the signed-in person**: that site decides
  whether they may see its accounts (finance users and System Managers) and whether they
  see salaries by person (HR Manager, System Manager). A refusal shows the ERP site's
  message on the page.

## Where the numbers come from

`helpdesk.api.finance_report.get_report(month, from_date, to_date)` calls TBO Smart's
`tbo_smart.api.hub_reports.get_finance_report(from_date, to_date, acting_user)` (TBO Smart
`docs/hub-leads-api.md`) twice: for the period and for the period before. Through
`call_if_deployed`: an ERP site whose TBO Smart is older answers
`{available: false, message}` quietly (no toast), and the page says the ERP site needs the
latest TBO Smart.

The ERP site answers `{currency, company, access: {salaries}, summary, receivables,
forecast, quotations, invoices, payroll: {by_department, rows | null}, expenses:
{by_category, claims, purchase_invoices}, payables, cash_flow}`. The hub adds:

- `previous`: the month before's `summary`, for the change on every summary card.
- `quotation_counts` / `invoice_counts`: `{count, amount}` per status group, and each row's
  `group`, so the page lists the rows behind a count:
  - quotations: accepted (Ordered, Partially Ordered), pending (Draft, Open, Replied), lost
    (Lost, Expired, Cancelled);
  - invoices: paid, partly paid, unpaid or overdue, credit notes and cancelled (Return,
    Credit Note Issued, Cancelled).
- `review`: section 9, four cards of figures this month and last month (below).
- `division` / `all_divisions`: the company the page is shown in (`scope()`), named beside
  the ERP company. Every company is on the one ERP site (docs/companies.md), and the
  hub names the active one (`erp_company`, `with_company`): TBO Smart's `get_finance_report`
  answers for it (hub-leads API v1.62). An older TBO Smart answers for the person's default
  company there, the group company with no records, so every figure was 0. On "All companies"
  the hub doesn't ask the ERP site (it would answer for that same group company):
  `available` is false and `message` says to pick a company, since each keeps its own
  accounts in its own currency. The page shows a button per company the person may switch
  to, which switches the whole hub as the sidebar does. The PDF is refused with the same
  message, and the CEO report's Finance part shows it.
- `unavailable`: what the ERP site doesn't give, with the reason; the page and the PDF say
  "Not available" with it, never 0.

**Clients and suppliers by name.** The ERP site's rows carry `customer` (the Customer ID,
e.g. C25024) and `customer_name`, and payables `supplier` and `supplier_name` (TBO Smart
v1.39.1). The page, the PDF and the review notes show the name with the ID under it (a
column's `nameKey` and `partyText` in `financeReport.ts`; `client_name` in
`finance_report.py`); an older ERP site without names shows the IDs. Rows are still matched
by ID (a client's invoices in its panel).

**Every figure is the month's own** (TBO Smart's API doc, §2.37). What happened in the
month (quotations, invoices, payments, expenses, payroll, cash in and out) is what is dated
in it. Balances are as they stood **at the month's end**: Outstanding, the ageing,
Expected collections and Payables come from the ERP site's Payment Ledger up to the last day,
so a payment made later doesn't change a past month, and last month's figure under each card
is last month's own. An ERP site on an older TBO Smart still sends today's unpaid balances
of invoices raised by then. Expected collections are the invoices falling due in the month
and still unpaid at its end (invoices overdue from before are under Outstanding); a list's
status (an invoice's Paid or Overdue) is its status now.

A quotation to a lead shows the lead's organisation or name (ERPNext's own `customer_name`
on the quotation), with the lead ID under it.

Receivable ageing uses the ERP site's buckets (`not_due`, `0_30`, `31_60`, `61_90`,
`90_plus`, from `tbo_smart.api.finance.receivables.BUCKETS`).

## Custom date range (2026-12-20)

The month picker ends with **Custom dates**, which shows *From* and *To* date fields, as on
the HR and Project reports (query `?month=custom&from=YYYY-MM-DD&to=YYYY-MM-DD`).
`get_report` / `export_pdf` take `from_date` and `to_date` in place of `month`. The period
helpers are shared with the HR report in `helpdesk/api/dm_report.py`:

- `report_period` refuses a half range, a reversed one, one that hasn't started yet, or one
  over 366 days (the ERP site takes at most a year too). The page doesn't ask while the
  range is incomplete or reversed, and says so beside the fields.
- The ERP site is asked for the range and for the **same number of days just before**
  (`previous_period`): 1–15 Nov against 17–31 Oct. A month is still set against the month
  before. The ERP side needs no change: it already counts any `from_date`–`to_date`.
- Budgets: the ERP site sends each category's budget as a twelfth of the year's. For a
  range the hub scales it to the range's days (`scale_budgets`, days ÷ 30.44), so *Against
  budget* compares like with like.
- `label` / `previous_label` name the periods ("November 2026", "1 Nov – 15 Nov 2026") on the
  page, panels, review and PDF. In a range the cards say "… in the previous period" and the
  panels name the earlier dates. Fixed wording says "in this period" for both.
- The PDF is named `finance-report-<from>-to-<to>.pdf`.

## Sections

1. **Financial summary**: quotation value, invoices raised, amount invoiced,
   advances, amount collected (with its share of the month's invoicing), outstanding,
   expected collections, expenses, payroll, payables, net cash flow, cash and bank
   (closing, with opening). Every card has an ⓘ hint (`StatTile`'s `hint`) saying where
   its figure comes from, and every card but Advances opens the rows behind it in a
   slide-over (`SlideOver`), whose sentence is that hint and whose "Last month" line is in
   the card's units (money for amounts).
2. **Receivables and collections by client**: invoiced, collected, outstanding, overdue,
   each ageing bucket and the oldest due date; a client opens its statement (its figures
   and the month's invoices to it). Follow-up dates and remarks: not available.
3. **Expected collections in this period**: the invoices due in the period and their
   amounts.
4. **Quotations and invoices**: the counts and values by status group; each opens its
   rows. Proforma / advance invoices: not available.
5. **Payroll**: by department (employees, gross, net); by person only with the ERP site's
   salary right, else marked restricted. By client/project and statutory deductions: not
   available (the HR report costs projects from timesheets).
6. **Expenses**: how many expense claims and purchase bills (counts: their amounts are in
   the categories), budget against spent, by category. Single expense
   rows: not available.
7. **Payables and upcoming payments**: unpaid supplier bills.
8. **Cash flow and financial position**: opening, in, out, net, closing, by cash/bank
   account. What each payment was for and other income: not available.
9. **Finance review**: a report, not prose — four cards, each a table of this period
   against the one before (`finance_report.review()`):
   - *Revenue and collections*: invoiced, invoices raised, collected, the collection rate,
     advances.
   - *Receivables*: owed by clients, clients owing, clients more than 60 days overdue, the
     share owed for more than 90 days, expected to come in.
   - *Payroll, expenses and payables*: payroll, expenses, against budget (the categories
     with a budget), owed to suppliers, supplier bills waiting.
   - *Cash position*: opening, cash in, cash out, net cash flow, closing.

   A figure is red only for a risk: less than 60% of the month's invoicing collected, any
   client more than 60 days overdue, 20% or more of what clients owe 90+ days overdue,
   over budget, negative net cash flow (under budget is green). The risks and next month's
   priorities are each card's one-line note, only when there is one: the low collection
   rate, the five most overdue clients to follow up, the suppliers to pay, more cash out
   than in. Every row but advances carries a `drill` (`ReviewDrill` in
   `financeReport.ts`); on the page it is a button that opens the side panel with the
   figure, what it counts, last month's, and the invoices, clients (sorted by the figure),
   forecast, salary slips (by department without salary access), expense categories,
   supplier bills or cash accounts behind it. The download shows the same cards, four to a
   slide.
   The card grid is `desk/src/pages/reports/ReviewCards.vue`, shared with the HR review.

## PDF

`export_pdf(month, from_date, to_date, pages, outline)` sends a **slide deck** (16:9, on the shared slide templates; see *The download* in `docs/sales-reports.md`): `finance_deck` in
`helpdesk/api/finance_report.py`. Slides: the cover; the twelve summary cards; receivables
(a ring of what is owed by age, money-worded, beside the largest balances); receivables by
client; expected collections; quotations and invoices (a ring each, by status); the month's
invoices; payroll by department and expenses by category (red where a category went over
its budget); payroll by employee only for a viewer the ERP site shows salaries to (otherwise
the slide says who may see them); payables; cash flow (in and out, closing balance by
account); the review cards. Amounts on cards and bars are in whole units.

`pages` keeps to the slides picked in *Choose pages* (`docs/sales-reports.md`). They are grouped
as the page's tabs: Receivables has expected collections, Quotes & invoices the month's invoices, and
Payroll & expenses the payables.

## Files

- `helpdesk/api/finance_report.py`: access, the ERP call, status groups, the review, the deck.
- `helpdesk/tests/test_finance_report.py` (FakeCRM); `make_finance_report` in
  `helpdesk/test_utils.py` is one month's ERP answer. Tests cover a custom range (the
  dates asked, the period before, scaled budgets, refusing a half, reversed or over-long
  range, its PDF).
- `desk/src/pages/reports/FinanceReport.vue`; `desk/src/pages/reports/finance/`:
  `financeReport.ts` (types, columns, formatting), `FinanceTable.vue` (rows as a table, or
  cards on phones), `FinanceTile.vue` (a `StatTile` that opens its rows), one component per
  section.
- Shared: `desk/src/components/SlideOver.vue`.


## The drill-down panel

Every number that opens `SlideOver` shows the same plain panel (shared by the three monthly
reports: `desk/src/components/drill.ts`, `DrillSummary.vue`, `DrillList.vue`): the title and
month; the number with a few words beside it; one sentence on what it counts; "Last month: X
(up/down Y)"; for a person or a project a short list of their figures; then the rows behind
the number under a plain heading ("The overdue tasks", "Hours per person"). The footer has
Copy (the panel as text) and Close. No badges, bars or "metric / calculation rule" tables:
people found those hard to read.
