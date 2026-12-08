"""The Client report: a client's Facebook and Instagram numbers and what the content
calendar delivered, for a period against the one before, with a PDF for the client
(docs/client-report.md).

Who sees a client follows the content calendar: the content team's leads see every
client, the rest of the team the clients whose projects they are on."""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

from helpdesk.api.content_performance import client_delivery
from helpdesk.api.meta_insights import build_report, clean_period, visible_connections
from helpdesk.content_team import in_content_team
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    _is_content_lead,
    member_customers,
)
from helpdesk.integrations.meta import connect
from helpdesk.utils import send_report_pdf

# posts listed in the PDF, which goes to the client
PDF_POSTS = 15
# tallest bar of the PDF's daily reach, in pixels
BAR_HEIGHT = 80
# a change on the period before this big, either way, is a highlight
NOTABLE_CHANGE = 10
# the on-time rate that reads as good, and the one under which it needs attention
ON_TIME_GOOD, ON_TIME_LOW = 95, 80
MAX_HIGHLIGHTS = 6
GOOD, ATTENTION, INFO = "good", "attention", "info"


# ----------------------------------------------------------------- who sees it --


def visible_clients(user: str | None = None) -> list[dict]:
    """The customers with a content calendar post or a Meta connection that `user` may
    see, each with how many Meta accounts it has."""
    user = user or frappe.session.user
    if not in_content_team(user):
        return []
    Post = frappe.qb.DocType("HD Content Post")
    with_posts = (
        frappe.qb.from_(Post)
        .select(Post.customer)
        .distinct()
        .where(Post.customer.isnotnull())
        .where(Post.customer != "")
        .run(pluck=True)
    )
    accounts: dict[str, int] = {}
    for connection in visible_connections(user):
        if connection.customer:
            accounts[connection.customer] = accounts.get(connection.customer, 0) + 1
    names = set(with_posts) | set(accounts)
    if not _is_content_lead(user):
        names &= member_customers(user)
    return [
        {"customer": name, "accounts": accounts.get(name, 0)}
        for name in sorted(names, key=str.casefold)
    ]


def require_client(customer: str):
    if not any(c["customer"] == customer for c in visible_clients()):
        frappe.throw(_("You can't see this client's report."), frappe.PermissionError)


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_client_report(
    from_date: str, to_date: str, customer: str | None = None
) -> dict:
    """The clients the viewer can pick from and, for the picked one (or the first), the
    period's report."""
    first, last = clean_period(from_date, to_date)
    clients = visible_clients()
    names = [c["customer"] for c in clients]
    if customer and customer not in names:
        frappe.throw(_("You can't see this client's report."), frappe.PermissionError)
    selected = customer or (names[0] if names else None)
    return {
        "insights_enabled": connect.insights_enabled(),
        "clients": clients,
        "selected": selected,
        "report": build(selected, first, last) if selected else None,
    }


@frappe.whitelist()
def export_pdf(customer: str, from_date: str, to_date: str):
    """The Client report as a PDF download, to send to the client."""
    require_client(customer)
    first, last = clean_period(from_date, to_date)
    report = build(customer, first, last)
    social = report["social"]
    send_report_pdf(
        "helpdesk/templates/client_report_pdf.html",
        {
            "title": _("Client report"),
            "customer": customer,
            "accounts": account_names(report["accounts"]),
            "period": _("{0} to {1}").format(formatdate(first), formatdate(last)),
            "report": report,
            "bars": [reach_bars(p, social) for p in social["series"]] if social else [],
            "top_posts": pdf_posts(social["posts"][:PDF_POSTS]) if social else [],
            "lowest_posts": pdf_posts(social["lowest"]) if social else [],
        },
        f"client-report-{frappe.scrub(customer)}-{first}-to-{last}",
    )


# ---------------------------------------------------------------------- the report --


def build(customer: str, first, last) -> dict:
    connections = [c for c in visible_connections() if c.customer == customer]
    social = build_report(connections, first, last) if connections else None
    calendar = client_delivery(customer, first, last)
    return {
        "customer": customer,
        "accounts": connections,
        "social": social,
        "calendar": calendar,
        "highlights": highlights(social, calendar),
    }


