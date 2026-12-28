"""Settings → Roles & permissions: each company's roles and what they may open and do
(docs/companies.md, "Roles & permissions"). Super Admins and the company's Company Super
Admins change them."""

import frappe
from frappe import _

from helpdesk.company_role_limits import role_limits
from helpdesk.company_roles import (
    MEMBER,
    ROLE,
    can_manage_roles,
    clean,
    managed_companies,
    role_gives,
    role_permissions,
    rows,
    sections,
    teams,
    tell_access_changed,
)
from helpdesk.divisions import DIVISION


def require_role_manager(division: str):
    if not can_manage_roles(division=division):
        frappe.throw(
            _(
                "Only Super Admins and the company's Company Super Admins change its roles."
            ),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_roles(division: str | None = None) -> dict:
    """The companies the viewer manages, the features, and `division`'s roles (the first
    company when none is named): {companies, division, on_erp, sections, teams, roles: [{name,
    role_name, description, is_super_admin, team, gives, people: [{user, full_name}],
    permissions, limits}]}. `on_erp`: the company is linked to one on the ERP site, whose
    roles its people get."""
    companies = managed_companies()
    if not companies:
        frappe.throw(_("You don't manage any company's roles."), frappe.PermissionError)
    division = division if division in companies else companies[0]
    names = dict(
        frappe.get_all(
            DIVISION,
            {"name": ("in", companies)},
            ["name", "division_name"],
            as_list=True,
        )
    )
    people = people_by_role(division)
    roles = frappe.get_all(
        ROLE,
        {"division": division},
        ["name", "role_name", "description", "is_super_admin", "team"],
        order_by="is_super_admin desc, creation asc",
    )
    for role in roles:
        role["people"] = people.get(role.name, [])
        role["permissions"] = role_permissions(role.name)
        role["team"] = role.team or ""
        role["gives"] = role_gives(
            role.permissions, role.team, bool(role.is_super_admin)
        )
        role["limits"] = role_limits(
            role.permissions, role.team, bool(role.is_super_admin), division
        )
    return {
        "companies": [{"name": c, "division_name": names.get(c, c)} for c in companies],
        "division": division,
        "on_erp": bool(frappe.db.get_value(DIVISION, division, "erp_company")),
        "sections": sections(),
        "teams": teams(),
        "roles": roles,
    }


def people_by_role(division: str) -> dict[str, list[dict]]:
    """{company role: [{user, full_name}]} of the company's members, by name."""
    member = frappe.qb.DocType(MEMBER)
    user = frappe.qb.DocType("User")
    rows = (
        frappe.qb.from_(member)
        .join(user)
        .on(user.name == member.user)
        .select(member.company_role, member.user, user.full_name)
        .where((member.parent == division) & (member.parenttype == DIVISION))
        .orderby(user.full_name)
    ).run(as_dict=True)
    people = {}
    for row in rows:
        people.setdefault(row.pop("company_role"), []).append(row)
    return people


@frappe.whitelist(methods=["POST"])
def check_role(division: str, permissions: dict | str, team: str | None = None) -> dict:
    """What a role with these checkboxes would still need, before it is saved (`limits`,
    `company_role_limits.role_limits`), and what it `gives` (`role_gives`). Changes
    nothing."""
    require_role_manager(division)
    permissions = clean(frappe.parse_json(permissions) or {})
    return {
        "limits": role_limits(permissions, team or "", division=division),
        "gives": role_gives(permissions, team or ""),
    }


@frappe.whitelist(methods=["POST"])
def save_role(
    division: str,
    role_name: str,
    permissions: dict | str,
    description: str | None = None,
    name: str | None = None,
    team: str | None = None,
) -> dict:
    """Create a role (no `name`) or change one; its people's place in the company rules,
    their ERP sales role and their job roles follow. Returns {name, erp_problems}."""
    require_role_manager(division)
    permissions = clean(frappe.parse_json(permissions) or {})
    if name:
        doc = frappe.get_doc(ROLE, name)
        if doc.division != division:
            frappe.throw(_("That role belongs to another company."))
        if doc.is_super_admin:
            frappe.throw(_("The Company Super Admin role can't be changed."))
    else:
        doc = frappe.new_doc(ROLE)
        doc.division = division
    company = frappe.get_doc(DIVISION, division)
    before = {m.user: company.erp_role_of(m) for m in company.members}
    doc.role_name = role_name
    doc.description = description
    doc.team = team or ""
    doc.set("permissions", rows(permissions))
    doc.save(ignore_permissions=True)
    return {"name": doc.name, "erp_problems": refresh_members(company, doc, before)}


def refresh_members(company, role, before: dict) -> list[str]:
    """The company's members with `role` take its new rule, ERP sales role and job roles
    (the company's save syncs those). `before`: {user: ERP sales role} as they were."""
    users = [m.user for m in company.members if m.company_role == role.name]
    if not users:
        return []
    company.save(ignore_permissions=True)
    tell_access_changed(users)
    problems = company.apply_erp_roles(users)
    after = {m.user: company.erp_role_of(m) for m in company.members}
    lost = {u: before[u] for u in users if before.get(u) and after.get(u) != before[u]}
    return problems + company.revoke_erp_access(lost)


@frappe.whitelist(methods=["POST"])
def delete_role(name: str):
    """Delete a role nobody has; the Company Super Admin role stays."""
    doc = frappe.get_doc(ROLE, name)
    require_role_manager(doc.division)
    if frappe.db.exists(MEMBER, {"company_role": name}):
        frappe.throw(_("Give its people another role first."))
    doc.delete(ignore_permissions=True)
