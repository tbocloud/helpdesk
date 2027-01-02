# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Messages → Waiting for a reply (docs/messages.md, "Waiting for a reply").

Every customer who waits for a person, on every channel and in the ERP chats, the longest wait
first: who has them, and what can be done at once (give them to someone, close what needs no
reply). It shows only what Messages and Customer chats show the same person.
"""

import frappe
from frappe import _
from frappe.utils import (
    cint,
    escape_html,
    get_datetime,
    get_fullname,
    get_time,
    now_datetime,
)

from helpdesk import chat_messages, chat_watch, inbox_purposes
from helpdesk.api import customer_chats, messages
from helpdesk.escalations import CLOSE_AT_MOST, MAX_NOTE, OUTCOMES
from helpdesk.utils import agent_only

SETTINGS = chat_messages.SETTINGS
# more than anyone answers in a day; the page says when there are more
SHOWN = 300
# a target or a second notice later than a day would never be sent (messages_late.LATE_FOR)
DAY_MINUTES = 24 * 60


def _require_use():
    if not (chat_messages.can_use() or customer_chats.can_use()):
        frappe.throw(_("Messages isn't open to you."), frappe.PermissionError)


@frappe.whitelist()
@agent_only
def get_waiting() -> dict:
    """{rows, more, outcomes, notices}: the longest wait first."""
    _require_use()
    rows, more = _chats() if chat_messages.can_use() else ([], False)
    if customer_chats.can_use():
        rows += _erp_chats()
    now = now_datetime()
    for row in rows:
        since = get_datetime(row["since"]) if row["since"] else now
        row["minutes"] = max(int((now - since).total_seconds() // 60), 0)
    rows.sort(key=lambda row: -row["minutes"])
    return {
        "rows": rows,
        "more": more,
        "outcomes": list(OUTCOMES),
        "notices": _notices() if chat_messages.can_use() else None,
    }


def _chats() -> tuple[list[dict], bool]:
    """The same chats as Messages' "To answer"."""
    query, chat, _ticket = messages._open_to_me()
    tagged = chat_messages.tagged_accounts()
    query = query.select(chat.customer_last_message_at).where(
        (chat.waiting_on == "Us") & (chat.status == "Open") & (chat.spam == 0)
    )
    found = (
        messages._least_time_first(query, chat, tagged)
        .limit(SHOWN + 1)
        .run(as_dict=True)
    )
    rows = []
    for r in found[:SHOWN]:
        row = messages._row(r, tagged)
        rows.append(
            {
                "key": r.name,
                "erp": False,
                "name": r.name,
                "title": row["contact_name"],
                "channel": row["channel"],
                "channel_key": row["channel_key"],
                "about": row["subject"] or row["purpose"],
                "purpose": r.purpose or "",
                "text": row["last_message"],
                "ticket": row["ticket"],
                "team": row["team"],
                "assignees": row["assignees"],
                "since": r.waiting_since
                or r.customer_last_message_at
                or r.last_message_at,
                "late": row["overdue"],
                "over": row["group"] == messages.OVER,
                "window": row["window"],
            }
        )
    return rows, len(found) > SHOWN


def _erp_chats() -> list[dict]:
    """The customers' ERP chats whose last word to a person got no answer from one."""
    found = customer_chats.get_customer_chats(view="waiting", limit=100)["data"]
    since, answered = _erp_since([r["name"] for r in found])
    return [
        {
            "key": f"erp:{r['name']}",
            "erp": True,
            "name": r["name"],
            "title": r["customer"] or r["user"],
            "channel": _("ERP support"),
            "channel_key": "erp",
            "about": r["title"],
            "purpose": "",
            "text": r["last_message"],
            "ticket": r["ticket"],
            "team": "",
            "assignees": r["assignees"],
            # asked with a button, nothing written yet
            "since": since.get(r["name"]) or r["last_message_at"],
            "late": False,
            "over": False,
            "window": None,
        }
        for r in found
        if r["name"] not in answered
    ]


