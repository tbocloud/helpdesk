# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Needs me (docs/needs-me.md): one list of what waits for this person, and the news apart.

**Needs me** is read from the work itself, not from notices: the customers' chats and tickets that
wait for this person's reply, their tasks due today or late, what waits for their approval, and
where someone mentioned them. Each thing is there once, however many messages it has, and leaves
when it is done; it can't be cleared away. Whoever watches the chats (`chat_watch`) also has those
nobody took, and the person to tell of a late reply has those that waited that long.

**News** is every other unread notice, one line per kind. Nothing to do there, so it can be cleared
at once.
"""

from datetime import timedelta
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, Count, Max
from frappe.utils import (
    add_days,
    cint,
    get_datetime,
    get_fullname,
    getdate,
    now_datetime,
    nowdate,
    strip_html,
)

from helpdesk import ai_receptionist, chat_messages, chat_watch
from helpdesk.api import customer_chats, home, meetings, messages_waiting, work
from helpdesk.content_team import sales_wall
from helpdesk.utils import agent_only, assigned_to_filter
from helpdesk.work_reminders import helpdesk_path

NOTIFICATION = "HD Notification"
TICKET = "HD Ticket"
# what a chat may wait when no response target is set
USUAL_TARGET = 60
# of each kind; the counts are of all found
SHOWN = 50
MENTION_DAYS = 30
# the newest unread notices looked through for each kind's examples
SAMPLED = 300
EXAMPLES = 5
MENTION = "Mention"
# the order within "past the time" and "today": someone outside waits first
KINDS = ("chat", "ticket", "mention", "approval", "task")


@frappe.whitelist()
@agent_only
def get_needs_me() -> dict:
    """{items, counts, news, notices}: late things first, customers before the rest."""
    user = frappe.session.user
    items = [
        *_chats(user),
        *_mentions(user),
    ]
    if not sales_wall("my-work", "projects", user=user):
        # tickets and project work aren't a salesperson's (docs/departments.md)
        items += [*_tickets(user), *_approvals(user), *_tasks(user)]
    items.sort(key=_order)
    shown, seen = [], dict.fromkeys(KINDS, 0)
    for item in items:
        seen[item["kind"]] += 1
        if seen[item["kind"]] <= SHOWN:
            shown.append(item)
    groups = _news(user, items)
    return {
        "items": shown,
        "counts": {
            "all": len(items),
            "late": sum(i["late"] for i in items),
            "news": sum(g["count"] for g in groups),
        },
        "news": groups,
        "notices": messages_waiting._notices() if chat_messages.can_use() else None,
    }


def _order(item: dict) -> tuple:
    return (
        not item["late"],
        KINDS.index(item["kind"]),
        # a chat that takes no free reply any more: after those that can be answered
        item.get("over", False),
        str(item["since"] or item["due"] or "9999"),
    )


def _item(kind: str, name: str, title: str, **values) -> dict:
    return {
        "id": f"{kind}:{name}",
        "kind": kind,
        "name": str(name),
        "title": title or str(name),
        "detail": "",
        "holders": [],
        # nobody has it: this person can take it
        "free": False,
        # since when it waits, or the day it is due
        "since": None,
        "due": None,
        "late": False,
        "link": "",
        # the records it stands for: their notices aren't news
        "about": [],
        **values,
    }


# --- customers ----------------------------------------------------------------------------------


def _chats(user: str) -> list[dict]:
    """The chats waiting for a reply that are this person's to answer, or to see to."""
    rows = messages_waiting._chats()[0] if chat_messages.can_use() else []
    if customer_chats.can_use():
        rows += messages_waiting._erp_chats()
    if not rows:
        return []
    settings = frappe.get_cached_doc(chat_messages.SETTINGS)
    now = now_datetime()
    target = chat_messages.response_target(settings) or USUAL_TARGET
    longer = cint(settings.get("late_person_minutes"))
    hears = _late_person_for(user, settings) if longer else lambda row: False
    watches = chat_watch.watcher(settings)
    teams = _teams(user)
    front_desk = settings.get("messages_team")
    found = []
    for row in rows:
        holders = [a["user"] for a in row["assignees"]]
        if holders:
            mine = user in holders
        elif watches:
            mine = user == watches
        else:
            mine = bool(teams & {row["team"], front_desk})
        if not mine and not hears(row):
            continue
        # the office's time: a message of last night waits since this morning
        start = (
            ai_receptionist.back_at(settings, row["since"]) if row["since"] else None
        )
        waited = now - start if start else timedelta()
        told = not mine
        if told and waited < timedelta(minutes=longer):
            continue
        found.append(
            _item(
                "chat",
                row["key"],
                row["title"],
                detail=row["channel"],
                text=row["text"],
                holders=row["assignees"],
                free=not holders and not row["erp"] and bool(row["ticket"]),
                since=row["since"],
                late=row["over"] or waited >= timedelta(minutes=target),
                over=row["over"],
                told=told,
                link=f"/messages?{urlencode({'c': row['key']})}",
                about=[row["name"], str(row["ticket"] or "")],
            )
        )
    return found


