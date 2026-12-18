import frappe

from helpdesk.inbox_purposes import route_all_waiting


def execute():
    """The open Messages chats that came in before their purpose had a team (or before a front
    desk was set) and went to nobody get the team's person now, as they would on Read again (the
    owner, 18 Dec 2026). Nothing while purposes are off or no team is set; a chat that can't be
    routed is logged and left, so the migrate goes on."""
    try:
        route_all_waiting()
    except Exception:  # noqa: BLE001 - the deploy must not stop for a chat's route
        frappe.log_error(title="Waiting Messages chats not routed at the migrate")
