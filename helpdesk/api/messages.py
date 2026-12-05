# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The Messages section's screen and actions (TBO Copilot phase 32, docs/messages.md).

Who may use it (`chat_messages.can_use`): System and Agent Managers, and the front-desk team's
members, while the Messages section is on. Each call checks it again.
"""

import contextlib
import json
import mimetypes

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, get_fullname, now_datetime

from helpdesk import (
    ai_receptionist,
    channels,
    chat_messages,
    inbox_media,
    inbox_purposes,
)
from helpdesk.utils import (
    add_assignment,
    agent_only,
    assigned_names_query,
    get_agents_team,
)

VIEWS = ("mine", "team", "unassigned", "waiting", "ai", "spam", "all")
MAX_TEXT = 4096
MAX_FILES = 10
PAGE = 30
MESSAGES_SHOWN = 200
# deliveries that failed this many days back show on the screen, for admins (phase 36.1)
FAILED_SHOWN_DAYS = 7
STATES = {"Pending": "AI talking", "Open": "With a person", "Resolved": "Closed"}


def _require_use():
    if not chat_messages.can_use():
        frappe.throw(_("Messages isn't open to you."), frappe.PermissionError)


def _settings():
    return frappe.get_cached_doc(chat_messages.SETTINGS)


def _chat(name: str):
    """The bridge's ChatConversation for a Messages conversation the user may work."""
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
    return ChatConversation(row, settings)


# --- the list ---------------------------------------------------------------------------------------


@frappe.whitelist()
@agent_only
def get_conversations(
    view: str = "mine",
    search: str | None = None,
    cursor: int | str | None = None,
    limit: int | str = PAGE,
) -> dict:
    """The Messages list: newest message first. Every view but All and Spam leaves closed chats
    out; every view but Spam leaves spam out."""
    _require_use()
    if view not in VIEWS:
        frappe.throw(_("Unknown view: {0}").format(view))
    if view == "all" and not chat_messages.is_manager():
        frappe.throw(_("Only managers see all conversations."), frappe.PermissionError)
    start, size = max(cint(cursor), 0), min(max(cint(limit) or PAGE, 1), 100)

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
    if view == "spam":
        query = query.where(chat.spam == 1)
    else:
        query = query.where(chat.spam == 0)
    if view not in ("all", "spam"):
        query = query.where(chat.status != "Resolved")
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
    search = (search or "").strip()
    if search:
        like = f"%{search}%"
        query = query.where(
            chat.contact_name.like(like)
            | chat.contact_phone.like(like)
            | chat.last_message.like(like)
            | (chat.hd_ticket == search)
        )
    rows = (
        query.orderby(chat.last_message_at, order=frappe.qb.desc)
        .limit(size + 1)
        .offset(start)
        .run(as_dict=True)
    )
    more = len(rows) > size
    tagged = chat_messages.tagged_accounts()
    return {
        "data": [_row(r, tagged) for r in rows[:size]],
        "next_cursor": start + size if more else None,
    }


