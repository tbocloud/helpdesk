"""The Digital Marketing Head's monthly report (docs/dm-monthly-report.md): the Digital
department as a whole, each client and each person on the team, for one month against
the month before, with a PDF.

Every number is read from what the hub already keeps: the content calendar's posts and
their tasks, the Digital department's tasks, the Meta insights, boosts and lead ads.
A number the hub has no source for is never shown as 0: `UNAVAILABLE` names it and
says why, and the page and the PDF show N/A with that reason."""

from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    add_months,
    cint,
    date_diff,
    flt,
    fmt_money,
    formatdate,
    get_first_day,
    get_last_day,
    getdate,
    nowdate,
)

from helpdesk import report_slides as slides
from helpdesk.api import client_report
from helpdesk.api.content_performance import members, scored_posts, summarise
from helpdesk.api.meta_insights import (
    content_totals,
    engagement_rate,
    latest_followers,
    merged_days,
    totals,
    visible_connections,
)
from helpdesk.company_roles import ticked
from helpdesk.content_team import (
    DM_COORDINATOR_ROLE,
    DM_EMPLOYEE_ROLE,
    DM_HEAD_ROLE,
    in_content_team,
    is_dm_head,
)
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import member_customers
from helpdesk.integrations.meta import connect, insights
from helpdesk.tasky.permissions import CONTENT_DEPARTMENT, department_heads
from helpdesk.team_dashboard import assignees, collect, people_info
from helpdesk.team_dashboard import score as scoreboard_score
from helpdesk.team_dashboard import send_backs, tally
from helpdesk.work_calendar import done_by, period_cutoff
from helpdesk.work_reminders import SKIP

# the report's sections, as on the page; a download can hold just some of them
SECTIONS = ("department", "clients", "team")
# what a post type counts as; the team adds its own types, so they are matched by word
# (`kind_of`), and anything else is a poster
POSTER, REEL, VIDEO, WRITTEN = "poster", "reel", "video", "written"
KINDS = (POSTER, REEL, VIDEO)
WRITTEN_WORDS = ("article", "newsletter", "blog", "caption", "copy")
# which content role makes which kind: a designer designs posters, a video editor
# edits reels and videos; "All" is one task for the whole post
ROLE_KINDS = {"Designer": (POSTER,), "Video Editor": (REEL, VIDEO)}
WRITER, SHARED_ROLE, MARKETER = "Writer", "All", "marketer"
# boosts that spent money
SPENDING_BOOSTS = ("Active", "Paused", "Completed")
# how far back the opening follower count may be read from
FOLLOWER_LOOKBACK_DAYS = 62
# ratings of a person's performance %, best first
RATINGS = ((90, "Excellent"), (75, "Good"), (60, "Average"), (0, "Needs improvement"))
MONTHS_OFFERED = 12
# the most rows of each kind the page's drill-downs get, so a busy month stays light
DETAIL_LIMIT = 500

UNAVAILABLE = {
    "expenses": _(
        "Expense claims are kept on the ERP site per person, not per department, so the "
        "hub can't add up the Digital department's expenses."
    ),
    "youtube": _("YouTube isn't connected to the hub yet."),
    "google_business": _("Google Business Profile isn't connected to the hub yet."),
    "impressions": _(
        "Meta retired impressions (Instagram April 2025, Pages November 2025); Views "
        "replace them."
    ),
}


# ----------------------------------------------------------------- who sees it --


def can_see_report(user: str | None = None) -> bool:
    """The Digital Marketing Head (System Managers too) and the Digital department's
    heads: the report rates every person, so the rest of the team doesn't see it. And
    whoever's company role ticks it, for their company's clients (`only_customers`)."""
    user = user or frappe.session.user
    return leads_content(user) or ticked("dm-report", user=user)


def leads_content(user: str) -> bool:
    return in_content_team(user) and (
        is_dm_head(user) or user in department_heads(CONTENT_DEPARTMENT)
    )


def only_customers(user: str) -> set[str] | None:
    """The clients the report counts: None (all) for those who lead the content team, else
    the ones the company role's tick shows."""
    return None if leads_content(user) else member_customers(user)


def require_access():
    if not can_see_report():
        frappe.throw(
            _("Only the Digital Marketing Head can see the monthly report."),
            frappe.PermissionError,
        )


