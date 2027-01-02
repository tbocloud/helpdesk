# Leads

Status: Phase 1 implemented (list, new lead, lead page with stage, notes, edit and read-only
quotations), the **Overview** (2026-10-19), the **daily new-lead target**, **where each lead
stands on its row** and **Proposals & money** on the Overview (2026-10-24) and the **Daily report** (2026-10-26), and proposals with the segment rate card in
[proposals.md](proposals.md). This document is the source of truth for the feature and changes
with it.

## Why it works this way

The owner's decision (2026-10-16): Frappe CRM is being removed from the ERP site
(india.teambackoffice.com, the same site as tboindia.tbocloud.in). ERPNext's **Lead** becomes
the system of record there, and sales leads are created and worked **in the hub**.

The hub keeps **no copy** of a lead. The Leads page reads and writes live, through the CRM
connection in Settings → CRM (HD CRM Settings: site URL, API key and secret), against TBO
Smart's hub leads API on the ERP site. So there is nothing to sync, nothing to go stale, and
ERPNext's own rules (visibility, stages, validation) apply to every change.

Every company (docs/companies.md) is on that one ERP site: the page always talks to the CRM
connection, as the person, so the site's User Permissions on Company keep each company's leads
to its people. The read cache is kept per company.

The hub never gets ERPNext installed.

## Who sees it

