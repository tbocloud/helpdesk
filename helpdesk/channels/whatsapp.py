# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""WhatsApp straight from Meta's Cloud API (phase 36.3, docs/messages.md, docs/meta-direct-design.md).

In: `WhatsAppAdapter` reads Meta's webhook (`helpdesk.api.meta_messages.whatsapp`):
- a delivery is checked against the app secret of each enabled WhatsApp account (the
  X-Hub-Signature-256 header: HMAC-SHA256 of the raw body) before anything in it is read, and only
  the numbers of the accounts whose secret signed it are read;
- each message and each delivery tick in it becomes one HD Chatwoot Event (`wa:<wamid>`,
  `wa-status:<wamid>:<status>`), logged and queued like every connection's (36.1);
- the event's job turns it into the shape (`to_shape`): a customer's message through
  `direct.customer_message`, a tick through `direct.receipt`.

Out: `WhatsAppSender` sends text, templates and files to the customer's number, retries while Meta
is busy (graph.retrying) and says Meta's refusals in words (`error_words`). A note is never sent
(DirectSender.note).

Files: a customer's file comes as a media id, kept as `whatsapp-media:<id>`. The copy job asks
Meta for its address (good for 5 minutes), checks the address is Meta's (`MEDIA_HOSTS`,
`MEDIA_DOMAINS`) and downloads it with the token, within the size limit (`fetch_media`).
"""

import hashlib
import hmac
import mimetypes
import re

import frappe
import requests
from frappe import _
from frappe.utils import cint, get_url
from frappe.utils.password import get_decrypted_password

from helpdesk import channels
from helpdesk.channels import ChatRef, direct
from helpdesk.channels.direct import DirectSender
from helpdesk.integrations.meta.graph import GraphClient, MetaError, retrying

ACCOUNT = "HD Messaging Account"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
SOURCE = "whatsapp"
WEBHOOK_METHOD = "helpdesk.api.meta_messages.whatsapp"
SIGNATURE_HEADER = "X-Hub-Signature-256"
# Meta's deliveries are small (a few messages and ticks); nothing it sends comes near this
MAX_BODY_BYTES = 3 * 1024 * 1024
# Meta's challenge is a number; nothing else is echoed
CHALLENGE = re.compile(r"[0-9A-Za-z._-]{1,200}")
# Meta's id for a customer: their country, a dot (ENT. for a group of companies), up to 128 more
USER_ID = re.compile(r"[A-Z]{2}\.(?:ENT\.)?[0-9A-Za-z]{1,128}")
MEDIA_PREFIX = "whatsapp-media:"
# a customer's file is fetched, with the token, only from Meta's own media servers, over https
MEDIA_HOSTS = ("lookaside.fbsbx.com", "lookaside.facebook.com")
MEDIA_DOMAINS = (".fbcdn.net",)
RECEIPTS = ("sent", "delivered", "read", "failed")
# Meta's message types and the attachment each is kept as (chat_messages.FILE_TYPES)
MEDIA_TYPES = {
    "image": "image",
    "sticker": "image",
    "audio": "audio",
    "video": "video",
    "document": "file",
}
# what WhatsApp sends as a picture, a voice note or a video, and its largest size; any other file
# goes as a document
MB = 1024 * 1024
SEND_KINDS = {
    "image/jpeg": ("image", 5 * MB),
    "image/png": ("image", 5 * MB),
    "audio/aac": ("audio", 16 * MB),
    "audio/amr": ("audio", 16 * MB),
    "audio/mpeg": ("audio", 16 * MB),
    "audio/mp4": ("audio", 16 * MB),
    "audio/ogg": ("audio", 16 * MB),
    "video/mp4": ("video", 16 * MB),
    "video/3gpp": ("video", 16 * MB),
}
DOCUMENT_LIMIT = 100 * MB
CAPTION_KINDS = ("image", "video", "document")
MAX_TEXT_CHARS = 4096
MAX_CAPTION_CHARS = 1024
EXTENSIONS = {
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/3gpp": ".3gp",
    "application/pdf": ".pdf",
}
TEMPLATE_FIELDS = "name,language,status,category,components"
TEMPLATE_PAGE = 100
MAX_TEMPLATE_PAGES = 20
APPROVED = "APPROVED"
MAX_AD_CHARS = 500


def send_failed_title() -> str:
    return _("WhatsApp didn't take a message")


def error_words(code, said: str = "") -> str:
    """Meta's error code in words staff understand; what Meta said when the code is not one of
    these. Codes: Meta's "WhatsApp Cloud API error codes"."""
    words = {
        131047: _(
            "More than 24 hours have passed since the customer last wrote: WhatsApp takes only an approved template now."
        ),
        131026: _(
            "This number can't receive WhatsApp messages (it isn't on WhatsApp, or its app is too old)."
        ),
        130429: _(
            "Too many messages at once (WhatsApp's limit for this number): it was tried again and still refused. Try again in a minute."
        ),
        131056: _(
            "Too many messages to this customer in a short time: it was tried again and still refused. Try again in a minute."
        ),
        131048: _(
            "WhatsApp is limiting this number because people blocked or reported it. Send less for a while."
        ),
        131049: _(
            "WhatsApp held it back to keep the customer from getting too many business messages."
        ),
        131050: _("The customer stopped marketing messages from us."),
        131051: _("WhatsApp doesn't support this kind of message."),
        131052: _("WhatsApp couldn't download the customer's file."),
        131053: _("WhatsApp couldn't take the file (its kind or size isn't allowed)."),
        131030: _(
            "The test number may only write to the numbers added to it in Meta (API Setup)."
        ),
        131031: _(
            "The WhatsApp Business Account is locked. See Meta's Business Support."
        ),
        131042: _(
            "A payment problem on the WhatsApp Business Account: add a payment method in Meta."
        ),
        131021: _("The customer's number is our own."),
        131000: _("Meta failed on its side: it was tried again. Try again later."),
        131016: _("WhatsApp was unavailable: it was tried again. Try again later."),
        133004: _("WhatsApp was unavailable: it was tried again. Try again later."),
        133010: _("Our number isn't registered with WhatsApp's Cloud API."),
        132000: _("The template needs a different number of values in its blanks."),
        132001: _(
            "This template doesn't exist in that language, or isn't approved yet."
        ),
        132005: _("The template is too long once its blanks are filled in."),
        132007: _("The template breaks WhatsApp's content rules."),
        132012: _("The template's values are in the wrong format."),
        132015: _("The template is paused by Meta for low quality."),
        132016: _("The template is switched off by Meta for low quality."),
        190: _(
            "Meta refused the WhatsApp token (expired or removed): add a new permanent token to the messaging account."
        ),
        10: _(
            "The token may not do this: give the system user whatsapp_business_messaging and whatsapp_business_management."
        ),
        200: _(
            "The token may not do this: give the system user whatsapp_business_messaging and whatsapp_business_management."
        ),
        368: _("Meta has blocked this number for a while for breaking its rules."),
    }
    found = words.get(cint(code))
    if found:
        return found
    said = " ".join(str(said or "").split())[:300]
    return said or _("WhatsApp refused it (error {0}).").format(code or "-")


