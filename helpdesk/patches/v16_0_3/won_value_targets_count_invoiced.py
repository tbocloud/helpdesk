"""Targets that counted the won value typed at Closed - Won count what was invoiced, as every
report does (docs/sales-targets.md, Progress). Past months too, as the owner asked."""

import frappe

CRITERION = "HD Sales Target Criterion"


def execute():
    rows = frappe.get_all(CRITERION, {"measure": "won_value"}, ["name", "parent"])
    if not rows:
        return
    # a target that already counts invoiced value keeps that one only: two would add up
    invoiced = set(frappe.get_all(CRITERION, {"measure": "invoiced"}, pluck="parent"))
    for row in rows:
        measure = "" if row.parent in invoiced else "invoiced"
        frappe.db.set_value(
            CRITERION, row.name, "measure", measure, update_modified=False
        )
    frappe.clear_document_cache("HD Sales Target")
