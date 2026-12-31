import frappe

from helpdesk.chat_messages import CONVERSATION, MESSAGE, TICKET, record_reply


def execute():
    """People's replies in Messages were not recorded on the chats' tickets, so answered chats
    kept escalating: record the first and the newest one on the tickets still open."""
    tickets = frappe.get_all(
        TICKET,
        filters={
            "custom_section": "Messages",
            "status_category": "Open",
            "first_responded_on": ("is", "not set"),
        },
        pluck="name",
    )
    for ticket in tickets:
        sent = frappe.get_all(
            MESSAGE,
            filters={
                "hd_ticket": str(ticket),
                "direction": "Out",
                "sender_type": "Staff",
                "kind": ("in", ["Text", "Template"]),
            },
            order_by="sent_at asc",
            pluck="sent_at",
        )
        if not sent:
            continue
        waiting_on = frappe.db.get_value(
            CONVERSATION, {"hd_ticket": str(ticket)}, "waiting_on"
        )
        frappe.db.savepoint("chat_reply")
        try:
            record_reply(str(ticket), sent[0], answered=False)
            record_reply(str(ticket), sent[-1], answered=waiting_on == "Customer")
        except Exception:  # noqa: BLE001 - one ticket must not stop the update
            frappe.db.rollback(save_point="chat_reply")
            frappe.log_error(title=f"Chat reply not recorded on ticket {ticket}")
