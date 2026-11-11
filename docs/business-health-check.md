# Business Health Check

The TBO website's **Business Health Check** (github.com/tbocloud/Business-Diagnostic) is a guided check-up for business owners. When a client finishes it, the website creates one **Business Health Check** record here with their basic details and **a link to their report**. If the client later leaves a phone number or email ("Call me back"), the website updates the same record.

## The DocType

`Business Health Check`, module Helpdesk. Records are named `BHC-00001`, `BHC-00002`, …

| Field             | Type                  | Notes                                                                                                                    |
| ----------------- | --------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `business_name`   | Data                  | Title. `Unnamed business` when the client left it blank                                                                  |
| `contact_name`    | Data                  |                                                                                                                          |
| `phone`           | Data (Phone)          | Empty until the client presses "Call me back"                                                                            |
| `email`           | Data (Email)          | Empty until the client presses "Call me back"                                                                            |
| `report_link`     | Data (URL), mandatory | `https://<website>/results/#id=123&k=<key>`. The **Open Report** button opens it                                         |
| `problem_summary` | Text, read-only       | Short points summarising the client's note (written by the website's AI)                                                 |
| `client_note`     | Long Text, read-only  | The client's own words: the note they wrote at the end of the check                                                      |
| `voice_note`      | Attach, read-only     | The client's voice note (private file), when they recorded one                                                           |
| `lead`            | Data                  | Lead ID: the ERPNext Lead made with **Create Lead**, or one typed in by hand. The **Open Lead** button opens it in Leads |
| `lead_name`       | Data, read-only       | The lead's name, filled with the lead ID                                                                                 |
| `lead_owner`      | Data, read-only       | The lead's owner on the ERP site. They see this check in **Health checks**                                               |

The report link carries a secret key, so it only opens that one client's report. A wrong or missing key opens nothing. Text values are trimmed on save.

**Permissions:**

| Role                 | Can                                       |
| -------------------- | ----------------------------------------- |
| System Manager       | everything                                |
| Agent Manager        | read, write, report, export               |
| Agent                | read, report                              |
| **Health Check API** | create, read, write: for the website only |

## What the client told us

The website's check ends with an optional step, **"Anything else on your mind?"**, where the client can write a note about other problems in their own words, or record a voice note instead (up to 3 minutes, any language) — whichever is easier. The website then fills these read-only fields:

- **Problem Summary** (`problem_summary`): up to 5 short points covering the note and the voice note (the problem, what it costs them, what they tried, what they want), for a quick read before calling. Written by the website's AI; empty when the website has no AI key.
- **Client's Own Words** (`client_note`): the typed note, and what the voice note says (written down by the website's AI, so listen to the recording to be sure).
- **Voice Note** (`voice_note`): the recording, as a private file. Anyone who can open the record can play it. The website attaches it with its API user through the record's `attach_voice_note` method (`run_doc_method`; needs write permission on the record, and only real audio is kept). Frappe's `upload_file` refuses audio from users without desk access, like that API user.

They stay empty when the client skips the step. The client's report never shows the note or the recording.

## Stage 2, the ERP check, and one record per client