def words_for(error: Exception) -> str:
    if isinstance(error, MetaError):
        return error_words(error.code, error.user_message)
    return str(error)


class NotSent(Exception):
    """Why nothing went to WhatsApp, in words."""


def refuse():
    # the same answer for every failure, so a caller learns nothing about why
    frappe.throw(_("This webhook isn't accepted."), frappe.AuthenticationError)


def webhook_url() -> str:
    """The address Meta calls (GET to check it, POST with each delivery)."""
    return get_url(f"/api/method/{WEBHOOK_METHOD}")


def enabled_accounts() -> list:
    return frappe.get_all(
        ACCOUNT,
        filters={"connection": channels.WHATSAPP, "enabled": 1},
        fields=["name", "channel_account"],
        order_by="creation asc",
    )


def secret(account: str, field: str) -> str:
    return get_decrypted_password(ACCOUNT, account, field, raise_exception=False) or ""


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


# --- in ------------------------------------------------------------------------------------------


def subscription_answer(query) -> str | None:
    """Meta's check of the webhook (a GET whose `query` has hub.mode, hub.verify_token and
    hub.challenge): the challenge to answer when the token is an enabled account's verify token
    (compared in constant time), else None."""
    mode = str(query.get("hub.mode") or "")
    token = str(query.get("hub.verify_token") or "")
    challenge = str(query.get("hub.challenge") or "")
    if mode != "subscribe" or not token or not CHALLENGE.fullmatch(challenge):
        return None
    tokens = [secret(a.name, "verify_token") for a in enabled_accounts()]
    # every token compared, so the time taken says nothing about which one matched
    matches = [hmac.compare_digest(token.encode(), t.encode()) for t in tokens if t]
    return challenge if any(matches) else None


