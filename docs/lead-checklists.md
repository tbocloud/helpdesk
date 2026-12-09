# Lead discovery checklists

Status: implemented 2026-12-03. This document is the source of truth for the feature and
changes with it.

At a lead's first meeting the salesperson goes through a requirement checklist with the
client: the **ERPNext** checklist for an ERP lead, the **Digital Marketing** checklist for a
content / digital marketing lead, both for a lead buying both. They write the client's answer
against each item (nothing is ticked by hand: an item is covered once something is written in
it), add rows for what the list doesn't have, write the meeting's own notes, save it on the lead, and
download it as a PDF. What one meeting doesn't finish is **carried to the next**: at the 2nd
meeting the items still to go through come first, and the ones the 1st meeting covered sit
below them marked "1st meeting"; the 3rd meeting the same. Every saved checklist is listed on
**Leads → Checklists**.

## Lead types

A lead's type (`tbo_lead_type`, kept on the ERP site) decides which checklists it gets:

| Lead type | Checklists |
| --- | --- |
| ERP / Software | ERPNext |
| Content / Digital Marketing | Digital Marketing |
| ERP + Digital Marketing | ERPNext and Digital Marketing |
| none (or one the hub doesn't know) | both, to pick from |

- **ERP + Digital Marketing** is new (2026-12-03) and needs TBO Smart's
  `feat/lead-type-erp-and-digital` change on the ERP site: `LEAD_TYPES` gains it, and so do
  the Select options of TBO Lead Department and TBO Commission Plan and the Lead's
  `tbo_lead_type` custom field (rebuilt on migrate). Such a lead goes through the ERP /
  Software document chain. Until that is deployed the ERP site doesn't offer the type and
  refuses it.
- **The lead form** (New lead / Edit lead) has a **Lead type** picker after Department, shown
  when the ERP site sends `lead_types` (`get_options`). Picking a department sets it to the
  department's type; the person may change it. It is sent as `tbo_lead_type`, which TBO Smart's
  `create_lead` / `update_lead` already take. A type the ERP site no longer lists stays on the
  lead until changed.
- **Settings → CRM → Lead departments** lists the types from the ERP site too
  (`leadTypes()` in `leads.ts`, falling back to the first two on an older TBO Smart).

## The checklists (`helpdesk/lead_checklists.py`)

Both are defined in code, transcribed from the team's printed forms
(`ERPNext_Client_Requirement_Checklist_with_Notes.pdf`, 14 sections, now 12, and
`Digital_Marketing_Client_Requirement_Checklist.pdf`, 14 sections). A checklist is sections;
a section has a title, an optional `intro` and `notice` (the DM checklist's security
reminder), and parts:

- `fields`: labelled answers, one line or `multiline` (the "notes" blocks);
- `checks`: items each with its notes, covered once the notes are written; plus rows the
  salesperson adds (a topic and notes, up to 30), kept under the part's `id`
  (`<first item>_more`), empty ones dropped;
- `picks`: boxes ticked by hand, side by side in the dialog; with `notes` (ERP modules,
  customization & integration requirements) each box ticked is listed below the boxes with
  a notes field, kept only while it is ticked;
- `yesno`: Yes / No questions; one with a `detail` label asks for it on a Yes (the website's
  URL, the LinkedIn page, the social media links) and keeps it only then; one with an
  `attach` label (the brochure, "Attach the brochure or company profile") offers a file on a
  Yes and keeps it only then. Covered once answered;
- `table`: rows of columns. Fixed `rows` (platforms, accounts) have their label as the
  first column; an open table (branches, stakeholders, action tracker) keeps the rows written
  in, up to 30, and starts in the dialog with one empty row; `blank_rows` is how many empty
  rows the printed blank form has. A `wide` column (stakeholder notes, the action trackers'
  status / notes) goes below the others in the dialog, each row then a card. `ticks` says whether a row is tracked as covered (once
  something is written in it), with a box on the paper.

Changes from the printed forms (2026-12-05, asked by the sales team): ERPNext drops
"Registered company name"; **Website, online presence & company materials** is four Yes / No
questions (website + URL, LinkedIn page + link, social media + links, brochure + its file,
added 2026-12-07); **Primary
contact & key stakeholders** is an open table with a **Contact role** column; **Existing
system & business challenges** is four fields: current operations, existing software,
business challenges and notes; **ERP modules required** (Point of Sale (POS) added
2026-12-07, before "Other modules") and **Customization & integration requirements** are tick boxes
side by side, each option ticked getting notes;
**Department-wise requirements** and **Documents / information to request** are gone, and
so are "Top priority 1–3" and "Budget discussed"; stakeholders and the action trackers have
their notes below each row.

Item ids are unique within a checklist and key the saved answers; renaming one drops what was
saved under it on the next save. To change a checklist, edit its definition; to add a new kind
of lead, add the type in TBO Smart and its checklists in `FOR_LEAD_TYPE`. A checklist with no
sections is offered as "not added yet" and can't be saved or downloaded.

## Where it opens

- **The lead page:** a **Checklist** button in the header (at the latest meeting it was filled
  in at). Moving the lead to **First / Second / Third Meeting Completed** opens it at that
  meeting once the move is saved: the first always, a later one only while something is left
  (`get_lead_checklist_status`).
- **A meeting with a lead** (Meetings, its details): **Checklist** for the organizer (who may
  open leads). Pressing **Start** opens it while the lead's checklists aren't complete, at
  this meeting's number with the lead (`lead_meeting_no` in `get_meeting`: the lead's meetings
  that aren't cancelled, up to this one; `lead_checklist_complete`). A meeting saved from there
  keeps the HD Meeting, and opening the checklist from that meeting again goes to it.
- **Leads → Checklists:** each row opens it.

## The dialog (`LeadChecklistDialog.vue`, `ChecklistSection.vue`)

**Meeting** tabs (1st meeting, 2nd meeting, … and the next one; switching waits until the
changes are saved), one tab per checklist (only with more than one), the lead type and
"N of M answered, K at this meeting". Then **Notes from the 2nd meeting** (this meeting's own),
**Notes from earlier meetings** to read (folded), and every section. Every section starts shut:
its heading is a button (`aria-expanded`) that opens it, and while shut it shows "N of M
answered" (its labelled answers, items, questions and tracked fixed rows). Checks are the
item and a notes field, then the rows added (topic, notes, remove) and **Add row**; Yes / No
questions are a Yes / No switch, with the detail field on a Yes; in each list the items still to go through (and those covered at this meeting) come
first, then **Covered in earlier meetings (n)**, each marked with its meeting. The order is
what was saved when the dialog opened, so an item doesn't move as it is written in. Tables are one
card a row, a covered row marked with its meeting; open tables are a line a row (the column
names over the first) with a remove button and **Add row**.

- **Save 2nd meeting** saves every checklist that changed, as that meeting: an item written in
  now is marked with it (the server decides, `done` and `round` on the answer), one written in
  before keeps its meeting, and one emptied and written in again later gets the later
  meeting. Answers saved before 2026-12-05 that were ticked without notes count as not
  covered from their next save. **Close** keeps
  unsaved answers and notes as a draft in the browser (`lead-checklist-drafts` in local
  storage, per lead and checklist, with the meeting); the next open goes to that meeting and
  restores them with **Discard them**. Saving clears the draft.
- **Download PDF** (what was saved): each meeting's **summary**, the **Full checklist**, or the
  **Blank form** to fill in by hand.

## Data (`HD Lead Checklist`)

One per lead and checklist on an ERP site, named `<lead>-erpnext` / `<lead>-digital-marketing`
(another division's site adds its source: `<lead>-erpnext-ksa-erp`): `lead` (the ERP site's lead
name; the hub keeps no copy of the lead), `crm_source` (the site's `HD CRM Source`; empty for the
CRM connection, which every checklist saved before 2026-12-08 belongs to), `lead_name`, `lead_type` (when last
saved), `checklist`, `answers` (JSON; a covered item or row carries `done` and `round`, the
meeting it was first covered in), `meetings` (JSON text, as a JSON field takes no list: `[{no, meeting, notes,
saved_on, saved_by}]`, one per meeting it was saved at) and `ticked` / `total` (covered items
out of all items, Yes / No questions and tracked fixed-table rows). A save is for one meeting (1 to 10; a
checklist may start at a later one, e.g. the Digital Marketing one after the lead's type
changed). The controller keeps only the checklist's own items, each in its shape, text trimmed
and capped at 5,000 characters; a save without notes keeps that meeting's notes.

**An attached file** (the brochure): the dialog uploads it private and unattached
(`FileUploadHandler`, as the checklist may not be saved yet) and the answer carries its File
`file`. The controller keeps it only with a Yes, and only a File this person uploaded that is
not attached elsewhere, or the one already kept; `file_url` and `file_name` are read from the
File, never taken from the request. After each save (`on_update` → `attach_files`) the File is
attached to the checklist (`attached_to_field` the item id). As the checklist has no desk role
for salespeople, `HelpdeskFile.is_downloadable` (`overrides/file.py`) also opens a checklist's
file for whoever may open its lead (`read_lead`); a refused or unreadable lead doesn't open it.
A removed or replaced file stays as a File on the checklist.

**Per ERP site** (fixed 2026-12-08): each division's ERP site numbers its leads on its own
(`CRM-LEAD-2026-00012` is on the India site and the KSA one), so every read and save filters by
the person's site (`site_filters`, `divisions.leads_site`): the active division's source, or the
CRM connection for no division or a division reading it. Leads → Checklists lists the site's
own, and a checklist's file opens only on its own site. The dialog keeps unsaved answers per
person and division (`hd-lead-checklist-drafts:<user>:<division>` in the browser), cleared at
log out with the old shared key.

## API (`helpdesk/api/lead_checklists.py`)

Every call needs Leads (`require_leads`). Reading or writing a lead's checklist first reads the
lead through `leads.get_lead`, so whoever may open the lead (as the ERP site, or the hub's
copy, decides) may fill in its checklist, and nobody else; a BD only their own leads.

| Method | Arguments | Returns |
| --- | --- | --- |
| `get_lead_checklists` | `lead` | `{lead, lead_name, lead_type, checklists: [{name, title, purpose, reminder, ready, sections, answers, meetings: [{no, label, notes, meeting, saved_on, saved_by_name}], saved_on, ticked, total}]}`; the type's checklists and any saved one of another type |
| `get_lead_checklist_status` | `lead` | `{complete, meetings}`: every checklist of the lead's type saved with every item covered, and the most meetings any was saved at; refused unless the person may open the lead |
| `save_lead_checklist` (POST) | `lead, checklist, answers, meeting_no` (1 for the first), `notes` (that meeting's), `meeting?` (the HD Meeting) | the saved checklist's `answers, meetings, saved_on, ticked, total`; `meeting` is kept only when that meeting is with this lead |
| `download_lead_checklist` | `checklist, lead?, meeting_no?, view?` | an A4 PDF, see [The PDFs](#the-pdfs); the print-ready page where wkhtmltopdf is missing |
| `list_lead_checklists` | `search, checklist, start, page_length` (≤ 100) | `{rows, total, checklists}`, latest first. System Managers and Agent Managers see all; anyone else the ones they filled in or last changed |

## The PDFs

One template (`templates/lead_checklist_pdf.html`), three kinds, on the site's Letter Head (or
the brand band) with the checklist's title, a short facts block (client, lead type, meeting,
who filled it in, progress) and teal table headings with thin rules:

- **A meeting's summary** (`meeting_no`), `Checklist_<checklist>_<lead>_2nd_meeting`: that
  meeting's notes, then per section what it **covered** (item and notes), what is **still
  pending**, how many earlier meetings covered, the answered details and the filled table
  rows. A section with nothing to show is left out. A Yes with a file prints
  "Yes: <file name> attached". A meeting it wasn't saved at is refused.
- **The full checklist** (a lead, no meeting): every meeting with who filled it in, when and
  its notes, then every section with each item's box, notes and the meeting that covered it;
  an empty answer prints "—".
- **The blank form** (no lead): the purpose, lines for the client and date, and every item
  with room for notes.

## Leads → Checklists (`LeadChecklists.vue`, `/leads/checklists`)

In the Sales menu after Leads, for anyone with Leads (salespeople too). Search by lead, a tab
per checklist, rows with the lead (opens the lead), checklist, covered count ("N of M answered"), who saved it last
and when, how many meetings, **Open** (the dialog) and **Download** (each meeting's summary
or the full checklist); 20 a page. **Download blank** in the header
gives either printed form.

## Tests

`helpdesk/tests/test_lead_checklists.py` (`leads.get_lead` patched with
`test_utils.checklist_lead`, `make_lead_meeting`): the checklists by type, a saved one kept
after the type changes, answers cleaned to their shapes, fixed and open tables, one checklist
per lead, each item keeping the meeting it was covered in and each meeting its notes, at most
ten meetings, tables without boxes, an unknown checklist refused, no access without the lead,
the status, a meeting's number with its lead, the list's scope, search and meetings, the
brochure file (kept on a Yes and attached, someone else's upload dropped, opened by whoever
may open the lead, named in the PDF; `test_utils.make_unattached_file`), and the full,
meeting and blank PDFs.
