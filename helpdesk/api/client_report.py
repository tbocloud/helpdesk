"""The Client report: a client's Facebook and Instagram numbers and what the content
calendar delivered, for a period against the one before, with a PDF for the client
(docs/client-report.md).

Who sees a client follows the content calendar: the content team's leads see every
client, the rest of the team the clients whose projects they are on."""

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, formatdate, getdate

from helpdesk import report_slides as slides
from helpdesk.api.content_performance import client_delivery
from helpdesk.api.meta_insights import build_report, clean_period, visible_connections
from helpdesk.company_roles import ticked
from helpdesk.content_team import in_content_team
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    _is_content_lead,
    member_customers,
)
from helpdesk.integrations.meta import connect

# rows of the PDF's top cities
PDF_CITIES = 10
# each platform's colour on every chart, as the page has them (--channel-*)
PLATFORM_COLORS = {"Instagram": "#b8306f", "Facebook": "#2f5fc4"}
# the column chart's width in a card that fills the slide, and in one of two side by
# side; its height fills the card
WIDE_CHART, HALF_CHART, CHART_HEIGHT = 1120, 530, 390
# the brand teal, for bars whose colour means nothing
BRAND = "#17657f"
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
    if not (in_content_team(user) or ticked("dm-report", user=user)):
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
    """The Client report as a slide deck, to send to the client or show them: the
    page's sections in its order (docs/client-report.md#the-pdf)."""
    require_client(customer)
    first, last = clean_period(from_date, to_date)
    report = build(customer, first, last)
    slides.send_deck(
        client_deck(report, first, last),
        _("Client report: {0}").format(customer),
        f"client-report-{frappe.scrub(customer)}-{first}-to-{last}",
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


def client_deck(report: dict, first, last) -> "slides.Deck":
    """The report as slides at presentation size (helpdesk/report_slides.py), every
    word written here. A client with no Meta connection gets the cover, the highlights
    and the content calendar."""
    deck = slides.Deck(*client_heads(report, first, last), large=True)
    client_slides(deck, report, first, last)
    return deck


def client_heads(report: dict, first, last) -> tuple[str, str]:
    """The client's slides' running head and foot."""
    customer = report["customer"]
    period = _("{0} to {1}").format(formatdate(first), formatdate(last))
    return f"{_('Client report')} · {customer}", f"{customer} · {period}"


def client_slides(deck, report: dict, first, last):
    """The Client report's slides, its cover first, added to `deck`: the Client
    report's own PDF and the Digital Marketing report's for a picked client."""
    customer, social = report["customer"], report["social"]
    period = _("{0} to {1}").format(formatdate(first), formatdate(last))
    compared = compared_with(first, len(social["days"])) if social else ""
    cards = kpi_cards(social) if social else []
    summary = report["calendar"]["summary"]
    deck.cover(
        _("Client report"),
        customer,
        " · ".join(filter(None, [period, compared])),
        [(c["label"], c["value"]) for c in cards[:4]]
        or [
            (_("Posts due"), summary["posts"]),
            (_("Published"), summary["published"]),
            (_("On their planned day"), summary["on_time"]),
            (_("Missed"), summary["missed"]),
        ],
    )
    deck.notes(
        _("Highlights"),
        summary_sentence(social)
        if social
        else _(
            "No social media account is connected for this client, so only the "
            "content calendar is reported."
        ),
        [
            {"text": h["text"], "tone": HIGHLIGHT_TONES[h["tone"]]}
            for h in report["highlights"]
        ]
        or [{"text": _("Nothing stood out in this period."), "tone": None}],
        {
            "success": _("Going well"),
            "warning": _("Needs attention"),
            "info": _("Worth knowing"),
            None: _("Note"),
        },
    )
    if social:
        social_slides(deck, social, report["accounts"], cards, summary)
    calendar_slide(deck, report["calendar"])
    if social:
        definitions_slide(deck, social)


# the highlights' tones as the slides draw them
HIGHLIGHT_TONES = {GOOD: "success", ATTENTION: "warning", INFO: "info"}


def chip(change: int | None) -> dict | None:
    """A change on the period before in words, ▲ or ▼ and its sign; the colour only
    adds to it."""
    if change is None:
        return None
    arrow = "▲" if change > 0 else "▼" if change < 0 else "–"
    tone = "success" if change > 0 else "danger" if change < 0 else "neutral"
    return {"text": f"{arrow} {change:+d}%", "tone": tone}


def social_slides(deck, social: dict, connections, cards: list[dict], summary: dict):
    platforms = social["platforms"]
    names = [p["platform"] for p in platforms]
    tiles = [
        {
            "label": c["label"],
            "value": c["value"],
            "sub": c["sub"],
            "chip": chip(c["change"]),
            "split": [
                {
                    "label": _(part["platform"]),
                    "value": part["value"],
                    "color": PLATFORM_COLORS[part["platform"]],
                    "chip": chip(part["change"]),
                }
                for part in c["split"]
            ],
        }
        for c in cards
    ]
    tiles.append(
        {
            "label": _("Posts published"),
            "value": f"{summary['published']} / {summary['posts']}"
            if summary["posts"]
            else "—",
            "sub": _("{0}% on their planned day").format(summary["on_time_pct"])
            if summary["on_time_pct"] is not None
            else _("No post was due in this period."),
            "tone": "danger" if summary["missed"] else None,
            "split": [
                {
                    "label": _("Missed"),
                    "value": summary["missed"],
                    "color": slides.TONE_COLORS["danger"],
                },
                {
                    "label": _("Still to come"),
                    "value": summary["upcoming"],
                    "color": slides.TONE_COLORS[None],
                },
            ]
            if summary["posts"]
            else [],
        }
    )
    deck.tiles(
        _("The numbers"),
        account_names(connections),
        tiles,
        per_row=3,
    )

    width = WIDE_CHART if len(names) == 1 else HALF_CHART
    labels = [getdate(day).strftime("%d %b") for day in social["days"]]
    deck.charts(
        _("Daily reach"),
        _("People reached each day on each platform."),
        *(
            {
                "title": _("{0} · {1} people").format(
                    _(name), f"{sum(social['series'][name]['reach']):,}"
                ),
                "kind": "columns",
                "accent": PLATFORM_COLORS[name],
                "empty": _("Nobody was reached in this period."),
                "data": slides.columns(
                    social["series"][name]["reach"],
                    labels,
                    PLATFORM_COLORS[name],
                    width,
                    CHART_HEIGHT,
                ),
            }
            for name in names
        ),
    )

    weeks = weekly_follows(social)
    deck.charts(
        _("Growth and formats"),
        _(
            "New followers in each week from Monday, and which kinds of post people "
            "engaged with."
        ),
        {
            "title": _("New followers per week"),
            "kind": "bars",
            "empty": _("Instagram gives follows only from 100 followers."),
            "data": slides.bars(
                [
                    {
                        "label": row["week"],
                        "value": sum(row["values"]),
                        "text": f"{sum(row['values']):,}",
                        "color": BRAND,
                    }
                    for row in weeks["rows"]
                ]
            )
            if weeks["platforms"]
            else [],
        },
        {
            "title": _("Engagement rate by post format"),
            "kind": "bars",
            "empty": _("No post in this period has reach from Meta yet."),
            "data": slides.bars(
                [
                    {
                        "label": f"{_(f['kind'])} · {_(f['platform'])}",
                        "value": f["rate"],
                        "text": _("{0}% · {1} posts").format(f["rate"], f["posts"]),
                        "color": PLATFORM_COLORS[f["platform"]],
                    }
                    for f in social["formats"][:8]
                ]
            ),
        },
    )

    interactions = interaction_shares(platforms)
    deck.charts(
        _("What people did"),
        _("Interactions on the period's posts. Facebook counts no saves."),
        *(
            {
                "title": _(name),
                "kind": "donut",
                "center": _("interactions"),
                "accent": PLATFORM_COLORS[name],
                "empty": _("No interaction on this period's posts."),
                "data": slides.ring(
                    [
                        (row["label"], row["cells"][i]["count"], slides.color(j))
                        for j, row in enumerate(interactions)
                        if not row["cells"][i]["missing"]
                    ]
                ),
            }
            for i, name in enumerate(names)
        ),
    )

    actions = (
        ("profile_visits", _("Profile visits")),
        ("link_clicks", _("Website clicks")),
        ("messages", _("Messages")),
    )
    deck.table(
        _("Profile actions"),
        " ".join(profile_notes(platforms))
        or _("What people did on the profile, not on a post."),
        [
            {"key": "action", "label": _("Action"), "width": "40%"},
            *({"key": p, "label": _(p), "num": True} for p in names),
        ],
        [
            {
                "action": label,
                **{
                    p["platform"]: _("N/A")
                    if field in p["unavailable"]
                    else f"{p['current'][field]:,}"
                    for p in platforms
                },
            }
            for field, label in actions
        ],
        "",
    )

    best = best_time_grid(social["best_times"])
    winner = best["best"]
    deck.heat(
        _("Best time to post"),
        _(
            "The average engagement rate of the posts made in each slot since {0}, "
            "in this site's time zone. Empty cells had no posts."
        ).format(best["since"]),
        {
            "hours": [f"{hour}:00" for hour in best["hours"]],
            "rows": [
                {
                    "day": row["day"],
                    "cells": [
                        cell and {"level": cell["level"], "text": f"{cell['rate']}%"}
                        for cell in row["cells"]
                    ],
                }
                for row in best["rows"]
            ]
            if winner
            else [],
        },
        _(
            "Best so far: {0} {1}, {2}% engagement rate ({3}). A slot with few posts "
            "is a hint, not a rule."
        ).format(
            winner["day"],
            winner["time"],
            winner["rate"],
            _("1 post")
            if winner["posts"] == 1
            else _("{0} posts").format(winner["posts"]),
        )
        if winner
        else "",
        _("No posts reached anyone in the last 90 days."),
    )

    audience_slide(deck, social)

    deck.table(
        _("Top posts"),
        _("The period's posts with the most engagements."),
        [
            {"key": "rank", "label": "#", "width": "5%"},
            {"key": "post", "label": _("Post"), "width": "34%"},
            {"key": "platform", "label": _("Platform")},
            {"key": "format", "label": _("Format"), "muted": True},
            {"key": "posted", "label": _("Posted"), "muted": True},
            {"key": "reach", "label": _("Reach"), "num": True},
            {"key": "engagements", "label": _("Engagements"), "num": True},
            {"key": "rate", "label": _("Eng. rate"), "num": True},
        ],
        [
            {
                "rank": i,
                "post": shorten(post.get("caption"), 36) or _("No caption"),
                "platform": _(post["platform"]),
                "format": _(post.get("kind") or "Other"),
                "_tone_platform": PLATFORM_COLORS[post["platform"]],
                "posted": formatdate(post["posted_on"]),
                "reach": f"{post['reach'] or 0:,}",
                "engagements": f"{post['interactions'] or 0:,}",
                "rate": f"{post['interactions'] * 100 / post['reach']:.1f}%"
                if post["reach"]
                else "—",
            }
            for i, post in enumerate(social["by_engagement"], start=1)
        ],
        _("No posts in this period."),
    )


def audience_slide(deck, social: dict):
    """The Instagram followers by age, gender and city: the reason when Meta gives none,
    and that it no longer gives Facebook's."""
    tables = {
        t["key"]: t for t in audience_tables(social["audience"].get("Instagram") or {})
    }
    unavailable = social["audience_unavailable"]
    missing = unavailable.get("Instagram") or _("Instagram hasn't given this yet.")
    instagram = PLATFORM_COLORS["Instagram"]

    def shares(key):
        return slides.bars(
            [
                {
                    "label": row["label"],
                    "value": row["share"],
                    "text": f"{row['share']}%",
                    "color": instagram,
                }
                for row in tables[key]["rows"]
            ]
        )

    deck.charts(
        _("Audience"),
        " ".join(
            filter(
                None,
                [_("Instagram followers this month."), unavailable.get("Facebook")],
            )
        ),
        {
            "title": tables["age"]["title"],
            "kind": "bars",
            "accent": instagram,
            "empty": missing,
            "data": shares("age"),
        },
        {
            "title": tables["gender"]["title"],
            "kind": "bars",
            "accent": instagram,
            "empty": missing,
            "data": shares("gender"),
        },
        {
            "title": tables["city"]["title"],
            "kind": "bars",
            "accent": instagram,
            "empty": missing,
            "data": shares("city"),
        },
    )


def calendar_slide(deck, calendar: dict):
    """What the content calendar delivered, and where the period's posts are in
    approval; a missed post or an overdue task in the danger colour."""
    summary, approvals, tasks = (
        calendar["summary"],
        calendar["approvals"],
        calendar["tasks"],
    )
    due = summary["posts"]
    danger = slides.TONE_COLORS["danger"]
    deliverables = [
        (_("Due in the period"), summary["posts"], BRAND),
        (_("Published"), summary["published"], BRAND),
        (_("On their planned day"), summary["on_time"], BRAND),
        (_("Missed"), summary["missed"], danger),
        (_("Still to come"), summary["upcoming"], BRAND),
        (_("Open tasks"), tasks["pending"], BRAND),
        (_("Overdue tasks"), tasks["overdue"], danger),
    ]
    stages = (
        (_("In production"), "in_production", slides.STAGE_COLORS["gray"]),
        (_("Waiting on the client"), "with_client", slides.STAGE_COLORS["amber"]),
        (_("Changes requested"), "changes_requested", slides.STAGE_COLORS["orange"]),
        (_("Approved or scheduled"), "approved", slides.STAGE_COLORS["blue"]),
        (_("Published"), "published", slides.STAGE_COLORS["green"]),
    )
    deck.charts(
        _("Content calendar"),
        _(
            "The client's posts due in this period, where they are in approval, "
            "and their open tasks."
        ),
        {
            "title": _("Deliverables"),
            "kind": "bars",
            "empty": _("No posts were due in this period."),
            "data": slides.bars(
                [
                    {"label": label, "value": value, "text": str(value), "color": c}
                    for label, value, c in deliverables
                ],
                top=max(due, tasks["pending"], 1),
            )
            if due
            else [],
        },
        {
            "title": _("Approval"),
            "kind": "donut",
            "center": _("posts"),
            "empty": _("No posts were due in this period."),
            "data": slides.ring(
                [(label, approvals.get(key) or 0, c) for label, key, c in stages]
            ),
        },
    )


def definitions_slide(deck, social: dict):
    deck.table(
        _("Metric definitions and notes"),
        _("Social numbers come from Meta, synced every night; they run a day behind."),
        [
            {"key": "term", "label": _("Number"), "width": "22%"},
            {"key": "meaning", "label": _("What it means")},
        ],
        [
            {"term": term, "meaning": meaning}
            for term, meaning in (
                (
                    _("Reach"),
                    _(
                        "People who saw the account's content, counted each day on "
                        "each platform; the same person on both platforms counts twice."
                    ),
                ),
                (
                    _("Views"),
                    _(
                        "Times the account's content was played or shown. Views "
                        "replace impressions, which Meta retired."
                    ),
                ),
                (
                    _("Engagements"),
                    _(
                        "Likes (Facebook's reactions), comments, shares and saves on "
                        "the whole account, each day."
                    ),
                ),
                (
                    _("Engagement rate"),
                    _("The period's posts' interactions per person they reached."),
                ),
                (
                    _("Profile actions"),
                    _(
                        "Profile visits and website clicks as each platform counts "
                        "them; messages once the client allowed Meta to share them."
                    ),
                ),
                (
                    _("Audience"),
                    _(
                        "Instagram followers this month, for accounts with 100 "
                        "followers or more. Meta no longer gives Facebook's audience."
                    ),
                ),
                (
                    _("Changes"),
                    " ".join(
                        filter(
                            None,
                            [
                                _("Against the same number of days just before."),
                                social["unavailable"].get("impressions"),
                            ],
                        )
                    ),
                ),
            )
        ],
        "",
    )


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
                "key": key,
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
