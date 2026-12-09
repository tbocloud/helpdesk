"""A client's Facebook and Instagram numbers for the Client report (docs/client-report.md),
from what the insights sync keeps (docs/meta-insights.md).

Who sees a client's numbers follows the content calendar: the content team's leads see
every client, the rest of the team the clients whose projects they are on. "Sync now"
follows `can_handle_credentials`, like connecting Meta."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, cstr, date_diff, getdate, today

from helpdesk.content_team import in_content_team
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    _is_content_lead,
    member_customers,
)
from helpdesk.integrations.meta import connect, insights
from helpdesk.tasky.permissions import can_handle_credentials

PLATFORMS = (insights.FACEBOOK, insights.INSTAGRAM)
# the per-day numbers the chart can show
DAY_FIELDS = ("reach", "views", "engagements")
# the per-day numbers added up for the period; the last two come from Instagram only
TOTAL_FIELDS = (*DAY_FIELDS, "profile_visits", "link_clicks")
INSTAGRAM_ONLY = {
    "profile_visits": insights.INSTAGRAM_METRICS["profile_visits"],
    "link_clicks": insights.INSTAGRAM_METRICS["link_clicks"],
}
# Instagram gives follows and unfollows only from this many followers on
FOLLOWS_FROM = 100
VIDEO_KINDS = ("Video", "Reel")
POST_FIELDS = (
    "name",
    "platform",
    "kind",
    "posted_on",
    "caption",
    "permalink",
    "thumbnail_url",
    "reach",
    "views",
    "reactions",
    "comments",
    "shares",
    "saves",
    "clicks",
    "interactions",
    "content_post",
    "insights_note",
)
# posts kept, most reach first: the page lists 10, the PDF 15
TOP_POSTS = 15
LOWEST_POSTS = 5
# the longest period one report covers
MAX_DAYS = 366


# ----------------------------------------------------------------- who sees it --


def visible_connections(user: str | None = None) -> list[dict]:
    """The Meta connections whose reach `user` may see, without anything secret."""
    user = user or frappe.session.user
    if not in_content_team(user):
        return []
    rows = frappe.get_all(
        connect.CONNECTION,
        filters={"status": ["!=", "Pending"]},
        fields=[
            "name as project",
            "customer",
            "status",
            "facebook_page_name",
            "instagram_username",
            "insights_allowed",
            "insights_synced_on",
            "insights_error",
            "insights_unavailable",
        ],
        order_by="customer asc, facebook_page_name asc",
    )
    if not _is_content_lead(user):
        mine = member_customers(user)
        rows = [r for r in rows if r.customer in mine]
    for row in rows:
        row.insights_allowed = bool(row.insights_allowed)
        row.insights_synced_on = (
            cstr(row.insights_synced_on) if row.insights_synced_on else None
        )
        row.insights_unavailable = json.loads(row.insights_unavailable or "[]")
        row.can_sync = can_handle_credentials(row.project, user)
    return rows


def require_connection(project: str) -> dict:
    row = next((r for r in visible_connections() if r.project == project), None)
    if not row:
        frappe.throw(
            _("You can't see the reach of this project."), frappe.PermissionError
        )
    return row


def clean_period(from_date: str, to_date: str):
    first, last = getdate(from_date), getdate(to_date)
    if last < first:
        frappe.throw(_("The period can't end before it starts."))
    if date_diff(last, first) >= MAX_DAYS:
        frappe.throw(_("Pick a period of a year or less."))
    return first, last


# -------------------------------------------------------------------- endpoints --


@frappe.whitelist(methods=["POST"])
def sync_now(project: str) -> dict:
    """Read the last 90 days again in the background."""
    row = require_connection(project)
    if not row.can_sync:
        frappe.throw(
            _("Only the project's managers can sync its reach."),
            frappe.PermissionError,
        )
    if not row.insights_allowed:
        frappe.throw(_("Connect Meta again and allow the insights permissions first."))
    insights.queue_sync(project)
    return {"queued": True}


# ---------------------------------------------------------------------- the report --


def build_report(connections: list[dict], first, last) -> dict:
    """The period's numbers per platform against the period just before, the days for
    the chart, the posts by reach and how each kind of post did, for one client's
    connections added together. `unavailable` names each number the report can't give,
    with the reason, so the page shows "N/A" instead of a 0 that isn't true."""
    projects = [c.project for c in connections]
    # days with numbers end yesterday; later days of the period would only draw zeros
    shown_last = min(last, getdate(add_days(today(), -1)))
    # "This week" on a Tuesday has two days of numbers: compare them with the two days
    # before, not with a whole week
    span = max(date_diff(shown_last, first) + 1, 0)
    previous_first = getdate(add_days(first, -span))
    has_instagram = any(c.instagram_username for c in connections)
    platforms = [
        p
        for p in PLATFORMS
        if p == insights.FACEBOOK or has_instagram or has_rows(projects, p)
    ]
    days_rows = merged_days(
        frappe.get_all(
            insights.DAILY,
            filters={
                "project": ["in", projects],
                "day": ["between", [previous_first, last]],
            },
            fields=[
                "platform",
                "day",
                *TOTAL_FIELDS,
                "follows",
                "unfollows",
                "followers",
            ],
            order_by="day asc",
        )
    )
    posts = frappe.get_all(
        insights.POSTS,
        filters={
            "project": ["in", projects],
            "posted_on": ["between", [f"{first} 00:00:00", f"{last} 23:59:59"]],
        },
        fields=list(POST_FIELDS),
        order_by="reach desc, posted_on desc",
    )
    days = [
        getdate(add_days(first, i))
        for i in range(max(date_diff(shown_last, first) + 1, 0))
    ]
    summaries = [
        platform_summary(platform, days_rows, posts, first, previous_first)
        for platform in platforms
    ]
    return {
        "platforms": summaries,
        "days": [str(d) for d in days],
        "series": {
            platform: daily_series(platform, days_rows, days) for platform in platforms
        },
        "posts": [post_payload(p) for p in posts[:TOP_POSTS]],
        "lowest": [post_payload(p) for p in lowest_posts(posts)],
        "post_count": len(posts),
        "content": content_totals(posts),
        "kinds": kind_summary(posts),
        "engagement_rate": engagement_rate(posts),
        "unavailable": unavailable(connections, summaries),
    }