def require_customer(customer: str):
    only = only_customers(frappe.session.user)
    if only is not None and customer not in only:
        frappe.throw(_("You can't see this client's report."), frappe.PermissionError)


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist()
def get_report(
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """The month's report (`month` is "2026-12"; this month when not given), or the
    days from `from_date` to `to_date` when both are given."""
    require_access()
    return build(report_period(month, from_date, to_date))


@frappe.whitelist()
def export_pdf(
    month: str | None = None,
    customer: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    sections: str | None = None,
):
    """The period as a slide deck; with `customer`, the picked client's Client report
    for the period follows it (docs/dm-monthly-report.md#the-download). `sections`
    ("department,team") keeps to those; the Client report belongs to "clients"."""
    require_access()
    picked = slides.read_sections(sections, SECTIONS)
    first, last, custom = period = report_period(month, from_date, to_date)
    report = build(period)
    deck = dm_deck(report, picked)
    filename = "digital-marketing-report-" + (
        f"{first}-to-{last}" if custom else report["month"]
    )
    if customer and deck.has("clients"):
        require_customer(customer)
        client = client_report.build(customer, first, last)
        deck.part("clients").section(*client_report.client_heads(client, first, last))
        client_report.client_slides(deck, client, first, last)
        filename += f"-{frappe.scrub(customer)}"
    slides.send_deck(deck, _("Digital Marketing monthly report"), filename)


@frappe.whitelist()
def get_client_report(
    customer: str,
    month: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict:
    """One client's Client report for the month (or the custom range): its highlights,
    Instagram and Facebook numbers and content calendar, as the Client report gives them
    for that period (docs/dm-monthly-report.md#the-picked-client). Only the client's
    Meta accounts the viewer may see are read."""
    require_access()
    require_customer(customer)
    first, last, _custom = report_period(month, from_date, to_date)
    return {
        "insights_enabled": connect.insights_enabled(),
        "report": client_report.build(customer, first, last),
    }


def kind_labels() -> dict:
    return {POSTER: _("Posters"), REEL: _("Reels"), VIDEO: _("Videos")}


def month_label(day) -> str:
    return getdate(day).strftime("%B %Y")


def money_text(amounts: list[dict], precision: int | None = None) -> str:
    return (
        " + ".join(
            fmt_money(m["amount"], precision, currency=m["currency"]) for m in amounts
        )
        or "—"
    )


def dm_deck(report: dict, sections: set[str] | None = None) -> "slides.Deck":
    """The month as slides (helpdesk/report_slides.py), every word written here; only
    the `sections` when given."""
    d, t = report["department"], report["department"]["tasks"]
    before = d["previous"]
    month, last = report["label"], report["previous_label"]
    earlier = _("in the previous period") if report["custom"] else _("last month")
    deck = slides.Deck(
        f"{_('Digital Marketing monthly report')} · {month}",
        _("Confidential: internal management report") + " · " + month,
        sections=sections,
    )
    tone = slides.TONE_COLORS
    kinds = kind_labels()
    delivered = sum(d["kinds"][k]["delivered"] for k in kinds)
    planned = sum(d["kinds"][k]["planned"] for k in kinds)

    def pct_text(value):
        return "—" if value is None else f"{value}%"

    def was(then):
        return "{0} {1}".format("—" if then is None else then, earlier)

    deck.cover(
        _("Digital Marketing monthly report"),
        month,
        _("{0} to {1}, compared with {2}.").format(
            formatdate(report["first"]), formatdate(report["last"]), last
        ),
        [
            (_("Active clients"), d["clients"]),
            (_("Posts delivered"), delivered),
            (_("Tasks completed"), t["completed"]),
            (_("Department score"), "—" if d["score"] is None else d["score"]),
        ]
        if deck.has("department")
        else [],
    )
    deck.part("department")
    deck.tiles(
        _("The department's work"),
        _("Clients, campaigns and tasks in {0}, with {1} under each figure.").format(
            month, last
        ),
        [
            {
                "label": _("Active clients"),
                "value": d["clients"],
                "sub": was(before["clients"]),
            },
            {
                "label": _("Active campaigns"),
                "value": d["campaigns"],
                "sub": was(before["campaigns"]),
            },
            {
                "label": _("Tasks assigned"),
                "value": t["assigned"],
                "sub": was(before["tasks"]["assigned"]),
            },
            {
                "label": _("Tasks completed"),
                "value": t["completed"],
                "sub": _("{0} on time").format(t["on_time"]),
            },
            {
                "label": _("Delayed tasks"),
                "value": t["delayed"],
                "sub": _("completed after their due date"),
            },
            {
                "label": _("Pending tasks"),
                "value": t["pending"],
                "sub": _("not completed as the period ended"),
            },
            {
                "label": _("Overdue tasks"),
                "value": t["overdue"],
                "sub": _("past their due date"),
                "tone": "danger" if t["overdue"] else None,
            },
            {
                "label": _("Team productivity"),
                "value": pct_text(d["productivity_pct"]),
                "sub": was(
                    pct_text(before["productivity_pct"]),
                ),
            },
        ],
    )
    deck.tiles(
        _("Content, ads and leads"),
        _("What was delivered against the plan, and what the ads brought in."),
        [
            *(
                {
                    "label": _("{0} delivered").format(label),
                    "value": d["kinds"][kind]["delivered"],
                    "sub": _("of {0} planned").format(d["kinds"][kind]["planned"]),
                }
                for kind, label in kinds.items()
            ),
            {
                "label": _("Leads generated"),
                "value": d["leads"],
                "sub": _("from Meta lead ads · {0} {1}").format(
                    before["leads"], earlier
                ),
            },
            {
                "label": _("Ad spend"),
                "value": money_text(d["ad_spend"], 0),
                "sub": _("Meta boosts"),
            },
            {
                "label": _("Department expenses"),
                "value": _("N/A"),
                "sub": UNAVAILABLE["expenses"],
            },
            {
                "label": _("Department score"),
                "value": "—" if d["score"] is None else f"{d['score']} / 100",
                "sub": was(before["score"]),
                "tone": slides.RATING_TONES.get(rating(d["score"])),
            },
        ],
    )
    on_time_open = max(t["pending"] - t["overdue"], 0)
    undated = max(t["completed"] - t["on_time"] - t["delayed"], 0)
    deck.charts(
        _("How the tasks ended"),
        _("The tasks due, and the four parts of the department score."),
        {
            "title": _("The tasks due"),
            "kind": "donut",
            "center": _("tasks"),
            "empty": _("No task in this period."),
            "data": slides.ring(
                [
                    (_("Done on time"), t["on_time"], tone["success"]),
                    (_("Done late"), t["delayed"], tone["warning"]),
                    (_("Done, no due date"), undated, slides.STAGE_COLORS["blue"]),
                    (_("Overdue"), t["overdue"], tone["danger"]),
                    (_("Not due yet"), on_time_open, tone[None]),
                ]
            ),
        },
        {
            "title": _("Department score: {0}").format(
                "—" if d["score"] is None else f"{d['score']} / 100"
            ),
            "kind": "bars",
            "empty": "",
            "data": slides.bar_chart(
                [
                    (
                        p["label"],
                        p["value"] or 0,
                        pct_text(p["value"]),
                        slides.RATING_TONES.get(rating(p["value"]), "neutral"),
                    )
                    for p in d["score_parts"]
                ],
                top=100,
            ),
        },
    )
    clients = report["clients"]
    deck.charts(
        _("Content and leads"),
        _(
            "Posts delivered against the plan, and the clients the ads brought leads for."
        ),
        {
            "title": _("Delivered of planned"),
            "kind": "bars",
            "empty": _("No post was planned in this period."),
            "data": (
                slides.bar_chart(
                    [
                        (
                            label,
                            d["kinds"][kind]["delivered"],
                            _("{0} of {1}").format(
                                d["kinds"][kind]["delivered"],
                                d["kinds"][kind]["planned"],
                            ),
                        )
                        for kind, label in kinds.items()
                    ],
                    top=max(planned, 1),
                )
                if planned
                else []
            ),
        },
        {
            "title": _("Leads by client"),
            "kind": "bars",
            "empty": _("No lead from Meta lead ads in this period."),
            "data": slides.bar_chart(
                [
                    (c["customer"], c["leads"], str(c["leads"]))
                    for c in sorted(clients, key=lambda c: -c["leads"])[:12]
                    if c["leads"]
                ]
            ),
        },
    )
    deck.part("clients")
    deck.table(
        _("Clients"),
        _("Each client's posts, approvals, leads and spend in this period."),
        [
            {"key": "customer", "label": _("Client"), "width": "22%"},
            {"key": "published", "label": _("Published"), "num": True},
            {
                "key": "target",
                "label": _("Target") if report["custom"] else _("Monthly target"),
                "num": True,
            },
            {"key": "on_time", "label": _("On time"), "num": True},
            {"key": "approval", "label": _("Approved first time"), "num": True},
            {"key": "pending", "label": _("Pending"), "num": True},
            {"key": "leads", "label": _("Leads"), "num": True},
            {"key": "spend", "label": _("Ad spend"), "num": True},
            {"key": "score", "label": _("Score"), "num": True},
        ],
        [
            {
                "customer": c["customer"],
                "published": _("{0} of {1}").format(c["published"], c["planned_total"]),
                "target": c["target"] or "—",
                "_tone_published": (
                    tone["danger"]
                    if c["target"] and c["published"] < c["target"]
                    else None
                ),
                "on_time": pct_text(c["on_time_pct"]),
                "approval": pct_text(c["approval"]["rate"]),
                "pending": c["pending"]["posts"],
                "leads": c["leads"],
                "spend": money_text(c["ad_spend"], 0),
                "score": "—" if c["score"] is None else c["score"],
            }
            for c in clients
        ],
        _("No client had work, ads or leads in this period."),
    )
    social = [c for c in clients if c["social"]]
    if social:
        deck.table(
            _("Social media"),
            _(
                "Followers at the start and end of the period, and what the posts reached."
            ),
            [
                {"key": "customer", "label": _("Client"), "width": "22%"},
                {"key": "instagram", "label": _("Instagram followers"), "num": True},
                {"key": "facebook", "label": _("Facebook followers"), "num": True},
                {"key": "reach", "label": _("Reach"), "num": True},
                {"key": "engagements", "label": _("Engagements"), "num": True},
                {"key": "rate", "label": _("Engagement rate"), "num": True},
            ],
            [
                {
                    "customer": c["customer"],
                    "instagram": followers_text(c["social"], insights.INSTAGRAM),
                    "facebook": followers_text(c["social"], insights.FACEBOOK),
                    "reach": "{:,}".format(c["social"]["reach"] or 0),
                    "engagements": "{:,}".format(c["social"]["engagements"] or 0),
                    "rate": pct_text(c["social"]["engagement_rate"]),
                }
                for c in social
            ],
            "",
        )
    team = report["team"]
    rated = [r for r in team if r["performance"] is not None]
    deck.part("team")
    deck.charts(
        _("The team"),
        _(
            "Each person's performance (completion and on-time rates) and what they made."
        ),
        {
            "title": _("Performance"),
            "kind": "bars",
            "empty": _("Nobody had tasks in this period."),
            "data": slides.bar_chart(
                [
                    (
                        r["name"],
                        r["performance"],
                        f"{r['performance']}% · {_(r['rating'])}",
                        slides.RATING_TONES.get(r["rating"], "neutral"),
                    )
                    for r in rated[:12]
                ],
                top=100,
            ),
        },
        {
            "title": _("Content made"),
            "kind": "bars",
            "empty": _("No content task was completed in this period."),
            "data": slides.bar_chart(
                [
                    (r["name"], made, made_text(r))
                    for r, made in sorted(
                        ((r, made_total(r)) for r in team), key=lambda i: -i[1]
                    )[:12]
                    if made
                ]
            ),
        },
    )
    deck.table(
        _("Team performance"),
        _("Each person's tasks, output and performance, best first."),
        [
            {"key": "name", "label": _("Person"), "width": "18%"},
            {"key": "role", "label": _("Role"), "muted": True},
            {"key": "assigned", "label": _("Tasks"), "num": True},
            {"key": "completed", "label": _("Done"), "num": True},
            {"key": "overdue", "label": _("Overdue"), "num": True},
            {"key": "made", "label": _("Made"), "num": True},
            {"key": "revisions", "label": _("Revisions"), "num": True},
            {"key": "performance", "label": _("Performance"), "num": True},
            {"key": "rating", "label": _("Rating")},
        ],
        [
            {
                "name": r["name"],
                "role": r["designation"] or "—",
                "assigned": r["tasks"]["assigned"],
                "completed": r["tasks"]["completed"],
                "overdue": r["tasks"]["overdue"],
                "_tone_overdue": tone["danger"] if r["tasks"]["overdue"] else None,
                "made": made_total(r),
                "revisions": r["revisions"],
                "performance": pct_text(r["performance"]),
                "rating": _(r["rating"]) if r["rating"] else "—",
                "_tone_rating": tone[slides.RATING_TONES.get(r["rating"])],
            }
            for r in team
        ],
        _("Nobody had tasks in this period."),
    )
    return deck


def made_total(person: dict) -> int:
    return person["posters"] + person["reels"] + person["videos"] + person["written"]


def made_text(person: dict) -> str:
    parts = (
        (person["posters"], _("Posters")),
        (person["reels"], _("Reels")),
        (person["videos"], _("Videos")),
        (person["written"], _("Written")),
    )
    return " · ".join(f"{label} {n}" for n, label in parts if n)


def followers_text(social: dict, platform: str) -> str:
    """Opening → closing followers, with the month's growth."""
    p = (social.get("platforms") or {}).get(platform) or {}
    if p.get("closing") is None:
        return "—"
    if p.get("growth") is None:
        return "{:,}".format(p["closing"])
    return "{:,} → {:,} ({:+,})".format(p["opening"], p["closing"], p["growth"])


def month_start(month: str | None):
    """The first day of `month`; a month that hasn't started is refused."""
    today = getdate(nowdate())
    if not month:
        return get_first_day(today)
    try:
        first = getdate(f"{month}-01")
    except Exception:
        frappe.throw(_("Pick a month like 2026-12."))
    if first > today:
        frappe.throw(_("That month hasn't started yet."))
    return first


# A report's period: a calendar month, or a custom date range (the HR and Finance
# reports). The longest range taken, and a month's average length for scaling a monthly
# figure (a budget, a project's value) to a range.
MAX_RANGE_DAYS = 366
DAYS_IN_A_MONTH = 365.25 / 12


def report_period(month, from_date, to_date) -> tuple:
    """(first day, last day, custom): the date range when both ends are given, else the
    month."""
    if not (from_date or to_date):
        first = getdate(month_start(month))
        return first, getdate(get_last_day(first)), False
    if not (from_date and to_date):
        frappe.throw(_("Pick both a start and an end date."))
    first, last = getdate(from_date), getdate(to_date)
    if last < first:
        frappe.throw(_("The end date is before the start date."))
    if first > getdate(nowdate()):
        frappe.throw(_("The range hasn't started yet."))
    if date_diff(last, first) + 1 > MAX_RANGE_DAYS:
        frappe.throw(_("Pick a range of a year or less."))
    return first, last, True


def previous_period(first, last, custom: bool) -> tuple:
    """The month before, or as many days just before a custom range."""
    if not custom:
        before = getdate(get_first_day(add_months(first, -1)))
        return before, getdate(get_last_day(before))
    days = date_diff(last, first) + 1
    return getdate(add_days(first, -days)), getdate(add_days(first, -1))


def period_label(first, last, custom: bool) -> str:
    """ "December 2026", or "1 Dec – 15 Dec 2026" for a range."""
    if not custom:
        return month_label(first)

    def day(d, with_year):
        return f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if with_year else "")

    if first == last:
        return day(first, True)
    return f"{day(first, first.year != last.year)} – {day(last, True)}"


# ---------------------------------------------------------------------- the report --


def build(period: tuple) -> dict:
    """The report for `period` (report_period's first day, last day and custom)."""
    first, last, custom = period
    previous_first, previous_last = previous_period(first, last, custom)
    only = only_customers(frappe.session.user)
    current = MonthData(first, last, only)
    previous = MonthData(previous_first, previous_last, only)
    money = Money(first, last, only)
    previous_money = Money(previous.first, previous.last, only)
    social = Social(first, last)
    # a client with a connected Meta account is active even in a quiet month: its
    # followers and reach still belong in the report
    clients = current.clients() | money.customers() | social.customers()
    previous_clients = (
        previous.clients() | previous_money.customers() | social.customers()
    )
    rows = [client_row(c, current, money, social) for c in clients]
    if custom:
        scale_targets(rows, first, last)
    return {
        "month": str(first)[:7],
        "custom": custom,
        "first": str(first),
        "last": str(last),
        "label": period_label(first, last, custom),
        "previous_label": period_label(previous_first, previous_last, custom),
        "months": offered_months(),
        "insights_enabled": connect.insights_enabled(),
        "unavailable": UNAVAILABLE,
        "department": {
            **current.department(len(clients), money),
            "previous": previous.department(len(previous_clients), previous_money),
        },
        "clients": sorted(
            rows, key=lambda r: (-r["planned_total"], r["customer"].casefold())
        ),
        "team": current.team(previous),
        "details": details(current, money),
    }


def details(month: "MonthData", money: "Money") -> dict:
    """What lies behind the numbers, for the page's drill-downs: the month's tasks,
    posts and boosts in short rows (at most DETAIL_LIMIT of each, `truncated` says
    which were cut)."""
    tasks = sorted(month.tasks, key=lambda t: (t["due"] or "", t["name"]))
    posts = sorted(month.posts, key=lambda p: (p["publish_on"], p["name"]))
    boosts = sorted(money.boosts, key=lambda b: -b["share"])
    return {
        "tasks": [
            {
                key: t[key]
                for key in (
                    "name",
                    "subject",
                    "project",
                    "customer",
                    "users",
                    "due",
                    "completed_on",
                    "done",
                    "on_time",
                    "delayed",
                    "overdue",
                    "kind",
                    "revisions",
                )
            }
            | {"made": made_kind(t)}
            for t in tasks[:DETAIL_LIMIT]
        ],
        "posts": [
            {
                "name": p["name"],
                "title": p["title"],
                "customer": p["customer"],
                "kind": p["kind"],
                "publish_on": p["publish_on"],
                "timing": p["timing"],
                "campaign": p["campaign"],
                "changes": p["changes"],
            }
            for p in posts[:DETAIL_LIMIT]
        ],
        "boosts": [
            {
                "name": b["name"],
                "customer": b["customer"],
                "post": b["post"],
                "status": b["status"],
                "start_date": str(b["start_date"]),
                "end_date": str(b["end_date"]) if b["end_date"] else None,
                "currency": b["currency"] or "",
                "spend": round(b["share"], 2),
            }
            for b in boosts[:DETAIL_LIMIT]
        ],
        "campaigns": sorted(
            (
                {"customer": customer, "campaign": name}
                for (customer, _folded), name in month.campaigns().items()
            ),
            key=lambda c: ((c["customer"] or "").casefold(), c["campaign"].casefold()),
        )[:DETAIL_LIMIT],
        "truncated": [
            key
            for key, rows in (("tasks", tasks), ("posts", posts), ("boosts", boosts))
            if len(rows) > DETAIL_LIMIT
        ],
    }


def offered_months() -> list[str]:
    today = getdate(nowdate())
    return [
        str(get_first_day(add_months(today, -i)))[:7] for i in range(MONTHS_OFFERED)
    ]


def kind_of(post_type: str | None) -> str:
    """Poster, reel, video or written, from the post type's name."""
    name = (post_type or "").casefold()
    if "reel" in name:
        return REEL
    if "video" in name:
        return VIDEO
    if any(word in name for word in WRITTEN_WORDS):
        return WRITTEN
    return POSTER


def pct(part, whole) -> int | None:
    return round(part * 100 / whole) if whole else None


def average(values) -> int | None:
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values)) if values else None


