"""Tasky permission rules.

Hierarchy:
- Admins (System Manager, Agent Manager) see and manage everything.
- Project Managers create projects and manage the ones they created or are
  listed on with the "Project Manager" project role.
- The Project Lead (one developer per project, rotated by the PM) sees every
  task in that project and can create and assign tasks there, but cannot create
  projects, edit the project, or change its lead.
- Members with the "Project Coordinator" project role run the project's tasks
  (`can_coordinate_project`): they see every task and create, assign, hand over,
  plan, hold, resume and review them, but change nothing about the project, its
  team or its lead, and don't delete tasks, run Sign-off or invoice.
- The Digital Marketing Head runs the tasks of every content calendar and Digital
  project as its coordinators do, on its team or not (`heads_project`), may give them
  to people outside the team, and sees every DM Employee's tasks wherever they are.
- Holders of the Project Manager role see every task of the projects they are on,
  and DM Coordinators every task of the content calendar and Digital projects;
  seeing them gives no extra powers.
- Other members (developers, consultants, support engineers, content people) see
  the projects they are listed on, and only their own tasks there: assigned to
  them, given out by them, or created by them (see docs/workspace-pages.md).

Role permissions on the doctypes decide *what* a role may do; these hooks only
narrow *which* records. Frappe hooks can deny but never grant, so every hook
returns False to deny or True to defer to role permissions (never None: Frappe v16
reads None as a denial, v15 as "no opinion"; True means the same on both).
"""

import json

import frappe
from frappe import _

from helpdesk.company_roles import can as company_can
from helpdesk.company_roles import not_allowed_by_role, refused, ticked, ticked_company
from helpdesk.content_team import (
    DM_COORDINATOR_ROLE,
    DM_EMPLOYEE_ROLE,
    DM_HEAD_ROLE,
    in_content_team,
    is_erp_only,
    is_sales_employee,
    sales_wall,
)
from helpdesk.divisions import (
    can_see_division,
    check_assignment_division,
    company_or_own,
    division_condition,
    team_divisions,
)
from helpdesk.utils import assigned_names_query

ADMIN_ROLES = ("System Manager", "Agent Manager")
# the digital marketing team's department (by name, see departments.md)
CONTENT_DEPARTMENT = "Digital"
# each team keeps out of the other's department (by department name, see departments.md)
HIDDEN_DEPARTMENTS = {"DM Employee": "ERP", "ERP Employee": CONTENT_DEPARTMENT}
# what can't be assigned to a Sales Employee
SALES_REFUSED_ASSIGNMENTS = ("Task", "HD Ticket")
# role -> the department its holders head, besides the department's own Heads setting
DEPARTMENT_HEADS = {DM_HEAD_ROLE: CONTENT_DEPARTMENT}
# the user-list child table behind HD Department.heads
DEPARTMENT_HEAD_TABLE = "HD Content Alert Recipient"
PROJECT_MANAGER_ROLE = "Project Manager"
HR_MANAGER_ROLE = "HR Manager"
# Value of Project User.custom_role that makes a member a manager of that project
MANAGER_PROJECT_ROLE = "Project Manager"
# Value of Project User.custom_role that lets a member run that project's tasks
COORDINATOR_PROJECT_ROLE = "Project Coordinator"
# members with these project roles see and change the project's access entries
DEVELOPER_PROJECT_ROLES = ("Developer", "DevOps Engineer")
# see every task of the content calendar projects and of CONTENT_DEPARTMENT's projects
CONTENT_LEAD_ROLES = (DM_HEAD_ROLE, DM_COORDINATOR_ROLE)


def is_tasky_admin(user: str | None = None) -> bool:
    user = user or frappe.session.user
    return user == "Administrator" or bool(
        set(ADMIN_ROLES) & set(frappe.get_roles(user))
    )


def is_project_manager(user: str | None = None) -> bool:
    """Whether the user may create projects and templates."""
    user = user or frappe.session.user
    return is_tasky_admin(user) or PROJECT_MANAGER_ROLE in frappe.get_roles(user)


def can_use_templates(user: str | None = None) -> bool:
    """Opens Project templates: project managers, and whoever's company role ticks it (its
    Create, Edit and Delete boxes then decide the rest)."""
    return is_project_manager(user) or ticked("templates", user=user)


def hidden_departments(user: str | None = None) -> list[str]:
    """Departments whose projects and tasks this user never sees: ERP for DM Employees,
    Digital for ERP Employees. System Managers and Agent Managers see every department."""
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return []
    roles = set(frappe.get_roles(user))
    return sorted({dept for role, dept in HIDDEN_DEPARTMENTS.items() if role in roles})