class WhatsAppAdapter:
    """Meta's WhatsApp webhook: the signature, one event per message and per tick, and the shape."""

    source = SOURCE

    def __init__(self):
        # Phone Number ID → HD Messaging Account, of the accounts whose app secret signed the
        # delivery being read
        self.accounts: dict[str, str] = {}

    def verify(self, raw: bytes, headers, token: str | None = None):
        """Refused unless an enabled account's app secret signed these exact bytes."""
        signature = str(headers.get(SIGNATURE_HEADER) or "").strip().encode()
        signed = {}
        for account in enabled_accounts():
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
        """Each message and tick of the delivery as one event to log, or why it needs no work."""
        from helpdesk.chatwoot_bridge import parse_payload

        payload = parse_payload(raw)
        if payload.get("object") != "whatsapp_business_account":
            return [frappe._dict(ignored=_("Not a WhatsApp delivery."))]
        found = []
        for entry in as_list(payload.get("entry")):
            for change in as_list(as_dict(entry).get("changes")):
                found.extend(self.read_change(as_dict(change)))
        return found or [frappe._dict(ignored=_("Nothing to keep in this delivery."))]

    def read_change(self, change: dict) -> list[dict]:
        if change.get("field") != "messages":
            return [frappe._dict(ignored=_("Only the messages field is used."))]
        value = as_dict(change.get("value"))
        number = str(as_dict(value.get("metadata")).get("phone_number_id") or "")
        account = self.accounts.get(number)
        if not account:
            return [
                frappe._dict(
                    ignored=_(
                        "Number {0} isn't an enabled account of the app that signed it."
                    ).format(number or "-")
                )
            ]
        contacts = [c for c in as_list(value.get("contacts")) if isinstance(c, dict)]
        found = []
        for message in as_list(value.get("messages")):
            message = as_dict(message)
            wamid = str(message.get("id") or "")
            why = not_kept(message)
            if not wamid or why:
                found.append(frappe._dict(ignored=why or _("A message without an id.")))
                continue
            found.append(
                frappe._dict(
                    event="message_created",
                    key=event_key("wa", wamid),
                    payload={
                        "account": account,
                        "contact": contact_of(contacts, message),
                        "message": message,
                    },
                )
            )
        for status in as_list(value.get("statuses")):
            status = as_dict(status)
            wamid = str(status.get("id") or "")
            state = str(status.get("status") or "").lower()
            if not wamid or state not in RECEIPTS:
                found.append(frappe._dict(ignored=_("A tick TBO Support doesn't use.")))
                continue
            found.append(
                frappe._dict(
                    event="message_updated",
                    key=event_key("wa-status", wamid, state),
                    payload={"account": account, "status": status},
                )
            )
        return found

    def to_shape(self, event: str, payload: dict) -> list[tuple[str, dict]]:
        """The logged event as Chatwoot would have sent it."""
        if event == "message_updated":
            status = as_dict(payload.get("status"))
            state = str(status.get("status") or "").lower()
            error = status_error(status) if state == "failed" else None
            return direct.receipt(str(status.get("id") or ""), state, error)
        account = frappe.get_doc(ACCOUNT, payload.get("account"))
        message = as_dict(payload.get("message"))
        contact = as_dict(payload.get("contact"))
        wa_id = re.sub(
            r"\D", "", str(contact.get("wa_id") or message.get("from") or "")
        )
        # a customer with a WhatsApp username may hide their number: then only Meta's id for
        # them comes (docs/messages.md, 36.3)
        user_id = str(contact.get("user_id") or message.get("from_user_id") or "")
        customer = {
            "id": wa_id or user_id.strip(),
            "user_id": user_id.strip(),
            "name": str(as_dict(contact.get("profile")).get("name") or "").strip(),
            "phone": f"+{wa_id}" if wa_id else "",
        }
        return direct.customer_message(account, customer, read_message(message))