def rating(performance: int | None) -> str | None:
    if performance is None:
        return None
    return next(label for floor, label in RATINGS if performance >= floor)


class MonthData:
    """A month's content posts and Digital tasks, and what they add up to; of the clients
    in `only` when it is set."""

    def __init__(self, first, last, only: set[str] | None = None):
        self.first, self.last, self.only = first, last, only
        self.posts = scored_posts(first, last, customers=only)
        for post in self.posts:
            post["kind"] = kind_of(post["format"])
        self.tasks = [
            t for t in self.load_tasks() if only is None or t["customer"] in only
        ]

    def load_tasks(self) -> list[dict]:
        """The Digital department's tasks and every content post's task due in the
        month (or, with no due date, made in it), cancelled ones left out."""
        Task = frappe.qb.DocType("Task")
        Project = frappe.qb.DocType("Project")
        Post = frappe.qb.DocType("HD Content Post")
        start, end = f"{self.first} 00:00:00", f"{self.last} 23:59:59"
        rows = (
            frappe.qb.from_(Task)
            .left_join(Project)
            .on(Project.name == Task.project)
            .left_join(Post)
            .on(Post.name == Task.content_post)
            .select(
                Task.name,
                Task.subject,
                Task.project,
                Task["_assign"],
                Task.status,
                Task.exp_start_date,
                Task.exp_end_date,
                Task.completed_on,
                Task.creation,
                Task.content_role,
                Task.reopen_count,
                Project.customer.as_("project_customer"),
                Post.customer.as_("post_customer"),
                Post.format,
            )
            .where(
                (Project.custom_department == CONTENT_DEPARTMENT)
                | Task.content_post.isnotnull()
            )
            .where(Task.status != "Cancelled")
            .where(
                Task.exp_end_date[self.first : self.last]
                | (Task.exp_end_date.isnull() & Task.creation[start:end])
            )
            .run(as_dict=True)
        )
        sent_back = send_backs([r.name for r in rows])
        # a past month as it ended: done by its last day, overdue by then
        cutoff = period_cutoff(self.last)
        tasks = []
        for r in rows:
            done = done_by(r.status, r.completed_on, self.last)
            due = getdate(r.exp_end_date) if r.exp_end_date else None
            completed = getdate(r.completed_on) if done and r.completed_on else None
            began = getdate(r.exp_start_date or r.creation)
            tasks.append(
                {
                    "name": r.name,
                    "subject": r.subject,
                    "project": r.project,
                    "due": str(due) if due else None,
                    "completed_on": str(completed) if completed else None,
                    "users": assignees(r._assign),
                    "customer": r.post_customer or r.project_customer,
                    "done": done,
                    "on_time": bool(done and due and completed and completed <= due),
                    "delayed": bool(done and due and completed and completed > due),
                    "overdue": bool(not done and due and due < cutoff),
                    "days": (
                        date_diff(completed, began)
                        if done and completed and completed >= began
                        else None
                    ),
                    "role": r.content_role,
                    "kind": kind_of(r.format) if r.format else None,
                    "revisions": sent_back.get(r.name, 0) + cint(r.reopen_count),
                }
            )
        return tasks

    # --- the department --------------------------------------------------------

    def clients(self) -> set[str]:
        return {p["customer"] for p in self.posts if p["customer"]} | {
            t["customer"] for t in self.tasks if t["customer"]
        }

    def campaigns(self) -> dict[tuple[str, str], str]:
        """Each client's campaigns in the month: those named on its posts and those
        planned in the hub (HD Content Campaign) that run in the month, keyed by
        (customer, name in any case), with the spelling seen first."""
        named = {}
        for p in self.posts:
            if p["campaign"]:
                named.setdefault(
                    (p["customer"], p["campaign"].casefold()), p["campaign"]
                )
        planned = frappe.get_all(
            "HD Content Campaign",
            filters={"status": ["!=", "Completed"]},
            fields=["customer", "campaign_name", "start_date", "end_date"],
        )
        for c in planned:
            if self.only is not None and c.customer not in self.only:
                continue
            starts = getdate(c.start_date) if c.start_date else self.first
            ends = getdate(c.end_date) if c.end_date else self.last
            if starts <= self.last and ends >= self.first:
                name = " ".join(c.campaign_name.split())
                named.setdefault((c.customer, name.casefold()), name)
        return named

    def task_counts(self, tasks: list[dict]) -> dict:
        done = [t for t in tasks if t["done"]]
        dated = sum(t["on_time"] or t["delayed"] for t in done)
        return {
            "assigned": len(tasks),
            "completed": len(done),
            "on_time": sum(t["on_time"] for t in done),
            "delayed": sum(t["delayed"] for t in done),
            "pending": len(tasks) - len(done),
            "overdue": sum(t["overdue"] for t in tasks),
            "completion_pct": pct(len(done), len(tasks)),
            "on_time_pct": pct(sum(t["on_time"] for t in done), dated),
        }

    def kind_counts(self, posts: list[dict]) -> dict:
        """Posts planned (due in the month) and delivered (published) per kind."""
        return {
            kind: {
                "planned": sum(p["kind"] == kind for p in posts),
                "delivered": sum(
                    p["kind"] == kind and p["timing"] in ("On time", "Late")
                    for p in posts
                ),
            }
            for kind in KINDS
        }

    def department(self, clients: int, money: "Money") -> dict:
        tasks = self.task_counts(self.tasks)
        delivery = summarise(self.posts)
        approval = approval_rate(self.posts)
        parts = [
            {
                "key": "completion",
                "label": _("Tasks completed"),
                "value": tasks["completion_pct"],
            },
            {
                "key": "on_time",
                "label": _("Tasks on time"),
                "value": tasks["on_time_pct"],
            },
            {
                "key": "delivery",
                "label": _("Content delivery score"),
                "value": delivery["avg_score"],
            },
            {
                "key": "approval",
                "label": _("Client approval rate"),
                "value": approval["rate"],
            },
        ]
        return {
            "clients": clients,
            "campaigns": len(self.campaigns()),
            "tasks": tasks,
            "productivity_pct": tasks["completion_pct"],
            "kinds": self.kind_counts(self.posts),
            "posts": delivery,
            "ad_spend": money.spend_total(),
            "leads": money.leads_total(),
            "score": average(p["value"] for p in parts),
            "score_parts": parts,
        }

    # --- the team --------------------------------------------------------------

    def person_tasks(self) -> dict[str, list[dict]]:
        mine = defaultdict(list)
        for t in self.tasks:
            for user in t["users"]:
                mine[user].append(t)
        return mine

    def person_posts(self) -> dict[str, list[dict]]:
        mine = defaultdict(list)
        for p in self.posts:
            for user in members(p) - set(SKIP):
                mine[user].append(p)
        return mine

    def performance(self, tasks: list[dict]) -> int | None:
        """A person's %: the average of their completion and on-time rates."""
        counts = self.task_counts(tasks)
        return average((counts["completion_pct"], counts["on_time_pct"]))

    def team(self, previous: "MonthData") -> list[dict]:
        tasks_of, posts_of = self.person_tasks(), self.person_posts()
        previous_tasks = previous.person_tasks()
        users = sorted(set(tasks_of) | set(posts_of))
        info = people_info(users)
        designations = designations_of(users)
        scores = productivity_scores(self.first, self.last)
        rows = []
        for user in users:
            tasks, posts = tasks_of.get(user, []), posts_of.get(user, [])
            done = [t for t in tasks if t["done"]]
            days = [t["days"] for t in done if t["days"] is not None]
            current = self.performance(tasks)
            before = (
                previous.performance(previous_tasks[user])
                if previous_tasks.get(user)
                else None
            )
            rows.append(
                {
                    "user": user,
                    "name": (info.get(user) or {}).get("name") or user,
                    "image": (info.get(user) or {}).get("image"),
                    "designation": designations.get(user),
                    "clients": len(
                        {t["customer"] for t in tasks if t["customer"]}
                        | {p["customer"] for p in posts if p["customer"]}
                    ),
                    "tasks": self.task_counts(tasks),
                    **made_by(done),
                    "campaigns": len(
                        {
                            (p["customer"], p["campaign"])
                            for p in posts
                            if p["campaign"] and user in p["team"][MARKETER]
                        }
                    ),
                    "revisions": sum(t["revisions"] for t in tasks),
                    "avg_days": round(sum(days) / len(days), 1) if days else None,
                    "productivity_score": scores.get(user),
                    "performance": current,
                    "rating": rating(current),
                    "previous_performance": before,
                }
            )
        rows.sort(key=lambda r: (r["performance"] is None, -(r["performance"] or 0)))
        return rows