Besides the Health Check (Stage 1), the website has **Stage 2** (the business's real numbers: stage, profit, growth ideas, customers, cash) and a separate **ERP check** (current software, size, modules, readiness). Each fills its own report link and summary on the record: `stage2_report_link` / `stage2_summary`, `erp_report_link` / `erp_summary`. A record needs at least one report link of the three, since a client can take the ERP check alone.

The website keeps **one record per client**. Every check is added to the client's existing record: the one from their earlier check on the same device, else one with the same email, the same phone, or the same business name _and_ contact name. When contact details given later match a second record, the website calls `merge_into`. The newer record's check results move onto the older one, along with any attachments; who the client is only fills gaps; the lead stays. A comment notes the merge, and the newer record is deleted.

## Create Lead

A record without a lead shows a **Create Lead** button. It opens a **New Lead** form, already filled in from the record, with the fields of **New lead** on the Leads page. The person checks it, changes anything, and presses **Create Lead**. The lead is made on the ERP site through Leads (Settings → CRM), as that person, so only people who can use Leads can make one. Nothing on the ERP site's Lead DocType changes.

| New Lead field                                                          | Filled in from                                                                                                                                                                                       |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Contact name                                                            | `contact_name`; the business name when there is no contact name                                                                                                                                      |
| Company                                                                 | `business_name` (left empty for `Unnamed business`)                                                                                                                                                  |
| Email, Mobile                                                           | `email`, `phone`                                                                                                                                                                                     |
| Source, Segment, Territory, Industry, Department, Owner, Next follow-up | Empty; the lists come from the ERP site, as on the Leads page. An empty Owner makes the lead the presser's (or, in a round-robin department, its next member's); only managers may pick someone else |
| Remarks (the lead's first note)                                         | `Business Health Check BHC-00001`, a line for each report the client has (Stage 1, Stage 2, ERP check), and the problem summary                                                                      |

- When the lead is made, its ID is saved in **Lead ID** (`lead`) and its name in **Lead Name** (`lead_name`), and the button becomes **Open Lead**. One check makes one lead.
- **Already a lead?** When another lead has the same phone or email, the ERP site refuses and the form asks **Create a new lead anyway?**. Nothing is made unless the person confirms; or they close the form and type that lead's ID in **Lead ID**.
- **A lead that already exists:** type its ID in **Lead ID** and save. Its name is read from the ERP site and filled in. An ID the ERP site doesn't know is refused. When the ERP site can't be reached, the ID is kept and the name stays empty. Clearing the ID clears the name.
- If the remarks can't be added, the lead is still made, and the form says to add them by hand.
- When the ERP site can't be reached, or refuses the person (e.g. **Administrator**, who holds its integration role there), **Create Lead** shows why at once and the form doesn't open. Test with a salesperson's login.

## Health checks in the helpdesk

Desk (`/app`) is for System Managers only, so the checks have their own page in the helpdesk: **Health checks** in the sidebar (Sales), shown to everyone who has Leads.

- **Who sees what.** Managers (Agent Manager, System Manager) and the website's API user see every check. Everyone else, a BDE for example, sees only the checks whose lead they own (`lead_owner`). The DocType's permission rule (`permission_query` / `has_permission` in `hooks.py`) holds this everywhere: the page, the REST API and the voice-note file.
- **The list** is newest first, with a search (business, contact, phone, email or lead). Managers can also show only the checks with no lead yet, or only those with one.
- **One check** shows the client, a button for each report, the lead (name, ID, owner, **Open lead**), what they told us (summary, their own words, the voice note) and the Stage 2 and ERP check summaries.
- **Managers** make the lead there: **Create lead** opens the New lead form, filled in from the check, as in Desk. They can also link a lead that already exists by its ID. When a manager opens a check, the lead's name and owner are read again from the ERP site, so a lead given to someone else there moves the check to that person.
- The owner comes from the ERP site when the lead is made (with round robin, whoever got it) or linked.

### With the hub's copy of the leads (docs/lead-mirror.md)

When the copy of the ERP's leads (`HD Lead Mirror`) is on, the checks use it:

- **The owner follows the ERP.** Every time the sync updates a lead (`HD Lead Mirror` on_update), each check with that lead takes its new name and owner, so a lead given to someone else on the ERP moves its check to that person's **Health checks** within a minute. The check's `modified` is left alone.
- **Lookups read the copy first.** A typed or linked lead ID, and a manager opening a check, read the lead's name and owner from the copy; only a lead the copy doesn't have yet (or a site without the copy) asks the ERP site.
- **Link lead searches the copy.** Managers type part of a name, company, phone, email or ID and pick from up to 10 matching leads (`find_leads`). Without the copy, they type the lead's ID.
- A lead deleted or merged away on the ERP leaves its ID on the check; link the lead it was merged into.

## Connecting the website (one-time)

1. **Migrate.** `bench --site <site> migrate` creates the DocType, and the patch `setup_health_check_api_role` creates the **Health Check API** role. On a brand-new site, where patches are skipped, run `bench --site <site> execute helpdesk.patches.v16_0_2.setup_health_check_api_role.execute`.
2. **API user.** Create a user (e.g. `health-check-api@<domain>`) with **only** the Health Check API role.
3. **API key.** Open that user → **Settings → API Access → Generate Keys**. Give the site URL, API Key and API Secret to the website team privately.

The website team then sets `CRM_URL`, `CRM_API_KEY`, `CRM_API_SECRET` and `SITE_URL` in the website's `api/config.php`, and runs `php api/cron/check-crm.php`. That checks the URL, the key, the permissions and the five fields the website sends.

## What the website sends

```http
POST /api/resource/Business Health Check
Authorization: token <api_key>:<api_secret>

{"business_name": "Green Leaf Organics", "contact_name": "Ravi Menon", "phone": null, "email": null,
 "report_link": "https://<website>/results/#id=28&k=990e70c5805054b8af6a9f6d"}
```

When the client leaves contact details:

```http
PUT /api/resource/Business Health Check/BHC-00001
Authorization: token <api_key>:<api_secret>

{"phone": "+91 98950 22334", "email": "ravi@greenleaf.in", ...}
```

The website tries once when the client finishes and again on "Call me back". If this site is unreachable, its retry job re-sends every 15 minutes.
