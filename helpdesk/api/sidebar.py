import frappe
from frappe.query_builder.functions import Count

from helpdesk import chat_messages
from helpdesk.api.meetings import approvals_waiting, is_meeting_approver
from helpdesk.content_team import sales_wall
from helpdesk.follow_ups import summary_for
from helpdesk.meeting_attention import meeting_attention
from helpdesk.utils import agent_only, assigned_names_query

NO_FOLLOW_UPS = {
    "overdue": 0,
    "escalated": 0,
    "breached": 0,
    "waiting_on_you": 0,
    "total": 0,
}


@frappe.whitelist()
@agent_only
def get_nav_counts() -> dict:
    """Counts of work waiting on the current agent, for the sidebar, and the
    follow-ups that need them (the sidebar's strip, docs/follow-ups.md), with their
    meetings' requests, reminders and loose ends (docs/meetings.md)."""
    user = frappe.session.user
    ticket = frappe.qb.DocType("HD Ticket")
    in_messages = ticket.custom_section == "Messages"
    open_ = ticket.status_category == "Open"
    counts = {
        # Support's Tickets badge leaves Meta's chats out; Messages has its own
        "tickets": _count_assigned(
            "HD Ticket", user, open_ & (ticket.custom_section.isnull() | ~in_messages)
        ),
        "messages": _count_assigned("HD Ticket", user, open_ & in_messages),
        "my_tasks": 0,
    }
    if frappe.db.table_exists("Task"):
        task = frappe.qb.DocType("Task")
        counts["my_tasks"] = _count_assigned(
            "Task", user, task.status.notin(["Completed", "Cancelled"])
        )
    counts["my_work"] = counts["my_tasks"] + _count_assigned(
        "HD Ticket", user, ticket.status_category.isin(["Open", "Paused"])
    )
    # the card also counts what the person's meetings ask of them; a Sales Employee
    # sees only that without My work ticked
    counts["follow_ups"] = {
        **(
            NO_FOLLOW_UPS
            if sales_wall("my-work", "projects", user=user)
            else summary_for(user)
        ),
        "meetings": meeting_attention(user),
    }
    counts["customer_chats"] = _customer_chats_waiting(user)
    # meetings waiting for this person's approval: the sidebar's Approvals (docs/meetings.md)
    counts["meeting_approvals"] = approvals_waiting(user)
    # an approver keeps Approvals in the sidebar, whatever their role ticks, even at 0
    waiting = counts["meeting_approvals"]
    counts["meeting_approver"] = bool(waiting) or is_meeting_approver(user)
    # Messages: chats over the response target that are mine or nobody's (docs/messages.md)
    counts["messages_overdue"] = chat_messages.overdue_count(user)
    return counts


def _customer_chats_waiting(user: str) -> int:
    """Customers' ERP chats waiting for a person, for the people who may use Customer chats."""
    from helpdesk.api import customer_chats

    if not customer_chats.can_use(user):
        return 0
    chat = frappe.qb.DocType("HDS Conversation")
    ticket = frappe.qb.DocType("HD Ticket")
    return (
        frappe.qb.from_(chat)
        .left_join(ticket)
        .on(ticket.name == chat.ticket)
        .select(Count(chat.name))
        .where(chat.channel == "ERP")
        .where(customer_chats.in_their_company(chat, ticket, user))
        .where(
            (chat.state == "Before a person")
            | ((chat.asked_for_person == 1) & (chat.state != "Closed"))
        )
        .run()[0][0]
    )


def _count_assigned(doctype: str, user: str, condition) -> int:
    """How many `doctype` records assigned to `user` match `condition`, in one query,
    the assignment matched exactly through its ToDos. A ticket counts only while its
    assignment is open, as in `_assign` (see `assigned_names_query`)."""
    table = frappe.qb.DocType(doctype)
    assigned = assigned_names_query(doctype, user, finished=doctype != "HD Ticket")
    return (
        frappe.qb.from_(table)
        .select(Count(table.name))
        .where(table.name.isin(assigned) & condition)
        .run()[0][0]
    )