And whoever's company role ticks it, for the company they are working in
([companies.md](companies.md#roles--permissions-owner-2026-12-22)); the ERP site still decides
its own figures by the person's roles there.

- **Off by default.** Settings → CRM → Leads → *Show the Leads page* (`enable_leads`), and the
  CRM connection must be enabled too.
- **For these teams** (`leads_teams`, HD Team names one per line, ticked in Settings): only
  active agents in an enabled ticked team see Leads. None ticked: every active agent.
  System Managers and Agent Managers (and Administrator) always do, and so does every active
  **Sales Employee**, whatever their team.
- **Never the Digital team:** anyone with a content or DM role (Content Team, Digital
  Marketing Head, DM Coordinator, DM Employee) doesn't see Leads, Agent Managers included,
  unless they're also a System Manager or a Sales Employee.
- **Salespeople see only the sales screens:** an agent with the Sales Employee role
  (Settings → Agents → Department wall → Sales team) gets Leads, the Scoreboard,
  notifications and Help, and no tasks, projects, tickets or content; Home opens Leads →
  Overview for them, and their documents chain stops at the client documents (the Project
  and UAT steps don't open). The full rules are in
  [departments.md](departments.md#sales-wall-sales-employee).
- Staff who may not see Leads still get the Lead Bank (`can_use_lead_bank`, [lead-bank.md](lead-bank.md)): Add a lead and My leads only.
- The check is `helpdesk.integrations.crm.leads.can_use_leads`; `helpdesk.api.auth.get_user`
  sends it as `can_use_leads`, which shows the sidebar item and lets the router open
  `/helpdesk/leads`. Every endpoint checks it again on the server.
- On the ERP site, the person also needs a User with **Sales User** or **Sales Manager**.
  The CRM user sync gives agents that role ([tbo-crm-integration.md](tbo-crm-integration.md)).

## The ERP site's API (TBO Smart)

Whitelisted methods at `tbo_smart.api.hub_leads.<name>`, called with the hub's API key.
Every call carries `acting_user` = the hub session user's email; the ERP site checks that
user exists there with a sales role, applies what they may see, and records writes as them.

| Method | HTTP | Arguments | Returns |
| --- | --- | --- | --- |
| `get_options` | GET | | `{stages: [{name, label, type, color}], sources, segments, owners: [{email, full_name}], territories, industries, org_sizes, states, kerala_districts, districts_by_state, can_call, departments: [{name, lead_type, is_active, is_head, is_member}], lead_types, salespeople: [{email, full_name}]}` (`departments` and `lead_types` from the departments release of TBO Smart; `salespeople` is added by the hub: the `owners` a salesperson picker offers, the active company's sales team only, docs/companies.md; `owners` stays whole, to name any lead's owner) |
| `list_leads` | GET | `search, stage, owner, segment, department, industry, state, district, org_size, product, last_call_result, last_reply_class, source, temperature, metric, period, from_date, to_date, view, start, page_length` | `{rows: [{name, lead_name, company_name, email_id, mobile_no, tbo_stage, segment, lead_owner, owner_name, score, next_follow_up, modified, latest_quotation, latest_proposal, tbo_department, tbo_lead_type, product, source, industry, state, district, org_size}], total}` |
| `get_category_counts` | GET | | `{industry, state, district, org_size, product}`, each `{value: leads}` (TBO Smart v1.14, `hub-leads-api.md` §2.14) |
| `add_industry` | POST | `name` | `{name, created}`; managers only |
| `bulk_set_lead_category` | POST | `leads, values` | `{updated, skipped}`; managers only (a department head may set `product`) |
| `bulk_update_leads` | POST | `leads, values` | `{updated, skipped}`; Bulk edit: owner, stage, source, segment, city, next follow-up and categories, sent to the ERP site 500 leads at a time (see [Bulk edit](#bulk-edit-2026-12-21)) |
| `get_overview` | GET | `period, from_date, to_date, owner` | the Overview's figures (TBO Smart's `hub-leads-api.md` §2.4) |
| `get_lead_intake` | GET | `from_date, to_date` (the hub sends yesterday and today) | new leads taken each day by owner, imports left out, and the scope's salespeople (§2.4.1) |
| `get_overview_page` | GET | `period, from_date, to_date, owner` | the Overview, its money, the intake and the analysis in one request (see *How the Overview loads*) |
| `get_proposal_money` | GET | `period, from_date, to_date, owner` | proposals sent, won, advances and every payment split still to collect (§2.8) |
| `get_daily_report` | GET | `date, owner` | each salesperson's day and week to date (§2.5.1) |
| `log_call` | POST | `lead, outcome, note, callback_at` | `{name, status, outcomes, stage}` (§2.7, §2.16) |
| `get_my_calls`, `get_next_batch`, `record_call_outcome`, `get_call_batches_report` | GET, POST, POST, GET | see [Today's calls](#todays-calls) | TBO Smart's `hub-leads-api.md` §2.13 |
| `get_call_plans`, `save_call_plan`, `get_department_leads`, `assign_leads`, `unassign_leads` | GET, POST, GET, POST, POST | `department, users, product, industry, district, sizes, clear` (save); `department, owner, product, industry, district, search, start, page_length`; `department, user, leads or count + product, industry, district`; `department, leads` | see [Assign leads](#assign-leads), TBO Smart's `hub-leads-api.md` §2.23 (v1.23) |
| `estimate_prospect_run`, `start_prospect_run`, `get_prospect_runs`, `get_prospect_run` | POST, POST, GET, GET | `values: {industry, state, districts, provider, max_results, department, require_phone}`; `name` | a run and its price, the started run, the runs, one run with its leads; see [Find prospects](#find-prospects), TBO Smart's `hub-leads-api.md` §2.15 |
| `get_lead_ai` | GET | `name` | what the AI proposes, the lead's health and likely duplicates (TBO Smart's `hub-leads-api.md` §2.6) |
| `refresh_lead_ai`, `apply_ai_stage`, `dismiss_ai_stage` | POST | `name` | as above, or the lead (apply) |
| `draft_lead_message` | POST | `name, channel (whatsapp / email), language` | `{channel, subject, text, to?, url?}`; nothing is sent |
| `log_message_sent` | POST | `name, channel, text` | the timeline entry |
| `get_sales_activity` | GET | `from_date, to_date`, **no** `acting_user` | each salesperson's activity, for the Scoreboard ([team-dashboard.md](team-dashboard.md#sales)) |
| `get_lead_departments` | GET | | `[{name, department_name, lead_type, is_active, assignment, stale_after_days, heads: [{user, full_name}], members: [{user, full_name}]}]` |
| `save_lead_department` | POST | `values: {department_name, lead_type, is_active, assignment, stale_after_days, heads: [user], members: [user]}, name` (edit) | the saved department; only System Manager / Sales Manager on the ERP site, others get PermissionError |
| `set_lead_department_active` | POST | `name, active` | the department |
| `get_lead` | GET | `name` | `{lead: {...}, timeline: [...], quotations: [...], proposals: [...], allowed_stages: [...]}` |
| `find_duplicate_leads` | GET | `email, phone, company, exclude` | `[{name, lead_name, company_name, email_id, mobile_no, lead_owner, owner_name, tbo_stage, matched_on: ["email" / "phone" / "company"]}]`, only leads the person may see |
| `get_merge_preview` | GET | `first, second` | `{leads: [Summary, Summary]}`: both leads' name, company, email, numbers, stage, owner, creation and what sits on each (`counts`, `new_numbers`) |
| `merge_leads` | POST | `keep, merge` | the kept lead as `get_lead`; the other lead is deleted. A Sales Manager, System Manager or the head of the leads' department |
| `get_stale_leads` | GET | `days` | `[{name, lead_name, company_name, lead_owner, tbo_department, tbo_stage, last_activity_on, idle_days}]` idle for `days` or more, scoped to the acting user's visibility |
| `create_lead` | POST | `data, allow_duplicate` (1 only after the person confirmed) | the lead (at least `name`); an email another lead has is refused with DuplicateEntryError "Possible duplicate of <lead> (<owner>)" unless `allow_duplicate`; a number another lead has always ("... it already has the number <number>, and a number belongs to one lead.", [One lead per number](#one-lead-per-number)) |
| `update_lead` | POST | `name, data` | the lead |
| `set_stage` | POST | `name, stage, note` | the lead (the hub's own `set_stage` also takes `next_follow_up`: [Notes on a stage move](#notes-on-a-stage-move-2026-12-29)) |
| `add_note` | POST | `name, note` | the note |

- `metric` (`new`, `intake`, `contacted`, `meetings`, `quotations`, `won`, `lost`, `stale`,
  `overdue`, `hot`, `open`, and the AI's `high_intent`, `unhappy`, `stage_suggested`) keeps
  the leads one Overview number counts; `period` (`week`, `month`, `quarter`, `custom` with
  `from_date` and `to_date`) goes with it and is sent only with a metric. The hub's own
  `today` and `yesterday` periods go to the ERP site as a one-day `custom` range, so an older
  TBO Smart answers them too (`erp_period` in `helpdesk/api/leads.py`).
- `latest_quotation` (`{name, tbo_quote_status, grand_total, currency, tbo_sent_on}`) and
  `latest_proposal` (`{name, document_type, status, view_count, sent_on}`) say where a lead
  stands with the client; an older TBO Smart leaves them out and the row shows only the stage.
- `view` is `all`, `mine` (owned, created or assigned to them), `call_today`, `follow_up` or `called` (called at
  least once, last called first; `from_date` / `to_date` without a `metric` keep the leads last
  called in those days). `mine` keeps any view to the leads the person owns, created or is assigned (an open ToDo), and
  `created_by_me` to the ones they created (whoever owns them now; the ERP site lets them read,
  not change, those). A lead someone with a sales role added through the Lead Bank counts as
  created by them: it shows in their My leads and *Created by me*, read only (TBO Smart's
  `hub_leads.created_by`, 2026-11-17; on an older TBO Smart it shows only in the Lead Bank). An older TBO Smart ignores both and has no `called`. Each row also brings
  `created_by` and `call_count`. The hub sends `page_length` 20 (at most 100) and `start` from 0.
- `data` (create and update) uses these keys: `lead_name, company_name, email_id, mobile_no,
  source, segment, territory, industry, state, district, org_size, lead_owner, next_follow_up` (date, `YYYY-MM-DD`), `tbo_department` (a department's name) and `tbo_lead_type` (one of `get_options`' `lead_types`; [lead-checklists.md](lead-checklists.md#lead-types)).
  An update sends only the fields that changed; an empty string clears a field.
- `allowed_stages` may be stage names or stage objects; the hub offers only those (minus the
  current stage).
- Timeline entries are TBO Smart's `{kind, at, who, who_name, text, ref}` (kind: note, call,
  activity, meeting, stage, quotation, proposal, and ai: what TBO AI did, with a bot icon),
  newest first; each kind has its own icon and a screen reader label, and `text` is shown as
  sent (a stage move reads "Contacted → Proposal Sent").
- Quotations are read as `{name, transaction_date, tbo_quote_status, grand_total, currency}`.
- Proposals are read as `{name, title, status, revision_no, view_count, …}` (empty while
  Proposals is off on the ERP site; [proposals.md](proposals.md)).
- A lead's `segment` sets its discount band, so once it has one only the people who edit
  quotation presets and prices on the ERP site move it to another; the Edit dialog shows the
  ERP site's reason otherwise.
- `next_follow_up` on create or update schedules a Sales follow-up for the lead owner on the
  ERP site (tbo_smart#25); clearing it adds nothing and doesn't close the open one.
- Stage colours from the ERP site are not used, to keep the hub's one-accent rule: a stage
  whose `type` is `Won` is green, `Lost` red, every other stage gray, always with its label.

## Lead departments

Departments (GrowthX, ...) are created in the hub, kept on the ERP site and put on leads:
each has a **lead type** (`ERP / Software`, `Content / Digital Marketing` or, from TBO Smart's
2026-12-03 release, `ERP + Digital Marketing`), **heads** and
**members** (users, by the email both sites share) and an active switch. A head sees every
lead in the department, a member the leads they own; **the ERP site enforces that**, the hub
only filters and shows. The department's type is the lead's type (`tbo_lead_type`) unless
the lead form's **Lead type** sets another; the type picks the first meeting's discovery
checklists ([lead-checklists.md](lead-checklists.md)).

- **Settings → CRM → Lead departments** (`LeadDepartments.vue`, only for System Managers and
  Agent Managers, once Leads is on): list with type, heads, member count and an active
  switch, and an add/edit dialog (name is fixed once saved; type; heads and members are
  pickers of the hub's agents). If the ERP site refuses (only its System Manager or Sales
  Manager may), its reason shows in the dialog.
- **Leads list:** a Department filter (`department` in the URL) and, on each row, the
  department and its type as plain text.
- **New lead / Edit lead:** a Department picker. A new lead starts in the person's only
  department (they are a head or member of exactly one active department). Once a
  department is picked, its heads and members come first in the Owner picker.
- **Older TBO Smart:** without departments on the ERP site, `get_options` has no
  `departments`, `get_lead_departments` answers `available: false`, and the Settings section,
  the filter and the pickers stay out without an error. Writes then say the ERP site needs
  the latest TBO Smart.
- Hub endpoints: `get_lead_departments` (cached 60 s per person, key part `departments`),
  `save_lead_department`, `set_lead_department_active`; a change clears the signed-in
  person's cached reads (including `get_options`, which carries `is_head` and `is_member`).
  `list_leads` takes `department`. The Overview and Daily report don't filter by department
  yet.

## Products / brands under a department

A department such as GrowthX has sub-teams that sell different things (PhoebiX for solar,
BillaX, WilpeX, PrintagX, Foamia, Avera). Managers list them on the department; each lead can
carry one; callers see which name they are calling under. A department with no products works
exactly as before. TBO Smart holds and enforces everything
([lead-departments.md](https://github.com/tbocloud/tbo_smart/blob/main/docs/lead-departments.md) §10,
`hub-leads-api.md` §2.20); the hub shows and edits it.

- **Settings → CRM → Lead departments → Products / brands**
  (`DepartmentProducts.vue`): add a product, give it a name and one short line to say on the
  call, switch it off. A saved product is switched off, never removed (its leads keep the name);
  renaming it moves its leads. Names are unique in the department. Under *Daily call batches*, a
  **Calls for product** picker gives the next batches only that product's leads (follow-ups due
  still come).
- **Lead form and Details card:** a *Product* picker when the department has products, shown only
  to managers and the department's head (`canSetProduct`; the ERP site refuses anyone else). The
  owner sees the product in Details. Changing the department clears a product it doesn't have.
- **Leads list:** a *Product* filter with counts (`?product=PhoebiX` in the URL, repeatable) and a
  small neutral chip with the product name on each row. Managers' *Bulk edit* has a *Product*
  choice (a lead only takes a product of its own department; the others are listed as left out).
- **Today's calls:** every call shows **Calling for: PhoebiX** with the intro line underneath
  (a lead with no product shows its department's name). The batch header shows *Calls for:
  PhoebiX* while a campaign product is set.
- **Messages:** AI drafts and the WhatsApp first message use the product's name and intro. The
  template's blanks can be `product` and `product_intro` as well as `name`, `company` and
  `why_call` (Settings → TBO Chat); a lead with no product gets TBO and a neutral line.
- **Older TBO Smart:** without products the sections, filter, chip and picker stay out; the
  campaign product is sent only when the ERP site's departments carry `products`.

### How to use (staff)

*Managers*
1. Settings, CRM, Lead departments, pick GrowthX (the pencil).
2. Under **Products / brands** press **Add product**. Type the name (PhoebiX) and a short line
   to say on the call ("PhoebiX – solar ERP for installers"). Add BillaX, WilpeX, PrintagX,
   Foamia, Avera and Solar the same way. Press **Save changes**.
3. To call for one product tomorrow, open the department again and set **Calls for product** to
   PhoebiX, then save. The next batches give each caller only PhoebiX leads.
4. To tag leads: on **Leads**, press **Select**, tick the leads, press **Bulk edit**, choose
   the **Product** and apply. Or open a lead, press Edit and pick the **Product**.
5. To stop using a name, switch it **off**. Its leads keep it; nobody can pick it any more.

*Callers (BDs)*
- Open **Today's calls**. Each call says **Calling for: PhoebiX** and the line to say. A lead with
  no product shows the department's name. Say that name when you introduce yourself.
- You can see a lead's product but only a manager changes it. Ask your manager.

### Wave 1: assignment, duplicates, quiet leads, website form

All of it comes with the wave 1 release of TBO Smart and stays out (no error, no message)
on an older one; every hub proxy asks through `call_if_deployed`.

- **Assignment** (department dialog): *Manual* (the creator picks the owner) or *Round robin*
  (a lead created with no owner is given to the department's next member by the ERP site),
  with a one-line explanation under the select, and *Follow-up alert after N days*
  (`stale_after_days`, default 3). The assignment shows in the department list. In the lead
  form, a Round robin department lets the Owner stay empty, with the hint "Assigned
  automatically (round robin)". The fields show when the ERP site's departments carry
  `assignment`, or when there are no departments yet.
- **Duplicates** (lead form): on leaving the Email or Mobile field (debounced 300 ms) the form
  calls `find_duplicate_leads` and lists matches under the fields: name (opens the lead in a
  new tab), company, owner, stage and what matched. On a new lead, an email match turns the
  button into **Create anyway**, which sends `allow_duplicate=1`; a phone match stops the
  form instead ([One lead per number](#one-lead-per-number)); a company-only match is shown
  but doesn't block. Pressing Create lead before leaving the field checks first and stops to
  show the match. If the ERP site still refuses ("Possible duplicate of ..." about a lead the
  person can't see, so none was listed), the button becomes Create anyway, unless the refusal
  is about the number ("... a number belongs to one lead."). On an edit the matches are only
  shown (`exclude` is the lead itself), except a changed Mobile that another lead has, which
  stops the save.
- **No activity chip** (Leads list): `get_stale_leads` (cached 60 s per person, key part
  `stale`) gives the person's quiet leads; a row shows a warning-toned "No activity N days"
  chip with a clock icon. The hub asks the ERP site for the shortest department threshold
  (the default 3 days for leads with no department) and keeps each lead only when its idle
  days reach its own department's `stale_after_days` (`helpdesk.api.leads.read_stale_leads`).
  The same rows drive the follow-up rule in [follow-ups.md](follow-ups.md#lead-rules).
- **Website lead form** (Settings → CRM, System Managers only, once Leads is on;
  `WebsiteLeadForm.vue`): read-only. It shows the endpoint
  `https://<ERP site>/api/method/tbo_smart.api.hub_leads.submit_website_lead` (guest-callable;
  the hub never calls it) and a copyable HTML form snippet, and a note that emails BCC'd to the
  logging address are filed on the lead's timeline. That address is set on the ERP site, not
  here.

## The lead page and the lead list (2026-11-12 redesign)

Presentation only. **The lead page** (`Lead.vue`): a header with back, `id · department ·
product`, the name, a temperature pill (when the lead carries one), **WhatsApp** (`wa.me`),
**Checklist**, **Edit** and the primary **Call**; under it the stage row. Every stage in one row
(sixteen on TBO Smart) left the names too narrow to read, so the row shows only the main path as
steps (`STAGE_PATH` in `leads.ts`): New Lead → Contacted → Meeting set → 1st meeting → 2nd meeting
→ 3rd meeting → Proposal Sent → Negotiation → Closed – Won. Each meeting stage (Meeting Scheduled,
First, Second and Third Meeting Completed) is its own step with a short label (the full stage name
is the tooltip), and the steps are compact (32px, `text-xs`) so all nine fit beside Move to. Done steps are
`brand-soft` with a check, the current one `brand` (`aria-current="step"`), later ones gray. Every
other stage (Not Responding, Positive / Interested, Follow-up Required, On Hold, Closed – Lost, Not
Interested, Wrong Number, Small Business, and any stage the ERP site adds) is a side stage: **Move to…** at the end
of the row lists the ones the ERP site allows from here, and a lead in a side stage shows it as a
"Now" pill (the list's stage tone and icon). Only what the ERP site allows from here moves the
lead: a step opens the Move stage dialog with its stage picked, and the others stay dimmed but focusable (`aria-disabled`) with the reason
as a tooltip. The dialog asks for a note ([Notes on a stage move](#notes-on-a-stage-move-2026-12-29))
and shows the ERP site's message when it refuses a move. The dialog never offers a main-path stage before the current one: past
Meeting Scheduled, it lists neither Meeting Scheduled nor New Lead or Contacted (a lead in a side
stage is offered every stage the ERP site allows); the done steps keep their ticked look but aren't clickable, with the full stage name as the tooltip. A path stage the ERP site doesn't have is left out. On a phone the row is one
**Stage: Contacted** button that opens the same dialog. Under the header, full width, **Latest
notes** (`LeadNotes.vue`). Left: the AI suggests and WhatsApp cards
and the **Activity** timeline with the add-note box. Right (first on a phone): the duplicate
notice (unchanged: Open and Merge), **Next step** (the follow-up date), **Numbers**
(`LeadNumbers.vue`, old and wrong numbers struck through), **Contacts** (`LeadContacts.vue`,
only when the lead has one: see [One lead per number](#one-lead-per-number)), **Details**, then place, photos,
attachments, why call, quotations and proposals.

**By stage cards.** Above the list on every list tab but Follow-up (which has its own cards for
when follow-ups are due): **All stages**, then each stage that has leads in the list, in pipeline
order, with its count; a card picks that stage in the Stage filter (the one picked shows pressed,
and stays even at 0). The counts follow every other filter and the tab, but not the Stage filter,
so the other stages stay visible while one is picked. They come with the list itself:
`list_leads(stage_counts=1)` asks TBO Smart (v1.36, `hub-leads-api.md`) to count the same query
per stage, one grouped query, not one request per stage (17 requests took about 8 seconds). The
cards stay out while an older TBO Smart doesn't send `stage_counts`, and while the list comes
from the hub's copy. They took the place of the *Your calls* strip on My leads, whose "calls",
"contacted" (answered calls) and stage names read as one another.

**The list tabs** (All, My leads, Call today, Follow-up, Called): one toolbar row of Search,
Stage, Owner, **Assigned to** (the leads with an open assignment or follow-up of that person,
whoever owns them; `assigned_to`), Follow-up date (My leads and Follow-up), **Created**, Product, **Source** (the
ERP site's sources; a source opened from the Overview's By source shows in it, not as a chip)
(and Created by or
Called where they apply), **More filters** (a dialog with Segment, Department, Industry, State, District, Organisation size, Last call
and Replied) and **Select leads**. Assigned to needs TBO Smart's hub leads API v1.63
(`get_options` sends `can_filter_assigned_to`) and stays out before that, as an older one would
ignore it and show every lead. The hub's copy of the leads doesn't answer it either: its
assignees include closed assignments. Under the toolbar a results row
starts with the number of leads, in bold: "404 leads", or "71 of 404 leads match" while a filter
or search narrows it. The tab's whole count (also its pill's number) comes from an unfiltered
answer when there is one, else from one extra `list_leads` call of that tab with `page_length`
1, kept per tab until Refresh; the pill once showed the filtered number, which read as the tab's
size. The Called tab's **Called** filter keeps the leads called in some days: *Called any
time*, *today*, *yesterday*, *this week*, *this month* or **Pick day**, which opens a calendar next
to it (`?called=YYYY-MM-DD`, no day after today). A past day keeps every lead called that day, even
when called again since (`metric=called` with a one-day `custom` period; the Last call column then
shows the later call); it needs TBO Smart's hub leads API v1.65 (`get_options` sends
`can_filter_activity`), and before that goes by the last call. Days up to today go by the last call,
which comes to the same leads. The ERP site takes one set of dates, so Called and Created (or
another figure's period) replace each other: the later choice stands. A calendar button on every
tab (*Active on…*) was taken out on 2026-12-30: its meaning changed with the tab, and it said the
same as Last called in a second place. What narrows the list beyond the toolbar follows in that row as removable chips, with **Clear
all** at its right end while any filter is on. The leads are a table: lead (name, company, department, segment,
category, number, score), stage, owner, assigned to (everyone with an open assignment or follow-up
on it, the people the Assigned to filter goes by; the column stays out while an older TBO Smart
sends no `assigned_to`), product, source (where the lead came from; the column
stays out while an older TBO Smart sends no `source` with the rows), last call, next follow-up, updated, and the call
button; on a phone the stage, follow-up, owner and who it is assigned to fold in under the name. Every filter and URL
parameter works as before.

### Export (2026-12-01)

**Export** at the end of the list's results row downloads the list as it stands (its tab,
every filter and the search) as an Excel workbook, `leads-<date>-<time>.xlsx`: one Leads sheet,
one lead a row (lead, name, company, mobile, email, stage, score, owner, department, product,
source, segment, industry, state, district, organisation size, calls, last call and its result,
next follow-up, updated), the headings frozen and filterable. Everyone who can open Leads has
it, on every list tab.

`helpdesk.api.leads.export_leads` takes the list's own parameters and reads the rows through
`list_leads`, 100 a request (the ERP site's page), so the export holds exactly the leads the
list does: a BD their own, anyone else what the ERP site lets them read
(`helpdesk/lead_export.py` builds the workbook). A list of more than 5,000 leads is refused
before reading on, in words ("Narrow the list to 5,000 or fewer…"), so the request ends in
time; the button is off with that tooltip too. While it runs the button reads *Exporting…*; a
refusal or the ERP site away shows as a toast.

### Won amount (removed 2026-12-27)

Moving a lead to **Closed – Won** asks for no amount (it did from 2026-11-23). No report or target
used it, so the owner had it removed here and in TBO Smart (`lead-pipeline.md`, *Won amount*). The
ERP site must have that TBO Smart first: an older one still refuses the move without an amount.
Amounts entered before stay on their leads as `tbo_won_amount` and show in Details.

**Reports never show it** (2026-12-26): wherever a report puts a value on won deals, it is what
was **invoiced** in the period (Sales Invoices posted in it, so an invoice for a deal won earlier
counts too). That covers the Overview (its Won card and progress step; the Closed – Won stage row
shows its count only), the Business overview, Sales by company, a company's dashboard, the
Scoreboard, the Sales dashboards and reports, and [sales targets](sales-targets.md). The won
amount stays on the lead itself.

### Proposal before Won (2026-11-27)

A lead can be marked **Closed – Won** only once its proposal has reached the client: sent from
the hub (sent, viewed, accepted, declined or expired since all count) or recorded as **Sent
outside the system** with the file that went ([proposals.md](proposals.md)). A draft doesn't
count. The ERP site enforces it on every path into Closed – Won (the hub, the mobile app, the
MOM's lead stage, the ERPNext desk), while Proposals is on there; a move the system makes (the
client accepted a quotation or proposal) isn't asked, nor leads won before. TBO Smart
`lead-pipeline.md` §2.1, *Proposal before Won*.

The lead carries the ERP site's reason as `won_refused` (text, or null once the proposal went).
While it is set, picking **Closed – Won** in the Move stage dialog shows that reason in a warning
note (icon and text, `role="status"`), and the move button stays off.
If the move is refused anyway (the proposal was brought back meanwhile), the ERP site's text
shows in the dialog as any refusal does. To keep the rule whole the Proposal step can't be
skipped (the Documents card offers *Sent outside the system…* instead). An older TBO Smart sends
no `won_refused`, and nothing changes.

### Notes on a stage move (2026-12-29)

Someone new to a lead has to understand it from its notes, so some moves ask for one that
describes what happened. **Contacted**, **First / Second / Third Meeting Completed**, **Positive /
Interested**, **Follow-up Required**, **On Hold** and **Closed – Lost** need a note of at least five words; the Move stage
dialog says what to write for each (`STAGE_NOTE_HINTS` in `leads.ts`). **Follow-up Required** also
needs the **follow-up date** (today or later; one already planned is filled in).
Every other stage keeps the optional note.

- The hub's `set_stage` checks the same (`STAGES_NEEDING_NOTE`, `STAGE_NOTE_MIN_WORDS`). The date
  goes through `update_lead` before the move, so a refused date never leaves the lead moved
  without one, and the earlier follow-ups close as they do from Edit.
- The ERP site keeps a Closed – Lost note only as the lost reason, which it doesn't send with the
  lead, so the hub adds the same text as a note too.
- The AI's *Move to …* opens the dialog when the suggested stage needs a note.
- **Latest notes** (`LeadNotes.vue`) shows the three newest notes in full right under the lead's
  header, each with who wrote it, when, and the stage the lead was in; *Show all* lists the rest.
  It is hidden while the lead has no note. Activity still lists everything.
- Not covered: a call's result (which moves the stage by itself, [Call
  outcomes](#call-outcomes-stages-and-the-last-call)), Bulk edit, the mobile app and the ERPNext
  desk.

### Proposal Sent needs the proposal (2026-12-01)

**Proposal Sent** counts as a send on Sales targets and the reports, so a lead moves there only
with a proposal that reached the client: sent from the hub (the ERP site moves the lead itself),
or recorded as **Sent outside the system** with the file that went
([proposals.md](proposals.md#sent-outside-the-system-proposalsentoutsidedialogvue)). The rule
holds while the lead's `won_refused` is set, which the ERP site sets exactly while no proposal
has reached the client (*Proposal before Won* above); once one has, or from an older TBO Smart
that sends no `won_refused`, the move is the plain one.

Picking **Proposal Sent** in the Move stage dialog (from its step on the stage row, or the
radio list) then shows a warning note in place of the note field and the move button: what the
stage needs, and that making the proposal here is **New proposal**, whose header's **Proposal
sent** does the same. **Attach the proposal** (when the Proposal step offers `send_outside`, or
`skip` from an older TBO Smart: the owner, a head or a manager) closes the dialog and opens
*Sent outside the system*, whose file is required; saving it moves the lead to Proposal Sent.
**New proposal** opens the new-proposal page. Someone the step offers neither is told who can.

The hub checks it too: `set_stage` to Proposal Sent reads the lead first (`get_lead` on the ERP
site) and refuses while `won_refused` is set, so no page or script moves it there without the
proposal. The ERP site itself doesn't enforce it yet, so the mobile app and the ERPNext desk can
still move a lead to Proposal Sent by hand.

### Create customer (2026-12-30)

Once the proposal has reached the client (sent from the hub, or recorded as *Sent outside the
system* with its file) and the lead is in **Proposal Sent**, the lead page shows a **Customer** card
(`LeadCustomer.vue`, first in the side column) with **Create customer**, for whoever may change the
lead. It asks once, then the ERP site makes the ERPNext Customer from the lead and links the two
(TBO Smart `hub-leads-api.md` §2.41); the later Sales Order uses that customer. The hub's own HD
Customer is made at the same moment (`bring_in_customer`) instead of with the next hourly sync; if
that fails it is logged and the sync adds it.

- **A client who is already a customer** (same name) isn't made twice: the dialog says so and
  offers **Link to customer**.
- **Seeing it:** from then on, in every stage and for everyone who may open the lead, the card
  shows the customer: name, type, group, territory, email, mobile, since when, and *Open on the ERP
  site*. The name links to the hub's customer page only for people whose menu has Customers. The
  Sales wall keeps Sales Employees off that page ([departments.md](departments.md)), so they read
  the customer on the card; ticking *Customers* on their company role opens the page.
- **In other stages** there is no button: the ERP site offers it (`can_create_customer`) only in
  Proposal Sent. An older TBO Smart sends neither field and the card stays hidden, as it does on
  the hub's saved copy when the lead has no customer.

## Calls through MyOperator

Telecallers' calls go through MyOperator, set up on the ERP site (TBO Smart's
`docs/telephony-myoperator.md`, which also lists the owner's setup steps in MyOperator).
The ERP site's `tbo_smart.api.telephony` takes the same `acting_user`:

| Method | HTTP | Arguments | Returns |
| --- | --- | --- | --- |
| `click_to_call` | POST | `lead, number` (one of the lead's own numbers; blank: the first of its mobile, phone and WhatsApp) | `{ok, message, number, reference_id}`: MyOperator rings the person's phone, then the lead |
| `call_recording` | GET | `call` | the recording (audio), only to someone who may read the lead |
| `get_settings`, `save_settings`, `test_connection`, `regenerate_webhook_secret` | GET / POST | `values` (save) | the MyOperator settings (System Managers on the ERP site); secrets never come back, a new webhook secret once |

- `get_options` and the lead's `can_call` say whether the signed-in person may use **Call**
  (telephony on and they are mapped to a MyOperator user or mobile on the ERP site).
- A call timeline entry that came through MyOperator adds `call, duration` (talk seconds),
  `direction` (incoming / outgoing), `status` (answered / missed / voicemail), `recording`
  (the call's name, or null) and `summary` (TBO AI's `{text, interest, intent, objections,
  next_step, language}`, or null). The transcript never leaves the ERP site.
- Hub: `helpdesk.api.leads.click_to_call` (POST) and `call_recording` (GET, streams the ERP
  site's file through `CRMClient.download`, served inline as audio), and
  `helpdesk/api/myoperator.py` for the settings (hub admins and managers who use leads; the
  ERP site checks its own System Manager role).

## The call box

The box and the "How did the call go?" sheet show for **everyone who can use Leads** (a manager or
the owner pressing Call too), not only Sales Employees.

Every **Call** that rings the person's phone (the lead page, Today's calls, the lead's numbers,
the leads list) opens the **call box** instead of only a toast. It lives in the app shell
(`CallBox.vue`, state in `callBox.ts`), so it survives moving between pages. **The conversation is
on the person's phone**; the box only shows where the call is and holds the note. There is no
browser audio or softphone: CallerDesk's WebRTC needs per-agent credentials and a VPN we don't
have.

**Layout (modelled on a dialler card, and on Frappe CRM's call popup).** From the top: the
**header** (status in plain words, the timer, mute-ring while it connects, **Minimise**, **Close**
once allowed), the **contact block** (initial, lead name, company, the lead's stage, **Calling
for: <product>** with the intro line when there is one, the number being called with its label and
person), the **hang-up line**, the **result** (or a note while the call is on), the **Numbers**
list, **This lead's recent calls** and **Open the lead**. On a computer the box can be dragged by
its header and stays where it was put on that device (`call-box-position`); on a phone it is a
sheet at the bottom. **Esc** minimises. The minimised pill shows the lead, the status and the
timer.

What it says, in order: *Calling your phone…* → *Pick up your phone* → *Ringing <lead>* →
*On call* (the timer runs in the header) → *Call ended · 2m 10s* or *Not answered*; a refusal
shows CallerDesk's reason with **Try again**. In every state up to *On call* the box has a red
**End call** button (CallerDesk), but only once the person has picked up their own phone:
CallerDesk cannot end a call, or stop the person's phone ringing, before that (the owner pressed
it three times while his phone rang, 2026-11-16). Until then the box says "Your phone is ringing.
Pick it up to connect the call, or decline it on your phone to cancel." The button also shows
after 45 seconds without any news of the call, in case the box never hears of the pick-up; with
MyOperator the line reads **To end the call, hang up on your phone.**

**The result is recorded in the box.** When the call ends (or **Stop waiting**, or **Record the
result** after 45 seconds without live updates) the box shows the six answers (*Contacted*, *Not
Responding*, *Busy*, *Follow-up Required*, *Not Interested*, *Wrong Number*) and the note typed
during the call. *Follow-up Required* asks when (1 hour, 2 hours, tomorrow 10:00, or **Or pick a day
and time**), *Not Interested* asks why, and *Not a real call?* (*I didn't call*, *Tapped by
mistake*) takes the call off the list. The same six answers (`CallOutcomeChoices.vue`) and the same
saving (`answerCall`, `record_call_outcome` or `log_call`) are used by the separate **How did the
call go?** sheet (`CallResultSheet`), which remains for calls dialled from the phone's own dialler
and for the *You have N calls without a result* banner. The stage follows the answer, as before (the flow never asked for a stage). The box can be closed once the result is in.

**After the result.** *Saved: <answer>* with **Next call: <lead>** when the call came from Today's
calls (the box reads the queue again and opens the next lead's page, ready to call; it says so when
none is left) and **Close**.

**Numbers.** The box reads the lead when it opens (`get_lead`) and always lists its usable numbers
(Active or Not reachable) with label and person, the one being called marked, and **Add number**
(the existing dialog; also for a lead with one number). One tap on **Call** calls that number. While
a call is still on the box first says *This call is still on. Hang up on your phone first.* and asks
to confirm; it never ends a call itself. An answered call must have its result before another
number is called. When the call didn't connect the list says *Not reached? Try another number.*

**Call on another lead while the box is open.** If the box's call is over and didn't connect
(not answered, stopped, lost), **Call** on another lead replaces the box with the new lead's
call. If the call still shows as on, or was answered and has no result yet, the box comes up
and asks at the top: *Call <lead> instead?*, saying why (*The call to <lead> still shows as
on. Hang up on your phone first.* / *…has no result yet*), with **Call <lead>** and **Stay on
this call** (`box.switchTo`, `switchCall`, `keepCall` in `callBox.ts`). Either way the earlier
call keeps waiting in *You have N calls without a result* (one entry per lead on the server),
so its result can still be added. Only while the box is still asking the ERP site to place a
call (a second or two) does Call on another lead just bring the box up. Before 2026-12-08 the
box came back up silently, so the person on the new lead saw the previous lead's box and its
**Call again** rang the previous lead's number; until 2026-12-09 a call still showing as on
(MyOperator shows *Calling your phone…* until its report lands, up to 3 minutes) or answered
without a result blocked the new lead's call with only a toast.

**This lead's recent calls** (collapsed): the last three calls from the lead's timeline with status,
talk time, when, and **Play recording** (the file loads only when tapped).

**Live status.** The ERP site keeps the call's live state on its TBO Call (from CallerDesk's
**Live Call** events and the final Call Report: TBO Smart's `telephony-callerdesk.md` §3.1). The
box asks `helpdesk.api.leads.get_call_status` (proxy of `tbo_smart.api.telephony.get_call_status`,
as the signed-in person; only their own call) every 2.5 seconds **only while it is open**, backs
off to 15 seconds after errors, and stops when the call ends. If no Live Call event ever arrives
the box says *Calling your phone…* until the Call Report lands (usually within a minute of the
call ending) then *Call ended*; after 45 seconds it already offers **Record the result**, and
after 3 minutes without any sign of the call it stops asking and says *Can't see this call any
more*. MyOperator calls only ever go from *Calling your phone…* to *Call ended*.

**Ending a call.** **End call** asks the ERP site (`helpdesk.api.leads.end_call` → TBO Smart's
`end_call`, tbo_smart `telephony-callerdesk.md` §4.2) to have CallerDesk drop the call; CallerDesk
support gave the command on 2026-11-16. The box shows it only when the ERP site says the provider
can (`can_end` in `click_to_call`'s answer). The call's report then closes the box as for any call;
six seconds after a successful End call the box also looks for the call once, in case the report is
slow. A refusal ("no call in progress", CallerDesk unreachable) is a toast that says to hang up on
the phone. There is still no *Mute* or *Hold*: the audio is on the person's phone, not in the
browser. **Stop waiting** (from *Calling your phone…* on, not while the call is being placed) is
for a phone that never rang or a call dialled by mistake: it stops the ring sound and the asking
and asks for the result; it does not end a call. **Browser phone:** CallerDesk can give SIP/WSS
logins, but their calling needs a VPN and they recommend their softphone, so it is not planned.

**Recordings.** The ended box, once the report is in and the call was answered, says **Recording
is being saved…** and then **Recording saved.** with **Listen on the lead**, which opens the lead
scrolled to that call (`#call-<name>`). It asks again every 4 seconds, up to 8 times, until the
ERP site says the recording is saved (`get_call_status` brings `recording_state`). On the lead's
Activity every call reads like *Outgoing call · Answered · 0:02* with an audio player; an answered call whose
recording is still being downloaded says *Recording is being saved…* (up to an hour after the
call), one without a recording says *Not recorded* (`recording_state` of the timeline entry:
saved, pending or none; an older TBO Smart sends none and nothing extra shows). Managers listen on
the lead; a recording that can't be played (a file error or zero length) says *Recording not available* instead of a dead player; there is no hub list of TBO calls with recordings (`call-logs` is Helpdesk's own
telephony log, not these calls). If the box loses the call, it asks the ERP site once to look the
call up at CallerDesk (`helpdesk.api.leads.refresh_call`, TBO Smart's `refresh_call`); a call
found ends the wait with its result, and TBO Smart also reconciles every 10 minutes
(`telephony-callerdesk.md` §3.2). With CallerDesk the ERP site also tells the box a call is
over before the report comes (the call has left CallerDesk's calls in progress, or the person
never picked up their phone for 75 seconds; `telephony-callerdesk.md` §4.2): the box stops
ringing, asks for the result, and looks the report up once, 6 seconds later, for the talk time
and the recording.

**Sound.** A soft ring-back tone loops while the box says *Calling your phone…*, *Pick up your
phone* or *Ringing <lead>*, and stops the moment the call is picked, ended or refused. It is made
in the browser (Web Audio, no files), starts from the Call tap so browsers allow it, and has a
**mute** button on the box, remembered on that device (`call-box-muted`). It is only a ring sound:
the call itself is on the phone.

**Incoming calls.** With CallerDesk's Live Call on, a telecaller with the hub open sees **Incoming
call: <lead or number>** with **Open lead** and **Dismiss**, and a different, brighter ring (only
where the browser lets the page play sound; otherwise silent). The hub asks
`get_incoming_call` every 10 seconds, only while the tab is visible and only for people the ERP
site says are set up for calling (`enabled`); the notice goes when the call is picked up or ends.

Owner step: in CallerDesk, add **Live Call** to the webhook (same address, method POST).

## Today's calls

Salespeople used to see every lead at once and cherry-picked, skipping many. For a department
that switches it on (Settings, CRM, Lead departments, *Hand out daily call batches*), each member
is handed a **batch** of leads per time slot and must call them within it. TBO Smart builds the
batches and keeps the outcomes ([call-batches.md](https://github.com/tbocloud/tbo_smart/blob/main/docs/call-batches.md));
the hub shows them. Nothing is stored here.

**Only new leads (TASK-2026-01848).** A batch holds leads at **New Lead** that nobody has called
yet, hot first, then the newest; follow-ups, yesterday's unanswered calls and quiet leads are not
handed out (they are on *Follow-up* and the lead page). A call is listed only while its lead is
still at New Lead, or was given by hand on Assign leads and still has the stage it had then: an answer that moves the stage (Not Responding, Busy, Follow-up Required,
Contacted, …) or a stage moved by hand takes it off. **Duplicates** stay out too: when two leads
share a number (last 10 digits, a shared number aside), only the oldest is handed out and listed,
so the client is called once (TBO Smart's `call-batches.md` §3, §5).

**The tab.** *Today's calls* is the first tab of Leads for people in a department that hands out
batches, and the page opens on it for Sales Employees. It **replaces Call today** for those people
(an old `?view=call_today` link lands on it): both answer "who do I phone now", so they would be two
places for one job. People without batches keep Call today. Managers who are not members see
neither; they have the batch table on the Daily report. People with the **Presales
Executive** role (2026-11-17) don't get *Today's calls* at all: no sidebar item, no pill in
the row of list pills, and Leads never opens on it (an old `?view=today` link opens their
usual tab; a BD among them starts on My leads). Everything else on Leads stays. **Sales Users
keep Today's calls**, and so does someone with both roles (`hide_todays_calls` from
`get_user`, `helpdesk.sales_targets.hides_todays_calls`; Administrator is left out).

**The screen (2026-11-16: the mockup redesign; the call is made on the lead's page).** A header
with the title, the **Calling for** switch (`CallingFor.vue`, a button that opens the same picker),
a red *N overdue* pill and **Get next batch** on the right (or why it has to wait). Then the **Now**
card: the running slot, its time left as a pill (info, warning under 15 minutes), the product it
calls for, a large *18 of 50 called*, a brand progress bar and *32 still to call in this slot*;
beside it three `StatTile`s: *Contacted* and *Call backs* for this slot, and *All of today*
(`68 / 100`, *called · 30 contacted*) on the brand tint. Without a batch the card says when the
next one starts and keeps only the day's tile. Under it, **Today by slot** (`slots` from
`get_my_calls`; left out by an older TBO Smart): a two-column grid of slot cards, its later batches
counted with it (*Morning* and *Morning +2*). Each card has a gray time-of-day icon (sunrise,
sun, sunset, moon, else a clock), the slot and its department, a status badge (*Done* success,
*In progress* info for the running slot, *Not started* gray, *Not finished* red for a slot handed
out, not running and not all called), *50 / 50 called* with *22 contacted*, out of the plan's
calls (or what was handed, when more), a stacked bar of where the called leads stand now, and a
legend of pills with a coloured dot, the count and the stage: *11 Contacted · 19 Not Responding ·
2 Not Interested · 9 Wrong Number · 9 Small Business · 32 Not called yet* (and *N not handed out
yet* when the batch came out smaller than the plan). The call stages keep a fixed colour
(Contacted green, Not Responding amber, Not Interested red, Wrong Number violet); any other stage
takes the next colour in page order, so a stage looks the same in every card, and the legend
always names it. A slot not handed out yet shows a dashed *50 planned, not handed out yet* box
instead of the bar (none on a day off). Then **Up next to call** with its count, full width: pending calls first, then the overdue ones
(red pill), each row with its number, name, place, main number and reason (info pill; warning
when it comes back at a set time). A watcher sees the next 5 with *Showing the next 5 of 32* and
**Show all 32**; the caller sees the whole queue. **A row opens the lead's page**
(`/leads/<lead>?item=<batch item>`), where the person calls (the Call button or a number in the
Numbers list) and the result sheet asks how it went. There is no call panel on Today's calls any
more: the lead page already shows the numbers, WhatsApp, the why-call note and the timeline, so one
place does the call. The `item` in the link makes the pending call carry the batch item, so the
result goes to `record_call_outcome` and counts in the batch; once a result is saved
(`queueChanged`) the lead page drops `item`, and a later call there is logged with `log_call`. A
watcher's rows (Assign leads, read-only) open the lead without `item`. Loading, error ("Try
again"), empty ("Nothing left to call in this batch") and a failed refresh that keeps the last
queue are all shown.

**One name for a call and its stage.** The six call answers are labelled with the lead stage they
move the lead to: **Contacted** (Connected), **Not Responding** (Not answered), **Busy**,
**Follow-up Required** (Call back), **Not Interested** and **Wrong Number**: on Today's calls, the
call sheet, Log call, the Last call filter and each lead's last-call chip
(`callBatches.OUTCOMES`). Busy keeps its own name; like Not responding it makes the lead Not
Responding. Only the labels changed: the values the ERP site takes (Connected, Not answered, Call
back, Not interested, Wrong number) are the same, so the names in brackets below are those values. The counts say **contacted** for the answered calls too (Today's calls, the Call batches table, the Daily report and the Teams summary;; the data keeps `connected`), and a lead moved by hand to a stage that means they spoke (for example Not answered, then Move stage to Contacted, or a new lead moved to Small Business) counts as contacted. A new lead moved by hand to Not Responding or Wrong Number counts as called, not contacted, so moving leads instead of logging calls no longer leaves them out of *N of 40 called* (TBO Smart's `call-batches.md` §5).

**What it shows** (`desk/src/pages/leads/TodaysCalls.vue`):
- the batch header: slot name, time left (a live countdown, a warning icon under 15 minutes),
  *37 / 50 called* with a progress bar, and the day's total;
- the calls to make now, best priority first: name, place, main number and why it is in the
  batch. A row opens the lead's page, where the call is made and the result sheet records how it
  went (Call back asks when, Not interested asks why); the queue reads again once it is saved;
- calls that come back later (a retry two hours after Not answered or Busy, or a call back) wait
  under the list and join it at their time, while the lead is still at New Lead (with the lead
  pipeline on, those answers move it on, so they rarely show);
- **Get next batch**, disabled with the ERP site's reason in words under it (calls still pending,
  too many overdue, the day's limit reached, no slot open);
- **Overdue** at the bottom: calls of a slot that ended, with a danger icon and the word
  *Overdue*. They stay, and are still callable. The ERP site lists a lead once (its latest missed
  call), so the count is leads, not missed days.

States: loading skeleton, error with retry (and a banner that keeps the last queue when an update
fails), an older ERP site, a department without batches, no batch right now (with the next slot),
and nothing left to call. The queue is read again every minute and when the tab comes back, so a
call made through MyOperator or the Log call dialog counts without a tap. It is never cached.

**The Daily report.** For managers and department heads, the team view of the Daily report ends
with a *Call batches* table: per person and department (the department under the name, since
someone in two departments has two rows), the batches (slot called/size), called, connected and
overdue. Its *called* takes in leads moved by hand as well as logged calls, while the report's
*Calls* column counts only logged calls (TBO Calls), so the two differ when people move leads
instead of logging calls. `get_call_batches_report`; it stays out for anyone else and for an older ERP site. The 6 pm
message lists the same, one line per person and a total, when the ERP site has it.

**Settings.** The department dialog has a *Daily call batches* box: the switch, the slots (name,
from, to, calls; add and remove), calls a day per person, a limit for one person, overdue calls that
block the next batch, pull unassigned leads, and an optional campaign filter (industry, state,
district). The same rules are validated here (no overlaps, an end after the start) and by the ERP
site.

Code: `helpdesk/api/call_batches.py` (proxies; `report_lines` for the 6 pm text),
`desk/src/pages/leads/callBatches.ts` (types, outcome list, rules helpers),
`TodaysCalls.vue`, `CallBatchesTable.vue`,
`desk/src/components/Settings/CRM/CallBatchRules.vue`.

## Assign leads

The department's slots hand every member the same number (by default Morning 40, Afternoon 30, Evening 30). On
**Assign leads** (Sales, Team; `/leads/assign`, `AssignLeads.vue`) a manager or department head
plans each person instead: the **product** they are handed, the **calls per slot** and, per
slot, **which districts** they come from. The ERP site keeps the plan on the member's row and the
call batches follow it from the next slot (TBO Smart's `call-batches.md` §11). Nothing is stored
here.

**What the page shows.** The header: *Leads › Assign leads*, the title and *Pick people on the
left, then choose what to do on the right.* Then the **Department** picker on the left, labelled
and always shown, so it is the first thing to choose (`?department=` in the URL). Then one strip
of four numbers, as the owner's mockup draws it (figure over label, no icons): **Total leads** (every
open lead of the department, whoever owns it, with *12 waiting in the pool* under it, in warning ink
when that is less than a day of the plans and the department pulls from the pool), **Calls planned per day**, **Called today**
(*99 of 170*) and **People on a daily plan** (*3 of 4*). Under them, the **People** list. One action panel stands beside all of these, from the
top of the page (under the list on a phone). On a wide screen the page fits the window and doesn't
scroll: a long people list scrolls inside its card and the panel's content above its button; in
Give now the stage list shrinks first, so *How many?* stays in view. Only a window with less
than 36rem under the header scrolls the page.

**The people list.** A card headed *People · 1 selected* with a search box; the pick-everyone
box sits in the table's header row (half-ticked when some are picked). Each row: a tick box, the person
(`PersonAvatar` and name), **Daily plan**, **Called today** and **Leads** (the open leads they own). The plan is a
pill in words and colour (`callPlans.planKind`): **Default · 100 a day** (gray, the department's
slot sizes), **Custom · 70 a day** (brand, a plan of their own) or **No plan** (warning, a plan of
0 calls: they get only the leads given by hand), with the plan spelled out under it: the product
or industry (*For PhoebiX*), then one line per slot (*Morning: Ernakulam 40*, *Afternoon: Idukki
20, Mixed 10*; `memberShares`, `sharesText`). Called today is a bar and *38 of 70 called*, or
*Nothing handed out yet*; it opens the person's Today's calls. Leads opens their leads.
A click on a row picks only that person; the tick box adds or drops one, for several at once. A
legend under the list explains the three pills. The list is a table only while its card is at
least 650 px wide (compact columns; the action panel is 24rem, 26rem on very wide screens) (measured with `useElementSize`, not the screen width, so an open sidebar or the
panel beside it never squeezes the columns into each other); narrower, each row stacks: the name,
the plan, then today's calls and the leads on one line, with pick-everyone in the card's header.

**The action panel.** With nobody picked it says *Pick someone to start*. Otherwise its header
names who (*Fidha V P*, with *Owns 452 leads · 100 calls a day*; or *3 people* and their names),
then four tabs of equal width (`?tab=give|plan|back|history` in the URL) with a one-line hint and,
on the first three, one main button pinned to the panel's bottom on a wide screen:
- **Give now** (`AssignGiveNow.vue`): leads now, without changing the daily plan (below).
- **Daily plan** (`AssignDailyPlan.vue`): the calls of each slot, from which districts.
- **Take back** (`AssignTakeBack.vue`): their leads back to the pool.
- **History** (`AssignHistory.vue`): what they were given on past days and how many they called.

A department's campaign product is the only product (the picker is locked and says why), and its
campaign district the only district.

**Give now, by stage.** Not only new leads waiting in the pool: any open lead of the department can
be given, whoever owns it. The panel says how many there are (*StayVeX has 877*) and lists each
stage that has some with its count and, for one person picked, how many they own already. Tick
stages (*Pick all*), narrow by product (or industry) and district, say how many. It then says which
stages the leads come from and who has them now (*Now with: Unassigned (10), Anjana (15)*) before
**Assign 25 leads to …** moves them. Unassigned leads go first, then other people's, stage by stage,
the longest untouched first, so a lead someone is busy with goes last. The person's own leads are
never counted as something to give, nor those of anyone else picked with them. On Hold, won and
lost leads are left out, as on the ERP site. The previous owner loses the lead and its calls not
made yet. At most 500 at a time.

**They are in Today's calls at once**, first, with the reason *Assigned to you*, at whatever open
stage they are (needs the TBO Smart that answers `queued`; before it, only leads at New Lead come,
with the next slot). The toast says how many: a lead with no phone or a newer duplicate is owned but
not listed. They count towards the day's limit of calls, and one not called by the end of the last
slot becomes overdue.

Two reads, no change to TBO Smart: `get_department_stages` (one `list_leads` total per stage, twice
with a person; kept a minute) and `pick_department_leads` (the exact leads, moving nothing). The
names found go to `assign_leads`. Both first read `get_department_leads`, so the ERP site decides
who may. Counts are the leads the signed-in person may see. *Pick unassigned leads one by one*
opens the leads window.

**A department without products gives leads by industry.** When a department has no products
(TBO) and the ERP site sends its industries, Assign leads uses **Industry** where it would use
Product (`callPlans.byIndustry`): the department line says *no products: leads are given by
industry*, the people table's column and each plan show the industry, the picker counts the
unassigned leads of each industry (*Hospitality · 120 unassigned*), and See leads, Give now and
the plan are sent with `industry` (`save_call_plan`, `assign_leads`, `get_department_leads`;
TBO Smart keeps it as the member's `call_industry`, and the batches and the 11:00 auto-assign
follow it). The leads window filters and gives by industry too and hides Set product. An older
TBO Smart sends no industries, so the page stays as it was.

**Districts.** When the ERP site sends a department's districts (those its open leads are in;
`callPlans.hasDistricts`) with what waits in each (`unassigned_districts`), Give now narrows
to one, Daily plan offers them per slot, and Take back lists the people's own. District names are shown as the leads carry them (spellings that differ only in case or spacing are one). The
leads window gets a **District** filter with counts (*All districts*, each district, *No
district*), each lead shows its district next to the stage, and *Give the next* takes an **In
district** too. `save_call_plan`, `assign_leads` and `get_department_leads` send `district` only
when one is chosen. An older TBO Smart sends no districts, so the district parts stay out instead
of filtering nothing.

**Auto-assign when nobody did.** Under the panel, a clock line says when the department hands
out leads on its own: *At 11:00, anyone with a plan who wasn't given leads here today is topped up
to their plan automatically. Not on Sundays or the 2nd Saturday.* The ERP site does it (TBO Smart's
`call-batches.md` §14): once a day at the department's time, each member with a plan of more than
0 calls who was not handed a lead here by hand today and is not on leave or a holiday gets the
next unassigned leads of their plan's product, up to their plan minus the leads of that product
they still have and never called. It is set per department in **Settings → CRM → Lead
departments**, under the call-batch rules (`CallBatchRules.vue`): **Auto-assign leads nobody
handed out** (on), **Auto-assign at** (11:00), **Saturdays** (every one a work day / not the 2nd /
not the 2nd and 4th / none) and **Not on Sundays** (on). While the ERP site's departments don't carry
these fields yet (`auto_assign`), the block shows disabled with *Auto-assign needs the latest TBO
Smart on the ERP site*, none of them is sent, and the Assign leads line stays out.

**Each person's leads, and the unassigned ones.** Every row ends with *1,219 leads* (their
open leads in the department); it opens a window (`MemberLeadsDialog.vue`) with **Their leads** and
**Unassigned**, a Product filter and a District filter with counts and a search (name, company,
phone):
- tick leads and **Move to** another member, **Unassign** them (back to the department's pool),
  or **Set product** (the existing `bulk_set_lead_category`, which a head may do for their
  department);
- under Unassigned, tick leads and **Assign to** the person, or **Give the next 25 of PhoebiX**
  without picking (the ERP site takes the next unassigned leads with a phone, hot then newest);
- Give now's **Pick unassigned leads one by one** opens the pool on the product and district chosen.

**Daily plan.** A box with the current plan (*Current plan (the department's): Morning: Mixed 50 /
Afternoon: Mixed 50*; *No daily plan. Fidha V P gets leads only when you use Give now.*; for
several people, how many have a plan of their own), the **Calls for product** (or industry), then
two choices:
- **Use the department plan**: the department's slot sizes from any district (each slot reads
  *50 mixed, from any district*). Saving sends `clear`.
- **Choose districts for each slot**: a box per department slot (*Morning 10:00–13:00 · 50
  calls*; as many slots as the department has), each a list of rows: a district picker (*Mixed ·
  any district · 291 waiting*, then every district with what waits there; a district or Mixed
  already in the slot is greyed out), the calls and a remove button. **+ Add district** adds a
  row. Under a row whose district has fewer waiting leads than it asks of everyone picked: *Only 40
  waiting in Idukki. The rest comes from their own leads there.* Saving sends `slot_districts`
  (`{"Morning": [{"district": "Ernakulam", "calls": 50}], "Afternoon": [{"district": "Idukki",
  "calls": 20}, {"district": "", "calls": 10}]}`; a blank district is Mixed). The ERP site checks
  it again (each district once a slot, 0 to 500 calls a slot, the campaign district).

Then the day's total (*100 calls a day*, *100 calls a day each · 300 together*), whether the pool
carries it (a bar and *291 leads waiting: enough for about 2 days*, or a warning that only part can
come from the pool; when the department doesn't pull waiting leads it says each person calls their
own), and a folded **How daily calls are handed out** (each slot's batch takes their own new leads
first, then waiting ones; district rows first, Mixed after them; the department's auto-assign line
with its real time and days; calls already handed out stay). The main button is **Save plan for
X**, **Start plan for X** for people with no plan, **Use the department plan for X**, or disabled as
*Add calls to save a plan* / *Already on the department plan*. A plan is not saved with 0 calls a
day: that is Remove plan. A number outside 0–500, or a slot over 500, says which slot to fix and
sends nothing. The form is filled from the first person picked and filled again only when other
people are picked or their plan changes, not on the 15-second reload.

**Remove plan.** For people picked who have a plan (default or their own), a red outlined
**Remove plan** under the main button. It asks in place (no browser dialog): *Remove the daily plan
for Fidha V P? Automatic calls stop from the next slot, and the 11:00 top-up skips them. Leads they
already own stay with them.* with **Keep plan** and **Remove plan**. It saves 0 calls in every slot
(`save_call_plan` with zeros), so the batches and the top-up hand them nothing; the pill becomes
**No plan** and the main button **Start plan**. It works for several people at once. Today's calls
lists only leads still at New Lead, and no newer duplicate (TBO Smart's `call-batches.md`, "Only
new leads are listed").

**An older TBO Smart** sends no `slot_districts` (`callPlans.splitsSlots`): the second choice is
**Set calls for each slot**, one number per slot and one **District** for the whole plan, saved as
`sizes` and `district` as before, with *A different district for each slot needs the latest TBO
Smart on the ERP site.* The hub sends `slot_districts` only when it is given.

**Take back.** For the people picked who own open leads: a **Product** (or **Industry**) picker
listing only what they have, with counts (*All products (555)*, *StayveX (555)*, *No product
(12)*), then **All districts** (*555 leads*) or **Only some districts** (their districts as tick
boxes with counts, *No district* too). It counts the leads that match, per person and district
(`get_department_leads`), and says what happens (*555 leads go back to StayVeX's unassigned pool.
Fidha will no longer see them or their notes, and their calls not made yet leave Fidha's list.*).
**Send 555 leads back to the pool** (red outline) asks in place (*Send 555 leads from Fidha V P back
to the pool?*) with **Keep them** as the solid button and **Yes, send back**. Only open leads go:
won and lost ones stay theirs. It works through them 100 at a time (`get_department_leads` for the
person, the choice and each district, then `unassign_leads` on those names, round after round),
showing *Sending back: 200 of 555 done*. Each round reads what the person still owns, so a lead
moved to someone else meanwhile is never taken from them, and it never sends back more than it
counted. If a call fails it stops, says how many went back, and counts again, so sending again
takes the rest. (The mockup's note that today's calls stay on their list is not what happens:
`unassign_leads` takes the calls not made yet off the person's list, so the page says that.)

**History.** For the one person picked (several: it asks to pick one), the leads they were given
on past days and how many they called (`AssignHistory.vue`). **Period**: *Yesterday*, *Last 7
days* (the default), *Last 30 days*, or **Custom dates** with a **From** and a **To** date, at most
92 days; only custom dates can take today in. It shows *Leads given*, *Called* and *Contacted* for
the period, then each day that had leads, newest first (*32 of 40 called · 9 contacted*). Clicking
a day lists its leads (`CalledList.vue`, shared with a person's *Called today*): name, company,
phone, note, how the call went and when, or *Not called*. A lead called again that day is there
once per call but counts once; a call made on a later day shows its date. Days are the day the lead
was handed out. A lead taken back or moved to someone else before it was called is not there: the
ERP site deletes that call. `get_member_call_history` in `helpdesk/api/call_batches.py` reads TBO
Smart's (hub leads API v1.59) and is never cached; with an older one the tab says it needs the
latest TBO Smart. Viewers have no panel, so no History tab.

**Made hard to get wrong.** Every action says what it will do, with names and numbers, and the
two that take something away (Remove plan, Take back) ask in place first, with keeping things as
the safe choice. Every action ends in a toast (*Gave 25 leads to Fidha V P*, *Saved the daily plan
for Fidha V P*, *Removed the daily plan for Fidha V P*, *Sent 44 leads back to the pool*) and the
numbers update without reloading the page. When leads wait in a department's pool and nobody will
be handed them, the page shows a warning above the people: every member's plan is 0 (with a *Set a
daily plan* button that picks everyone and opens Daily plan) or the department doesn't pull waiting
leads (`poolStuck` in `callPlans.ts`).

The owner, the ToDo assignment and a waiting call in the previous owner's running batch move with
the lead (TBO Smart's `call-batches.md` §12). At most 500 leads at a time; 50 a page with **Show
more**. Never cached. `get_department_leads`, `assign_leads`, `unassign_leads` in
`helpdesk/api/call_batches.py`.

**Who.** The item shows for anyone who is not a BD once a department hands out batches; the ERP
site decides: Sales Managers and System Managers plan every department, heads theirs. Anyone else
sees *Assign leads isn't available to you* (`LeadsForbiddenError`, no retry button). Only members
can be planned; the page says to add people in Settings, CRM, Lead departments.
A member whose hub account is disabled, or whose agent is deactivated, is left out of the list and its numbers
(`without_disabled` in `call_batches.py`): the ERP site keeps them as a member after they leave. A
member with no hub account stays listed.

**States.** Loading skeleton; an error with Try again; an older ERP site (*The ERP site can't
assign leads yet*); no department with batches (turn them on in Settings); a department with no
members; a search with no match (*Clear search*); nobody picked; each tab's own error under its
fields, after which its button works again.

**What a plan does on the ERP site.** The slot's batch holds the person's number (0: none in
that slot), split by the slot's district rows (named districts first, then Mixed; each takes their
own leads of that district first, then waiting ones), the day's cap is at least the plan's total,
new leads are only the plan's product, the person's *Calling for* offers only that product in the
department, and their batches there open even when they focus on another department. The 11:00
top-up fills each district's shortfall, then Mixed. Calls already handed out stay.

Code: `helpdesk/api/call_batches.py` (`get_call_plans`, `save_call_plan` with `slot_districts`;
a 403 becomes `LeadsForbiddenError` with the ERP site's reason), `desk/src/pages/leads/callPlans.ts`
(types, `leadsReady`, `planKind`, `memberShares`, `nextSlotText`), `AssignLeads.vue` with
`AssignGiveNow.vue`, `AssignDailyPlan.vue`, `AssignTakeBack.vue` and `AssignHistory.vue`; the nav item `assign-leads`
(`callPlannerOnly` in `useNavigation.ts`).

### How to use (managers and heads)

1. Open **Sales → Assign leads** and pick the **Department**. The list shows its people and
   their plans.
2. Click a person (or tick several, or the box at the top for everyone).
3. **Give now**: tick the stages, say how many, check whose leads would move and press
   **Assign 25 leads to …**.
4. **Daily plan**: choose **Use the department plan**, or **Choose districts for each slot** and
   add rows, for example Morning: Ernakulam 50; Afternoon: Idukki 20 and Mixed 10. Check the warning
   lines and whether the pool is enough, then press **Save plan for …**. It counts from the next
   slot.
5. For someone who should get no automatic calls, press **Remove plan** on Daily plan, then
   **Remove plan** again to confirm. Give them leads with **Give now**.
6. **Take back**: choose all their districts or some, press **Send N leads back to the pool** and
   confirm. Keep the page open until it says they are in the pool.
7. **History**: click one person, then choose a period or **Custom dates** to see the leads they
   were given and how many they called. Click a day for each lead and how its call went.
8. To see or move single leads, press the number under **Leads**: tick leads to **Move
   to** someone else, **Unassign** or **Set product**; under **Unassigned**, assign them or give the
   next N.

**Viewers (read-only).** A department's **Viewers** (Settings → CRM → Lead departments, next to
Heads; shown once the ERP site's TBO Smart has them) open Assign leads for it but change nothing:
`get_call_plans` lists the department with `can_edit: false`, and the page then hides the tick
boxes, the plan form and the Remove plan button, and shows a **View only** card instead. **N leads**
still opens the person's leads and the unassigned ones, without tick boxes or actions. A Sales
Manager listed as a viewer only watches that department. The sidebar shows Assign leads to a
viewer even when they are a BD (`is_viewer` in `get_options`' departments).

**A person's Today's calls, read-only.** On Assign leads, each person's **Today** count
(`12/50`) opens `MemberCalls.vue` (`/leads/assign/calls/<user>`). Its header has the breadcrumb,
the person's avatar, *Name's calls today*, pills for their departments (read from the loaded
calls), *Live · updates by itself* and *View only*, the line "This is exactly what Name sees in
Today's calls." and a **Back to Assign leads** button. Below: their Today's calls as they see
it (`TodaysCalls.vue` with `member`, reading `get_member_calls`), the batch, time left, counts,
the calls waiting, coming back later and overdue, without the Call button, the answer buttons,
Get next batch or the calling-for switch, and the lead name is not a link. Below it, **Called
today** lists the calls they already made, newest first, with the answer, the time and the note.
It reads again every 15 seconds. Managers, heads and the department's viewers may open it; the ERP
site refuses anyone else ("Only managers, department heads and viewers can see someone's calls.").

**Live.** Assign leads reads the plans again every 15 seconds while the page is in view, and at
once when it comes back into view, so today's calls, plans and lead counts follow what others
change. The view-only card says when it last updated.

**Follow-up cards.** On *Follow-up*, five number cards (`FollowUpCards.vue`): **Overdue** (in red
with its icon when there are any), **Due today**, **Tomorrow**, **Next 7 days** (2 to 7 days on)
and **Later**, counting the leads whose earliest open follow-up is due then (a BD's own,
created or assigned; else the Owner filter's, or everyone they see). Picking a card lists its leads (`due`
on `list_leads`, kept in the URL); picking it again goes back to the list as before, overdue
and due today. `helpdesk.api.leads.get_follow_up_counts` (cached 60 seconds per person) reads TBO
Smart's `get_follow_up_counts`; the cards stay out while an older TBO Smart can't count.

**Follow-up date.** On *Follow-up* and *My leads*, a **Follow-up date** select in the toolbar
keeps the leads whose earliest open follow-up falls **Today**, **Tomorrow**, **This week** or
**This month** (the whole calendar week or month), or on one day from **Pick a date**, which opens
a date field beside it; Clear all drops it. Presets rather than a from/to range: people look for
the follow-ups of a day or a stretch, and two stacked date fields took more room than the list. On
Follow-up the date and a card are two ways to pick the same list, so picking one drops the other.
The choice is kept in the URL (`follow_up_date`: `today`, `tomorrow`, `week`, `month` or a
`YYYY-MM-DD` day, so older one-day links still work) and sent only from these two tabs, as
`due_from` and `due_to`: `helpdesk.api.leads.list_leads` takes a range (a real date, the end not
before the start) and passes only the sides given to TBO Smart's `list_leads`, so an older TBO
Smart still answers while the date is empty.

## BD view, calling for, and recording results

A **BD** is a Sales Employee who is not a System Manager, Agent Manager or Sales Manager and
heads no department. Another BD may be calling the same lead, so a BD sees only what comes to
them.

**Tabs.** *Today's calls* (the default; *Call today* in its place while their departments have no
batches), *My leads* (what they own, created or are assigned; renamed from *Mine* for everyone), *Follow-up*,
*Called* and their own *Commission*. No Overview, Daily report, Business, All, Outreach or *Find prospects*, and no
Owner filter. *Assigned to* is there (2026-12-28, the owner's decision) and picks among their own
leads only. Managers and department heads keep everything.

**Only their own leads, the ones they created and the ones assigned to them** (assigned added
2026-12-24, the owner's decision). Assigned means an open assignment or follow-up of theirs on
someone else's lead; when it is closed or cancelled the lead leaves their lists. For a BD the hub
sends `mine` on every `list_leads` (All becomes My leads; Follow-up, Call today and Called are kept
to the same leads), and `get_lead` refuses any other lead (*This lead is someone else's*,
PermissionError), going by the lead's `assigned_to_me`. They can work a lead assigned to them, as
the ERP site's rule allows; one they created and handed on shows *Created by you* and opens read
only. This needs TBO Smart's hub leads API v1.50: an older one lists and opens no assigned leads.

**On the list** (everyone): a **Created by** filter on My leads (*All my leads* / *Created by
me*); the **Called** tab with its **Called** filter (any time, today, yesterday, this week, this
month or a picked day); and on every row, next to the last call, how many calls the lead has had.

**On the server too** (`helpdesk.api.leads.is_bd`; `auth.get_user` sends `is_sales_bd` for the
role, `get_options` sends `is_bd` once the department heads are known): `list_leads` with view *All*
returns *My leads* and ignores the owner filter (`assigned_to` is sent on
with `mine`, and the ERP site applies both); `get_overview`, `get_overview_page`,
`get_lead_intake`, `get_proposal_money`, `get_business_overview`, `get_daily_report` and the
Find-prospects endpoints answer *This is for managers* (PermissionError). If the ERP site cannot say
whether the person heads a department, they are treated as a BD.

**Calling for** (`CallingFor.vue`, top of Today's calls; the ERP side is `call-batches.md` §10).
A card says what they call for now (*Hotels (StayVeX)*, *PhoebiX (GrowthX) in Kochi*, *All my
departments*) with a **Change** button when there is anything to switch. The picker lists their
departments that hand out batches, each product, *All my departments* and an optional district;
**Start calling** saves it and the answer says in plain words what happens (*Your next 30 calls are
ready*, or why the next batch has to wait). A department with call batches off is not listed:
in Settings, Lead departments the box says *Turn on daily call batches so its members can call from
Today's calls.* `helpdesk.api.call_batches.set_calling_focus`; the choice is remembered per person on
the ERP site, and `get_my_calls` carries `focus` and `focus_options`.

**Recording results** (`helpdesk/api/pending_calls.py`, `PendingCalls.vue`, `CallResultSheet.vue`).
Tapping **Call** on a lead (the lead page's Call button or one of its numbers; opened from Today's calls it carries the batch item)
remembers the lead. The cache holds it per person for 3 days, at most 50. When the person comes back
to the page (`visibilitychange` or window focus; for a call the **call box** placed, when the box
sees the call end) the **result sheet** opens for it: six big buttons (Connected, Not answered, Busy, Call back, Not interested,
Wrong number), an optional note; Call back asks *In 1 hour / In 2 hours / Tomorrow 10:00* (sent
as the moment itself; the hub turns it into the ERP site's clock time (the hub's system time
zone, `erp_time_zone`) and refuses a time already past there, `leads.erp_wall_time`), Not
interested asks why in one tap. A small banner, *You have N calls without a result*, stays on every
screen for Sales Employees with **Add results**, which opens them one by one. The result goes to
`record_call_outcome` (a call from Today's calls) or `log_call` (any other); both take the lead off
the list. A call can only leave without a result with a reason: *I didn't call* or *Tapped by
mistake* (`dismiss_pending_call`). Endpoints: `start_call`, `get_pending_calls`,
`dismiss_pending_call`, `resolve` (internal).

### How to use (BDs)

1. Open **Leads**. You see **Today's calls**: only your own calls, nobody else's.
2. Check **Calling for** at the top. Tap **Change** to call for another department or product (a
   district too, if you like), then **Start calling**.
3. Tap a lead in the list. Its page opens: tap **Call** and make the call.
4. Back on the page, tap how it went: Connected, Not answered, Busy, Call back, Not interested or
   Wrong number. That is all.
5. If you forget, the banner *You have N calls without a result* waits. Tap **Add results**.
   If you did not make the call, tap *I didn't call*.

## More than one number per lead

Leads arrive with one number; on a call the person often gives another (the decision-maker's, the
office's). A lead keeps all of them, and the old one is never lost. TBO Smart stores them
(`docs/lead-numbers.md` and `hub-leads-api.md` §2.24 there); the hub shows and edits them.

**How to use it (telecallers and BDs):**

- On a call they give a new number: open the lead, tap **+ Add number**, type it, **Save**. The
  old number stays in the list. Pick *Decision-maker* or *Office* if you know whose it is, and
  type their name if you have it.
- It is the number to call from now on: tick **Make this the main number**. The old one moves to
  **Old numbers** (tap it to see it); nothing is deleted.
- After a call, the result sheet has **Got another number?**: the same form, so it takes seconds.
- A number is wrong: pick **Wrong number** as the call's result. That number is greyed out and the
  next one becomes the main number; the lead is only a Wrong Number lead when none is left. Or use
  the **...** menu on a number: Make main, Not reachable, Wrong number, Old number, Back in use.
- The number is already on another lead? The form says whose lead it is and won't save it: a
  number belongs to one lead ([One lead per number](#one-lead-per-number)). Work that lead, or
  ask a manager to merge the two.
- Only managers remove a number (it is in the **...** menu for them); everyone else marks it Old
  or Wrong number.

**Where it shows** (`LeadNumbers.vue`, `AddNumberDialog.vue`):

- *Lead page, Details card:* a **Numbers** list: each number with its **Main** tag, label, name and
  note, a *Not reachable* chip, a **Call** button for that number (MyOperator click-to-call when set
  up, otherwise the phone's `tel:` link), a WhatsApp link, and the **...** menu. Old and Wrong
  numbers are greyed and struck through under **Old numbers (n)**. An older TBO Smart, which sends no
  list, keeps the single Mobile line.
- *Today's calls:* the row shows the main number; the lead's page it opens has every number. The
  result is recorded against the number that was dialled (`number` on `record_call_outcome`).
- *Log call:* a **Number called** choice appears when the lead has several numbers in use.
- *Calls without a result:* the pending call remembers the number that was dialled
  (`pending_calls.start_call`'s `number`), and the result sheet sends it with the outcome.
- *Duplicates:* the Add number form and the lead form ask `find_duplicate_leads`, which now covers
  every number of every lead (`DuplicateLeadsNotice.vue` shows the matches); a phone match stops
  the save ([One lead per number](#one-lead-per-number)).

Hub endpoints: `add_lead_number`, `update_lead_number`, `remove_lead_number` (thin proxies; every
write clears the person's cached reads), and a `number` argument on `log_call` and
`record_call_outcome`. An ERP site without them answers "needs the latest TBO Smart".

## One lead per number

The same phone number never makes a second lead. Two leads with one number split the calls, the
notes and the follow-ups between two people, so the ERP site (TBO Smart, `lead-departments.md` §6
there) refuses it however the lead comes in: the hub, the mobile app, the desk, a Data Import, the
website form, the Lead Bank, prospecting or Meta lead ads. A number is the same when its last 10
digits are (`+91 98470 12345`, `098470-12345` and `9847012345` are one number), on any of a lead's
numbers, old and wrong ones too.

**What people see:**

- *New lead (hub):* typing a mobile number that a lead has shows that lead under the field
  ("This number is already on a lead: work that one instead") and the Create button is off. There
  is no Create anyway for a number; an email match still has it.
- *Add as contact (hub, 2026-12-14):* often it is another person at the same business, on the
  same number. Each phone match has **Add as contact**. It asks first (**Add as a contact?**,
  listing the name, number, email, company and remarks typed), then puts them on that lead as a
  note ("New contact: Ravi Menon", a line for each detail) and opens the lead. No lead is made.
  When the lead has no email and one was typed, **Also save … as the lead's email** (ticked)
  fills it; if the ERP site refuses that email the contact is still added and the toast says so.
  A note is the place because a lead keeps a number once (TBO Smart refuses "This lead already
  has …"), so there is no number row to put a second person's name on.
  The note is not shown in Activity (2026-12-15): `get_lead` takes every "New contact: …" note
  off the timeline (`add_contacts` / `read_contact_note` in `helpdesk/api/leads.py`) and sends it
  as `contacts` (`name, number, email, company, remarks, added_by, added_on`, newest first). The
  lead page shows them in a **Contacts** card under Numbers: name, a tap-to-call number, email,
  company, remarks and who added them when. The labels are read in English and in the author's
  language; a line without a label (remarks over several lines) goes on with the field above it.
  The ERP site still keeps them as notes, so its desk and TBO AI see them there.
- *Edit lead:* changing the Mobile to a number another lead has stops the save the same way. The
  lead's own number, even one it shares with an old duplicate, saves as before.
- *Add number:* a number another lead has is shown with that lead and Save is off.
- *A lead the person can't see:* nothing is listed before saving; the ERP site's refusal names
  the lead and its owner ("Possible duplicate of LD-… (Anil): it already has the number …, and a
  number belongs to one lead.").
- *Website form and Meta lead ads:* the enquiry goes on the lead that has the number (or email) as
  a note, and its owner (or the department's heads, when it has no owner) is notified. The Meta
  Lead Log says Duplicate and links that lead.
- *Meta lead ads through the hub* ([meta-lead-ads.md](meta-lead-ads.md)): the hub adds the form's
  answers as a note on the lead with the number (or email); its HD Meta Lead says Duplicate and
  names that lead.
- *Mobile app:* the 409 comes even with *Create anyway*, with `number_taken: 1` so the app can
  hide that button.

**Numbers many businesses share.** A lead portal (IndiaMART, JustDial) sometimes gives every
business it forwards the same virtual number. Such a number goes in TBO Smart Settings, section
*One lead per number*, field *Numbers many businesses share* (one per line, on the ERP site);
it may then be on any number of leads.

**Duplicates made before the rule** stay as they are and can still be edited; merge them
([Merge duplicate leads](#merge-duplicate-leads)). On 2026-11-13 ten numbers were on two leads
each, nine of them the same number typed differently (`+91…` and `0…`). One of them,
08047808605 on LD26101623 and LD26101628, looks like a portal's shared number: put it under
*Numbers many businesses share* rather than merging. Two pairs include a Closed – Won lead
(LD26101145 / LD26101210, LD26101020 / LD2610560): keep the won one.

**How it is built.** The ERP site is the rule (`refuse_taken_numbers` on Lead validate, so no path
can skip it); the hub only says it early. `LeadFormDialog.vue` and `AddNumberDialog.vue` check
with `find_duplicate_leads` before saving and stop on a `phone` match (`blockedByPhone`,
`numberTaken`); `create_lead` sends `allow_duplicate` only for an email match. Add as contact:
`DuplicateLeadsNotice.vue`'s `can-add-contact` (New lead with a phone match) emits
`add-contact`; `LeadFormDialog.vue` confirms and posts `helpdesk.api.leads.add_lead_contact`
(`lead, contact_name, number, email, company, remarks, fill_email` → `{email_filled}`), which
calls the ERP's `add_note` and, with `fill_email`, `update_lead` with the email. Tests:
`test_lead_numbers.py`. A refusal
mentioning "belongs to one lead" never turns into Create anyway.

## Merge duplicate leads

The same person sometimes comes in twice (two companies, one phone). A manager or the head of the
lead's department merges them into one; the ERP side moves everything
(`hub-leads-api.md` §2.26 in TBO Smart).

### How to use (managers and heads)

1. Open a lead. When another lead has the same email or number, a box says **This may be the same
   person as another lead**, with a **Merge** button next to it. (Not seeing it means no lead
   matches, or you are not a manager or head.)
   From the leads list: **Select leads**, tick exactly two, **Merge**.
2. The dialog shows both leads side by side. The one further along in the pipeline (else the
   older one) is ticked **Keep this one**; tap the other to keep that instead.
3. It says what moves, in words: "12 notes, 4 calls, 2 numbers will move to Ashraf." Check it,
   then **Merge into Ashraf**. The other lead is removed and cannot be brought back; if you were
   looking at it, the page opens the kept lead.

The kept lead's timeline records "Merged LD-… (Ashraf, Amana UAE) into this lead by <you>".
Numbers the kept lead lacks are added (never as the main number), empty fields are filled from
the merged lead, and nothing the kept lead already has is overwritten. Two leads of different
departments are merged by a manager only; the kept lead's department stays.

### How it is built

`LeadDuplicates.vue` (on `Lead.vue`, only while `lead.can_merge`) asks `find_duplicate_leads` for
the lead's email and up to three numbers and lists the matches with `DuplicateLeadsNotice.vue`
(its `can-merge` prop adds the Merge button). `MergeLeadsDialog.vue` reads `get_merge_preview`,
picks the lead to keep (further stage, else older), and posts `merge_leads`; the list's Select
mode opens the same dialog for two ticked leads. Hub tests: `helpdesk/tests/test_lead_merge.py`.

## Send mail to picked leads (2026-12-14)

A manager or Company Admin emails many leads at once from the list, from one of the hub's
own mail accounts. The Email Sent stage (step 5) needs the TBO Smart release that has it.

### How to use (managers)

1. On **Leads**, tick leads (the header box ticks every lead on the page; ticks on other
   pages are kept), then **Send mail** in the bar that shows the count. **Select all**, beside
   the list's count ("3,338 leads") on every tab (All, My leads, Call today, Follow-up,
   Called), picks every lead of the list under its tab, filters and search, on every page (up
   to 5,000, Export's limit; a longer list says to narrow it, and the button is off). A list on
   one page is picked from the page itself; a longer one is read from the server. The button
   then reads **All selected** and the bar **All N leads selected**. With the whole page ticked
   by hand, the bar also offers **Select all N leads**.
   The bar shows for any selection, one lead or all, and stays at the top of the screen while
   the list scrolls, so Send mail is in view after ticking a lead further down (the leads card
   is `overflow-clip`, not `overflow-hidden`, which would stop it sticking).
   A tick box sets the lead's pick from the value it reports and never flips it: frappe-ui's
   `Checkbox` (1.0.0-beta.24) emits `update:modelValue` twice per click (its `defineModel` and
   an explicit emit), so a flip picked the lead and let it go again, and the bar never showed.
2. Any picked lead without an email address is listed in a **Some leads have no email** popup
   (**No email to send to** when none has one). Each has an email box and **Save** (or Enter):
   the email is saved on the lead in ERPNext (`update_lead`, refused there as any edit would
   be) and the lead joins the mail; the list shows the new email too. **Continue with N** goes
   on with the leads that have one; when the last missing email is added it goes on by itself.
3. In **Send mail**: **From** lists every outgoing Email Account (your own, from your User
   Emails, first, then the default). **To** shows each lead's address as a chip; × takes one out
   of this mail only. **Cc** is copied on every email. **Template** fills the subject and the
   message from an Email Template; both stay editable (rich text).
4. **Send to N**. Each lead gets an email of their own, so no lead sees another's address.
   `{{ lead_name }}`, `{{ first_name }}` and `{{ company_name }}` (also written
   `{{ doc.lead_name }}`, as a desk template does) are filled in for each lead.
5. A **New Lead** that is mailed moves to the **Email Sent** stage (2026-12-19), so **Any stage →
   Email Sent** lists the leads mailed and not yet answered. A lead already further along
   (Contacted, a meeting, Proposal Sent…) keeps its stage. The ERP site makes the move when the
   email lands on the lead's timeline (`log_message_sent`, channel email; TBO Smart
   `lead-pipeline.md` §2), so it needs that TBO Smart release; the stage filter and the pill
   come from `get_options` and need nothing in the hub. A call afterwards moves an Email Sent lead
   on like a New Lead (Contacted, Not Responding, Follow-up Required).
   If the ERP site refuses to record an email (an older TBO Smart, a site not migrated, no
   access), the rest of the send goes on and each refusal is written to the hub's **Error Log**
   ("Lead email not recorded on the ERP site", with the lead); the lead then has neither the
   timeline entry nor Email Sent.

With no outgoing Email Account the dialog says to ask an admin for one, and Send is off.

### How it is built

`LeadEmailDialog.vue`, opened from the list's bulk bar. The list keeps the picked rows
(`pickedRows`, by name), not only their names, because a lead ticked on another page is no longer
in the page's data and the dialog needs its `email_id`. Its To chips and the no-email popup show
the first 50 and count the rest.

Select all is `helpdesk.api.leads.pick_all_leads`, which takes the list's own filters
(`EXPORT_PARAMS`) and reads every page through `list_leads` with `lead_export.collect`, as
Export does, so it holds exactly the list's leads and is refused above `MAX_ROWS` (5,000). It
answers only `name`, `lead_name`, `company_name` and `email_id` per lead. The picked leads also
reach Merge and Bulk edit as before.

The hub's `helpdesk/api/lead_email.py`:

- `get_lead_email_options` → `{senders, templates}`: enabled outgoing Email Accounts (`own`
  marks the person's) and Email Templates (`message` is `response_html` for an HTML template).
- `send_lead_email(recipients, sender, subject, message, cc)` → `{queued, skipped}`: checks
  everything, then queues `send_and_log` (queue `long`), which puts one `frappe.sendmail` per
  address into the Email Queue. A select-all send of thousands would hold the page otherwise.
  Leads without a valid address are skipped, a repeated address is sent once, and at most
  5,000 go in one send (as many as Select all picks). The sender must be an enabled outgoing
  account and every Cc address valid.
- Placeholders are a fixed list replaced by a regex, never rendered as Jinja: the text is the
  person's, and Jinja would run what they type. Values are HTML-escaped in the message.
- The same job puts each email on its lead's timeline (`log_message_sent`, channel `email`,
  the subject as filled in for that lead). The job is given the person
  (`call(acting_user=…)`), since a job has no request to read them from. A lead the ERP site
  refuses only misses the entry.

Both are for managers (`refuse_team`: not a BD, nor a Company Sales User), as the list's
tick boxes are. Hub tests: `helpdesk/tests/test_lead_email.py`.

## Find prospects

TBO sells mainly by phone. Managers and department heads find businesses by industry and district
(for example Resorts in Idukki) and drop them into a department's **unassigned pool**; the call
batches ([Today's calls](#todays-calls)) hand them out. The ERP site does everything (providers,
prices, the monthly spend cap, the search, the import, the duplicate check and reading each
business's own website); the hub only asks and shows. TBO Smart's `docs/prospecting.md` is the
spec.

**Who.** `get_options` carries `can_find_prospects` (System Manager, Sales Manager or a department
head, while TBO Smart Settings → Prospecting → Enable Find prospects is on) and `prospecting`
(providers with `available`, the default department, the largest run, the monthly cap and spend).
Everyone else gets neither: no button, and the page says it is not available. The ERP site
refuses the calls too.

**The page** `/leads/prospects` (button *Find prospects* in the Leads header, only with the flag).
One purpose, one primary action. On the left the search: Business type (the ERP site's `industry_groups`, by
group and searched by typing; an older ERP site gives one flat Industry list), State, District(s) (a multi
select from the ERP site's district lists, which include the Gulf cities in `prospecting.districts`, or
comma separated text without them; changing the state clears them), Provider (each
with its coverage, one that is switched off or has no key is listed as "not set up" and cannot be
used), Max results, Department and "Only businesses with a phone number". The primary action is
**Estimate**; it prices the run (nothing is searched or bought), shows the cost, the number of
businesses (OpenStreetMap: how many the map holds; a paid provider: "up to" the maximum) and the
coverage note, and the button becomes **Start run**. Changing any field drops the estimate. A paid
run over the monthly cap is refused with the ERP site's words. On the right the runs, newest first,
each with its status (icon and word), counts (found, new, duplicates) and cost; a running one
refreshes every 5 seconds. A run opens in a dialog: counts, the leads it created (each links to its
lead page and shows its Why call line, or "In the pool" while it has no owner), the log, and a link
to the Leads list filtered by the source `Prospecting – <provider>`.

**On the lead page.** A lead found by a run (or any lead whose website was read) shows **Why call**
above the AI suggestions: the one-line reason and four chips, each with an icon and words in both
states (Website / No website, Online booking / No online booking, WhatsApp / No WhatsApp, Hiring /
Not hiring). Neutral styling, no colour meaning. Nothing shows while the site was not read or could
not be read.

**Errors.** An older ERP site: the runs list is empty with "The ERP site can't find prospects yet";
estimate and start say "needs the latest TBO Smart". A refusal says only managers and department
heads can find prospects, or the ERP site's own reason.

## Outreach

Phase 2 of Find prospects (TBO Smart's `docs/prospecting.md` §10 and §11 is the spec): the AI
writes a first message for each lead of a prospect run, **a person reads, edits and approves it**,
and the replies are sorted by the ERP site. The hub proxies `tbo_smart.api.hub_outreach` through
`helpdesk/api/outreach.py` (`get_outbox`, `draft_outreach`, `update_outreach`,
`regenerate_outreach`, `approve_outreach`, `cancel_outreach`, `mark_outreach_sent`); the ERP site
holds the outbox, the daily cap, the send window and sends the email. The hub sends nothing.

**Who and when.** `get_options` carries `outreach` (TBO Smart Settings → Outreach → Enable
Outreach, off by default). While it is on, everyone who uses Leads gets the **Outreach** tab and
sees their own messages; a department head also sees the department's, a manager everyone's (the
ERP site decides). An older TBO Smart: the tab stays out; the endpoints answer "needs the latest
TBO Smart". The options are cached for ten minutes, so the tab can take that long to appear after
the switch is turned on.

**The tab** (`LeadsOutreach.vue`, `OutreachRow.vue`). One purpose: review and approve. A status
switch (Draft, Approved, Sent, Failed, Cancelled, each with its count; Draft first), today's email
count against the daily limit, and the sending hours when they are closed. Each row shows the
company, the status (icon and words, "Approved, waiting to go" for an email held for the window or
the limit), the lead's last reply class, the recipient, the owner (when other people's messages
show) and the subject or the start of the text; it opens to an editable subject and text with
**Approve** (the one primary action), **Save changes**, **Regenerate** and **Cancel message**, the
opt-out line the email will carry, and an error in words on a Failed message. Approving saves any
edit first. Select rows (Draft, Approved, Failed) to **Approve selected** or **Cancel selected**.
A WhatsApp row shows how it will go (the approved template with the lead's details filled in, or
the person's own words inside 24 hours of the lead's reply) and, once the WhatsApp inbox is set,
goes by itself after Approve (Sending on WhatsApp, Sent, Delivered, Read;
[whatsapp-outreach.md](whatsapp-outreach.md)). Without an inbox or a template an approved WhatsApp
row shows **Open WhatsApp** (the `wa.me` link with the text filled in) and **Mark sent**, which
the person presses after sending it by hand.
Results are told in words (sent, approved, a message that was held and why); approving an email
with no outgoing email account on the ERP site shows "Set up an outgoing email account first".
The list refreshes by itself while drafts are being written.

**Drafting.** In Find prospects, a Done run offers **Draft first messages** on its row and in its
dialog (only while Outreach is on): pick Email or WhatsApp, and the ERP site drafts in the
background, skipping and explaining the leads that unsubscribed, are lost, have no address, are
not the person's to edit or already have a first message. Nothing is sent. The ERP site writes the
message from the lead's website findings and Why call line, and throws away a draft that has a
number that is not in them.

**Replies.** The lead page's AI card shows the last reply's class (Interested, Question,
Objection, Not now, Not interested, Unsubscribe, Out of office, or New reply when the AI could
not sort it) with when it came and what the ERP site did about it. The Leads list has a
**Replied** filter (any of the classes, with counts) beside Last call; `list_leads` takes
`last_reply_class`, which is validated here and sent as a JSON list.

**WhatsApp on the lead page** (`LeadWhatsApp.vue`, backend `helpdesk/api/whatsapp.py`): the
conversation appears in the Timeline (“The lead, on WhatsApp”); a WhatsApp card has **Open in TBO
Chat** and a reply box that is enabled only within 24 hours of the lead's last message, otherwise
it says why and offers the approved template. The card is absent on an older TBO Smart. A lead's
WhatsApp reply is sorted like an email reply (the ERP site does it). Owner setup, the staff steps
and the decisions are in [whatsapp-outreach.md](whatsapp-outreach.md).

Tests: `helpdesk/tests/test_outreach.py` (the outbox read live as the person and never cached,
status filters, an older ERP site, the ERP site's refusals reaching the person, drafting posted
with its channel, the names checked before the ERP site is asked, edits trimmed, no leads access,
the reply-class filter).

## Commission

Commission is a percentage of the money **collected** on a project, per month, in progressive
slabs with a higher rate above a target. The ERP site holds the plans, the project set-ups and the
statements and works the money out from its customer receipts (TBO Smart's `docs/commission.md` is
the spec, `docs/hub-leads-api.md` section 2.18 the contract). The hub proxies
`tbo_smart.api.hub_commission` through `helpdesk/api/commission.py` (`get_commission`,
`generate_statements`, `approve_statement`, `mark_paid`, `get_commission_plans`,
`save_commission_plan`, `get_project_commission`, `save_project_commission`). Nothing is cached;
an older TBO Smart answers `available: false` (reads) or "needs the latest TBO Smart" (writes).

**Where it lives, and why.** A **Commission** tab on Leads, not a Scoreboard section. It needs a
month, a person-then-project drill-down and approval actions, and the Scoreboard is a live
activity count; the tab sits beside Business and the Daily report, which are the other
"report for a period" views, and it reads as one purpose: who earns what this month.

**The tab** (`LeadsCommission.vue`, `CommissionPayments.vue`). A month picker (this month and the
12 before) and, for managers, **Generate drafts** (the one primary action; approved statements are
left as they are and the toast says how many). Tiles: collected and commission (for a salesperson
"My collected" and "My commission", with the target reached and the slab), people, and, for managers,
**Unattributed**. One card per person: collected with an achievement bar against the target (the
percentage is always written; the bar turns green at 100%), the slab reached, commission and the
status (Draft, Approved, Paid, or "Not drafted"). A manager sees **Approve** on a Draft and **Mark
paid** on an Approved statement. A card opens to the projects (collected, share, commission), the
slab breakdown (each slab's part of the money, its rate, whether it was above target) and the
payments. An approved or paid statement is shown as approved and says so. What a person may see is
decided on the ERP site: a salesperson only themselves (their card opens by itself), a department
head their department, a manager everyone. **Unattributed** explains in words that it is money that
could not be followed to a project and a person (an advance not matched to an order or invoice, an
order with no project, a lead with no owner), lists the reasons with amounts and opens to the
payments. States: loading skeletons, an error with Try again (and a banner over stale figures), "needs
the latest TBO Smart", and an empty month that says what makes commission appear.

**Commission plans** (Settings → CRM, `CommissionPlans.vue`, `CommissionSlabs.vue`; System Manager and
managers). A plan has optional conditions (department, lead type, project type, person), a basis
(Project collected: each project's money through the slabs on its own, target per project; Collected
(all): the person's whole month once, target per person), a monthly target, an above-target rate and
slabs (from, to blank for no limit, rate). The dialog checks the slabs as you type and shows a live
example, "On Rs 3,00,000 collected: Rs X", with the slab pieces under it; the maths is the same as the
ERP site's (`previewCommission` in `commission.ts`), which has the last word on save. The plan whose
conditions all hold and match the most wins: person, then project type, lead type, department.

**Project page** (`ProjectCommission.vue`, a **Commission** tab for managers). Who earns on the
project with their shares (they must add up to 100), the plan (or "Match by rules") or the project's
own slabs, what was collected on the project so far and the commission credited in statements. With
no earners the owner of the lead behind each payment earns all of it. The project name defaults to
the hub project; type the ERP Project name when the invoices use another.

Tests: `helpdesk/tests/test_commission.py` (reads live as the person and never cached, filters
trimmed, an older ERP site hidden quietly, refusals, writes as POSTs, plan and project values sent as
JSON). The ERP site's own tests cover the maths, attribution and statements.

## Lead Bank (staff collect leads, referral commission)

Every active agent, whatever their team or wall, can add a lead from a photo and earns a referral
when it is won and paid. It is a separate path from Leads: `can_use_lead_bank` (Leads switched on in
Settings → CRM, and an active agent) opens only **Add a lead**, **My leads** and, for managers,
**Team**; it never opens the CRM, so designers, developers and the Digital team still do not see
Leads. Specs: [lead-bank.md](lead-bank.md) here, TBO Smart's `docs/lead-bank.md` and
`docs/commission.md` section 7, the contract `docs/hub-leads-api.md` section 2.21. The hub proxies
`tbo_smart.api.hub_lead_bank` through `helpdesk/api/lead_bank.py`, and reads the photos with its
own AI (`helpdesk/lead_bank.py`).

Referral shows in **Commission** like any other line: a statement line of kind Referral, labelled
"Referral: <lead>" in a person's projects, and the statement's `referral` is the part of its
commission that is referral. The rates, the cap and the department of each region are set in
Settings → CRM → **Referral (Lead Bank)** (`ReferralSettings.vue`), under the commission plans.

## Hub endpoints

`helpdesk/api/leads.py`, thin typed proxies (writes are POST only): `get_options`,
`list_leads`, `get_overview_page`, `get_overview`, `get_business_overview`, `get_lead_intake`, `get_proposal_money`, `get_lead`, `get_lead_ai`, `refresh_lead_ai`, `apply_ai_stage`,
`dismiss_ai_stage`, `draft_lead_message`, `log_message_sent`, `create_lead`, `update_lead`,
`set_stage`, `add_note`, `create_lead_customer`, `get_category_counts`, `add_industry`, `bulk_set_lead_category`, `find_duplicate_leads`, `get_stale_leads`, `get_lead_departments`, `save_lead_department`, `set_lead_department_active`, `add_lead_number`, `update_lead_number`, `remove_lead_number`, `get_merge_preview`, `merge_leads`, `click_to_call`, `refresh_call`, `call_recording`, `get_daily_report`, `log_call`, `get_lead_photos`, `upload_lead_photo`, `delete_lead_photo`, `lead_photo`, `get_lead_files`, `upload_lead_file`, `delete_lead_file`, `lead_file`. Find prospects has its own `helpdesk/api/prospects.py`: `estimate_prospect_run`, `start_prospect_run`, `get_prospect_runs`, `get_prospect_run`; Outreach has `helpdesk/api/outreach.py` (see [Outreach](#outreach)); Send mail has `helpdesk/api/lead_email.py`: `get_lead_email_options`, `send_lead_email`, and Select all `pick_all_leads` in `leads.py` (see [Send mail to picked leads](#send-mail-to-picked-leads-2026-12-14)). They check
`can_use_leads`, validate the view and page size, trim notes, and pass `acting_user`. The
client is `CRMClient.call` in `helpdesk/integrations/crm/client.py`; the call and error
mapping live in `helpdesk/integrations/crm/leads.py`. The API key and secret never reach the
browser.

### How the Overview loads

One request: `get_overview_page` reads the overview, the proposals and money, the intake and the
calling/quality analysis (`get_lead_analysis`, TBO Smart `hub-leads-api.md` §2.25) from the ERP
site one after another and answers `{overview, money, intake, analysis, errors}`. Money, intake
and analysis are optional: one that fails (or an ERP site too old to have it) leaves the overview
whole, with its message in `errors` for the section's own error state. Only a failed overview
fails the page. The list view asks `get_lead_intake` on its own; `get_overview`,
`get_proposal_money` and `get_lead_intake` stay as they were.

Why: the hub and the ERP site share one Frappe Cloud bench, so one gunicorn worker pool. Four
parallel hub requests each held a worker while waiting for the ERP site, which needed a worker
from the same pool: all of them waited and timed out after 20 s ("Couldn't reach the ERP
site"). One request at a time needs one worker at a time.

Reads are also kept in Redis (`frappe.cache`), per signed-in person, key
`hd_leads:<user>:<part>:<params>`: overview, money and intake for 60 s, `get_options` for
10 minutes. Only successful answers are kept (not an error, not "older ERP site"); the intake's
daily target is read live. The refresh button and "Try again" send `fresh=1`, which skips the
copy and renews it; on the list tabs Refresh also renews the Follow-up cards. Creating or updating a lead, moving its stage (by hand or the AI's suggestion), and
creating or sending a proposal clear the signed-in person's copies; other people's age out within
a minute. A department change also clears everyone's `get_options` copy, as it says who heads a
department: a new head gets the managers' screens at once, not after 10 minutes.

A list request starts only after the previous one is aborted (`leads.abort()`), so a slow answer
for an old tab or filter never lands over the new one; *Created by me* is sent only on the tabs
that show it (My leads, and every tab for a BD).

### Errors people see

| What happened | Message |
| --- | --- |
| No connection saved, or its key or secret missing (or a secret this site can't decrypt) | Leads aren't connected yet. Ask an admin to set up Settings → CRM. |
| ERP site unreachable or timed out | Couldn't reach the ERP site (host). Try again in a minute. |
| 401 | The ERP site refused the hub's API key. Ask an admin to check Settings → CRM. |
| 403 saying the person signed in is an integration user, as Administrator | Administrator can't work on leads on (host): the ERP site acts as the person signed in here, and Administrator holds every role there. Sign in with your own account. (Anyone else is told to have the Hub Integration role removed from their user there.) |
| 403 saying only the hub's integration user may act for someone else | The hub's API user (email, when the ERP site says who the key belongs to) on (host) isn't the site's integration user: it needs the role in TBO Smart Settings → Hub integration role there (blank: Hub Integration). Ask an admin to add the role that field names to that user. |
| 403, 404 or 417 saying the method isn't there or isn't whitelisted | Leads need the latest TBO Smart on the ERP site (host). |
| 403 saying the person has no sales role or isn't an enabled user, or a 403 with no message | You don't have a sales account on the ERP site yet. Ask an admin to give (email) the Sales User role on (host). |
| Any other 403 with a message (a refusal of the lead, e.g. "No permission for Lead …") | The ERP site's own message: the person has an account, just not that lead. |
| Any other 404 | That lead isn't on the ERP site any more, or you can't see it. |
| Other 4xx with a message | The ERP site's own message (e.g. a missing field, a stage it refuses); never its exception text. |
| 5xx saying a column or table is missing (the ERP site's code is newer than its database) | The ERP site (host) hasn't finished its last update: its database is missing a change. Ask an admin to run its migrate, then try again. |
| 5xx, or a 4xx with only an exception | The ERP site ran into a problem (status). Try again; if it keeps happening, tell an admin. |

Setup and reach problems are `LeadsUnavailableError`, the rest `LeadsError` (both
ValidationError, so the page shows the message with *Try again*). A method the ERP site's
TBO Smart doesn't have yet is `LeadsNotDeployedError` (a `LeadsUnavailableError`).

A connection's secret is read with `read_secret` (`integrations/crm/client.py`): one this site
can't decrypt (the site's encryption key changed, e.g. a copied database) reads as missing, and
Frappe's queued "Failed to decrypt key …" message is dropped, because the page showed it,
HTML and all, ahead of the hub's own message (2026-12-10).

**Newer parts on an older ERP site:** `get_lead_intake` and `get_proposal_money` go through
`call_if_deployed`, which answers `None` for `LeadsNotDeployedError` and drops the queued
message, so the endpoints return `{available: false}` and the page leaves the strip and
Proposals & money out without a toast. The list row's status chip simply
doesn't show without its fields. The hub can be deployed before TBO Smart.

## The pages

The salesperson's own **Dashboard** and the **Team dashboard** sit beside these pages, built from
the same reads: [sales-dashboard.md](sales-dashboard.md).

- **Overview** (the first tab, where `/helpdesk/leads` opens; `LeadsOverview.vue`): one calm
  page for the person's leads (their own, their team's or everyone's, as the ERP site's sales
  rules give them). Its job: see where the pipeline stands and what needs a person now.
  - **Period** (Today, Yesterday, This week, This month, This quarter, Custom with from and
    to dates) and, for
    a team lead or a manager, **Owner** ("My team" / "Everyone" or one person). Both are in
    the URL (`period`, `from`, `to`, `owner`).
  - **Header and tabs** (2026-11-14): on a report the page is titled for it ("Team overview",
    "Daily report", …, each with a one-line subtitle), the reports (Overview, Daily report,
    Outreach, Commission, Business) are the pills, and **Go to all leads →** opens the lists.
    On a list the lists are the pills and the reports are links beside them.
  - **Period card**: the period pills and Owner in one white card, with the range and whose
    leads on the right ("Fri, 14 Nov 2026 · everyone's leads · tap any number…").
  - **Pipeline progress** (one card, five numbered steps: New leads, Contacted, Meetings
    held, Proposals sent, Won; each opens its leads). Each step has a bar and its share of
    the step before ("9% of new leads"); New leads reads "Came in this period", Won adds its
    value. This replaces the old Funnel panel, which showed the same steps.
  - **Needs attention**: four cards, each with its icon and the next move under the number:
    Overdue follow-ups (red, "Call these first →"), Gone quiet (no touch for the ERP site's
    stale days, amber, "Re-engage →"), Hot leads ("Close them →"), Lost this period ("See
    why →", or "Nothing lost, nice"). A zero says so instead of asking for action.
  - **Two columns** below: on the left **Your plan for today** (the AI's rows, each with the
    lead, why it's there as a chip, its stage pill, an Open button and the AI's **Next step**
    in a box; the AI counts as tinted chips) and **Pipeline by stage**; on the right **New
    leads by person** (the intake strip's by-person card, Today / Yesterday), **Pipeline
    now** (open leads and win rate, with a link down to every stage) and **Why leads were
    lost**. The plan's button opens the lead rather than calling, because the plan rows
    carry no phone number.
  - **Pipeline by stage**: every open stage with its leads and their latest quotations'
    value, as neutral bars (Won and Lost only when they have leads). **Hot leads** (the six
    best, each opens the lead). **By owner** (new, contacted, meetings, proposals, won,
    open), **By segment** and **By source** (new, open, won).
  - **Every number opens its leads**: a tile, a stage, an owner's or a segment's number
    goes to the list with `metric` and the period (or a stage, owner, segment or source
    filter); the list shows what it was opened with ("Won, this month") and *Clear filters*
    drops it.
  - States: skeleton while loading, error with Try again, "Pick both dates" for an
    unfinished custom period, an empty line in each panel with nothing to show.
  - Colour: one brand accent (the selected period); green only for Won, red only for
    overdue, amber for gone quiet, each with its icon and label. No other colour.
  - **Proposals & money** (`LeadsMoney.vue`, under the two columns, read by its own
    `get_proposal_money` with the same period and owner): four tiles, *Proposals sent* (their
    value, how many; opens the Proposals sent list), *Won* (what was **invoiced** in the period,
    `totals.invoiced`, never the won value typed at Closed – Won; "—" from an older TBO Smart;
    with the leads won), *Advances received*
    in the period, and *Still to collect* (with what is overdue); a note when proposals went
    out without a price. **Expected by month**: overdue (red, with its icon), this month and
    the next five, later, and *On milestone* (splits without a date), as neutral bars with
    the amounts. **Payment splits**: each split still being collected, by due date (a button
    flips soonest / latest first): client (and owner, for a team view), the split's label and
    %, its sales order or quotation, due date or *On milestone*, status and amount (what is
    left, "of" the split when part came in). Status: *Received* (green, check), *Overdue*
    (red, calendar-x), *Due* within a week (blue, calendar-clock), *Upcoming* (gray). Eight
    rows, then *Show all*. Each row opens the lead. How the ERP site finds the splits and
    what came in is in TBO Smart's `hub-leads-api.md` §2.8: a sales order's schedule (paid
    in due order from its advances and invoices), else the latest sent or accepted
    quotation's, else the proposal's Payment Terms milestones as % of the total with no
    date. A failed read shows an inline error with *Try again*, never a toast.
  - Money is formatted by `money()` (`components/invoicing/invoices.ts`): rupees group the
    Indian way (₹1,55,000) whatever the browser's language, without paise in summaries.
  - **Calling performance** and **Lead quality** (`LeadsAnalysis.vue`, at the bottom, part of
    the same request; hidden while the ERP site is older than TBO Smart v1.25, an inline error
    with *Try again* if it fails). How to read it:
    - *Calling performance*, one row per person, most called first. **Given**: leads on their
      daily call lists in the period. **Called**: those they logged an answer for. **Done**:
      called out of given. **Reached**: the person at the other end picked up (Connected,
      Call back or Not interested). **Reach rate**: reached out of called. **Overdue**: left
      uncalled when their list ended (red when above 0). **Calls** and **Missed** are the call
      log (MyOperator and logged calls), **Talk time** the time on answered calls. A
      salesperson sees their own row, a team lead the team's, a manager everyone's.
    - *Lead quality*: the leads that *came in* during the period, grouped by Source, Industry,
      District, Department or Product (the buttons above the table; a grouping the ERP site
      lacks is not offered). **Called**, **Wrong number** and **Not interested** are shares of
      the leads; **Picked up** is the share of the called leads who answered; **Moved on** is
      how many reached a meeting, a proposal or a win; **Won** how many are won now.
      The line above the table names the group that picks up most and the one that picks up
      least, and marks them in the list; it appears only when at least two groups have 10 or
      more leads called, so a few calls never name a winner. Use it to decide where to spend
      calls: a source with a high Picked up and many Moved on is worth more of the list.
  - **Your plan for today** (with **AI runs leads** on the ERP site, TBO Smart Settings): the
    person's follow-ups due, Call today and hot leads, each with the AI's next step and its
    day; a manager who picks an owner sees theirs. Its header counts the open leads the AI
    read as high intent, unhappy, and with a stage move waiting for a person; each count
    opens those leads.
- **New leads taken** (`LeadIntakeStrip.vue`, under the tabs on every tab): the owner wants
  each salesperson to take a number of new leads a day (Settings → CRM → Leads → *Daily
  new-lead target per salesperson*, `daily_lead_target`, 0 = no target). Two halves, Today
  and Yesterday: the total new leads (mono) and a chip per salesperson in the person's view,
  "Shahana 7 / 10" (just the count without a target), most first; someone who took none
  shows 0. Only the **sales team** gets a chip
  (the hub's enabled users with the Sales Employee role, set in Settings → Agents →
  Department wall → Sales team; the ERP site lists everyone with a sales role, which is
  every agent here); nobody else is shown, whatever they took, and each day's total is the
  sum of the chips shown. With no sales team yet: "No new leads yet today", and managers
  also see "Pick your salespeople in Settings → Agents → Department wall → Sales team"
  (`team_empty` in the answer). The filter runs after the cached ERP read. Reaching the target is a green check and green count with "target met" for
  screen readers; short of it stays neutral (no red: it isn't a failure to shame). Leads
  copied in from the old CRM don't count. The total and every chip open the list of exactly
  those leads (`metric=intake`, `period=today|yesterday`, `owner`). Skeleton while loading;
  left out quietly when the ERP site is older or the read fails.
- **Leads** list (the other tabs, `desk/src/pages/leads/Leads.vue`): views All, Mine, Call
  today and Follow-up; search (debounced) and stage, owner, segment and **Created** filters
  (in the toolbar: Any created date, Created today, yesterday, this week, this month, or
  between two dates; it is the `new` metric with its period, every lead created then,
  imports included, so a BD sees the imported leads handed to them too; `intake`, which
  leaves imports out, stays for the intake strip's links and shows as a chip. It replaces a
  number the Overview opened the list with, and a `new` link for a period the select has no
  option for, such as a quarter, stays a chip); 20 a page with Previous and Next. View, search,
  filters and page are in the URL. Rows show the name, stage, **where the lead stands with
  the client** (one chip: the proposal's status, else the quotation's, with its value and how
  long ago it went, e.g. "Proposal sent · ₹1,55,000 · 3 days ago", "Viewed 2× · …";
  Accepted green, Declined, Rejected and Expired red, everything else gray, always as words),
  company, segment, mobile or email, the next follow-up (red with an icon once it's past),
  the owner and the score; on a phone they wrap into two-line cards. States:
  loading skeleton, error with Try again, "No leads match" when filtered to nothing, "No
  leads yet" on first use.
- **New lead** (`LeadFormDialog.vue`, the one primary action on the list): contact name
  and mobile (required for a new lead), company, email (optional since 2026-12-14, the
  owner's ask), source, segment, territory, industry, owner (defaults
  to you on the ERP site), next follow-up and remarks. Opens the new lead when it's created.
  Remarks aren't a lead field: the ERP site's `create_lead` takes only the `data` keys above,
  so the dialog saves them with `add_note` once the lead exists (they're the first entry on
  its timeline). If that note fails the lead stays created, a warning says so, and the
  remarks are kept per person and lead (`keepUnsavedNote` in `leads.ts`): in `localStorage`
  under `hd-lead-unsaved-note:<user>:<lead>`, and in memory as well so blocked or full
  storage still hands them over (the warning then says a reload would lose them). The lead's
  page opens with them in its note box, and they stay through reloads until a note sent from
  them (edited or not) is added; a fresh note typed after clearing the box leaves them
  stored. Logout clears them (`stores/auth.ts`), so the next person on a shared browser
  never sees them, and a failure landing after logout began stores nothing. A save (or its
  duplicate check) that finishes after the dialog was closed and opened again keeps those
  remarks but leaves the reopened form alone, and a note added on the lead page clears the
  box only if it's still that lead and the text wasn't changed meanwhile. Edit lead has no
  Remarks; the lead page's note composer does that.
- **Lead** (`/helpdesk/leads/<name>`, `Lead.vue`): details, *Move stage* (the primary
  action; only `allowed_stages`, with a note some stages require), *Edit* (the same dialog, sending
  only changed fields), a note composer and the timeline, and the quotations read-only
  (`LeadQuotations.vue`). The lead's **source** (where it came from: Website, Phone call,
  Staff referral, Prospecting – <provider>, Meta Lead Ads, or the one picked on the form)
  shows in the header line after the ID, department and product, and always in Details,
  where an empty one reads *Not set* so it can be filled in with Edit.
- **Billing** on the lead page (`LeadBilling.vue`, full width under Documents, 2026-12-21):
  the lead's money, all time, read with the lead (`billing`, TBO Smart `hub-leads-api.md`
  §2.8.1); hidden while the lead has no quotation, Sales Order or invoice, on an older TBO
  Smart, and on the hub's saved copy. Four figures: **Quoted** (its latest quotations' total;
  under it the order's value, or *No order yet*), **Invoiced** (with how many invoices),
  **Received** (advances and invoice payments) and **Outstanding** (owed on the invoices; the
  overdue part in red with an icon, else *Nothing overdue*). A bar against the order's value
  (else the quotation's) splits it into received (success), invoiced and not paid (info),
  overdue (danger) and still to invoice (gray), each named with its amount in the key. Then
  each invoice: its number, posting and due date, ERPNext's status (`statusLook`), amount and
  what is still owed. A click on an invoice opens its details (`LeadInvoiceDialog.vue`, read
  with the lead, no extra request): the customer, the amount, received and outstanding (or
  overdue), what was billed (its lines on the lead's orders, net, then taxes and the invoice
  total; an invoice that also bills other orders says how much of it is the lead's) and the
  payments received (date, mode, Payment Entry, reference, and whether it was an advance set
  against the invoice), with **Open on the ERP site** for the desk form. Invoices belong to the lead through its Sales
  Orders, and an invoice made by hand (no Sales Order) when it is to the lead's deal or to the
  customer made from the lead (*From Lead* on the ERP's customer; TBO Smart v1.46, 2026-12-21,
  after Roxy Zaks' invoice was typed in straight to a customer and showed nowhere). ERPNext
  keeps no link from an invoice to a quotation, so an invoice found none of these ways doesn't
  show: link its customer to the lead. The month's invoiced total also counts towards an *Invoiced value*
  sales target (docs/sales-targets.md).
- **AI suggests** on the lead page (`LeadAISuggests.vue`, its own component under Details):
  - the AI's summary, sentiment and intent (badges with icons; an unhappy customer amber),
    the phrases that show it, and the **next step** with its channel and day (already the
    follow-up when nothing else was planned);
  - a **stage to move to** with its reason: *Move to …* (a person's click; the ERP site
    records them; a stage that needs a note opens the Move stage dialog) or *Dismiss*. The AI never suggests Won or Lost;
  - a **message to send**: the stored draft, or *Draft a message* (WhatsApp or Email). The
    person edits it, *Open in WhatsApp* / *Open in mail* opens their own app with the text,
    they press Send there, then *I sent it* logs it on the lead. **Nothing is sent from the
    hub or the ERP site;**
  - *Read the lead again* (once a minute), and when the lead changed since the last read the
    header says so;
  - **Lead health** (Healthy / Watch / At risk with the reasons) and **Maybe the same
    customer** (other leads with the same phone, email or company), which work with AI runs
    leads off too (the block is then titled *Lead health*).
  - States: loading lines, an error with Try again, "hasn't read this one yet" with *Read it
    now*, and a note when no AI provider is set up.
- **Call** (MyOperator, when `can_call`): a button in the lead's header (on a phone, Call and
  Edit show as icons, named by their `label`) and a phone button on each list row with a mobile
  (outside the row's link; all of them wait while one call is being placed). It toasts "MyOperator is calling your
  phone…", or the ERP site's reason (not set up, no number, MyOperator refused).
- **Calls on the timeline**: a MyOperator call shows "Incoming call" / "Outgoing call" with its
  talk time (mono), or "Missed call" / "Unanswered call" in red with the phone-missed icon; the
  direction is its icon. A recording plays in an audio player (`preload="none"`), streamed by
  `call_recording`. The AI summary is a collapsed `<details>` (its first line, "TBO AI"),
  opening to what was discussed, interest, intent, concerns, the next step and its day, and
  the language (`LeadCallEntry.vue`).
- **Settings → Telephony → MyOperator** (`MyOperatorSettings.vue`; the Telephony page opens
  on it when the telephony app isn't installed): the switch, company ID, IVR and caller ID,
  the three keys (`SecretField`: saved ones are never shown), *Test connection* (lists
  MyOperator's users, used to pick each person's MyOperator user), the **webhook URL with a
  copy button, the header and the events** to paste into MyOperator, *Make a new secret*
  (asks first; the new secret shows once, with Copy), the people mapping, unknown callers,
  recordings (days kept, the recording notice for the IVR greeting under the DPDP Act) and
  the AI call summary.
- **Place and Photos** (needs TBO Smart's hub leads API v1.11, `hub-leads-api.md` §2.11; both
  cards stay out while the ERP site is older: no `place` on `get_lead`, and `get_lead_photos`
  answers `available: false` through `call_if_deployed`), under Details in the left column, for
  a BD who is about to visit:
  - **Place** (`LeadPlace.vue`): the location note, **Get directions** (Google Maps
    `dir/?api=1&destination=<lat,lng>`, which opens the Maps app on a phone; only with a pin),
    **Open in Maps** (the pasted map link, when there is no pin), **Google profile** (opens the
    client's Business Profile), and **Show map** (Google's key-free embed
    `maps?q=<lat,lng>&output=embed`, loaded only when asked, to spare mobile data). The
    coordinates show in mono. Empty: a line saying what to add and an *Add place* button (read
    only: "No place has been saved"). *Edit* (anyone who can write the lead) saves through
    `update_lead` with the links, the pin and the note; **Use my current location** asks the
    browser for one fix (needs https and permission) and says plainly when it is denied, can't
    be found, times out or isn't supported; a long Google Maps link fills the pin when it is
    empty. Latitude and longitude go together and are range-checked before they are sent; the
    ERP site checks the links are Google's.
  - **Photos** (`LeadPhotos.vue`): a grid of thumbnails (square, lazy), **Take photo** (camera
    on a phone: `accept="image/*" capture="environment"`) and **Add photos** (several, from the
    gallery). Chosen pictures open a dialog with previews and one optional caption for them;
    each is scaled to 2000 px as a JPEG in the browser (so a phone upload is quick, HEIC works
    where the browser decodes it, and the GPS in EXIF is dropped) and uploaded one at a time with
    a status line per file, a named error for a refused one and a toast when done. At most 20
    per lead (the buttons disable, with the reason). Tapping a thumbnail opens the shared
    `MediaLightbox` (arrow keys, buttons and a swipe, Esc to close); *Remove* asks once. The
    ERP site lets only the uploader, the lead's owner or a manager delete and says so.
  - The images are private on the ERP site. The browser loads them from
    `helpdesk.api.leads.lead_photo?lead=&file=&thumb=`, which streams the ERP bytes as the signed-in
    person (only PNG, JPEG or WebP are passed on, `Content-Disposition: inline`) and, through the
    `after_request` hook `cache_lead_photo`, `Cache-Control: private, max-age=3600`.
- **Attachments** (`LeadAttachments.vue`; needs TBO Smart's hub leads API v1.33,
  `hub-leads-api.md` §2.34; the card stays out while the ERP site is older: `get_lead_files`
  answers `available: false` through `call_if_deployed`), under Photos on every lead (it doesn't
  wait for a place): the requirement sheet, a quotation the client sent, a visiting card.
  - A list, newest first: an icon by type, the file name (opens it in a new tab), size, who added
    it and when. Every file on the ERP Lead but its photos is listed, so a file attached on the
    desk form shows here too.
  - **Attach** (anyone who can write the lead) takes several files: PDF, Word, Excel, PowerPoint,
    OpenDocument, CSV, text, PNG/JPEG/WebP or ZIP, at most 10 MB each and 50 per lead. Others are
    left out by name before anything is sent; the rest upload one at a time (base64, as they are)
    with a status line per file, a named error for a refused one and a toast when done.
  - The trash button shows only where `can_delete` is true (who added it, the lead's owner or a
    manager); it asks in place (*Delete* / *Keep*).
  - The files are private on the ERP site. The browser opens them through
    `helpdesk.api.leads.lead_file?lead=&file=&filename=`, which streams the ERP bytes as the
    signed-in person. Only PDFs and PNG/JPEG/WebP open in the browser (`inline`); anything else,
    including an HTML or SVG file attached on the desk, is sent as `application/octet-stream`
    to save (`attachment`), so it never runs as a hub page. `filename` is only the saved name
    and is cleaned of path and control characters.
- The pickers' options (`get_options`) are fetched once per session (`leadOptions` in
  `desk/src/pages/leads/leads.ts`).
- Sidebar: *Leads* in Workspace (teal group), shown when `can_use_leads`.

## Lead categories (industry, state, district, organisation size)

Each lead says what kind of client it is, so the list can be filtered and counted by it.
The four fields are ERPNext's own (`industry`, `state`, `no_of_employees`) plus TBO's
`tbo_district`; the hub's names are `industry`, `state`, `district`, `org_size`. The contract
is TBO Smart's `hub-leads-api.md` §2.14.

- **Lead form** (`LeadCategoryFields.vue`, inside `LeadFormDialog.vue`): Industry and State
  are searchable lists. A manager who types an industry that isn't there gets "Add as a new
  industry" (`add_industry`; the ERP site refuses anyone else). District is a combobox that
  accepts any text: with State Kerala it suggests the 14 districts, with another state the
  districts leads there already use, with no state all of those. Organisation size is
  ERPNext's employee band. The lead page's Details card shows all four.
- **Filters** (`LeadCategoryFilters.vue`, under the other filters): four multi-selects (any of
  the picked values; different fields all apply). They are in the URL as repeated keys
  (`?industry=Resorts&industry=Hotels…&state=Kerala`), clear with "Clear filters", and apply
  with every view and with an Overview number's list. Each value shows how many of the
  person's leads have it (`get_category_counts`, cached a minute; no counts on an older ERP
  site). District lists only the districts in use.
- **Rows** show "Industry · District" (the state when there is no district) after the segment.
- **Bulk set** (managers): the categories are part of [Bulk edit](#bulk-edit-2026-12-21).
- **Overview and dashboards are not filtered by category**: the ERP site builds their figures
  per owner and period (`hub-leads-api.md` §2.14). Opening a number's list and then filtering it
  by category works.
- Needs TBO Smart v1.14 on the ERP site; before that the pickers show empty lists and the
  filters send nothing it understands.

## Bulk edit (2026-12-21)

Managers (and a Company Admin, a Sales Manager on the ERP site) tick leads on the
list, or Select all of a list of up to 5,000, and press **Bulk edit** in the selection bar
(`LeadBulkEditDialog.vue`, in place of the earlier *Set category*). One form changes, on every
picked lead:

- **Lead:** Owner, Stage, Source, Segment, City, Next follow-up.
- **Category:** Industry, State, District, Organisation size, Product (as before).

A field left as it is changes nothing; *Clear* empties Source, Segment or a category. The owner
and the stage are never emptied, and the City box left empty is left as it is. Closed – Lost asks
*Why they were lost* (the ERP site's lost reason, required). Closed – Won and Proposal Sent are not
offered: each needs the lead's own proposal, so they are set from the lead.
A new next follow-up closes each lead's other open follow-ups and adds one for its owner on that
day.

**Assign to** (2026-12-29; `LeadAssignDialog.vue`), in the selection bar and in each row's menu, for
the same people, adds one person to those the leads are assigned to and tells them; the owner stays,
unlike [Assign leads](#assign-leads), which makes the person the owner. It is `bulk_update_leads`
with `assign_to`; a lead they already have is listed as left out. It stays out while an older TBO
Smart doesn't send `can_assign_leads`. To take a person off, use the lead on the ERP site.

`helpdesk.api.leads.bulk_update_leads` sends the leads to TBO Smart's `bulk_update_leads`
(`hub-leads-api.md` §2.14) at most 500 at a time, the most it writes in one call, and adds the
results up; before, Set category on more than 500 picked leads was refused. Categories alone go as
`bulk_set_lead_category`, so they work on an ERP site without Bulk edit yet; anything else there
says the ERP site needs the latest TBO Smart. The ERP site checks the values once (the owner as
Assign to allows, a known stage, source and segment) and then saves each lead on its own: one it
may not write, or whose own rules refuse the change, is rolled back and listed as left out with
the reason, and the rest still change. If a later batch fails, the earlier batches stay saved.

## Daily report

The Leads page's **Daily report** tab (next to Overview; `LeadsDailyReport.vue`,
`DailyReportCard.vue`, `TargetRing.vue`) is the Sales Manager's Daily Sales Performance
Report, read live from TBO Smart's `get_daily_report` (`tbo_smart.api.hub_leads`, tbo_smart#49).
It shows **only when the ERP site has it**: `get_options` answers `has_daily_report` (and
`can_log_call`) from one probe, kept ten minutes once it is there, and the tab is left out
without a message until then. The ERP site counts the day; **the hub holds the targets and
compares**. Every metric's exact definition (what a call, a fresh lead, a follow-up lead, a
positive lead, a new quotation and a new lead are) is in TBO Smart's `docs/hub-leads-api.md`
§2.5.1 and §2.7.

- **Endpoint** `helpdesk.api.leads.get_daily_report(date, owner, fresh)`: one hub request,
  one ERP call, kept per person for 60 s like the Overview's reads (`fresh=1` skips it). It
  answers `{available, date, week_from, currency, people, targets, working_days, team_text}`;
  each person also gets `pace`, `behind`, `on_track` and `text`. `available: false` for an
  older ERP site (nothing queued for a toast, not remembered). A salesperson gets only
  themselves, a Sales Manager everyone; an `owner` out of scope is the ERP site's refusal.
- **Targets** (Settings → CRM → Leads, `HD CRM Settings`): `daily_lead_target` 10 qualified
  new leads a day, `weekly_meeting_target` 10, `weekly_proposal_target` 5 and
  `weekly_follow_up_target` 40 (0 = no target). The week's lead goal is the day's target
  times the week's working days.
- **Pace**: each weekly target is pro-rated by the working days gone, Monday to the day
  (`working_day_checker` in `helpdesk/recurrence.py`: the weekly off, Saturdays off and the
  hub's holidays are not working days; Monday to Saturday otherwise), of the week's working
  days. A person is *On track* when each metric is at or above that share, else *Behind by
  N meetings* (rounded up), one chip per metric behind. Quiet colour only: warning, never red.
- **Who is listed**: the same sales-team rule as the New leads strip
  (`content_team.only_sales_team`): sales-team members only, plus the person picked
  (`owner`) and, for a non-manager, themselves. It also decides the team text and the 6 pm
  message. With no sales team the empty state tells managers where to pick one
  (`team_empty`).
- **Team view** (a manager, nobody picked): one row per salesperson: calls (and how many
  connected), fresh, follow-up, positive, quotations (count and value), new leads and the
  pace chips (the *This week* column is left out when every target is 0: nothing to measure
  against); a row opens that person's card. A salesperson, or anyone who picks a person,
  gets the **person card** in the owner's template order: header "Daily sales performance ·
  date · name"; Daily call performance (Total calls made, Fresh leads, Follow-up leads,
  Positive leads with names, New quotations with count, value and items, each opening the
  lead); New leads generated (total and a numbered list, each opening the lead); This week vs
  target (a ring per metric, with On track or Behind by N). The day (with previous and next
  day) and the person are in the URL (`date`, `person`). States: skeleton, error with Try
  again (a failed refresh keeps the last numbers), no salespeople in view.
- **Copy for WhatsApp** (and **Copy team report**) copies the plain text the hub writes
  (`helpdesk/daily_sales_report.py`, the same text the 6 pm message uses), with a
  fallback field when the browser refuses the clipboard. One person:

```
📊 DAILY SALES PERFORMANCE REPORT
📅 Date: 26 Oct 2026
👤 Employee Name: Shahana V K

📞 1. Daily Call Performance
• Total Calls Made: 32
• Fresh Leads: 8
• Follow-up Leads: 14
• Positive Leads: 3
• New Quotations: 2

🎯 2. New Leads Generated
• Total New Leads: 7
• Lead Names:
1. Asha Traders
2. ...
```

  An empty list is "—". The team text is one block per person, a line between them.
- **6 pm summary**: `helpdesk.daily_sales_report.run`, cron `0 18 * * *` (site time),
  behind *Send the Daily Sales Report at 6 pm* (`send_daily_sales_report`, on by default).
  On working days only, each enabled user with the Sales Manager or System Manager role who
  can use Leads gets **one message** with the team's day as they see it on the ERP site
  (chat when set up, else email, as the follow-up digest: `deliver_digest`). A manager the
  ERP site refuses is skipped, one failure doesn't stop the rest, and the whole run is
  silent while the ERP site is older. It reads the CRM connection's site, whoever the
  scheduler runs as; when that site is down or not set up, nobody gets a report and one Error
  Log says so ("Daily sales report not sent: ERP site unavailable").
- **Log call** (`LogCallDialog.vue`, `helpdesk.api.leads.log_call(lead, outcome, note,
  callback_at)`, POST): for calls made outside MyOperator. **Hidden on the lead page since
  2026-12-04** (the button and dialog are no longer mounted in `Lead.vue`; `LogCallDialog.vue` and
  the API are kept so it can be put back). The six outcomes are the ones Today's calls has
  (Connected, Not answered, Busy, Call back with a time, Not interested, Wrong number), each with its icon, and a line says
  what it does to the stage. The ERP site records an outgoing call as the signed-in person
  (which counts in the report), sets the lead's last call result and moves its stage (below).
  Shown only with `can_log_call`; the person's cached reads are cleared after it, and the
  lead page reloads. `No answer` and `Voicemail` are still accepted by the proxy and read as
  Not answered.

## Call outcomes: stages and the last call

Owner's problem: stages were only progress ones, so every call became "Contacted" plus a note
and positive and negative calls could not be told apart. TBO Smart now has the stages **Not
Responding** (called, not answered: call again), **Not Interested** and **Wrong Number** (both
lost, reason filled in), and keeps each lead's **last call result**
(`hub-leads-api.md` §2.16; the ERP site moves the stage, the hub only shows it).

- **Stage picker** (Move stage on the lead page) lists them from `get_options` like any stage.
  The dialog is wide, with the stages in three columns (two on a small tablet, one on a phone),
  so the whole list, the note and the button fit without a long scroll.
  The call stages carry an icon next to the label and the colour the ERP site gives them
  (`stageTone`/`stageIcon` in `leads.ts`): Not Responding warning, Not Interested danger, Wrong
  Number neutral. Setting Not Interested or Wrong Number needs no reason.
- **Last call chip** (`lastCall` in `leads.ts`): "Not answered · 2d ago" on each list row and in
  the lead page's Details header, with the outcome's icon (`OUTCOME_LOOK` in `callBatches.ts`,
  shared with Today's calls). Colour only where it means something: Connected success, Not
  answered and Busy warning, Call back info, Not interested danger, Wrong number neutral. A lead
  never called shows none.
- **Last call filter** (`LeadCategoryFilters.vue`): a fifth multi-select next to the categories,
  any of the picked outcomes, kept in the URL (`?last_call_result=Busy&last_call_result=…`),
  cleared with "Clear filters", with each outcome's count from `get_category_counts`. It is
  left out until the ERP site has it.
- Needs the TBO Smart release with §2.16. Before it the stages, chips and filter simply do not
  appear.
- **Colour**: this tab is colourful on the owner's request, an exception recorded in
  [ui-guidelines.md](ui-guidelines.md) §8.

## Business (management only)

The Leads page's **Business** tab (`LeadsBusiness.vue`, `business/`) is the owner's meeting
view: how many clients are in the pipeline and what they are worth, proposals given,
onboardings (clients won, projects started) and the revenue that came in. It is company-wide,
not the signed-in person's sales scope, and it can be taken to a meeting.

**Who can see it, and how to grant it.** One place decides: the ERP site. A person sees the tab
and gets the figures when they are a **System Manager** or have the **TBO Management** role
there (created by TBO Smart's migrate; it is given to nobody). To grant it, add the role to the
person's user on the ERP site (User → Roles). The hub keeps no list of its own. The tab shows
when `get_options` answers `can_view_business` (kept up to 10 minutes per person, so a new
grant may need a refresh); the figures are checked again on every read, so a link or API call by
anyone else is refused (403: "Only management can see the Business overview"), and a role taken
away stops the figures within the 60-second cache. The person still has to be a hub user who
can open Leads (System Manager, Agent Manager, or an active agent in the Leads teams).

`helpdesk.api.leads.get_business_overview(period, from_date, to_date, department, include_profit,
fresh)` proxies TBO Smart's `get_business_overview` (hub-leads-api.md §2.11 in the tbo_smart repo),
through `call_if_deployed` (an older ERP site answers `available: false` and the page says so),
cached per person for 60 seconds, `fresh=1` skips it. Periods: this month, last month, this
quarter, this FY (from 1 April) and custom (at most two years); the hub works the dates out.

**The page:** a period picker, a department filter (shown when the ERP site has departments),
a Show profit switch, then a headline row (clients in pipeline, pipeline value, proposals sent,
onboarded, revenue invoiced, collected, outstanding, each saying whether it is the period or
now), revenue by month, the funnel, pipeline by stage, proposals and onboarding facts, the last six
months, top clients, profit (when asked and available) and a department table. Charts are plain
SVG (`BusinessBars`) and bar rows (`BusinessRows`); no chart library is added. The pipeline value is
the open clients' latest quotations, **unweighted** (lead stages have no probability) and says so.
Outstanding is what customers owe today, not the period's.

**Downloads:** *Download data (CSV)* writes the page's numbers as rows (section, item, count, amount,
note) with a byte-order mark for Excel. *Download as slides (PDF)* prints `BusinessSlides.vue`: a
title slide (logo, "Sales & Business overview", period, generated date) and six 16:9 landscape slides
(headline numbers, pipeline and funnel, proposals and onboarding, revenue, last six months,
departments and clients) in fixed light colours, through the browser's Save as PDF. The slides sit on
`<body>` and add their `@page { size: 297mm 167mm }` rule only while the tab is open, so printing any
other page is unchanged; turn "Background graphics" on in the print dialog for the bars.

## Proposals

The Lead page's **Proposals** section, the proposal builder and Settings → Rates and proposals
are specified in [proposals.md](proposals.md).

## Content and Digital Marketing leads

A lead whose `tbo_lead_type` is Content / Digital Marketing runs a different chain on the ERP
site: a **6-month strategy proposal** → the client accepts → the **credentials handover** →
the content calendar → the project and team. When the ERP site's next action is
`create_project` for such a proposal (`next.source_type == "Proposal"`), the lead's documents
strip calls `helpdesk.api.proposals.create_project_from_proposal(proposal)`; plans keep
`create_project_from_plan`. Both share `ensure_project`.

- The project is in the **Digital** department (looked up by name; none when it is missing or
  inactive), has the project type **Content Calendar** (so the client's posts find it, see
  [content-calendar.md](content-calendar.md#which-project-the-tasks-go-to)), the proposal's
  dates and client, and the deliverables summary as its notes.
- It carries `custom_crm_lead` and the new `custom_crm_proposal` (protected like the plan
  link), and the ERP site is told with `hub_proposals.link_project(lead, project, proposal,
  url)`. A second call finds the project already made.
- **Assumed ERP contract** (not final): `hub_proposals.get_accepted_proposal(name)` answers
  `proposal, lead, customer, tbo_lead_type, tbo_department, start, end, project_name,
  deliverables, hub_project`. It is read in one function, `proposals.accepted_proposal`, through
  `call_if_deployed`: an older ERP site gets a plain "needs the latest TBO Smart" message.
- The project's **Credentials** tab holds the client's logins and the hand-back when the client
  leaves: [client-credentials.md](client-credentials.md).

## Tests

`helpdesk/tests/test_bd_view.py`: who is a BD (a manager, a head, an admin and a support agent
are not), *All* turned into *My leads*, the team screens refused, the calling-for switch and
queue passed through, and the calls without a result (remembered once per lead, per person, cleared
by a result from Today's calls or Log call, kept when the result fails, dismissed only with a
listed reason, forgotten after 3 days, capped at 50). Helpers `bd_options` and
`clear_pending_calls` in `test_utils.py`.
`helpdesk/tests/test_lead_numbers.py`: a number posted as the signed-in person with trimmed details, a
blank number refused, a write clearing the cached reads, removal refused for non-managers, an older
ERP site, the dialled `number` passed with `log_call` and `record_call_outcome` (none for the main
number), and a pending call remembering it. Helper `lead_number` in `test_utils.py`.
`helpdesk/tests/test_lead_bank.py` (the Lead Bank, see [lead-bank.md](lead-bank.md)).
`helpdesk/tests/test_leads.py` with `test_utils.FakeCRM` (`lead_answers`, `lead_calls`,
`lead_error`) and `test_utils.enable_leads`: off by default, `acting_user` on every call,
writes posted, view and page size checked, teams and inactive agents gated, and each error
mapped; the Overview's period checks and the metric with its period passed to the list; today and
yesterday sent as one-day custom ranges; the intake with the daily target (a negative one is
none); the money read for the period and owner; an older ERP site hides both quietly (no
message queued) while other errors still show; the
AI calls are the signed-in person's (POST for every change) and the channels checked.
The one-request Overview page (all parts, money or intake failing alone, cache hit, `fresh`,
per-person cache, a write clearing it) is tested there too.
`helpdesk/tests/test_lead_categories.py`: the filters (and the last call result, checked) sent as JSON lists (none when empty), a lead
saved with its categories, the counts (empty on an older ERP site), `add_industry` and
`bulk_set_lead_category` proxied as the person, a refusal naming who may, empty picks refused;
Bulk edit (`bulk_update_leads`): the fields sent as given and duplicates dropped, categories alone
sent as `bulk_set_lead_category`, more than 500 leads sent in batches with the results added up,
empty picks refused.
Products: `test_lead_categories.py` (the product filter sent as a JSON list, a lead saved with its
product, the options' products, bulk set with a product and its refusal naming the head),
`test_leads.py` (products and the campaign product saved as given, `previous_name` for a
rename), `test_call_batches.py` (`product`, `intro_line`, `calling_for` and `campaign_product`
reach the person) and `test_whatsapp_outreach.py` (a template naming the product and its intro,
and the lead page's facts).
`helpdesk/tests/test_lead_email.py`: the From and template choices (own account first), one email
per lead with placeholders filled and escaped, leads without an address skipped and a repeat sent
once, a non-outgoing sender and a wrong Cc refused, placeholders never run as Jinja, and the
timeline entries posted as the sender (a refusal not stopping the rest), and Select all reading
every page with the list's filters. Helpers
`make_email_template` and `lead_mail_recipient` in `test_utils.py`.
`helpdesk/tests/test_lead_place.py`: the photo list (and the card staying out on an older ERP
site), an upload passed on with a trimmed caption, an empty or oversize upload kept at the hub,
the ERP site's refusal reaching the person, delete, the image streamed (and only image types),
no access without leads, and the private cache header.
`helpdesk/tests/test_lead_files.py`: the file list (and the card staying out on an older ERP site),
an upload passed on, an empty or oversize upload kept at the hub, the ERP site's refusal reaching
the person, delete, no access without leads, PDFs and pictures opened inline and anything else
(HTML, SVG, Office files) only saved as bytes, and the saved name cleaned.
`helpdesk/tests/test_stale_leads.py`: wave 1: the duplicate check proxied as the person (and skipped
quietly on an older ERP site), `allow_duplicate` sent only when confirmed, the quiet leads kept
per department threshold and cached per person, and the follow-up rule (owner at L0, heads at
twice the days, one notice per person and lead, off switch, older ERP site and ERP errors add
nothing).
`helpdesk/tests/test_leads_business.py`: the period dates, the proxy as the signed-in person,
the 60-second per-person cache (and `fresh`), a refusal from the ERP site shown and never kept, an
older ERP site, and the tab flag passed through `get_options`.
`helpdesk/tests/test_sales_wall.py`: a Sales Employee outside the Leads teams lists, opens,
creates, moves and notes a lead as themselves.
`helpdesk/tests/test_daily_sales_report.py`: the report proxied as the person, targets and
pace (pro-rated by working days, zero targets left out), the exact WhatsApp text, the cache
(`fresh`, another day, a logged call clearing it), an older ERP site hiding it quietly,
`log_call` (the six outcomes and `callback_at`, a call back needing its time), and the 6 pm job (one message per manager, not on a day off, not when the setting
is off, silent on an older ERP site, a refused manager skipped).
`helpdesk/tests/test_call_batches.py`: the queue read live as the person (never cached; an older
ERP site and a department without batches told apart), an outcome posted with a trimmed note, a
made-up outcome and a call back without a future time refused before the ERP site is asked, the ERP
site's reason reaching the person, the next batch's reason passed on, the manager report, and the
6 pm message's batches section (and its absence on an older ERP site), and the call plans (read
as the manager, an older ERP site, a refusal as `LeadsForbiddenError`, a plan sent with its people,
trimmed product and sizes, clearing, no people refused before the ERP site is asked).
`helpdesk/tests/test_lead_calls.py`: Call posted as the signed-in person to TBO Smart's
telephony API, the recording streamed (audio only) and a refusal refused, the MyOperator
settings for admins only and proxied.
`helpdesk/tests/test_lead_calls.py` also covers the call box's `get_call_status` and `get_incoming_call` proxies (as the signed-in person, a refusal refused here too).
`helpdesk/tests/test_outreach.py`: see [Outreach](#outreach).
`helpdesk/tests/test_whatsapp_outreach.py`: see [whatsapp-outreach.md](whatsapp-outreach.md).
`helpdesk/tests/test_prospects.py`: an estimate and a start proxied as the person (POST, the values as a set of fields), the runs read live, a refusal naming who may, an older ERP site (the list hides quietly, estimate and start say so), and no access without leads.