def _erp_since(names: list[str]) -> tuple[dict, set]:
    """({chat: since when it waits for a person}, the chats a person answered last). It waits
    from the hand-over, or from the customer's first message after a person's last one."""
    if not names:
        return {}, set()
    since, asked, answered = {}, set(), set()
    for m in frappe.get_all(
        customer_chats.MESSAGE,
        filters={"conversation": ["in", names]},
        fields=["conversation", "direction", "kind", "creation"],
        order_by="creation asc",
        limit_page_length=0,
    ):
        chat = m.conversation
        if m.direction == "Agent":
            since.pop(chat, None)
            asked.discard(chat)
            answered.add(chat)
        elif m.kind == "Hand-over" and chat not in asked:
            since[chat] = m.creation
            asked.add(chat)
            answered.discard(chat)
        elif m.direction == "Customer":
            since.setdefault(chat, m.creation)
            answered.discard(chat)
    return since, answered


# --- done at once -----------------------------------------------------------------------------------


def _each(names, act) -> dict:
    """`act` on each chat on its own: {done, failed}; one refused stops no other."""
    names = list(dict.fromkeys(str(n) for n in frappe.parse_json(names) or []))
    if not names:
        frappe.throw(_("Choose a chat first."))
    if len(names) > CLOSE_AT_MOST:
        frappe.throw(_("Choose at most {0} at a time.").format(CLOSE_AT_MOST))
    done, failed = [], []
    for name in names:
        frappe.db.savepoint("waiting_chat")
        try:
            act(name)
            done.append(name)
        except Exception as e:  # noqa: BLE001 - one refused chat must not stop the others
            frappe.db.rollback(save_point="waiting_chat")
            failed.append({"name": name, "why": _why(e, name)})
    # what each chat's own checks said is in `failed`, not in a dialog for each
    frappe.clear_messages()
    return {"done": done, "failed": failed}


def _why(e: Exception, name: str) -> str:
    if isinstance(e, frappe.ValidationError | frappe.PermissionError) and str(e):
        return frappe.utils.strip_html(str(e))
    frappe.log_error(
        title=f"Waiting chat {name} not changed", message=frappe.get_traceback()
    )
    return _("It couldn't be changed. Open it and try there.")


@frappe.whitelist(methods=["POST"])
@agent_only
def give_chats(names: list | str, user: str) -> dict:
    """Several chats to one person, who must be able to open each."""
    messages._require_use()
    if not user:
        frappe.throw(_("Choose a person first."))

    def give(name):
        row = messages._chat(name).row
        if not chat_messages.can_use(user) or not inbox_purposes.may_see_chat(
            row, user
        ):
            frappe.throw(_("{0} can't open this chat.").format(get_fullname(user)))
        messages.assign(name, user=user)

    return _each(names, give)


@frappe.whitelist(methods=["POST"])
@agent_only
def close_chats(names: list | str, outcome: str, note: str = "") -> dict:
    """Chats that need no reply, closed with why on their tickets. The customer is sent nothing,
    and their next message opens the chat again."""
    messages._require_use()
    note = (note or "").strip()
    if outcome not in OUTCOMES:
        frappe.throw(_("Choose why it can be closed."))
    if outcome == "Other" and not note:
        frappe.throw(_("Write a line to explain."))
    if len(note) > MAX_NOTE:
        frappe.throw(_("Keep it under {0} characters.").format(MAX_NOTE))
    return _each(names, lambda name: _close(name, outcome, note))


