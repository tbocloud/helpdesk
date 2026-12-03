# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""How TBO Support talks to each chat channel (phase 36.2, docs/meta-direct-design.md).

One message shape comes in (`shape.py`: Chatwoot's message, which every part of Messages reads),
and one sender per connection goes out (`sender_for`). Chatwoot is one connection among others:
WhatsApp, Messenger, Instagram and the website chat each get theirs in 36.3 to 36.5. Until a
channel moves, Chatwoot carries it as before.
"""

import frappe
from frappe import _

CHATWOOT = "Chatwoot"
WHATSAPP, MESSENGER, INSTAGRAM, WEBSITE = (
    "WhatsApp",
    "Messenger",
    "Instagram",
    "Website",
)
DIRECT = (WHATSAPP, MESSENGER, INSTAGRAM, WEBSITE)

# the sender class of each direct connection (a dotted path); 36.3 to 36.5 add theirs
SENDERS: dict[str, str] = {}
# HD Chatwoot Event's source: Chatwoot's two webhooks, then each direct connection's adapter
CHATWOOT_SOURCES = ("account", "bot")
ADAPTERS: dict[str, str] = {}


def connection_of(row) -> str:
    """What carries a conversation (an HD Chat Conversation row); empty means Chatwoot."""
    return (row.get("connection") if row else None) or CHATWOOT


def sender_for(chat):
    """The sender of the chat's connection; `chat` is the bridge's ChatConversation."""
    connection = connection_of(chat.row)
    if connection == CHATWOOT:
        from helpdesk.channels.chatwoot import ChatwootSender

        return ChatwootSender(chat.client)
    path = SENDERS.get(connection)
    if not path:
        frappe.throw(unconnected_text(connection))
    return frappe.get_attr(path)(chat.row.get("messaging_account"))


def adapter_for(source: str | None):
    """What turns a logged delivery of this source into the shape (`to_shape`)."""
    if not source or source in CHATWOOT_SOURCES:
        from helpdesk.channels.chatwoot import ChatwootAdapter

        return ChatwootAdapter(source or "account")
    path = ADAPTERS.get(source)
    if not path:
        frappe.throw(_("No connection reads deliveries from {0}.").format(source))
    return frappe.get_attr(path)()


def outreach_sender(settings):
    """The sender WhatsApp outreach uses (helpdesk/whatsapp_outreach.py): Chatwoot's WhatsApp
    inbox until WhatsApp moves (36.3)."""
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
