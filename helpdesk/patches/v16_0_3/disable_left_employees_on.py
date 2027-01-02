import frappe


def execute():
    """A new setting of a single DocType reads as 0 on a site that already has it."""
    frappe.db.set_single_value("HD CRM Settings", "disable_left_employees", 1)
