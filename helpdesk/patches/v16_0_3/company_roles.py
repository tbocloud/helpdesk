"""Every company gets the ready-made roles, and each member the one of their company rule
(docs/companies.md, "Roles & permissions")."""

import frappe

from helpdesk.company_roles import make_presets
from helpdesk.divisions import DIVISION, EMPLOYEE, MEMBER


def execute():
    for division in frappe.get_all(DIVISION, pluck="name"):
        presets = make_presets(division)
        for member in frappe.get_all(
            MEMBER,
            {"parent": division, "parenttype": DIVISION},
            ["name", "role", "company_role"],
        ):
            if not member.company_role:
                frappe.db.set_value(
                    MEMBER,
                    member.name,
                    "company_role",
                    presets.get(member.role) or presets[EMPLOYEE],
                    update_modified=False,
                )
