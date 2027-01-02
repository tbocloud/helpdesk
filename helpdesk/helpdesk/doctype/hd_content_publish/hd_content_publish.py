# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import get_datetime

QUEUED = "Queued"
PUBLISHING = "Publishing"
# Postiz took the post and is sending it; its poll says when it is live
SENT = "Sent"
PUBLISHED = "Published"
FAILED = "Failed"
META = "Meta"
POSTIZ = "Postiz"


class HDContentPublish(Document):
    pass


def next_auto_publish(rows):
    """When the hub next sends one of these rows: the earliest of the queued rows' times,
    each the later of its publish time and its retry wait. None if nothing is scheduled."""
    return min(
        (
            max(get_datetime(t) for t in (r.publish_at, r.next_try_on) if t)
            for r in rows
            if r.status == QUEUED and r.publish_at
        ),
        default=None,
    )
