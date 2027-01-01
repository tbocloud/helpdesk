# Employee onboarding

HR brings new employees into the hub without being an admin. An **HR Manager** invites people
as agents with the team and company they start in, sets an employee's team and adds people
to a company. The owner asked for it on 2026-12-17.

> **Company roles** (docs/companies.md, "Job roles", 2026-12-22): an invite into a company
> gives one of its roles (never its Company Super Admin), whose Team is the wall; the Team
> choice is for someone joining no company. A company member's team is changed through their
> company role, not here.

## Who can do what

| | HR User | HR Manager | Agent Manager, System Manager |
| --- | --- | --- | --- |
| HR dashboard and report ([hr-dashboard.md](hr-dashboard.md)) | yes | yes | yes |
| Invite someone as an Agent | no | yes | yes |
| Set someone's team (the department wall) | no | yes, but not their own or a manager's | yes |
| Add someone to a company, as Employee | no | only companies they are in themselves | yes, any role |
| Give any other role, deactivate an agent | no | no | yes (roles on the User page: System Managers) |

HR Manager brings no other access: `can_onboard` (`helpdesk/tasky/permissions.py`) is its own
rule and `is_tasky_admin` is unchanged, so they see no more projects, tasks or tickets. The
person also needs the **Agent** role, as everyone who works in the hub.

## The steps

1. An admin gives the HR person Agent and HR Manager, and adds them to each company they hire
   for (Settings → Companies → People).
2. IT makes the new employee's Microsoft account; HR makes their Employee record on the ERP
   site with the same email.
3. HR: Settings → **Invite employees**: the company email, the team, the company, Send invites.
4. The new employee opens the email within 3 days and accepts. That makes their User and HD
   Agent, gives them the team's role and puts them in the company.
5. An admin gives any extra role (DM Coordinator, Project Manager, ...), and their project
   manager adds them to projects.

| Team picked | Role given | What it means |
| --- | --- | --- |
| No team | none | developers, HR and others |
| ERP team | ERP Employee | [departments.md](departments.md) |
| Digital team | DM Employee | [departments.md](departments.md) |
| Sales team | Sales Employee | a Sales Head then gives them Sales User in Sales team ([sales-team.md](sales-team.md)) |

## From the Employee record

