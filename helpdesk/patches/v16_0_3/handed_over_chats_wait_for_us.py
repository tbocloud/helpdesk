import frappe
from frappe.utils import add_days, now_datetime


def execute():
    """Messages chats the AI handed over in the last 30 days that no person has answered wait for
    us: the AI's hand-over line had marked them as waiting for the customer, which kept them out
    of "To answer". Their dates stay."""
    chat = frappe.qb.DocType("HD Chat Conversation")
    (
        frappe.qb.update(chat)
        .set(chat.waiting_on, "Us")
        .where(chat.status == "Open")
        .where(chat.waiting_on == "Customer")
        .where(chat.waiting_since.isnotnull())
        .where(chat.handover_reason.isnotnull() & (chat.handover_reason != ""))
        .where(chat.ai_stopped == 0)
        .where(chat.customer_last_message_at >= add_days(now_datetime(), -30))
    ).run()
