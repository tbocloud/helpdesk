# Companies: one hub, one ERP site, every country

**Status:** built 2026-11-16 as _divisions_ (one ERP site per country); changed 2026-12-21 to
_companies on one ERP site_ (owner: "the site has 3 companies of India, KSA and UAE, do like
this instead of the division"). This document is the living source of truth for the feature;
update it with every change.

TeamBackOffice works in several countries. Its ERP site (tbo.teambackoffice.com: ERPNext,
HRMS and TBO Smart) holds one ERPNext **Company** per country:

| Hub company | ERP company                            | Currency |
| ----------- | -------------------------------------- | -------- |
| India (IND) | TBO TEAM BACK OFFICE INTERNATIONAL LLP | INR      |
| KSA         | TEAM BACK OFFICE                       | SAR      |
| UAE         | TEAM BACK OFFICE INTERNATIONAL         | AED      |

The site's group company (TEAM BACK OFFICE GROUP OF COMPANIES) holds no records and isn't a hub
company (owner, 2026-12-21). The hub at **teams.teambackoffice.com** is the central
administration: Super Admins see and compare every company; everyone else works in their own.

**Names in code.** Screens say _company_. The code, the doctypes and the APIs keep their
first names, so nothing stored or called by TBO Smart had to move: `HD Division`,
`helpdesk/divisions.py`, `active_division`, the roles _Division Admin_, _Division Manager_,
_Division Sales User_ (shown as Company Admin, Company Manager, Company Sales User;
`roleLabel` in `pages/divisions/divisions.ts`), the mobile API's `division` keys and the
`/divisions` routes.

## Why it works this way

- **Every company is on the one ERP site in Settings → CRM.** The hub reads and writes it only
  through its REST API with the CRM connection's key (Frappe permissions apply there). There is
  no per-company connection, URL or secret any more.
- **A hub company points at its ERP Company** (`HD Division.erp_company`, unique). Figures read
  from the site are split by it: the reporting copy's `company` column, Quotation `company`,
  Customer `custom_company`.
- **What a person sees on the ERP site follows ERP User Permissions.** On save (see Lead access)
  each member gets a User Permission on their company's Company. TBO Smart's hub APIs read as
  the person (`acting_user`, `frappe.get_list`), so their leads and records are their companies'
  only. Lead `company` doesn't ignore user permissions on the site.
- **Hub data is isolated by a `division` field.** Projects live in the hub, so they carry a
  company, and server-side permission hooks keep each company's projects (and their tasks) to its
  members. Hiding things in the page is never the protection.
- **Super Admin is the hub's existing full access.** System Managers and Agent Managers
  (`is_tasky_admin`) already see every project, task and report; making them the Super Admins
  keeps all those paths correct, with no second "see everything" rule. The other roles are
  per-company membership roles.
- **Until the first company exists, nothing changes for anyone.**

**Removed on 2026-12-21** (owner): several ERP sites (`HD CRM Source` connections, their users
and roles, _Access follows this site's roles_), the Workspace URL (and request-host switching),
the TEST division, and the per-site currency and rate (the rate is the company's now). Patch
`v16_0_3.companies_on_one_erp_site` drops `HD CRM Source User` and `HD CRM Source Role`, keeps
the one source that read the CRM connection (deleting the others with their copied leads and
status maps) and reads every lead again.

## Data model

| DocType / field                              | What it is                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `HD Division`                                | Name, code (2–10 capitals or digits; the record's name, can't change), status (Active / Inactive), country, currency, time zone (IANA), default language (both handed to its people, see below), company administrator (added to the members as Division Admin), **ERP company** (`erp_company`, unique, the Company's name on the ERP site), **rate to the reporting currency** (`exchange_rate`, default 1: what 1 of its currency is in the reporting currency), **update the rate daily from the ERP site** (`rate_from_erp`, default on), members. Tracks changes. |
| `HD Division Member`                         | Child: user and their role in the company. A user may be in several companies, with a role in each.                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `HD Division.weekly_lead_report`             | The company keeps Sales → Weekly lead report ([weekly-lead-report.md](weekly-lead-report.md)). Super Admins set it on the profile; it needs an ERP company.                                                                                                                                                                                                                                                                                                                                                                                                             |
| `Project.division`                           | The project's company. New projects take the maker's active company. Empty = visible as before companies.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `HD Team.division`, `HD Department.division` | Which company a team or department belongs to (set in Settings → Companies).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |

## Roles

The rules below are each member's `HD Division Member.role`, now worked out from their company
role (see Roles & permissions).

| Role (shown as)                                                    | Where                           | What it allows                                                                                                                                                                              |
| ------------------------------------------------------------------ | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Super Admin                                                        | System Manager or Agent Manager | Every company: create, edit, deactivate, delete; move teams and projects between companies; the audit log; the consolidated overview and reports; switch to any company or "All companies". |
| Group Admin                                                        | membership                      | Runs that company like a Company Admin. Given and taken away only by Super Admins. With several companies, sees their overview consolidated.                                                |
| Division Admin (Company Admin)                                     | membership                      | Their company's time zone, language, people (any role but Group Admin), teams and departments; its overview and reports.                                                                    |
| Division Manager (Company Manager), Sales Manager, Project Manager | membership                      | Their company's overview and reports.                                                                                                                                                       |
| Division Sales User (Company Sales User)                           | membership                      | A salesperson in that company: their own and allocated leads (a Sales User on the ERP site), with proposals and the client documents; none of the team's figures.                           |
| Sales Executive, Employee                                          | membership                      | Their company's records only.                                                                                                                                                               |

Every membership role from Group Admin to Project Manager is a **manager role**
(`OVERVIEW_ROLES`): someone who holds one in several companies switches between them (see The
active company).

### Roles & permissions (owner, 2026-12-22)

Each company has its **own roles** (`HD Company Role`: company, name, description, built in or
not, permissions). Settings → Central administration → **Roles & permissions**
(`CompanyRoles.vue`, `helpdesk.api.company_roles`) lets Super Admins and the company's
**Company Super Admins** pick a company and a role, see **the people who have it**, tick what it may do and save.

- **Features** are the menu's pages, by menu id, in sections (`company_roles.SECTIONS`); a few
  menu items share one (Board and Calendar are My work; every HR step is "Hire, work, grow, pay
  and exit"). Every feature has **Open**, **Create / Edit / Delete** (greyed out until Open is
  ticked) and **Whose records** (their own / the whole company). Reports and dashboards have
  nothing to create, edit or delete, so only Open counts there (the page says so).
- **Ready-made roles** (`PRESETS`, made with every company and by the `company_roles` and
  `company_job_roles` patches for those before): Company Super Admin, Company Admin, Company
  Manager, Sales Manager, Sales Executive, Sales User, Project Manager, Employee (made from a
  company rule, each with what that company role allowed before), and DM Employee, DM
  Coordinator, Digital Marketing Head, Content Team, ERP Employee, Sales Employee, Sales Head,
  Presales Executive (made from a job role: an Employee's own work plus what the job is for,
  see Job roles), and **Accountant** (owner, 2027-01-01; `accountant_permissions`, and the
  `add_accountant_role` patch for companies made before): an Employee's own work, the company's
  Expenses, Finance report, Customer report, Customers and Contacts, and Accounts Manager plus
  Accounts User on the ERP site (see ERP site roles). No overview page, so it stays an Employee
  in the company rules. All can be changed, renamed, duplicated or deleted (not while someone
  has it). A company that already has a role of a ready-made role's name keeps it.
- **The Company Super Admin role is built in and locked**: every feature, every action, the whole
  company; it can't be changed or deleted, only duplicated. Only Super Admins and Company Super
  Admins give it (or a role that works out to as much).
- **People get a role** in Settings → Companies → People (`HD Division Member.company_role`); an
  invite or older caller that names only a rule gets that rule's ready-made role.
- **What a role decides**
  - **The menu and routes**: an unopened feature leaves the menu (`useNavigation`,
    `companyFeatures.featureOpen`) and its pages send people Home (`routeOpen` in the router).
    The active company's role counts; Super Admins, "All companies" and people without a role
    there aren't limited by roles, and the hub's other rules alone decide for them.
  - **Every tick opens its page** (owner, 2026-12-27: "make every tick open its page, no blocks
    in code"). A page's gate is its own rule **or** the tick (`company_roles.ticked`): the
    department walls, the Project Manager, HR, Accounts and Sales Head checks all let a ticked
    page through, in the menu (`useNavigation`), the router (`companyFeatures.routeTicked`) and
    on the server (`content_team.sales_wall`, each report's `can_see_report`, `auth.get_user`'s
    flags).
    - **Whoever a page's own rule lets in sees what they always saw.** Someone only the tick
      lets in sees **the active company's** records (`ticked_company`, `ticked_people`,
      `tasky.permissions.ticked_projects`), or just their own where the role says so. The
      preset roles save "whole company" nearly everywhere, so a tick must never widen what a
      page's own people see.
    - The **ERP site** is still asked as the signed-in person, so HR, salary, finance, expense
      and lead figures stay what their roles there allow.
    - **Not given by a tick**: client credentials, leading the Digital team, and a new ticket
      assigned by itself (assignment rules, ticket owners and Copilot still pass salespeople
      over). "Approve posts" is no page: it gives the head's job role.
    - A project in a department hidden from the ERP or Digital team stays hidden: that is
      whose data it is, not a page.
  - **What a tick can't give** (`company_role_limits.role_limits`): a label under the page says
    so, ticked or not. **Switched off**: off for everyone (Leads, Messages or Customer chats in
    Settings, the lead report a company doesn't keep). **Needs more**: it opens, but shows
    everything only with another tick (Leads for the pages that read the CRM, Projects for My
    work, In progress and Project status) or a role on the ERP site (HR, finance, Business).
    The labels follow the ticks and the Team while the role is edited (`check_role`), and
    enforce nothing. `TestTicksOpenPages` checks that every tick opens its page for every team.
  - **Changes show at once**: saving a role, or giving someone another one, sends
    `helpdesk:access-changed` to those people's open tabs (`company_roles.tell_access_changed`);
    `App.vue` reads their access again, so the menu follows without a reload and a page they
    lost sends them on.
  - **On the server**: Leads open (`leads.can_use_leads`: any ticked page that reads the CRM,
    `LEADS_PAGES`, whatever the Leads teams say; the 18:00 report
    still follows the Leads tick), create (`create_lead`), edit (`update_lead`,
    `bulk_update_leads`, `set_stage`, `merge_leads`); Projects and tasks open, create, edit and
    delete (`tasky.permissions`: `project_query`, `task_query`, `company_allows_projects`).
  - **Every other page's records** (`company_roles.RECORDS`: doctype → the features whose ticks
    decide, the fields naming whose it is besides its owner). Two places check them, and only
    for the record the person acts on:
    - A `"*"` `has_permission` (`record_has_permission`) and `permission_query_conditions`
      (`record_query`): Frappe's own create, save and delete (the frontend's list and document
      resources, `frappe.client`, a plain `insert()` / `save()` / `delete_doc`, `has_permission`
      calls) refuse what the role doesn't tick, and "their own" keeps lists and record pages to
      their records.
      When the role doesn't object it answers `NO_OBJECTION`: `None` on Frappe 15, which takes
      the first hook's True or False and skips the rest (this `"*"` hook is asked first), and
      `True` on Frappe 16, which asks every hook and refuses on any falsy answer (`None` there
      refused every record to everyone but Administrator).
    - A refusal says why (`refused`, `not_allowed_by_role`): Frappe shows the reason above its
      own "Not allowed via controller permission check", naming the company and the page's
      box, e.g. "Your role in India doesn't allow editing on the Projects page". Tasky's
      project and task rules give theirs too (another company, a hidden department, not
      assigned).
    - `require_record(doc, action)` in each page's own endpoints that save with
      `ignore_permissions`: Stand-up (`standup.save`), Meetings (`update_team_meeting`,
      `cancel_meeting`, `delete_meeting`), Sales targets (`assign_targets`, `remove_targets`, `mark_kpi_done`,
      `confirm_kpi`), Hand-over (`complete_handover`), Lead checklists
      (`save_lead_checklist`), Company knowledge (`save_item`, `delete_item`), Knowledge base
      (`move_to_category`), Tickets (`delete_ticket`, `split_ticket`), Customers
      (`set_ticket_owner`) and Messages (`_chat(name, "edit")`: sending, taking over, closing,
      assigning, spam, purpose). Customer chats' take over and reply check Edit
      (`require_action`).
    - A record another page saves on the way is never checked: the timesheet a finished task
      logs, a ticket's new contact, a meeting's people answering. (An earlier `"*"` doc event
      checked every save and so broke My board when a role lacked Timesheets → Create.)
    - **Anyone schedules a meeting**: Meetings' Create box is never checked (`RECORDS` lists
      only edit and delete for `HD Meeting`), so a role that opens Meetings can always schedule
      one, from the Meetings page or a ticket or task; the Roles page shows that box ticked
      and greyed, "Everyone can schedule meetings". Edit, delete and whose meetings still
      follow the role.
    - Content's create and edit still mean DM Coordinator (see Job roles), so for Content only
      delete is checked. A task in a project is left to the Projects ticks (`HANDED_OVER`):
      Home, My work and In progress only decide tasks without a project, so a role that edits
      projects can move its tasks on My board whatever My work's Edit says.
  - **A page the role doesn't open leaves its records to the hub's other rules**
    (`opened_ticks`). Ticks decide only once the page is open, so a customer's ticket or a task
    made from a stand-up still saves for someone whose role hides Tickets or My work, as it
    did before.
  - **Pages kept on the ERP site** are checked where the hub calls it (`require_action`):
    Expenses (`create_expense_claim`, `decide_expense`), Lead bank (`submit_lead`,
    `reassign_credit`, `save_referral_settings`), Commission (`generate_statements`,
    `save_commission_plan`, `save_project_commission`), HR steps (`save_hr_doc`,
    `act_on_hr_doc`, `act_on_hr_record`, `run_hr_doc_method`) and Sales team
    (`set_member_roles`). Whose records there is the ERP site's own lead and employee rules.
  - **Ready-made roles and roles saved before** keep working as they did. `all_of` gives every
    action and the whole company everywhere except Projects' delete and Leads' and Projects'
    records (`LIMITED_BEFORE`), and the `company_role_actions_everywhere` patch gives saved
    roles the actions and the whole company's records on the pages that had no such ticks.
  - **The company rule** (`HD Division Member.role`, `company_roles.derived_role`), which every
    other company check reads: editing the company profile makes a Company Admin (sales screens
    only) or a Group Admin; the company's overview pages a Company Manager (with every project) or
    a Sales Manager; every project a Project Manager; leads without work pages a Company Sales
    User; else an Employee. A ready-made role that still works the same keeps its own rule.
  - **The ERP site** (`erp_sales_role`): Leads open with their own records makes a Sales User
    there, with the whole company's a Sales Manager. Without Leads, any other page that reads
    the CRM (`ERP_SALES_PAGES`: Sales dashboard, Today's calls, Sales Head report, ...; not
    Expenses) makes a Sales User too (2026-12-28: a new Sales Employee was refused there with
    "You don't have a sales account"). Such a role says nothing about whose leads they see, so
    a Sales Manager role given there by hand stays (`HDDivision.keeps_sales_manager`). Else
    none; saving a role sets its people
    there (and takes back what it no longer calls for, see Lead access).
  - **ERP site roles** (owner, 2027-01-01: "the accountant needs full access there, without
    System Manager"; `HD Company Role.erp_roles`, `role_erp_roles`): the other roles a role
    gives its people on the ERP site, picked from that site's own enabled desk roles
    (`api.company_roles.erp_role_options`). Never `NEVER_ERP_ROLES` (Administrator, System
    Manager and the roles Frappe sets itself): they run the site, so they are refused on save
    and never offered. They are given with the sales role (`HDDivision.apply_erp_access`: when
    someone is given the role in People, a user is created with it, or the role is saved) and
    taken back when they lose it (People, a deleted company, a role that drops one), unless
    another company role they still have gives it (`erp_other_memberships`). A role given
    there by hand that the lost role also named goes too. Only in a company linked to one on
    the ERP site. What the ERP site lets them do is its roles' business: the hub's menu still
    follows the ticks alone.
  - **Their job roles**, see below.

### Job roles (owner, 2026-12-22)

The hub's own roles that the code checks for a person's job (`content_team.py`,
`sales_targets.py`, docs/departments.md) come from company roles for anyone in a company, so
their permissions are set with ticks too (`company_roles.job_roles`, `JOB_ROLES`):

| Job role                                                         | Given by                                                         |
| ---------------------------------------------------------------- | ---------------------------------------------------------------- |
| ERP Employee, DM Employee, Sales Employee (the department walls) | the role's **Team**: ERP team, Digital team, Sales team          |
| DM Coordinator (adds and changes content entries)                | Content with **Create** or **Edit**                              |
| Content Team (a writer: content only, attaches files)            | Content **Open** only, without the Digital team or Approve posts |
| Digital Marketing Head                                           | **Approve posts** (Content section)                              |
| Sales Head (everyone's targets, the Sales team)                  | **Sales team** (Sales section)                                   |
| Presales Executive (targets, no Today's calls)                   | **My sales targets** without **Today's calls**                   |

- **Kept in step** (`company_roles.sync_job_roles`): saving a company (People, an invite
  accepted, a role saved, which saves its companies) gives each member, and whoever it just
  lost, exactly the job roles their company roles give, in every company together; someone who
  leaves every company, or whose company is deleted, loses them all. Super Admins and System
  Managers keep theirs. Sales User is not one: the CRM gives it too (helpdesk.integrations.crm).
- **Never by hand for a member:** Settings → Agents' department wall (`set_department_wall`)
  and the Sales team's Presales Executive and Sales Employee (`sales_team.set_team_roles`) are
  refused for someone in a company, with where to change it; a role given on the User form is
  taken back at the next save. People in no company keep those screens as before.
- **The Company Super Admin gives none**: job roles reach every company (a Sales Head sets
  everyone's targets), so they go with a role of their own.
- **Any team goes with any tick**: a team gives a job role, and a ticked page opens past its
  wall.
- **One name for the same thing** (owner, 2026-12-27): a ready-made role made from a job role has
  that job role's name, so the Roles page and the User page read alike. Digital team, Content
  writer and ERP team became DM Employee, Content Team and ERP Employee (patch
  `company_role_names_match_job_roles`; a role the company renamed, or whose new name is taken,
  keeps its name). The Team choice keeps its labels: it names a team, not a role. Frappe's and
  ERPNext's own role names are never changed, as code checks them.
- **The page** shows the Team choice with what it means, and a **This role also gives** card
  (`company_roles.role_gives`): the hub User roles and the ERP site's sales role the ticks amount
  to, following them as the role is edited (`check_role`), and the role's **ERP site roles** as
  chips, with **Add ERP role** searching the ERP site's roles; none on the ERP site for a
  company not linked to one there (`on_erp`). It says too that HR, Accounts and Project Manager
  user roles on the hub come from no company role.
- **Invites give a company role:** Invite employees (HR) offers the picked company's roles
  (never its Company Super Admin; the role's team is the wall), the Team only for someone joining
  no company; Settings → Companies → Invite Agents offers the company's roles the inviter may
  give. The role travels in the invite's `division_role` (`HDDivision.add_member` takes a company
  role or a rule; an older invite holding a rule gets its ready-made role).
- **Bringing people in** (`company_job_roles` patch): each member moves to a role of their
  company that gives exactly the job roles they hold, keeping their company rule: a ready-made
  one, or a copy of their role named `<role> + <job roles>` with the ticks and team they need.
  Someone no role can fit (two walls) keeps their role and is printed; their job roles go at
  their company's next save. The ready-made roles made from a company rule lose Sales team,
  which now makes a Sales Head.

### Lead access by company role

The owner's request (2026-11-17): per company, a **Company Admin** sees every lead of the
company and a **Company Sales User** only their own. The ERP site's lead rules (TBO Smart's
`sales/permissions.py`) draw the line inside what a user may see: a **Sales Manager** sees every
lead, a **Sales User** what they own, were given or created. The company's User Permission draws
the line between companies.

- **On save** (Settings → Companies → People, `set_members`, for every member; `save_division`
  when the ERP company or the Company Admin changes; an accepted company invite),
  `HDDivision.apply_erp_roles` gives each member on the ERP site:
  - a **User Permission on Company** for the company's ERP company (`CRMClient. add_company_permission`, all doctypes; one already there isn't added again);
  - a Company Admin **Sales Manager**; a Company Sales User **Sales User**, losing Sales Manager
    first (the removal writes back the roles it read). Their other roles stay.
- **Taken back** (`HDDivision.revoke_erp_access`, owner 2026-12-21): when someone leaves the
  company (People save), loses the Company Admin or Company Sales User role, when the company's
  ERP company changes (for its old one) or the company is deleted:
  - their **User Permission** on the ERP company goes (`CRMClient.remove_company_permission`),
    unless they are still in a company on it;
  - the **sales role of the role they lost** goes, unless a role in another company still calls
    for it (a Company Admin elsewhere keeps Sales Manager);
  - someone left in **no company** loses both Sales Manager and Sales User there: with no User
    Permission on Company the site would show them every company's records. This also takes
    roles they had on the site before the hub gave them, and so their leads there.
  - the **other ERP roles** their company role gave (an Accountant's) go, unless a company
    role they still have in a company on the ERP site gives them. So another ERP company takes
    none away, and a cleared one takes them all.

  What couldn't be done is listed like a save's problems (a deleted company's in its toast).
- **What can't be done is shown, not hidden:** the save goes through and the People section lists
  each person the site couldn't set (no enabled user there for a sales role; a Role Profile that
  puts a role back; the site unreachable). Members without a sales role and without a user there
  are skipped quietly.
- **A Super Admin who is a member** gets the User Permission too, and so sees only that company's
  records on the ERP site. Keep Super Admins out of the members unless that is wanted.
- **The Leads page** opens for a Company Admin or Company Sales User of the active company
  (`divisions.leads_role`, in `can_use_leads`), on top of the Leads teams and Sales Employees.
- **Their screens** (owner, 2026-11-17, 2026-11-24): both roles are on the sales wall like a
  Sales Employee (sales screens only, no tasks, projects, tickets or content). A **Company Admin**
  gets Add a lead, My leads, Leads, Commission, Overview and the Scoreboard, Assign sales targets
  and Team targets for their company's people (docs/sales-targets.md), and Reports → Business
  overview, Lead status and Company reports; as a Sales Manager they pick many leads to set their
  category or merge them. A **Company Sales User** is a salesperson, not a BD: their lists hold
  every lead the site's Sales User rule gives them, but none of the team's figures (no Overview,
  Business or Team dashboard; `divisions.is_division_sales_user`, `api.leads.refuse_team`,
  `authStore.isDivisionSalesUser`). They keep Add a lead, My leads, Commission, Daily report and
  the Scoreboard, and make proposals, quotations and the client documents as far as the site lets
  a Sales User.
- **Scoreboard** (`divisions.scoreboard_people`): a Company Admin sees only their company's
  members, a Company Sales User only themselves; the sales numbers come from the ERP site. The
  team-wide parts (stored champions, the year's champions, the month table, the AI analysis) are
  left out for them.

## Who sees what (server side)

`helpdesk/divisions.py` is the one home of these rules.

- **Projects** (`tasky.permissions.project_query` / `project_has_permission`): a non-Super Admin
  sees a project only when it has no company or one of their _active_ companies (on top of the
  existing rules: owner, lead, member, assigned task, department walls).
- **Tasks, tickets, timesheets and meetings** have their own company (below, "A record's
  company"). A non-Super Admin lists and opens one only when it has no company or one of
  theirs, unless it is theirs: a task they made, were given or gave out; a ticket they raised,
  own or were given; a timesheet they filled in; a meeting they organised or are invited to.
  Managers who see every meeting (`sees_every_meeting`) see their companies' meetings only. A
  task in a company's project is also held to the project's company, as before.
- **Inactive company**: its records are hidden from its members; Super Admins still see them.
- **Assignment** (`check_assignment_department`): a task of a company's project goes only to that
  company's members.
- **A project's people**: its lead and members must be members of its company.
- **Leads, quotations, call batches and the rest of the Leads page** (`integrations/crm/ leads.call` / `download`): always the CRM connection (`divisions.crm_client()`), called as the
  person, so the ERP site's User Permissions and lead rules decide. Calls to TBO Smart's
  `hub_leads`, `hub_reports` and `hub_hr` also carry **`erp_company`**, the active company's ERP company
  (`leads.with_company`; none on "All companies"): TBO Smart then answers for that company only
  (lists, counts, overview, money, daily report, finance report) and a new lead gets it as its
  `company`. TBO Smart refuses a company the person can't read (403); an older TBO Smart drops
  the argument (Frappe passes a method only what it takes). A caller may name `erp_company`
  itself (None: no company). The Leads cache key carries
  the company. The lead mirror (docs/lead-mirror.md) has no company column, so it is a fallback
  only when there is no active company.
- **HR shows the active company's employees** (owner, 2026-12-24): the HR dashboard, its steps and
  lists, the recruitment, leave and monthly HR reports. The ERP site narrows them by
  `erp_company` (an Employee's company), so this needs TBO Smart's hub-leads API v1.54; an
  older one still sends every company's. The hub then counts only those employees' tasks and
  leave (`HrMonth.narrow`); when the ERP site can't answer, the company is its hub members. The
  daily work-anniversary notices still cover every company.
- **Salesperson pickers offer the active company's salespeople** (owner, 2026-12-24;
  `sales_team.salespeople`): those on Sales → Team, or with the Company Sales User role, who are
  members of the company; every company's on "All companies". Someone already picked stays. The
  sales dashboard, the sales reports, the daily report and the lead intake list cut their people
  to the company's members too (`divisions.company_people`); totals still count every lead of
  the company, whoever owns it.
- **Company managers read their company** (owner, 2026-11-30): a Group Admin, Company Admin,
  Company Manager or Project Manager (`TEAM_ROLES`) reads every project and task of it and sees
  its people's work.
- **Team views follow the active company** (`team_scope`): the team workload, a member's work,
  teammates and stand-ups hold only the active company's people.
- **Not divided (yet):** HD Customers, and the scheduled jobs that read
  the ERP (stale-lead follow-ups, daily sales report, WhatsApp outreach, lead mirror, user,
  customer and holiday sync, invoicing): they run on the CRM connection as before.

## A record's company (owner, 2026-12-22)

Task, Project, HD Ticket, Timesheet and HD Meeting carry a read-only **Company** (`division`),
set by the hub, never typed. The owner's rule: the project's company when there is one, else
the company of the person the work is for (`divisions.record_company`).

| Record    | Company                                                                                                                               |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| Project   | Its lead's company when the maker is in it too, else the maker's active company (`Project.set_default_division`)                      |
| Task      | Its project's company, always (a project moving company takes its tasks along); outside one, its maker's, then its assignee's (below) |
| HD Ticket | The agent who makes it; a ticket a customer raises gets one when it is assigned (below)                                               |
| Timesheet | Its time logs' project company, else its employee's, else whoever filled it in                                                        |
| Meeting   | The company of the ticket or task it is about, else of whoever scheduled it                                                           |

- **Given to someone** (`divisions.follow_assignee`, a ToDo `after_insert` hook): a task outside
  a company's project, or a ticket, given to someone not in its company takes theirs. Someone in
  two companies gets the **giver's active company** when they are in it too (the owner's pick),
  else their first.
- **Nobody in a company, no company**: work made and given by people outside every company keeps
  none, and everyone sees it, as before. Records get companies as people join companies.
- **Existing records**: patch `company_on_records` leaves projects as they are (a project's
  people need not be in its lead's company, and moving it would hide it from them) and fills
  other records' empty companies by the same rules (a
  task's open assignee, then its maker; a ticket's open assignee, then its maker), and points
  every task of a company's project at the project's company.
- **Limits**: a timesheet keeps the company it had when last saved, if its project moves later;
  a task made by a system job (no member) waits for its assignee to get a company.

## The company's name (owner, 2026-12-28)

Emails and documents name the company they are from, as the ERP site writes it, not the hub's
brand ("TBO AI Platform", Settings → General). The brand stands in where a record has no company.

| Where | Whose company |
| --- | --- |
| Welcome onboard email, first sign-in celebration, work anniversary emails | The Employee record's |
| Interview and application emails | The Job Opening's |
| Job offer page and letter | The Job Offer's |
| Agent invite's subject | The company they are invited to |
| Project sign-off mails, page and documents; AMC agreement and expiry reminders | The project's (`divisions.project_company_name`) |

A document already made keeps the name it was made with. Still the brand: the hub itself (menu,
browser title), the careers page (every company's openings), and meeting minutes, checklists,
timesheet, content and sales reports.

## The active company

`active_division(user)`: the one they last picked (user default `hd_active_division`) when they
may still switch to it; else, for a Super Admin, "All companies" (none), and for everyone else
their first company (by name).

**Who switches** (owner, 2026-11-23):

- **Super Admins**: any active company, or "All companies".
- **Anyone in several companies** (managers since 2026-11-23, Employees and salespeople too
  since 2026-12-22): between their companies (`switchable_divisions`), never "All companies".
  The active company decides their company role, their Leads and report calls' company and
  whose people their team views hold; they see the projects of all their companies either way.
- **Someone in one company** works in it; `switch_division` refuses them.

`switch_division` saves the pick and writes the audit log; the page reloads so every list, cache
and the overview follow. The browser's saved lead and proposal options (`LEAD_OPTIONS_CACHE`,
`PROPOSAL_OPTIONS_CACHE`) are dropped first: the site answers them as the person, so they can
differ per company.

The **switcher** (`DivisionSwitcher.vue`) sits under the workspace name in the menu panel when
`can_switch_division`: the companies they may switch to ("All companies" first, for a Super
Admin).

**Proposal templates, lead departments, rates and letter heads** live on the one ERP site, so
every company shares them (Settings → Rates and proposals says so).

Call back times are the ERP site's clock time (`erp_time_zone`: the hub's system time zone, one
site, one clock); `leads.erp_wall_time` turns the browser's moment into it.

**A company's time zone and language become its people's** (`HDDivision. share_time_zone_and_language`, on every save): a member whose User time zone or language is
empty, the site's default (new users get it; a blank system language is English) or the
company's old value takes the company's, so the hub shows their times (`dayjsLocal`, the user's
time zone) and words in it. One they chose themselves stays; someone in several companies may
follow whichever was saved last, so they should pick their own.

**The rate to the reporting currency** comes from the ERP site each day while _Update the rate
daily from the ERP site_ is on (`update_exchange_rates`, daily; also on each save of the
company): ERPNext's `erpnext.setup.utils.get_exchange_rate` from the company's currency to
the reporting currency, which reads the site's Currency Exchange records, else ERPNext's rate
service. A changed rate counts the lead copy again. No rate there leaves the old one (a save
says so; the daily job logs it). Off, the rate is typed.

`get_user` sends `divisions` (each with `erp_company`, the person's `role` and `can_switch`),
`active_division`, `overview_division`, `is_super_admin`, `can_switch_division`,
`can_manage_divisions` and `can_view_division_overview` (`divisions.division_info`). TBO Smart's
`get_me` gets each company's `erp_company` and the CRM connection's `erp_url`.

## Settings

**Central administration** group of the Settings modal (`components/Settings/Divisions/`):

- **Companies** (`can_manage_divisions`): Super Admins see every company, create companies, and
  can put every project without a company into one. A company's own admins see only the
  companies they run. The editor (`DivisionEditor.vue`) has Profile (name, code, **ERP
  company** picked from the site's Companies, `get_erp_companies`, which fills in its currency
  and country; country, currency, rate, time zone, language, administrator, status, lead report;
  the central fields are read only for company admins), People, Teams and Departments; one Save
  sends what changed (`save_division`, `set_members`, `set_units`). An ERP company already used
  by another hub company can't be picked. Deleting is refused while projects, teams or
  departments are in the company.
- **Lead reporting** (Super Admins, a section of the Companies page, `LeadReporting.vue`): the
  one reporting copy's sync health, _Set up lead reporting_ when there is none, and the reporting
  currency. See Lead reporting below.
- **Audit log** (Super Admins): newest first, up to 100: changes to companies, projects moved
  between companies, company switches and report exports.

### Agents of a company (owner, 2026-11-17)

A company's own admins (Company Admin, Group Admin) who aren't Super Admins get **Agents** and
**Invite Agents** under Central administration (`DivisionAgents.vue`, `DivisionInvite.vue`).

- **Agents** (`get_division_agents`): the company's members, their role and pending invites.
- **Invite Agents** (`invite_to_division`): emails and a company role (never Group Admin).
  Someone already an active agent joins at once (and gets the ERP access a People save gives);
  anyone else gets a hub invite as **Agent** that carries `division` and `division_role` and
  joins when they accept (`hooks/user_invitation.join_division`).
- **Lead setup** (Company Admins of their active company, `DivisionLeadSetup.vue`): the same
  Lead departments and Referral sections as Settings → CRM, saved on the ERP site as the person
  (a Company Admin is a Sales Manager there).

## Overview and reports

`helpdesk/division_overview.py` computes every figure; `helpdesk/api/division_overview.py`
serves it. Open to Super Admins and members with Group Admin, Company Admin, Company Manager,
Sales Manager or Project Manager (`overview_divisions`); each sees only those companies.

- **Scope**: one company, or every company the person may see (consolidated), said in words
  ("Consolidated: India, KSA" / "India company only").
- **Period**: this month, last 3 months, this year (default), last 12 months or custom; kept in
  the URL with the company.
- **Where each figure comes from:**
  - Employees, projects, tasks, employee performance: the hub, by company.
  - Leads, won (Won + Converted), lost, open, conversion and the monthly trend: the reporting
    copy (`HD CRM Report Lead`), by its `company` column = the company's ERP company.
  - Customers: enabled Customers on the ERP site whose `custom_company` is the ERP company
    (`CUSTOMER_COMPANY_FIELD`).
  - Quotations (dated in the period, not cancelled) of the ERP company, quoted value, ordered and
    their value (= **Sales value**), lost, conversion: read in pages of 500 (at most 20,000 per
    period), `base_grand_total` times the company's rate, in the reporting currency.
- **ERP reads are cached** 10 minutes per company, rate and period. A company with no ERP
  company, or a site that can't answer, is named in a notice and its figures show "—", never 0.
- **The page** (`/helpdesk/business-overview`), **Reports** (`/helpdesk/division-reports`:
  company-wise leads, country-wise customers, company-wise quotations, sales performance,
  project status, employee productivity, monthly business performance, lead conversion and
  pending activities; Excel and PDF, each export in the audit log).

## Companies home, a company's dashboard and its sales

- **Companies home** (`/helpdesk/divisions`, `DivisionsHome.vue`, `DivisionCard.vue`;
  `division_cards`): one card per company: who runs it, its people, the lead copy's sync in words
  (warning with no ERP company or no lead reporting), and for the period its leads, conversion,
  open leads, open projects, pending and overdue tasks.
- **Sales by company** (`DivisionSales.vue`, `division_sales`): **invoiced** revenue
  (2026-12-26: what was invoiced on its salespeople's leads, `leads.invoiced_by_owner`, never
  the won value typed on the lead) against their invoiced value targets, new leads, calls, contacted and follow-ups overdue, and the top
  salespeople across companies. The ERP site's sales activity (`get_sales_activity`) is read once
  for the whole site (cached per period) and split by who is a member of which company. Amounts
  are in each company's currency; totals in the reporting currency at each company's rate.
- **A company's dashboard** (`/helpdesk/divisions/<code>`, `DivisionDashboard.vue`;
  `division_dashboard`): the profile (who runs it, lead copy, time zone, language, ERP company),
  tiles (*Won value* is the company's submitted Sales Invoices of the period, returns left out,
  `invoiced_value`; "—" when the ERP site can't say), leads by status group, its people, open projects, teams and departments.

## Lead status

`/helpdesk/lead-status` (`DivisionLeads.vue`, `division_overview.lead_status`). Same access and
scope as the overview. It counts the reporting copy's leads created in the period by their own
status on the site, grouped by the status mapping (Open, Won, Converted, Lost, or **Not
grouped**), per company by the `company` column. Filters (status group, status, salesperson,
lead source) are in the URL. The copy is as fresh as its last sync, said on the page. A company
with no ERP company is named: it has no leads.

## Lead reporting

One `HD CRM Source` (default name "ERP leads") keeps a reporting copy of the ERP site's leads for
the overview's lead figures. It always reads the CRM connection in Settings → CRM; a second one
is refused. Settings → Companies → Lead reporting, Super Admins only
(`helpdesk/api/lead_reporting.py`; editor `LeadReportingEditor.vue`).

| DocType / field                      | What it is                                                                                                                                                                                                                                                                                 |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `HD CRM Source`                      | The setup: lead doctype (Lead / CRM Lead), company for leads without one, the field mapping (the **company field is required**, default `company`), the status mapping (`HD CRM Status Map`), sync interval and health. Tracks changes.                                                    |
| `HD CRM Status Map`                  | Child: a status → Open / Won / Lost / Converted / Other, optionally for one company.                                                                                                                                                                                                       |
| `HD CRM Report Lead`                 | The copy: `raw` (the mapped fields as sent) plus columns (company, branch, department, team, employee, lead owner, status, category, lead source, expected revenue and won value in the reporting currency, created on and its month, closed on, days to close). Named `<source>::<lead>`. |
| `HD CRM Settings.dashboard_currency` | The reporting currency.                                                                                                                                                                                                                                                                    |

**Sync** (`helpdesk/crm_dashboard/sync.py`): every 15 minutes `sync_due_sources` queues it when
its interval has passed; nightly `full_sync_all` reads every lead (dropping deleted ones). A run
reads the leads changed since the last one in pages of 500 and writes only the rows that changed.
Changing the lead doctype or field mapping queues a full sync; changing the status mapping or
company label queues a recount. **Money** is the mapped amount times the rate of the lead's
company (`company_rates`, from `HD Division.exchange_rate`; a company that isn't a hub company
counts at 1). Changing a company's rate or ERP company recounts the copy (`recompute_all`).

**API** (`helpdesk.api.lead_reporting`, Super Admins): `get_reporting` (currency, CRM
connection, registry, the setup or none), `set_currency`, `save_source`, `test_source`,
`get_remote_fields`, `sync_source_now`, `get_history`.

## Known limits

- **The company filter needs TBO Smart with `erp_company`** (its hub-leads API v1.47,
  tbocloud/tbo_smart#204; found missing 2026-12-22). Until the ERP site has it, TBO Smart drops
  the argument and everyone sees every company's leads (a lead with no `company` passes a User
  Permission on Company). The Finance report follows the active company from v1.62; before
  that it shows the default company, the group with no records, so zeros. Leads with no
  `company` on the site show under no company once it filters; TBO Smart's patch
  `v1.fill_lead_company` (tbocloud/tbo_smart#205) gives each its owner's one company, else the
  default sales company (owner's choice, 2026-12-22).
- **A new lead is never put in a group company** (tbocloud/tbo_smart#208): ERPNext refuses one, and
  the site's default company is the group. On "All companies" (no `erp_company`) a lead from the
  Leads page gets its owner's one company, else the default sales company unless it is a group,
  else TBO Smart refuses it with "Pick the company this lead is for: switch from All companies to
  one company." A Lead Bank lead gets the company of the region picked on the form.
- With v1.47 a lead of another company, or with none, doesn't open (403) inside a company.
  Still not filtered by company in TBO Smart: `get_options`, `get_my_calls`, the people lists of
  the overview and daily report and its per-person calls and follow-ups, the Business overview's
  invoices, collections, outstanding and profit, duplicate checks and
  `get_project_finance` (the default company). Someone whose only role there can't read Company
  (e.g. only TBO Management) is refused a company-filtered call.
- **Per-company money on Sales by company is still gone** (advances, to collect, overdue); TBO
  Smart can now split it, but the page doesn't ask yet.
- **Meta lead ads** go to their project's company (`lead_ads.project_company`); a project with
  none leaves it to the site: the Create Leads As person's default company. That person must be
  able to read every company the leads go to.
- **Checklists** saved for another site's lead before the change are hidden (`crm_source` set);
  the CRM connection's stay.
- Project budgets aren't tracked in the hub, so the overview has none.
- **A project with no company is everyone's**: it shows to every member of every company (as
  before companies). Give each project its company so the walls apply.
- **Job roles are hub-wide.** Someone in two companies holds the job roles of both roles
  together (a Sales Head in KSA is one everywhere), and two walls from two companies both apply.
- **The Agents and Sales team screens** still list job roles for everyone; for a company member
  a change is refused there with where to make it.

## Code

- Roles: `helpdesk/company_roles.py` (features, teams, ready-made roles, `derived_role`,
  `erp_sales_role`, `job_roles`, `sync_job_roles`, `can`/`require`),
  `helpdesk/api/company_roles.py`, doctypes `hd_company_role`, `hd_company_role_permission`,
  patches `v16_0_3/company_roles` and `v16_0_3/company_job_roles`;
  `desk/src/components/Settings/Divisions/CompanyRoles.vue`,
  `desk/src/components/layouts/companyFeatures.ts`; tests `test_company_roles.py`,
  `test_company_isolation.py` (what each person of two companies sees and may do).
- Backend: `helpdesk/divisions.py` (access, active company, ERP client, audit),
  `helpdesk/division_overview.py` (figures and reports), `helpdesk/api/divisions.py`
  (`get_erp_companies`, saves), `helpdesk/api/division_overview.py`,
  `helpdesk/helpdesk/doctype/hd_division/` (`apply_erp_roles`, `recount_leads`),
  `hd_division_member/`, `helpdesk/integrations/crm/client.py` (`add_company_permission`,
  `companies`), `helpdesk/templates/division_report_pdf.html`.
- Lead reporting: `helpdesk/api/lead_reporting.py`, `helpdesk/crm_dashboard/` (registry, sync),
  doctypes `hd_crm_source`, `hd_crm_status_map`, `hd_crm_report_lead`.
- Frontend: `desk/src/pages/divisions/`, `components/layouts/DivisionSwitcher.vue`,
  `components/Settings/Divisions/` (`Divisions.vue`, `DivisionsList.vue`, `DivisionEditor.vue`,
  `LeadReporting.vue`, `LeadReportingEditor.vue`, `leadReporting.ts`, `ConfigHistory.vue`).
- Tests: `helpdesk/tests/test_divisions.py` (`TestCompanyOnTheERPSite`, `TestDivisionSales`,
  `TestDivisionSalesRoles`, `TestDivisionAgents`, `TestDivisionDashboards`; helpers
  `make_division`, `FakeERPSales`, `make_report_lead`), `test_lead_reporting.py` (the sync and the
  setup, against `FakeCRMSite` with `make_crm_source` and `set_crm_connection`),
  `test_erp_site.py`, `test_mobile_divisions.py`,
  `test_sales_scoreboard.TestDivisionScoreboard`.
