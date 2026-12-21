# Support contracts: AMC and support-hours tracking

Customers buy support from TBO as a number of hours per period: an AMC, a block of hours or a
retainer. For each customer TBO needs to see the hours included, used and left in the current
period, and to hear before they run out, because that drives billing. This page is the source
of truth for how it works; keep it current with the code.

## The contract (`HD Support Contract`)

`helpdesk/helpdesk/doctype/hd_support_contract/`. Named `SC-00001`…, titled by its name.

| Field | Notes |
| --- | --- |
| `contract_name` | What TBO and the customer call it, e.g. "ERPNext AMC 2026-27". |
| `customer` | HD Customer. |
| `project` | Optional Project, which must be the customer's. An AMC contract with a project sets its AMC status and reminds its project head before it ends (*AMC on projects* below). |
| `contract_type` | AMC, Support block, Retainer. Only a label; it doesn't change the maths. |
| `status` | Active, Expired, Cancelled. The daily job sets Active contracts past their end date to Expired. |
| `account_manager` | Optional User, alerted with the others. HD Customer has no owner field, so it lives here. |
| `start_date`, `end_date` | Both required. |
| `billing_period` | Monthly, Quarterly, Yearly, One-off block. |
| `hours_per_period` | More than 0. For a block, the hours in the block. |
| `rollover_unused` | Unused hours are added to the next period. Cleared for a block. |
| `alert_threshold` | % used that triggers the first alert, 1 to 100 (default 80). |
| `rate_per_extra_hour`, `currency` | Optional. The rate an invoice draft bills this contract's hours at; without it, the default rate in Settings → CRM → Invoicing ([timesheet-invoicing.md](timesheet-invoicing.md)). |
| `contract_value`, `tax_rate` | Optional. The charges before tax and the tax % (default 18, 0 to 100), shown as the commercial terms of the AMC agreement. Without a value the agreement says "as per the quotation". |
| `notes` | Free text. |
| `alerted_period_start`, `alerted_stage` | Hidden: the period and stage (Threshold / Overage) the last alert was sent for. |
| `expiry_reminders_sent` | Hidden: the days before the end date whose AMC reminder went out, e.g. `7,1`. Cleared when the end date changes, so a renewal or a moved date is reminded again. |

**One contract at a time, per day.** A customer may have several contracts, but Active ones may
not overlap in dates (`validate_no_overlap`). This was chosen over "one Active contract per
customer" so a renewal can be entered before the current contract ends. On any day at most one
contract counts the customer's hours, so hours are never counted twice.

Changing the dates, billing period, hours, roll-over or alert level clears the alert state, so
the alerts are re-judged against the new terms.

**Permissions.** System Manager, Agent Manager and Project Manager roles create, edit and
delete contracts (DocType role permissions; the UI writes through `frappe.client.insert` and
`set_value`, which check them). Agents have no DocType access; they read through the API below.

## Periods

`contract_periods(start, end, billing_period)` in `helpdesk/support_contracts.py`.

- Monthly, quarterly and yearly periods start on the contract's start date and repeat every 1,
  3 or 12 months. Each is computed from the start date (`add_months(start, n)`), so a contract
  from the 31st starts each period on the 31st or the month's last day without drifting.
- The last period ends with the contract (it may be short).
- A one-off block is one period from start to end.
- Only periods that have started are listed; a contract that hasn't started has none.

**Roll-over.** With `rollover_unused`, a period's hours are `hours_per_period` plus what was
left of the previous period's hours (which may itself include roll-over), never less than
zero: an overage isn't taken from the next period. Without it every period has
`hours_per_period`.

Each period (`period_usage`): `start`, `end`, `included`, `carried_in`, `allowance`
(included + carried in), `used`, `remaining` (negative when over), `percent`, `stage` and
`is_current`. Stage: `over` at 100% or more, `warning` at the alert level or more, else `ok`.

## What counts as used

