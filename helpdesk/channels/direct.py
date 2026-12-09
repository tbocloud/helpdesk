# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""What every directly connected channel shares (phase 36.2, docs/meta-direct-design.md).

Out: `DirectSender`, the base of each channel's sender (36.3 to 36.5 write its `deliver`).
- each message it sends gets our message number, and the channel's own id when it gives one;
- **a note is never sent**: it stays in TBO Support;
- status, team and labels are our own row's, which the caller sets: there is nothing to tell the
  channel;
- the chat's history is its kept messages.

In: an adapter turns its webhook into the shape with `customer_message` and `receipt`, which find
the customer's conversation (`open_conversation`: one per customer and account, the one Chatwoot
carried taken over when the channel moves) and number the messages.
"""

import re

import frappe
from frappe.query_builder import Order
from frappe.utils import cint, get_datetime

from helpdesk import channels
from helpdesk.channels import shape

CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
SETTINGS = "HD Chatwoot Settings"
# HD Chat Conversation's status as Chatwoot names it in a payload
STATUS_NAMES = {"Pending": "pending", "Open": "open", "Resolved": "resolved"}
MIN_PHONE_DIGITS = 7


class DirectSender:
    """The base of a directly connected channel's sender: `account` is its HD Messaging Account.
    A subclass writes `deliver`. Like ChatwootSender, it never raises: a failure answers None,
    with `last_error` in words."""

    connection = ""

    def __init__(self, account: str | None = None):
        self.account = account
        self.last_error = ""

    @property
    def can_answer_as_ai(self) -> bool:
        return True

    def deliver(
        self, chat, text: str, files: list | None = None, template: dict | None = None
    ) -> dict | None:
        """Sends on the channel: {"channel_message_id": ...} when the channel took it, else None
        with `last_error` set."""
        raise NotImplementedError

    def sent(self, delivered: dict | None, text: str, as_ai: bool = False):
        """The message just sent, in the shape, or None when the channel didn't take it."""
        if delivered is None:
            return None
        return shape.outgoing(
            channels.next_number(),
            text,
            channel_message_id=delivered.get("channel_message_id"),
            as_ai=as_ai,
        )

    def send_text(self, chat, text: str, as_ai: bool = False):
        return self.sent(self.deliver(chat, text), text, as_ai=as_ai)

    def send_files(self, chat, text: str, files: list[tuple[str, bytes, str]]):
        return self.sent(self.deliver(chat, text, files=files), text)

    def send_template(self, chat, content: str, template: dict):
        return self.sent(self.deliver(chat, content, template=template), content)

    def note(self, chat, text: str, files: list | None = None):
        """An internal note: never sent to the channel. It is a message of TBO Support's only,
        which the caller keeps (the Messages screen does)."""
        return shape.outgoing(channels.next_number(), text, private=True)

    def set_status(self, chat, status: str, as_ai: bool = False):
        """Our own row is the chat's status (the caller sets it): nothing to tell the channel."""
        return None

    def assign_team(self, chat, team_id: int, as_ai: bool = False):
        """Chatwoot's teams only: the Messages ticket's team does this job."""
        return None

    def set_labels(self, chat, labels: list[str]):
        """Chatwoot's labels only."""
        return None

    def history(self, chat) -> list[dict]:
        """The chat's kept messages, in the shape."""
        return kept_messages(chat.row.name)

    def templates(self, settings) -> list[dict]:
        return []


# who sent a kept message, as Chatwoot names it in the shape
SENDER_TYPES = {
    "Customer": "contact",
    "AI": "agent_bot",
    "Staff": "user",
    "System": "user",
}


def kept_messages(conversation: str, limit: int = 20) -> list[dict]:
    """The chat's latest `limit` kept messages (HD Chat Message), oldest first, in the shape the
    bridge reads Chatwoot's history in. Notes and activity lines are left out."""
    rows = frappe.get_all(
        MESSAGE,
        filters={"conversation": conversation, "kind": ["in", ["Text", "Template"]]},
        fields=["name", "chatwoot_message_id", "direction", "sender_type", "content"],
        order_by="sent_at desc, chatwoot_message_id desc",
        limit=limit,
    )
    rows.reverse()
    kinds = {}
    if rows:
        for f in frappe.get_all(
            "HD Chat Message File",
            filters={"parent": ["in", [r.name for r in rows]], "parenttype": MESSAGE},
            fields=["parent", "file_type"],
            order_by="idx asc",
        ):
            kinds.setdefault(f.parent, []).append(f.file_type)
    return [
        {
            "id": cint(r.chatwoot_message_id),
            "kept": r.name,
            "content": r.content or "",
            "message_type": "incoming" if r.direction == "In" else "outgoing",
            "private": False,
            "sender": {"type": SENDER_TYPES.get(r.sender_type, "user")},
            "attachments": [
                {"file_type": (kind or "file").lower()}
                for kind in kinds.get(r.name, [])
            ],
        }
        for r in rows
    ]


