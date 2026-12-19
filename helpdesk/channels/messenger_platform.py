# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Facebook Messenger and Instagram straight from Meta (phase 36.4, docs/messages.md,
docs/meta-direct-design.md section 11; the design is the design repo's phases/phase-36.md,
approved 4 Dec 2026).

Both come through Meta's Messenger Platform with the Page's token (Instagram through Facebook
Login: the Instagram account linked to the Page; the owner's decision 1), so one module serves
both; `MessengerAdapter`/`InstagramAdapter` and `MessengerSender`/`InstagramSender` differ only
in their names, limits and files.

In: Meta's webhook (`helpdesk.api.meta_messages.messenger` and `.instagram`):
- a delivery is checked against the app secret of each enabled account of the channel (the
  X-Hub-Signature-256 header) before anything in it is read, and only the Pages (or Instagram
  accounts) whose secret signed it are read;
- each item of `entry[].messaging` becomes one HD Chatwoot Event (`ms:<mid>`, `ig:<mid>`, ticks
  `ms-status:<mid>:<status>`, a Messenger read `ms-read:<customer>:<watermark>`), logged and
  queued like every connection's (36.1); its job turns it into the shape (`to_shape`).
- an echo of a message typed in Meta Business Suite or the Instagram app is kept as a staff reply
  without a name, and the AI stops answering that chat (decision 3); an echo of our own message
  is skipped (`SENT_KEY` marks what we sent, before Meta can echo it).

Out: `MessengerSender` and `InstagramSender` send text and files to the customer's id on the
channel (the chat's `channel_customer_id`). Within 24 hours of the customer's last message as a
reply (`RESPONSE`); after that, only a person's reply, for 7 days, with Meta's HUMAN_AGENT tag,
when the account says Meta approved it (decision 2). Never the AI. A note is never sent.

Files: a customer's file comes as a link on Meta's CDN, which the copy job downloads
(`chat_messages.may_fetch` allows only Meta's hosts). Messenger takes our files as an upload;
Instagram only fetches them from a link: `file_link` signs one for 15 minutes.
"""

import hashlib
import hmac
import json
import mimetypes
import re

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, get_url, now_datetime

from helpdesk import channels
from helpdesk.channels import direct
from helpdesk.channels.direct import DirectSender
from helpdesk.channels.whatsapp import (
    NotSent,
    as_dict,
    as_list,
    event_key,
    refuse,
    secret,
)
from helpdesk.integrations.meta.graph import GraphClient, MetaError, retrying

ACCOUNT = "HD Messaging Account"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
SIGNATURE_HEADER = "X-Hub-Signature-256"
CHALLENGE = re.compile(r"[0-9A-Za-z._-]{1,200}")
WEBHOOK_METHODS = {
    channels.MESSENGER: "helpdesk.api.meta_messages.messenger",
    channels.INSTAGRAM: "helpdesk.api.meta_messages.instagram",
}
FILE_METHOD = "helpdesk.api.meta_messages.file"
# what Meta names each channel's deliveries, and our event keys' prefix
OBJECTS = {channels.MESSENGER: "page", channels.INSTAGRAM: "instagram"}
PREFIXES = {channels.MESSENGER: "ms", channels.INSTAGRAM: "ig"}
SOURCES = {channels.MESSENGER: "messenger", channels.INSTAGRAM: "instagram"}
HUMAN_AGENT = {"messaging_type": "MESSAGE_TAG", "tag": "HUMAN_AGENT"}
RESPONSE = {"messaging_type": "RESPONSE"}
# what we sent, so its echo is known before our copy of the message is committed
SENT_KEY = "helpdesk:meta-sent:"
SENT_SECONDS = 60 * 60
# a click on an ad that opened a chat already there comes before the customer's message
AD_KEY = "helpdesk:meta-ad:"
AD_SECONDS = 60 * 60
MB = 1024 * 1024
MAX_AD_CHARS = 500
FILE_LINK_SECONDS = 15 * 60
FILE_KEEP_HOURS = 24
# Instagram: what it takes, and up to what size; anything else isn't sent
INSTAGRAM_KINDS = {
    "image/png": ("image", 8 * MB),
    "image/jpeg": ("image", 8 * MB),
    "audio/aac": ("audio", 25 * MB),
    "audio/mp4": ("audio", 25 * MB),
    "audio/x-m4a": ("audio", 25 * MB),
    "audio/m4a": ("audio", 25 * MB),
    "audio/wav": ("audio", 25 * MB),
    "audio/x-wav": ("audio", 25 * MB),
    "video/mp4": ("video", 25 * MB),
    "video/ogg": ("video", 25 * MB),
    "video/x-msvideo": ("video", 25 * MB),
    "video/quicktime": ("video", 25 * MB),
    "video/webm": ("video", 25 * MB),
    "application/pdf": ("file", 25 * MB),
}
MESSENGER_LIMIT = 25 * MB
# Meta's attachment types, as Messages keeps them (chat_messages.FILE_TYPES)
FILE_KINDS = ("image", "audio", "video", "file")


def channel_name(connection: str) -> str:
    return _("Instagram") if connection == channels.INSTAGRAM else _("Facebook")


def send_failed_title(connection: str) -> str:
    return _("{0} didn't take a message").format(channel_name(connection))


# Meta's words when a token with Standard access messages someone without a role on the app
# ("(#10) Cannot message users who are not admins, developers or testers of the app")
ROLE_LIMIT = "not admins, developers or testers"


def error_words(connection: str, error: MetaError) -> str:
    """Meta's refusal in words staff understand; what Meta said when it isn't one of these.
    Codes: Meta's "Messenger Platform error codes"."""
    code, subcode = cint(error.code), cint(error.subcode)
    name = channel_name(connection)
    said = " ".join(str(error.user_message or "").split())[:300]
    if code == 10 and subcode in (2018278, 2534022):
        return _(
            "More than 24 hours have passed since the customer last wrote: {0} takes no more replies (a person may reply for 7 days only once Meta approves the Human Agent tag)."
        ).format(name)
    if subcode == 2018028 or (code == 10 and ROLE_LIMIT in said):
        return _(
            "Meta lets this token message only people with a role on the Meta app (error {0}): a system user's Page token reaches everyone only once App Review approves messaging. Until then, use a Page token made by a person who is an admin of the Page."
        ).format(code or "-")
    if code == 551 or subcode in (1545041, 2018108):
        return _(
            "This person isn't receiving messages from us right now (they blocked us, or can't receive them)."
        )
    if subcode == 2018109:
        return _("The file is too big for {0}.").format(name)
    if subcode == 2018008:
        return _("{0} couldn't fetch the file from TBO Support.").format(name)
    if subcode == 2018338 or code == 613:
        return _(
            "Too many messages at once, or too many with the Human Agent tag: it was tried again and still refused. Try again later."
        )
    if subcode == 2018001:
        return _("{0} doesn't know this customer any more.").format(name)
    if code == 190:
        return _(
            "Meta refused the Page token (expired or removed): add a new one to the messaging account."
        )
    if code in (10, 200):
        # Meta's own reason first: the permission is only a guess (an 18 Dec 2026 refusal was
        # Standard access's limit to the app's people, shown as a missing permission)
        return _("{0} (error {1}). The Page token may lack {2}.").format(
            said or _("{0} refused it").format(name),
            code,
            "instagram_manage_messages"
            if connection == channels.INSTAGRAM
            else "pages_messaging",
        )
    return said or _("{0} refused it (error {1}).").format(name, code or "-")


def words_for(connection: str, error: Exception) -> str:
    if isinstance(error, MetaError):
        return error_words(connection, error)
    return str(error)


def webhook_url(connection: str) -> str:
    """The address Meta calls for this channel (GET to check it, POST with each delivery)."""
    return get_url(f"/api/method/{WEBHOOK_METHODS[connection]}")


def enabled_accounts(connection: str) -> list:
    return frappe.get_all(
        ACCOUNT,
        filters={"connection": connection, "enabled": 1},
        fields=["name", "channel_account"],
        order_by="creation asc",
    )


def subscription_answer(connection: str, query) -> str | None:
    """Meta's check of the webhook: the challenge to answer when the token is the verify token of
    an enabled account of this channel (compared in constant time), else None."""
    mode = str(query.get("hub.mode") or "")
    token = str(query.get("hub.verify_token") or "")
    challenge = str(query.get("hub.challenge") or "")
    if mode != "subscribe" or not token or not CHALLENGE.fullmatch(challenge):
        return None
    tokens = [secret(a.name, "verify_token") for a in enabled_accounts(connection)]
    # every token compared, so the time taken says nothing about which one matched
    matches = [hmac.compare_digest(token.encode(), t.encode()) for t in tokens if t]
    return challenge if any(matches) else None


def our_number(mid) -> int | None:
    """Our number for a message Meta names by its id, when we kept it."""
    if not mid:
        return None
    return frappe.db.get_value(
        MESSAGE, {"channel_message_id": str(mid)}, "chatwoot_message_id"
    )


def mark_sent(mid: str):
    """Ours: its echo is skipped, even when it comes before our copy is committed."""
    if mid:
        frappe.cache.set_value(f"{SENT_KEY}{mid}", 1, expires_in_sec=SENT_SECONDS)


def we_sent(mid) -> bool:
    return bool(mid) and (
        bool(frappe.cache.get_value(f"{SENT_KEY}{mid}")) or bool(our_number(mid))
    )


def ad_details(referral) -> dict | None:
    """An ad's details a chat came with (a click-to-Messenger or click-to-Instagram ad), in the
    shape WhatsApp's take (chat_messages.ad_text). Other referrals (an m.me link) are not kept."""
    referral = as_dict(referral)
    if not (referral.get("ad_id") or str(referral.get("source") or "") == "ADS"):
        return None
    context = as_dict(referral.get("ads_context_data"))
    details = {
        "source_type": "ad",
        "source_id": str(referral.get("ad_id") or ""),
        "source_url": "",
        "headline": str(context.get("ad_title") or ""),
        "body": "",
    }
    details = {k: " ".join(v.split())[:MAX_AD_CHARS] for k, v in details.items()}
    return details if any(details.values()) else None


def timestamp_of(item: dict) -> int | None:
    """Meta's time of a messaging item (epoch milliseconds) in seconds."""
    stamp = cint(item.get("timestamp"))
    return stamp // 1000 if stamp else None


# --- in ------------------------------------------------------------------------------------------


class MessagingAdapter:
    """Meta's Messenger Platform webhook for one channel: the signature, one event per messaging
    item, and the shape."""

    connection = ""

    def __init__(self):
        # the Page's (or Instagram account's) id → HD Messaging Account, of the accounts whose
        # app secret signed the delivery being read
        self.accounts: dict[str, str] = {}

    @property
    def source(self) -> str:
        return SOURCES[self.connection]

    @property
    def prefix(self) -> str:
        return PREFIXES[self.connection]

    def verify(self, raw: bytes, headers, token: str | None = None):
        """Refused unless an enabled account's app secret signed these exact bytes."""
        signature = str(headers.get(SIGNATURE_HEADER) or "").strip().encode()
        signed = {}
        for account in enabled_accounts(self.connection):
            app_secret = secret(account.name, "app_secret")
            if not app_secret:
                continue
            expected = (
                "sha256="
                + hmac.new(app_secret.encode(), raw or b"", hashlib.sha256).hexdigest()
            ).encode()
            if hmac.compare_digest(expected, signature):
                signed[str(account.channel_account)] = account.name
        if not signed:
            refuse()
        self.accounts = signed

    def deliveries(self, raw: bytes) -> list[dict]:
        """Each message, echo, tap, reaction and tick of the delivery as one event to log, or why
        it needs no work."""
        from helpdesk.chatwoot_bridge import parse_payload

        payload = parse_payload(raw)
        name = channel_name(self.connection)
        if payload.get("object") != OBJECTS[self.connection]:
            return [frappe._dict(ignored=_("Not a {0} delivery.").format(name))]
        found = []
        for entry in as_list(payload.get("entry")):
            entry = as_dict(entry)
            ours = str(entry.get("id") or "")
            account = self.accounts.get(ours)
            if not account:
                found.append(
                    frappe._dict(
                        ignored=_(
                            "{0} isn't an enabled account of the app that signed it."
                        ).format(ours or "-")
                    )
                )
                continue
            for item in as_list(entry.get("messaging")):
                found.extend(self.read_item(account, ours, as_dict(item)))
        return found or [frappe._dict(ignored=_("Nothing to keep in this delivery."))]

    def read_item(self, account: str, ours: str, item: dict) -> list[dict]:
        sender = str(as_dict(item.get("sender")).get("id") or "")
        to = str(as_dict(item.get("recipient")).get("id") or "")
        base = {"account": account, "timestamp": timestamp_of(item)}
        if "message" in item:
            message = as_dict(item.get("message"))
            mid = str(message.get("mid") or "")
            if not mid:
                return [frappe._dict(ignored=_("A message without an id."))]
            if message.get("is_echo"):
                if we_sent(mid):
                    return [frappe._dict(ignored=_("Our own message, sent from here."))]
                return [
                    self.event(
                        "message_created",
                        (self.prefix, mid),
                        {**base, "customer": to, "echo": True, "message": message},
                    )
                ]
            if message.get("is_deleted"):
                return [frappe._dict(ignored=_("A message the customer took back."))]
            return [
                self.event(
                    "message_created",
                    (self.prefix, mid),
                    {**base, "customer": sender, "message": message},
                )
            ]
        if "postback" in item:
            postback = as_dict(item.get("postback"))
            mid = (
                str(postback.get("mid") or "")
                or f"postback-{sender}-{base['timestamp']}"
            )
            return [
                self.event(
                    "message_created",
                    (self.prefix, mid),
                    {**base, "customer": sender, "postback": postback, "mid": mid},
                )
            ]
        if "reaction" in item:
            reaction = as_dict(item.get("reaction"))
            if reaction.get("action") == "unreact":
                return [frappe._dict(ignored=_("A reaction taken back."))]
            mid = f"reaction-{reaction.get('mid')}-{sender}-{base['timestamp']}"
            return [
                self.event(
                    "message_created",
                    (self.prefix, mid),
                    {**base, "customer": sender, "reaction": reaction, "mid": mid},
                )
            ]
        if "delivery" in item:
            mids = [str(m) for m in as_list(as_dict(item["delivery"]).get("mids")) if m]
            if not mids:
                return [frappe._dict(ignored=_("A delivery tick without message ids."))]
            return [self.tick(base, mid, "delivered") for mid in mids]
        if "read" in item:
            read = as_dict(item.get("read"))
            if read.get("mid"):
                return [self.tick(base, str(read["mid"]), "read")]
            watermark = cint(read.get("watermark"))
            if not watermark:
                return [frappe._dict(ignored=_("A read tick without a time."))]
            return [
                self.event(
                    "message_updated",
                    (f"{self.prefix}-read", sender, str(watermark)),
                    {**base, "customer": sender, "watermark": watermark},
                )
            ]
        if "referral" in item:
            referral = ad_details(item.get("referral"))
            if not referral:
                return [frappe._dict(ignored=_("A referral that isn't an ad's."))]
            return [
                self.event(
                    "ad_referral",
                    (f"{self.prefix}-ad", sender, str(base["timestamp"] or "")),
                    {**base, "customer": sender, "referral": referral},
                )
            ]
        return [frappe._dict(ignored=_("An event TBO Support doesn't use."))]

    def event(self, name: str, key: tuple, payload: dict) -> dict:
        return frappe._dict(event=name, key=event_key(*key), payload=payload)

    def tick(self, base: dict, mid: str, status: str) -> dict:
        return self.event(
            "message_updated",
            (f"{self.prefix}-status", mid, status),
            {**base, "status": {"id": mid, "status": status}},
        )

    def to_shape(self, event: str, payload: dict) -> list[tuple[str, dict]]:
        """The logged event as Chatwoot would have sent it."""
        if event == "message_updated":
            status = as_dict(payload.get("status"))
            if status:
                return read_up_to(
                    payload, str(status.get("id") or ""), str(status.get("status"))
                )
            return read_up_to(payload, watermark=cint(payload.get("watermark")))
        account = frappe.get_doc(ACCOUNT, payload.get("account"))
        customer_id = str(payload.get("customer") or "")
        if event == "ad_referral":
            # kept for the customer's next message, which comes just after
            frappe.cache.set_value(
                f"{AD_KEY}{account.name}:{customer_id}",
                payload.get("referral"),
                expires_in_sec=AD_SECONDS,
            )
            return []
        message = read_message(payload)
        if payload.get("echo"):
            return direct.outside_reply(account, customer_id, message)
        attributes = message["content_attributes"]
        if "referral" not in attributes:
            remembered = frappe.cache.get_value(f"{AD_KEY}{account.name}:{customer_id}")
            if remembered:
                attributes["referral"] = remembered
                frappe.cache.delete_value(f"{AD_KEY}{account.name}:{customer_id}")
        customer = {
            "id": customer_id,
            "name": customer_name(account, customer_id)
            or _("{0} user").format(channel_name(account.connection)),
        }
        return direct.customer_message(account, customer, message)


class MessengerAdapter(MessagingAdapter):
    connection = channels.MESSENGER


class InstagramAdapter(MessagingAdapter):
    connection = channels.INSTAGRAM


def read_message(payload: dict) -> dict:
    """What the shape takes from one messaging item (direct.customer_message adds the rest)."""
    attributes, attachments, content = {}, [], ""
    if payload.get("postback"):
        postback = as_dict(payload["postback"])
        content = str(postback.get("title") or "")
        attributes["button_payload"] = str(postback.get("payload") or "")[:500]
        referral = ad_details(postback.get("referral"))
        if referral:
            attributes["referral"] = referral
        mid = str(payload.get("mid") or "")
    elif payload.get("reaction"):
        reaction = as_dict(payload["reaction"])
        content = str(reaction.get("emoji") or reaction.get("reaction") or "")
        attributes["is_reaction"] = True
        reacted = our_number(reaction.get("mid"))
        if reacted:
            attributes["in_reply_to"] = reacted
        mid = str(payload.get("mid") or "")
    else:
        message = as_dict(payload.get("message"))
        mid = str(message.get("mid") or "")
        content = str(message.get("text") or "")
        for attachment in as_list(message.get("attachments")):
            kept = attachment_of(as_dict(attachment))
            if kept:
                attachments.append(kept)
        quick = as_dict(message.get("quick_reply"))
        if quick.get("payload"):
            attributes["button_payload"] = str(quick["payload"])[:500]
        replied = as_dict(message.get("reply_to"))
        if replied.get("story"):
            # a reply to our story: its media isn't kept (Meta's rule), only that it was one
            content = _("(A reply to our story) {0}").format(content).strip()
        elif our_number(replied.get("mid")):
            attributes["in_reply_to"] = our_number(replied.get("mid"))
        referral = ad_details(message.get("referral"))
        if referral:
            attributes["referral"] = referral
        if message.get("is_unsupported"):
            content = content or _("[A message Meta doesn't pass on to TBO Support]")
    return {
        "channel_message_id": mid,
        "content": content,
        # Meta's time: a retried older message keeps its place
        "created_at": payload.get("timestamp"),
        "attachments": attachments,
        "content_attributes": attributes,
    }


def attachment_of(attachment: dict) -> dict | None:
    """One of Meta's attachments as Messages keeps it (Chatwoot's names, chat_messages.FILE_TYPES):
    files by their address on Meta's CDN; shared posts and reels as a link in words; a story
    mention as a note only."""
    kind = str(attachment.get("type") or "")
    body = as_dict(attachment.get("payload"))
    url = str(body.get("url") or "")
    if kind in FILE_KINDS:
        return {"file_type": kind, "data_url": url} if url else None
    if kind == "story_mention":
        return {"file_type": "story_mention"}
    if kind in ("share", "ig_reel", "reel", "ig_post", "fallback", "template"):
        title = str(body.get("title") or attachment.get("title") or "")
        said = " ".join(part for part in (title, url) if part)
        return {
            "file_type": "ig_reel" if kind == "reel" else kind,
            "fallback_title": said[:500] or _("A shared post"),
        }
    if kind == "location":
        point = as_dict(body.get("coordinates"))
        return {
            "file_type": "location",
            "coordinates_lat": point.get("lat"),
            "coordinates_long": point.get("long"),
        }
    return {
        "file_type": "fallback",
        "fallback_title": _(
            "[An attachment of a kind TBO Support doesn't show: {0}]"
        ).format(kind or "-"),
    }


def read_up_to(
    payload: dict, mid: str = "", status: str = "read", watermark: int = 0
) -> list[tuple[str, dict]]:
    """Ticks for our messages. Messenger's delivery names each message; a read says how far the
    customer read (Instagram by a message, Messenger by a time), which covers every message of
    ours in the chat before it."""
    if mid and status != "read":
        return direct.receipt(mid, status)
    conversation = None
    until = None
    if mid:
        message = frappe.db.get_value(
            MESSAGE,
            {"channel_message_id": mid},
            ["conversation", "sent_at"],
            as_dict=True,
        )
        if not message:
            return []
        conversation, until = message.conversation, get_datetime(message.sent_at)
    elif watermark:
        account = frappe.get_doc(ACCOUNT, payload.get("account"))
        conversation = frappe.db.get_value(
            CONVERSATION,
            {"channel_key": direct.channel_key(account, str(payload.get("customer")))},
        )
        from helpdesk import chat_messages

        until = chat_messages.sent_at({"created_at": watermark / 1000})
    if not conversation or not until:
        return []
    unread = frappe.get_all(
        MESSAGE,
        filters={
            "conversation": conversation,
            "direction": "Out",
            "channel_message_id": ["is", "set"],
            "status": ["!=", "Read"],
            "sent_at": ["<=", until],
        },
        pluck="channel_message_id",
        order_by="sent_at desc",
        limit=50,
    )
    events = []
    for found in unread:
        events.extend(direct.receipt(found, "read"))
    return events


def customer_name(account, customer_id: str) -> str:
    """The customer's name: the chat's, once it has one; else Meta's profile API (Messenger: first
    and last name; Instagram: the name, else @username). Empty when Meta gives none (the message is
    never held up by it)."""
    known = frappe.db.get_value(
        CONVERSATION,
        {"channel_key": direct.channel_key(account, customer_id)},
        "contact_name",
    )
    if known:
        return known
    instagram = account.connection == channels.INSTAGRAM
    try:
        sender = sender_for_account(account.name)
        profile = retrying(
            lambda: sender.client().call(
                "GET",
                customer_id,
                params={
                    "fields": "name,username" if instagram else "first_name,last_name"
                },
            )
        )
    except (MetaError, NotSent):
        return ""
    if instagram:
        username = str(profile.get("username") or "")
        return str(profile.get("name") or "") or (f"@{username}" if username else "")
    return " ".join(
        str(profile.get(part) or "") for part in ("first_name", "last_name")
    ).strip()


# --- out -----------------------------------------------------------------------------------------


def utf8_size(text: str) -> int:
    return len(text.encode())


def split_text(text: str, limit: int, size=len) -> list[str]:
    """`text` in parts no bigger than `limit` (`size` measures it: characters, or UTF-8 bytes for
    Instagram), cut at a line break, else a space, where one is near; never inside a character."""
    text = (text or "").strip()
    parts = []
    while size(text) > limit:
        used, cut = 0, 0
        for index, char in enumerate(text):
            used += size(char)
            if used > limit:
                break
            cut = index + 1
        nice = text.rfind("\n", cut // 2, cut)
        if nice <= 0:
            nice = text.rfind(" ", cut // 2, cut)
        cut = nice if nice > 0 else cut
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    parts.append(text)
    return [part for part in parts if part] or [""]


class PageSender(DirectSender):
    """Sends on the chat's Page (or Instagram account): `account` is its HD Messaging Account.
    Never raises: a failure answers None, with `last_error` in words and an Error Log."""

    connection = ""
    # Messenger's limit: 2,000 characters a message
    max_text = 2000
    text_size = staticmethod(len)

    def __init__(self, account: str | None = None):
        super().__init__(account)
        self._doc = None

    @property
    def doc(self):
        if self._doc is None and self.account:
            self._doc = frappe.get_doc(ACCOUNT, self.account)
        return self._doc

    @property
    def can_answer_as_ai(self) -> bool:
        return bool(self.doc and self.doc.enabled and self.token())

    def token(self) -> str:
        return self.doc.get_password("access_token", raise_exception=False) or ""

    def ready(self):
        doc = self.doc
        name = channel_name(self.connection)
        if not doc or doc.connection != self.connection:
            raise NotSent(
                _("The chat's {0} account isn't there any more.").format(name)
            )
        if not doc.enabled:
            raise NotSent(_("{0} account {1} is switched off.").format(name, doc.name))
        if not self.token():
            raise NotSent(
                _("{0} account {1} has no Page token.").format(name, doc.name)
            )
        return doc

    def client(self) -> GraphClient:
        doc = self.ready()
        return GraphClient(
            self.token(), doc.get_password("app_secret", raise_exception=False)
        )

    def failed(self, error: Exception, about: str) -> None:
        self.last_error = words_for(self.connection, error)
        frappe.log_error(
            title=send_failed_title(self.connection),
            message=f"{about}: {self.last_error}",
        )

    def deliver(self, chat, text, files=None, template=None):
        try:
            if template:
                raise NotSent(
                    _("{0} has no templates.").format(channel_name(self.connection))
                )
            to = recipient(chat)
            terms = self.terms(chat)
            client = self.client()
            prepared = [
                self.prepare(name, content, mime) for name, content, mime in files or []
            ]
            ids = self.send_text_parts(client, to, text, terms) if text else []
            for kind, name, content, mime in prepared:
                ids.append(self.send_file(client, to, terms, kind, name, content, mime))
        except (MetaError, NotSent) as error:
            self.failed(error, f"{CONVERSATION} {chat_name(chat)}")
            return None
        if not ids:
            self.last_error = _("Write a message or add a file first.")
            return None
        return {"channel_message_id": ids[0]}

    def terms(self, chat) -> dict:
        """How Meta allows this message: a reply within the 24 hours; after them, only a person's
        reply (the caller says so: `chat.person_replying`), with the HUMAN_AGENT tag, for 7 days
        from the customer's last message, when Meta approved the tag for the app (decision 2).
        Never the AI, never an automatic message."""
        from helpdesk import chat_messages

        row = getattr(chat, "row", None) or {}
        closes = row.get("window_closes_at")
        if not closes or get_datetime(closes) > now_datetime():
            return RESPONSE
        name = channel_name(self.connection)
        until = chat_messages.people_until(row)
        if not getattr(chat, "person_replying", False) or not until:
            raise NotSent(
                _(
                    "More than 24 hours have passed since the customer last wrote: {0} takes no more replies from here."
                ).format(name)
            )
        if get_datetime(until) <= now_datetime():
            raise NotSent(
                _(
                    "More than 7 days have passed since the customer last wrote: {0} takes no more replies. Reply by email."
                ).format(name)
            )
        return HUMAN_AGENT

    def post(self, client: GraphClient, **body) -> str:
        """One message to the customer; Meta's id for it (its mid), marked as ours at once."""
        answer = retrying(
            lambda: client.call(
                "POST",
                "me/messages",
                # if Meta doesn't answer, it may have sent it: never twice
                safe_to_retry=False,
                **body,
            )
        )
        mid = str(answer.get("message_id") or "")
        if not mid:
            raise NotSent(
                _("{0} didn't say it took the message.").format(
                    channel_name(self.connection)
                )
            )
        mark_sent(mid)
        return mid

    def send_text_parts(self, client, to: str, text: str, terms: dict) -> list[str]:
        """A text over the channel's limit goes in parts; the first part's id is the message's. A
        part that fails after the first went out is logged, the message stays sent."""
        ids = []
        for part in self.parts(text):
            try:
                ids.append(
                    self.post(
                        client,
                        json={
                            "recipient": {"id": to},
                            "message": {"text": part},
                            **terms,
                        },
                    )
                )
            except (MetaError, NotSent) as error:
                if not ids:
                    raise
                self.failed(error, _("A later part of a long message"))
                break
        return ids

    def parts(self, text: str) -> list[str]:
        return split_text(text, self.max_text, self.text_size)

    def prepare(self, name: str, content: bytes, mime: str) -> tuple:
        raise NotImplementedError

    def send_file(self, client, to, terms, kind, name, content, mime) -> str:
        raise NotImplementedError


class MessengerSender(PageSender):
    """Messenger: 2,000 characters a message; files uploaded with the message (25 MB)."""

    connection = channels.MESSENGER

    def prepare(self, name, content, mime):
        mime = clean_mime(mime, name)
        if len(content or b"") > MESSENGER_LIMIT:
            raise NotSent(
                _("{0} is bigger than Facebook takes ({1} MB).").format(
                    name, MESSENGER_LIMIT // MB
                )
            )
        kind = mime.split("/", 1)[0]
        return (
            kind if kind in ("image", "audio", "video") else "file",
            name,
            content,
            mime,
        )

    def send_file(self, client, to, terms, kind, name, content, mime):
        return self.post(
            client,
            data={
                "recipient": json.dumps({"id": to}),
                "message": json.dumps(
                    {"attachment": {"type": kind, "payload": {"is_reusable": False}}}
                ),
                **terms,
            },
            files={"filedata": (name, content, mime)},
        )


class InstagramSender(PageSender):
    """Instagram: 1,000 bytes a message; pictures (8 MB), voice, video and PDFs (25 MB), which
    Instagram fetches from a link signed for 15 minutes (`file_link`)."""

    connection = channels.INSTAGRAM
    # Instagram's: 1,000 bytes (UTF-8)
    max_text = 1000
    text_size = staticmethod(utf8_size)

    def prepare(self, name, content, mime):
        mime = clean_mime(mime, name)
        kind, limit = INSTAGRAM_KINDS.get(mime, (None, 0))
        if not kind:
            raise NotSent(
                _(
                    "Instagram takes only pictures (PNG, JPEG), voice notes, videos and PDFs: {0} can't go. Send it by email."
                ).format(name)
            )
        if len(content or b"") > limit:
            raise NotSent(
                _(
                    "{0} is bigger than Instagram takes for this kind of file ({1} MB)."
                ).format(name, limit // MB)
            )
        return (kind, name, content, mime)

    def send_file(self, client, to, terms, kind, name, content, mime):
        link = file_link(self.doc.name, name, content)
        return self.post(
            client,
            json={
                "recipient": {"id": to},
                "message": {"attachment": {"type": kind, "payload": {"url": link}}},
                **terms,
            },
        )


def sender_for_account(account: str) -> PageSender:
    connection = frappe.db.get_value(ACCOUNT, account, "connection")
    if connection == channels.INSTAGRAM:
        return InstagramSender(account)
    return MessengerSender(account)


def chat_name(chat) -> str:
    return str((getattr(chat, "row", None) or {}).get("name") or "")


def recipient(chat) -> str:
    """The customer's id on the channel (Messenger's page-scoped id, Instagram's scoped id)."""
    row = getattr(chat, "row", None) or {}
    to = str(row.get("channel_customer_id") or "").strip()
    if not to:
        raise NotSent(_("The chat has no customer id to write to."))
    return to


def clean_mime(mime: str | None, name: str) -> str:
    mime = (mime or "").split(";", 1)[0].strip().lower()
    return mime or mimetypes.guess_type(name or "")[0] or "application/octet-stream"


# --- our files, for Instagram to fetch --------------------------------------------------------------


def file_link(account: str, name: str, content: bytes) -> str:
    """A private copy of a file we send on Instagram (attached to the account, removed a day
    later by `clean_up`) and a link to it that works for 15 minutes."""
    from helpdesk.integrations.meta import signing

    saved = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": name,
            "content": content,
            "is_private": 1,
            "attached_to_doctype": ACCOUNT,
            "attached_to_name": account,
        }
    ).insert(ignore_permissions=True)
    token = signing.sign("meta-file", {"n": saved.name}, FILE_LINK_SECONDS)
    return get_url(f"/api/method/{FILE_METHOD}?t={token}")


def file_for(token: str):
    """The File a signed link names, while the link works; raises ValidationError when it doesn't."""
    from helpdesk.integrations.meta import signing

    name = str(as_dict(signing.verify("meta-file", token)).get("n") or "")
    found = frappe.db.get_value("File", name, ["attached_to_doctype", "is_private"])
    if not found or found[0] != ACCOUNT or not found[1]:
        frappe.throw(_("This file isn't there any more."), frappe.DoesNotExistError)
    return frappe.get_doc("File", name)


def clean_up(now=None):
    """Daily: the copies of files we sent on Instagram, a day after (Meta fetched them at once)."""
    now = now or now_datetime()
    for name in frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": ACCOUNT,
            "creation": ["<", add_to_date(now, hours=-FILE_KEEP_HOURS)],
        },
        pluck="name",
    ):
        frappe.delete_doc("File", name, ignore_permissions=True, force=True)
