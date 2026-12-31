# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The Messages section's screen and actions (TBO Copilot phase 32, docs/messages.md).

Who may use it (`chat_messages.can_use`): System and Agent Managers, and the front-desk team's
members, while the Messages section is on. Each call checks it again.
"""

import contextlib
import html
import json
import mimetypes
import re

import frappe
from frappe import _
from frappe.utils import (
    add_to_date,
    cint,
    get_datetime,
    get_fullname,
    now_datetime,
    strip_html,
)
from pypika.functions import Coalesce
from pypika.terms import Case, Interval

from helpdesk import (
    ai_receptionist,
    channels,
    chat_messages,
    inbox_media,
    inbox_purposes,
    messages_notices,
)
from helpdesk.channels import email as mail_channel
from helpdesk.company_roles import require_record
from helpdesk.utils import (
    add_assignment,
    agent_only,
    assigned_names_query,
    get_agents_team,
)
from helpdesk.work_reminders import new_notification

VIEWS = ("answer", "mine", "team", "unassigned", "waiting", "ai", "spam", "all")
MAX_TEXT = 4096
MAX_FILES = 10
# a forwarded message, and the words with it, on the team note
FORWARD_SHOWN = 1500
PAGE = 30
# "To answer": what runs out soon comes first, what ran out comes last
SOON, WAITING, OVER = "soon", "waiting", "over"
SOON_HOURS = 4
MESSAGES_SHOWN = 200
# deliveries that failed this many days back show on the screen, for admins (phase 36.1)
FAILED_SHOWN_DAYS = 7
STATES = {"Pending": "AI talking", "Open": "With a person", "Resolved": "Closed"}
# a purpose that hands over at once (inbox_purposes.HAND_OVER_WHEN; ai_receptionist.answer)
HANDS_OVER_AT_ONCE = "At once"
MESSAGE_FIELDS = [
    "name",
    "hd_ticket",
    "direction",
    "sender_type",
    "author",
    "kind",
    "content",
    "sent_at",
    "status",
    "error",
    "reply_to",
    "chatwoot_message_id",
    "shared_items",
    "copied_from_chatwoot",
    # a mail's Communication (phase 44): "Show the whole mail"
    "channel_message_id",
]
NEWEST_FIRST = "sent_at desc, chatwoot_message_id desc"
# the ticket page's chat (phase 39): this ticket's messages and those after it, and some before
TICKET_MESSAGES_SHOWN = 500
EARLIER_SHOWN = 100
NOTES_SHOWN = 200


def _require_use():
    if not chat_messages.can_use():
        frappe.throw(_("Messages isn't open to you."), frappe.PermissionError)


def _settings():
    return frappe.get_cached_doc(chat_messages.SETTINGS)


def _chat(name: str, action: str | None = None):
    """The bridge's ChatConversation for a Messages conversation the user may work; with
    `action`, one the company role lets them do on it."""
    from helpdesk.chatwoot_bridge import ChatConversation

    if not name or not frappe.db.exists(chat_messages.CONVERSATION, name):
        frappe.throw(_("This conversation was not found."), frappe.DoesNotExistError)
    row = frappe.get_doc(chat_messages.CONVERSATION, name)
    if row.hd_ticket and not chat_messages.in_messages(row.hd_ticket):
        frappe.throw(_("This conversation's ticket is in Support now."))
    settings = frappe.get_single(chat_messages.SETTINGS)
    if not chat_messages.row_in_messages(settings, row):
        # its inbox is left out of Messages (HD Chatwoot Settings → Channels)
        frappe.throw(_("This conversation's inbox isn't in Messages."))
    if not inbox_purposes.may_see_chat(row):
        # a purpose only its team sees (a job chat, phase 34)
        frappe.throw(
            _("This conversation is for another team only."), frappe.PermissionError
        )
    if action:
        require_record(row, action)
    return ChatConversation(row, settings)


# --- the list ---------------------------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_conversations(
    view: str = "mine",
    search: str | None = None,
    cursor: int | str | None = None,
    limit: int | str = PAGE,
    channel: str | None = None,
) -> dict:
    """The Messages list, of one `channel` (Chatwoot's channel type) or all: newest message
    first; "answer" (To answer) the least time left to reply first and the chats whose reply time
    is over last (`_least_time_first`). Every view but All and Spam leaves closed chats out;
    every view but Spam leaves spam out."""
    _require_use()
    if view not in VIEWS:
        frappe.throw(_("Unknown view: {0}").format(view))
    if view == "all" and not chat_messages.is_manager():
        frappe.throw(_("Only managers see all conversations."), frappe.PermissionError)
    start, size = max(cint(cursor), 0), min(max(cint(limit) or PAGE, 1), 100)

    query, chat, ticket = _open_to_me()
    if view == "spam":
        query = query.where(chat.spam == 1)
    else:
        query = query.where(chat.spam == 0)
    if view not in ("all", "spam"):
        query = query.where(chat.status != "Resolved")
    if channel:
        query = query.where(chat.channel == channel)
    user = frappe.session.user
    if view == "mine":
        query = query.where(
            ticket.name.isin(assigned_names_query("HD Ticket", user, finished=False))
        )
    elif view == "team":
        teams = [t.team_name for t in get_agents_team()] or [""]
        query = query.where(ticket.agent_group.isin(teams))
    elif view == "unassigned":
        query = query.where(ticket._assign.isnull() | ticket._assign.isin(["", "[]"]))
    elif view == "waiting":
        query = query.where(chat.waiting_on == "Us")
    elif view == "ai":
        query = query.where(chat.status == "Pending")
    elif view == "answer":
        query = query.where((chat.waiting_on == "Us") & (chat.status == "Open"))
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(
            chat.contact_name.like(like)
            | chat.contact_phone.like(like)
            | chat.contact_email.like(like)
            | chat.last_message.like(like)
            # a mail's subject (phase 44)
            | ticket.subject.like(like)
            | (chat.hd_ticket == search)
        )
    tagged = chat_messages.tagged_accounts()
    if view == "answer":
        query = _least_time_first(query, chat, tagged)
    rows = (
        query.orderby(chat.last_message_at, order=frappe.qb.desc)
        .limit(size + 1)
        .offset(start)
        .run(as_dict=True)
    )
    more = len(rows) > size
    return {
        "data": [_row(r, tagged) for r in rows[:size]],
        "next_cursor": start + size if more else None,
    }


def _open_to_me():
    """(query, chat, ticket): the chats in Messages this person may see, with what a row shows."""
    chat = frappe.qb.DocType(chat_messages.CONVERSATION)
    ticket = frappe.qb.DocType("HD Ticket")
    query = (
        frappe.qb.from_(chat)
        .left_join(ticket)
        .on(ticket.name == chat.hd_ticket)
        .select(
            chat.name,
            chat.conversation_id,
            chat.channel,
            chat.contact_name,
            chat.contact_phone,
            chat.hd_customer,
            chat.hd_ticket,
            chat.status,
            chat.waiting_on,
            chat.unread,
            chat.last_message,
            chat.last_message_at,
            chat.window_closes_at,
            chat.connection,
            chat.messaging_account,
            chat.waiting_since,
            chat.spam,
            chat.purpose,
            chat.purpose_unsure,
            chat.ai_draft,
            chat.ai_suggestion,
            chat.contact_email,
            ticket.subject,
            ticket.status.as_("ticket_status"),
            ticket.agent_group,
            ticket._assign,
        )
        # Messages only: a chat whose ticket moved to Support is worked there
        .where(ticket.name.isnull() | (ticket.custom_section == chat_messages.MESSAGES))
        # and only the inboxes in Messages (Channels)
        .where(chat_messages.inbox_condition(chat, _settings()))
    )
    hidden = inbox_purposes.hidden_purposes()
    if hidden:
        # a purpose only another team sees (a job chat): only the chats the person has
        query = query.where(
            chat.purpose.isnull()
            | chat.purpose.notin(hidden)
            | ticket.name.isin(
                assigned_names_query("HD Ticket", frappe.session.user, finished=False)
            )
        )
    query = query.where(chat_messages.company_criterion(ticket, frappe.session.user))
    return query, chat, ticket


def _least_time_first(query, chat, tagged: set[str]):
    """`query` in the order to answer, with each row's `answer_group` (SOON, WAITING or OVER). A
    chat without a limit (website, mail) is placed as if it had a day from the customer's first
    unanswered message."""
    now = now_datetime()
    day = Interval(days=1)
    closes = chat.window_closes_at
    if tagged:
        # a person may still reply for some days after the window (chat_messages.people_until)
        closes = (
            Case()
            .when(
                chat.messaging_account.isin(sorted(tagged))
                & chat.connection.isin(chat_messages.PEOPLE_CONNECTIONS),
                chat.window_closes_at + Interval(days=chat_messages.PEOPLE_DAYS - 1),
            )
            .else_(chat.window_closes_at)
        )
    limited = chat.channel.isin(chat_messages.WINDOW_CHANNELS)
    over = limited & (chat.window_closes_at.isnull() | (closes <= now))
    soon = limited & (closes <= add_to_date(now, hours=SOON_HOURS))
    place = Coalesce(closes, chat.waiting_since + day, chat.last_message_at + day)
    return (
        query.select(
            Case().when(over, OVER).when(soon, SOON).else_(WAITING).as_("answer_group")
        ).orderby(Case().when(over, 2).when(soon, 0).else_(1))
        # those past their time: the newest message first (the list's own order)
        .orderby(Case().when(over, None).else_(place))
    )


def _row(r, tagged: set[str] | None = None) -> dict:
    from helpdesk.chatwoot_bridge import CHANNEL_LABELS

    assignees = []
    with contextlib.suppress(ValueError):
        assignees = json.loads(r._assign or "[]")
    overdue, waited = chat_messages.over_target(r, _settings())
    mail = mail_channel.is_mail(r)
    return {
        "name": r.name,
        "channel": CHANNEL_LABELS.get(r.channel or "", r.channel or ""),
        "channel_key": r.channel or "",
        "contact_name": r.contact_name
        or r.contact_phone
        or r.get("contact_email")
        or _("Customer"),
        "contact_phone": r.contact_phone or "",
        # a mail thread (phase 44): its subject on the row and above the thread
        "mail": mail,
        "subject": (r.get("subject") or "") if mail else "",
        "customer": r.hd_customer or "",
        "ticket": r.hd_ticket or "",
        "ticket_status": r.ticket_status or "",
        "team": r.agent_group or "",
        "assignees": [{"user": u, "name": get_fullname(u)} for u in assignees],
        "state": STATES.get(r.status or "", r.status or ""),
        "waiting_on": r.waiting_on or "",
        "unread": bool(r.unread),
        "last_message": r.last_message or "",
        "last_message_at": r.last_message_at,
        "window": _window(
            r.channel,
            r.window_closes_at,
            chat_messages.people_until(r, tagged),
            direct=channels.is_direct(r),
        ),
        # waiting for a person's reply: minutes, and whether over the response target
        "waiting_minutes": waited,
        "overdue": overdue,
        "group": r.get("answer_group") or "",
        "spam": bool(r.spam),
        # phase 34: the chat's purpose, "AI unsure", and an AI draft or suggestion waiting
        "purpose": _purpose_label(r.get("purpose")),
        "purpose_unsure": bool(r.get("purpose_unsure")),
        "ai_draft": bool(r.get("ai_draft")),
        "ai_suggestion": r.get("ai_suggestion") or "",
    }


def _purpose_label(name: str | None) -> str:
    if not name:
        return ""
    return frappe.db.get_value(inbox_purposes.PURPOSE, name, "purpose_name") or name


def _window(
    channel: str | None, closes_at, people_until=None, direct: bool = False
) -> dict | None:
    """The 24-hour reply window of WhatsApp, Instagram and Facebook; None for other channels.
    `people`: closed, but a person may still reply until `people_until` (Messenger and Instagram
    straight from Meta, with the Human Agent tag; chat_messages.people_until). `direct`: TBO
    Support carries the chat (not one Chatwoot carried, kept as history)."""
    if (channel or "") not in chat_messages.WINDOW_CHANNELS:
        return None
    now = now_datetime()
    open_ = bool(closes_at) and get_datetime(closes_at) > now
    people = not open_ and bool(people_until) and get_datetime(people_until) > now
    return {
        "open": open_,
        "closes_at": closes_at,
        "people": people,
        "people_until": people_until if people else None,
        "direct": bool(direct),
    }


# --- one conversation -------------------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_conversation(name: str) -> dict:
    """The chat, its context and its latest messages; opening it marks it read."""
    _require_use()
    chat = _chat(name)
    row = chat.row
    messages = frappe.get_all(
        chat_messages.MESSAGE,
        # an earlier ticket only another team sees stays out (phase 34)
        filters=inbox_purposes.message_filters(row.name),
        fields=MESSAGE_FIELDS,
        order_by=NEWEST_FIRST,
        limit=MESSAGES_SHOWN,
    )
    messages.reverse()
    files = _files_of([m.name for m in messages])
    if row.unread:
        chat.set_values({"unread": 0})
    return {
        "conversation": _card(row),
        "contact": {
            "name": row.contact_name or "",
            "email": row.contact_email or "",
            "phone": row.contact_phone or "",
            "contact": row.contact or "",
            "customer": row.hd_customer or "",
            "verified": bool(row.identity_verified),
        },
        "ticket": _ticket_card(row.hd_ticket),
        "earlier": _earlier_tickets(row),
        "messages": [
            _message(m, files.get(m.name, []), mail=mail_channel.is_mail(row))
            for m in messages
        ],
        "can_move_to_support": bool(row.hd_ticket) and not row.spam,
        # a chat without a ticket is closed here (one with a ticket goes with its ticket); a
        # chat is given back to the AI here, with its ticket or without (_may_give_back)
        "can_close": not row.hd_ticket and row.status != "Resolved",
        "can_give_back": _may_give_back(chat),
        "spam": _spam_card(row),
        # phase 34: the purpose, the AI's draft and suggestion, the lead (None while off)
        "purpose": inbox_purposes.describe(chat),
        "draft": row.get("ai_draft") or "",
    }


def _card(row) -> dict:
    """The conversation as the list shows it, with its ticket's status, team and people."""
    ticket = (
        frappe.db.get_value(
            "HD Ticket",
            row.hd_ticket,
            ["status", "agent_group", "_assign", "subject"],
            as_dict=True,
        )
        if row.hd_ticket
        else None
    ) or frappe._dict()
    return _row(
        frappe._dict(
            row.as_dict(),
            subject=ticket.subject or "",
            ticket_status=ticket.status or "",
            agent_group=ticket.agent_group or "",
            _assign=ticket._assign or "",
        )
    )


def _spam_card(row) -> dict | None:
    if not row.spam:
        return None
    return {
        "by": get_fullname(row.spam_marked_by) if row.spam_marked_by else "",
        "at": row.spam_marked_at,
    }


def _files_of(names: list[str]) -> dict:
    if not names:
        return {}
    rows = frappe.get_all(
        "HD Chat Message File",
        filters={"parent": ["in", names], "parenttype": chat_messages.MESSAGE},
        fields=[
            "parent",
            "file_type",
            "file",
            "file_name",
            "size",
            "note",
            "source_url",
            # what the AI read (phase 35)
            "ai_status",
            "ai_note",
            "language",
            "transcript",
            "english",
            "reading_kind",
            "reading",
            "cv_facts",
        ],
        order_by="idx asc",
    )
    cv_allowed = inbox_media.can_see_cv()
    found = {}
    for f in rows:
        found.setdefault(f.parent, []).append(
            {
                "type": f.file_type,
                "url": f.file or "",
                "name": f.file_name or "",
                "size": cint(f.size),
                "note": f.note or "",
                # a location's map link; a file's Chatwoot address stays on the server
                "link": f.source_url if f.file_type == "Location" else "",
                "ai": inbox_media.file_view(f, cv_allowed),
            }
        )
    return found


def _message(m, files: list[dict], mail: bool = False) -> dict:
    """`mail`: the conversation is a mail thread (phase 44); a received mail then names the
    message to open as received (`get_mail`)."""
    return {
        "name": m.name,
        "direction": m.direction,
        "from": m.sender_type,
        "author": get_fullname(m.author) if m.author else "",
        "kind": m.kind,
        "text": m.content or "",
        "sent_at": m.sent_at,
        "status": m.status or "",
        "error": m.error or "",
        "reply_to": cint(m.reply_to),
        "id": cint(m.chatwoot_message_id),
        # the ticket it came in on: the ticket page marks where each ticket starts (phase 39)
        "ticket": str(m.get("hd_ticket") or ""),
        "files": files,
        # our post the customer shared, as Company knowledge items (phase 35)
        "shared": inbox_media.shared_view(m.get("shared_items")),
        # copied from Chatwoot's history, not received live (phase 36.6)
        "copied": bool(m.get("copied_from_chatwoot")),
        "mail": bool(mail and m.direction == "In" and m.get("channel_message_id")),
    }


def _ticket_card(ticket: str | None) -> dict | None:
    if not ticket:
        return None
    t = frappe.db.get_value(
        "HD Ticket",
        ticket,
        [
            "name",
            "subject",
            "status",
            "priority",
            "agent_group",
            "_assign",
            "opening_date",
        ],
        as_dict=True,
    )
    if not t:
        return None
    try:
        assignees = json.loads(t._assign or "[]")
    except ValueError:
        assignees = []
    return {
        "name": str(t.name),
        "subject": t.subject,
        "status": t.status,
        "priority": t.priority,
        "team": t.agent_group or "",
        "assignees": [{"user": u, "name": get_fullname(u)} for u in assignees],
        "opened": t.opening_date,
    }


EARLIER_TICKETS_SHOWN = 5
# read, to leave out those only another team sees
EARLIER_TICKETS_READ = 50


def _earlier_tickets(row) -> list[dict]:
    """The contact's other Messages tickets the person may see, newest first."""
    filters = {
        "custom_section": chat_messages.MESSAGES,
        "name": ["!=", row.hd_ticket or ""],
    }
    if row.contact:
        filters["contact"] = row.contact
    else:
        conversations = frappe.get_all(
            chat_messages.CONVERSATION,
            filters={"chatwoot_contact_id": row.chatwoot_contact_id or -1},
            pluck="hd_ticket",
        )
        filters["name"] = [
            "in",
            [t for t in conversations if t and t != row.hd_ticket] or [""],
        ]
    tickets = frappe.get_all(
        "HD Ticket",
        filters=filters,
        fields=["name", "subject", "status", "custom_purpose", "_assign"],
        order_by="creation desc",
        limit=EARLIER_TICKETS_READ,
    )
    return [
        {"name": str(t.name), "subject": t.subject, "status": t.status}
        # a purpose only another team sees (a job chat): not even its subject, unless it is
        # theirs (the ticket's own rule, its assignment included)
        for t in tickets
        if inbox_purposes.may_see_ticket(t)
    ][:EARLIER_TICKETS_SHOWN]


# --- the ticket page's chat (phase 39) --------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_ticket_chat(ticket: str) -> dict:
    """The chat a ticket came from (WhatsApp, Instagram, Facebook, website chat), for the ticket
    page: the whole chat, earlier tickets' part included, with where this ticket starts
    (`starts_at`), and how a person replies from there (`reply`).

    Whoever may read the ticket may read its chat, whether or not they use the Messages screen; a
    purpose only its team sees (phase 34, a job chat) stays hidden from everyone else (`hidden`).
    `chat` is None for a ticket with no kept chat, or while the Messages section is off (nothing
    new is kept then)."""
    ticket = str(ticket or "")
    if not ticket or not frappe.db.exists("HD Ticket", ticket):
        frappe.throw(
            _("Ticket {0} was not found.").format(ticket), frappe.DoesNotExistError
        )
    frappe.has_permission("HD Ticket", "read", doc=ticket, throw=True)
    nothing = {"chat": None, "hidden": False}
    if not chat_messages.enabled():
        return nothing
    row = _ticket_conversation(ticket)
    if not row or mail_channel.is_mail(row):
        # a mail thread's mail is the ticket page's own (phase 44)
        return nothing
    if not inbox_purposes.may_see_chat(row):
        return {"chat": None, "hidden": True}
    messages, more = _ticket_messages(row.name, ticket)
    if not messages:
        return nothing
    files = _files_of([m.name for m in messages])
    shown = [_message(m, files.get(m.name, [])) for m in messages]
    starts_at = next((m["name"] for m in shown if m["ticket"] == ticket), "")
    shown = _with_notes(shown, ticket)
    reply, why = _ticket_reply(row, ticket)
    return {
        "chat": {
            "conversation": _card(row),
            "contact": {
                "name": row.contact_name or "",
                "email": row.contact_email or "",
                "phone": row.contact_phone or "",
            },
            "messages": shown,
            "starts_at": starts_at,
            "more_earlier": more,
            "ticket": ticket,
            "chat_ticket": str(row.hd_ticket or ""),
            # a Messages ticket opens on its chat; a Support one on Copilot's (decision 1)
            "messages_ticket": chat_messages.in_messages(ticket),
            "reply": reply,
            "why_no_reply": why,
            "open_in_messages": reply == "messages",
        },
        "hidden": False,
    }


def _ticket_conversation(ticket: str):
    """The chat whose ticket this is now, or else the one this ticket's messages came in on (an
    earlier ticket of a chat that has moved on to a newer one)."""
    name = frappe.db.get_value(
        chat_messages.CONVERSATION, {"hd_ticket": ticket}
    ) or frappe.db.get_value(
        chat_messages.MESSAGE,
        {"hd_ticket": ticket},
        "conversation",
        order_by="sent_at desc",
    )
    return frappe.get_doc(chat_messages.CONVERSATION, name) if name else None


def _ticket_messages(conversation: str, ticket: str) -> tuple[list, bool]:
    """Oldest first: from this ticket's first message on (up to TICKET_MESSAGES_SHOWN, the newest
    kept), and up to EARLIER_SHOWN before it. Also whether older ones were left out. An earlier
    ticket's messages only another team sees stay out (phase 34)."""
    base = inbox_purposes.message_filters(conversation)
    first = frappe.get_all(
        chat_messages.MESSAGE,
        filters={"conversation": conversation, "hd_ticket": ticket},
        fields=["sent_at"],
        order_by="sent_at asc, chatwoot_message_id asc",
        limit=1,
    )
    if not first or not first[0].sent_at:
        latest = frappe.get_all(
            chat_messages.MESSAGE,
            filters=base,
            fields=MESSAGE_FIELDS,
            order_by=NEWEST_FIRST,
            limit=MESSAGES_SHOWN + 1,
        )
        more = len(latest) > MESSAGES_SHOWN
        return list(reversed(latest[:MESSAGES_SHOWN])), more
    since = first[0].sent_at
    later = frappe.get_all(
        chat_messages.MESSAGE,
        filters={**base, "sent_at": [">=", since]},
        fields=MESSAGE_FIELDS,
        order_by=NEWEST_FIRST,
        limit=TICKET_MESSAGES_SHOWN,
    )
    later.reverse()
    if len(later) >= TICKET_MESSAGES_SHOWN:
        # a very long ticket: its newest messages, and nothing before them
        return later, True
    earlier = frappe.get_all(
        chat_messages.MESSAGE,
        filters={**base, "sent_at": ["<", since]},
        fields=MESSAGE_FIELDS,
        order_by=NEWEST_FIRST,
        limit=EARLIER_SHOWN + 1,
    )
    more = len(earlier) > EARLIER_SHOWN
    return list(reversed(earlier[:EARLIER_SHOWN])) + later, more


def _with_notes(shown: list[dict], ticket: str) -> list[dict]:
    """People's comments on the ticket, as internal notes in the chat, in time order: on a
    Support ticket the chat view's Note is a ticket comment. Copilot's and the hub's own notes
    stay in the Activity tab, as on the Customer tab."""
    if not frappe.has_permission("HD Ticket Comment", "read"):
        return shown
    from helpdesk.automation import automation_user

    comments = frappe.get_all(
        "HD Ticket Comment",
        filters={"reference_ticket": ticket, "commented_by": ["!=", automation_user()]},
        fields=["name", "commented_by", "content", "creation"],
        order_by="creation desc",
        limit=NOTES_SHOWN,
    )
    if not comments:
        return shown
    notes = [
        {
            "name": f"comment-{c.name}",
            "direction": "Out",
            "from": "Staff",
            "author": get_fullname(c.commented_by) if c.commented_by else "",
            "kind": "Note",
            "text": _note_text(c.content),
            "sent_at": c.creation,
            "status": "",
            "error": "",
            "reply_to": 0,
            "id": 0,
            "ticket": ticket,
            "files": [],
            "shared": [],
            "copied": False,
            "comment": c.name,
        }
        for c in reversed(comments)
    ]
    # by time; a message and a note at the same moment keep the message first
    dated = [(get_datetime(m["sent_at"]), 0, i, m) for i, m in enumerate(shown)]
    dated += [(get_datetime(n["sent_at"]), 1, i, n) for i, n in enumerate(notes)]
    return [item[3] for item in sorted(dated, key=lambda item: item[:3])]


def _note_text(content: str | None) -> str:
    """A comment's words: one line per paragraph or line break, no tags."""
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", content or "")
    text = html.unescape(strip_html(text)).replace("\xa0", " ")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _ticket_reply(row, ticket: str) -> tuple[str, str]:
    """How a person replies to the chat from the ticket page: `messages` (the Messages screen's
    reply, its 24-hour window and the AI stopping), `ticket` (the ticket's own reply, which reaches
    the chat through helpdesk.chatwoot_bridge.on_communication_insert), or "" with the reason."""
    if str(row.hd_ticket or "") != ticket:
        if row.hd_ticket:
            return "", _("This chat goes on in ticket #{0}; reply there.").format(
                row.hd_ticket
            )
        return "", _("This chat has no ticket now.")
    if not chat_messages.in_messages(ticket):
        return "ticket", ""
    if not chat_messages.can_use():
        return "", _("A Messages ticket is answered by the Messages team.")
    if not chat_messages.row_in_messages(_settings(), row):
        return "", _("This conversation's inbox isn't in Messages.")
    return "messages", ""


# --- actions ----------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@agent_only
def send_message(
    name: str, text: str = "", private: int | str = 0, files: list | str | None = None
) -> dict:
    """A person's reply (or, with `private`, an internal note) on the chat's channel, with the
    files they uploaded (`files`: their File URLs). A reply takes the chat over from the AI;
    WhatsApp, Instagram and Facebook refuse a free-form reply once their 24-hour window has
    closed."""
    _require_use()
    chat = _chat(name, "edit")
    text = (text or "").strip()
    uploads = _uploads(files)
    if not text and not uploads:
        frappe.throw(_("Write a message or add a file first."))
    private = bool(cint(private))
    typed = text
    if not private:
        # the signature counts towards the limit: the channel takes the whole text
        text = _signed(text)
    if len(text) > MAX_TEXT:
        frappe.throw(_("A message is at most {0} characters.").format(MAX_TEXT))
    window = _window(
        chat.row.channel,
        chat.row.window_closes_at,
        chat_messages.people_until(chat.row),
        direct=channels.is_direct(chat.row),
    )
    if not private and window and not window["open"] and not window["people"]:
        frappe.throw(_window_closed_text(chat.row, window))
    if not private:
        _take_over(chat)
        # a person's reply: after the 24 hours, Messenger and Instagram take it with the Human
        # Agent tag (helpdesk/channels/messenger_platform.py); the AI's and automatic ones never
        chat.person_replying = True
    sent = [(f.file_name, content, mime) for f, content, mime in uploads] or None
    if private:
        # an internal note: it never reaches the customer (on a direct channel it stays here)
        posted = chat.sender.note(chat, text, files=sent)
    elif sent:
        posted = chat.sender.send_files(chat, text, sent)
    else:
        posted = chat.sender.send_text(chat, text)
    if posted is None:
        frappe.throw(
            chat.sender.last_error
            or _("The channel didn't take the message. Try again in a moment.")
        )
    # Suggest mode's measure: the reply beside the AI's draft (sent as drafted, edited, not used)
    draft_use = None if private else ai_receptionist.draft_use(chat, typed)
    # what the sender answers is the message; what we sent fills in anything it leaves out
    message = {
        "content": text,
        "private": private,
        "message_type": "outgoing",
        **(posted if isinstance(posted, dict) else {}),
    }
    kept = chat_messages.keep(
        chat,
        message,
        author=frappe.session.user,
        sender_type="Staff",
        files=[_file_row(f, content, mime) for f, content, mime in uploads] or None,
    )
    if draft_use and kept:
        frappe.db.set_value(
            chat_messages.MESSAGE,
            kept,
            "ai_draft_use",
            draft_use,
            update_modified=False,
        )
    # the files belong to the message from now on (and its readers may open them)
    for f, _content, _mime in uploads:
        frappe.db.set_value(
            "File",
            f.name,
            {"attached_to_doctype": chat_messages.MESSAGE, "attached_to_name": kept},
        )
    return {"message": kept}


@frappe.whitelist()
@agent_only
def get_mail(name: str, message: str) -> dict:
    """A received mail as it came, for "Show the whole mail" (phase 44, decision 4): its HTML,
    cleaned; the screen shows it in a sandboxed frame."""
    _require_use()
    chat = _chat(name)
    if not mail_channel.is_mail(chat.row):
        frappe.throw(_("This conversation isn't a mail thread."))
    filters = inbox_purposes.message_filters(chat.row.name)
    filters.update({"name": str(message or ""), "direction": "In"})
    kept = frappe.get_all(
        chat_messages.MESSAGE, filters=filters, pluck="channel_message_id", limit=1
    )
    communication = kept[0] if kept else None
    mail = (
        frappe.db.get_value(
            "Communication",
            communication,
            ["reference_doctype", "reference_name"],
            as_dict=True,
        )
        if communication
        else None
    )
    if (
        not mail
        or mail.reference_doctype != "HD Ticket"
        or str(mail.reference_name) != str(chat.row.hd_ticket or "")
    ):
        frappe.throw(_("This mail was not found."), frappe.DoesNotExistError)
    return {"html": mail_channel.whole_mail(communication)}


def _window_closed_text(row, window: dict) -> str:
    if row.channel == "Channel::Whatsapp" or not window["direct"]:
        return _(
            "The 24-hour window closed, so this channel takes only an approved template now."
        )
    if chat_messages.people_until(row):
        return _(
            "More than 7 days have passed since the customer last wrote, so this channel takes no more replies. Reply by email."
        )
    return _(
        "More than 24 hours have passed since the customer last wrote, so this channel takes no more replies. Reply by email."
    )


def _signed(text: str) -> str:
    """A person's reply with the signature of the settings under it, when one is set; not on a
    message of files alone."""
    signature = (_settings().get("reply_signature") or "").strip()
    if not signature or not text:
        return text
    full = get_fullname(frappe.session.user) or ""
    first = full.split(" ")[0]
    signature = signature.replace("{first_name}", first).replace("{full_name}", full)
    return f"{text}\n\n{signature.strip()}"


def _uploads(files) -> list[tuple]:
    """The person's own fresh uploads, as (File, content, MIME type), within the size limit."""
    urls = frappe.parse_json(files) if isinstance(files, str) else (files or [])
    if not isinstance(urls, list):
        frappe.throw(_("Files must be a list."))
    if len(urls) > MAX_FILES:
        frappe.throw(_("At most {0} files in one message.").format(MAX_FILES))
    limit = max(cint(_settings().get("max_file_mb")) or 25, 1) * chat_messages.MB
    found = []
    table = frappe.qb.DocType("File")
    for url in urls:
        # not attached to anything yet; NULL spelled out, since Frappe 15 turns
        # ["in", ["", None]] into IN ('', NULL), which never matches NULL
        names = (
            frappe.qb.from_(table)
            .select(table.name)
            .where(table.file_url == str(url))
            .where(table.owner == frappe.session.user)
            .where(
                table.attached_to_doctype.isnull() | (table.attached_to_doctype == "")
            )
            .orderby(table.creation, order=frappe.qb.desc)
            .limit(1)
            .run(pluck=True)
        )
        if not names:
            frappe.throw(_("A file to send was not found among your uploads."))
        file = frappe.get_doc("File", names[0])
        content = file.get_content()
        if isinstance(content, str):
            content = content.encode()
        if len(content) > limit:
            frappe.throw(
                _("{0} is bigger than {1} MB.").format(
                    file.file_name, limit // chat_messages.MB
                )
            )
        mime = (
            mimetypes.guess_type(file.file_name or "")[0] or "application/octet-stream"
        )
        found.append((file, content, mime))
    return found


def _file_row(file, content: bytes, mime: str) -> dict:
    kind = mime.split("/", 1)[0]
    return {
        "file_type": {"image": "Image", "audio": "Audio", "video": "Video"}.get(
            kind, "File"
        ),
        "file": file.file_url,
        "file_name": file.file_name,
        "size": len(content),
        "note": "",
        "source_url": "",
    }


@frappe.whitelist()
@agent_only
def get_templates(name: str) -> dict:
    """The approved WhatsApp templates a person may send in this chat (WhatsApp only)."""
    from helpdesk import whatsapp_outreach

    _require_use()
    chat = _chat(name)
    if chat.row.channel != "Channel::Whatsapp":
        return {"templates": []}
    return {
        "templates": [
            {
                "name": t.template_name,
                "language": t.language,
                "body": t.body or "",
                "blanks": whatsapp_outreach.blanks_of(t),
            }
            for t in whatsapp_outreach.usable_templates(chat.settings)
        ]
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def send_template(name: str, template: str, values: list | str | None = None) -> dict:
    """An approved WhatsApp template, its blanks filled by the person: what may go after the
    24-hour window. It takes the chat over from the AI, like a reply."""
    from helpdesk import whatsapp_outreach

    _require_use()
    chat = _chat(name, "edit")
    if chat.row.channel != "Channel::Whatsapp":
        frappe.throw(_("Templates are for WhatsApp chats."))
    chosen = whatsapp_outreach.find_template(template, chat.settings)
    if not chosen:
        frappe.throw(_("Template {0} is not in use.").format(template))
    values = frappe.parse_json(values) if isinstance(values, str) else (values or [])
    values = [whatsapp_outreach.clean_value(v) for v in values]
    if len(values) != whatsapp_outreach.blanks_of(chosen) or not all(values):
        frappe.throw(_("Fill in every blank of the template."))
    content = whatsapp_outreach.render(chosen, values)
    _take_over(chat)
    posted = chat.sender.send_template(
        chat,
        content,
        {
            "name": chosen.template_name,
            "category": whatsapp_outreach.CATEGORY,
            "language": chosen.language,
            "processed_params": {
                str(position): value for position, value in enumerate(values, 1)
            },
        },
    )
    if not posted:
        frappe.throw(
            chat.sender.last_error
            or _("The channel didn't take the template. Try again in a moment.")
        )
    kept = chat_messages.keep(
        chat,
        {"content": content, "message_type": "outgoing", **posted},
        author=frappe.session.user,
        sender_type="Staff",
        kind="Template",
    )
    return {"message": kept}


@frappe.whitelist(methods=["POST"])
@agent_only
def take_over(name: str) -> dict:
    """ "I'll answer": the AI stops on this chat, and its ticket is the person's."""
    _require_use()
    chat = _chat(name, "edit")
    _take_over(chat)
    return {"state": STATES["Open"]}


def _take_over(chat):
    if chat.row.status == "Pending":
        # a person has the chat now: the channel is told (a direct one needs nothing), and our
        # own row is its status
        chat.sender.set_status(chat, "open")
        chat.set_values({"status": "Open"})
    ticket = chat.row.hd_ticket
    if ticket and not _assignees(ticket):
        add_assignment(
            {
                "assign_to": [frappe.session.user],
                "doctype": "HD Ticket",
                "name": str(ticket),
            },
            ignore_permissions=True,
        )


# --- a chat closed, or given back to the AI, from Messages -------------------------------------------
# (closed here: a chat without a ticket, one that came before its Channels row was ticked, or while
# not every conversation gets a ticket; one with a ticket is closed on its ticket. Given back to
# the AI: one without a ticket, or a Messages chat with its ticket, the owner, 18 Dec 2026)


def _no_ticket(chat):
    if chat.row.hd_ticket:
        frappe.throw(_("This chat has a ticket: close it on its ticket."))


def _may_give_back(chat, lock: bool = False) -> bool:
    """A chat that a person has, where the AI may answer: its inbox's AI replies, the AI's first
    reply and the AI set up, as the bridge's first answer needs. A Messages chat's only AI is the
    receptionist: purposes and the tickets on (the owner, 17 Dec 2026). Without a ticket, it
    answers on the Messages ticket the next message opens; with its ticket, on that ticket, while
    its purpose lets it (_receptionist_answers). `lock`: as give_back_to_ai checks it."""
    from helpdesk.chatwoot_bridge import is_ai_configured

    row, settings = chat.row, chat.settings
    if not (
        row.status == "Open"
        and not chat_messages.is_spam(row)
        and bool(chat.sender.can_answer_as_ai)
        and chat_messages.ai_replies_in(settings, row.inbox_id, row.channel)
        and bool(cint(settings.get("ai_first_reply")))
        and is_ai_configured()
    ):
        return False
    in_messages = chat_messages.row_in_messages(settings, row)
    if not row.hd_ticket:
        return not in_messages or inbox_purposes.for_chats(settings)
    return in_messages and _receptionist_answers(chat, lock)


def _receptionist_answers(chat, lock: bool = False) -> bool:
    """Whether the AI receptionist answers this Messages chat's next message on its ticket once
    the chat is the AI's (ai_receptionist.take_turn): purposes and the tickets on; the ticket
    still in Messages (not moved to Support) and not resolved (the next message would open
    another ticket); not mail (the AI only drafts there); and its purpose (the fallback's while
    the AI is unsure of it) one whose AI answers by itself and doesn't hand over at once. Off or
    Suggest would hand the chat straight back to a person; spam is closed. `lock`: the ticket
    read under its row lock, so a move to Support or a resolution at the same time goes first,
    or waits until the chat is the AI's."""
    ticket = frappe.db.get_value(
        "HD Ticket",
        str(chat.row.hd_ticket),
        ["custom_section", "status_category"],
        as_dict=True,
        for_update=lock,
    )
    if (
        not ticket
        or ticket.custom_section != chat_messages.MESSAGES
        or ticket.status_category == "Resolved"
        or not inbox_purposes.for_chats(chat.settings)
        or mail_channel.is_mail(chat.row)
        or ai_receptionist.stopped(chat)
    ):
        return False
    purpose = ai_receptionist.purpose_of(chat)
    return bool(
        purpose
        and purpose.ai_mode == inbox_purposes.AUTOMATIC
        and purpose.routing != inbox_purposes.SPAM
        and purpose.hand_over_when != HANDS_OVER_AT_ONCE
    )


@frappe.whitelist(methods=["POST"])
@agent_only
def mark_unread(name: str) -> dict:
    """Unread again for the team, to come back to; opening the chat marks it read."""
    _require_use()
    _chat(name).set_values({"unread": 1})
    return {"unread": True}


@frappe.whitelist()
@agent_only
def forward_people(name: str) -> list[dict]:
    """The teammates a message of this chat may be forwarded to: those who can open the chat."""
    _require_use()
    row = _chat(name).row
    people = frappe.get_all(
        "HD Agent",
        filters={"is_active": 1, "user": ["!=", frappe.session.user]},
        fields=["user", "agent_name"],
        order_by="agent_name asc",
    )
    return [
        {"user": p.user, "name": p.agent_name or get_fullname(p.user)}
        for p in people
        if chat_messages.can_use(p.user) and inbox_purposes.may_see_chat(row, p.user)
    ]


@frappe.whitelist(methods=["POST"])
@agent_only
def forward_message(name: str, message: str, user: str, note: str = "") -> dict:
    """A message shown to a teammate, inside TBO Support only: a team note on the chat with the
    message and the person's words, and a notice to the teammate that opens the chat. The notice
    never carries what the customer wrote (messages_notices)."""
    _require_use()
    chat = _chat(name, "edit")
    if user not in [p["user"] for p in forward_people(name)]:
        frappe.throw(_("This person can't open this chat."))
    found = frappe.get_all(
        chat_messages.MESSAGE,
        filters={**inbox_purposes.message_filters(name), "name": message},
        fields=["name", "content"],
    )
    if not found:
        frappe.throw(_("This message was not found."), frappe.DoesNotExistError)
    words = (found[0].content or "").strip()
    if not words:
        files = _files_of([message]).get(message, [])
        words = ", ".join(f["name"] or _(f["type"]) for f in files) or _("a message")
    if len(words) > FORWARD_SHOWN:
        words = words[:FORWARD_SHOWN] + "…"
    note = (note or "").strip()[:FORWARD_SHOWN]
    text = _("Forwarded to {0}").format(get_fullname(user))
    text = "\n".join(part for part in (text, f"“{words}”", note) if part)
    kept = send_message(name, text, private=1)
    who = messages_notices.shown_name(chat.row) or _("a customer")
    subject = _("{0} forwarded you a message from {1}.").format(
        get_fullname(frappe.session.user), who
    )
    new_notification(
        user,
        chat_messages.CONVERSATION,
        name,
        messages_notices.sentences(subject, note),
        messages_notices.link_to(chat.row),
        notification_type=messages_notices.NOTICE,
        user_from=frappe.session.user,
    )
    return kept


@frappe.whitelist(methods=["POST"])
@agent_only
def close_chat(name: str) -> dict:
    """ "Close chat": a chat without a ticket closed. The customer's next message opens it
    again."""
    _require_use()
    chat = _chat(name, "edit")
    _no_ticket(chat)
    if chat.row.status != "Resolved":
        # the channel is told (a direct one needs nothing), and our own row is its status
        chat.sender.set_status(chat, "resolved")
        chat.set_values({"status": "Resolved"})
    return {"state": STATES["Resolved"]}


@frappe.whitelist(methods=["POST"])
@agent_only
def give_back_to_ai(name: str) -> dict:
    """ "Back to the AI": a chat that a person has goes back to the AI, which answers the next
    message. A chat with its ticket keeps the ticket and its people: the AI answers on it, and
    when it hands over, the ticket's people have the chat again."""
    _require_use()
    chat = _chat(name, "edit")
    # checked under the chat's and its ticket's row locks: a person or the AI taking the chat, a
    # move to Support or the ticket resolved at the same time goes first, or waits
    chat.lock()
    chat.row.update(
        frappe.db.get_value(
            chat_messages.CONVERSATION,
            chat.row.name,
            ["ai_stopped", "purpose", "spam"],
            as_dict=True,
            for_update=True,
        )
        or {}
    )
    if chat.row.status != "Open":
        frappe.throw(_("Only a chat with a person goes back to the AI."))
    if not _may_give_back(chat, lock=True):
        frappe.throw(
            _(
                "The AI doesn't answer this chat: its inbox's AI replies are off, the AI's "
                "first reply is off, the AI isn't set up, Read each chat's purpose or A "
                "ticket for every conversation is off, its ticket is resolved, or its "
                "purpose's AI isn't Automatic or hands over at once."
            )
        )
    chat.sender.set_status(chat, "pending")
    # a fresh count: else an AI that handed over after its replies would hand over again at once
    chat.set_values({"status": "Pending", "ai_reply_count": 0})
    if chat.row.hd_ticket:
        # the ticket's people see why the AI talks on their ticket
        frappe.get_doc(
            {
                "doctype": "HD Ticket Comment",
                "reference_ticket": str(chat.row.hd_ticket),
                "content": "<p>{}</p>".format(
                    html.escape(
                        _(
                            "{0} gave the chat back to the AI. It answers the next message, "
                            "and hands the chat back here when it can't help."
                        ).format(get_fullname())
                    )
                ),
                "commented_by": frappe.session.user,
            }
        ).insert(ignore_permissions=True)
    return {"state": STATES["Pending"]}


def _assignees(ticket) -> list[str]:
    try:
        return json.loads(frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]")
    except ValueError:
        return []


@frappe.whitelist(methods=["POST"])
@agent_only
def assign(name: str, user: str | None = None, team: str | None = None) -> dict:
    """The chat's ticket to a person, a team, or both."""
    _require_use()
    chat = _chat(name, "edit")
    ticket = chat.row.hd_ticket
    if not ticket:
        frappe.throw(_("This chat has no ticket yet."))
    # the ticket's own rules, as on the ticket page, before its team or people change
    if not frappe.has_permission("HD Ticket", "write", doc=str(ticket)):
        frappe.throw(
            _("You may not change ticket {0}.").format(ticket), frappe.PermissionError
        )
    if team:
        if not frappe.db.exists("HD Team", team):
            frappe.throw(_("Team {0} was not found.").format(team))
        doc = frappe.get_doc("HD Ticket", ticket)
        if doc.agent_group != team:
            # saved, so the ticket's team change runs as anywhere else (its assignment rule)
            doc.agent_group = team
            doc.save(ignore_permissions=True)
    if user:
        if not frappe.db.exists("HD Agent", {"user": user, "is_active": 1}):
            frappe.throw(_("{0} is not an active agent.").format(user))
        if user not in _assignees(ticket):
            add_assignment(
                {"assign_to": [user], "doctype": "HD Ticket", "name": str(ticket)},
                ignore_permissions=True,
            )
    return {"ticket": _ticket_card(ticket)}


@frappe.whitelist(methods=["POST"])
@agent_only
def move_to_support(ticket: str) -> dict:
    """A Messages chat that is really a customer's ERP problem goes to Support."""
    ticket = str(ticket or "").strip()
    if not ticket or not frappe.db.exists("HD Ticket", ticket):
        frappe.throw(_("Ticket {0} was not found.").format(ticket))
    if not frappe.has_permission("HD Ticket", "write", doc=ticket):
        frappe.throw(
            _("You may not change ticket {0}.").format(ticket), frappe.PermissionError
        )
    return {
        "ticket": chat_messages.move_to_support(ticket),
        "section": chat_messages.SUPPORT,
    }


@frappe.whitelist()
@agent_only
def move_to_messages_options(ticket: str) -> dict:
    """The ticket page's *Move to Messages* (phase 47): whether this ticket can, and what its mail
    may be about: the purposes a team answers, with the AI's own guess first chosen."""
    # asked whenever a mail ticket opens: someone who can't move it isn't told off, only not offered
    may_write = frappe.has_permission("HD Ticket", "write", doc=str(ticket))
    doc = frappe.get_doc("HD Ticket", str(ticket)) if may_write else None
    if not doc or chat_messages.why_not_to_messages(doc):
        return {"can_move": False, "purposes": [], "purpose": ""}
    purposes = [
        {"name": p.name, "label": p.purpose_name}
        for p in (inbox_purposes.purposes() if inbox_purposes.on() else [])
        if p.routing == inbox_purposes.TEAM
    ]
    guess = doc.get("custom_ai_purpose") or ""
    return {
        "can_move": True,
        "purposes": purposes,
        "purpose": guess if guess in {p["name"] for p in purposes} else "",
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def move_to_messages(ticket: str, purpose: str | None = None) -> dict:
    """A Support ticket from a mail that isn't support goes to Messages, to the team of what it is
    about. `conversation` only for a person who may open it there."""
    doc = _writable_ticket(ticket)
    name = chat_messages.move_to_messages(doc.name, purpose)
    chat = frappe.get_doc(chat_messages.CONVERSATION, name)
    sees = chat_messages.can_use() and chat_messages.has_permission(chat)
    return {"section": chat_messages.MESSAGES, "conversation": name if sees else ""}


def _writable_ticket(ticket: str):
    ticket = str(ticket or "").strip()
    if not ticket or not frappe.db.exists("HD Ticket", ticket):
        frappe.throw(_("Ticket {0} was not found.").format(ticket))
    doc = frappe.get_doc("HD Ticket", ticket)
    if not frappe.has_permission("HD Ticket", "write", doc=doc):
        frappe.throw(
            _("You may not change ticket {0}.").format(ticket), frappe.PermissionError
        )
    return doc


@frappe.whitelist(methods=["POST"])
@agent_only
def mark_spam(name: str) -> dict:
    """ "Mark as spam": the ticket closes and the chat closes. The contact's new messages
    are still kept, but open no ticket and get no AI reply until a person clears the mark."""
    _require_use()
    chat = _chat(name, "edit")
    marked = chat_messages.mark_spam(chat, frappe.session.user)
    return {"conversations": marked}


@frappe.whitelist(methods=["POST"])
@agent_only
def clear_spam(name: str) -> dict:
    """ "Not spam": the contact's next message opens a new ticket and the AI answers again."""
    _require_use()
    chat = _chat(name, "edit")
    return {"conversations": chat_messages.clear_spam(chat)}


# --- phase 34: purposes and the AI receptionist's tools (docs/messages.md, Phase 34) ---------------


@frappe.whitelist(methods=["POST"])
@agent_only
def ai_draft(name: str) -> dict:
    """*AI draft*: the AI receptionist's reply for this chat now, with its purpose's instructions
    and knowledge, for the person to edit and send. Never sent by itself."""
    from helpdesk.ai_suggestion import is_ai_configured

    _require_use()
    chat = _chat(name)
    if not is_ai_configured():
        frappe.throw(_("AI isn't connected. Ask an administrator."))
    if not ai_receptionist.reserve_month_answer(chat.settings):
        frappe.throw(_("The AI receptionist reached its monthly cap."))
    text = ai_receptionist.make_draft(chat)
    if text is None:
        # no draft: the month's answer it took goes back
        ai_receptionist.release_month_answer()
        frappe.throw(
            _("The AI couldn't draft a reply just now. Try again in a moment.")
        )
    return {"draft": text}


@frappe.whitelist(methods=["POST"])
@agent_only
def set_purpose(name: str, purpose: str) -> dict:
    """A person changes the chat's purpose: it goes to that purpose's team and person, and spam
    or Move to Support happen at once."""
    _require_use()
    chat = _chat(name, "edit")
    _require_purposes(chat)
    _require_ticket_write(chat)
    return inbox_purposes.set_purpose(chat, purpose, frappe.session.user)


def _require_ticket_write(chat):
    """The ticket's own rules, as on the ticket page (and `assign`), before a tool changes its
    team, people, status or lead."""
    ticket = chat.row.hd_ticket
    if ticket and not frappe.has_permission("HD Ticket", "write", doc=str(ticket)):
        frappe.throw(
            _("You may not change ticket {0}.").format(ticket), frappe.PermissionError
        )


@frappe.whitelist(methods=["POST"])
@agent_only
def read_again(name: str) -> dict:
    """*Read again*: the AI reads the ticket's first messages for the purpose again and routes
    the chat as it finds."""
    _require_use()
    chat = _chat(name)
    _require_purposes(chat)
    if not chat.row.hd_ticket:
        frappe.throw(_("This chat has no ticket yet."))
    _require_ticket_write(chat)
    chat.set_values({"purpose_set_by": None})
    reading = inbox_purposes.read_chat(
        chat, str(chat.row.hd_ticket), by=frappe.session.user
    )
    if reading is None:
        frappe.throw(
            _("The AI couldn't read the purpose just now. Try again in a moment.")
        )
    return {"purpose": inbox_purposes.describe(chat)}


@frappe.whitelist(methods=["POST"])
@agent_only
def accept_suggestion(name: str) -> dict:
    """Suggest mode's one click: do what the AI suggests (Move to Support, Close as spam, Create
    lead)."""
    _require_use()
    chat = _chat(name)
    _require_ticket_write(chat)
    done = inbox_purposes.accept_suggestion(chat, frappe.session.user)
    return {"done": done}


@frappe.whitelist(methods=["POST"])
@agent_only
def dismiss_suggestion(name: str) -> dict:
    _require_use()
    chat = _chat(name)
    chat.set_values({"ai_suggestion": None})
    return {"done": None}


@frappe.whitelist(methods=["POST"])
@agent_only
def create_lead(name: str) -> dict:
    """*Create lead*: the ERP lead for a sales chat, owned by the person of the purpose's team who
    has it; an existing lead with the same phone or email is linked instead."""
    _require_use()
    chat = _chat(name)
    _require_ticket_write(chat)
    try:
        return inbox_purposes.make_lead(chat, by=frappe.session.user)
    except inbox_purposes.LeadNotMade as e:
        frappe.throw(_("No lead made: {0}").format(str(e)))


@frappe.whitelist(methods=["POST"])
@agent_only
def summarise(name: str) -> dict:
    """*Summarise*: the chat in a few lines (the bridge's `summarise`), for the person."""
    _require_use()
    chat = _chat(name)
    # without an earlier ticket's messages only another team sees (a job chat, now a sales one)
    hidden = inbox_purposes.hidden_tickets_of(chat.row.name)
    subject, summary = chat.summarise(
        ai_receptionist.stored_messages(chat, without_tickets=hidden)
    )
    return {"subject": subject, "summary": summary}


@frappe.whitelist()
@agent_only
def get_report(from_date: str | None = None, to_date: str | None = None) -> dict:
    """The Messages report per purpose and channel (managers)."""
    from frappe.utils import add_days, nowdate

    _require_use()
    if not chat_messages.is_manager():
        frappe.throw(
            _("Only managers see the Messages report."), frappe.PermissionError
        )
    to_date = to_date or nowdate()
    from_date = from_date or add_days(to_date, -6)
    return inbox_purposes.report(from_date, to_date)


@frappe.whitelist()
@agent_only
def get_failed_events() -> dict:
    """For those who may read HD Chatwoot Event (admins): how many chat deliveries were not
    processed in the last days, among them those whose job was lost three times (phase 36.1), so
    a person looks at them. Zero for everyone else."""
    from frappe.utils import add_days

    from helpdesk.chatwoot_bridge import EVENT, FAILED

    _require_use()
    if not frappe.has_permission(EVENT, "read"):
        return {"failed": 0, "days": FAILED_SHOWN_DAYS}
    since = add_days(now_datetime(), -FAILED_SHOWN_DAYS)
    failed = frappe.db.count(EVENT, {"status": FAILED, "creation": [">", since]})
    return {"failed": failed, "days": FAILED_SHOWN_DAYS}


def _require_purposes(chat):
    if not inbox_purposes.on(chat.settings):
        frappe.throw(
            _("Purposes are off (HD Chatwoot Settings → Read each chat's purpose).")
        )
