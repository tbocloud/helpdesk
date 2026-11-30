"""The Content Calendar's Sheet as a PDF: the posts of the day, week or month on screen,
under the same filters, one row each with the columns the Sheet shows. See
docs/content-calendar.md, Sheet: PDF."""

import frappe
from frappe import _
from frappe.utils import date_diff, get_datetime, getdate, now_datetime

from helpdesk.api.content_board import user_full_names
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    CLOSED_STATUSES,
    role_teams_of,
)
from helpdesk.utils import report_brand, send_report_pdf

PDF_TEMPLATE = "helpdesk/templates/content_sheet_pdf.html"
# the Sheet's own cap (ContentCalendar.vue's monthPosts)
MAX_POSTS = 1000
# a month at most is on screen; a little over leaves room for any month
MAX_DAYS = 31
# the Sheet's people columns, in its order (constants.ts TEAM_ROLES)
TEAM_ROLES = (
    ("writer", "Writer"),
    ("designer", "Designer"),
    ("video_editor", "Video editor"),
    ("marketer", "Digital marketer"),
)
FIELDS = [
    "name",
    "title",
    "format",
    "status",
    "channel",
    "platforms",
    "customer",
    "branch",
    "special_day",
    "publish_on",
]
# the client's side of the status, as the Sheet's chip shows it (constants.ts clientApproval)
AWAITING_CLIENT = ("Client Review", "Changes Requested")
CLIENT_APPROVED = ("Head Review", "Approved", "Scheduled", "Published")


def send(
    start: str,
    end: str,
    view: bool = False,
    customer: str | None = None,
    branch: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    person: str | None = None,
):
    """Answers the request with the Sheet as an A4 landscape PDF, downloaded or (`view`)
    shown in the browser."""
    report = build(start, end, customer, branch, channel, status, person)
    brand = report_brand()
    send_report_pdf(
        PDF_TEMPLATE,
        {**report, "brand": brand, "roles": TEAM_ROLES},
        report["filename"],
        orientation="Landscape",
        inline=view,
        # room for the footer on every page; a Letter Head footer is a page-wide band
        pdf_options={
            "margin-top": "12mm",
            "margin-bottom": "48mm" if brand["letter_head_footer"] else "22mm",
        },
    )


def build(
    start, end, customer=None, branch=None, channel=None, status=None, person=None
):
    """The rows and the heading of the PDF: the posts the person may read from `start` to
    `end` (dates, both included) under the Sheet's filters."""
    if not start or not end:
        frappe.throw(_("Pick the dates to print."))
    start, end = getdate(start), getdate(end)
    if end < start:
        frappe.throw(_("The end date is before the start date."))
    if date_diff(end, start) + 1 > MAX_DAYS:
        frappe.throw(_("Print a month at most."))
    posts = posts_between(start, end, customer, branch, channel, status, person)
    teams = role_teams_of([p.name for p in posts])
    names = user_full_names(
        {u for team in teams.values() for users in team.values() for u in users}
    )
    now = now_datetime()
    rows = [row_of(post, teams.get(post.name, {}), names, now) for post in posts]
    return {
        "title": _("Content Calendar"),
        "period": period_text(start, end),
        "filters": filter_text(customer, branch, channel, status, person),
        "with_customer": not customer,
        "rows": rows,
        "truncated": len(posts) >= MAX_POSTS,
        "counts": {
            "posts": len(rows),
            "published": sum(1 for r in rows if r["status"] == "Published"),
            "missed": sum(1 for r in rows if r["missed"]),
            "awaiting": sum(1 for r in rows if r["approval"] == "awaiting"),
        },
        "filename": f"content-calendar-{start}"
        + ("" if start == end else f"-to-{end}"),
    }


def posts_between(start, end, customer, branch, channel, status, person) -> list:
    """The Sheet's query (ContentCalendar.vue's monthPosts and baseFilters), with the read
    permission the Sheet has: cancelled posts only when the status asks for them, a channel
    anywhere in the post's platforms, a person on any role."""
    filters = {
        "publish_on": ["between", [f"{start} 00:00:00", f"{end} 23:59:59"]],
        "status": status or ["!=", "Cancelled"],
    }
    if customer:
        filters["customer"] = customer
    if branch:
        filters["branch"] = branch
    if channel:
        filters["platforms"] = ["like", f"%{channel}%"]
    extra = {}
    if person:
        extra = {
            "or_filters": [
                *[[field, "=", person] for field, _label in TEAM_ROLES],
                ["HD Content Post Member", "user", "=", person],
            ],
            # filtering on the member table joins it, which repeats a post once per member
            "group_by": "`tabHD Content Post`.`name`",
        }
    return frappe.get_list(
        "HD Content Post",
        fields=FIELDS,
        filters=filters,
        order_by="`tabHD Content Post`.`publish_on` asc",
        limit_page_length=MAX_POSTS,
        **extra,
    )


def row_of(post, team: dict, names: dict, now) -> dict:
    """One post as the Sheet shows it."""
    publish_on = get_datetime(post.publish_on)
    return {
        "name": post.name,
        "when": publish_on.strftime("%a %d %b, ")
        + publish_on.strftime("%I:%M %p").lstrip("0"),
        "text": copy_of(post),
        "special_day": post.special_day,
        "client": post.branch or post.customer or "",
        "platforms": ", ".join(platforms_of(post)),
        "format": post.format or "",
        "status": post.status,
        "missed": publish_on < now and post.status not in CLOSED_STATUSES,
        "approval": approval_of(post.status),
        "people": {
            field: [names.get(u, u) for u in team.get(field, [])]
            for field, _label in TEAM_ROLES
        },
    }


def copy_of(post) -> str:
    """What a post is called: its copy's points on one line, else its post type, then its ID
    (constants.ts copyOf)."""
    points = [p.strip() for p in (post.title or "").split("\n")]
    return " · ".join(p for p in points if p) or post.format or post.name


def platforms_of(post) -> list[str]:
    """Every platform a post goes out on; older posts only have their channel."""
    return [
        p.strip()
        for p in (post.platforms or post.channel or "").split(",")
        if p.strip()
    ]


def approval_of(status: str) -> str | None:
    if status in AWAITING_CLIENT:
        return "awaiting"
    if status in CLIENT_APPROVED:
        return "approved"
    return None


def period_text(start, end) -> str:
    """ "November 2026", "23 – 29 Nov 2026" or "Mon 30 Nov 2026", as the page names it."""
    if start == end:
        return start.strftime("%a %d %b %Y")
    if start.day == 1 and getdate(frappe.utils.get_last_day(start)) == end:
        return start.strftime("%B %Y")
    if start.year != end.year:
        return f"{start.strftime('%d %b %Y')} – {end.strftime('%d %b %Y')}"
    if start.month != end.month:
        return f"{start.strftime('%d %b')} – {end.strftime('%d %b %Y')}"
    return f"{start.day} – {end.strftime('%d %b %Y')}"


def filter_text(customer, branch, channel, status, person) -> str:
    """The filters the Sheet was under, in words, for the PDF's heading."""
    parts = []
    if branch:
        parts.append(_("Branch: {0}").format(branch))
    elif customer:
        parts.append(_("Customer: {0}").format(customer))
    if channel:
        parts.append(_("Channel: {0}").format(channel))
    if status:
        parts.append(_("Status: {0}").format(_(status)))
    if person:
        parts.append(_("Person: {0}").format(frappe.utils.get_fullname(person)))
    return " · ".join(parts)
