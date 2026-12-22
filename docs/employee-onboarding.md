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
`add_to_division`. HR sees and cancels only the pending invites that make an Agent and nothing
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