def made_by(done: list[dict]) -> dict:
    """Posters designed, reels and videos edited and content written, from the person's
    completed content tasks."""
    counts = Counter(made_kind(t) for t in done)
    return {
        "posters": counts[POSTER],
        "reels": counts[REEL],
        "videos": counts[VIDEO],
        "written": counts[WRITTEN],
    }


def made_kind(task: dict) -> str | None:
    """What a content task makes, by its role: a designer's task on a poster is a poster
    designed, a video editor's on a reel a reel edited, a writer's any content written;
    "All" is the whole post. None when the role doesn't make the post's kind."""
    role, kind = task["role"], task["kind"]
    if role == WRITER or (role == SHARED_ROLE and kind == WRITTEN):
        return WRITTEN
    if kind in KINDS and (role == SHARED_ROLE or kind in ROLE_KINDS.get(role, ())):
        return kind
    return None


def designations_of(users: list[str]) -> dict[str, str]:
    """The person's Employee designation where the site keeps one, else their content
    role on the calendar (Writer, Designer...)."""
    from helpdesk.api.performance import employee_details

    found = {u: r.get("designation") for u, r in employee_details(users).items()}
    roles = frappe.get_all(
        "Has Role",
        filters={
            "parenttype": "User",
            "parent": ["in", users],
            "role": ["in", [DM_HEAD_ROLE, DM_COORDINATOR_ROLE, DM_EMPLOYEE_ROLE]],
        },
        fields=["parent", "role"],
    )
    for r in roles:
        found[r.parent] = found.get(r.parent) or r.role
    return {u: d for u, d in found.items() if d}