def not_kept(message: dict) -> str | None:
    """Why a message needs no work: WhatsApp's notices, and a reaction taken back."""
    kind = message.get("type")
    if kind == "system":
        return _("A WhatsApp notice (the customer changed number), not a message.")
    if kind == "reaction" and not as_dict(message.get("reaction")).get("emoji"):
        return _("A reaction taken back.")
    return None


def event_key(*parts: str) -> str:
    """`wa:<wamid>` or `wa-status:<wamid>:<status>`; within the key's 140 characters."""
    key = ":".join(parts)
    if len(key) <= 140:
        return key
    return f"{parts[0]}:{hashlib.sha256(key.encode()).hexdigest()}"


def contact_of(contacts: list[dict], message: dict) -> dict:
    """The sender's entry in the delivery's contacts (their WhatsApp profile name)."""
    for field, sender in (
        ("wa_id", str(message.get("from") or "")),
        ("user_id", str(message.get("from_user_id") or "")),
    ):
        found = next((c for c in contacts if sender and c.get(field) == sender), None)
        if found:
            return found
    if len(contacts) == 1:
        return contacts[0]
    return {"wa_id": message.get("from"), "user_id": message.get("from_user_id")}


def read_message(message: dict) -> dict:
    """What the shape takes from one of Meta's messages (direct.customer_message adds the rest)."""
    kind = str(message.get("type") or "")
    body = as_dict(message.get(kind))
    attributes, attachments, content = {}, [], ""
    if kind == "text":
        content = body.get("body") or ""
    elif kind in MEDIA_TYPES:
        content = body.get("caption") or ""
        if body.get("id"):
            attachment = {
                "file_type": MEDIA_TYPES[kind],
                "data_url": f"{MEDIA_PREFIX}{body['id']}",
            }
            if body.get("filename"):
                attachment["file_name"] = str(body["filename"])
            attachments.append(attachment)
    elif kind == "location":
        content = ", ".join(
            str(part) for part in (body.get("name"), body.get("address")) if part
        )
        attachments.append(
            {
                "file_type": "location",
                "coordinates_lat": body.get("latitude"),
                "coordinates_long": body.get("longitude"),
            }
        )
    elif kind == "contacts":
        attachments.extend(
            {"file_type": "contact", "fallback_title": contact_card(card)}
            for card in as_list(message.get("contacts"))
            if isinstance(card, dict)
        )
    elif kind == "reaction":
        content = str(body.get("emoji") or "")
        attributes["is_reaction"] = True
        reacted = our_number(body.get("message_id"))
        if reacted:
            attributes["in_reply_to"] = reacted
    elif kind == "button":
        # a tap on a template's quick-reply button
        content = str(body.get("text") or "")
        attributes["button_payload"] = str(body.get("payload") or "")[:500]
    elif kind == "interactive":
        reply = as_dict(body.get("button_reply") or body.get("list_reply"))
        content = str(reply.get("title") or "")
        attributes["button_payload"] = str(reply.get("id") or "")[:500]
    elif kind == "unsupported":
        content = _("[A message WhatsApp doesn't pass on to TBO Support]")
    else:
        content = _(
            "[A WhatsApp message of a kind TBO Support doesn't show: {0}]"
        ).format(kind or "-")
    replied = our_number(as_dict(message.get("context")).get("id"))
    if replied and "in_reply_to" not in attributes:
        attributes["in_reply_to"] = replied
    referral = ad_details(message.get("referral"))
    if referral:
        attributes["referral"] = referral
    stamp = str(message.get("timestamp") or "")
    return {
        "channel_message_id": str(message.get("id") or ""),
        "content": content,
        # Meta's time (epoch seconds): a retried older message keeps its place (decision 2)
        "created_at": int(stamp) if stamp.isdigit() else None,
        "attachments": attachments,
        "content_attributes": attributes,
    }


def our_number(wamid) -> int | None:
    """Our number for a message Meta names by its id, when we kept it."""
    if not wamid:
        return None
    return frappe.db.get_value(
        MESSAGE, {"channel_message_id": str(wamid)}, "chatwoot_message_id"
    )


def contact_card(card: dict) -> str:
    name = str(as_dict(card.get("name")).get("formatted_name") or "")
    phones = [
        str(p.get("phone"))
        for p in as_list(card.get("phones"))
        if as_dict(p).get("phone")
    ]
    emails = [
        str(e.get("email"))
        for e in as_list(card.get("emails"))
        if as_dict(e).get("email")
    ]
    return ", ".join(part for part in (name, *phones, *emails) if part)[:500]