`billable_logs()` / `daily_billable_hours()` in `helpdesk/support_contracts.py`. A time log
(`Timesheet Detail`) counts when:

- its timesheet isn't cancelled (Draft counts, like the customer report: a timesheet stays
  Draft when its submit fails, and the time was still worked);
- it is **billable** (`custom_billable`);
- it was logged in the period (by `from_time`, the day the work was done);
- it belongs to the customer: the customer of the time log's project, else of its task's
  project, else of the HD Ticket its task was raised from (`Task.hd_ticket`, set when a task is
  created from a ticket in `helpdesk/api/work.py`). Time isn't logged against tickets directly.

All contracts' hours come from one grouped query per call (customer and day), and are split into
periods in Python, so the Support hours page and the daily job don't query per contract.

### Billable flag

`Timesheet Detail.custom_billable`, a Check custom field defined in `get_custom_fields()`
(`helpdesk/setup/install.py`) with default 1, applied on install and every migrate. Adding the
column fills existing time logs with 1, so all time logged before this counts as billable.

- **Log time** (`create_timesheet(…, billable)`) has a Billable checkbox, on by default.
- Completing a task (`complete_task`) logs billable time.
- The timesheets export (Excel and PDF) shows Billable per log and billable / non-billable totals.

## Alerts (daily job)

`send_support_hours_alerts()` in `helpdesk/support_contracts.py`, in the `daily` scheduler.

1. Active contracts whose end date has passed become Expired.
2. For each Active contract running today, the current period is judged (`alert_due`):
   - at or past the alert level, the **threshold** alert, once per period;
   - at 100% or more, the **overage** alert, once per period, also after a threshold alert. A
     period that goes straight past 100% gets only the overage alert.
3. Who: the contract's account manager, the managers, owners and leads of the customer's open
   projects and every enabled Agent Manager (`get_summary_recipients`, the same people as the
   weekly summary), through `notify_users` (notification panel plus email or Teams). The link
   opens the customer's Support hours tab.
4. The contract records the period and stage sent, so a later run doesn't repeat it. The
   messages name the period, not running totals, so `notify_users` dedupes them too.
5. **Email the customer** (HD Work Settings `support_hours_email_customer`, off by default;
   Settings → Tasks → Support hours): the same two alerts are emailed to the customer's
   contacts and its own email (`portal_emails`), with the hours used and left.

One contract failing is logged and doesn't stop the others.

## API (`helpdesk/api/support_contracts.py`)

All agent-only. Managers are Agent Managers, System Managers and project managers
(`is_project_manager`).

- `get_customer_support_hours(customer, contract=None)`: the customer's contracts (newest start
  first) and, for the chosen one (default: today's Active contract, else the next to start,
  else the latest), its periods (newest first), the shown period (today's, or the last one
  for an ended contract) and that period's billable hours by project, by ticket and, for
  managers only, by person. `can_manage` says whether the viewer may edit. Allowed for managers
  and for agents who can read at least one of the customer's projects; others get a
  PermissionError. Hours per person are left out for non-managers because timesheets are
  private to their owner and the people who run the project. Non-managers also see names only
  for the projects and tickets they may read (`frappe.get_list`); the hours of the others are
  added up in one unnamed row (`other: 1`), so the totals still match. Each breakdown row is
  `{name, label, hours}`; `name` is empty for time outside any project.
- `get_support_hours(contract_type=None, stage=None)`: managers only. Every Active contract
  running today with its current period, most used first; `counts` of `warning` and `over`
  and `total` follow the type filter.
- `download_support_hours(contract_type=None, stage=None)`: the same rows as CSV (customer,
  contract, type, billing period, current period, hours included, rolled over, used, left,
  extra hours, % used, rate per extra hour, currency). Text cells pass through `csv_safe`
  (`helpdesk/utils.py`), so a name starting with =, +, -, @, a tab or a carriage return gets a
  leading quote and a spreadsheet won't run it as a formula; the customer report and
  timesheets CSVs use it too.