def has_rows(projects: list[str], platform: str) -> bool:
    return bool(
        frappe.db.exists(
            insights.DAILY, {"project": ["in", projects], "platform": platform}
        )
    )


def merged_days(rows) -> list:
    """One row per platform and day: a client with several accounts on a platform (a
    branch's own Page) has them added up."""
    merged: dict = {}
    for row in rows:
        key = (row.platform, row.day)
        if key not in merged:
            merged[key] = frappe._dict(row)
            continue
        for field, value in row.items():
            if field not in ("platform", "day"):
                merged[key][field] = cint(merged[key][field]) + cint(value)
    return list(merged.values())


def platform_summary(platform, days_rows, posts, first, previous_first) -> dict:
    current = [r for r in days_rows if r.platform == platform and r.day >= first]
    previous = [
        r
        for r in days_rows
        if r.platform == platform and previous_first <= r.day < first
    ]
    mine = [p for p in posts if p.platform == platform]
    followers = latest_followers(current)
    return {
        "platform": platform,
        "current": totals(current),
        "previous": totals(previous) if previous else None,
        "followers": followers,
        # Instagram gives no follows below FOLLOWS_FROM followers
        "follows_counted": platform != insights.INSTAGRAM
        or followers is None
        or followers >= FOLLOWS_FROM,
        "followers_before": latest_followers(previous),
        "content": content_totals(mine),
        "engagement_rate": engagement_rate(mine),
    }


def totals(rows) -> dict:
    values = {field: sum(cint(r[field]) for r in rows) for field in TOTAL_FIELDS}
    values["net_follows"] = sum(cint(r.follows) - cint(r.unfollows) for r in rows)
    return values


def latest_followers(rows) -> int | None:
    """The last follower total recorded in these days; days filled in later have none."""
    counted = [r for r in rows if cint(r.followers)]
    return cint(counted[-1].followers) if counted else None


def daily_series(platform, days_rows, days) -> dict:
    by_day = {r.day: r for r in days_rows if r.platform == platform}
    return {
        field: [cint((by_day.get(day) or {}).get(field)) for day in days]
        for field in DAY_FIELDS
    }


def engagement_rate(posts) -> float | None:
    """Interactions per person reached, over the period's posts, in percent."""
    reach = sum(cint(p.reach) for p in posts)
    if not reach:
        return None
    return round(sum(cint(p.interactions) for p in posts) * 100 / reach, 1)


def content_totals(posts) -> dict:
    """What the period's posts add up to. Likes are Facebook's reactions; only Instagram
    counts saves."""
    videos = [p for p in posts if p.kind in VIDEO_KINDS]
    return {
        "posts": len(posts),
        "videos": len(videos),
        "video_views": sum(cint(p.views) for p in videos),
        "likes": sum(cint(p.reactions) for p in posts),
        "comments": sum(cint(p.comments) for p in posts),
        "shares": sum(cint(p.shares) for p in posts),
        "saves": sum(cint(p.saves) for p in posts),
    }


def lowest_posts(posts) -> list:
    """The posts that reached fewest, once there are more than the list holds; posts Meta
    has no numbers for (a Story with too few viewers) are left out."""
    if len(posts) <= LOWEST_POSTS:
        return []
    counted = [p for p in posts if not p.insights_note]
    return sorted(counted, key=lambda p: (cint(p.reach), p.posted_on))[:LOWEST_POSTS]


def unavailable(connections, summaries) -> dict:
    """{number: why the report can't give it}. A number only one platform gives is
    named only when that platform can't give it either."""
    reasons = {
        "impressions": _(
            "Meta retired impressions in 2025 (Instagram in April, Pages in November); "
            "Views replace them."
        )
    }
    instagram = next(
        (s for s in summaries if s["platform"] == insights.INSTAGRAM), None
    )
    refused = {m for c in connections for m in c.insights_unavailable}
    for field, metric in INSTAGRAM_ONLY.items():
        if not instagram:
            reasons[field] = _(
                "Only Instagram gives this number, and no Instagram account is connected."
            )
        elif metric in refused:
            reasons[field] = _("Meta no longer gives this number.")
    return reasons


def kind_summary(posts) -> list[dict]:
    kinds: dict[str, dict] = {}
    for post in posts:
        kind = kinds.setdefault(
            post.kind or "Other",
            {"kind": post.kind or "Other", "posts": 0, "reach": 0, "interactions": 0},
        )
        kind["posts"] += 1
        kind["reach"] += cint(post.reach)
        kind["interactions"] += cint(post.interactions)
    for kind in kinds.values():
        kind["average_reach"] = round(kind["reach"] / kind["posts"])
    return sorted(kinds.values(), key=lambda k: k["average_reach"], reverse=True)


def post_payload(post) -> dict:
    return {
        **post,
        "posted_on": cstr(post.posted_on) if post.posted_on else None,
    }
