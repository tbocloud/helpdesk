# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Nothing at all has come from WhatsApp, Messenger or Instagram for a whole work day: the people
who look after the servers hear of it, once, and once more when messages come again. Meta gives no
sign when it stops calling the hub, so until now customers' messages could stay away for days
unseen (30 Dec 2026, 2 Jan 2027). docs/messages.md, "No messages are coming"."""

import frappe
from frappe import _
from frappe.utils import format_datetime, get_datetime, now_datetime

from helpdesk.work_hours import clip_to_windows, hours_between, in_work_window

ACCOUNT = "HD Messaging Account"
EVENT = "HD Chatwoot Event"
# the connections Meta brings, and the source their deliveries are logged with
SOURCES = {
    "WhatsApp": "whatsapp",
    "Messenger": "messenger",
    "Instagram": "instagram",
}
# a quiet work day is rare: the longest pause in December 2026 was about seven and a half
QUIET_WORK_HOURS = 8
# the delivery after which it went quiet, kept while the people know and nothing has come
TOLD = "messages_silence_told"


def run(now=None):
    """Every 15 minutes."""
    now = get_datetime(now or now_datetime())
    connections = frappe.get_all(
        ACCOUNT,
        filters={"enabled": 1, "connection": ["in", list(SOURCES)]},
        pluck="connection",
        distinct=True,
    )
    if not connections:
        return
    last = last_delivery([SOURCES[c] for c in connections])
    if not last:
        return  # never connected, so nothing has stopped
    told = frappe.db.get_global(TOLD)
    if told and told != str(last):
        frappe.db.set_global(TOLD, "")
        tell(
            _("Customers' messages are coming in again, since {0}.").format(
                format_datetime(last, "d MMM, HH:mm")
            )
        )
        return
    if told or not in_work_window(now) or work_hours(last, now) < QUIET_WORK_HOURS:
        return
    frappe.db.set_global(TOLD, str(last))
    tell(
        _(
            "No message has come from {0} since {1}. It may only be quiet: send a test message to TBO's number. If it doesn't show in Messages, Meta has stopped sending them to the Helpdesk."
        ).format(", ".join(sorted(connections)), format_datetime(last, "d MMM, HH:mm"))
    )


def last_delivery(sources: list[str]):
    """When Meta last called: a customer's message, or a tick on one of ours."""
    found = frappe.get_all(
        EVENT,
        filters={"source": ["in", sources]},
        pluck="creation",
        order_by="creation desc",
        limit=1,
    )
    return get_datetime(found[0]) if found else None


def work_hours(start, end) -> float:
    return sum(hours_between(piece) for piece in clip_to_windows(start, end))


def tell(subject: str):
    from helpdesk.copilot import people
    from helpdesk.copilot.pilot import _tell_managers

    if not people.tell_infra(subject, ACCOUNT):
        _tell_managers(subject, ACCOUNT)