Asked for on 2026-12-26: HR makes a new employee's accounts from their Employee page in the
hub (HR → a step's Employee list → the person), in one go and without an invite to accept or an
agent to add later. Its form's **User Details** section first offers **Create Microsoft 365
account** ([hr-dashboard.md](hr-dashboard.md), "A record's own page"), then **Create user**, which makes
the hub account with that Microsoft 365 email (decided on 2026-12-26: Microsoft first, so the
hub user's ID is the email they keep). It also makes their **ERP user** and fills the record's
**User ID** (asked for on 2026-12-28; until then that was a step on the ERP site).

- **When**: the Microsoft 365 account exists and its license is Active, as its mailbox must get
  the email to set a password; for an HR Manager or admin (`can_onboard`). Until the license is
  assigned the Hub account row says so, with no button.
- **The form** (`HrCreateUserDialog.vue`, the design "Create user by role", Idea 2): the
  **Job** is one of the company's own roles (Roles & permissions), picked as on Invite
  employees, never Company Super Admin; in no company, a team. It is suggested from the
  designation (a role it names, such as DM Coordinator; a content writer gets Content Team), else the department's team (Digital,
  ERP, Sales), else the company's Employee role; HR can change it. First and last name and the
  mobile come from the record; the email is the Microsoft 365 one, shown, not typed. **They
  get** (step 2, 2027-01-01, the design "Accountant role and ERP site roles") shows, as the job
  is picked, what they get **on the hub** (Agent, the company and job, the first pages the role
  opens and how many more: `get_onboarding`'s `pages`) and **on the ERP site** (the role's ERP
  site roles and sales role, and Employee from the User ID), with "No System Manager" when the
  role gives roles there. (Decided on 2026-12-26: one company role,
  as the hub gives today, not the design's several ticked roles.) Laid out as the design's
  dialog (2026-12-27): their initials and the title, step 1 Job as pills, a panel with the
  names, the email, the mobile, the **Team** the role puts them on ("No team" when the role's
  ticks alone decide what they see, as for DM Coordinator or Sales Head) and the **Company**,
  then They get, and the buttons in a footer bar.
- **Every role works the same way** (checked 2026-12-27 for every ready-made role of two
  companies and a role a company made itself, `test_every_role_of_every_company_gives_what_it_says`):
  the person holds Agent plus exactly the job roles their company role gives
  (`company_roles.role_job_roles`: its team and its Content, Approve posts, Sales team and
  targets ticks), and their place in the company rules follows the role. Nothing is hard-coded
  per company: the list is each company's own roles (`get_onboarding`).
- **A role with a sales role on the ERP site** (one that opens Leads or another page that reads
  the CRM: Company Admin, Sales Manager, Sales User, Sales Employee, Sales Head, Presales
  Executive; [companies.md](companies.md), `erp_sales_role`) gives it to their ERP user, made just before, and so do a role's
  **ERP site roles** (the Accountant's Accounts Manager and Accounts User). The form names them
  (`get_onboarding` gives each role's `erp_role` and `erp_roles`), and afterwards the row lists what the ERP
  site couldn't do (`create_hub_account`'s `erp_problems`, from `link_erp_user` and
  `HDDivision.apply_erp_roles`); saving People in Settings → Companies gives the role again.
  A company without an ERP company gives none, and that is listed too. The **Sales team in no
  company** makes a Sales User there (`give_erp_sales_role`), once the ERP user is linked: the
  Employee record's User Permission then keeps them to its company. An accepted invite in no
  company gives none, as no Employee record is linked.
- **The ERP user** (`link_erp_user`): a user on the ERP site with the same email, made by the
  hub's own connection (HD CRM Settings, as the agent sync does; its **Send Welcome Email**
  setting decides whether the ERP site emails them), or the one already there. Then the
  employee's **User ID** is saved as the HR person, so the ERP site decides whether they may;
  ERPNext gives the user the Employee role and its User Permissions on that save. A User ID that
  is already someone else's stays, and a disabled ERP user is left for an admin: both are listed
  as problems. A problem on the ERP site never stops the hub account.
- **Create ERP user** (`create_erp_user`): on the Hub account row when they have a hub account
  but the record's User ID is empty (made before 2026-12-28, or refused then). It does the same
  step, then gives what their companies give on the ERP site. Pressing it again is safe.
- **What it does** (`employee_onboarding.create_hub_account`): reads the Microsoft 365 account
  from the ERP site (`hr_actions.get_m365_account`), so the email can't be typed; checks the
  company and role as `invite` does (`checked_wall`); refuses an email with a pending invite
  (cancel it first), a hub account already, or an account an admin must sort out
  (`invite_state`); then makes the User with Agent, sends the Welcome onboard email with the link
  to set a password at once (Settings → Recruitment emails, [recruitment-emails.md](recruitment-emails.md);
  off: Frappe's own welcome email), keeps the celebration for their first sign-in, makes the HD Agent and puts them in the company with the role (or
  gives the team), with the steps an accepted invite runs (`hooks/user_invitation.create_agent`,
  `join_company`), and writes an audit log entry.
- **After**: the row says they sign in to the hub with the email, and "Made just now: the job ·
  the company. They were emailed a link to set the password.", with any ERP problem below it; `get_hub_account` gives the
  row its state (invited: none yet, already_invited, already_agent, needs_admin).

## Screens

Both in Settings → App Settings, shown to an HR Manager who is no admin
(`authStore.isHrOnboarding`); admins keep Agents and Invite Agents.

- **Employees** (`Agents.vue`): everyone, with each person's menu holding Department wall and
  Add to division. There is no role menu and no Deactivate.
- **Invite employees** (`InviteEmployees.vue`): the form and the pending invites, each with
  Cancel. The Division field shows only to someone who is in one.

An invite that can't be sent is listed with the reason: one is waiting already, the person
works here already, or they have an account an admin must sort out (disabled, a customer's, a
manager's, an inactive agent, or one that accepted an invite before).

If the email itself can't go out, Frappe keeps the invite: it shows under Pending invites, to
cancel and send again once mail works.

## Server

`helpdesk/api/employee_onboarding.py`: `get_onboarding`, `invite`, `cancel_invite`,
`add_to_division`, and from an Employee's record `get_hub_account`, `create_hub_account` and `create_erp_user`. HR sees and cancels only the pending invites that make an Agent and nothing
more, to no division or to one of their own. `invite` writes an audit log entry.

- The team travels on the invitation in the custom field `department_wall` (User Invitation,
  made on migrate) and is applied by `hooks/user_invitation.put_on_team` on accepting.
- HR Managers are deliberately not in `user_invitation.allowed_roles` (`hooks.py`): that would
  let them cancel and list every invite through Frappe's own API. An invite passes
  `HelpdeskUserInvitation._validate_roles` only with the flag `onboarding_invite`, and only as
  Agent.
- `departments.set_department_wall` takes HR Managers too; `_check_hr_may_change` refuses their
  own account and those of System, Agent and Project Managers.

Tests: `helpdesk/tests/test_employee_onboarding.py`.