def department_heads(department: str | None) -> list[str]:
    """Who heads a department: the enabled users in its Heads setting (Settings →
    Departments) plus holders of a role in DEPARTMENT_HEADS for it. For the whole
    team (None), the Agent Managers."""
    from helpdesk.content_team import _users_with_role

    if not department:
        return sorted(_users_with_role("Agent Manager"))
    roles = [role for role, dept in DEPARTMENT_HEADS.items() if dept == department]
    head = frappe.qb.DocType(DEPARTMENT_HEAD_TABLE)
    user = frappe.qb.DocType("User")
    configured = (
        frappe.qb.from_(head)
        .join(user)
        .on(user.name == head.user)
        .select(head.user)
        .where(
            (head.parenttype == "HD Department")
            & (head.parentfield == "heads")
            & (head.parent == department)
            & (user.enabled == 1)
        )
        .run(pluck=True)
    )
    return sorted({*configured, *(u for role in roles for u in _users_with_role(role))})


def departments_headed(user: str | None = None) -> list[str]:
    """The active departments the user heads: `department_heads` read the other way."""
    from helpdesk.team_dashboard import active_departments

    user = user or frappe.session.user
    return [d for d in active_departments() if user in department_heads(d)]


def can_manage_team(user: str | None = None) -> bool:
    """Sees the management insights: admins (every department) and department heads
    (the departments they head). Insights only; no extra powers come with it."""
    user = user or frappe.session.user
    return is_tasky_admin(user) or bool(departments_headed(user))


def _names_sql(names: list[str]) -> str:
    return ", ".join(frappe.db.escape(name) for name in names)


def is_hidden_project(project: str | None, user: str | None = None) -> bool:
    hidden = hidden_departments(user)
    if not hidden or not project:
        return False
    return frappe.db.get_value("Project", project, "custom_department") in hidden


def check_can_take_content_task(user: str):
    """ERP Employees never see the content calendar, so they can't be given its tasks,
    whatever the department of the post's project."""
    if is_erp_only(user):
        frappe.throw(
            _("{0} can't be given content calendar tasks.").format(
                frappe.utils.get_fullname(user)
            )
        )


def check_assignment_department(todo, method=None):
    """Refuse giving a task to someone whose team keeps out of its project's department,
    and a task or a ticket to a Sales Employee.

    Assigning shares the task with them, which would let them open it even though it's
    hidden from all their lists; so the assignment itself is refused.
    """
    if not todo.allocated_to or todo.status == "Cancelled":
        return
    check_sales_assignment(todo)
    if todo.reference_type != "Task":
        return
    project, content_post = frappe.db.get_value(
        "Task", todo.reference_name, ["project", "content_post"]
    ) or (None, None)
    if content_post:
        check_can_take_content_task(todo.allocated_to)
    if is_hidden_project(project, todo.allocated_to):
        frappe.throw(
            _("{0} can't be given tasks in the {1} department.").format(
                frappe.utils.get_fullname(todo.allocated_to),
                frappe.db.get_value("Project", project, "custom_department"),
            )
        )
    # like the Sales wall, only a new assignment: closing an older one still works
    if todo.status == "Open" and (
        todo.is_new() or todo.has_value_changed("allocated_to")
    ):
        check_assignment_division(project, todo.allocated_to)


def check_sales_assignment(todo):
    """Sales Employees see no tasks or tickets, so they can't be given one, unless their
    company role ticks Projects or Tickets. Only a new assignment is refused: closing one
    they held before the wall still works."""
    if todo.reference_type not in SALES_REFUSED_ASSIGNMENTS or todo.status != "Open":
        return
    reassigned = todo.has_value_changed("allocated_to") or todo.has_value_changed(
        "status"
    )
    page = "tickets" if todo.reference_type == "HD Ticket" else "projects"
    if not (todo.is_new() or reassigned) or not sales_wall(
        page, user=todo.allocated_to
    ):
        return
    if (
        todo.reference_type == "HD Ticket"
        and frappe.db.get_value("HD Ticket", todo.reference_name, "custom_section")
        == "Messages"
    ):
        # a Messages chat (a sales enquiry, phase 34) is worked in Messages, which the sales
        # team uses; its ticket stays out of their lists as before
        return
    name = frappe.utils.get_fullname(todo.allocated_to)
    if todo.reference_type == "Task":
        frappe.throw(
            _("{0} is on the Sales team and can't be given tasks.").format(name)
        )
    frappe.throw(_("{0} is on the Sales team and can't be given tickets.").format(name))


