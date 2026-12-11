"""The Client report: a client's Facebook and Instagram numbers and what the content
calendar delivered, for a period against the one before, with a PDF for the client
(docs/client-report.md).

Who sees a client follows the content calendar: the content team's leads see every
client, the rest of the team the clients whose projects they are on."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, formatdate, getdate

from helpdesk.api.content_performance import client_delivery
from helpdesk.api.meta_insights import build_report, clean_period, visible_connections
from helpdesk.content_team import in_content_team
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    _is_content_lead,
    member_customers,
)
from helpdesk.integrations.meta import connect
from helpdesk.utils import send_report_pdf

# the PDF's side margins; Frappe sets top and bottom to 15mm when there is no header
PDF_MARGINS = {"margin-left": "10mm", "margin-right": "10mm"}
# tallest bar of the PDF's daily reach, in pixels
BAR_HEIGHT = 80
# rows of the PDF's top cities
PDF_CITIES = 10
# the best-time grid's shades, from the faintest
HEAT_LEVELS = 4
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
    """The Client report as a PDF download, to send to the client: the page's sections
    in its order, as tables where the page draws charts."""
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
            "social": social,
            "pdf": pdf_sections(social, first) if social else None,
            "calendar": calendar_rows(report["calendar"]),
        },
        f"client-report-{frappe.scrub(customer)}-{first}-to-{last}",
        # Frappe's default 15mm sides leave the cards too narrow on A4
        pdf_options=PDF_MARGINS,
    )


# ---------------------------------------------------------------------- the report --


def client_connections(customer: str) -> list:
    return [c for c in visible_connections() if c.customer == customer]


def build(customer: str, first, last) -> dict:
    connections = client_connections(customer)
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


def calendar_rows(calendar: dict) -> dict:
    """The PDF's content calendar tables, labelled here so the template only loops; no
    rows when nothing was due. A missed post or an overdue task is marked."""
    summary, approvals, tasks = (
        calendar["summary"],
        calendar["approvals"],
        calendar["tasks"],
    )
    if not summary["posts"]:
        return {"deliverables": [], "approvals": []}
    deliverables = [
        (_("Due in the period"), summary["posts"], False),
        (_("Published"), summary["published"], False),
        (_("On their planned day"), summary["on_time"], False),
        (_("Missed"), summary["missed"], bool(summary["missed"])),
        (_("Still to come"), summary["upcoming"], False),
        (_("Open tasks"), tasks["pending"], False),
        (_("Overdue tasks"), tasks["overdue"], bool(tasks["overdue"])),
    ]
    stages = [
        (_("In production"), "in_production"),
        (_("Waiting on the client"), "with_client"),
        (_("Changes requested"), "changes_requested"),
        (_("Approved or scheduled"), "approved"),
        (_("Published"), "published"),
    ]
    return {
        "deliverables": [
            {"label": label, "value": value, "alert": alert}
            for label, value, alert in deliverables
        ],
        "approvals": [
            {
                "label": label,
                "value": approvals.get(key) or 0,
                "share": round((approvals.get(key) or 0) * 100 / summary["posts"]),
            }
            for label, key in stages
        ],
    }


def pdf_sections(social: dict, first) -> dict:
    """What the PDF's social part shows beyond `build_report`, worked out the way the
    page does (docs/client-report.md#the-pdf)."""
    return {
        "compared": compared_with(first, len(social["days"])),
        "summary": summary_sentence(social),
        "cards": kpi_cards(social),
        "bars": [reach_bars(platform, social) for platform in social["series"]],
        "weeks": weekly_follows(social),
        "interactions": interaction_shares(social["platforms"]),
        "profile_notes": profile_notes(social["platforms"]),
        "best_times": best_time_grid(social["best_times"]),
        "audience": audience_tables(social["audience"].get("Instagram") or {}),
        "top_posts": pdf_posts(social["by_engagement"]),
    }


def kpi_cards(social: dict) -> list[dict]:
    """The PDF's five number cards, as the page has them: the total with its change on
    the period before, a line on what it is, and each platform's part with its own
    change."""
    platforms = social["platforms"]

    def split(value, field=None):
        return [
            {
                "platform": p["platform"],
                "value": value(p),
                "change": change_pct([p], field) if field else None,
            }
            for p in platforms
        ]

    def total(field):
        return sum(p["current"][field] for p in platforms)

    with_followers = [p for p in platforms if p["followers"] is not None]
    counted = [p for p in platforms if p["follows_counted"]]
    net = sum(p["current"]["net_follows"] for p in counted)
    rate = social["engagement_rate"]
    return [
        {
            "label": _("Total followers"),
            "value": f"{sum(p['followers'] for p in with_followers):,}"
            if with_followers
            else "—",
            "change": None,
            "sub": _("{0} new followers in the period").format(f"{net:+,}")
            if counted
            else _("Instagram gives follows only from 100 followers."),
            "split": split(
                lambda p: "—" if p["followers"] is None else f"{p['followers']:,}"
            ),
        },
        {
            "label": _("Reach"),
            "value": f"{total('reach'):,}",
            "change": change_pct(platforms, "reach"),
            "sub": _("People who saw the content"),
            "split": split(lambda p: f"{p['current']['reach']:,}", "reach"),
        },
        {
            "label": _("Views"),
            "value": f"{total('views'):,}",
            "change": change_pct(platforms, "views"),
            "sub": _("Times the content was played or shown"),
            "split": split(lambda p: f"{p['current']['views']:,}", "views"),
        },
        {
            "label": _("Engagements"),
            "value": f"{total('engagements'):,}",
            "change": change_pct(platforms, "engagements"),
            "sub": _("Likes, comments, shares and saves"),
            "split": split(lambda p: f"{p['current']['engagements']:,}", "engagements"),
        },
        {
            "label": _("Engagement rate"),
            "value": "—" if rate is None else f"{rate}%",
            "change": None,
            "sub": _("No post in this period has reach from Meta yet.")
            if rate is None
            else _("Interactions on posts per person they reached"),
            "split": split(
                lambda p: "—"
                if p["engagement_rate"] is None
                else f"{p['engagement_rate']}%"
            ),
        },
    ]


def change_pct(platforms: list[dict], field: str) -> int | None:
    """The change on the period before, over the platforms that have numbers then: one
    connected since would otherwise read as growth."""
    compared = [p for p in platforms if p["previous"]]
    before = sum(p["previous"][field] for p in compared)
    if not before:
        return None
    now = sum(p["current"][field] for p in compared)
    return round((now - before) * 100 / before)


def compared_with(first, days: int) -> str:
    if not days:
        return ""
    return _("compared with {0} to {1}").format(
        formatdate(add_days(first, -days)), formatdate(add_days(first, -1))
    )


def summary_sentence(social: dict) -> str:
    """The page's one-sentence summary: reach and its change, the platform that gave
    most of it, the top post."""
    platforms = social["platforms"]
    reach = sum(p["current"]["reach"] for p in platforms)
    pct = change_pct(platforms, "reach")
    parts = [
        _("The accounts reached {0} people.").format(f"{reach:,}")
        if pct is None
        else _("The accounts reached {0} people, {1}% on the previous period.").format(
            f"{reach:,}", f"{pct:+d}"
        )
    ]
    if len(platforms) > 1 and reach:
        lead = max(platforms, key=lambda p: p["current"]["reach"])
        parts.append(
            _("{0} gave {1}% of it.").format(
                _(lead["platform"]), round(lead["current"]["reach"] * 100 / reach)
            )
        )
    top = social["by_engagement"][0] if social["by_engagement"] else None
    if top and top["interactions"]:
        parts.append(
            _("The top post, on {0}, had {1} engagements.").format(
                _(top["platform"]), f"{top['interactions']:,}"
            )
        )
    return " ".join(parts)


def weekly_follows(social: dict) -> dict:
    """Follows per Monday-to-Sunday week, for the platforms Meta counts them on."""
    platforms = [p["platform"] for p in social["platforms"] if p["follows_counted"]]
    weeks: dict = {}
    for i, day in enumerate(social["days"]):
        day = getdate(day)
        row = weeks.setdefault(
            day - timedelta(days=day.weekday()), {p: 0 for p in platforms}  # noqa: C420
        )
        for platform in platforms:
            row[platform] += social["series"][platform]["follows"][i]
    return {
        "platforms": platforms,
        "rows": [
            {"week": formatdate(monday), "values": [row[p] for p in platforms]}
            for monday, row in weeks.items()
        ],
    }


def interaction_shares(platforms: list[dict]) -> list[dict]:
    """Each kind of interaction on the period's posts, per platform, with its share of
    that platform's interactions. Facebook counts no saves."""
    rows = []
    for field, label in (
        ("likes", _("Likes")),
        ("comments", _("Comments")),
        ("shares", _("Shares")),
        ("saves", _("Saves")),
    ):
        cells = []
        for p in platforms:
            c = p["content"]
            whole = c["likes"] + c["comments"] + c["shares"] + c["saves"]
            cells.append(
                {
                    "missing": field == "saves" and p["platform"] == "Facebook",
                    "count": c[field],
                    "share": round(c[field] * 100 / whole) if whole else 0,
                }
            )
        rows.append({"label": label, "cells": cells})
    return rows


def best_time_grid(best: dict) -> dict:
    """`best_times` as a weekday by time-of-day grid, each cell with its shade (0 to
    HEAT_LEVELS - 1, from the best rate), and the best slot."""
    hours = best["slot_hours"]
    slots = range(24 // hours)
    found = {(s["weekday"], s["slot"]): s for s in best["slots"]}
    top = max((s["rate"] for s in best["slots"]), default=0)
    weekdays = [_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun")]

    def cell(found_slot):
        if not found_slot:
            return None
        level = (
            min(HEAT_LEVELS - 1, int(found_slot["rate"] * HEAT_LEVELS / top))
            if top
            else 0
        )
        return {**found_slot, "level": level}

    winner = max(best["slots"], key=lambda s: s["rate"], default=None)
    return {
        "since": formatdate(best["since"]),
        "hours": [f"{slot * hours:02d}" for slot in slots],
        "rows": [
            {
                "day": weekdays[weekday],
                "cells": [cell(found.get((weekday, slot))) for slot in slots],
            }
            for weekday in range(7)
        ],
        "best": winner
        and {
            **winner,
            "day": weekdays[winner["weekday"]],
            "time": f"{winner['slot'] * hours:02d}:00–{(winner['slot'] + 1) * hours:02d}:00",
        },
    }


def audience_tables(audience: dict) -> list[dict]:
    """The Instagram followers by age, gender and city, each with its share; the cities
    are the PDF_CITIES largest."""
    genders = {"F": _("Women"), "M": _("Men"), "U": _("Not given")}
    tables = []
    for key, title in (
        ("age", _("Age")),
        ("gender", _("Gender")),
        ("city", _("Top cities")),
    ):
        values = audience.get(key) or {}
        whole = sum(values.values())
        items = (
            sorted(values.items())
            if key == "age"
            else sorted(values.items(), key=lambda item: -item[1])
        )
        if key == "city":
            items = items[:PDF_CITIES]
        tables.append(
            {
                "title": title,
                "rows": [
                    {
                        "label": genders.get(label, label)
                        if key == "gender"
                        else label,
                        "count": count,
                        "share": round(count * 100 / whole) if whole else 0,
                    }
                    for label, count in items
                ],
            }
        )
    return tables


def profile_notes(platforms: list[dict]) -> list[str]:
    """Why a profile action is N/A, once per reason: the same reason on both platforms
    (messages switched off) is said once."""
    notes: dict[str, list[str]] = {}
    for p in platforms:
        for field in ("profile_visits", "link_clicks", "messages"):
            reason = p["unavailable"].get(field)
            if reason and _(p["platform"]) not in notes.setdefault(reason, []):
                notes[reason].append(_(p["platform"]))
    return [f"{' and '.join(names)}: {reason}" for reason, names in notes.items()]
