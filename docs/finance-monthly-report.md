# Finance monthly report

The Finance department's report for one month (or a custom date range), laid out as the
Finance Director's slides (the sample *TBO Finance Director Report*, January 2027): the
financial year till the report date, the month against the one before, quotations, revenue,
expense and profit by department and expense type, the month's invoices and expense
entries, what clients owe and what is owed to suppliers, cash, and a review. The page shows
the slides one under the other; the PDF is the same slides, one to a page.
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
  whether they may see its accounts (finance users and System Managers). A refusal shows the
  ERP site's message on the page.

## Where the numbers come from

`helpdesk.api.finance_director.get_report(month, from_date, to_date)` calls TBO Smart's
`tbo_smart.api.hub_reports.get_finance_director_report(from_date, to_date, series)` (TBO
Smart `docs/hub-leads-api.md` §2.37b) twice, as the person: for the period with the
financial year (`series=1`) and for the period before without it (`series=0`). Through
`call_if_deployed`: an ERP site whose TBO Smart is older answers `{available: false,
message}` quietly, and the page says the ERP site needs the latest TBO Smart. **Deploy TBO
Smart on the ERP site first.**

The ERP site sends rows, not totals: the ledger's income and expense by account and cost
center (by month from the financial year's start, and for the period), the accounts and
cost centers, the quotations with their lead's department, the period's invoices and
expense entries, what is owed per invoice and per bill, money collected and cash. The hub
adds them up (`Figures`) and words every slide once (`Words`, `slides()`): the page draws
those words as they are and the PDF places them (`helpdesk/finance_director_deck.py`), so
the two always agree.

Every figure follows the sample's developer notes:

- **Quotations**: submitted, by transaction date, before tax. Converted = status Ordered or
  Partially Ordered; the rest are Lost, Expired or Open.
- **Revenue**: GL entries on Income accounts, credit less debit, so sales tax (a
  liability) is never in it. The tax is named for the active company's country: GST in
  India (and without a company), VAT elsewhere (the Gulf companies), as on the proposals. **Expense**: GL entries on Expense accounts, debit less credit: supplier
  bills, payroll, claims and journals alike. **Net profit** is revenue less expense, as the
  Profit and Loss statement counts it.
- **Invoices** by posting date; a status from what is still owed on each now: Paid, Overdue
  (past its due date), Partly paid, Unpaid. *Collected* on the overview is the period's
  client payments (by payment date); on the invoices slide it is what has come in on that
  period's invoices.
- **Clients owe us** / **Pending bills**: what is owed as on the report date (the ERP site's
  Payment Ledger up to it), per invoice and bill. Days overdue = report date less due date
  (not due at 0 or less). The report date is the period's last day, or today while the
  period runs. Each invoice and bill sits in its own ageing band (Not due, 1–30, 31–60,
  61–90, over 90 days); grouped rows (a client, a supplier) count their days from the
  oldest due date.
- **Cash and bank**: the Bank and Cash accounts' opening, in, out and closing. Money moved
  between the company's own accounts is neither in nor out.
- **Till date** runs from the financial year's first day (the ERP site's Fiscal Year, else
  1 April) to the report date; **this month** from the first of the period to its end.

### Departments and expense types

Named in the hub (`finance_director.py`), so they can change without a TBO Smart release.
The colours stay the same on every slide: ERP teal, Digital Marketing orange, Common grey.

- A ledger line's department is its **cost center's**: ERP or Digital Marketing by the
  words in the cost center's name or its parents' names (`DEPARTMENT_WORDS`: erp, software,
  odoo, implementation, development / digital, marketing, dm, content, social, seo,
  creative); anything else is **Common / admin**. Name the ERP site's cost centers that way
  and make the cost center mandatory on sales invoices and every expense entry, or the
  figures fall under Common.
- A quotation's department is its **lead's**: the lead type (ERP / Software → ERP;
  Content / Digital Marketing → Digital Marketing; ERP + Digital Marketing → ERP, as it goes
  through the ERP documents), else the lead department's name; the lead is the quotation's
  own or the one its customer came from.
- An invoice's department is the first of its cost centers that names one (the invoice's
  own, then its items'), else that of the client's quotations (quoted to the customer or to
  the lead it came from). Its **revenue** goes to the same department: an income line's own
  cost center, then its invoice's, then the client's quotations. So the invoices table and
  revenue by department agree even when finance leaves the main cost center on an invoice.
  Income from a journal (no client) follows its cost center alone. An ERP site on an older
  TBO Smart sends no client with its income, so there revenue follows the cost center only.