def get_managed_projects(user: str) -> list[str]:
    """Projects the user created or is listed on as the project's manager."""
    owned = frappe.get_all("Project", filters={"owner": user}, pluck="name")
    listed = frappe.get_all(
        "Project User",
        filters={
            "parenttype": "Project",
            "user": user,
            "custom_role": MANAGER_PROJECT_ROLE,
        },
        pluck="parent",
    )
    return list(set(owned) | set(listed))


def get_led_projects(user: str) -> list[str]:
    return frappe.get_all("Project", filters={"project_lead": user}, pluck="name")


def ticked_projects(*features: str, user: str | None = None) -> set[str]:
    """The projects a report that only the company role's tick opens counts: the active
    company's, or where the role says their own, the ones they lead or are on."""
    user = user or frappe.session.user
    company = ticked_company(*features, user=user)
    if company:
        return set(
            frappe.get_all("Project", filters={"division": company}, pluck="name")
        )
    if not ticked(*features, user=user):
        return set()
    member = frappe.get_all(
        "Project User", filters={"user": user, "parenttype": "Project"}, pluck="parent"
    )
    return {*get_led_projects(user), *member}


def leads_digital_team(user: str | None = None) -> bool:
    """Holds the Digital Marketing Head role: runs the Digital team's tasks and sees its
    people's work. Never a Sales Employee, who sees no tasks at all."""
    user = user or frappe.session.user
    return DM_HEAD_ROLE in frappe.get_roles(user) and not is_sales_employee(user)


def get_headed_projects(user: str) -> list[str]:
    """The content calendar and Digital projects of the Digital Marketing Head's
    divisions; none for anyone else. Agrees with `heads_project`."""
    if not leads_digital_team(user):
        return []
    from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
        CONTENT_PROJECT_TYPE,
    )

    projects = frappe.get_all(
        "Project",
        or_filters={
            "custom_department": CONTENT_DEPARTMENT,
            "project_type": CONTENT_PROJECT_TYPE,
        },
        fields=["name", "division"],
    )
    return [p.name for p in projects if can_see_division(p.division, user)]


def heads_project(project: str | None, user: str | None = None) -> bool:
    """The Digital Marketing Head, for a content calendar or Digital project."""
    user = user or frappe.session.user
    if not project or not leads_digital_team(user):
        return False
    return _is_content_lead_project(project) and can_see_division(
        frappe.db.get_value("Project", project, "division"), user
    )


def _is_content_lead_project(project: str) -> bool:
    from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
        CONTENT_PROJECT_TYPE,
    )

    department, project_type = frappe.db.get_value(
        "Project", project, ["custom_department", "project_type"]
    ) or (None, None)
    return department == CONTENT_DEPARTMENT or project_type == CONTENT_PROJECT_TYPE


def get_coordinated_projects(user: str) -> list[str]:
    """Projects whose tasks the user runs without managing them: as a listed Project
    Coordinator, or as the Digital Marketing Head. Agrees with `is_project_coordinator`."""
    return list({*get_coordinator_memberships(user), *get_headed_projects(user)})


def get_coordinator_memberships(user: str) -> list[str]:
    """Projects the user is listed on with the Project Coordinator project role."""
    return frappe.get_all(
        "Project User",
        filters={
            "parenttype": "Project",
            "user": user,
            "custom_role": COORDINATOR_PROJECT_ROLE,
        },
        pluck="parent",
    )


def is_project_owner(project: str | None, user: str | None = None) -> bool:
    """Admins and the project's managers: may edit the project and change its lead."""
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return True
    return bool(project) and project in get_managed_projects(user)


def can_manage_project(project: str | None, user: str | None = None) -> bool:
    """Owners plus the project lead: may see all tasks and create/assign them."""
    user = user or frappe.session.user
    if is_project_owner(project, user):
        return True
    return (
        bool(project)
        and frappe.db.get_value("Project", project, "project_lead") == user
    )


def can_decide_extra_hours(project: str | None, user: str | None = None) -> bool:
    """Approves or declines hours over a task's estimate (docs/extra-hours.md): the
    project's managers and lead, and anyone with the Project Manager role on its team.
    That role on the team gives no other manager powers. Not coordinators."""
    user = user or frappe.session.user
    if can_manage_project(project, user):
        return True
    return (
        bool(project)
        and PROJECT_MANAGER_ROLE in frappe.get_roles(user)
        and is_project_member(project, user)
    )