def productivity_scores(first, last) -> dict[str, float]:
    """Each person's Scoreboard score for the month (docs/team-dashboard.md), so the
    report and the Scoreboard never disagree."""
    data = collect(first, last, with_overdue=getdate(last) >= getdate(nowdate()))
    stats = tally(data, lambda row: "all").get("all", {})
    return {user: scoreboard_score(s, "month")["score"] for user, s in stats.items()}


def approval_rate(posts: list[dict]) -> dict:
    """Of the posts the client decided on, the share approved without asking for
    changes."""
    decided = [p for p in posts if p["client_decided"] or p["changes"]]
    first_time = sum(not p["changes"] for p in decided)
    return {
        "decided": len(decided),
        "first_time": first_time,
        "rate": pct(first_time, len(decided)),
    }


# ------------------------------------------------------------ ads, leads, spend --


class Money:
    """The month's boost spend and lead-ad leads, per client; of the clients in `only`
    when it is set."""

    def __init__(self, first, last, only: set[str] | None = None):
        self.first, self.last, self.only = first, last, only
        self.spend = self.load_spend()
        self.leads = self.load_leads()

    def load_spend(self) -> dict[str, dict[str, float]]:
        """{customer: {currency: spend}}. Meta reports a boost's spend for its whole run,
        so a boost that ran over two months has it shared by the days in each."""
        boosts = frappe.get_all(
            "HD Meta Boost",
            filters={
                "status": ["in", SPENDING_BOOSTS],
                "start_date": ["<=", self.last],
                "spend": [">", 0],
            },
            fields=[
                "name",
                "customer",
                "currency",
                "spend",
                "start_date",
                "end_date",
                "post",
                "status",
            ],
        )
        out = defaultdict(lambda: defaultdict(float))
        self.boosts = []
        for b in boosts:
            if self.only is not None and b.customer not in self.only:
                continue
            starts = getdate(b.start_date)
            ends = getdate(b.end_date) if b.end_date else max(starts, self.last)
            if ends < self.first:
                continue
            days = date_diff(ends, starts) + 1
            inside = date_diff(min(ends, self.last), max(starts, self.first)) + 1
            share = flt(b.spend) * inside / days
            out[b.customer or ""][b.currency or ""] += share
            self.boosts.append({**b, "share": share})
        return out

    def load_leads(self) -> dict[str, int]:
        if not frappe.db.table_exists("HD Meta Lead"):
            return {}
        Lead = frappe.qb.DocType("HD Meta Lead")
        Project = frappe.qb.DocType("Project")
        rows = (
            frappe.qb.from_(Lead)
            .left_join(Project)
            .on(Project.name == Lead.project)
            .select(Project.customer, Lead.name)
            .where(Lead.submitted_on[f"{self.first} 00:00:00":f"{self.last} 23:59:59"])
            .where(Lead.status != "Ignored")
            .run(as_dict=True)
        )
        counts = defaultdict(int)
        for r in rows:
            if self.only is None or r.customer in self.only:
                counts[r.customer or ""] += 1
        return counts

    def customers(self) -> set[str]:
        return {c for c in (*self.spend, *self.leads) if c}

    @staticmethod
    def as_list(by_currency: dict) -> list[dict]:
        return [
            {"currency": c, "amount": round(a, 2)}
            for c, a in sorted(by_currency.items())
            if a
        ]

    def spend_total(self) -> list[dict]:
        total = defaultdict(float)
        for by_currency in self.spend.values():
            for currency, amount in by_currency.items():
                total[currency] += amount
        return self.as_list(total)

    def leads_total(self) -> int:
        return sum(self.leads.values())

    def campaign_spend(self, post_campaign: dict[str, str]) -> dict:
        """{campaign: {currency: spend}} of the boosts of each campaign's posts."""
        out = defaultdict(lambda: defaultdict(float))
        for b in self.boosts:
            campaign = post_campaign.get(b["post"])
            if campaign:
                out[campaign][b["currency"] or ""] += b["share"]
        return out


