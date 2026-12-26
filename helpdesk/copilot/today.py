"""The Copilot panel's Today card: what needs the signed-in person now, without asking.

Read from the same places as the pages it opens (My Work, Messages, Customer chats, Meetings) and
the decisions Copilot asked of them, each with that page's own permissions. No AI is used.
docs/tbo-copilot.md, "The Today card".
"""

import frappe
from frappe import _
from frappe.utils import cint

URGENT, TODAY, INFO = "urgent", "today", "info"
LEVELS = (URGENT, TODAY, INFO)
LINES = 3
CHATS = 100


def items() -> list[dict]:
    """The card's items for the signed-in person, the most urgent first. A part that can't be read
    is left out and logged: the rest of the card still shows."""
    found = []
    for part in (_decisions, _work, _chats, _customer_chats, _to_assign, _meetings):
        try:
            found += part(frappe.session.user)
        except Exception:
            frappe.log_error(title=f"Copilot's Today card: {part.__name__} failed")
    return sorted(found, key=lambda item: LEVELS.index(item["level"]))


def _item(key, level, title, lines, action, count=None) -> dict:
    """`lines`: every record, of which the first few show. `action`, and a line, open a page (`to`,
    an address inside TBO Support) or a decision's card in the chat (`show`)."""
    return {
        "key": key,
        "level": level,
        "title": title,
        "count": len(lines) if count is None else count,
        "lines": lines[:LINES],
        "more": max(len(lines) - LINES, 0),
        "action": action,
    }


def _counted(count: int, one: str, many: str) -> str:
    return one if count == 1 else many.format(count)


# --- decisions Copilot asked of them ---------------------------------------------------------------


def _decisions(user: str) -> list[dict]:
    from helpdesk.copilot import assistant

    by_kind = {}
    for row in assistant.decisions_waiting(user):
        by_kind.setdefault(row["kind"], []).append(row)
    names = {
        "fix": (
            _("A fix waits for your approval"),
            _("{0} fixes wait for your approval"),
            _("Show the fix"),
        ),
        "action": (
            _("An action waits for your approval"),
            _("{0} actions wait for your approval"),
            _("Show it"),
        ),
        "release": (
            _("A release waits for your approval"),
            _("{0} releases wait for your approval"),
            _("Show it"),
        ),
        "pull": (
            _("A pull request waits for your approval"),
            _("{0} pull requests wait for your approval"),
            _("Show it"),
        ),
    }
    found = []
    for kind, rows in by_kind.items():
        one, many, label = names[kind]
        lines = [
            {
                "text": _ticket_line(row["ticket"]) if kind == "fix" else row["title"],
                "show": {"kind": kind, "name": row["name"]},
            }
            for row in rows
        ]
        found.append(
            _item(
                f"decision:{kind}",
                URGENT,
                _counted(len(rows), one, many),
                lines,
                {"label": label, "show": lines[0]["show"]},
            )
        )
    return found


def _ticket_line(ticket) -> str:
    name = str(ticket)
    subject = (
        frappe.db.get_value("HD Ticket", name, "subject")
        if frappe.has_permission("HD Ticket", "read", name)
        else None
    )
    return (
        _("Ticket #{0}: {1}").format(name, subject)
        if subject
        else _("Ticket #{0}").format(name)
    )


# --- their work -------------------------------------------------------------------------------------


def _work(user: str) -> list[dict]:
    from helpdesk.api.work import get_due_now

    due = get_due_now(user)
    found = []
    for key, level, one, many, link in (
        (
            "overdue_tasks",
            URGENT,
            _("A task is overdue"),
            _("{0} tasks are overdue"),
            "/my-work?tab=overdue",
        ),
        (
            "overdue_tickets",
            URGENT,
            _("A ticket is past its resolution time"),
            _("{0} tickets are past their resolution time"),
            "/my-work?tab=overdue",
        ),
        (
            "tasks_today",
            TODAY,
            _("A task is due today"),
            _("{0} tasks are due today"),
            "/my-work",
        ),
    ):
        rows = due[key]
        if not rows:
            continue
        lines = [
            {"text": _ticket_line(row.name), "to": f"/tickets/{row.name}"}
            if key == "overdue_tickets"
            else {"text": row.subject, "to": f"/my-work?task={row.name}"}
            for row in rows
        ]
        found.append(
            _item(
                key,
                level,
                _counted(len(rows), one, many),
                lines,
                {"label": _("Open"), "to": link},
            )
        )
    return found


# --- customers waiting for a person ----------------------------------------------------------------