def can_handle_credentials(project: str | None, user: str | None = None) -> bool:
    """Who may see and change a project's client credentials (docs/client-credentials.md):
    System Managers, the project's managers and lead, and the heads of its department
    (the Digital Marketing Head for Digital). Nobody else: not members, coordinators,
    Agent Managers or Sales Employees."""
    user = user or frappe.session.user
    if not project or is_sales_employee(user):
        return False
    if user == "Administrator" or "System Manager" in frappe.get_roles(user):
        return True
    if project in get_managed_projects(user):
        return True
    lead, department = frappe.db.get_value(
        "Project", project, ["project_lead", "custom_department"]
    ) or (None, None)
    return lead == user or (bool(department) and user in department_heads(department))


def can_see_project_access(project: str | None, user: str | None = None) -> bool:
    """Who sees a project's Access tab (docs/project-access.md): anyone who may read the
    project. They see links, usernames and notes; passwords need
    `can_handle_project_access`. Not a Sales Employee without Projects ticked."""
    user = user or frappe.session.user
    if not project or sales_wall("projects", user=user):
        return False
    doc = frappe.get_doc("Project", project)
    return project_has_permission(doc, "read", user)


def can_handle_project_access(project: str | None, user: str | None = None) -> bool:
    """Who adds, changes and removes a project's access entries and sees their passwords:
    the people who handle its client credentials, plus its developers (members with a
    role in DEVELOPER_PROJECT_ROLES)."""
    user = user or frappe.session.user
    if can_handle_credentials(project, user):
        return True
    return bool(project) and bool(
        frappe.db.exists(
            "Project User",
            {
                "parenttype": "Project",
                "parent": project,
                "user": user,
                "custom_role": ("in", DEVELOPER_PROJECT_ROLES),
            },
        )
    )


def can_hand_over(user: str | None = None) -> bool:
    """Who hands a leaving person's work over: `hands_over_anyone`, and whoever's company
    role ticks Handover, for that company's people."""
    user = user or frappe.session.user
    return hands_over_anyone(user) or ticked("handover", user=user)


def hands_over_anyone(user: str) -> bool:
    """Admins, Project Managers and department heads."""
    return is_project_manager(user) or can_manage_team(user)


def can_onboard(user: str | None = None) -> bool:
    """Who brings new employees in (docs/employee-onboarding.md): admins and HR Managers.
    It comes with no other admin power: an HR Manager sees no more projects or tickets."""
    user = user or frappe.session.user
    return is_tasky_admin(user) or HR_MANAGER_ROLE in frappe.get_roles(user)


def is_project_coordinator(project: str | None, user: str | None = None) -> bool:
    """Listed on the project's team with the Project Coordinator project role, or the
    Digital Marketing Head of a Digital project."""
    user = user or frappe.session.user
    if heads_project(project, user):
        return True
    return bool(project) and bool(
        frappe.db.exists(
            "Project User",
            {
                "parenttype": "Project",
                "parent": project,
                "user": user,
                "custom_role": COORDINATOR_PROJECT_ROLE,
            },
        )
    )


def can_coordinate_project(project: str | None, user: str | None = None) -> bool:
    """Runs the project's tasks: its managers and lead, and its Project Coordinators.

    They see every task and may create, assign, reassign and hand over, move between
    phases, reschedule, hold and resume, and approve or send back tasks. Editing the
    project, its team, roles or lead, deleting, Sign-off, recurring schedules and
    invoicing stay with `can_manage_project` and `is_project_owner`.
    """
    user = user or frappe.session.user
    return can_manage_project(project, user) or is_project_coordinator(project, user)


def can_bring_in_people(project: str | None, user: str | None = None) -> bool:
    """May give a task to someone outside the project's team, which adds them to it: its
    managers and lead, and the Digital Marketing Head. Coordinators pick from the team."""
    user = user or frappe.session.user
    return can_manage_project(project, user) or heads_project(project, user)


def sees_all_tasks(project: str | None, user: str | None = None) -> bool:
    """Sees every task of the project, not only their own: its managers, lead and
    coordinators, a Project Manager on its team, and for content calendar and Digital
    projects the Digital Marketing Head and DM Coordinators. Agrees with `task_query`."""
    user = user or frappe.session.user
    if not project:
        return False
    if can_coordinate_project(project, user):
        return True
    roles = set(frappe.get_roles(user))
    if PROJECT_MANAGER_ROLE in roles and is_project_member(project, user):
        return True
    return bool(roles & set(CONTENT_LEAD_ROLES)) and _is_content_lead_project(project)


def is_own_task(doc, user: str) -> bool:
    """Assigned to the user, given out by them, or created by them: the tasks a member
    sees in a project they don't run. Agrees with `_own_tasks_subquery`."""
    if doc.get("owner") == user:
        return True
    todo = frappe.qb.DocType("ToDo")
    return bool(
        frappe.qb.from_(todo)
        .select(todo.name)
        .where(
            (todo.reference_type == "Task")
            & (todo.reference_name == doc.name)
            & (todo.status != "Cancelled")
            & ((todo.allocated_to == user) | (todo.assigned_by == user))
        )
        .limit(1)
        .run()
    )