# ---------------------------------------------------------------------- social --


class Social:
    """Each client's Facebook and Instagram numbers for the month, from the nightly
    Meta sync (docs/meta-insights.md), with all its accounts added together."""

    def __init__(self, first, last):
        self.first, self.last = first, last
        self.connections = [c for c in visible_connections() if c.customer]
        projects = [c.project for c in self.connections]
        self.days = (
            frappe.get_all(
                insights.DAILY,
                filters={
                    "project": ["in", projects],
                    "day": [
                        "between",
                        [add_days(first, -FOLLOWER_LOOKBACK_DAYS), last],
                    ],
                },
                fields=[
                    "project",
                    "platform",
                    "day",
                    "follows",
                    "unfollows",
                    "followers",
                    "reach",
                    "views",
                    "engagements",
                    "profile_visits",
                    "link_clicks",
                    "messages",
                ],
                order_by="day asc",
            )
            if projects
            else []
        )
        self.posts = (
            frappe.get_all(
                insights.POSTS,
                filters={
                    "project": ["in", projects],
                    "posted_on": ["between", [f"{first} 00:00:00", f"{last} 23:59:59"]],
                },
                fields=[
                    "project",
                    "platform",
                    "kind",
                    "reach",
                    "views",
                    "reactions",
                    "comments",
                    "shares",
                    "saves",
                    "interactions",
                ],
            )
            if projects
            else []
        )

    def customers(self) -> set[str]:
        return {c.customer for c in self.connections}

    def of(self, customer: str) -> dict | None:
        projects = {c.project for c in self.connections if c.customer == customer}
        if not projects:
            return None
        days = merged_days([d for d in self.days if d.project in projects])
        for d in days:
            d.day = getdate(d.day)
        posts = [p for p in self.posts if p.project in projects]
        month = [d for d in days if d.day >= self.first]
        platforms = {}
        for platform in (insights.INSTAGRAM, insights.FACEBOOK):
            opening = latest_followers(
                [d for d in days if d.platform == platform and d.day < self.first]
            )
            closing = latest_followers([d for d in month if d.platform == platform])
            platforms[platform] = {
                "opening": opening,
                "closing": closing,
                "growth": (
                    closing - opening
                    if opening is not None and closing is not None
                    else None
                ),
            }
        month_totals = totals(month)
        content = content_totals(posts)
        return {
            "accounts": len(projects),
            "synced": bool(days),
            "platforms": platforms,
            "reach": month_totals["reach"],
            "views": month_totals["views"],
            "engagements": month_totals["engagements"],
            "profile_visits": month_totals["profile_visits"],
            "link_clicks": month_totals["link_clicks"],
            "engagement_rate": engagement_rate(posts),
            "likes": content["likes"],
            "comments": content["comments"],
            "shares": content["shares"],
        }