## UI

Shared pieces: `desk/src/composables/supportHours.ts` (types, `usageText` "32 of 40 h used ·
8 h left" / "· 4 h over", `periodText`, stage tone, icon and label) and
`desk/src/components/customer/SupportHoursMeter.vue` (a row's meter, `role="meter"` with the
usage as its text). Colour follows the stage: neutral under the alert level, warning at it,
danger at 100%, and always with the numbers and an icon.

### Customer page: Support hours tab (`#support-hours`)

`desk/src/components/customer/CustomerSupportHoursTab.vue`.

- **Current period**: a `StatTile` with the % used, the meter and the usage text, then the
  period's hours (with what rolled over) and when the period ends. A contract that hasn't
  started says when it starts.
- **Where the hours went**: by project (links to the project), by ticket (links to the
  ticket) and by person (managers only), each with a neutral share bar.
- **Contract**: type, billing period, dates, hours, roll-over, alert level, account manager,
  extra-hour rate and notes, with its status badge.
- **Periods**: every period so far, newest first (a table from `md`, two-line rows below).
- **Contract picker** when the customer has more than one; the chosen one is `?contract=` in
  the URL.
- **Manage** (managers): Edit contract and New contract open
  `SupportContractDialog.vue` (labelled fields, Combobox for the account manager and currency so
  Escape and outside clicks still close the dialog, inline errors from the server such as an
  overlapping contract, "Create contract" / "Save changes").
- **States**: loading skeleton, error with Retry, no access ("You can't see these support
  hours"), no contract (New contract for managers).
- **Invoicing** (Agent Managers and System Managers): **Create invoice draft** and the
  customer's **Invoices**, also for customers without a contract. Only the hours beyond the
  contract's included hours are billed by default. See
  [timesheet-invoicing.md](timesheet-invoicing.md).

### Support hours page (`/support-hours`)

`desk/src/pages/work/SupportHours.vue`, in the Workspace sidebar after Customer report, for the
same people (`canSeeCustomerReport`: Agent Managers and project managers; the server checks).

- Tiles: Running today, Running low, Used up. The last two are toggles that filter the list
  (`stage` in the URL).
- Type filter (`type` in the URL).
- List, most used first: customer (opens its Support hours tab), contract and type, current
  period, meter, % used (with an icon when low or used up), used / hours, left or over.
  A table from `md`, two-line rows below.
- **Download CSV** is the primary action and follows the filters.
- States: loading skeleton, error with Retry, nothing matching the filters (Show all
  contracts), no contracts running (Open customers).
- **Invoicing** (Agent Managers and System Managers): an **Invoice** button per contract
  opens the invoice draft dialog for its customer, and an **Invoices** section lists every
  draft created from the hub. See [timesheet-invoicing.md](timesheet-invoicing.md).

Billed time logs carry `custom_billed_invoice`; they still count as used hours here (the
work was done), so invoicing doesn't change any usage figure on this page.

## AMC on projects

`helpdesk/amc.py`, the contract's controller and the project page. Requirement (2026-12-19):
an AMC status on the project, an AMC contract made from the project, its agreement generated,
and reminders a week and a day before it expires, to the project head, all configurable.
The agreement follows TBO's *Annual Maintenance Contract* (ERPNext Software Support and
Maintenance Agreement).

**The contract is an `HD Support Contract`** of type AMC with `project` set, not a new
doctype: it already has dates, status, the daily expiry and hours tracking.

### AMC status (`Project.amc_status`)

Empty (not under AMC), **Under AMC** or **AMC Expired**. Set by hand in **Edit project**
(`update_project(amc_status=…)`; leaving it out keeps it), and kept in step with the project's
AMC contracts (`refresh_project_amc_status`):

- Under AMC while one of them is Active and hasn't ended (or is still to start);
- AMC Expired once they have all ended or expired;
- a project whose AMC contracts are all cancelled (or that has none) keeps the status set by
  hand.

It is brought in step when a contract is saved or deleted (both projects when a contract moves
from one to another) and when the daily job expires contracts (`expire_ended_contracts`), so a
project reads AMC Expired the day after its contract ends, unless a renewal is running.

The Project Head report has an AMC overview: the projects under AMC, with a contract running
and expired, the AMC contracts' value and each project's latest contract, on the page, in the
PDF and in Excel (docs/project-head-report.md, *4. AMC overview*).

### Project page: AMC card

`desk/src/pages/tasky/components/ProjectAmcCard.vue` on the project dashboard, from
`get_project_amc(project)` (anyone who can read the project): the AMC status, the project's
contracts (newest first) with their dates and "Ends in N days" (warning colour and icon in the
last 7 days). Shown only when the project has an AMC status or an AMC contract.

Managers (Agent Managers, System Managers, project managers, `can_manage_contracts`):

- **Create AMC contract** (once the project has an AMC status and a customer; **Renew AMC** when
  it already has one) opens `SupportContractDialog.vue` with the project: type AMC, named
  "<project> AMC <year>", saved with `project`. Without a customer the card asks for one in
  Edit project first.
- **Edit** opens the same dialog on the contract.
- **Generate agreement** (`generate_amc_agreement(contract)`, POST): makes the agreement now and
  opens it; it is saved as a private File on the project, so it is also in the project's Files
  tab (on the contract when it has no project).

### AMC agreement

`HDSupportContract.make_agreement()`: the contract's **agreement text** with its placeholders
filled, inside `helpdesk/templates/amc/amc_agreement.html` (on the sign-off's
`letter_base.html`: the site's default Letter Head, else the brand logo or name). The Letter
Head's **footer** (address, phone, web, email) is printed at the bottom of **every page**: the
layout puts it in `#footer-html`, which Frappe's `get_pdf` hands to wkhtmltopdf as the page
footer, with a 42mm bottom margin to fit it; headings never end a page apart from their text,
and a table (the SLA, the charges, the signatures) is never split across pages.
Without a footer on the Letter Head there is none. As a PDF, or a
print-ready HTML page where wkhtmltopdf isn't installed (`helpdesk.utils.document_file`, shared
with the sign-off). The standard *AMC Agreement* print format includes the same layout, so
Frappe's print view shows the same agreement.

**Agreement texts (`HD AMC Agreement Template`)**, edited in the hub in **Settings → AMC
agreements** (requirement 2026-12-20: "an editor for the agreement text in the hub"):

| Field | Notes |
| --- | --- |
| `template_name` | The name, e.g. "Standard AMC" or "Website AMC". |
| `is_default` | The text of contracts that name none. Exactly one: the first text becomes the default, making another the default clears the rest, and the default can't be deleted. |
| `body` | The whole agreement (Text Editor: headings, lists and tables, such as the SLA and the signature blocks). Frappe sanitizes it on save, so a script never reaches the PDF. |

- **Placeholders** (`amc.AGREEMENT_PLACEHOLDERS`): `company_name`, `customer_name`,
  `project_name`, `contract_name`, `start_date`, `end_date`, `months`, `contract_value`,
  `tax_rate`, `tax`, `total`, `date`. They are filled with a regular expression and escaped,
  never run as Jinja (`agreement_values()`, `amc.fill_placeholders`). A text with any other
  placeholder is refused on save, so a typo can't reach a customer. Without a contract value,
  `contract_value` reads "As per the agreed quotation" and `tax` and `total` "-".
- **The standard text** (`helpdesk/templates/amc/default_agreement_text.html`): TBO's AMC
  document, 15 sections (parties, purpose, period, scope, SLA, exclusions, commercial terms,
  client responsibilities, third parties, termination, renewal, confidentiality, force majeure,
  law, signatures). `ensure_amc_defaults()` adds it as **Standard AMC**, the default, when a site
  has no agreement text; a new text in Settings starts from the default's words.
- **Per contract:** `HD Support Contract.agreement_template` (*Agreement text* in the contract
  dialog, AMC contracts only). Empty follows the default, so changing the default reaches every
  contract that didn't pick one. Deleting a text moves its contracts back to the default
  (`release_contracts`, before Frappe's linked-document check).
- **Who:** System Managers and Agent Managers edit the texts; project managers read them (to
  pick one for a contract).
- A changed text is used the next time an agreement is generated; a PDF already made doesn't
  change.

### Expiry reminders (daily job)

`send_amc_expiry_reminders()` in the `daily` scheduler. For every Active AMC contract ending
within the largest reminder day:

1. The reminders due are the set days (default 7 and 1) the days left have reached and that
   haven't gone out (`due_reminders`). Several due at once (a contract entered late, a missed
   run) make one mail. They are recorded in `expiry_reminders_sent`.
2. **To** the project head (`project_lead` of the contract's project) and, when set, the
   contract's account manager; **CC** the copied addresses. Disabled people and addresses that
   aren't emails are left out. With nobody to send to, nothing is sent or recorded.
3. The email is the settings' subject and message with `{{ placeholder }}` filled from the
   contract with a regular expression and escaped, never run as Jinja (like the sign-off
   mails): `project_name`, `project_head_name`, `customer_name`, `contract_name`, `start_date`,
   `end_date`, `days_left` ("in 7 days", "tomorrow", "today"), `contract_link` (the project
   page) and `company_name`. An unknown placeholder stays as written. It goes with
   `frappe.sendmail`, referenced to the contract; the same subject goes to the notification
   panel and phones (`notify_users(…, chat_or_email=False)`).

One contract failing is logged and doesn't stop the others.

### Settings (Settings → Tasks → AMC, `HD Work Settings`)

| Field | Default | |
| --- | --- | --- |
| `amc_expiry_reminders` | on | Send the reminders at all. |
| `amc_reminder_days` | `7, 1` | Days before the end date, 1 to 365; checked on save. |
| `amc_reminder_account_manager` | on | Also to the contract's account manager. |
| `amc_reminder_cc` | empty | Addresses copied on every reminder; checked on save. |
| `amc_reminder_subject`, `amc_reminder_body` | the standard words (`amc.DEFAULT_SUBJECT`, `DEFAULT_BODY`) | Empty uses the standard words. |

`ensure_amc_defaults()` (after install and after every migrate) stores the defaults once, so the
settings page shows the words to edit, and adds the standard agreement text when there is none; a
value someone saved is never overwritten.
`amc_settings()` reads them with the defaults where empty.

## Tests

`helpdesk/tests/test_support_contracts.py` (helpers `make_support_contract` and
`make_timesheet(…, billable)` in `helpdesk/test_utils.py`; `hold_commits`): monthly, quarterly,
yearly and block periods; roll-over; stage; billable, cancelled, ticket-task and other-customer
time; threshold alert once; overage after threshold; nothing below the threshold; expiry;
overlapping contracts; agent and manager access; the managers' list order and stage filter.

`helpdesk/tests/test_amc.py`: the project's AMC status from its contracts (running, expired by
the daily job, a renewal running, cancelled ones ignored, a contract moved between projects);
a contract's project must be the customer's; the reminder days parsing; the 7-day and 1-day
reminders to the project head, once each, one mail when both are due, again after the end date
moves, nothing when switched off; placeholders filled and escaped; the agreement's values (with and without a contract value), its
months, the Letter Head footer on every page and its file on the project; who may generate it. Agreement texts: the standard text is the
first default, a contract uses the text it names with its values escaped, unknown placeholders
and scripts are refused, one default at a time, the default isn't deleted, and deleting a text
moves its contracts to the default (`make_amc_agreement_template` in `helpdesk/test_utils.py`).