def _chats(user: str) -> list[dict]:
    """Chats of Messages waiting for a person's reply that are theirs, or nobody's yet; those whose
    reply time is over stay on the page's own list."""
    from helpdesk import chat_messages
    from helpdesk.api import messages

    if not chat_messages.can_use(user):
        return []
    rows = [
        row
        for row in messages.get_conversations("answer", limit=CHATS)["data"]
        if row["group"] != messages.OVER
        and (not row["assignees"] or user in [a["user"] for a in row["assignees"]])
    ]
    if not rows:
        return []
    longest = max(cint(row["waiting_minutes"]) for row in rows)
    lines = [
        {
            "text": row["contact_name"],
            "to": f"/messages?view=answer&c={row['name']}",
        }
        for row in rows
    ]
    item = _item(
        "chats",
        URGENT if any(row["overdue"] for row in rows) else TODAY,
        _counted(
            len(rows), _("A chat waits for a reply"), _("{0} chats wait for a reply")
        ),
        lines,
        {"label": _("Open"), "to": "/messages?view=answer"},
    )
    if longest:
        item["detail"] = _("The longest has waited {0}").format(_duration(longest))
    return [item]


def _duration(minutes: int) -> str:
    if minutes < 60:
        return _counted(minutes, _("1 minute"), _("{0} minutes"))
    if minutes < 24 * 60:
        return _counted(minutes // 60, _("1 hour"), _("{0} hours"))
    return _counted(minutes // (24 * 60), _("1 day"), _("{0} days"))


def _customer_chats(user: str) -> list[dict]:
    from helpdesk.api import customer_chats

    if not customer_chats.can_use(user):
        return []
    rows = customer_chats.get_customer_chats("waiting", limit=CHATS)["data"]
    if not rows:
        return []
    return [
        _item(
            "customer_chats",
            TODAY,
            _counted(
                len(rows),
                _("A customer in the ERP waits for a person"),
                _("{0} customers in the ERP wait for a person"),
            ),
            [
                {
                    "text": row["customer"] or row["title"],
                    "to": f"/customer-chats?view=waiting&c={row['name']}",
                }
                for row in rows
            ],
            {"label": _("Open"), "to": "/customer-chats?view=waiting"},
        )
    ]


def _to_assign(user: str) -> list[dict]:
    from helpdesk.copilot import assistant, people

    may = {}
    lines = []
    for row in assistant.waiting_tickets():
        if row.customer not in may:
            may[row.customer] = people.may_assign(user, row.customer)
        if may[row.customer]:
            lines.append({"text": _ticket_line(row.name), "to": f"/tickets/{row.name}"})
    if not lines:
        return []
    return [
        _item(
            "to_assign",
            TODAY,
            _counted(
                len(lines),
                _("Choose who takes a ticket"),
                _("Choose who takes {0} tickets"),
            ),
            lines,
            {"label": _("Choose"), "to": lines[0]["to"]},
        )
    ]


# --- meetings --------------------------------------------------------------------------------------


def _meetings(user: str) -> list[dict]:
    from helpdesk.api.meetings import approvals_waiting
    from helpdesk.meeting_attention import meeting_attention

    asked = meeting_attention(user)
    found = []
    for key, level, count, one, many, link in (
        (
            "meeting_approvals",
            TODAY,
            approvals_waiting(user),
            _("A meeting waits for your approval"),
            _("{0} meetings wait for your approval"),
            "/meetings?view=approvals",
        ),
        (
            "meeting_requests",
            TODAY,
            asked["requests"],
            _("A meeting invitation waits for your answer"),
            _("{0} meeting invitations wait for your answer"),
            "/meetings?view=upcoming",
        ),
        (
            "meetings_today",
            INFO,
            asked["today"],
            _("You have a meeting today"),
            _("You have {0} meetings today"),
            "/meetings?view=today",
        ),
    ):
        if count:
            found.append(
                _item(
                    key,
                    level,
                    _counted(count, one, many),
                    [],
                    {"label": _("Open"), "to": link},
                    count,
                )
            )
    return found


# --- a decision's card -----------------------------------------------------------------------------


def show(user: str, channel: str, kind: str, name: str) -> None:
    """The card of a decision that waits for them, with its buttons, put in their chat."""
    from helpdesk.copilot import assistant

    assistant.check_rate(user)
    chat = assistant.chat_for(user, channel)
    item = next(
        (
            row
            for row in assistant.decisions_waiting(user)
            if (row["kind"], row["name"]) == (kind, name)
        ),
        None,
    )
    if not item:
        card = assistant.text_card(_("That no longer waits for your decision."))
    elif kind == "fix" and not frappe.has_permission(
        "HD Ticket", "read", str(item["ticket"])
    ):
        card = assistant.text_card(_("You cannot open this fix's ticket."), "warning")
    else:
        card = assistant.decision_card(item, user)
    assistant.keep(chat, [card])
