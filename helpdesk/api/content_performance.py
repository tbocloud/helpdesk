"""Content calendar performance by employee.

A post counts for everyone on it: its writers, designers, video editors and
digital marketers, the extra people on its team included. Each post that is due
gets a delivery score:

- published on or before its publish date: 100
- published after it: 60
- its publish date has passed and it is still not published: 0
- minus 10 for every time the client asked for changes (never below 0)

Posts not due yet, and cancelled posts, are listed but not scored. Who sees
whom follows helpdesk.api.performance.visible_employees.
"""

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, getdate

from helpdesk.api.performance import check_range, resolve_scope, sees_everyone
from helpdesk.company_roles import ticked
from helpdesk.content_team import has_content_role, in_content_team
from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
    CLIENT_REVIEW,
    TASK_ROLES,
    team_of,
)
from helpdesk.work_calendar import counted_to, done_by, period_cutoff

ROLES = tuple(TASK_ROLES)
ON_TIME, LATE, MISSED = 100, 60, 0
CHANGE_PENALTY = 10
CHANGES_REQUESTED = "Changes Requested"
# where each post is on its way to the client, for the Client report
APPROVAL_STAGES = {
    "in_production": (
        "Idea",
        "Drafting",
        "Design",
        "Internal Review",
        "Manager Approved",
        "Manager Rejected",
    ),
    "with_client": (CLIENT_REVIEW,),
    "changes_requested": (CHANGES_REQUESTED,),
    "approved": ("Approved", "Scheduled"),
    "published": ("Published",),
}


def period_posts(start, end, customer: str | None = None) -> list[dict]:
    """Posts due in the period (optionally one customer's), leaving out cancelled ones."""
    Post = frappe.qb.DocType("HD Content Post")
    query = (
        frappe.qb.from_(Post)
        .select(
            Post.name,
            Post.title,
            Post.customer,
            Post.status,
            Post.format,
            Post.channel,
            Post.platforms,
            Post.publish_on,
            Post.published_on,
            Post.times_postponed,
            Post.writer,
            Post.designer,
            Post.marketer,
            Post.video_editor,
            Post.campaign,
            Post.client_decided_on,
        )
        .where(Post.publish_on[f"{start} 00:00:00":f"{end} 23:59:59"])
        .where(Post.status != "Cancelled")
        .orderby(Post.publish_on)
    )
    if customer:
        query = query.where(Post.customer == customer)
    return query.run(as_dict=True)


def extra_teams(post_names: list[str]) -> dict[str, list[dict]]:
    """The extra people on each post's team, beyond the main person per role."""
    if not post_names:
        return {}
    Member = frappe.qb.DocType("HD Content Post Member")
    rows = (
        frappe.qb.from_(Member)
        .select(Member.parent, Member.role, Member.user)
        .where(Member.parenttype == "HD Content Post")
        .where(Member.parent.isin(post_names))
        .orderby(Member.idx)
        .run(as_dict=True)
    )
    teams = defaultdict(list)
    for row in rows:
        teams[row.parent].append(row)
    return teams


def change_requests(post_names: list[str]) -> dict[str, int]:
    """How many times each post was sent back by the client, from its change history."""
    if not post_names:
        return {}
    Version = frappe.qb.DocType("Version")
    versions = (
        frappe.qb.from_(Version)
        .select(Version.docname, Version.data)
        .where(Version.ref_doctype == "HD Content Post")
        .where(Version.docname.isin(post_names))
        .where(Version.data.like(f"%{CHANGES_REQUESTED}%"))
        .run(as_dict=True)
    )
    counts: dict[str, int] = defaultdict(int)
    for version in versions:
        try:
            changed = json.loads(version.data or "{}").get("changed", [])
        except ValueError:
            continue
        new_values = {c[0]: c[2] for c in changed}
        # staff can set the status too; only the client's decision (from the
        # portal or their ERP) also stamps client_decided_on
        if (
            new_values.get("status") == CHANGES_REQUESTED
            and "client_decided_on" in new_values
        ):
            counts[version.docname] += 1
    return counts


