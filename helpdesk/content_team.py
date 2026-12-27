"""The Content Team role: writers, designers and marketers who work only on content.

They are agents (so the app opens for them) with the extra Content Team role,
and see the Content Calendar, their projects, My Work, the Calendar and
Timesheets. Tickets stay hidden from them. Anyone who also manages (Agent
Manager, Project Manager, System Manager) keeps full access.
"""

import frappe

CONTENT_TEAM_ROLE = "Content Team"
# approves every post after the client does, before it can go out
DM_HEAD_ROLE = "Digital Marketing Head"
# adds and changes content entries; everyone else can only attach files to them
DM_COORDINATOR_ROLE = "DM Coordinator"
# a digital marketing team member: sees entries and attaches files, nothing more
DM_EMPLOYEE_ROLE = "DM Employee"
# an ERP team member: never sees the Digital department's projects or the content calendar
ERP_EMPLOYEE_ROLE = "ERP Employee"
# a salesperson: sees the sales screens (Leads, the Scoreboard) and no tasks, projects,
# tickets or content (docs/departments.md)
SALES_EMPLOYEE_ROLE = "Sales Employee"
# sets each month's targets for the presales and sales people (docs/sales-targets.md)
SALES_HEAD_ROLE = "Sales Head"
# a presales person: is given targets and sees them on Sales targets
PRESALES_EXECUTIVE_ROLE = "Presales Executive"
# what a Sales Employee is told nothing about, unless their company role ticks its page:
# the hub's work, support and content records
SALES_HIDDEN_DOCTYPES = {
    "Project": "projects",
    "Task": "projects",
    "Timesheet": "timesheets",
    "HD Ticket": "tickets",
    "HD Article": "knowledge-base",
    "HD Content Post": "content-calendar",
    "HD Content Package": "content-calendar",
    "HD Content Campaign": "content-calendar",
    "HD Work Summary": "summaries",
    "HD Support Contract": "support-hours",
    "HD Project File": "projects",
    "HD Project Signoff": "projects",
    "HD Standup": "standup",
}
CONTENT_EDITOR_ROLES = (
    "System Manager",
    DM_COORDINATOR_ROLE,
    "Agent Manager",
    "Project Manager",
)
# with the editors, the people who are part of the content calendar; nobody else sees it
CONTENT_CALENDAR_ROLES = (
    CONTENT_TEAM_ROLE,
    DM_HEAD_ROLE,
    DM_COORDINATOR_ROLE,
    DM_EMPLOYEE_ROLE,
)
FULL_ACCESS_ROLES = (
    "Administrator",
    "System Manager",
    "Agent Manager",
    "Project Manager",
)


def is_content_only(user: str | None = None) -> bool:
    user = user or frappe.session.user
    if user in ("Administrator", "Guest"):
        return False
    roles = set(frappe.get_roles(user))
    return CONTENT_TEAM_ROLE in roles and not roles & set(FULL_ACCESS_ROLES)


def is_dm_employee(user: str | None = None) -> bool:
    """A DM Employee: tickets, customers, contacts, templates, the knowledge base,
    support hours and the customer report are hidden from them. System Managers and
    Agent Managers keep everything, as with the department walls. ERP Employees work
    tickets like any agent (`can_work_tickets`)."""
    from helpdesk.tasky.permissions import is_tasky_admin

    user = user or frappe.session.user
    if is_tasky_admin(user):
        return False
    return DM_EMPLOYEE_ROLE in frappe.get_roles(user)


def is_sales_employee(user: str | None = None) -> bool:
    """A Sales Employee, or a Division Admin or Division Sales User of their active
    division (docs/companies.md): the hub shows them the sales screens only. Their task,
    project, ticket and content lists are empty and those records are refused when
    opened, and nobody can give them a task or a ticket, unless their company role ticks
    the page (`sales_wall`). System Managers and Agent Managers keep everything, as
    with the department walls."""
    from helpdesk.divisions import leads_role
    from helpdesk.tasky.permissions import is_tasky_admin

    user = user or frappe.session.user
    if is_tasky_admin(user):
        return False
    return SALES_EMPLOYEE_ROLE in frappe.get_roles(user) or bool(leads_role(user))