def _close(name: str, outcome: str, note: str):
    row = messages._chat(name, "edit").row
    if not row.hd_ticket:
        messages.close_chat(name)
        return
    ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
    if not frappe.has_permission("HD Ticket", "write", doc=ticket):
        frappe.throw(
            _("You may not change ticket {0}.").format(ticket.name),
            frappe.PermissionError,
        )
    if ticket.status_category != "Resolved":
        ticket.status = "Closed"
        # checked just above
        ticket.save(ignore_permissions=True)
        text = _("{0} closed it without a reply: {1}.").format(
            get_fullname(frappe.session.user), _(outcome)
        )
        ticket.add_comment("Info", escape_html(f"{text} {note}".strip()))
    row.reload()
    if row.status != "Resolved":
        # the ticket was closed already, and its chat stayed open
        messages._chat(name, "edit").set_values({"status": "Resolved"})


@frappe.whitelist()
@agent_only
def get_people() -> list[dict]:
    """The active agents who work Messages: whom a chat can be given to, or told late."""
    messages._require_use()
    return [
        {"user": a.user, "name": a.agent_name or get_fullname(a.user)}
        for a in frappe.get_all(
            "HD Agent",
            filters={"is_active": 1},
            fields=["user", "agent_name"],
            order_by="agent_name asc",
        )
        if chat_messages.can_use(a.user)
    ]


# --- who is told -----------------------------------------------------------------------------------


def _notices() -> dict:
    """Who watches the chats, who is told of a late reply and when, and whether this person may
    change it."""
    settings = frappe.get_cached_doc(SETTINGS)
    named = {
        "watcher": settings.get("chat_watcher") or "",
        "deputy": settings.get("chat_deputy") or "",
        "person": settings.get("late_person") or "",
    }
    today = chat_watch.watcher(settings)
    return {
        **named,
        **{f"{key}_name": _name(user) for key, user in named.items()},
        "today": today,
        "today_name": _name(today),
        "target": chat_messages.response_target(settings),
        "person_after": max(cint(settings.get("late_person_minutes")), 0),
        "opens": _clock(settings.get("office_opens")),
        "closes": _clock(settings.get("office_closes")),
        "can_change": bool(frappe.has_permission(SETTINGS, "write")),
    }


def _name(user: str) -> str:
    return get_fullname(user) if user else ""


def _clock(value) -> str:
    """ "09:30", or "" when no time is set."""
    return get_time(value).strftime("%H:%M") if value not in (None, "") else ""


@frappe.whitelist(methods=["POST"])
@agent_only
def save_notices(
    target: int | str,
    person: str = "",
    person_after: int | str = 0,
    watcher: str | None = None,
    deputy: str | None = None,
    opens: str | None = None,
    closes: str | None = None,
) -> dict:
    """After how many minutes the people with a chat are told, and the person after them; who
    watches the chats nobody has, and the office's hours. What isn't sent (None) stays."""
    frappe.has_permission(SETTINGS, "write", throw=True)
    target, after = cint(target), cint(person_after)
    if not 0 <= target <= DAY_MINUTES or not 0 <= after <= DAY_MINUTES:
        frappe.throw(_("Choose a time of at most 24 hours."))
    if after and not person:
        frappe.throw(_("Choose the person to tell."))
    if after and target and after < target:
        frappe.throw(
            _("The second person is told later than the people who have the chat.")
        )
    settings = frappe.get_doc(SETTINGS)
    if watcher is None:
        watcher = settings.get("chat_watcher")
    if deputy is None:
        deputy = settings.get("chat_deputy")
    if deputy and not watcher:
        frappe.throw(_("Choose who watches the chats first."))
    if deputy and deputy == watcher:
        frappe.throw(_("Choose someone else for when they are away."))
    for user in filter(None, (person, watcher, deputy)):
        if not chat_messages.can_use(user):
            frappe.throw(_("{0} doesn't work in Messages.").format(get_fullname(user)))
    settings.update(
        {
            "response_target_minutes": target,
            "late_person": person or None,
            "late_person_minutes": after,
            "chat_watcher": watcher or None,
            "chat_deputy": deputy or None,
        }
    )
    if opens is not None and closes is not None:
        # the settings check them: both or neither, and open before close
        settings.update(
            {"office_opens": opens or None, "office_closes": closes or None}
        )
    settings.save()
    return _notices()