# ---------------------------------------------------------------------- clients --


def client_row(customer: str, month: MonthData, money: Money, social: Social) -> dict:
    posts = [p for p in month.posts if p["customer"] == customer]
    tasks = [t for t in month.tasks if t["customer"] == customer]
    delivery = summarise(posts)
    spend = money.spend.get(customer, {})
    leads = money.leads.get(customer, 0)
    return {
        "customer": customer,
        "social": social.of(customer),
        "leads": leads,
        "target": monthly_target(customer),
        "published": delivery["published"],
        "planned_total": len(posts),
        "kinds": month.kind_counts(posts),
        "ad_spend": Money.as_list(spend),
        "cost_per_lead": (
            [
                {"currency": c, "amount": round(a / leads, 2)}
                for c, a in spend.items()
                if a
            ]
            if leads
            else []
        ),
        "campaigns": client_campaigns(customer, posts, money),
        "approval": approval_rate(posts),
        "pending": {
            "posts": delivery["missed"] + delivery["upcoming"],
            "missed": delivery["missed"],
            "tasks": sum(not t["done"] for t in tasks),
        },
        "score": delivery["avg_score"],
        "on_time_pct": delivery["on_time_pct"],
    }


def scale_targets(rows: list[dict], first, last):
    """A client's target is posts a month: a custom range gets its share, by days."""
    share = (date_diff(last, first) + 1) / DAYS_IN_A_MONTH
    for row in rows:
        if row["target"]:
            row["target"] = max(1, round(row["target"] * share))


