"""Customers' messages that Chatwoot delivered without a sender type were kept as Staff. A
message coming in is always the customer's: those rows become Customer (demo-tbo, 7 Dec 2026).
Running it again changes nothing."""

import frappe

MESSAGE = "HD Chat Message"


def execute():
    if not frappe.db.table_exists(MESSAGE):
        return
    frappe.db.set_value(
        MESSAGE,
        {"direction": "In", "sender_type": "Staff"},
        "sender_type",
        "Customer",
        update_modified=False,
    )
