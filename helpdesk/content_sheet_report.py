"""The Content Calendar's Sheet as a PDF: the posts of the day, week or month on screen,
under the same filters, one row each with the columns the Sheet shows. See
docs/content-calendar.md, Sheet: PDF."""

import re
from html import unescape
from itertools import zip_longest

import frappe
from frappe import _
from frappe.utils import date_diff, get_datetime, getdate, now_datetime, strip_html

from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import CLOSED_STATUSES
from helpdesk.utils import report_brand, send_report_pdf

PDF_TEMPLATE = "helpdesk/templates/content_sheet_pdf.html"
# the Sheet's own cap (ContentCalendar.vue's monthPosts)
MAX_POSTS = 1000
# a month at most is on screen; a little over leaves room for any month
MAX_DAYS = 31
# the roles the person filter looks in (constants.ts TEAM_ROLES)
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
    "concept",
    "caption",
]
# the client's side of the status, as the Sheet's chip shows it (constants.ts clientApproval)
AWAITING_CLIENT = ("Client Review", "Changes Requested")
CLIENT_APPROVED = ("Head Review", "Approved", "Scheduled", "Published")
# wkhtmltopdf prints a table row taller than the page under the repeated header, so long text
# goes on in rows of its own, each a few lines long
PIECE_CHARS = 600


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
        {**report, "brand": brand},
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
    now = now_datetime()
    rows = [row_of(number, post, now) for number, post in enumerate(posts, 1)]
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


def row_of(number: int, post, now) -> dict:
    """One post as the Sheet shows it, in the content plan's columns."""
    publish_on = get_datetime(post.publish_on)
    row = {
        "name": post.name,
        "number": number,
        "date": publish_on.strftime("%d/%m/%y"),
        "time": publish_on.strftime("%a, ")
        + publish_on.strftime("%I:%M %p").lstrip("0"),
        "special_day": post.special_day,
        "client": post.branch or post.customer or "",
        "format": post.format or "",
        "status": post.status,
        "missed": publish_on < now and post.status not in CLOSED_STATUSES,
        "approval": approval_of(post.status),
        "concept": (post.concept or "").strip(),
        "copy_text": copy_lines(post.title),
        "sub_copy": text_of(post.caption),
    }
    row["lines"] = lines_of(row)
    return row


def lines_of(row: dict) -> list[dict]:
    """The post's concept, copy and sub copy cut into page-sized pieces, as the rows it prints
    in: the first with the post's other columns, the rest holding only what goes on."""
    copy = [{"text": t} for t in pieces(row["copy_text"])]
    sub = [{"text": t, "sub": True} for t in pieces(row["sub_copy"])]
    if sub:
        sub[0]["label"] = True
    lines = zip_longest(pieces(row["concept"]), copy + sub)
    return [{"concept": c, "piece": p} for c, p in lines] or [{}]


def pieces(text: str) -> list[str]:
    """`text` in pieces of about PIECE_CHARS, cut between lines, else between words."""
    out, current = [], ""
    for line in text.split("\n") if text else []:
        while len(line) > PIECE_CHARS:
            # at a sentence's end when one is near, so the piece's last line reads whole
            cut = line.rfind(". ", PIECE_CHARS // 2, PIECE_CHARS) + 1
            cut = cut or line.rfind(" ", 0, PIECE_CHARS)
            cut = cut if cut > 0 else PIECE_CHARS
            if current:
                out.append(current)
                current = ""
            out.append(line[:cut])
            line = line[cut:].lstrip()
        if current and len(current) + len(line) + 1 > PIECE_CHARS:
            out.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        out.append(current)
    return out


def copy_lines(title: str | None) -> str:
    """The copy's points, one per line (constants.ts copyLine, without joining them)."""
    return "\n".join(p.strip() for p in (title or "").split("\n") if p.strip())


def text_of(html: str | None) -> str:
    """A Text Editor field's HTML as plain text, its paragraphs and line breaks kept."""
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", html or "")
    text = unescape(strip_html(text)).replace("\xa0", " ")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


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