def ad_details(referral) -> dict | None:
    """An ad's (or a post's) details a message came with: Meta's click-to-WhatsApp referral."""
    if not isinstance(referral, dict):
        return None
    details = {
        field: " ".join(str(referral.get(field) or "").split())[:MAX_AD_CHARS]
        for field in ("source_type", "source_id", "source_url", "headline", "body")
    }
    return details if any(details.values()) else None


def status_error(status: dict) -> str:
    """Why a message failed, in words: Meta's first error."""
    errors = [e for e in as_list(status.get("errors")) if isinstance(e, dict)]
    if not errors:
        return _("WhatsApp didn't deliver it.")
    error = errors[0]
    said = (
        as_dict(error.get("error_data")).get("details")
        or error.get("message")
        or error.get("title")
    )
    return error_words(error.get("code"), said)


# --- out -----------------------------------------------------------------------------------------


class WhatsAppSender(DirectSender):
    """Sends on the chat's WhatsApp account (`account`: its HD Messaging Account) to the
    customer's number (the chat's `channel_customer_id`). Never raises: a failure answers None,
    with `last_error` in words and an Error Log."""

    connection = channels.WHATSAPP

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
        """The AI answers while the account is on with its token."""
        return bool(self.doc and self.doc.enabled and self.token())

    def token(self) -> str:
        return self.doc.get_password("access_token", raise_exception=False) or ""

    def ready(self):
        """The account, switched on and with its token; else NotSent in words."""
        doc = self.doc
        if not doc or doc.connection != channels.WHATSAPP:
            raise NotSent(_("The chat's WhatsApp account isn't there any more."))
        if not doc.enabled:
            raise NotSent(_("WhatsApp account {0} is switched off.").format(doc.name))
        if not self.token():
            raise NotSent(_("WhatsApp account {0} has no token.").format(doc.name))
        return doc

    def client(self) -> GraphClient:
        doc = self.ready()
        return GraphClient(
            self.token(), doc.get_password("app_secret", raise_exception=False)
        )

    def failed(self, error: Exception, about: str) -> None:
        self.last_error = words_for(error)
        frappe.log_error(
            title=send_failed_title(), message=f"{about}: {self.last_error}"
        )

    def deliver(self, chat, text, files=None, template=None):
        try:
            to = recipient(chat)
            client = self.client()
            if template:
                ids = [self.post(client, to, template_message(template))]
            elif files:
                ids = self.send_media(client, to, text, files)
            else:
                ids = self.send_text_parts(client, to, text)
        except (MetaError, NotSent) as error:
            self.failed(error, f"{CONVERSATION} {chat_name(chat)}")
            return None
        return {"channel_message_id": ids[0]}

    def post(self, client: GraphClient, to: str, message: dict) -> str:
        """One message to the customer; Meta's id for it (its wamid)."""
        answer = retrying(
            lambda: client.call(
                "POST",
                f"{self.doc.channel_account}/messages",
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    # Meta's id for a customer who hides their number has its own field
                    ("recipient" if is_user_id(to) else "to"): to,
                    **message,
                },
                # if Meta doesn't answer, it may have sent it: never twice
                safe_to_retry=False,
            )
        )
        sent = as_dict((as_list(answer.get("messages")) or [{}])[0])
        if not sent.get("id"):
            raise NotSent(_("WhatsApp didn't say it took the message."))
        return str(sent["id"])

    def send_text_parts(self, client, to: str, text: str) -> list[str]:
        """A text over WhatsApp's 4,096 characters goes in parts; the first part's id is the
        message's. A part that fails after the first went out is logged, the message stays sent."""
        ids = []
        for part in pieces(text, MAX_TEXT_CHARS):
            try:
                ids.append(
                    self.post(
                        client,
                        to,
                        {"type": "text", "text": {"body": part, "preview_url": False}},
                    )
                )
            except (MetaError, NotSent) as error:
                if not ids:
                    raise
                self.failed(error, _("A later part of a long message"))
                break
        return ids

    def send_media(self, client, to: str, text: str, files: list) -> list[str]:
        """Each file uploaded to Meta, then sent by its media id: pictures, voice notes and videos
        as such, anything else as a document. The text goes as the caption of the first file that
        takes one, else first, on its own. Every file is checked before anything is sent."""
        kinds = [media_kind(name, content, mime) for name, content, mime in files]
        carrier = None
        if text and len(text) <= MAX_CAPTION_CHARS:
            carrier = next(
                (i for i, kind in enumerate(kinds) if kind in CAPTION_KINDS), None
            )
        ids = []
        if text and carrier is None:
            ids.extend(self.send_text_parts(client, to, text))
        for index, (name, content, mime) in enumerate(files):
            kind = kinds[index]
            body = {"id": self.upload(client, name, content, mime)}
            if kind == "document":
                body["filename"] = name
            if index == carrier:
                body["caption"] = text
            ids.append(self.post(client, to, {"type": kind, kind: body}))
        return ids

    def upload(self, client, name: str, content: bytes, mime: str) -> str:
        answer = retrying(
            lambda: client.call(
                "POST",
                f"{self.doc.channel_account}/media",
                data={"messaging_product": "whatsapp", "type": mime},
                files={"file": (name, content, mime)},
            )
        )
        if not answer.get("id"):
            raise NotSent(_("WhatsApp didn't take the file {0}.").format(name))
        return str(answer["id"])

    def templates(self, settings=None) -> list[dict] | None:
        """The account's approved templates, every page of Meta's list (in its shape: name,
        language, status, category, components); None when Meta can't be asked."""
        try:
            client = self.client()
            waba = (self.doc.waba_id or "").strip()
            if not waba:
                raise NotSent(
                    _("Add the WhatsApp Business Account ID to account {0}.").format(
                        self.doc.name
                    )
                )
            found = []
            after = None
            for _page in range(MAX_TEMPLATE_PAGES):
                page = retrying(
                    lambda after=after: client.call(
                        "GET",
                        f"{waba}/message_templates",
                        params={
                            "fields": TEMPLATE_FIELDS,
                            "limit": TEMPLATE_PAGE,
                            "after": after,
                        },
                    )
                )
                found.extend(
                    t for t in as_list(page.get("data")) if isinstance(t, dict)
                )
                paging = as_dict(page.get("paging"))
                after = as_dict(paging.get("cursors")).get("after")
                if not paging.get("next") or not after:
                    break
        except (MetaError, NotSent) as error:
            self.failed(error, _("The WhatsApp templates of {0}").format(self.account))
            return None
        return [t for t in found if str(t.get("status") or "").upper() == APPROVED]

    def start_chat(
        self, settings, to: str, name: str, contact_id=None, conversation_id=None
    ) -> ChatRef:
        """Outreach: the lead's chat on this account, found or made here (one per customer and
        account, an old Chatwoot chat taken over): nothing is asked of Meta. The ids the ERP
        remembers are Chatwoot's; the number finds the chat. Raises SendFailure in words."""
        from helpdesk.whatsapp_outreach import SendFailure

        digits = re.sub(r"\D", "", to or "")
        if not digits:
            raise SendFailure(_("{0} isn't a phone number.").format(to or "-"))
        try:
            account = self.ready()
        except NotSent as error:
            raise SendFailure(str(error)) from None
        phone = f"+{digits}"
        found = direct.open_conversation(
            account, {"id": digits, "name": name, "phone": phone}
        )
        row = frappe.db.get_value(CONVERSATION, found, CHAT_FIELDS, as_dict=True)
        missing = {
            field: value
            for field, value in (("contact_name", name), ("contact_phone", phone))
            if value and not row.get(field)
        }
        if missing:
            frappe.db.set_value(CONVERSATION, row.name, missing)
            row.update(missing)
        chat = ChatRef(row.conversation_id)
        chat.row = row
        return chat


