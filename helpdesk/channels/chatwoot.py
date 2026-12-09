# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Chatwoot as one connection among others (phase 36.2, docs/meta-direct-design.md).

`ChatwootSender` makes exactly the calls TBO Support made to Chatwoot before 36.2, through
`chatwoot_bridge.ChatwootClient`: the same addresses, tokens (the bridge user's or the bot's) and
bodies. Like the client, it never raises: a failure is logged and answered with None.
"""

import frappe
from frappe.utils import cint

from helpdesk.channels import CHATWOOT, ChatRef


class ChatwootSender:
    connection = CHATWOOT
    # Chatwoot's failures are logged by the client; the screens say "TBO Chat didn't take it"
    last_error = ""

    def __init__(self, client):
        self.client = client

    @property
    def can_answer_as_ai(self) -> bool:
        """The AI answers through Chatwoot's agent bot: without its token, people answer in
        Chatwoot as usual."""
        return bool(self.client.bot_token)

    def send_text(self, chat, text: str, as_ai: bool = False):
        """A message to the customer: the AI's as the bot, else as the bridge user."""
        return self.client.post_message(chat.conversation_id, text, as_bot=as_ai)

    def send_files(self, chat, text: str, files: list[tuple[str, bytes, str]]):
        """A message with files, as a person: `files` are (name, content, MIME type)."""
        return self.client.post_files(chat.conversation_id, text, files)

    def note(self, chat, text: str, files: list[tuple[str, bytes, str]] | None = None):
        """An internal note: a private message in Chatwoot, never shown to the customer."""
        if files:
            return self.client.post_files(
                chat.conversation_id, text, files, private=True
            )
        return self.client.post_message(chat.conversation_id, text, private=True)

    def send_template(self, chat, content: str, template: dict):
        """A WhatsApp template: `content` is its text with the blanks filled in, `template` is
        {name, language, category, processed_params}."""
        return self.client.post_template(chat.conversation_id, content, template)

    def set_status(self, chat, status: str, as_ai: bool = False):
        """open, resolved or pending in Chatwoot; as the bot when the AI hands over."""
        return self.client.toggle_status(chat.conversation_id, status, as_bot=as_ai)

    def assign_team(self, chat, team_id: int, as_ai: bool = False):
        return self.client.assign_team(chat.conversation_id, team_id, as_bot=as_ai)

    def set_labels(self, chat, labels: list[str]):
        """Chatwoot replaces the conversation's labels with this list."""
        return self.client.set_labels(chat.conversation_id, labels)

    def history(self, chat) -> list[dict]:
        """The chat's latest messages as Chatwoot lists them; empty when it can't be reached."""
        data = self.client.get_messages(chat.conversation_id)
        messages = (data or {}).get("payload") if isinstance(data, dict) else data
        return messages if isinstance(messages, list) else []

    def templates(self, settings) -> list[dict] | None:
        """The approved WhatsApp templates of the outreach inbox; None when Chatwoot doesn't
        answer."""
        inbox = self.client.get_inbox(cint(settings.whatsapp_inbox_id))
        if inbox is None:
            return None
        return inbox.get("message_templates") or []

    def start_chat(
        self, settings, to: str, name: str, contact_id=None, conversation_id=None
    ) -> ChatRef:
        """Outreach: the lead's chat in the WhatsApp inbox, from the ids the ERP remembers, else
        a contact found by phone or added, and a new conversation. Raises
        whatsapp_outreach.SendFailure in words."""
        from helpdesk import whatsapp_outreach

        contact = whatsapp_outreach.contact_for(
            self.client, settings, to, name, contact_id
        )
        conversation = whatsapp_outreach.conversation_for(
            self.client, settings, contact, conversation_id
        )
        return ChatRef(conversation, contact)


class ChatwootAdapter:
    """Chatwoot's two webhooks (the account's and the agent bot's, `source`): each delivery is one
    event, already in the shape. The checks are the bridge's (`chatwoot_bridge`): the signature
    (HD Chatwoot Settings.verify_webhook), what needs no work (`ignore_reason`) and the key that
    makes the other webhook's copy a duplicate (`event_key`)."""

    def __init__(self, source: str):
        self.source = source
        self.settings = None

    def verify(self, raw: bytes, headers, token: str | None = None):
        from helpdesk.chatwoot_bridge import SETTINGS

        self.settings = frappe.get_single(SETTINGS)
        self.settings.verify_webhook(self.source, raw, headers, token)

    def deliveries(self, raw: bytes) -> list[dict]:
        """The delivery as one event to log, or why it needs no work (`ignored`)."""
        from helpdesk import chatwoot_bridge as bridge

        payload = bridge.parse_payload(raw)
        event = str(payload.get("event") or "")
        note = bridge.ignore_reason(self.settings, event, payload)
        if note:
            return [frappe._dict(ignored=note)]
        return [
            frappe._dict(
                event=event,
                key=bridge.event_key(event, payload, raw),
                conversation_id=bridge.conversation_id_of(event, payload),
                payload=payload,
            )
        ]

    def to_shape(self, event: str, payload: dict) -> list[tuple[str, dict]]:
        """Chatwoot's payload is the shape."""
        return [(event, payload)]
