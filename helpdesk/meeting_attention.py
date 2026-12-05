"""Meetings in "Needs your attention" (docs/meetings.md, "Needs your attention").

The sidebar's card and Home's strip count, next to the follow-ups, what the person's
meetings ask of them now:

- requests: meetings they were requested to attend and haven't answered yet;
- today: their meetings still to come or under way today (the reminder);
- to_close: meetings they organised that ended but were never stopped (last 7 days);
- minutes_due: meetings they organised, completed without minutes (last 7 days).
"""

import frappe
from frappe.query_builder.functions import Count
from frappe.utils import add_days, getdate, now_datetime, nowdate

from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import (
    ACCEPTED,
    COMPLETED,
    IN_PROGRESS,
    REQUESTED,
    SCHEDULED,
)

RECENT_DAYS = 7
UNANSWERED = ("", "No reply")


def meeting_attention(user: str) -> dict:
    """{requests, today, to_close, minutes_due, total} for `user`."""
    Meeting = frappe.qb.DocType("HD Meeting")
    Attendee = frappe.qb.DocType("HD Meeting Attendee")
    email = (frappe.db.get_value("User", user, "email") or user).lower()
    now = now_datetime()
    today = getdate(nowdate())
    recent = add_days(today, -RECENT_DAYS)

    def count(query) -> int:
        return query.run()[0][0] or 0

    def mine(role_filter):
        return (
            frappe.qb.from_(Attendee)
            .select(Attendee.parent)
            .where(Attendee.parenttype == "HD Meeting")
            .where(Attendee.email == email)
            .where(role_filter)
        )

    unanswered = mine(
        (Attendee.role == REQUESTED)
        & (Attendee.response.isnull() | Attendee.response.isin(UNANSWERED))
    )
    attending = mine((Attendee.role != REQUESTED) | (Attendee.response == ACCEPTED))
    meetings = frappe.qb.from_(Meeting).select(Count(Meeting.name))

    requests = count(
        meetings.where(Meeting.name.isin(unanswered))
        .where(Meeting.status == SCHEDULED)
        .where(Meeting.ends_on > now)
    )
    today_count = count(
        meetings.where((Meeting.scheduled_by == user) | Meeting.name.isin(attending))
        .where(Meeting.status.isin([SCHEDULED, IN_PROGRESS]))
        .where(Meeting.starts_on >= today)
        .where(Meeting.starts_on < add_days(today, 1))
        .where(Meeting.ends_on > now)
    )
    to_close = count(
        meetings.where(Meeting.scheduled_by == user)
        .where(Meeting.status.isin([SCHEDULED, IN_PROGRESS]))
        .where(Meeting.ends_on <= now)
        .where(Meeting.ends_on >= recent)
    )
    Minutes = frappe.qb.DocType("HD Meeting Minutes")
    minutes_due = count(
        meetings.where(Meeting.scheduled_by == user)
        .where(Meeting.status == COMPLETED)
        .where(Meeting.ends_on >= recent)
        .where(Meeting.name.notin(frappe.qb.from_(Minutes).select(Minutes.meeting)))
    )
    return {
        "requests": requests,
        "today": today_count,
        "to_close": to_close,
        "minutes_due": minutes_due,
        "total": requests + today_count + to_close + minutes_due,
    }