def timing(post, today, upto=None) -> str:
    """How a post went: On time, Late, Missed, or Upcoming when not due yet.

    By date, like Late: a post has until the end of its publish day. `upto`: the last day
    counted (a past period's last day); a post published after it was not published then.
    """
    if post.status == "Published" and not (
        upto and post.published_on and getdate(post.published_on) > getdate(upto)
    ):
        if post.published_on and getdate(post.published_on) > getdate(post.publish_on):
            return "Late"
        return "On time"
    return "Missed" if getdate(post.publish_on) < today else "Upcoming"


def score(timing_: str, changes: int) -> int | None:
    """A due post's delivery score; None for posts not due yet."""
    base = {"On time": ON_TIME, "Late": LATE, "Missed": MISSED}.get(timing_)
    if base is None:
        return None
    return max(base - CHANGE_PENALTY * changes, 0)


def members(post: dict) -> set[str]:
    """Everyone on the post, whatever their role."""
    return {u for users in post["team"].values() for u in users}


def platforms_of(post) -> list[str]:
    """Every platform the post goes out on; older posts only have a channel."""
    raw = [p.strip() for p in (post.platforms or "").split(",")]
    return [p for p in raw if p] or ([post.channel] if post.channel else [])


def avg(values) -> float | None:
    """The rounded mean of the values that are set; None when none are."""
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values)) if values else None


def pct(part, whole) -> int | None:
    """A whole percent; None when there is nothing to divide by."""
    return round(part / whole * 100) if whole else None


def summarise(posts: list[dict]) -> dict:
    """The counts, rates and average score shown for a set of scored posts."""
    scored = [p for p in posts if p["score"] is not None]
    delivered = [p for p in posts if p["timing"] in ("On time", "Late")]
    return {
        "posts": len(posts),
        "published": len(delivered),
        "missed": sum(p["timing"] == "Missed" for p in posts),
        "upcoming": sum(p["timing"] == "Upcoming" for p in posts),
        "on_time": sum(p["timing"] == "On time" for p in posts),
        "on_time_pct": pct(
            sum(p["timing"] == "On time" for p in posts), len(delivered)
        ),
        "avg_score": avg(p["score"] for p in scored),
        "change_requests": sum(p["changes"] for p in posts),
        "postponed": sum(1 for p in posts if p["times_postponed"]),
    }


def scored_posts(
    start, end, customer: str | None = None, customers: set[str] | None = None
) -> list[dict]:
    """The period's posts with their timing, change requests, score and team, as the
    period ended (today while it runs); only those of `customers` when it is set."""
    today = period_cutoff(end)
    upto = counted_to(end)
    raw = [
        p
        for p in period_posts(start, end, customer)
        if customers is None or p.customer in customers
    ]
    names = [p.name for p in raw]
    changes = change_requests(names)
    extras = extra_teams(names)
    posts = []
    for p in raw:
        t = timing(p, today, upto)
        n = changes.get(p.name, 0)
        posts.append(
            {
                "name": p.name,
                "title": p.title,
                "customer": p.customer,
                "status": p.status,
                "format": p.format,
                "platforms": platforms_of(p),
                "publish_on": str(p.publish_on),
                "timing": t,
                "changes": n,
                "times_postponed": p.times_postponed or 0,
                "score": score(t, n),
                "campaign": " ".join((p.campaign or "").split()),
                "client_decided": bool(p.client_decided_on),
                "team": team_of(frappe._dict(p, extra_team=extras.get(p.name, []))),
            }
        )
    return posts


def ticked_features() -> tuple:
    """What lets in someone outside the content team: their company role's tick, which also
    shows that company's people."""
    return () if has_content_role() else ("performance",)