def is_sales_bd_role(user: str | None = None) -> bool:
    """A salesperson by role: a Sales Employee who is not a System Manager, Agent Manager or
    Sales Manager. A Division Admin or Division Sales User of the active division never is:
    both get the whole CRM, and the ERP site keeps a Division Sales User to their own leads
    (docs/companies.md). Whether they
    also head a department is known on the ERP site only (`helpdesk.api.leads.is_bd`
    settles it); a BD sees Today's calls, their own leads and follow-ups, nothing of the
    team's (docs/leads.md)."""
    from helpdesk.divisions import leads_role
    from helpdesk.tasky.permissions import is_tasky_admin

    user = user or frappe.session.user
    if is_tasky_admin(user) or leads_role(user):
        return False
    return is_sales_employee(user) and "Sales Manager" not in frappe.get_roles(user)


SALES_ROLES = {
    "Sales User",
    "Sales Manager",
    SALES_HEAD_ROLE,
    PRESALES_EXECUTIVE_ROLE,
    SALES_EMPLOYEE_ROLE,
}


def in_sales(user: str | None = None) -> bool:
    """Gets the Sales area of the sidebar: Sales Users, Sales Managers, Sales Heads,
    Presales Executives and Sales Employees, a Division Admin or Division Sales User of
    their active division, and System
    Managers, who set it up. Nobody else is in sales, so nobody else sees it."""
    from helpdesk.divisions import leads_role

    user = user or frappe.session.user
    if user == "Administrator":
        return True
    roles = set(frappe.get_roles(user))
    return bool("System Manager" in roles or SALES_ROLES & roles or leads_role(user))


def manages_sales(user: str | None = None) -> bool:
    """A Sales Head or Sales Manager: they follow the team (Team dashboard, Team targets,
    Leads) and have no Sales → Dashboard, which is a salesperson's own day
    (docs/sales-dashboard.md)."""
    roles = set(frappe.get_roles(user or frappe.session.user))
    return bool({SALES_HEAD_ROLE, "Sales Manager"} & roles)


def sales_wall(*features: str, user: str | None = None) -> bool:
    """Whether the Sales Employee wall keeps `user` out of these pages' records: it does
    unless their role in the active company ticks one of them (Roles & permissions)."""
    from helpdesk.company_roles import ticked

    return is_sales_employee(user) and not ticked(*features, user=user)


def sees_no_tickets(user: str | None = None) -> bool:
    """Writers and designers (Content Team), DM Employees and Sales Employees don't work
    tickets, unless their company role ticks Tickets; the ones they raised stay theirs."""
    from helpdesk.company_roles import ticked

    walled = is_content_only(user) or is_dm_employee(user) or is_sales_employee(user)
    return walled and not ticked("tickets", user=user)


def can_work_tickets(user: str | None = None) -> bool:
    """Gets the Tickets list, New ticket and the command palette's Tickets entry: System
    Managers, Agent Managers, the ERP team and whoever's company role ticks Tickets. Which
    tickets they see is the usual agent permission (HD Ticket `permission_query`); other
    agents still open a ticket they can read, from a link."""
    from helpdesk.company_roles import ticked
    from helpdesk.tasky.permissions import is_tasky_admin

    user = user or frappe.session.user
    if is_tasky_admin(user) or ticked("tickets", user=user):
        return True
    if sees_no_tickets(user):
        return False
    return ERP_EMPLOYEE_ROLE in frappe.get_roles(user)


def is_erp_only(user: str | None = None) -> bool:
    """An ERP Employee who doesn't also edit content and whose company role doesn't tick
    it: never in the content team, never given a content post's task, and the work Calendar
    is hidden from them too (unless their role ticks My work)."""
    from helpdesk.company_roles import ticked

    user = user or frappe.session.user
    if user == "Administrator" or ERP_EMPLOYEE_ROLE not in frappe.get_roles(user):
        return False
    return not (can_edit_content(user) or ticked("content-calendar", user=user))


def in_content_team(user: str | None = None) -> bool:
    """Part of the content calendar, so it's shown to them: whoever edits content (the
    admins, Project Managers and DM Coordinators), holders of a content calendar role and
    whoever's company role ticks Content. Everyone else, ERP Employees included, sees only
    the content tasks that are their own (see docs/content-calendar.md). Other Sales
    Employees see none at all."""
    from helpdesk.company_roles import ticked

    user = user or frappe.session.user
    return has_content_role(user) or ticked("content-calendar", user=user)


