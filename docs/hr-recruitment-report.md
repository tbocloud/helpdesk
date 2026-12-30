# Recruitment report

HR → Recruitment report (`/reports/hr-recruitment`, route `HrRecruitmentReport`): what HR did
in recruitment in one month (or a custom date range), against the period before: vacancies open, applicants received,
interviews scheduled and their results, offers made and accepted, and the people who joined.
It's broken down by vacancy, by the HR person who recorded each record and by applicant
source, with every record listed. It downloads as a PDF and an Excel workbook. Asked for on
2026-12-19. Its sibling is the HR monthly report ([hr-monthly-report.md](hr-monthly-report.md)),
which covers the agents' work; today's hiring at a glance is the HR dashboard's Recruitment
card ([hr-dashboard.md](hr-dashboard.md)).

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

The HR report's people (`hr_report.require_access`: admins, Agent Managers and HR), behind
`canSeeHrReport` in the router and `hrReportOnly` in the sidebar. The ERP site then decides
which records they may read, because every row is read as the signed-in person.

## Where the numbers come from

All of it comes from HRMS on the one ERP site (the CRM connection), through TBO Smart's
`hub_hr.get_hr_rows` (`hr_dashboard.HrSite`). No TBO Smart change was needed: `get_hr_rows`
already lists these doctypes, takes date filters and answers `owner` (a standard field).
`hr_recruitment.read_rows` reads the period and the period before in one call per doctype:

| What | Doctype | Dated by |
| --- | --- | --- |
| Vacancies | Job Opening | all of them; see below |
| Applicants | Job Applicant | `creation` |
| Interviews | Interview | `scheduled_on` |
| Offers | Job Offer | `offer_date` |
| Joined | Employee | `date_of_joining` |

It makes one more Job Applicant call for any applicant that an interview, offer or joiner names
but who applied earlier. That gives the applicant's name and vacancy, so this month's offer to
last month's applicant still counts for its vacancy. The ERP site drops a filter on a field it
lacks, and `get_hr_rows` returns at most 2000 rows per doctype, so `RecruitmentMonth` checks
every date again. Applicants' emails and phone numbers are never read.

**A vacancy is open in a month** when it was posted (`posted_on`, else `creation`) by the
month's end and it is still Open, or it closed (`closed_on`, else `closes_on`, else
`modified`) on or after the month's first day. "New" means posted in the month; "closed"
means closed in the month.

## The figures

`summary` for the month and `previous` for the month before, each with `FIGURES`:
vacancies open, new, closed; posts to fill (`planned_vacancies` of the open vacancies);
applicants; interviews scheduled and distinct applicants interviewed; interviews Cleared,
Rejected, and awaiting a result (Pending, Under Review, Scheduled or no status); offers made,
Accepted, declined (Rejected), Awaiting Response; offer acceptance (accepted ÷ offers, as a
percentage, or none without offers); joined.

- **By vacancy**: each vacancy open in the month, then any other one the month's records
  name, then "No vacancy" for records without one. Columns: applicants, interviews (the
  interview's `job_opening`, else its applicant's), offers, accepted, joined (through the
  applicant's vacancy).
- **By recruiter**: the `owner` of the month's applicants, interviews and offers, which is
  the HR person who recorded each one on the ERP site. Names come from the hub's User of the
  same email; otherwise the email is shown.
- **By source**: the applicants' `source`; "Not given" when blank.

## The page

A period picker (the last 12 months and **Custom dates**, kept in `?month=`), then eight
tiles with the previous period under each. Only offer acceptance is coloured better or worse, because more recruitment
isn't good or bad in itself. Then a stage bar list (applicants → interviewed → offered →
accepted → joined) beside applicants by source, the By vacancy and By recruiter tables, and
**This period's records** with tabs (Applicants, Interviews, Offers, Joined; kept in
`?records=`). A record's name opens it on its HR record page (`HrRecord`). States:
loading skeleton, ERP error with Retry, "HRMS isn't installed", and an empty message for each
table. Files: `HrRecruitmentReport.vue` and `hr/RecruitmentTable.vue`.

## Custom date range (2026-12-20)

The period picker ends with **Custom dates**, which shows *From* and *To* date fields, as on
the HR, Finance and Digital Marketing reports (query `?month=custom&from=YYYY-MM-DD&to=YYYY-MM-DD`).
`get_report`, `export_pdf` and `export_excel` take `from_date` and `to_date` in place of
`month`, through the shared helpers in `helpdesk/api/dm_report.py`:

- `report_period` refuses a half range, a reversed one, one that hasn't started yet, or one
  over 366 days. The page doesn't ask while the range is incomplete or reversed, and says so
  beside the fields.
- The range is set against the **same number of days just before** it (`previous_period`):
  1–15 Dec against 16–30 Nov. A month is still set against the month before.
- Every record is read by its own date, so nothing is scaled. The labels come from
  `period_label` ("December 2026" or "1 Dec – 15 Dec 2026"), and the wording says "in this
  period" and "the previous period" in place of "this month" and "last month".
- The downloads take the same period as the page, so they match the screen.

## Downloads

- **PDF** (`export_pdf`): the slide deck (`report_slides`): cover, At a glance, the stages
  and sources charts, then a table each for By vacancy, By recruiter, Applicants, Interviews,
  Offers and Joined. File `recruitment-report-YYYY-MM.pdf`, or
  `recruitment-report-<from>-to-<to>.pdf` for a range.
- **Excel** (`export_excel`): sheets Summary (each figure, this period and the one before), By vacancy,
  By recruiter, By source, Applicants, Interviews, Offers and Joined, built with
  `project_report.workbook`. File `recruitment-report-YYYY-MM.xlsx` (or the range's name).

Both open *Choose sections* (`docs/sales-reports.md`): Summary (the figures, stages and sources),
By vacancy, By recruiter, Applicants, Interviews, Offers and Joined (`hr_recruitment.SECTIONS`),
which are tabs on the page too. In Excel, By source comes with Summary. The records card shows
the lists on the page, with its own tabs when there is more than one.

A download that can't read the ERP site, or a site without HRMS, fails with the reason.

## Errors

`hr_dashboard.erp_error` words the ERP errors (`ERP_ERRORS`) for both this report and the
dashboard's parts: "The ERP site needs the latest TBO Smart for the HR pages", a refused
permission, or the connection error.

## Tests

`helpdesk/tests/test_hr_recruitment.py`, with `make_hrms_recruitment_rows` in
`test_utils.py` read through `FakeCRM.hr_rows`. The tests cover access, the month against
the month before (including a vacancy closed last month), by vacancy/recruiter/source, the
record lists, another month, a custom range (its own days against the days just before, an
incomplete or reversed range refused, and the downloads' names and labels), missing HRMS and
an ERP error, the workbook's sheets and the PDF deck.