def _late_person_for(user: str, settings):
    """Whether `user` is told when a chat waits too long: its purpose's person, else the
    default one (messages_late.late_person)."""
    named = {
        p.name: p.late_person
        for p in frappe.get_all(
            "HD Inbox Purpose",
            filters={"late_person": ["is", "set"]},
            fields=["name", "late_person"],
        )
    }
    default = settings.get("late_person")
    return lambda row: (named.get(row["purpose"]) or default) == user


def _teams(user: str) -> set[str]:
    return set(frappe.get_all("HD Team Member", filters={"user": user}, pluck="parent"))


def _tickets(user: str) -> list[dict]:
    """Open tickets that wait for us: this person's, and for the watcher those nobody took. A
    chat's ticket is its chat's, and a monitoring alert waits for nobody's reply."""
    waiting = {
        "status_category": "Open",
        "custom_section": ("!=", chat_messages.MESSAGES),
        **home.NOT_AN_ALERT,
    }
    fields = [
        *home.OPEN_TICKET_FIELDS,
        "last_customer_response",
        "creation",
    ]
    rows = frappe.get_list(
        TICKET,
        filters={"name": assigned_to_filter(TICKET, user, finished=False), **waiting},
        fields=fields,
        limit_page_length=work.LIST_LIMIT,
    )
    if chat_watch.watcher() == user:
        have = {r.name for r in rows}
        rows += [
            r
            for r in frappe.get_list(
                TICKET, filters=waiting, fields=fields, limit_page_length=0
            )
            if r.name not in have and not frappe.parse_json(r._assign or "[]")
        ]
    now = now_datetime()
    found = []
    for r in rows:
        holders = frappe.parse_json(r._assign or "[]")
        unanswered = not r.first_responded_on
        late = bool(
            (r.resolution_by and get_datetime(r.resolution_by) < now)
            or (unanswered and r.response_by and get_datetime(r.response_by) < now)
        )
        found.append(
            _item(
                "ticket",
                r.name,
                r.subject,
                detail=r.customer or "",
                holders=[{"user": u, "name": get_fullname(u)} for u in holders],
                free=not holders,
                since=r.last_customer_response or r.creation,
                late=late,
                link=f"/tickets/{r.name}",
                about=[str(r.name)],
            )
        )
    return found


# --- the person's own ---------------------------------------------------------------------------