class UnconnectedSender(DirectSender):
    """A direct chat whose connection has no sender yet: nothing goes out, in words."""

    def __init__(self, connection: str, account: str | None = None):
        super().__init__(account)
        self.connection = connection

    def deliver(self, chat, text, files=None, template=None):
        self.last_error = channels.unconnected_text(self.connection)
        frappe.log_error(
            title=self.last_error,
            message=f"{CONVERSATION} {chat.row.name}",
        )
        return None


# --- in -----------------------------------------------------------------------------------------


def customer_message(account, customer: dict, message: dict) -> list[tuple[str, dict]]:
    """A customer's message on a direct channel as Chatwoot would have sent it. `account` is the
    HD Messaging Account; `customer` is {id (on the channel), name, phone, email}; `message` holds
    what the adapter read, in the shape (content, created_at, attachments, content_attributes,
    channel_message_id). A conversation that was resolved is first reopened, as Chatwoot does
    (conversation_status_changed): with the AI where it answers in this account, else open."""
    from helpdesk import chat_messages

    row = conversation_row(open_conversation(account, customer))
    sender = {
        "type": "contact",
        "name": str(customer.get("name") or ""),
        "phone_number": str(customer.get("phone") or ""),
        "email": str(customer.get("email") or ""),
    }
    events = []
    status = STATUS_NAMES.get(row.status, "open")
    if row.status == "Resolved":
        settings = frappe.get_cached_doc(SETTINGS)
        with_ai = chat_messages.ai_replies_in(settings, row.inbox_id, row.channel)
        status = "pending" if with_ai else "open"
        events.append(("conversation_status_changed", details(row, sender, status)))
    payload = {
        "content_attributes": {},
        "attachments": [],
        **message,
        "id": number_for(message.get("channel_message_id")),
        "message_type": "incoming",
        "private": False,
        "sender": sender,
        "conversation": details(row, sender, status),
    }
    events.append(("message_created", payload))
    return events


def outside_reply(account, customer_id: str, message: dict) -> list[tuple[str, dict]]:
    """A reply someone typed outside TBO Support (Meta Business Suite, the Instagram app), which
    the channel echoes to us (36.4, decision 3): kept as staff's reply, without a name, and a person
    has the chat now, so the AI stops answering it (as when staff take a chat over in Messages).
    Nothing for a customer TBO Support has no chat with: the chat starts with their message."""
    name = frappe.db.get_value(
        CONVERSATION, {"channel_key": channel_key(account, customer_id)}
    )
    if not name:
        return []
    row = conversation_row(name)
    events = []
    status = STATUS_NAMES.get(row.status, "open")
    if row.status == "Pending":
        status = "open"
        events.append(("conversation_status_changed", details(row, None, status)))
    payload = {
        "content_attributes": {},
        "attachments": [],
        **message,
        "id": number_for(message.get("channel_message_id")),
        "message_type": "outgoing",
        "private": False,
        "status": "sent",
        "sender": {"type": "user", "name": ""},
        "conversation": details(row, None, status),
    }
    events.append(("message_created", payload))
    return events


def receipt(
    channel_message_id: str, status: str, error: str | None = None
) -> list[tuple[str, dict]]:
    """A delivery tick (sent, delivered, read, failed) for our message, as Chatwoot's
    message_updated; nothing for a message TBO Support doesn't know."""
    message = frappe.db.get_value(
        MESSAGE,
        {"channel_message_id": channel_message_id},
        ["chatwoot_message_id", "conversation"],
        as_dict=True,
    )
    if not message or not channel_message_id:
        return []
    row = conversation_row(message.conversation)
    return [
        (
            "message_updated",
            {
                "id": message.chatwoot_message_id,
                "channel_message_id": channel_message_id,
                "status": status,
                "message_type": "outgoing",
                "private": False,
                "sender": {"type": "user"},
                "content_attributes": {"external_error": error} if error else {},
                "conversation": details(row, None, STATUS_NAMES.get(row.status)),
            },
        )
    ]


