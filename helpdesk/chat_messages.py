# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The Messages section (TBO Copilot phase 32): every chat message kept in TBO Support.

A message is one HD Chat Message row per message number (`chatwoot_message_id`: Chatwoot's id until
phase 36.6b, ours since 36.2). The row is written:
- by the channel's webhook (helpdesk/channels): customers' messages, replies typed outside TBO
  Support (Meta Business Suite, the Instagram app); delivery receipts update it;
- or the moment TBO Support sends a message (a person's reply, the AI's, a template, a note), so who
  sent it is known. A receipt of that message then only adds what is missing: the first writer's
  sender stays.

Files are copied into private Files by a background job (`copy_files`), because a webhook must answer
quickly. Story mentions keep no media (Meta's rule), only a note.

Each new message also updates its conversation's list fields: the last message and its time, who
it waits on, unread, and when the 24-hour reply window of WhatsApp, Instagram and Facebook closes.
"""

from datetime import datetime, timezone
from urllib.parse import unquote, urljoin, urlparse

import frappe
import requests
from frappe import _
from frappe.query_builder.functions import Count, Max
from frappe.utils import (
    add_to_date,
    cint,
    convert_utc_to_system_timezone,
    get_datetime,
    now_datetime,
)
from frappe.utils.background_jobs import get_queues_timeout
from pypika.terms import EmptyCriterion, LiteralValue

from helpdesk import channels

MESSAGE = "HD Chat Message"
CONVERSATION = "HD Chat Conversation"
SETTINGS = "HD Chatwoot Settings"

# channels whose free-form replies are allowed only within 24 hours of the customer's last message
WINDOW_CHANNELS = ("Channel::Whatsapp", "Channel::FacebookPage", "Channel::Instagram")
WINDOW_HOURS = 24
# after the 24 hours, a person (never the AI) may still reply on Messenger and Instagram straight
# from Meta, with Meta's HUMAN_AGENT tag, for 7 days from the customer's last message, once Meta
# approved the tag for the app (HD Messaging Account → Human Agent tag approved; phase 36.4)
PEOPLE_DAYS = 7
PEOPLE_CONNECTIONS = ("Messenger", "Instagram")
SENDERS = {"contact": "Customer", "user": "Staff", "agent_bot": "AI"}
# Chatwoot's delivery statuses, in the order they happen; Failed can follow any of them
STATUSES = {
    "sent": "Sent",
    "delivered": "Delivered",
    "read": "Read",
    "failed": "Failed",
}
STATUS_ORDER = ("", "Sent", "Delivered", "Read")
FILE_TYPES = {
    "image": "Image",
    "audio": "Audio",
    "video": "Video",
    "file": "File",
    "location": "Location",
    "contact": "Contact",
    "share": "Share",
    "fallback": "Share",
    "ig_reel": "Share",
    "ig_post": "Share",
    "ig_story": "Story",
    "story_mention": "Story",
}
COPY_TYPES = ("Image", "Audio", "Video", "File")
PREVIEW_CHARS = 140
DOWNLOAD_TIMEOUT = 60
MAX_REDIRECTS = 3
CHUNK = 64 * 1024
MB = 1024 * 1024
TICKET = "HD Ticket"
MESSAGES, SUPPORT = "Messages", "Support"
# phase 36.1: the jobs that keep and answer customers' messages, on their own workers when the
# server runs them (docs/messages.md, "Phase 36")
MESSAGES_QUEUE = "messages"
# HD Ticket's "Came In By" for each Chatwoot channel
CAME_IN_BY = {
    "Channel::Whatsapp": "WhatsApp",
    "Channel::Instagram": "Instagram",
    "Channel::FacebookPage": "Facebook",
    "Channel::WebWidget": "Website chat",
    "Channel::Telegram": "Telegram",
    "Channel::Sms": "SMS",
    "Channel::TwilioSms": "SMS",
    "Channel::Email": "Email",
}
# support@ reaches TBO Support through its own email account: Chatwoot's email inbox stayed out
EMAIL_CHANNEL = "Channel::Email"


def job_queue() -> str:
    """The queue of the jobs that keep and answer customers' messages: `messages` when the server
    runs workers for it (a `workers` entry in common_site_config.json), else `short`. Frappe
    refuses a queue it doesn't know, and a queue without a worker never runs."""
    return MESSAGES_QUEUE if MESSAGES_QUEUE in get_queues_timeout() else "short"


def enabled(settings=None) -> bool:
    settings = settings or frappe.get_cached_doc(SETTINGS)
    return bool(
        cint(settings.get("enabled")) and cint(settings.get("messages_section"))
    )


def is_manager(user: str | None = None) -> bool:
    user = user or frappe.session.user
    roles = frappe.get_roles(user)
    return (
        user == "Administrator" or "System Manager" in roles or "Agent Manager" in roles
    )


def can_use(user: str | None = None) -> bool:
    """The Messages screen is open to managers and the front-desk team's members, while the
    Messages section is on; with purposes on (phase 34), also to the members of each purpose's
    team (sales, HR, marketing...). And to whoever's company role ticks Messages, for that
    company's chats (`company_ticket_sql`)."""
    from helpdesk.company_roles import ticked

    if not enabled(frappe.get_cached_doc(SETTINGS)):
        return False
    user = user or frappe.session.user
    return answers_messages(user) or ticked("messages", user=user)


def answers_messages(user: str) -> bool:
    """A manager, or on a team that answers Messages (Settings → TBO Chat)."""
    settings = frappe.get_cached_doc(SETTINGS)
    if is_manager(user):
        return True
    teams = [settings.get("messages_team")]
    if cint(settings.get("purposes_on")):
        from helpdesk.inbox_purposes import purpose_teams

        teams += purpose_teams()
    teams = [t for t in teams if t]
    return bool(teams) and bool(
        frappe.db.exists("HD Team Member", {"parent": ["in", teams], "user": user})
    )


def company_ticket_sql(user: str, field: str) -> str | None:
    """For someone only their company role's tick lets into Messages: SQL that keeps, by
    `field` (a chat's ticket), the company's chats and those with no company yet; where the
    role says their own, the ones they have. None for everyone else."""
    from helpdesk.company_roles import ticked, ticked_company
    from helpdesk.inbox_purposes import assigned_sql

    if answers_messages(user) or not ticked("messages", user=user):
        return None
    company = ticked_company("messages", user=user)
    if not company:
        return assigned_sql(user, field)
    return (
        f"(ifnull({field}, '') = '' or {field} in (select `name` from `tabHD Ticket` "
        f"where ifnull(`division`, '') in ('', {frappe.db.escape(company)})))"
    )


def company_criterion(ticket, user: str):
    """`company_ticket_sql` for a query that joins the chat's ticket (`ticket`)."""
    condition = company_ticket_sql(user, "`tabHD Ticket`.`name`")
    return LiteralValue(condition) if condition else EmptyCriterion()


def in_their_company(ticket, user: str) -> bool:
    """`company_ticket_sql` for one chat, by its ticket."""
    from helpdesk.company_roles import ticked, ticked_company
    from helpdesk.inbox_purposes import assigned

    if answers_messages(user) or not ticked("messages", user=user):
        return True
    company = ticked_company("messages", user=user)
    if not company:
        return assigned(ticket, user)
    division = ticket and frappe.db.get_value(TICKET, ticket, "division")
    return not division or division == company


def may_read(user: str | None = None) -> bool:
    """Who may read the chats' records (HD Chat Conversation, HD Chat Message) through the
    REST API and the desk: managers always, other agents only while they may use Messages.
    The Agent role keeps read on the doctypes, for the live updates' room (hooks.py)."""
    user = user or frappe.session.user
    return is_manager(user) or can_use(user)


def permission_query(user: str | None = None) -> str | None:
    """HD Chat Conversation: none but for those who may read; a purpose only its team sees
    (phase 34, a job chat) stays with that team."""
    from helpdesk.inbox_purposes import chat_condition

    user = user or frappe.session.user
    return chat_condition(user) if may_read(user) else "1 = 0"


def message_permission_query(user: str | None = None) -> str | None:
    """HD Chat Message: the same, by its conversation."""
    from helpdesk.inbox_purposes import message_condition

    user = user or frappe.session.user
    return message_condition(user) if may_read(user) else "1 = 0"


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    from helpdesk.inbox_purposes import may_see_chat, may_see_message

    user = user or frappe.session.user
    if not may_read(user):
        return False
    if doc.get("doctype") != MESSAGE:
        return may_see_chat(doc, user)
    row = (
        frappe.db.get_value(
            CONVERSATION,
            doc.get("conversation"),
            ["purpose", "hd_ticket"],
            as_dict=True,
        )
        if doc.get("conversation")
        else None
    ) or frappe._dict()
    # its chat's purpose, and its own ticket's: an earlier ticket only its team saw stays theirs
    # after the chat moved on (its files follow, through File's attached-to check)
    return may_see_chat(row, user) and may_see_message(doc, user)


def tickets_for_all(settings=None) -> bool:
    """Every conversation gets a ticket in the Messages section (docs/messages.md, step 2)."""
    settings = settings or frappe.get_cached_doc(SETTINGS)
    return enabled(settings) and bool(cint(settings.get("ticket_every_conversation")))


# --- channels: which inboxes feed Messages (docs/messages.md, step 7) ------------------------------


def inbox_rows(settings, direct: bool | None = None) -> dict:
    """The Channels table by inbox id: all of it, or only Chatwoot's old inboxes (`direct=False`,
    for their chats' history) or only the accounts TBO Support connects to directly (`direct=True`,
    phase 36)."""
    return {
        cint(row.get("inbox_id")): row
        for row in settings.get("inboxes") or []
        if cint(row.get("inbox_id"))
        and (direct is None or bool(row.get("messaging_account")) == direct)
    }


def inbox_switch(settings, inbox_id, channel: str | None, field: str) -> bool:
    """An inbox's "In Messages" or "AI replies". A direct account's row says it. For Chatwoot's
    old inboxes (their chats are history since 36.6b): with none in the table, every inbox but
    email; with rows, the table is the list. A direct account's row never changes that rule."""
    direct = inbox_rows(settings, direct=True).get(cint(inbox_id))
    if direct:
        return bool(cint(direct.get(field)))
    rows = inbox_rows(settings, direct=False)
    if not rows:
        return (channel or "") != EMAIL_CHANNEL
    row = rows.get(cint(inbox_id))
    return bool(row and cint(row.get(field)))


def in_messages_inbox(settings, inbox_id, channel: str | None) -> bool:
    """Whether this inbox's messages are kept and get Messages tickets."""
    return enabled(settings) and inbox_switch(
        settings, inbox_id, channel, "in_messages"
    )


def ai_replies_in(settings, inbox_id, channel: str | None) -> bool:
    """Whether the AI answers new chats in this inbox. The Channels table applies while the
    Messages section is on; before that, the AI answers in every bot inbox, as it always did."""
    if not enabled(settings):
        return True
    return inbox_switch(settings, inbox_id, channel, "ai_replies")


def payload_inbox(payload: dict) -> tuple[int, str]:
    """(inbox id, channel) of a webhook payload: a message's conversation, or the conversation."""
    details = payload.get("conversation") or payload
    inbox = cint(details.get("inbox_id")) or cint(
        (payload.get("inbox") or {}).get("id")
    )
    return inbox, str(details.get("channel") or "")


def row_in_messages(settings, row) -> bool:
    """Whether a conversation (an HD Chat Conversation row) belongs to Messages by its inbox."""
    return in_messages_inbox(settings, row.get("inbox_id"), row.get("channel"))


def inbox_condition(chat, settings):
    """The same rule as a query condition on HD Chat Conversation (`chat`)."""
    rows = inbox_rows(settings, direct=False)
    if not rows:
        # NULL spelled out: a row without a channel is no email inbox
        condition = chat.channel.isnull() | (chat.channel != EMAIL_CHANNEL)
    else:
        chosen = [inbox for inbox, row in rows.items() if cint(row.get("in_messages"))]
        condition = chat.inbox_id.isin(chosen or [0])
    direct = inbox_rows(settings, direct=True)
    if not direct:
        return condition
    chosen = [inbox for inbox, row in direct.items() if cint(row.get("in_messages"))]
    return (condition & chat.inbox_id.notin(list(direct))) | chat.inbox_id.isin(
        chosen or [0]
    )


# --- response target and spam (docs/messages.md, step 7) ------------------------------------------


def response_target(settings=None) -> int:
    """Minutes a customer may wait for a person's reply; 0 for no target."""
    settings = settings or frappe.get_cached_doc(SETTINGS)
    return max(cint(settings.get("response_target_minutes")), 0)


def over_target(row, settings=None) -> tuple[bool, int]:
    """(over the response target, minutes waited) for a chat with a person. The AI's own chats
    and spam don't count: the AI answers within seconds, and spam waits for nobody."""
    since = row.get("waiting_since")
    if not since or row.get("status") != "Open" or cint(row.get("spam")):
        return False, 0
    minutes = max(int((now_datetime() - get_datetime(since)).total_seconds() // 60), 0)
    target = response_target(settings)
    return bool(target) and minutes >= target, minutes


def overdue_count(user: str) -> int:
    """Chats over the response target that are this person's, or nobody's yet: the sidebar."""
    settings = frappe.get_cached_doc(SETTINGS)
    target = response_target(settings)
    if not target or not can_use(user):
        return 0
    from helpdesk.utils import assigned_names_query

    chat = frappe.qb.DocType(CONVERSATION)
    ticket = frappe.qb.DocType(TICKET)
    mine = ticket.name.isin(assigned_names_query(TICKET, user, finished=False))
    # a chat without a ticket is nobody's too
    nobodys = ticket._assign.isnull() | ticket._assign.isin(["", "[]"])
    return (
        frappe.qb.from_(chat)
        .left_join(ticket)
        .on(ticket.name == chat.hd_ticket)
        .select(Count(chat.name))
        .where(ticket.name.isnull() | (ticket.custom_section == MESSAGES))
        .where(chat.status == "Open")
        .where(chat.spam == 0)
        .where(chat.waiting_since.notnull())
        .where(chat.waiting_since <= add_to_date(now_datetime(), minutes=-target))
        .where(inbox_condition(chat, settings))
        .where(mine | nobodys)
        .where(company_criterion(ticket, user))
        .run()[0][0]
    )


def is_spam(row) -> bool:
    """The conversation, or another one of the same contact, was marked as spam. Each new mail is
    a thread of its own (phase 44): the sender's address names the contact there."""
    if cint(row.get("spam")):
        return True
    address = (row.get("contact_email") or "").strip().lower()
    if row.get("connection") == channels.EMAIL and address:
        return bool(
            frappe.db.exists(
                CONVERSATION,
                {"connection": channels.EMAIL, "contact_email": address, "spam": 1},
            )
        )
    contact = cint(row.get("chatwoot_contact_id"))
    return bool(contact) and bool(
        frappe.db.exists(CONVERSATION, {"chatwoot_contact_id": contact, "spam": 1})
    )


def contacts_conversations(row) -> list[str]:
    """This conversation and the contact's others (one Chatwoot contact could have several; a mail
    sender has a thread per mail, so marking spam and clearing it reach all of them, as is_spam
    reads them)."""
    names = {row.name}
    contact = cint(row.get("chatwoot_contact_id"))
    if contact:
        names.update(
            frappe.get_all(
                CONVERSATION, filters={"chatwoot_contact_id": contact}, pluck="name"
            )
        )
    address = (row.get("contact_email") or "").strip().lower()
    if row.get("connection") == channels.EMAIL and address:
        names.update(
            frappe.get_all(
                CONVERSATION,
                filters={"connection": channels.EMAIL, "contact_email": address},
                pluck="name",
            )
        )
    return sorted(names)


def mark_spam(chat, user: str) -> list[str]:
    """Marks the contact's conversations as spam and closes their Messages tickets and chats.
    Their new messages are still kept, but open no ticket and get no AI
    reply until a person clears the mark. `chat` is the bridge's ChatConversation."""
    from helpdesk.chatwoot_bridge import ChatConversation

    marked, stamp = [], now_datetime()
    for name in contacts_conversations(chat.row):
        other = (
            chat
            if name == chat.row.name
            else ChatConversation(frappe.get_doc(CONVERSATION, name), chat.settings)
        )
        if other is not chat and (
            other.in_support() or not row_in_messages(chat.settings, other.row)
        ):
            # the contact's chat with Support (a customer's ERP problem), or in an inbox left
            # out of Messages, is left alone
            continue
        other.set_values({"spam": 1, "spam_marked_by": user, "spam_marked_at": stamp})
        close_as_spam(other, user)
        marked.append(name)
    return marked


def close_as_spam(chat, user: str):
    """Its Messages ticket closed (resolving it resolves the chat, docs step 2); a chat without
    one is resolved directly."""
    ticket = chat.row.hd_ticket
    if ticket:
        doc = frappe.get_doc(TICKET, str(ticket))
        if doc.status != "Closed":
            doc.status = "Closed"
            doc.save(ignore_permissions=True)
            doc.add_comment(
                "Info", _("Closed as spam from Messages by {0}.").format(user)
            )
        return
    if chat.row.status != "Resolved":
        chat.sender.set_status(chat, "resolved")
        chat.set_values({"status": "Resolved"})


def clear_spam(chat) -> list[str]:
    """The mark taken off the contact's conversations: their next message opens a new ticket and
    the AI answers again."""
    names = contacts_conversations(chat.row)
    for name in names:
        frappe.db.set_value(
            CONVERSATION,
            name,
            {"spam": 0, "spam_marked_by": None, "spam_marked_at": None},
        )
    chat.row.update({"spam": 0, "spam_marked_by": None, "spam_marked_at": None})
    return names


def in_messages(ticket) -> bool:
    """Whether a ticket is a Messages ticket (its section), not a Support one."""
    if not ticket:
        return False
    section = ticket.get("custom_section") if hasattr(ticket, "get") else None
    if section is None:
        section = frappe.db.get_value(TICKET, str(ticket), "custom_section")
    return section == MESSAGES


def came_in_by(channel: str | None) -> str:
    return CAME_IN_BY.get(channel or "", "Other chat")


def support_only(filters):
    """Support's ticket lists leave out Messages tickets, unless the filter already asks for a
    section (a manager looking at Messages tickets there). `filters` is a dict or a list of
    [field, op, value] / [doctype, field, op, value]; it is changed in place and returned."""
    if isinstance(filters, dict):
        filters.setdefault("custom_section", ("!=", MESSAGES))
        return filters
    names_section = any(
        isinstance(row, (list, tuple))
        and "custom_section" in [str(part) for part in row[:2]]
        for row in filters
    )
    if not names_section:
        filters.append(["custom_section", "!=", MESSAGES])
    return filters


# --- reading a message in the shape (channels/shape.py) ------------------------------------------------------------------


def message_type(message: dict) -> str:
    from helpdesk.chatwoot_bridge import message_type_of

    return message_type_of(message)


def sender_of(message: dict) -> str:
    """Customer, AI, Staff or System."""
    from helpdesk.chatwoot_bridge import sender_type_of

    kind = message_type(message)
    if kind == "activity":
        return "System"
    sender = sender_type_of(message)
    if not sender and kind == "incoming":
        # Chatwoot's webhook leaves "type" out of a contact's sender (a WhatsApp message on
        # demo-tbo, 4 Dec 2026): an incoming message is the customer's, as is_customer_message reads
        return "Customer"
    return SENDERS.get(sender, "Staff")


def kind_of(message: dict) -> str:
    kind = message_type(message)
    if kind == "activity":
        return "Activity"
    if message.get("private"):
        return "Note"
    if kind == "template":
        return "Template"
    return "Text"


def direction_of(message: dict) -> str:
    return "In" if message_type(message) == "incoming" else "Out"


def staff_member(message: dict) -> str | None:
    """The TBO Support user who sent a message, matched by email; staff sign in with Microsoft."""
    from helpdesk.chatwoot_bridge import sender_type_of

    if sender_type_of(message) != "user":
        return None
    email = str((message.get("sender") or {}).get("email") or "").strip().lower()
    if not email:
        return None
    return frappe.db.get_value("User", {"name": email, "enabled": 1}) or None


def tagged_accounts() -> set[str]:
    """The enabled Messenger and Instagram accounts Meta approved the Human Agent tag for."""
    return set(
        frappe.get_all(
            "HD Messaging Account",
            filters={
                "enabled": 1,
                "human_agent_tag": 1,
                "connection": ["in", PEOPLE_CONNECTIONS],
            },
            pluck="name",
        )
    )


def people_until(row, tagged: set[str] | None = None):
    """Until when a person may still reply after the 24-hour window (PEOPLE_DAYS), or None when
    the chat has no such time. `row` is the chat's HD Chat Conversation; `tagged` the accounts of
    `tagged_accounts`, when the caller already has them."""
    closes = row.get("window_closes_at")
    account = row.get("messaging_account")
    if not closes or not account or row.get("connection") not in PEOPLE_CONNECTIONS:
        return None
    if account not in (tagged_accounts() if tagged is None else tagged):
        return None
    return add_to_date(get_datetime(closes), days=PEOPLE_DAYS - 1)


def sent_at(message: dict):
    """When the message was sent, to show and order it: now when Chatwoot didn't say. Never the
    reply window's start (`parse_sent_at`)."""
    return parse_sent_at(message) or now_datetime()


def parse_sent_at(message: dict):
    """Chatwoot sends created_at as epoch seconds or as an ISO time in UTC: the site's local
    time, or None when it is missing or unreadable."""
    stamp = message.get("created_at")
    try:
        if (
            isinstance(stamp, int | float)
            or str(stamp or "").replace(".", "", 1).isdigit()
        ):
            moment = datetime.fromtimestamp(float(stamp), tz=timezone.utc)
        elif stamp:
            moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
        else:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    utc = moment.astimezone(timezone.utc).replace(tzinfo=None)
    # Datetime fields hold the site's local time, without a zone
    return convert_utc_to_system_timezone(utc).replace(tzinfo=None)


def delivery(message: dict) -> tuple[str, str]:
    """(status, why it failed)."""
    status = STATUSES.get(str(message.get("status") or "").lower(), "")
    error = ""
    if status == "Failed":
        error = str(
            (message.get("content_attributes") or {}).get("external_error") or ""
        )
    return status, error[:1000]


def reply_to(message: dict) -> int:
    return cint((message.get("content_attributes") or {}).get("in_reply_to"))


def file_rows(message: dict) -> list[dict]:
    rows = []
    for attachment in message.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        file_type = FILE_TYPES.get(
            str(attachment.get("file_type") or "").lower(), "Other"
        )
        url = str(attachment.get("data_url") or attachment.get("external_url") or "")
        row = {"file_type": file_type, "source_url": url[:1000], "note": ""}
        if attachment.get("file_name"):
            # the customer's own name for a file a direct channel holds by id (a WhatsApp document)
            row["file_name"] = safe_name(str(attachment["file_name"]))
        if file_type == "Story":
            # Meta does not allow keeping a story's media: only that the customer mentioned us
            row["source_url"] = ""
            row["note"] = _(
                "A story mentioning us. Its media isn't kept (Meta's rule)."
            )
        elif file_type == "Location":
            lat, lng = (
                attachment.get("coordinates_lat"),
                attachment.get("coordinates_long"),
            )
            if lat is not None and lng is not None:
                row["note"] = _("Location: {0}, {1}").format(lat, lng)
                row["source_url"] = f"https://maps.google.com/?q={lat},{lng}"
        elif file_type in ("Contact", "Share", "Other"):
            row["note"] = str(attachment.get("fallback_title") or "")[:500]
        rows.append(row)
    return rows


def ad_text(referral) -> str:
    """One line for the ad (or post) a customer's message came from: a click-to-WhatsApp ad's
    headline, text, address and id (phase 36.3, `content_attributes.referral`)."""
    if not isinstance(referral, dict):
        return ""
    what = _("our post") if referral.get("source_type") == "post" else _("our ad")
    said = " — ".join(
        " ".join(str(referral.get(field)).split())
        for field in ("headline", "body")
        if referral.get(field)
    )
    where = ", ".join(
        part
        for part in (
            str(referral.get("source_url") or ""),
            _("id {0}").format(referral["source_id"])
            if referral.get("source_id")
            else "",
        )
        if part
    )
    if not (said or where):
        return ""
    line = _("From {0}: {1}").format(what, said or _("no headline"))
    return (f"{line} ({where})" if where else line)[:1000]


def preview(text: str, files: list[dict]) -> str:
    text = " ".join(str(text or "").split())
    if not text and files:
        text = "[" + ", ".join(_(row["file_type"]) for row in files) + "]"
    return text[:PREVIEW_CHARS]


# --- keeping a message ----------------------------------------------------------------------------


def keep(
    conversation,
    message: dict,
    author: str | None = None,
    sender_type: str | None = None,
    kind: str | None = None,
    files: list[dict] | None = None,
):
    """The message's row, written or brought up to date; None when the message has no id.

    `conversation` is the bridge's ChatConversation. `author`, `sender_type` and `kind` are given
    when TBO Support itself sent the message (a person's reply, note or template): they win over
    what the webhook says, also when its copy got here first. `files` are the rows of files TBO
    Support sent, already stored here."""
    mid = cint(message.get("id"))
    if not mid or not conversation.row.name:
        return None
    if not row_in_messages(conversation.settings, conversation.row):
        # an inbox left out of Messages (Channels): nothing of it is kept
        return None
    status, error = delivery(message)
    stamp = parse_sent_at(message)
    existing = frappe.db.get_value(
        MESSAGE,
        {"chatwoot_message_id": mid},
        ["name", "status", "content", "author", "sender_type", "kind", "direction"],
        as_dict=True,
    )
    if existing:
        ours = {"author": author, "sender_type": sender_type, "kind": kind}
        update_known(existing, message, status, error, ours)
        if files:
            merge_files(existing.name, files)
        notify(conversation.row.name, existing.direction)
        return existing.name

    files = files if files is not None else file_rows(message)
    doc = new_message(conversation.row, message, author, sender_type, kind, files)
    # phase 35: the voice notes and files to read are marked, and our shared post recognised
    from helpdesk import inbox_media

    inbox_media.before_keep(doc, message, conversation.settings)
    # a duplicate id (the other webhook's copy, a moment earlier) raises; the bridge retries
    # the event in a new transaction, which then finds the row
    doc.insert(ignore_permissions=True)
    touch(conversation, doc, files, time_known=stamp is not None)
    tell_ticket(conversation, doc)
    if any(row["file_type"] in COPY_TYPES and row["source_url"] for row in files):
        frappe.enqueue(
            "helpdesk.chat_messages.copy_files",
            queue=job_queue(),
            message=doc.name,
            enqueue_after_commit=True,
            now=frappe.flags.in_test,
        )
    notify(conversation.row.name, doc.direction)
    # the people with the chat told when the person writes again (docs/messages.md, "Teams
    # notices"); a person's reply ends the wait
    from helpdesk import messages_notices

    messages_notices.on_message_kept(conversation.row.name, doc)
    return doc.name


def merge_files(name: str, files: list[dict]):
    """TBO Support's own upload, when the webhook's copy of the message got here first: each file
    fills the webhook's row in its place (same position and type, keeping what the webhook said)
    or is added. A file already there, or a row the copy job filled, is never added twice."""
    doc = frappe.get_doc(MESSAGE, name)
    known = {row.file for row in doc.files if row.file}
    changed = False
    for index, new in enumerate(files):
        if new.get("file") and new.get("file") in known:
            continue
        slot = doc.files[index] if index < len(doc.files) else None
        if slot and slot.file_type == new.get("file_type"):
            if not slot.file:
                slot.file = new.get("file")
                slot.file_name = new.get("file_name")
                slot.size = new.get("size")
                changed = True
            continue
        doc.append("files", new)
        changed = True
    if changed:
        doc.save(ignore_permissions=True)


def new_message(
    row,
    message: dict,
    author: str | None = None,
    sender_type: str | None = None,
    kind: str | None = None,
    files: list[dict] | None = None,
):
    """The HD Chat Message for `message` in the conversation `row`, not inserted yet (`keep`)."""
    status, error = delivery(message)
    return frappe.get_doc(
        {
            "doctype": MESSAGE,
            "conversation": row.name,
            "hd_ticket": row.hd_ticket or None,
            "chatwoot_message_id": cint(message.get("id")),
            # a direct channel's own id (phase 36): its duplicates and delivery ticks find it
            "channel_message_id": str(message.get("channel_message_id") or "")[:255],
            "direction": direction_of(message),
            "sender_type": sender_type or sender_of(message),
            "author": author or staff_member(message),
            "kind": kind or kind_of(message),
            "content": str(message.get("content") or "").strip(),
            "reply_to": reply_to(message) or None,
            # the ad the customer came from (a direct channel's referral, phase 36.3)
            "from_ad": ad_text(
                (message.get("content_attributes") or {}).get("referral")
            )
            or None,
            "sent_at": sent_at(message),
            "status": status,
            "error": error,
            "files": files if files is not None else file_rows(message),
        }
    )


def update_known(
    existing, message: dict, status: str, error: str, ours: dict | None = None
):
    """A message seen before: delivery moves forward only, text that arrived later fills in, and
    what TBO Support knows about its own message (who sent it, its kind) wins."""
    values = {
        field: value
        for field, value in (ours or {}).items()
        if value and existing.get(field) != value
    }
    if status and moves_forward(existing.status or "", status):
        values["status"] = status
        if status == "Failed":
            values["error"] = error
    content = str(message.get("content") or "").strip()
    if content and not existing.content:
        values["content"] = content
    if values:
        frappe.db.set_value(MESSAGE, existing.name, values, update_modified=False)


def notify(conversation: str, direction: str):
    """Live update: the Messages screens reload this conversation. It goes to the room of
    HD Chat Conversation (the page joins it while open). Any agent may join that room, since
    Frappe checks the doctype, not a record; so only the conversation's name and whether the
    customer wrote travel."""
    from frappe.realtime import get_doctype_room

    frappe.publish_realtime(
        "helpdesk:chat-message",
        {"conversation": conversation, "direction": direction},
        room=get_doctype_room(CONVERSATION),
        after_commit=True,
    )


def moves_forward(current: str, new: str) -> bool:
    if new == current:
        return False
    if new == "Failed":
        return current != "Read"
    if current == "Failed":
        return False
    return STATUS_ORDER.index(new) > STATUS_ORDER.index(current or "")


def touch(conversation, doc, files: list[dict], time_known: bool = True):
    """The conversation's list fields after a new message; an older message arriving late
    changes nothing."""
    if doc.kind in ("Note", "Activity"):
        return
    row = conversation.row
    when = get_datetime(doc.sent_at)
    last = (
        get_datetime(row.get("last_message_at")) if row.get("last_message_at") else None
    )
    newest = not last or when >= last
    values = {}
    if newest:
        values.update(last_message_at=when, last_message=preview(doc.content, files))
    if doc.direction == "In":
        # the customer's own newest message sets the reply window, even when a reply (the AI's,
        # whose webhook can come first) is newer: the preview stays the newer message's
        theirs = (
            get_datetime(row.get("customer_last_message_at"))
            if row.get("customer_last_message_at")
            else None
        )
        if not theirs or when >= theirs:
            values.update(customer_last_message_at=when, unread=1)
            if newest:
                values["waiting_on"] = "Us"
            if not row.get("waiting_since") and (
                newest or not person_replied_since(row, when)
            ):
                # the response target counts from the first message no person has answered; a
                # late message that a person's reply already followed starts no wait
                values["waiting_since"] = when
        if time_known and (row.get("channel") or "") in WINDOW_CHANNELS:
            # the window follows the customer's newest known time. A message whose time Chatwoot
            # didn't give is shown at the time it was kept, but never moves the window, nor holds
            # back a later-processed message whose time is known
            closes = add_to_date(when, hours=WINDOW_HOURS)
            known = row.get("window_closes_at")
            if not known or closes > get_datetime(known):
                values["window_closes_at"] = closes
    elif newest:
        # the AI's message in a chat people have, and haven't answered, leaves it waiting for them
        if not (
            doc.sender_type == "AI"
            and row.get("status") == "Open"
            and row.get("waiting_since")
        ):
            values["waiting_on"] = "Customer"
        if doc.sender_type == "Staff":
            # a person answered (text, files or a template); the AI's replies don't count
            values["waiting_since"] = None
    if values:
        conversation.set_values(values)


def tell_ticket(conversation, doc):
    """A person's reply in a Messages chat is the ticket's reply, as an email is a Support
    ticket's (HDTicket.on_communication_update): its first response is recorded and the ticket
    waits on the customer, so an answered chat stops escalating. The AI's replies don't count."""
    if (
        doc.direction != "Out"
        or doc.sender_type != "Staff"
        or doc.kind not in ("Text", "Template")
        or not doc.hd_ticket
        or not in_messages(doc.hd_ticket)
    ):
        return
    # the customer already has the message: whatever the ticket's rules say, it stays kept
    frappe.db.savepoint("tell_ticket")
    try:
        record_reply(
            str(doc.hd_ticket),
            get_datetime(doc.sent_at),
            answered=conversation.row.get("waiting_on") == "Customer",
        )
    except Exception:  # noqa: BLE001 - the ticket's clock must not lose a sent message
        frappe.db.rollback(save_point="tell_ticket")
        frappe.log_error(
            title=_("Reply not recorded on ticket {0}").format(doc.hd_ticket)
        )


def record_reply(name: str, when, answered: bool):
    """`answered`: nothing came from the customer after it."""
    ticket = frappe.get_doc(TICKET, name)
    if ticket.status_category == "Resolved" or when < get_datetime(ticket.creation):
        return
    ticket.first_responded_on = ticket.first_responded_on or when
    if not ticket.last_agent_response or when > get_datetime(
        ticket.last_agent_response
    ):
        ticket.last_agent_response = when
    if answered and cint(
        frappe.db.get_single_value("HD Settings", "auto_update_status")
    ):
        ticket.status = (
            frappe.db.get_single_value("HD Settings", "update_status_to")
            or ticket.status
        )
    ticket.save(ignore_permissions=True)


def person_replied_since(row, when) -> bool:
    """A person's reply in this chat (text, files or a template; never the AI's) sent at `when` or
    later."""
    if not row.get("name"):
        return False
    return bool(
        frappe.db.exists(
            MESSAGE,
            {
                "conversation": row.name,
                "direction": "Out",
                "sender_type": "Staff",
                "kind": ["in", ["Text", "Template"]],
                "sent_at": [">=", when],
            },
        )
    )


# --- files ----------------------------------------------------------------------------------------


def copy_files(message: str):
    """Background job: a private copy of each file of the message, within the size limit. Then the
    voice notes and files to read are read (phase 35, `inbox_media.after_copy`)."""
    from helpdesk import inbox_media

    doc = frappe.get_doc(MESSAGE, message)
    if copy_rows(doc):
        doc.save(ignore_permissions=True)
        # a job chat's CV goes on its ticket too (phase 34)
        from helpdesk.inbox_purposes import files_copied

        files_copied(doc)
    # voice notes, pictures and files read for staff and the AI (phase 35)
    inbox_media.after_copy(doc)


def copy_rows(doc) -> bool:
    """A private copy of each of the message's files not copied yet, within the size limit;
    whether any row changed (the caller saves)."""
    settings = frappe.get_cached_doc(SETTINGS)
    limit = max(cint(settings.get("max_file_mb")) or 25, 1) * MB
    changed = False
    for row in doc.files:
        if row.file or row.file_type not in COPY_TYPES or not row.source_url:
            continue
        row.note, saved = copy_one(doc, row, limit)
        if saved:
            row.file, row.file_name, row.size = saved
        changed = True
    return changed


# Messenger's and Instagram's media come from Meta's own servers: only these hosts, over https
# (Messenger serves a customer's files from cdn.fbsbx.com too, phase 36.4)
META_MEDIA_HOSTS = ("lookaside.fbsbx.com", "lookaside.facebook.com", "cdn.fbsbx.com")
META_MEDIA_DOMAINS = (".fbcdn.net", ".cdninstagram.com")


def is_meta_media(url: str) -> bool:
    """A file on Meta's media servers, over https; never an address a message could point anywhere."""
    parsed = urlparse(url)
    name = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        name in META_MEDIA_HOSTS or name.endswith(META_MEDIA_DOMAINS)
    )


# a file a direct channel holds by its id (phase 36.3) and what fetches it: (content, name)
MEDIA_FETCHERS = {
    "whatsapp-media:": "helpdesk.channels.whatsapp.fetch_media",
    # a website visitor's upload, held on their HD Website Visitor (phase 36.5)
    "website-file:": "helpdesk.channels.website.fetch_upload",
    # a mail's attachment, kept on its Communication (phase 44)
    "email-file:": "helpdesk.channels.email.fetch_attachment",
}


def fetcher_for(url: str):
    prefix = next((p for p in MEDIA_FETCHERS if (url or "").startswith(p)), None)
    return frappe.get_attr(MEDIA_FETCHERS[prefix]) if prefix else None


def copy_one(doc, row, limit: int) -> tuple[str, tuple | None]:
    """(note, (file url, name, size) or None)."""
    url = row.source_url
    fetcher = fetcher_for(url)
    if fetcher:
        try:
            data, name = fetcher(doc, row, limit)
        except FileTooBig:
            return _("Not copied: bigger than {0} MB.").format(limit // MB), None
        except MediaNotFetched as e:
            return _("Not copied yet: {0}").format(str(e)[:200]), None
        return save_copy(doc, safe_name(name), data)
    if not is_meta_media(url):
        # only files Meta serves
        return _("Not copied: the file isn't on Meta's servers."), None
    try:
        data = download(url, limit, allowed=is_meta_media)
    except RedirectRefused:
        return (
            _("Not copied: Meta sent it to an address it isn't allowed to come from."),
            None,
        )
    except FileTooBig:
        return _("Not copied: bigger than {0} MB.").format(limit // MB), None
    except requests.RequestException as e:
        return _("Not copied yet: {0}").format(str(e)[:200]), None
    return save_copy(doc, file_name(url, row.file_type, doc.chatwoot_message_id), data)


def save_copy(doc, name: str, data: bytes) -> tuple[str, tuple | None]:
    """The file kept privately on the message: (note, (file url, name, size) or None). A file
    Frappe won't keep (a broken picture or PDF fails its checks) is noted, never fails the job."""
    frappe.db.savepoint("chat_file_copy")
    try:
        saved = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": name,
                "is_private": 1,
                "content": data,
                "attached_to_doctype": MESSAGE,
                "attached_to_name": doc.name,
            }
        ).insert(ignore_permissions=True)
    except frappe.ValidationError as e:
        frappe.db.rollback(save_point="chat_file_copy")
        frappe.clear_last_message()
        return _("Not copied: {0}").format(str(e)[:200]), None
    except Exception as e:  # noqa: BLE001 - the file's own checks (pictures, PDFs) may raise anything
        frappe.db.rollback(save_point="chat_file_copy")
        frappe.clear_last_message()
        return (
            _("Not copied: the file is damaged ({0}).").format(type(e).__name__),
            None,
        )
    return "", (saved.file_url, name, len(data))


class FileTooBig(Exception):
    pass


class RedirectRefused(Exception):
    pass


class MediaNotFetched(Exception):
    """A direct channel couldn't give the file; the text says why, in words."""


def download(
    url: str,
    limit: int,
    hosts: set[str] | None = None,
    headers: dict | None = None,
    allowed=None,
) -> bytes:
    """The file's bytes, following at most MAX_REDIRECTS redirects, each only to an address
    `allowed` takes (by default one of `hosts`). `headers` carry a direct channel's token
    (phase 36.3): they go only to addresses `allowed` takes."""
    if allowed is None:

        def allowed(address: str) -> bool:
            parsed = urlparse(address)
            return parsed.scheme in ("http", "https") and parsed.hostname in (
                hosts or set()
            )

    options = {"headers": headers} if headers else {}
    for _hop in range(MAX_REDIRECTS + 1):
        with requests.get(
            url,
            stream=True,
            timeout=DOWNLOAD_TIMEOUT,
            allow_redirects=False,
            **options,
        ) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("Location") or "")
                if not allowed(url):
                    raise RedirectRefused
                continue
            response.raise_for_status()
            if cint(response.headers.get("Content-Length")) > limit:
                raise FileTooBig
            parts, size = [], 0
            for chunk in response.iter_content(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise FileTooBig
                parts.append(chunk)
        return b"".join(parts)
    raise requests.TooManyRedirects(_("More than {0} redirects").format(MAX_REDIRECTS))


def file_name(url: str, file_type: str, message_id) -> str:
    name = safe_name(unquote(urlparse(url).path.rsplit("/", 1)[-1]))
    return name or f"{file_type.lower()}-{message_id}"


def safe_name(name: str) -> str:
    """A file name with only letters, digits and . _ - and spaces."""
    name = "".join(ch for ch in str(name or "").strip() if ch.isalnum() or ch in "._- ")
    return name[:120].strip(" .")


# --- Move to Support ------------------------------------------------------------------------------


def move_to_support(ticket: str) -> str:
    """A Messages ticket that is really a customer's ERP problem becomes a Support ticket.

    What a Support ticket gets when it arrives, and a Messages ticket skipped, runs now: the
    customer's own people (ticket owner or project team), triage, Copilot and the coordinators'
    notice. The chat stays the ticket's channel: the customer's next messages become replies on the
    ticket, as for any chat ticket, and replies go back on the same channel. The AI receptionist
    says its last line and stops on the chat (helpdesk.ai_receptionist.hand_to_support)."""
    from helpdesk import ai_receptionist, triage
    from helpdesk.channels import email as mail_channel
    from helpdesk.chatwoot_bridge import ChatConversation
    from helpdesk.copilot import conversation as copilot_chat
    from helpdesk.copilot import people, runs

    doc = frappe.get_doc(TICKET, str(ticket))
    if doc.get("custom_section") != MESSAGES:
        frappe.throw(_("Ticket {0} is not in Messages.").format(doc.name))
    doc.db_set("custom_section", SUPPORT)
    chat = ChatConversation.for_ticket(doc.name)
    if chat:
        # only messages from now on become replies on the ticket: the earlier ones are in Messages
        message = frappe.qb.DocType(MESSAGE)
        last = (
            frappe.qb.from_(message)
            .select(Max(message.chatwoot_message_id))
            .where(message.conversation == chat.row.name)
            .run()
        )
        chat.set_values({"last_synced_message_id": cint(last[0][0] if last else 0)})
        if not mail_channel.is_mail(chat.row):
            # Copilot's stage lines reach the chat, as for a ticket the AI raised; never a
            # mail thread's (phase 44): the ticket goes on as any mail ticket
            copilot_chat.tbo_chat_ticket(chat.row.name, doc.name)
        # the AI receptionist's last line; it never writes in this chat again
        try:
            ai_receptionist.hand_to_support(chat, doc.name)
        except Exception:  # noqa: BLE001 - the move must not fail over the chat's last line
            frappe.log_error(
                title=_("TBO Chat's last AI line failed for {0}").format(doc.name)
            )
    # the front desk's person keeps it; the customer's owner and developer join them
    doc.assign_customer_owner(beside_people=True)
    triage.auto_triage_ticket(doc, None)
    runs.on_ticket_insert(doc)
    people.on_ticket_insert(doc)
    doc.add_comment(
        "Info", _("Moved from Messages to Support by {0}.").format(frappe.session.user)
    )
    return doc.name


# how many of a ticket's mails come along to its thread in Messages, the newest
MOVED_MAILS = 20


def why_not_to_messages(doc) -> str | None:
    """Why a ticket can't move to Messages, in words; None when it can: a customer's mail in a
    mailbox that is on in Messages."""
    from helpdesk.channels import email as mail_channel

    settings = frappe.get_cached_doc(SETTINGS)
    if doc.get("custom_section") == MESSAGES:
        return _("Ticket {0} is already in Messages.").format(doc.name)
    if not doc.get("email_account") or doc.is_alert():
        return _("Only a ticket that came in by mail can move to Messages.")
    row = mail_channel.thread_row(doc.name)
    if not row and frappe.db.exists(CONVERSATION, {"hd_ticket": str(doc.name)}):
        return _("This ticket belongs to a chat.")
    if not mail_channel.in_messages(
        settings, mail_channel.account_for(doc.email_account)
    ):
        return _("{0} is off in Messages (HD Chatwoot Settings → Channels).").format(
            doc.email_account
        )
    return None


def move_to_messages(ticket: str, purpose: str | None = None) -> str:
    """A mail ticket in Support that isn't support (a job, a sales question) becomes a Messages
    ticket (phase 47): the reverse of `move_to_support`.

    Its mails become its thread in Messages, and the person's `purpose` routes it to that purpose's
    team; without purposes, to the front desk. Copilot's run stops. Returns the conversation."""
    from helpdesk import inbox_purposes
    from helpdesk.channels import email as mail_channel
    from helpdesk.chatwoot_bridge import ChatConversation
    from helpdesk.copilot import runs

    doc = frappe.get_doc(TICKET, str(ticket))
    refused = why_not_to_messages(doc)
    if refused:
        frappe.throw(refused)
    settings = frappe.get_cached_doc(SETTINGS)
    chosen = inbox_purposes.get(purpose) if inbox_purposes.on(settings) else None
    if inbox_purposes.on(settings) and (
        not chosen or not cint(chosen.enabled) or chosen.routing != inbox_purposes.TEAM
    ):
        frappe.throw(_("Choose what the mail is about."))
    run = runs.active_run(doc.name)
    if run:
        if run.state not in runs.CANCELLABLE:
            frappe.throw(
                _("Copilot is working on this ticket ({0}), so it stays.").format(
                    run.state
                )
            )
        runs.transition(
            run, "Cancelled", runs.SYSTEM, note="the ticket moved to Messages"
        )
    doc.db_set(
        {
            "custom_section": MESSAGES,
            "custom_came_in_by": came_in_by(mail_channel.CHANNEL),
        }
    )
    mails = mail_channel.mails_of(doc.name, MOVED_MAILS)
    if not mail_channel.thread_row(doc.name):
        received = [m for m in mails if m.sent_or_received == "Received"]
        if not received or not mail_channel.start_thread(settings, received[0]):
            frappe.throw(_("This ticket has no mail to show in Messages."))
    chat = ChatConversation.for_ticket(doc.name)
    # it may have been in Messages before, and moved to Support
    chat.set_values({"ai_stopped": 0})
    user = frappe.session.user
    if chosen:
        inbox_purposes.set_purpose(chat, chosen.name, user)
    else:
        team = inbox_purposes.team_of(None, settings)
        inbox_purposes.place(doc.name, team, None, None, {}, by=user)
    for mail in mails:
        mail_channel.log(mail_channel.thread_row(doc.name), mail)
    doc.add_comment("Info", _("Moved from Support to Messages by {0}.").format(user))
    return chat.row.name