def has_content_role(user: str | None = None) -> bool:
    """In the content team by their own roles, not only through their company role's tick:
    whoever the tick alone brings in sees that company's clients (`member_customers`)."""
    user = user or frappe.session.user
    return user == "Administrator" or _in_content_team(set(frappe.get_roles(user)))


def content_team_members(users: list[str]) -> list[str]:
    """Which of `users` are in the content team, from one query (Settings → Agents)."""
    if not users:
        return []
    has_role = frappe.qb.DocType("Has Role")
    roles = {user: set() for user in users}
    for user, role in (
        frappe.qb.from_(has_role)
        .select(has_role.parent, has_role.role)
        .where(
            (has_role.parenttype == "User")
            & has_role.parent.isin(users)
            & has_role.role.isin(
                [
                    *CONTENT_EDITOR_ROLES,
                    *CONTENT_CALENDAR_ROLES,
                    ERP_EMPLOYEE_ROLE,
                    SALES_EMPLOYEE_ROLE,
                ]
            )
        )
        .run()
    ):
        roles[user].add(role)
    return [u for u in users if u == "Administrator" or _in_content_team(roles[u])]


def _in_content_team(roles: set[str]) -> bool:
    # the Sales Employee wall keeps them out unless they are an admin, as `is_sales_employee`
    if SALES_EMPLOYEE_ROLE in roles and not roles & {"System Manager", "Agent Manager"}:
        return False
    if roles & set(CONTENT_EDITOR_ROLES):
        return True
    # the ERP Employee wall keeps them out whatever else they hold, as `is_erp_only`
    if ERP_EMPLOYEE_ROLE in roles:
        return False
    return bool(roles & set(CONTENT_CALENDAR_ROLES))


def can_edit_content(user: str | None = None) -> bool:
    """May add content entries and change anything on them. Everyone else who can see
    an entry may only attach files to it."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool(set(CONTENT_EDITOR_ROLES) & set(frappe.get_roles(user)))


def is_dm_head(user: str | None = None) -> bool:
    """May approve a client-approved post or send it back; System Managers can too,
    so a post never waits on a head nobody has been given."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool({DM_HEAD_ROLE, "System Manager"} & set(frappe.get_roles(user)))


def head_approvers() -> list[str]:
    """Who hears what the head looks after (a boost to approve, a post published to
    Meta): the Digital Marketing Heads, or the System Managers (who can act too) while
    nobody has been given that role."""
    heads = _users_with_role(DM_HEAD_ROLE)
    if heads:
        return heads
    return [u for u in _users_with_role("System Manager") if u != "Administrator"]


def only_sales_team(rows: list[dict], keep=()) -> tuple[list[dict], bool]:
    """`rows` (each with a `user`) cut to the sales team, the enabled users with the Sales
    Employee role, plus anyone in `keep` (picked explicitly), and whether that team is
    empty. The ERP site lists everyone with a sales role, which on the hub is every agent."""
    team = set(_users_with_role(SALES_EMPLOYEE_ROLE))
    return [r for r in rows if r.get("user") in team or r.get("user") in keep], not team


def _users_with_role(role: str) -> list[str]:
    has_role = frappe.qb.DocType("Has Role")
    user = frappe.qb.DocType("User")
    return (
        frappe.qb.from_(has_role)
        .join(user)
        .on(user.name == has_role.parent)
        .select(user.name)
        .where(
            (has_role.role == role)
            & (has_role.parenttype == "User")
            & (user.enabled == 1)
        )
        .run(pluck=True)
    )


def ensure_role():
    """Created on migrate, so they can be given to people from the user's Roles."""
    for role, home_page in (
        (CONTENT_TEAM_ROLE, "/helpdesk/content"),
        (DM_HEAD_ROLE, "/helpdesk/content"),
        (DM_COORDINATOR_ROLE, "/helpdesk/content"),
        (DM_EMPLOYEE_ROLE, "/helpdesk/content"),
        (ERP_EMPLOYEE_ROLE, "/helpdesk/content"),
        (SALES_EMPLOYEE_ROLE, "/helpdesk/leads"),
        (SALES_HEAD_ROLE, "/helpdesk/sales-targets"),
        (PRESALES_EXECUTIVE_ROLE, "/helpdesk/my-targets"),
    ):
        if frappe.db.exists("Role", role):
            continue
        frappe.get_doc(
            {
                "doctype": "Role",
                "role_name": role,
                "desk_access": 1,
                "home_page": home_page,
            }
        ).insert(ignore_permissions=True)