def can_add_tasks(project: str | None, user: str | None = None) -> bool:
    """Anyone on the project (owner, lead, member, or with a task in it) and whoever
    runs its tasks may add tasks; approving, editing others' tasks and deleting stay with managers."""
    user = user or frappe.session.user
    if not project:
        return False
    return (
        is_tasky_admin(user)
        or can_coordinate_project(project, user)
        or is_project_member(project, user)
        or has_assigned_task(project, user)
    )


def is_project_member(project: str, user: str) -> bool:
    return bool(
        frappe.db.exists(
            "Project User", {"parenttype": "Project", "parent": project, "user": user}
        )
    )


def get_project_team(project: str) -> list[str]:
    """The project's members plus its lead, in member order."""
    members = frappe.get_all(
        "Project User",
        filters={"parenttype": "Project", "parent": project},
        pluck="user",
        order_by="idx asc",
    )
    lead = frappe.db.get_value("Project", project, "project_lead")
    team = list(dict.fromkeys(members + ([lead] if lead else [])))
    return [u for u in team if u not in ("Administrator", "Guest")]


def has_assigned_task(project: str, user: str) -> bool:
    """A developer given a task in a project sees that project, member or not.
    Agrees with `_assigned_tasks_subquery`."""
    task = frappe.qb.DocType("Task")
    return bool(
        frappe.qb.from_(task)
        .select(task.name)
        .where(
            (task.project == project)
            & task.name.isin(assigned_names_query("Task", user))
        )
        .limit(1)
        .run()
    )


def is_assigned(doc, user: str) -> bool:
    try:
        return user in json.loads(doc.get("_assign") or "[]")
    except (json.JSONDecodeError, TypeError):
        return False


def get_assigners(assignees: dict[str, str]) -> dict[str, str]:
    """Who gave each task to its assignee: {task: assignee} in, {task: assigner} out.

    The assignee's latest ToDo that wasn't cancelled names who assigned it; when
    it doesn't (an assignment made outside assign_to), whoever created the task
    did. Two queries for any number of tasks.
    """
    if not assignees:
        return {}
    todo = frappe.qb.DocType("ToDo")
    rows = (
        frappe.qb.from_(todo)
        .select(todo.reference_name, todo.allocated_to, todo.assigned_by)
        .where(
            (todo.reference_type == "Task")
            & todo.reference_name.isin(list(assignees))
            & (todo.status != "Cancelled")
        )
        .orderby(todo.creation)
        .run(as_dict=True)
    )
    found = {}
    for row in rows:
        # oldest first, so the latest assignment wins
        if row.assigned_by and row.allocated_to == assignees.get(row.reference_name):
            found[row.reference_name] = row.assigned_by
    missing = [name for name in assignees if name not in found]
    if missing:
        task = frappe.qb.DocType("Task")
        found.update(
            frappe.qb.from_(task)
            .select(task.name, task.owner)
            .where(task.name.isin(missing))
            .run()
        )
    return found


def get_creators(tasks: list[str]) -> dict[str, str]:
    """Who created each task: {task: user}. A task made from a content post was created
    by whoever created the post, not by whoever later put someone on it (whose save made
    the task). Two queries for any number of tasks."""
    if not tasks:
        return {}
    task = frappe.qb.DocType("Task")
    rows = (
        frappe.qb.from_(task)
        .select(task.name, task.owner, task.content_post)
        .where(task.name.isin(tasks))
        .run(as_dict=True)
    )
    posts = {r.content_post for r in rows if r.content_post}
    post_owners = {}
    if posts:
        post = frappe.qb.DocType("HD Content Post")
        post_owners = dict(
            frappe.qb.from_(post)
            .select(post.name, post.owner)
            .where(post.name.isin(list(posts)))
            .run()
        )
    return {r.name: post_owners.get(r.content_post) or r.owner for r in rows}


def can_rate_task(doc, user: str | None = None) -> bool:
    """May give the task its quality rating: whoever assigned it, the project's
    managers, lead and coordinators (who review it), the heads of its project's
    department and admins. Never anyone it is assigned to: nobody rates their own
    work."""
    user = user or frappe.session.user
    try:
        assignees = json.loads(doc.get("_assign") or "[]")
    except (json.JSONDecodeError, TypeError):
        assignees = []
    if user in assignees:
        return False
    if is_tasky_admin(user) or can_coordinate_project(doc.project, user):
        return True
    if any(get_assigners({doc.name: a}).get(doc.name) == user for a in assignees):
        return True
    department = doc.project and frappe.db.get_value(
        "Project", doc.project, "custom_department"
    )
    return bool(department) and user in department_heads(department)


