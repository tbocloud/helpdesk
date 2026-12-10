# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""Per-client delivery of planned content: what shipped, what shipped on time,
what is late, and how long clients take to approve."""

import math

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    get_datetime,
    get_first_day,
    get_last_day,
    getdate,
    now_datetime,
)

# where a post is in the workflow, grouped the way the calendar colours them
STAGES = {
    "Idea": "planning",
    "Drafting": "planning",
    "Design": "planning",
    "Internal Review": "review",
    # a manager approved it; it hasn't gone to the client yet
    "Manager Approved": "review",
    "Client Review": "review",
    "Changes Requested": "review",
    # the manager rejected it; it waits on the team to rework it
    "Manager Rejected": "review",
    "Approved": "ready",
    "Scheduled": "ready",
    "Published": "published",
}


def execute(filters=None):
    filters = frappe._dict(filters or {})
    rows = get_rows(filters)
    return get_columns(), rows, None, get_chart(rows)


def get_columns():
    def col(fieldname, label, fieldtype="Int", width=100, **extra):
        return {
            "fieldname": fieldname,
            "label": label,
            "fieldtype": fieldtype,
            "width": width,
            **extra,
        }

    return [
        col("customer", _("Customer"), "Link", 220, options="HD Customer"),
        col("health", _("Health"), "Data", 120),
        col("promised", _("Promised")),
        col("planned", _("Planned")),
        col("published", _("Published")),
        col("on_time", _("Published On Time"), width=140),
        col("late", _("Published Late"), width=120),
        col("overdue", _("Overdue")),
        col("upcoming", _("Not Due Yet")),
        col("on_time_pct", _("On Time %"), "Percent", 110),
        col("awaiting_client", _("Awaiting Client"), width=130),
        col("avg_approval_hours", _("Avg Approval (hrs)"), "Float", 150, precision=1),
        col("planning", _("Planning")),
        col("review", _("In Review")),
        col("ready", _("Ready")),
    ]


def get_rows(filters) -> list[dict]:
    post_filters = {
        "publish_on": [
            "between",
            [f"{filters.from_date} 00:00:00", f"{filters.to_date} 23:59:59"],
        ],
        # a cancelled post was never going to be delivered
        "status": ["!=", "Cancelled"],
    }
    if filters.customer:
        post_filters["customer"] = filters.customer

    # get_list applies the content visibility rules for the viewer
    posts = frappe.get_list(
        "HD Content Post",
        filters=post_filters,
        fields=[
            "customer",
            "status",
            "publish_on",
            "published_on",
            "sent_for_approval_on",
            "client_decided_on",
        ],
        limit_page_length=0,
    )

    now = now_datetime()
    by_customer: dict[str, dict] = {}
    for post in posts:
        row = by_customer.setdefault(post.customer, new_row(post.customer))
        row["planned"] += 1
        row["stages"][STAGES.get(post.status, "planning")] += 1
        if post.status == "Published":
            row["published"] += 1
            if post.published_on and getdate(post.published_on) <= getdate(
                post.publish_on
            ):
                row["on_time"] += 1
            else:
                row["late"] += 1
        elif get_datetime(post.publish_on) < now:
            row["overdue"] += 1
        else:
            row["upcoming"] += 1
        if post.status == "Client Review":
            row["awaiting_client"] += 1
        if post.sent_for_approval_on and post.client_decided_on:
            hours = (
                get_datetime(post.client_decided_on)
                - get_datetime(post.sent_for_approval_on)
            ).total_seconds() / 3600
            row["_approval_hours"].append(max(hours, 0))

    for customer, promised in promised_posts(filters, set(by_customer)).items():
        by_customer.setdefault(customer, new_row(customer))["promised"] = promised

    rows = []
    for row in sorted(by_customer.values(), key=lambda r: r["customer"] or ""):
        hours = row.pop("_approval_hours")
        # nothing published means there is no on-time rate, not a rate of 0%
        row["on_time_pct"] = percent(row["on_time"], row["published"])
        # count and sum travel with the row, so totals average over approvals, not customers
        row["approval_count"] = len(hours)
        row["approval_hours"] = sum(hours)
        row["avg_approval_hours"] = (
            round_half_up(sum(hours) / len(hours), 1) if hours else None
        )
        row["health_key"] = health_key(row)
        row["health"] = health_label(row["health_key"])
        row.update(
            {stage: row["stages"][stage] for stage in ("planning", "review", "ready")}
        )
        rows.append(row)
    return rows


def new_row(customer: str) -> dict:
    return {
        "customer": customer,
        "promised": None,
        "planned": 0,
        "published": 0,
        "on_time": 0,
        "overdue": 0,
        "awaiting_client": 0,
        "late": 0,
        "upcoming": 0,
        "stages": dict.fromkeys(set(STAGES.values()), 0),
        "_approval_hours": [],
    }


def promised_posts(filters, visible: set) -> dict[str, int]:
    """Posts each customer's monthly package promises over the period (pro rata by day).

    Customers the viewer can't see posts for are left out unless they may read packages.
    """
    package_filters = {"enabled": 1}
    if filters.customer:
        package_filters["customer"] = filters.customer
    packages = frappe.get_all(
        "HD Content Package",
        filters=package_filters,
        fields=["customer", "posts_per_month"],
    )
    sees_all = frappe.has_permission("HD Content Package", "read")
    start, end = getdate(filters.from_date), getdate(filters.to_date)
    return {
        p.customer: prorated(p.posts_per_month or 0, start, end)
        for p in packages
        if sees_all or p.customer in visible
    }


def prorated(per_month: int, start, end) -> int:
    total = 0.0
    month = get_first_day(start)
    while month <= end:
        last = get_last_day(month)
        days = (min(end, last) - max(start, month)).days + 1
        total += per_month * days / last.day
        month = add_days(last, 1)
    return round(total)


def health_label(key: str) -> str:
    """What the badge says; styling (PDF classes, page badges) uses the key,
    because the label is translated."""
    return {
        "nothing-due": _("Nothing due yet"),
        "behind": _("Behind"),
        "at-risk": _("At risk"),
        "on-track": _("On track"),
    }[key]


def health_key(row: dict) -> str:
    """How a customer's delivery stands; the page shows the same badge."""
    due = row["planned"] - row["upcoming"]
    if not due:
        return "nothing-due"
    if row["overdue"] / due >= 0.5:
        return "behind"
    if row["overdue"] or (row["on_time_pct"] or 0) < 80:
        return "at-risk"
    return "on-track"


def round_half_up(value: float, digits: int = 0) -> float | int:
    """Round exactly like the page's Math.round: 12.5 -> 13, where Python's round() gives 12."""
    scale = 10**digits
    rounded = math.floor(value * scale + 0.5)
    return rounded if digits == 0 else rounded / scale


def percent(part: int, whole: int) -> int | None:
    """A whole percent, as the page shows it; None when there is nothing to divide by."""
    return round_half_up(part / whole * 100) if whole else None


def get_chart(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    return {
        "data": {
            "labels": [r["customer"] for r in rows],
            "datasets": [
                {"name": _("Planned"), "values": [r["planned"] for r in rows]},
                {"name": _("Published"), "values": [r["published"] for r in rows]},
            ],
        },
        "type": "bar",
        "barOptions": {"spaceRatio": 0.4},
    }