def _row(r, tagged: set[str] | None = None) -> dict:
    from helpdesk.chatwoot_bridge import CHANNEL_LABELS

    assignees = []
    with contextlib.suppress(ValueError):
        assignees = json.loads(r._assign or "[]")
    overdue, waited = chat_messages.over_target(r, _settings())
    return {
        "name": r.name,
        "channel": CHANNEL_LABELS.get(r.channel or "", r.channel or ""),
        "channel_key": r.channel or "",
        "contact_name": r.contact_name or r.contact_phone or _("Customer"),
        "contact_phone": r.contact_phone or "",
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
    Support carries the chat (no Chatwoot)."""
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
        filters={"conversation": row.name},
        fields=[
            "name",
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
        ],
        order_by="sent_at desc, chatwoot_message_id desc",
        limit=MESSAGES_SHOWN,
    )
    messages.reverse()
    files = _files_of([m.name for m in messages])
    if row.unread:
        chat.set_values({"unread": 0})
    ticket = (
        frappe.db.get_value(
            "HD Ticket",
            row.hd_ticket,
            ["status", "agent_group", "_assign"],
            as_dict=True,
        )
        if row.hd_ticket
        else None
    ) or frappe._dict()
    listed = frappe._dict(
        row.as_dict(),
        ticket_status=ticket.status or "",
        agent_group=ticket.agent_group or "",
        _assign=ticket._assign or "",
    )
    return {
        "conversation": _row(listed),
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
        "messages": [_message(m, files.get(m.name, [])) for m in messages],
        "can_move_to_support": bool(row.hd_ticket) and not row.spam,
        "spam": _spam_card(row),
        # phase 34: the purpose, the AI's draft and suggestion, the lead (None while off)
        "purpose": inbox_purposes.describe(chat),
        "draft": row.get("ai_draft") or "",
    }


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


def _message(m, files: list[dict]) -> dict:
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
        "files": files,
        # our post the customer shared, as Company knowledge items (phase 35)
        "shared": inbox_media.shared_view(m.get("shared_items")),
        # copied from Chatwoot's history, not received live (phase 36.6)
        "copied": bool(m.get("copied_from_chatwoot")),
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


def _earlier_tickets(row) -> list[dict]:
    """The contact's other Messages tickets, newest first."""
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
    return [
        {"name": str(t.name), "subject": t.subject, "status": t.status}
        for t in frappe.get_all(
            "HD Ticket",
            filters=filters,
            fields=["name", "subject", "status"],
            order_by="creation desc",
            limit=5,
        )
    ]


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
    chat = _chat(name)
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
            or _("TBO Chat didn't take the message. Try again in a moment.")
        )
    # Suggest mode's measure: the reply beside the AI's draft (sent as drafted, edited, not used)
    draft_use = None if private else ai_receptionist.draft_use(chat, typed)
    # what Chatwoot answers is the message; what we sent fills in anything it leaves out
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
    chat = _chat(name)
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
            or _("TBO Chat didn't take the template. Try again in a moment.")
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
    chat = _chat(name)
    _take_over(chat)
    return {"state": STATES["Open"]}


def _take_over(chat):
    if chat.row.status == "Pending":
        # as the bridge's user, not the bot: a person has the chat now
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
    chat = _chat(name)
    ticket = chat.row.hd_ticket
    if not ticket:
        frappe.throw(_("This chat has no ticket yet."))
    if team:
        if not frappe.db.exists("HD Team", team):
            frappe.throw(_("Team {0} was not found.").format(team))
        frappe.db.set_value("HD Ticket", ticket, "agent_group", team)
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


@frappe.whitelist(methods=["POST"])
@agent_only
def mark_spam(name: str) -> dict:
    """ "Mark as spam": the ticket closes and the chat closes in TBO Chat. The contact's new messages
    are still kept, but open no ticket and get no AI reply until a person clears the mark."""
    _require_use()
    chat = _chat(name)
    marked = chat_messages.mark_spam(chat, frappe.session.user)
    return {"conversations": marked}


@frappe.whitelist(methods=["POST"])
@agent_only
def clear_spam(name: str) -> dict:
    """ "Not spam": the contact's next message opens a new ticket and the AI answers again."""
    _require_use()
    chat = _chat(name)
    return {"conversations": chat_messages.clear_spam(chat)}


@frappe.whitelist(methods=["POST"])
def load_inboxes() -> dict:
    """HD Chatwoot Settings → Channels → Load inboxes: the account's inboxes from TBO Chat."""
    # not frappe.only_for: Frappe v15 skips it in tests, so the rule would go untested
    if "System Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only System Managers can load the inboxes."), frappe.PermissionError
        )
    return chat_messages.load_inboxes()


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
        frappe.throw(_("AI isn't set up. Add an API key in Settings → AI providers."))
    if not ai_receptionist.within_month_cap(chat.settings):
        frappe.throw(_("The AI receptionist reached its monthly cap."))
    text = ai_receptionist.make_draft(chat)
    if text is None:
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
    chat = _chat(name)
    _require_purposes(chat)
    return inbox_purposes.set_purpose(chat, purpose, frappe.session.user)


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
    subject, summary = chat.summarise(ai_receptionist.stored_messages(chat))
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
    """For those who may read HD Chatwoot Event (admins): how many TBO Chat deliveries were not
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
