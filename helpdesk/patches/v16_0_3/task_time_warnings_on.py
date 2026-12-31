import frappe


def execute():
    """A new setting of a single DocType reads as 0 on a site that already has it."""
    frappe.db.set_single_value("HD Work Settings", "task_time_warnings", 1)
