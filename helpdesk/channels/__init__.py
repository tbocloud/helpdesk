# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""How TBO Support talks to each chat channel (phase 36.2, docs/meta-direct-design.md).

One message shape comes in (`shape.py`: Chatwoot's message, which every part of Messages reads),
and one sender per connection goes out (`sender_for`). Chatwoot is one connection among others:
WhatsApp, Messenger, Instagram and the website chat each get theirs in 36.3 to 36.5, and an email
account's mail in phase 44. Until a channel moves, Chatwoot carries it as before.
"""

import frappe
from frappe import _
from frappe.utils import cint

CHATWOOT = "Chatwoot"
WHATSAPP, MESSENGER, INSTAGRAM, WEBSITE, EMAIL = (
    "WhatsApp",
    "Messenger",
    "Instagram",
    "Website",
    "Email",
)
DIRECT = (WHATSAPP, MESSENGER, INSTAGRAM, WEBSITE, EMAIL)
# a chat's `channel` keeps Chatwoot's names whatever carries it, so the 24-hour window, Came In By,
# the channel badges and the template rules read it as before
CHANNEL_TYPES = {
    WHATSAPP: "Channel::Whatsapp",
    MESSENGER: "Channel::FacebookPage",
    INSTAGRAM: "Channel::Instagram",
    WEBSITE: "Channel::WebWidget",
    # phase 44: an email account's new mail, one conversation per mail thread
    EMAIL: "Channel::Email",
}
# direct conversations, messages and Channels rows are numbered from here, in the Int columns that
# hold Chatwoot's numbers (hundreds, and no more once it is off); one database sequence for all
NUMBERS, NUMBERS_SLUG = "HD Chat", "_number_seq"
FIRST_NUMBER, LAST_NUMBER = 1_000_000_000, 2_147_483_647

# the sender class of each direct connection (a dotted path)
SENDERS: dict[str, str] = {
    WHATSAPP: "helpdesk.channels.whatsapp.WhatsAppSender",
    MESSENGER: "helpdesk.channels.messenger_platform.MessengerSender",
    INSTAGRAM: "helpdesk.channels.messenger_platform.InstagramSender",
    WEBSITE: "helpdesk.channels.website.WebsiteSender",
    EMAIL: "helpdesk.channels.email.EmailSender",
}
# HD Chatwoot Event's source: Chatwoot's two webhooks, then each direct connection's adapter
CHATWOOT_SOURCES = ("account", "bot")
ADAPTERS: dict[str, str] = {
    "whatsapp": "helpdesk.channels.whatsapp.WhatsAppAdapter",
    "messenger": "helpdesk.channels.messenger_platform.MessengerAdapter",
    "instagram": "helpdesk.channels.messenger_platform.InstagramAdapter",
    "website": "helpdesk.channels.website.WebsiteAdapter",
    "email": "helpdesk.channels.email.EmailAdapter",
}
MESSAGING_ACCOUNT = "HD Messaging Account"


def next_number() -> int:
    """A number for a direct conversation, message or Channels row. A database sequence: no row
    lock is held until the commit, so a long AI job never makes another one wait."""
    return cint(frappe.db.get_next_sequence_val(NUMBERS, slug=NUMBERS_SLUG))


def ensure_numbers():
    """after_install and after_migrate: the sequence, made once (MariaDB and Postgres)."""
    frappe.db.create_sequence(
        NUMBERS,
        slug=NUMBERS_SLUG,
        check_not_exists=True,
        start_value=FIRST_NUMBER,
        max_value=LAST_NUMBER,
    )


def connection_of(row) -> str:
    """What carries a conversation (an HD Chat Conversation row); empty means Chatwoot."""
    return (row.get("connection") if row else None) or CHATWOOT


def is_direct(row) -> bool:
    """Whether TBO Support itself carries the conversation (no Chatwoot)."""
    return connection_of(row) != CHATWOOT


def sender_for(chat):
    """The sender of the chat's connection; `chat` is the bridge's ChatConversation."""
    connection = connection_of(chat.row)
    if connection == CHATWOOT:
        from helpdesk.channels.chatwoot import ChatwootSender

        return ChatwootSender(chat.client)
    account = chat.row.get("messaging_account")
    path = SENDERS.get(connection)
    if not path:
        from helpdesk.channels.direct import UnconnectedSender

        return UnconnectedSender(connection, account)
    return frappe.get_attr(path)(account)


def adapter_for(source: str | None):
    """What turns a logged delivery of this source into the shape (`to_shape`)."""
    if not source or source in CHATWOOT_SOURCES:
        from helpdesk.channels.chatwoot import ChatwootAdapter

        return ChatwootAdapter(source or "account")
    path = ADAPTERS.get(source)
    if not path:
        frappe.throw(_("No connection reads deliveries from {0}.").format(source))
    return frappe.get_attr(path)()


def outreach_account(settings) -> str | None:
    """The WhatsApp account outreach sends from (36.3): the enabled HD Messaging Account whose
    Channels row is the outreach's WhatsApp inbox (HD Chatwoot Settings → WhatsApp inbox ID);
    None while that inbox is Chatwoot's."""
    inbox = cint(settings.get("whatsapp_inbox_id"))
    if not inbox:
        return None
    return frappe.db.get_value(
        MESSAGING_ACCOUNT,
        {"connection": WHATSAPP, "inbox_id": inbox, "enabled": 1},
    )


def outreach_sender(settings):
    """The sender WhatsApp outreach uses (helpdesk/whatsapp_outreach.py): the WhatsApp account
    whose Channels row is the outreach inbox, else Chatwoot's WhatsApp inbox."""
    account = outreach_account(settings)
    if account:
        from helpdesk.channels.whatsapp import WhatsAppSender

        return WhatsAppSender(account)
    from helpdesk.channels.chatwoot import ChatwootSender
    from helpdesk.chatwoot_bridge import ChatwootClient

    return ChatwootSender(ChatwootClient(settings))


class ChatRef:
    """A chat a sender can write to without its HD Chat Conversation row: outreach's new chat."""

    def __init__(self, conversation_id, contact_id=None):
        self.conversation_id = conversation_id
        self.contact_id = contact_id


def unconnected_text(connection: str) -> str:
    return _("TBO Support can't send on {0} yet.").format(connection)