def is_assigner(assigner: str | None, assignees: list[str], user: str) -> bool:
    """`user` gave the task to someone else. Someone who took the task themselves
    is its assignee, not its assigner."""
    return bool(assigner) and assigner == user and user not in assignees


def can_move_task(
    project: str | None,
    assigner: str | None,
    assignees: list[str],
    user: str | None = None,
) -> bool:
    """Who may move a task to another project: admins, the project's managers and
    lead, and whoever assigned it. Never the assignee on their own say."""
    user = user or frappe.session.user
    return can_manage_project(project, user) or is_assigner(assigner, assignees, user)


def _managed_projects_subquery(user: str) -> str:
    u = frappe.db.escape(user)
    role = frappe.db.escape(MANAGER_PROJECT_ROLE)
    return (
        f"select `name` from `tabProject` where `owner` = {u} "
        f"union select `parent` from `tabProject User` "
        f"where `parenttype` = 'Project' and `user` = {u} and `custom_role` = {role}"
        f" union select `name` from `tabProject` where `project_lead` = {u}"
    )


def _all_tasks_projects_subquery(user: str) -> str:
    """Projects in which `user` sees every task (`sees_all_tasks`)."""
    u = frappe.db.escape(user)
    coordinator = frappe.db.escape(COORDINATOR_PROJECT_ROLE)
    query = (
        _managed_projects_subquery(user)
        + " union select `parent` from `tabProject User` where `parenttype` = 'Project' "
        f"and `user` = {u} and `custom_role` = {coordinator}"
    )
    roles = set(frappe.get_roles(user))
    if PROJECT_MANAGER_ROLE in roles:
        query += (
            " union select `parent` from `tabProject User` "
            f"where `parenttype` = 'Project' and `user` = {u}"
        )
    if roles & set(CONTENT_LEAD_ROLES):
        from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
            CONTENT_PROJECT_TYPE,
        )

        query += (
            " union select `name` from `tabProject` where "
            f"`custom_department` = {frappe.db.escape(CONTENT_DEPARTMENT)} "
            f"or `project_type` = {frappe.db.escape(CONTENT_PROJECT_TYPE)}"
        )
    return query


def _assigned_tasks_subquery(user: str) -> str:
    """Tasks assigned to `user`: `assigned_names_query` in SQL, for the permission
    query conditions."""
    return (
        "select `reference_name` from `tabToDo` where `reference_type` = 'Task' "
        f"and `status` != 'Cancelled' and `allocated_to` = {frappe.db.escape(user)}"
    )


def _own_tasks_subquery(user: str) -> str:
    """Tasks assigned to `user` or given out by them, from the ToDos. Matching the ToDo
    columns exactly, since a LIKE on `_assign` reads `_` in a user ID as a wildcard;
    a finished assignment (Closed) still counts, a withdrawn one (Cancelled) doesn't."""
    u = frappe.db.escape(user)
    return (
        "select `reference_name` from `tabToDo` where `reference_type` = 'Task' "
        f"and `status` != 'Cancelled' and (`allocated_to` = {u} or `assigned_by` = {u})"
    )


def _digital_team_tasks_subquery() -> str:
    """Tasks assigned to a DM Employee, for their head. Agrees with `is_digital_team_task`."""
    return (
        "select `reference_name` from `tabToDo` where `reference_type` = 'Task' "
        "and `status` != 'Cancelled' and `allocated_to` in (select `parent` from `tabHas Role` "
        f"where `parenttype` = 'User' and `role` = {frappe.db.escape(DM_EMPLOYEE_ROLE)})"
    )


def is_digital_team_task(doc) -> bool:
    """Assigned to a DM Employee, whatever the project's department."""
    todo = frappe.qb.DocType("ToDo")
    has_role = frappe.qb.DocType("Has Role")
    return bool(
        frappe.qb.from_(todo)
        .join(has_role)
        .on(has_role.parent == todo.allocated_to)
        .select(todo.name)
        .where(
            (todo.reference_type == "Task")
            & (todo.reference_name == doc.name)
            & (todo.status != "Cancelled")
            & (has_role.parenttype == "User")
            & (has_role.role == DM_EMPLOYEE_ROLE)
        )
        .limit(1)
        .run()
    )


def _team_divisions_sql(user: str) -> str | None:
    """The divisions the user oversees (`divisions.TEAM_ROLES`), escaped for SQL, or None."""
    mine = team_divisions(user)
    return ", ".join(frappe.db.escape(d) for d in mine) if mine else None