def _mentions(user: str) -> list[dict]:
    """Where someone named them and they haven't looked, once per ticket."""
    rows = frappe.get_all(
        NOTIFICATION,
        filters={
            "user_to": user,
            "read": 0,
            "notification_type": MENTION,
            "creation": (">", add_days(nowdate(), -MENTION_DAYS)),
        },
        fields=[
            "name",
            "user_from",
            "reference_ticket",
            "reference_comment",
            "reference_doctype",
            "reference_name",
            "message",
            "link",
            "creation",
        ],
        order_by="creation desc",
        limit_page_length=SAMPLED,
    )
    found = {}
    for r in rows:
        place = str(r.reference_ticket or r.reference_name or r.name)
        if place in found:
            found[place]["notices"].append(r.name)
            continue
        link = r.link or ""
        if not link and r.reference_ticket:
            comment = f"#comment-{r.reference_comment}" if r.reference_comment else ""
            link = f"/tickets/{r.reference_ticket}{comment}"
        found[place] = _item(
            "mention",
            r.name,
            _("{0} mentioned you").format(get_fullname(r.user_from)),
            detail=_line(r.message),
            since=r.creation,
            link=link,
            notices=[r.name],
        )
    return list(found.values())


def _approvals(user: str) -> list[dict]:
    """Tasks for their review and meetings that need their yes."""
    found = [
        _item(
            "approval",
            task["name"],
            task["title"],
            detail=task["project_name"] or "",
            due=task["deadline"],
            link=helpdesk_path("Task", task["name"]),
            about=[task["name"]],
        )
        for task in home._approvals(user)
    ]
    meeting = frappe.qb.DocType("HD Meeting")
    rows = (
        frappe.qb.from_(meeting)
        .select(meeting.name, meeting.subject, meeting.starts_on)
        .where(meetings._waiting_for_approval(meeting, user))
        .orderby(meeting.starts_on)
        .run(as_dict=True)
    )
    return found + [
        _item(
            "approval",
            r.name,
            r.subject,
            detail=_("Meeting"),
            due=str(getdate(r.starts_on)),
            link="/meetings?view=approvals",
            about=[r.name],
        )
        for r in rows
    ]


def _tasks(user: str) -> list[dict]:
    """Their tasks late or due today; held and reviewed ones wait on someone else."""
    rows = frappe.get_list(
        "Task",
        filters={
            "name": assigned_to_filter("Task", user),
            "status": (
                "not in",
                ["Completed", "Cancelled", "Template", *home.WAITING_STATUSES],
            ),
            "exp_end_date": ("<=", nowdate()),
        },
        fields=work.TASK_FIELDS,
        limit_page_length=work.LIST_LIMIT,
    )
    names = work._project_names(rows)
    found = []
    for r in rows:
        task = work._task_item(r, names)
        found.append(
            _item(
                "task",
                r.name,
                r.subject,
                detail=task["project_name"] or "",
                due=task["deadline"],
                late=task["is_overdue"],
                link=helpdesk_path("Task", r.name),
                about=[r.name],
            )
        )
    return found


# --- news ---------------------------------------------------------------------------------------

# one line for many: what each kind's notices are, by the record they are about
NEWS = {
    "HD CRM Settings": "{0} notices about leads",
    "HD GitHub Delivery": "{0} code changes",
    "HD Work Summary": "{0} work summaries",
    "HD Team Champion": "{0} champions of the week",
    "HD Badge Award": "{0} badges",
    "HD Content Post": "{0} notices about posts",
    "HD Standup": "{0} notices about the stand-up",
    "HDS Hub Settings": "{0} notices about the systems",
    "HDS Action Approval": "{0} notices about Copilot",
    "HD Chat Conversation": "{0} notices about chats",
    "HD Ticket": "{0} notices about tickets",
    "HD Meeting": "{0} notices about meetings",
    "Lead": "{0} notices about leads",
    "Task": "{0} notices about tasks",
    "Project": "{0} notices about projects",
}


