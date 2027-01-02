"""Learning from Postiz when a Sent post is live (docs/postiz-publishing.md, Completion).

The poll is the source of truth: every five minutes, when anything is Sent, one
`GET /posts` covers them all. The webhook only runs this sooner."""

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk.helpdesk.doctype.hd_content_publish.hd_content_publish import POSTIZ, SENT
from helpdesk.helpdesk.doctype.hd_postiz_channel.hd_postiz_channel import EXPIRED
from helpdesk.integrations.postiz.client import PostizClient, PostizError
from helpdesk.integrations.postiz.publisher import CHANNEL, PUBLISH, utc
from helpdesk.integrations.publishing import record_failure, record_published

# Postiz stores a "now" post at the minute it was made, seconds dropped
RANGE_LEAD_MINUTES = 5
# Postiz settles within about 30 minutes of starting
QUEUE_GIVE_UP_HOURS = 2
REFRESH_NEEDED = "Refresh channel needed"


def sent_rows() -> list:
    return frappe.get_all(
        PUBLISH,
        filters={"provider": POSTIZ, "status": SENT, "parenttype": "HD Content Post"},
        fields=["name", "parent", "target", "external_id", "sent_on", "postiz_channel"],
        order_by="sent_on asc",
    )


def poll_sent():
    """Scheduler and webhook: settle every Sent row from one look at Postiz."""
    rows = sent_rows()
    if not rows:
        return
    oldest = min(get_datetime(r.sent_on or now_datetime()) for r in rows)
    start = add_to_date(oldest, minutes=-RANGE_LEAD_MINUTES)
    end = add_to_date(now_datetime(), minutes=1)
    try:
        found = {
            p["id"]: p for p in PostizClient.from_settings().posts(utc(start), utc(end))
        }
    except PostizError:
        frappe.log_error(title="Postiz poll failed")  # the next run looks again
        return
    for row in rows:
        settle(row, found.get(row.external_id))


def settle(row, post: dict | None):
    if not post:
        # deleted posts and posts of deleted channels drop out of the answer
        return fail(row, _("Removed in Postiz."))
    state = post.get("state")
    if state == "PUBLISHED":
        # final: Postiz sets it with the live link, empty only on TikTok
        return record_published(row.name, {"permalink": post.get("releaseURL") or None})
    if state == "ERROR":
        error = post.get("error") or _("Postiz couldn't post it.")
        if REFRESH_NEEDED in error and row.postiz_channel:
            frappe.get_doc(CHANNEL, row.postiz_channel).mark(EXPIRED, error)
        # ERROR also means Postiz couldn't confirm the outcome, so it may be live
        return fail(row, error, may_be_live=True)
    if state == "QUEUE" and get_datetime(row.sent_on) < add_to_date(
        now_datetime(), hours=-QUEUE_GIVE_UP_HOURS
    ):
        return fail(row, _("Postiz hasn't posted it: check Postiz."))


def fail(row, message: str, may_be_live: bool = False):
    if may_be_live:
        channel = (
            frappe.db.get_value(CHANNEL, row.postiz_channel, "display_name")
            or row.target
        )
        message = "{0} {1}".format(
            message, _("Postiz may have published this: check {0}.").format(channel)
        )
    record_failure(row.name, PostizError(message))