# --- permission_query_conditions ---


def projects_action(ptype: str | None) -> str:
    return {"create": "create", "write": "edit", "delete": "delete"}.get(
        ptype or "read", "open"
    )


def company_allows_projects(ptype: str | None, user: str) -> bool:
    """The active company role's Projects checkboxes (docs/companies.md, "Roles &
    permissions"): open to read, create, edit (write) and delete; tasks follow them."""
    return company_can("projects", projects_action(ptype), user)


def refusal_before_the_project(ptype: str | None, user: str) -> str | None:
    """Why a project or task is refused whatever the project: a sales employee without
    Projects ticked, or the company role's Projects row; None when neither refuses."""
    if sales_wall("projects", user=user):
        return _("Sales employees don't work on projects or their tasks.")
    if not company_allows_projects(ptype, user):
        return not_allowed_by_role("projects", projects_action(ptype), user)
    return None


def other_company(division: str | None) -> str:
    return _("This belongs to {0}, a company you aren't a member of.").format(
        frappe.bold(division)
    )


def project_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return None
    if sales_wall("projects", user=user) or not company_can("projects", user=user):
        return "1 = 0"
    u = frappe.db.escape(user)
    condition = (
        f"(`tabProject`.`owner` = {u} or `tabProject`.`project_lead` = {u} or `tabProject`.`name` in "
        f"(select `parent` from `tabProject User` where `parenttype` = 'Project' and `user` = {u}) "
        f"or `tabProject`.`name` in (select `project` from `tabTask` where `name` in "
        f"({_assigned_tasks_subquery(user)}))"
    )
    headed = get_headed_projects(user)
    if headed:
        condition += f" or `tabProject`.`name` in ({_names_sql(headed)})"
    managed = _team_divisions_sql(user)
    # a division's managers see every project of the division (docs/companies.md)
    condition += f" or `tabProject`.`division` in ({managed}))" if managed else ")"
    hidden = hidden_departments(user)
    if hidden:
        condition += f" and ifnull(`tabProject`.`custom_department`, '') not in ({_names_sql(hidden)})"
    division = division_condition("`tabProject`.`division`", user)
    if division:
        condition += f" and {division}"
    return condition


def task_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return None
    if sales_wall("projects", user=user) or not company_can("projects", user=user):
        return "1 = 0"
    # a task someone added for a teammate stays visible to them
    owner = frappe.db.escape(user)
    condition = (
        f"(`tabTask`.`project` in ({_all_tasks_projects_subquery(user)}) "
        f"or `tabTask`.`name` in ({_own_tasks_subquery(user)}) "
        f"or `tabTask`.`owner` = {owner}"
    )
    if leads_digital_team(user):
        condition += f" or `tabTask`.`name` in ({_digital_team_tasks_subquery()})"
    managed = _team_divisions_sql(user)
    condition += (
        f" or `tabTask`.`project` in (select `name` from `tabProject` where `division` in ({managed})))"
        if managed
        else ")"
    )
    hidden = hidden_departments(user)
    if hidden:
        condition += (
            f" and ifnull(`tabTask`.`project`, '') not in (select `name` from `tabProject` "
            f"where `custom_department` in ({_names_sql(hidden)}))"
        )
    division = division_condition("`division`", user)
    if division:
        # a task follows its project's division
        condition += (
            " and ifnull(`tabTask`.`project`, '') not in (select `name` from `tabProject` "
            f"where not {division})"
        )
    # a task outside a project has its own company; theirs stay visible to them
    company = company_or_own(
        "`tabTask`.`division`",
        f"`tabTask`.`name` in ({_own_tasks_subquery(user)}) or `tabTask`.`owner` = {owner}",
        user,
    )
    if company:
        condition += f" and {company}"
    if is_erp_only(user):
        # the content calendar is the Digital team's, whatever its project's department
        condition += " and ifnull(`tabTask`.`content_post`, '') = ''"
    elif not in_content_team(user):
        # outside the content team, only their own content tasks (agrees with is_own_task)
        condition += (
            f" and (ifnull(`tabTask`.`content_post`, '') = '' "
            f"or `tabTask`.`name` in ({_own_tasks_subquery(user)}) "
            f"or `tabTask`.`owner` = {owner})"
        )
    return condition