def _news(user: str, items: list[dict]) -> list[dict]:
    """The unread notices that ask nothing, one row per kind, the newest kind first. A notice
    about something in Needs me is left out: that thing says it already."""
    notice = frappe.qb.DocType(NOTIFICATION)
    about = Coalesce(notice.reference_doctype, "")
    unread = (notice.user_to == user) & (notice.read == 0)
    unread &= notice.notification_type != MENTION
    here = sorted({name for item in items for name in item["about"] if name})
    if here:
        unread &= Coalesce(notice.reference_name, "").notin(here)
        unread &= Coalesce(notice.reference_ticket, "").notin(here)
    totals = (
        frappe.qb.from_(notice)
        .select(
            about.as_("about"),
            (notice.notification_type == "Task Completed").as_("done"),
            Count(notice.name).as_("count"),
            Max(notice.creation).as_("newest"),
        )
        .where(unread)
        .groupby(about, notice.notification_type == "Task Completed")
        .run(as_dict=True)
    )
    if not totals:
        return []
    newest = (
        frappe.qb.from_(notice)
        .select(
            about.as_("about"),
            notice.name,
            notice.notification_type,
            notice.reference_ticket,
            notice.message,
            notice.link,
            notice.creation,
        )
        .where(unread)
        .orderby(notice.creation, order=frappe.qb.desc)
        .limit(SAMPLED)
        .run(as_dict=True)
    )
    groups = {}
    for t in totals:
        kind = _kind(t.about, t.done)
        group = groups.setdefault(
            kind, {"kind": kind, "count": 0, "newest": t.newest, "latest": []}
        )
        group["count"] += t["count"]
        group["newest"] = max(group["newest"], t.newest)
    for n in newest:
        group = groups.get(_kind(n.about, n.notification_type == "Task Completed"))
        if group and len(group["latest"]) < EXAMPLES:
            group["latest"].append(
                {
                    "name": n.name,
                    "text": _line(n.message) or _(n.notification_type),
                    "link": n.link
                    or (f"/tickets/{n.reference_ticket}" if n.reference_ticket else ""),
                    "creation": n.creation,
                }
            )
    for group in groups.values():
        group["title"] = _title(group)
    return sorted(groups.values(), key=lambda g: g["newest"], reverse=True)


def _kind(about: str, done) -> str:
    return "done" if done else about


def _title(group: dict) -> str:
    """One notice's own words; for several, how many of what."""
    if group["count"] == 1 and group["latest"]:
        return group["latest"][0]["text"]
    if group["kind"] == "done":
        return _("{0} tasks completed").format(group["count"])
    return _(NEWS.get(group["kind"], "{0} other notices")).format(group["count"])


def _line(message: str | None) -> str:
    """A notice's first line, as plain text."""
    text = strip_html(message or "").strip()
    return text.split("\n", 1)[0][:200]


@frappe.whitelist(methods=["POST"])
@agent_only
def clear_news(until: str, kind: str | None = None) -> None:
    """This person's news up to `until` read: all of it, or one kind. Never a mention, and what
    came after they looked stays."""
    notice = frappe.qb.DocType(NOTIFICATION)
    about = Coalesce(notice.reference_doctype, "")
    done = notice.notification_type == "Task Completed"
    query = (
        frappe.qb.update(notice)
        .set(notice.read, 1)
        .where((notice.user_to == frappe.session.user) & (notice.read == 0))
        .where(notice.notification_type != MENTION)
        .where(notice.creation <= get_datetime(until))
    )
    if kind == "done":
        query = query.where(done)
    elif kind is not None:
        query = query.where(
            (about == kind) & (notice.notification_type != "Task Completed")
        )
    query.run()


@frappe.whitelist(methods=["POST"])
@agent_only
def take(kind: str, name: str) -> None:
    """A chat or ticket nobody has, to this person, by that list's own rules."""
    from helpdesk.api import messages
    from helpdesk.api.ticket import assign_ticket_to_agent

    user = frappe.session.user
    if kind == "chat":
        holders = messages._assignees(messages._chat(name).row.hd_ticket)
    elif kind == "ticket":
        frappe.has_permission(TICKET, "write", doc=str(name), throw=True)
        holders = frappe.parse_json(
            frappe.db.get_value(TICKET, str(name), "_assign") or "[]"
        )
    else:
        frappe.throw(_("Only a chat or a ticket can be taken."))
    others = [h for h in holders if h != user]
    if others:
        # someone was quicker
        frappe.throw(_("{0} has it already.").format(get_fullname(others[0])))
    if kind == "chat":
        messages.assign(name, user=user)
    else:
        assign_ticket_to_agent(str(name), user)
