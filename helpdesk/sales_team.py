"""The sales team a Sales Head manages (docs/sales-team.md).

The team is every enabled user with a sales team role: Sales User, Presales Executive or
Sales Employee. A Sales Head adds an agent to it, changes which of those roles they hold,
or removes them, which takes those roles away and leaves the account as it is.
"""

import frappe
from frappe import _

from helpdesk.api.departments import WALL_ROLES
from helpdesk.company_roles import JOB_ROLES, refuse_for_member, ticked, ticked_people
from helpdesk.content_team import (
    FULL_ACCESS_ROLES,
    PRESALES_EXECUTIVE_ROLE,
    SALES_EMPLOYEE_ROLE,
    ensure_role,
)
from helpdesk.divisions import (
    DIVISION,
    DIVISION_SALES_USER,
    MEMBER,
    active_division,
    company_people,
)
from helpdesk.sales_targets import NOT_PEOPLE, SALES_USER_ROLE, can_assign_targets
from helpdesk.utils import only_active

# what a Sales Head gives and takes away, in the order the page shows them
TEAM_ROLES = (SALES_USER_ROLE, PRESALES_EXECUTIVE_ROLE, SALES_EMPLOYEE_ROLE)


class SalesTeamForbiddenError(frappe.PermissionError):
    pass


def can_manage_team(user: str | None = None) -> bool:
    """Opens Sales team: a Sales Head or an admin for everyone, or a company role that ticks
    it, for that company's people (`manageable`)."""
    return can_assign_targets(user) or ticked("sales-team", user=user)


def manageable(rows: list[dict]) -> list[dict]:
    """`rows` (each with a `user`) the signed-in person may manage."""
    if can_assign_targets():
        return rows
    people = ticked_people("sales-team")
    return [r for r in rows if r["user"] in people]


def require_sales_head():
    if not can_manage_team():
        frappe.throw(
            _("Only a Sales Head can manage the sales team."), SalesTeamForbiddenError
        )


def team_members() -> list[dict]:
    """Enabled users with a team role, by name, each with the team roles they hold."""
    has_role = frappe.qb.DocType("Has Role")
    user = frappe.qb.DocType("User")
    rows = (
        frappe.qb.from_(has_role)
        .join(user)
        .on(user.name == has_role.parent)
        .select(user.name, user.full_name, user.user_image, has_role.role)
        .where(
            (has_role.parenttype == "User")
            & has_role.role.isin(TEAM_ROLES)
            & (user.enabled == 1)
            & user.name.notin(NOT_PEOPLE)
        )
        .run(as_dict=True)
    )
    members: dict[str, dict] = {}
    for row in rows:
        member = members.setdefault(
            row.name,
            {
                "user": row.name,
                "full_name": row.full_name or row.name,
                "user_image": row.user_image,
                "roles": [],
            },
        )
        member["roles"].append(row.role)
    for member in members.values():
        member["roles"].sort(key=TEAM_ROLES.index)
    return sorted(members.values(), key=lambda m: m["full_name"].lower())


def salespeople(rows: list[dict], keep=()) -> list[dict]:
    """`rows` (each with a `user`) cut to who a salesperson picker offers: the sales team and
    the Company Sales Users, of the active company only (every company's on "All
    companies") and only while they work here, plus anyone in `keep` (already picked)."""
    team = {member["user"] for member in team_members()}
    company = active_division()
    # their role is the company's, so they may hold no team role on the hub
    team |= set(
        frappe.get_all(
            MEMBER,
            filters={
                "parenttype": DIVISION,
                "role": DIVISION_SALES_USER,
                **({"parent": company} if company else {}),
            },
            pluck="user",
        )
    )
    rows = [r for r in rows if r.get("user") in team or r.get("user") in keep]
    return only_active(company_people(rows, keep), keep)


def candidates(members: list[dict]) -> list[dict]:
    """Active agents with an enabled account who are not on the team yet: who can be added."""
    on_team = {m["user"] for m in members} | set(NOT_PEOPLE)
    agent = frappe.qb.DocType("HD Agent")
    user = frappe.qb.DocType("User")
    rows = (
        frappe.qb.from_(agent)
        .join(user)
        .on(user.name == agent.user)
        .select(user.name, user.full_name)
        .where((agent.is_active == 1) & (user.enabled == 1))
        .run(as_dict=True)
    )
    return sorted(
        (
            {"user": r.name, "full_name": r.full_name or r.name}
            for r in rows
            if r.name not in on_team
        ),
        key=lambda c: c["full_name"].lower(),
    )


def set_team_roles(user: str, roles: list[str]) -> list[str]:
    """Gives `user` exactly these team roles; none takes them off the team. Their other
    roles stay, except that Sales Employee, a department wall, replaces the ERP or Digital
    wall, as Settings → Agents does (one wall at a time). A company member's job roles
    stay with their company role (`keep_company_job_roles`)."""
    if set(roles) - set(TEAM_ROLES):
        frappe.throw(_("Pick Sales User, Presales Executive or Sales Employee."))
    roles = [r for r in TEAM_ROLES if r in set(roles)]
    doc = get_manageable_user(user, adding=bool(roles))
    keep_company_job_roles(doc, roles)
    ensure_role()
    drop = set(TEAM_ROLES) - set(roles)
    if SALES_EMPLOYEE_ROLE in roles:
        drop |= set(WALL_ROLES) - {SALES_EMPLOYEE_ROLE}
    doc.set("roles", [r for r in doc.roles if r.role not in drop])
    held = {r.role for r in doc.roles}
    for role in roles:
        if role not in held:
            doc.append("roles", {"role": role})
    # a Sales Head has no write access on User; require_sales_head decided
    doc.save(ignore_permissions=True)
    return roles


def keep_company_job_roles(doc, roles: list[str]):
    """A company member's Presales Executive and Sales Employee come from their company
    role; only Sales User, which the CRM gives too, is changed here for them."""
    held = {r.role for r in doc.roles} & set(TEAM_ROLES) & set(JOB_ROLES)
    if held != set(roles) & set(JOB_ROLES):
        refuse_for_member(doc.name)


def get_manageable_user(user: str, adding: bool):
    """The User a Sales Head may change: never a built-in account or an admin (unless a
    System Manager asks), and only an active agent may be put on the team."""
    if user in NOT_PEOPLE or not frappe.db.exists("User", user):
        frappe.throw(_("{0} is not a user.").format(user), frappe.DoesNotExistError)
    if not manageable([{"user": user}]):
        frappe.throw(
            _("{0} isn't in your company.").format(user), SalesTeamForbiddenError
        )
    if adding and not (
        frappe.db.get_value("User", user, "enabled")
        and frappe.db.get_value("HD Agent", {"user": user, "is_active": 1})
    ):
        frappe.throw(_("{0} is not an active agent.").format(user))
    if "System Manager" not in frappe.get_roles() and set(frappe.get_roles(user)) & set(
        FULL_ACCESS_ROLES
    ):
        frappe.throw(
            _("Only a System Manager can change an admin's roles."),
            SalesTeamForbiddenError,
        )
    return frappe.get_doc("User", user)