def highlights(social: dict | None, calendar: dict) -> list[dict]:
    """The few things worth saying about the period, each in words with a tone: what
    grew or fell, the best post, and what needs doing in the calendar."""
    lines = []
    if social:
        lines += social_highlights(social)
    summary, approvals, tasks = (
        calendar["summary"],
        calendar["approvals"],
        calendar["tasks"],
    )
    if summary["missed"]:
        lines.append(
            line(
                ATTENTION,
                _("Posts that missed their planned day: {0}.").format(
                    summary["missed"]
                ),
            )
        )
    if approvals["with_client"]:
        lines.append(
            line(
                INFO,
                _("Posts waiting on the client's approval: {0}.").format(
                    approvals["with_client"]
                ),
            )
        )
    if tasks["overdue"]:
        lines.append(line(ATTENTION, _("Overdue tasks: {0}.").format(tasks["overdue"])))
    rate = summary["on_time_pct"]
    if rate is not None:
        tone = (
            GOOD if rate >= ON_TIME_GOOD else ATTENTION if rate < ON_TIME_LOW else INFO
        )
        lines.append(
            line(
                tone,
                _("{0}% of published posts went out on their planned day.").format(
                    rate
                ),
            )
        )
    return lines[:MAX_HIGHLIGHTS]


def social_highlights(social: dict) -> list[dict]:
    lines = []
    platforms = social["platforms"]
    labels = {"reach": _("Reach"), "engagements": _("Engagements")}
    # only platforms with numbers in the period before: one connected since would
    # otherwise read as growth
    compared = [p for p in platforms if p["previous"]]
    for field, label in labels.items():
        now = sum(p["current"][field] for p in compared)
        before = sum(p["previous"][field] for p in compared)
        if not before:
            continue
        change = round((now - before) * 100 / before)
        if change >= NOTABLE_CHANGE:
            lines.append(
                line(GOOD, _("{0} up {1}% on the period before.").format(label, change))
            )
        elif change <= -NOTABLE_CHANGE:
            lines.append(
                line(
                    ATTENTION,
                    _("{0} down {1}% on the period before.").format(label, -change),
                )
            )
    net = sum(p["current"]["net_follows"] for p in platforms if p["follows_counted"])
    if net > 0:
        lines.append(line(GOOD, _("New followers: {0}.").format(f"{net:,}")))
    elif net < 0:
        lines.append(
            line(
                ATTENTION,
                _("Unfollows outnumbered follows by {0}.").format(f"{-net:,}"),
            )
        )
    best = social["posts"][0] if social["posts"] else None
    if best and best.get("reach"):
        lines.append(
            line(
                INFO,
                _('Best post: "{0}" on {1}, reaching {2} people.').format(
                    shorten(best.get("caption")) or _(best.get("kind") or "Other"),
                    _(best["platform"]),
                    f"{best['reach']:,}",
                ),
            )
        )
    return lines


def line(tone: str, text: str) -> dict:
    return {"tone": tone, "text": text}


def shorten(text: str | None, size: int = 60) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


# ------------------------------------------------------------------------- the PDF --


def account_names(connections) -> str:
    names = []
    for c in connections:
        names.append(_("Facebook: {0}").format(c.facebook_page_name))
        if c.instagram_username:
            names.append(_("Instagram: @{0}").format(c.instagram_username))
    return " · ".join(names)


def reach_bars(platform: str, social: dict) -> dict:
    """Daily reach as bar heights for the PDF, which can't draw the page's chart. Every
    seventh day carries its date under the bar."""
    values = social["series"][platform]["reach"]
    top = max(values, default=0)
    return {
        "platform": platform,
        "top": top,
        "bars": [
            {
                "label": getdate(day).strftime("%d %b"),
                "value": value,
                "height": round(value * BAR_HEIGHT / top) if top else 0,
                "marked": i % 7 == 0,
            }
            for i, (day, value) in enumerate(zip(social["days"], values))
        ],
    }


def pdf_posts(posts: list[dict]) -> list[dict]:
    return [{**post, "posted": formatdate(post["posted_on"])} for post in posts]
