# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The one message shape (phase 36.2, docs/meta-direct-design.md section 1).

It is the message as Chatwoot's webhook sends it, because every reader of Messages already reads
it: `chat_messages.keep`, `inbox_media.text_for_ai`, the bridge's transcript and prompts, the
purpose reader and the AI receptionist. TBO Support also rebuilds it from its own rows
(`ai_receptionist.stored_messages`, `inbox_media.as_payload`). Each adapter fills these fields;
Chatwoot's webhook already has them. Only the fields below are read.
"""

import time
from typing import TypedDict


class Sender(TypedDict, total=False):
    type: str  # contact (the customer), user (a person), agent_bot (the AI)
    id: int  # Chatwoot's contact or agent id; empty on a direct channel
    name: str
    email: str
    phone_number: str


class Attachment(TypedDict, total=False):
    # image, audio, video, file, location, contact, share, ig_reel, ig_post, story_mention...
    file_type: str
    # a link to fetch the file from (Chatwoot's host, Meta's CDN) or, on WhatsApp, a media id
    # ("whatsapp-media:<id>", 36.3)
    data_url: str
    external_url: str
    coordinates_lat: float
    coordinates_long: float
    fallback_title: str


class Conversation(TypedDict, total=False):
    id: int  # our conversation number (HD Chat Conversation.conversation_id)
    inbox_id: int  # its row in HD Chatwoot Settings → Channels
    channel: str  # Chatwoot's channel type: Channel::Whatsapp, Channel::FacebookPage...
    status: str  # pending (with the AI), open, resolved
    labels: list
    meta: dict  # {"sender": Sender, "hmac_verified": bool}


class Message(TypedDict, total=False):
    id: int  # our message number (HD Chat Message.chatwoot_message_id)
    channel_message_id: str  # the channel's own id (WhatsApp wamid, Meta mid); empty on Chatwoot
    content: str
    message_type: str  # incoming, outgoing, activity, template (or 0 to 3)
    private: bool  # an internal note: never reaches the customer
    created_at: float  # epoch seconds, or an ISO time in UTC
    status: str  # sent, delivered, read, failed
    # in_reply_to (our message number), external_error (why it failed, in words); from 36.3 also
    # referral (an ad's details), button_payload and is_reaction
    content_attributes: dict
    sender: Sender
    attachments: list[Attachment]
    conversation: Conversation


def outgoing(
    number: int,
    content: str,
    channel_message_id: str | None = None,
    as_ai: bool = False,
    private: bool = False,
) -> Message:
    """A message TBO Support just sent (or kept as a note) on a direct channel, in the shape."""
    message: Message = {
        "id": number,
        "content": content or "",
        "message_type": "outgoing",
        "private": private,
        "created_at": time.time(),
        "status": "" if private else "sent",
        "sender": {"type": "agent_bot" if as_ai else "user"},
        "attachments": [],
    }
    if channel_message_id:
        message["channel_message_id"] = channel_message_id
    return message
