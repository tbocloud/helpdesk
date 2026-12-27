"""The ready-made roles made from a job role take that job role's name, so a company role
and the role it gives on the User page read the same (docs/companies.md, "Job roles").
A role the company renamed itself, or whose new name another role has, keeps its name."""

import frappe

from helpdesk.company_roles import ROLE
from helpdesk.content_team import (
    CONTENT_TEAM_ROLE,
    DM_EMPLOYEE_ROLE,
    ERP_EMPLOYEE_ROLE,
)

OLD_NAMES = {
    DM_EMPLOYEE_ROLE: "Digital team",
    CONTENT_TEAM_ROLE: "Content writer",
    ERP_EMPLOYEE_ROLE: "ERP team",
}


def execute():
    for job_role, old_name in OLD_NAMES.items():
        for role in frappe.get_all(
            ROLE,
            {"preset": job_role, "role_name": old_name},
            ["name", "division"],
        ):
            if frappe.db.exists(
                ROLE, {"division": role.division, "role_name": job_role}
            ):
                print(f"{role.division}: {job_role} is taken; {old_name} kept")
                continue
            frappe.db.set_value(
                ROLE, role.name, "role_name", job_role, update_modified=False
            )
    frappe.clear_document_cache(ROLE)
