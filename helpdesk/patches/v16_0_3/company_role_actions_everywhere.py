"""Every page now has create, edit, delete and whose records (docs/companies.md, "Roles &
permissions"). A saved role keeps working as it did: where a page had no such tick it
gets the action and the whole company's records, which is what the hub allowed then."""

import frappe

from helpdesk.company_roles import COMPANY, PERMISSION, ROLE

# what each page could be set to before: o open, c create, e edit, d delete, s whose records
BEFORE = {
    "projects": "ocdes",
    "leads": "oces",
    "content-calendar": "oce",
    "company-settings": "oe",
}


def execute():
    rows = frappe.get_all(
        PERMISSION,
        {"parenttype": ROLE, "can_open": 1},
        ["name", "feature"],
    )
    for row in rows:
        kinds = BEFORE.get(row.feature, "o")
        values = {
            f"can_{action}": 1
            for action in ("create", "edit", "delete")
            if action[0] not in kinds
        }
        if "s" not in kinds:
            values["scope"] = COMPANY
        if values:
            frappe.db.set_value(PERMISSION, row.name, values, update_modified=False)
    frappe.clear_document_cache(ROLE)