- An expense account's **type** is found by the words in its name, then its parent's
  (`EXPENSE_TYPES`): Salaries, Cloud & hosting, Software subscriptions, Rent & office, Ads &
  promotion, Travel, Professional fees; anything else is **Petty & other**.

## The slides

| Section (tab) | Slides |
| --- | --- |
| Overview | 1 Total till date: seven cards (quotations, converted with its rate bar, revenue, expense, net profit in teal, clients owe us, pending bills), quotations and expense by department, revenue and expense by month, expense by type, top five clients to collect from and suppliers to pay. 2 This month: the same cards with last month under each, revenue and expense by department, expense by type, the month's invoices (first five) and its new supplier bills still to pay. |
| Quotations | 3 Quotations by department: quoted and converted by month for ERP and Digital Marketing, and a table of this month and till date. 4 Quotations this month: every quotation with its department and status. |
| Revenue & expense | 5 Revenue, expense and profit: by month, till date by department, a table by month in thousands, and each department's contribution after its own costs. 6 Expense by type: till date by type and department, this month against last, and the table. 7 Expense entries this month: every expense line with its type, department, details, source document and whether it is paid. |
| Invoices | 8 Invoices and collections this month: invoiced, collected, still unpaid and overdue, and every invoice. |
| Receivables & payables | 9 Overdue ageing for clients and suppliers. 10 Outstanding clients. 11 Outstanding suppliers. 12 Pending bills to pay, oldest due first. |
| Cash flow | 13 Cash flow: opening, in, out, closing, each account's balance, and whether the cash covers the overdue bills. |
| Review | 14 Monthly finance review: quotations, revenue and profit, clients and suppliers, and cash, this month against last month and till date, and who to collect from and pay first. |

**Salaries.** Without the ERP site's salary right (HR Manager, System Manager, Accounts
Manager), the expense entries add up salary lines per account and cost center there (TBO
Smart §2.37b), and the slide lists them as "Salaries, N entries added up": a salary booked per
person never shows whose it is or how much.

A chart or card with nothing in the period keeps its box and says so ("No quotation in this
period"). A custom range says "this period" instead of "this month".

## Custom date range

The month picker ends with **Custom dates** (query `?month=custom&from=YYYY-MM-DD&to=YYYY-MM-DD`).
`get_report` / `export_pdf` take `from_date` and `to_date` in place of `month`; the period
helpers are shared with the HR report in `helpdesk/api/dm_report.py` (`report_period`
refuses a half, reversed, unstarted or over-a-year range; `previous_period` sets a range
against as many days just before it).

## Companies

Every company is on the one ERP site (docs/companies.md): the hub names the active one
(`erp_company`) and the ERP site answers for it. On "All companies" the hub doesn't ask (each
company keeps its own accounts in its own currency): the page says to pick a company, with a
button for each the person may switch to, and the PDF is refused.

## PDF

`export_pdf(month, from_date, to_date, pages, outline)` sends the slides as a 16:9 PDF
(`helpdesk/finance_director_deck.py`, `helpdesk/templates/slides/finance_report.html`): the
sample's header (the report, company and month over each slide's title), its cards and
colours, and a footer with the page number. Cards, charts and tables are placed on the
1280 x 720 page (wkhtmltopdf has no flexbox or grid): number cards and tables at their own
height, charts sharing the rest. A table longer than the room carries on over as many
slides as it needs ("Pending bills to pay (1 of 3)") and breaks before the footer (when its
rows fill a slide exactly, the last row goes on with the total); the
pending bills keep a *This page* total on each. `pages` keeps to the slides picked in
*Choose pages* (`docs/sales-reports.md`).

## The CEO report

The CEO report's Finance part still reads `helpdesk.api.finance_report.get_report`
(TBO Smart's `get_finance_report`, §2.37): its summary, receivables, review and the
thresholds there. That module keeps the access rules (`can_see_report`) and the company
scope the new report uses.

## Files

- `helpdesk/api/finance_director.py`: the ERP call, the figures (`Figures`), departments and
  expense types, the slides' words (`Words`).
- `helpdesk/finance_director_deck.py`, `helpdesk/templates/slides/finance_report.html`: the PDF.
- `helpdesk/tests/test_finance_director.py` (FakeCRM); `make_finance_director_rows` in
  `helpdesk/test_utils.py` is the ERP site's answer for a month, `render_finance_deck`
  renders the PDF's HTML.
- `desk/src/pages/reports/FinanceReport.vue`; `desk/src/pages/reports/finance/`:
  `financeReport.ts` (the slides' types, the sections), `FinanceSlide.vue` (a slide's rows),
  `FinanceBlock.vue` (cards, bars, columns, ageing, review), `FinanceGrid.vue` and
  `FinanceCell.vue` (tables).