def timesheet_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return None
    u = frappe.db.escape(user)
    if sales_wall("timesheets", "projects", user=user):
        # no projects, so nobody else's timesheets either
        return f"`tabTimesheet`.`owner` = {u}"
    condition = (
        f"(`tabTimesheet`.`owner` = {u} or `tabTimesheet`.`name` in "
        f"(select `parent` from `tabTimesheet Detail` where `project` in ({_managed_projects_subquery(user)})))"
    )
    company = company_or_own(
        "`tabTimesheet`.`division`", f"`tabTimesheet`.`owner` = {u}", user
    )
    return f"{condition} and {company}" if company else condition


# --- has_permission ---


def project_has_permission(
    doc, ptype: str | None = None, user: str | None = None
) -> bool:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return True
    refusal = refusal_before_the_project(ptype, user)
    if refusal:
        return refused(refusal)
    if ptype == "create":
        return True
    if doc.get("custom_department") in hidden_departments(user):
        return refused(_("This project's department is hidden from you."))
    if not can_see_division(doc.get("division"), user):
        return refused(other_company(doc.get("division")))
    if is_project_owner(doc.name, user):
        return True
    if ptype in ("read", "print", "email", "report") and (
        (doc.get("division") and doc.get("division") in team_divisions(user))
        or doc.get("project_lead") == user
        or is_project_member(doc.name, user)
        or has_assigned_task(doc.name, user)
        or heads_project(doc.name, user)
    ):
        return True
    return refused(_("Only this project's owner, lead and managers can change it."))


def task_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return True
    refusal = refusal_before_the_project(ptype, user)
    if refusal:
        return refused(refusal)
    if is_hidden_project(doc.project, user):
        return refused(_("This task's project is in a department hidden from you."))
    project_division = doc.project and frappe.db.get_value(
        "Project", doc.project, "division"
    )
    if project_division and not can_see_division(project_division, user):
        return refused(other_company(project_division))
    if not can_see_division(doc.get("division"), user) and not is_own_task(doc, user):
        return refused(other_company(doc.get("division")))
    # outside the content team, only their own content tasks; never for ERP Employees
    if (
        doc.get("content_post")
        and not in_content_team(user)
        and (is_erp_only(user) or not is_own_task(doc, user))
    ):
        return refused(
            _("Only the content team works on other people's content tasks.")
        )
    if can_manage_project(doc.project, user):
        return True
    # coordinators run every task of the project; deleting stays with its managers
    if ptype != "delete" and is_project_coordinator(doc.project, user):
        return True
    if ptype == "create":
        return bool(can_add_tasks(doc.project, user)) or refused(
            _("Only people on this project can add tasks to it.")
        )
    if ptype == "delete":
        return refused(_("Only this project's managers can delete its tasks."))
    if ptype in ("read", "print", "email", "report") and (
        sees_all_tasks(doc.project, user)
        or is_own_task(doc, user)
        or (leads_digital_team(user) and is_digital_team_task(doc))
        or _in_team_division(doc.project, user)
    ):
        return True
    return bool(is_assigned(doc, user)) or refused(
        _("This task isn't assigned to you.")
    )


def _in_team_division(project: str | None, user: str) -> bool:
    """The task's project is in a division the user oversees (read only)."""
    if not project:
        return False
    mine = team_divisions(user)
    return bool(mine) and frappe.db.get_value("Project", project, "division") in mine


def timesheet_has_permission(
    doc, ptype: str | None = None, user: str | None = None
) -> bool:
    user = user or frappe.session.user
    if ptype == "create" or is_tasky_admin(user) or doc.owner == user:
        return True
    if sales_wall("timesheets", "projects", user=user):
        return False
    # the same projects as timesheet_query: managed or led, so a lead can open
    # the timesheets the list shows them
    managed = set(get_managed_projects(user)) | set(get_led_projects(user))
    if (
        ptype == "read"
        and can_see_division(doc.get("division"), user)
        and any(log.project in managed for log in doc.get("time_logs", []))
    ):
        return True
    return False


# --- HD Pull Request: visible to whoever can read the task it's linked to ---


def template_query(user: str | None = None) -> str | None:
    return None if can_use_templates(user) else "1 = 0"


def template_has_permission(
    doc, ptype: str | None = None, user: str | None = None
) -> bool:
    return can_use_templates(user) or refused(
        _("Project templates are for project managers and roles with them ticked.")
    )


def pull_request_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    condition = task_query(user)
    if condition is None:
        return None
    return f"`tabHD Pull Request`.`task` in (select `name` from `tabTask` where {condition})"


def pull_request_has_permission(
    doc, ptype: str | None = None, user: str | None = None
) -> bool:
    user = user or frappe.session.user
    if is_tasky_admin(user):
        return True
    if ptype not in ("read", "print", "report", "export"):
        return False
    if not doc.task:
        return False
    return bool(frappe.has_permission("Task", "read", doc=doc.task, user=user))