def check_in_content_team():
    """The report is the content calendar's, so only its team opens it, and whoever's
    company role ticks Performance."""
    if not (in_content_team() or ticked("performance")):
        frappe.throw(
            _("Only the content team can see content performance."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_content_performance(
    from_date: str,
    to_date: str,
    employee: str | None = None,
    department: str | None = None,
    for_customer: str | None = None,
) -> dict:
    """`for_customer` limits everything, the ranking included, to that customer's posts."""
    check_in_content_team()
    start, end = check_range(from_date, to_date)
    # the department narrows the ranking, not who may be opened: someone picked
    # from another department is still shown, just not ranked against this one
    everyone = resolve_scope(None, None, *ticked_features())
    people = [p for p in everyone if not department or p.department == department]
    if employee and employee not in {p.employee for p in everyone}:
        frappe.throw(
            _("You can't view this employee's performance."), frappe.PermissionError
        )

    posts = scored_posts(start, end, for_customer)

    by_user = defaultdict(list)
    for post in posts:
        for user in members(post):
            by_user[user].append(post)

    team = []
    for person in people:
        mine = by_user.get(person.user_id, [])
        if not mine:
            continue
        team.append(
            {
                "employee": person.employee,
                "employee_name": person.employee_name,
                "image": person.image,
                "designation": person.designation,
                **summarise(mine),
            }
        )
    # ranked by average score; people with nothing scored yet go last
    team.sort(
        key=lambda r: (r["avg_score"] is None, -(r["avg_score"] or 0), -r["posts"])
    )
    for rank, row in enumerate(team, start=1):
        row["rank"] = rank

    # the team's posts, each once, however many of the team worked on it
    user_of = {p.employee: p.user_id for p in people}
    team_posts = {
        post["name"]: post
        for row in team
        for post in by_user.get(user_of[row["employee"]], [])
    }
    team_summary = summarise(list(team_posts.values()))

    selected = employee or (team[0]["employee"] if team else None)
    detail = None
    if selected:
        person = next(p for p in everyone if p.employee == selected)
        mine = by_user.get(person.user_id, [])
        row = next((r for r in team if r["employee"] == selected), None)
        detail = {
            "employee": person.employee,
            "employee_name": person.employee_name,
            "image": person.image,
            "designation": person.designation,
            "rank": row["rank"] if row else None,
            "ranked_of": len(team),
            "summary": summarise(mine),
            "posts": [
                {**p, "roles": [r for r in ROLES if person.user_id in p["team"][r]]}
                for p in mine
            ],
            "channels": channel_mix(mine),
        }

    return {
        "from_date": str(start),
        "to_date": str(end),
        "team": team,
        "team_summary": team_summary,
        "detail": detail,
    }


def channel_mix(posts: list[dict]) -> list[dict]:
    """Posts and average score per platform, busiest first."""
    mix = defaultdict(list)
    for post in posts:
        for platform in post["platforms"]:
            mix[platform].append(post["score"])
    return sorted(
        (
            {"channel": c, "posts": len(scores), "avg_score": avg(scores)}
            for c, scores in mix.items()
        ),
        key=lambda r: (-r["posts"], -(r["avg_score"] or 0)),
    )


# ------------------------------------------------------------- by customer --


@frappe.whitelist()
def get_customer_performance(
    from_date: str,
    to_date: str,
    customer: str | None = None,
    department: str | None = None,
    for_customer: str | None = None,
) -> dict:
    """Content delivery per customer, and who on the team worked on each.

    `customer` picks the one shown in detail; `for_customer` limits the whole
    report to that customer.
    """
    check_in_content_team()
    start, end = check_range(from_date, to_date)
    people = resolve_scope(None, department, *ticked_features())
    person_of = {p.user_id: p for p in people}
    posts = scored_posts(start, end, for_customer)
    # people who see everyone also see posts nobody is on yet
    if department or not sees_everyone(frappe.session.user):
        posts = [p for p in posts if members(p) & person_of.keys()]

    by_customer = defaultdict(list)
    for post in posts:
        by_customer[post["customer"] or ""].append(post)

    customers = sorted(
        (
            {
                "customer": name,
                **summarise(mine),
                "people": len(contributors(mine, person_of)),
            }
            for name, mine in by_customer.items()
        ),
        key=lambda r: (-r["posts"], r["avg_score"] is None, -(r["avg_score"] or 0)),
    )

    selected = customer if customer in by_customer else None
    if selected is None and customers and customer is None:
        selected = customers[0]["customer"]
    detail = None
    if selected is not None:
        mine = by_customer[selected]
        detail = {
            "customer": selected,
            "summary": summarise(mine),
            "people": people_on(mine, person_of),
            "posts": [
                {
                    **p,
                    "team": {
                        r: [team_member(u, person_of) for u in p["team"][r]]
                        for r in ROLES
                    },
                }
                for p in mine
            ],
            "channels": channel_mix(mine),
            "formats": format_mix(mine),
        }

    return {
        "from_date": str(start),
        "to_date": str(end),
        "summary": {**summarise(posts), "customers": len(customers)},
        "customers": customers,
        "trend": trend(posts, start, end),
        "detail": detail,
    }


def contributors(posts: list[dict], person_of: dict) -> set[str]:
    """The users on these posts who are on the viewer's team."""
    return {u for p in posts for u in members(p) if u in person_of}


def people_on(posts: list[dict], person_of: dict) -> list[dict]:
    """Each team member on these posts: what they did and how it went."""
    rows = []
    for user in contributors(posts, person_of):
        person = person_of[user]
        theirs = [p for p in posts if user in members(p)]
        rows.append(
            {
                "employee": person.employee,
                "employee_name": person.employee_name,
                "image": person.image,
                "designation": person.designation,
                "roles": {r: sum(user in p["team"][r] for p in theirs) for r in ROLES},
                **summarise(theirs),
            }
        )
    return sorted(
        rows,
        key=lambda r: (r["avg_score"] is None, -(r["avg_score"] or 0), -r["posts"]),
    )


def team_member(user: str | None, person_of: dict) -> dict | None:
    """A user's name for the posts table, from the team or else from the user record."""
    if not user:
        return None
    person = person_of.get(user)
    return {
        "user": user,
        "name": person.employee_name if person else frappe.utils.get_fullname(user),
        "employee": person.employee if person else None,
    }


def format_mix(posts: list[dict]) -> list[dict]:
    """Posts per format, most used first."""
    counts = defaultdict(int)
    for post in posts:
        counts[post["format"] or _("Other")] += 1
    return sorted(
        ({"format": f, "posts": n} for f, n in counts.items()),
        key=lambda r: -r["posts"],
    )


def trend(posts: list[dict], start, end) -> dict:
    """Posts due per day (per week for periods over a month), split by how they went."""
    weekly = date_diff(end, start) > 31
    bucket_of = (lambda d: add_days(d, -d.weekday())) if weekly else (lambda d: d)
    buckets = []
    day = bucket_of(start)
    while day <= end:
        buckets.append(day)
        day = add_days(day, 7 if weekly else 1)
    counts = {b: defaultdict(int) for b in buckets}
    for post in posts:
        b = bucket_of(getdate(post["publish_on"]))
        if b in counts:
            counts[b][post["timing"]] += 1
    timings = ("On time", "Late", "Missed", "Upcoming")
    return {
        "bucket": "week" if weekly else "day",
        "dates": [str(b) for b in buckets],
        "series": {t: [counts[b][t] for b in buckets] for t in timings},
    }


# ------------------------------------------------------------ for one client --


def client_delivery(customer: str, start, end) -> dict:
    """What the calendar delivered for one client in the period, for the Client report
    (docs/client-report.md): the delivery summary, where the posts are in approval, and
    the open and overdue tasks of those posts."""
    posts = scored_posts(start, end, customer)
    stages = {
        stage: sum(p["status"] in statuses for p in posts)
        for stage, statuses in APPROVAL_STAGES.items()
    }
    return {
        "summary": summarise(posts),
        "approvals": stages,
        "tasks": open_tasks([p["name"] for p in posts], end),
    }


def open_tasks(post_names: list[str], end) -> dict:
    """The posts' tasks not done by the period's end (now while it runs), and how many of
    them are overdue (by the work calendar, so a task due on a day off isn't overdue before
    the next working day)."""
    if not post_names:
        return {"pending": 0, "overdue": 0}
    Task = frappe.qb.DocType("Task")
    rows = [
        r
        for r in (
            frappe.qb.from_(Task)
            .select(Task.exp_end_date, Task.status, Task.completed_on)
            .where(Task.content_post.isin(post_names))
            .where(Task.status != "Cancelled")
            .run(as_dict=True)
        )
        if not done_by(r.status, r.completed_on, end)
    ]
    cutoff = period_cutoff(end)
    return {
        "pending": len(rows),
        "overdue": sum(
            1 for r in rows if r.exp_end_date and getdate(r.exp_end_date) < cutoff
        ),
    }