def monthly_target(customer: str) -> int | None:
    """The posts a month the client's content packages promise; None without one."""
    total = sum(
        cint(n)
        for n in frappe.get_all(
            "HD Content Package",
            filters={"customer": customer, "enabled": 1},
            pluck="posts_per_month",
        )
    )
    return total or None


def client_campaigns(customer: str, posts: list[dict], money: Money) -> list[dict]:
    """Each campaign on the client's posts: posts planned, published and on time, and
    what its posts' boosts spent. Names that differ only in case are one campaign,
    under the spelling seen first."""
    by_campaign = defaultdict(list)
    spelling = {}
    for p in posts:
        if p["campaign"]:
            key = p["campaign"].casefold()
            spelling.setdefault(key, p["campaign"])
            by_campaign[key].append(p)
    spend = money.campaign_spend(
        {p["name"]: p["campaign"].casefold() for p in posts if p["campaign"]}
    )
    rows = []
    for key, mine in sorted(by_campaign.items(), key=lambda kv: -len(kv[1])):
        delivery = summarise(mine)
        rows.append(
            {
                "campaign": spelling[key],
                "planned": len(mine),
                "published": delivery["published"],
                "on_time_pct": delivery["on_time_pct"],
                "ad_spend": Money.as_list(spend.get(key, {})),
            }
        )
    return rows