CHAT_FIELDS = [
    "name",
    "conversation_id",
    "connection",
    "messaging_account",
    "channel_customer_id",
    "contact_name",
    "contact_phone",
    "status",
    "inbox_id",
    "channel",
]


def chat_name(chat) -> str:
    return str((getattr(chat, "row", None) or {}).get("name") or "")


def recipient(chat) -> str:
    """Who the chat is with: their WhatsApp number (wa_id, digits), or Meta's id for them when
    they hide it. Both are the chat's id on the channel."""
    row = getattr(chat, "row", None) or {}
    to = str(row.get("channel_customer_id") or "").strip()
    if is_user_id(to):
        return to
    to = re.sub(r"\D", "", to)
    if not to:
        raise NotSent(_("The chat has no WhatsApp number to write to."))
    return to


def is_user_id(value: str) -> bool:
    """Meta's id for a customer (`IN.1349…`: a country, a dot, letters and digits), not a number."""
    return bool(USER_ID.fullmatch(value or ""))


def pieces(text: str, size: int) -> list[str]:
    """`text` in parts of at most `size` characters, cut at a line break where one is near."""
    text = text or ""
    parts = []
    while len(text) > size:
        cut = text.rfind("\n", size // 2, size)
        cut = cut if cut > 0 else size
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    parts.append(text)
    return [part for part in parts if part] or [""]


def media_kind(name: str, content: bytes, mime: str) -> str:
    """How WhatsApp sends this file; NotSent when it is too big for it."""
    mime = (mime or "").split(";", 1)[0].strip().lower()
    kind, limit = SEND_KINDS.get(mime, ("document", DOCUMENT_LIMIT))
    if len(content or b"") > limit:
        raise NotSent(
            _(
                "{0} is bigger than WhatsApp takes for this kind of file ({1} MB)."
            ).format(name, limit // MB)
        )
    return kind


def template_message(template: dict) -> dict:
    """A template message: its name, language and the values of its blanks ({{1}}, {{2}}… in
    order; a named blank by its name)."""
    values = template.get("processed_params") or {}

    def order(key):
        key = str(key)
        return (0, cint(key), "") if key.isdigit() else (1, 0, key)

    parameters = []
    for key in sorted(values, key=order):
        parameter = {"type": "text", "text": str(values[key])}
        if not str(key).isdigit():
            parameter["parameter_name"] = str(key)
        parameters.append(parameter)
    body = {
        "name": template.get("name"),
        "language": {"code": template.get("language") or "en"},
    }
    if parameters:
        body["components"] = [{"type": "body", "parameters": parameters}]
    return {"type": "template", "template": body}


# --- files ---------------------------------------------------------------------------------------


def is_media_url(url: str) -> bool:
    """Meta's own media server, over https: the only place the token is sent."""
    from urllib.parse import urlparse

    parsed = urlparse(url or "")
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host in MEDIA_HOSTS or host.endswith(MEDIA_DOMAINS)
    )


def extension(mime: str | None) -> str:
    mime = (mime or "").split(";", 1)[0].strip().lower()
    return EXTENSIONS.get(mime) or mimetypes.guess_extension(mime) or ""


def fetch_media(doc, row, limit: int) -> tuple[bytes, str]:
    """A customer's file (`row.source_url` is `whatsapp-media:<id>`): its address asked of Meta,
    checked to be Meta's, then downloaded with the token within `limit` bytes. (content, name), or
    chat_messages.FileTooBig / MediaNotFetched in words."""
    from helpdesk import chat_messages

    media_id = str(row.source_url or "")[len(MEDIA_PREFIX) :].strip()
    account = frappe.db.get_value(CONVERSATION, doc.conversation, "messaging_account")
    sender = WhatsAppSender(account)
    try:
        client = sender.client()
        found = retrying(
            lambda: client.call(
                "GET", media_id, params={"phone_number_id": sender.doc.channel_account}
            )
        )
    except (MetaError, NotSent) as error:
        raise chat_messages.MediaNotFetched(words_for(error)) from None
    if cint(found.get("file_size")) > limit:
        raise chat_messages.FileTooBig
    url = str(found.get("url") or "")
    if not is_media_url(url):
        raise chat_messages.MediaNotFetched(_("its address isn't Meta's"))
    try:
        data = chat_messages.download(
            url,
            limit,
            headers={"Authorization": f"Bearer {sender.token()}"},
            allowed=is_media_url,
        )
    except chat_messages.RedirectRefused:
        raise chat_messages.MediaNotFetched(
            _("it was sent on to an address that isn't Meta's")
        ) from None
    except requests.RequestException as error:
        raise chat_messages.MediaNotFetched(type(error).__name__) from None
    name = row.file_name or "{}-{}{}".format(
        (row.file_type or "file").lower(),
        doc.chatwoot_message_id,
        extension(found.get("mime_type")),
    )
    return data, name