def open_conversation(account, customer: dict) -> str:
    """The customer's conversation on this account (one per customer and account, reopened like
    Chatwoot's): theirs; else the one Chatwoot carried on this channel, taken over; else a new one,
    numbered from 1,000,000,000. Two first messages at once both insert: the unique channel key
    stops the second, and the bridge retries it in a new transaction, which finds the row."""
    from helpdesk import chat_messages

    customer_id = str(customer.get("id") or "").strip()
    if not customer_id:
        frappe.throw(frappe._("The message names no customer."))
    key = channel_key(account, customer_id)
    name = frappe.db.get_value(CONVERSATION, {"channel_key": key})
    if name:
        return name
    values = {
        "connection": account.connection,
        "messaging_account": account.name,
        "channel_customer_id": customer_id,
        "channel_key": key,
        "inbox_id": account.inbox_id,
    }
    name = chatwoot_conversation(account, customer_id, customer.get("phone"))
    if name:
        frappe.db.set_value(CONVERSATION, name, values)
        return name
    channel = channels.CHANNEL_TYPES[account.connection]
    settings = frappe.get_cached_doc(SETTINGS)
    with_ai = chat_messages.ai_replies_in(settings, account.inbox_id, channel)
    row = frappe.get_doc(
        {
            "doctype": CONVERSATION,
            "conversation_id": channels.next_number(),
            "status": "Pending" if with_ai else "Open",
            "channel": channel,
            **values,
        }
    ).insert(ignore_permissions=True)
    return row.name


def chatwoot_conversation(account, customer_id: str, phone: str | None) -> str | None:
    """The customer's chat that Chatwoot carried on this channel, to go on in: found by their id
    on the channel (Chatwoot's contact_inbox.source_id), or on WhatsApp by their number."""
    chat = frappe.qb.DocType(CONVERSATION)
    query = (
        frappe.qb.from_(chat)
        .select(chat.name)
        .where(chat.channel == channels.CHANNEL_TYPES[account.connection])
        .where(chat.channel_key.isnull())
        .where(
            chat.connection.isnull()
            | (chat.connection == "")
            | (chat.connection == channels.CHATWOOT)
        )
        .orderby(chat.modified, order=Order.desc)
        .limit(1)
    )
    found = query.where(chat.channel_customer_id == customer_id).run(pluck=True)
    if found or account.connection != channels.WHATSAPP:
        return found[0] if found else None
    from helpdesk.chatwoot_bridge import normalized_phone

    digits = re.sub(r"\D", "", phone or customer_id)
    if len(digits) < MIN_PHONE_DIGITS:
        return None
    found = query.where(normalized_phone(chat.contact_phone) == digits).run(pluck=True)
    return found[0] if found else None


def channel_key(account, customer_id: str) -> str:
    return f"{account.connection}:{account.channel_account}:{customer_id}"[:255]


def number_for(channel_message_id: str | None) -> int:
    """Our number for a message: the one it has when we know it (Meta's retry, or an echo of our
    own message), else a new one."""
    if channel_message_id:
        known = frappe.db.get_value(
            MESSAGE, {"channel_message_id": channel_message_id}, "chatwoot_message_id"
        )
        if known:
            return known
    return channels.next_number()


def newer_message(conversation: str, message: dict) -> bool:
    """Whether the customer wrote after `message` in this direct chat (decision 2): Meta may
    deliver a retried older message after a newer one, which then has the higher number, so the
    time it was sent decides; the number only breaks a tie."""
    from helpdesk import chat_messages

    number = cint(message.get("id"))
    kept = (
        frappe.db.get_value(MESSAGE, {"chatwoot_message_id": number}, "sent_at")
        if number
        else None
    )
    when = get_datetime(kept) if kept else chat_messages.sent_at(message)
    row = frappe.qb.DocType(MESSAGE)
    return bool(
        frappe.qb.from_(row)
        .select(row.name)
        .where(row.conversation == conversation)
        .where(row.direction == "In")
        .where(
            (row.sent_at > when)
            | ((row.sent_at == when) & (row.chatwoot_message_id > number))
        )
        .limit(1)
        .run()
    )


def conversation_row(name: str):
    return frappe.db.get_value(
        CONVERSATION,
        name,
        ["name", "conversation_id", "status", "inbox_id", "channel"],
        as_dict=True,
    )


def details(row, sender: dict | None, status: str | None) -> dict:
    """The conversation as a payload names it."""
    values = {
        "id": row.conversation_id,
        "inbox_id": row.inbox_id,
        "channel": row.channel,
        "meta": {"sender": sender} if sender else {},
    }
    if status:
        values["status"] = status
    return values
