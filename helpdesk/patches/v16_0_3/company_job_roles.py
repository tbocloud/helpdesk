"""The job roles come into company roles (docs/companies.md, "Job roles").

Each company gets the ready-made roles made from a job role. The ones made from a company
rule lose the Sales team tick, which now makes a Sales Head. Then every member moves to a
role of their company that gives exactly the job roles they hold today: a ready-made one
that keeps their place in the company rules, or else a copy of their role with the ticks
and team those job roles need. Nobody's access changes. Someone whose job roles no role
can give (two department walls) keeps their role and is listed; their job roles go when
their company is next saved.
"""

import frappe

from helpdesk.company_roles import (
    COMPANY,
    JOB_FEATURES,
    JOB_ROLES,
    PERMISSION,
    ROLE,
    RULE_PRESETS,
    TEAM_ROLES_GIVEN,
    all_of,
    derived_role,
    job_roles,
    make_presets,
    role_job_roles,
    role_permissions,
    rows,
)
from helpdesk.content_team import (
    CONTENT_TEAM_ROLE,
    DM_COORDINATOR_ROLE,
    DM_HEAD_ROLE,
    PRESALES_EXECUTIVE_ROLE,
    SALES_HEAD_ROLE,
    ensure_role,
)
from helpdesk.divisions import DIVISION, GROUP_ADMIN, MEMBER, is_super_admin


def execute():
    frappe.reload_doc("helpdesk", "doctype", "hd_company_role")
    ensure_role()
    for division in frappe.get_all(DIVISION, pluck="name"):
        make_presets(division)
        drop_job_ticks(division)
    frappe.clear_cache()
    for user in set(frappe.get_all(MEMBER, {"parenttype": DIVISION}, pluck="user")):
        move_member(user)


def drop_job_ticks(division: str):
    for role in frappe.get_all(
        ROLE,
        {"division": division, "preset": ("in", list(RULE_PRESETS - {GROUP_ADMIN}))},
        pluck="name",
    ):
        frappe.db.delete(
            PERMISSION, {"parent": role, "feature": ("in", list(JOB_FEATURES))}
        )


def move_member(user: str):
    roles = set(frappe.get_roles(user))
    if is_super_admin(user) or "System Manager" in roles or user == "Administrator":
        return
    have = roles & set(JOB_ROLES)
    rows_ = frappe.get_all(
        MEMBER,
        {"user": user, "parenttype": DIVISION},
        ["name", "parent", "company_role", "role"],
    )
    given = set()
    for row in rows_:
        given |= role_job_roles(row.company_role)
    if given == have:
        return
    for row in rows_:
        target = role_giving(row, have)
        if not target:
            print(f"{user} in {row.parent}: no role gives {sorted(have)}; kept")
            continue
        frappe.db.set_value(
            MEMBER, row.name, "company_role", target, update_modified=False
        )


def role_giving(member, have: set) -> str | None:
    """A role of the member's company that gives exactly `have` and keeps their place in
    the company rules."""
    if role_job_roles(member.company_role) == have:
        return member.company_role
    for role in frappe.get_all(
        ROLE,
        {"division": member.parent, "is_super_admin": 0},
        ["name", "preset"],
        order_by="creation asc",
    ):
        if role_job_roles(role.name) == have and rule_of(role) == member.role:
            return role.name
    return copy_giving(member, have)


def copy_giving(member, have: set) -> str | None:
    """A copy of the member's role with the ticks and team that give `have`."""
    source = frappe.get_doc(ROLE, member.company_role)
    walls = have & set(TEAM_ROLES_GIVEN)
    if len(walls) > 1:
        return None
    team = next(iter(walls), "")
    perms = {
        k: v
        for k, v in (role_permissions(source.name) or {}).items()
        if k not in JOB_FEATURES
    }
    if DM_COORDINATOR_ROLE in have:
        perms["content-calendar"] = all_of("content-calendar", COMPANY)
    elif CONTENT_TEAM_ROLE in have:
        perms["content-calendar"] = {"open": 1, "scope": ""}
    if DM_HEAD_ROLE in have:
        perms["content-approval"] = {"open": 1, "scope": ""}
    if SALES_HEAD_ROLE in have:
        perms["sales-team"] = {"open": 1, "scope": ""}
    if PRESALES_EXECUTIVE_ROLE in have:
        perms["my-targets"] = {"open": 1, "scope": ""}
        perms.pop("todays-calls", None)
    elif (perms.get("my-targets") or {}).get("open"):
        perms["todays-calls"] = {"open": 1, "scope": ""}
    if job_roles(perms, team) != have:
        return None
    if derived_role(perms, False, source.preset) != member.role:
        return None
    name = "{} + {}".format(source.role_name, ", ".join(sorted(have)))[:140]
    existing = frappe.db.get_value(
        ROLE, {"division": member.parent, "role_name": name}, "name"
    )
    if existing:
        return existing if role_job_roles(existing) == have else None
    doc = frappe.get_doc(
        {
            "doctype": ROLE,
            "division": member.parent,
            "role_name": name,
            "description": source.description,
            "team": team,
            "permissions": rows(perms),
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name


def rule_of(role) -> str:
    return derived_role(role_permissions(role.name), False, role.preset)
