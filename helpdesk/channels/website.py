# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The website chat, straight to TBO Support (phase 36.5, docs/messages.md; the design is the
design repo's phases/phase-36.md, approved 4 Dec 2026).

The bubble (`LOADER_PATH`, one script line on the website) calls `helpdesk.api.website_chat`: it
asks name and email once (`start`), sends text and files (`send`, `upload`) and fetches new
messages every few seconds (`messages_for`). Nothing else carries the chat.

In: a visitor's message is one HD Chatwoot Event (`web:<id>`, source website), logged and queued
like every connection's (36.1). Its job turns it into the shape through `direct.customer_message`
(`WebsiteAdapter.to_shape`), so Messages, tickets, purposes and the AI receptionist read it as any
chat.

Out: `WebsiteSender` sends nothing anywhere. The caller keeps a reply, as for every connection,
and the bubble fetches it. A note is never shown to the visitor (`VISIBLE_KINDS`). Our files reach
the visitor as links that expire (`file_link`).

Only the visitor reads their chat: their browser keeps a random visitor id and a secret token
(only its hash is kept, on HD Website Visitor), forgotten 30 days after they were last seen. A staff
reply the visitor hasn't seen within 2 minutes is emailed to them, with a link that reopens the
chat (`email_missed_replies`). The owner's decisions, 4 Dec 2026.

Abuse: the bubble works only on the account's listed addresses (the browser's Origin), with
limits per visitor and per IP address (`LIMITS`), a hidden spam trap, a length cap, and pictures
and PDFs only, 10 MB at most.
"""

import hashlib
import hmac
import re
import secrets
import time
from urllib.parse import urlencode, urlparse

import frappe
from frappe import _
from frappe.utils import (
    add_to_date,
    cint,
    escape_html,
    get_datetime,
    get_url,
    now_datetime,
    validate_email_address,
)

from helpdesk import channels
from helpdesk.channels import direct
from helpdesk.channels.direct import DirectSender

ACCOUNT = "HD Messaging Account"
VISITOR = "HD Website Visitor"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
MESSAGE_FILE = "HD Chat Message File"
SOURCE = "website"
LOADER_PATH = "/assets/helpdesk/js/tbo-chat.js"
API = "/api/method/helpdesk.api.website_chat"
REMEMBER_DAYS = 30  # the owner, 4 Dec 2026
MISSED_REPLY_MINUTES = 2  # the owner, 4 Dec 2026
EMAIL_WITHIN_HOURS = 24  # an older unseen reply is not emailed any more
RESUME_DAYS = 7
FILE_LINK_SECONDS = 60 * 60
UPLOAD_KEEP_HOURS = 24  # a visitor's upload, once copied onto its message
MAX_TEXT = 4000
MAX_NAME = 140
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_SHOWN = 200  # the most messages of one chat the bubble gets at once
SINCE_OVERLAP_SECONDS = (
    120  # the bubble asks again for what was kept just before its last one
)
VISIBLE_KINDS = ("Text", "Template")
UPLOAD_PREFIX = "website-file:"
DEFAULT_GREETING = "Hi! Ask us anything. We usually answer within a few minutes."
# what a visitor may send: pictures and PDFs, known by their first bytes (never by their name)
SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image", ".png"),
    (b"\xff\xd8\xff", "image", ".jpg"),
    (b"GIF87a", "image", ".gif"),
    (b"GIF89a", "image", ".gif"),
    (b"%PDF-", "file", ".pdf"),
)
# (calls, seconds) per IP address or per visitor
LIMITS = {
    "start-ip": (10, 3600),
    "send-ip": (60, 60),
    "send-visitor": (15, 60),
    "send-visitor-day": (300, 86400),
    "upload-ip": (20, 3600),
    "upload-visitor": (20, 86400),
    "fetch-visitor": (60, 60),
    "resume-ip": (20, 3600),
}
FORGOTTEN = "This chat isn't open in this browser any more. Start a new one."


class TooMany(frappe.ValidationError):
    """A limit was reached: the bubble waits and tries again."""


class Forgotten(frappe.PermissionError):
    """The visitor's id and token don't open a chat (wrong, or forgotten after 30 days): the
    bubble starts a new one."""


# --- the account ---------------------------------------------------------------------------------


def origin_of(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if not parsed.scheme or not parsed.hostname:
        return ""
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme.lower()}://{parsed.hostname.lower()}{port}"


def normalized_addresses(value) -> list[str]:
    """The website addresses an account lists, one per line, as origins (https, no path); a local
    address may be http, for testing."""
    found = []
    for line in str(value or "").splitlines():
        line = line.strip()
        if not line:
            continue
        origin = origin_of(line)
        local = urlparse(origin).hostname in ("localhost", "127.0.0.1")
        if not origin or not (origin.startswith("https://") or local):
            frappe.throw(
                _(
                    "{0} isn't a website address, like https://teambackoffice.com."
                ).format(line)
            )
        if origin not in found:
            found.append(origin)
    return found


def script_line(key: str) -> str:
    """The line the website pastes before </body>."""
    return f'<script src="{get_url(LOADER_PATH)}" data-key="{escape_html(key)}" async></script>'


def account_for(key: str):
    """The enabled website account whose public key this is."""
    name = (
        frappe.db.get_value(
            ACCOUNT,
            {
                "connection": channels.WEBSITE,
                "channel_account": str(key or "").strip(),
                "enabled": 1,
            },
        )
        if key
        else None
    )
    if not name:
        frappe.throw(_("This website chat isn't switched on."), frappe.PermissionError)
    return frappe.get_doc(ACCOUNT, name)


def allowed_origin(account, origin: str) -> bool:
    """Whether the bubble runs on one of the account's addresses (or on TBO Support itself, for
    the test page)."""
    origin = origin_of(origin)
    if not origin:
        return False
    return origin in normalized_addresses(
        account.website_addresses
    ) or origin == origin_of(get_url())


def greeting(account) -> str:
    return (account.website_greeting or "").strip() or _(DEFAULT_GREETING)


# --- limits ----------------------------------------------------------------------------------------


def count(limit: str, who: str):
    """One more call of this kind by this IP address or visitor; TooMany past its limit."""
    calls, seconds = LIMITS[limit]
    cache = frappe.cache()
    key = cache.make_key(f"website-chat:{limit}:{who}")
    done = cache.incr(key)  # the site's own key (make_key) - nosemgrep
    if done == 1:
        cache.expire(key, seconds)  # the site's own key (make_key) - nosemgrep
    if done > calls:
        frappe.throw(_("Too many messages at once. Wait a moment."), TooMany)


# --- the visitor -----------------------------------------------------------------------------------


def token_hash(token: str) -> str:
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def start(account, name: str, email: str, page: str, ip: str) -> dict:
    """A new visitor: their id and secret token, kept only in their browser (only its hash here)."""
    count("start-ip", ip)
    name = " ".join(str(name or "").split())[:MAX_NAME]
    if not name:
        frappe.throw(_("Write your name."))
    email = str(email or "").strip()
    if not validate_email_address(email):
        frappe.throw(_("Write a valid email address."))
    page = str(page or "").strip()[:1000]
    if not allowed_origin(account, page):
        page = ""
    visitor_id, token, now = (
        secrets.token_urlsafe(16),
        secrets.token_urlsafe(32),
        now_datetime(),
    )
    frappe.get_doc(
        {
            "doctype": VISITOR,
            "visitor_id": visitor_id,
            "token_hash": token_hash(token),
            "messaging_account": account.name,
            "visitor_name": name,
            "email": email.lower(),
            "page_url": page,
            "ip_address": str(ip or "")[:140],
            "last_seen": now,
            "expires_at": add_to_date(now, days=REMEMBER_DAYS),
        }
    ).insert(ignore_permissions=True)
    return {
        "visitor": visitor_id,
        "token": token,
        "greeting": greeting(account),
        "remember_days": REMEMBER_DAYS,
    }


def visitor_for(account, visitor_id: str, token: str):
    """The visitor whose browser holds this id and token; Forgotten otherwise (one answer for a
    wrong id, a wrong token and a forgotten chat)."""
    row = (
        frappe.db.get_value(
            VISITOR,
            {"visitor_id": str(visitor_id), "messaging_account": account.name},
            ["name", "token_hash", "expires_at"],
            as_dict=True,
        )
        if visitor_id and token
        else None
    )
    if (
        not row
        or not hmac.compare_digest(row.token_hash or "", token_hash(token))
        or get_datetime(row.expires_at) < now_datetime()
    ):
        frappe.throw(_(FORGOTTEN), Forgotten)
    return frappe.get_doc(VISITOR, row.name)


def seen(visitor):
    """The visitor is here: kept for another 30 days from now."""
    now = now_datetime()
    visitor.db_set(
        {"last_seen": now, "expires_at": add_to_date(now, days=REMEMBER_DAYS)},
        update_modified=False,
    )


def conversation_of(account, visitor) -> str | None:
    return frappe.db.get_value(
        CONVERSATION, {"channel_key": direct.channel_key(account, visitor.visitor_id)}
    )


# --- in --------------------------------------------------------------------------------------------


def send(account, visitor, text: str, ip: str) -> dict:
    """A visitor's message, logged and queued like every connection's (36.1)."""
    text = str(text or "").strip()
    if not text:
        frappe.throw(_("Write a message first."))
    if len(text) > MAX_TEXT:
        frappe.throw(_("A message is at most {0} characters.").format(MAX_TEXT))
    count("send-ip", ip)
    count("send-visitor", visitor.visitor_id)
    count("send-visitor-day", visitor.visitor_id)
    seen(visitor)
    return log(account, visitor, {"content": text, "attachments": []})


def upload(
    account, visitor, file_name: str, content: bytes, text: str, ip: str
) -> dict:
    """A visitor's picture or PDF (with an optional caption): kept privately on the visitor until
    its message's copy job takes it (`fetch_upload`), then logged like a message."""
    count("upload-ip", ip)
    count("upload-visitor", visitor.visitor_id)
    if not content:
        frappe.throw(_("The file is empty."))
    if len(content) > MAX_FILE_BYTES:
        frappe.throw(
            _("A file is at most {0} MB.").format(MAX_FILE_BYTES // (1024 * 1024))
        )
    kind, extension = file_kind(content)
    if not kind:
        frappe.throw(_("Only pictures (PNG, JPEG, GIF, WebP) and PDFs can be sent."))
    text = str(text or "").strip()[:MAX_TEXT]
    name = safe_file_name(file_name, extension)
    saved = frappe.get_doc(
        {
            "doctype": "File",
            "file_name": name,
            "is_private": 1,
            "content": content,
            "attached_to_doctype": VISITOR,
            "attached_to_name": visitor.name,
        }
    ).insert(ignore_permissions=True)
    seen(visitor)
    return log(
        account,
        visitor,
        {
            "content": text,
            "attachments": [
                {
                    "file_type": kind,
                    "data_url": f"{UPLOAD_PREFIX}{saved.name}",
                    "file_name": name,
                }
            ],
        },
    )


def file_kind(content: bytes) -> tuple[str | None, str]:
    head = content[:16]
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", ".webp"
    for start_bytes, kind, extension in SIGNATURES:
        if head.startswith(start_bytes):
            return kind, extension
    return None, ""


def safe_file_name(name: str, extension: str) -> str:
    stem = re.sub(r"[^\w.-]+", "_", str(name or "").rsplit("/", 1)[-1])[:80].strip("._")
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem) or "file"
    return f"{stem}{extension}"


def log(account, visitor, message: dict) -> dict:
    from helpdesk.chatwoot_bridge import store_delivery

    key = f"web:{secrets.token_hex(12)}"
    return store_delivery(
        SOURCE,
        frappe._dict(
            event="message_created",
            key=key,
            conversation_id=None,
            payload={
                "account": account.name,
                "visitor": visitor.visitor_id,
                "message": {
                    **message,
                    # the real clock: now_datetime() is the site's local time, which
                    # .timestamp() would read in the server's own zone
                    "created_at": time.time(),
                    "channel_message_id": key,
                },
            },
        ),
    )


class WebsiteAdapter:
    """A visitor's logged message, as Chatwoot would have sent it."""

    source = SOURCE

    def to_shape(self, event: str, payload: dict) -> list[tuple[str, dict]]:
        account = frappe.get_doc(ACCOUNT, payload.get("account"))
        visitor = frappe.db.get_value(
            VISITOR,
            {"visitor_id": payload.get("visitor")},
            ["visitor_id", "visitor_name", "email"],
            as_dict=True,
        )
        if not visitor:
            return []
        customer = {
            "id": visitor.visitor_id,
            "name": visitor.visitor_name,
            "email": visitor.email,
        }
        return direct.customer_message(account, customer, payload.get("message") or {})


def fetch_upload(doc, row, limit: int) -> tuple[bytes, str]:
    """The copy job's fetcher for a visitor's upload (`website-file:<File>`): its content, only
    for a file that visitor sent in this very chat."""
    from helpdesk.chat_messages import FileTooBig, MediaNotFetched

    name = str(row.source_url or "")[len(UPLOAD_PREFIX) :]
    file = frappe.db.get_value(
        "File",
        name,
        ["name", "attached_to_doctype", "attached_to_name", "file_name", "file_size"],
        as_dict=True,
    )
    visitor = (
        frappe.db.get_value(
            VISITOR,
            file.attached_to_name,
            ["visitor_id", "messaging_account"],
            as_dict=True,
        )
        if file and file.attached_to_doctype == VISITOR
        else None
    )
    chat = frappe.db.get_value(
        CONVERSATION,
        doc.conversation,
        ["messaging_account", "channel_customer_id"],
        as_dict=True,
    )
    if (
        not visitor
        or not chat
        or (visitor.messaging_account, visitor.visitor_id)
        != (chat.messaging_account, chat.channel_customer_id)
    ):
        raise MediaNotFetched(_("the file isn't this chat's"))
    if cint(file.file_size) > limit:
        raise FileTooBig
    return frappe.get_doc("File", file.name).get_content(), file.file_name


# --- out -------------------------------------------------------------------------------------------


class WebsiteSender(DirectSender):
    """Nothing is sent anywhere: the caller keeps the message and the bubble fetches it."""

    connection = channels.WEBSITE

    def deliver(self, chat, text, files=None, template=None):
        if template:
            self.last_error = _("A website chat takes no templates.")
            return None
        return {"channel_message_id": f"web-out:{secrets.token_hex(12)}"}


def messages_for(account, visitor, after: int = 0) -> dict:
    """What the bubble shows: the chat's messages the visitor may see (never a note), from the
    one after `after` (a little before it, in case one was kept late: the bubble drops what it
    has), each file as a link that expires."""
    count("fetch-visitor", visitor.visitor_id)
    seen(visitor)
    conversation = conversation_of(account, visitor)
    if not conversation:
        return {"messages": [], "greeting": greeting(account)}
    filters = {"conversation": conversation, "kind": ["in", VISIBLE_KINDS]}
    after = cint(after)
    if after:
        since = frappe.db.get_value(
            MESSAGE,
            {"conversation": conversation, "chatwoot_message_id": after},
            "creation",
        )
        if since:
            filters["creation"] = [
                ">=",
                add_to_date(since, seconds=-SINCE_OVERLAP_SECONDS),
            ]
    rows = frappe.get_all(
        MESSAGE,
        filters=filters,
        fields=[
            "name",
            "chatwoot_message_id",
            "direction",
            "sender_type",
            "author",
            "content",
            "sent_at",
        ],
        order_by="sent_at desc, chatwoot_message_id desc",
        limit=MAX_SHOWN,
    )
    rows.reverse()
    files = files_of([r.name for r in rows])
    return {
        "messages": [shown(conversation, row, files.get(row.name, [])) for row in rows],
        "greeting": greeting(account),
    }


def files_of(messages: list[str]) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {}
    if not messages:
        return found
    for row in frappe.get_all(
        MESSAGE_FILE,
        filters={
            "parent": ["in", messages],
            "parenttype": MESSAGE,
            "file": ["is", "set"],
        },
        fields=["parent", "file", "file_name", "file_type"],
        order_by="idx asc",
    ):
        found.setdefault(row.parent, []).append(row)
    return found


def shown(conversation: str, row, files: list[dict]) -> dict:
    if row.direction == "In":
        who, name = "you", ""
    elif row.sender_type == "AI":
        who, name = "ai", _("TBO AI")
    else:
        who = "us"
        name = (
            (frappe.db.get_value("User", row.author, "first_name") or "")
            if row.author
            else ""
        )
    return {
        "id": row.chatwoot_message_id,
        "from": who,
        "name": name,
        "text": row.content or "",
        "at": str(row.sent_at or ""),
        "files": [
            {
                "name": f.file_name or _("file"),
                "picture": f.file_type == "Image",
                "url": file_link(conversation, f.file),
            }
            for f in files
        ],
    }


def file_link(conversation: str, file_url: str) -> str:
    """A link to one of the chat's files that works for an hour, for the bubble only."""
    from helpdesk.integrations.meta import signing

    token = signing.sign(
        "website-file", {"f": file_url, "c": conversation}, FILE_LINK_SECONDS
    )
    return get_url(f"{API}.file?" + urlencode({"t": token}))


def file_for(token: str):
    """The File a link from `file_link` names, only while the link holds and only a file of a
    message the visitor may see in that chat."""
    from helpdesk.integrations.meta import signing

    values = signing.verify("website-file", token)
    message = frappe.qb.DocType(MESSAGE)
    row = frappe.qb.DocType(MESSAGE_FILE)
    found = (
        frappe.qb.from_(row)
        .join(message)
        .on(row.parent == message.name)
        .select(row.file)
        .where(row.parenttype == MESSAGE)
        .where(row.file == str(values.get("f") or ""))
        .where(message.conversation == str(values.get("c") or ""))
        .where(message.kind.isin(VISIBLE_KINDS))
        .limit(1)
        .run(pluck=True)
    )
    name = frappe.db.get_value("File", {"file_url": found[0]}) if found else None
    if not name:
        frappe.throw(_("This file isn't there any more."), frappe.DoesNotExistError)
    return frappe.get_doc("File", name)


# --- coming back from an email -----------------------------------------------------------------


def resume_link(visitor) -> str:
    """The emailed link: the page the chat started on (else the account's first address), which
    the bubble opens with the chat (a code good for RESUME_DAYS)."""
    code = secrets.token_urlsafe(24)
    visitor.db_set(
        {
            "resume_hash": token_hash(code),
            "resume_expires": add_to_date(now_datetime(), days=RESUME_DAYS),
        },
        update_modified=False,
    )
    page = visitor.page_url or next(
        iter(
            normalized_addresses(
                frappe.db.get_value(
                    ACCOUNT, visitor.messaging_account, "website_addresses"
                )
            )
        ),
        get_url(),
    )
    joiner = "&" if "?" in page else "?"
    return f"{page.split('#', 1)[0]}{joiner}" + urlencode({"tbo_chat": code})


def resume(account, code: str, ip: str) -> dict:
    """The emailed link's code, once: the visitor's chat opens in this browser with a new token."""
    count("resume-ip", ip)
    name = (
        frappe.db.get_value(
            VISITOR,
            {
                "resume_hash": token_hash(code),
                "messaging_account": account.name,
                "resume_expires": [">", now_datetime()],
            },
        )
        if code
        else None
    )
    if not name:
        frappe.throw(_("This link has expired. Start a new chat."), Forgotten)
    visitor = frappe.get_doc(VISITOR, name)
    token = secrets.token_urlsafe(32)
    visitor.db_set(
        {"token_hash": token_hash(token), "resume_hash": "", "resume_expires": None},
        update_modified=False,
    )
    seen(visitor)
    return {
        "visitor": visitor.visitor_id,
        "token": token,
        "greeting": greeting(account),
        "remember_days": REMEMBER_DAYS,
    }


# --- the scheduler -------------------------------------------------------------------------------


def email_missed_replies(now=None):
    """Cron, every minute: a staff reply the visitor hasn't seen for MISSED_REPLY_MINUTES goes to
    their email, once, with a link that reopens the chat (the owner, 4 Dec 2026)."""
    now = now or now_datetime()
    message = frappe.qb.DocType(MESSAGE)
    chat = frappe.qb.DocType(CONVERSATION)
    visitor = frappe.qb.DocType(VISITOR)
    rows = (
        frappe.qb.from_(message)
        .join(chat)
        .on(message.conversation == chat.name)
        .join(visitor)
        .on(
            (visitor.visitor_id == chat.channel_customer_id)
            & (visitor.messaging_account == chat.messaging_account)
        )
        .select(
            visitor.name.as_("visitor"),
            chat.name.as_("conversation"),
            message.chatwoot_message_id,
            message.content,
            message.author,
        )
        .where(chat.connection == channels.WEBSITE)
        .where(message.direction == "Out")
        .where(message.sender_type == "Staff")
        .where(message.kind.isin(VISIBLE_KINDS))
        .where(message.sent_at <= add_to_date(now, minutes=-MISSED_REPLY_MINUTES))
        .where(message.sent_at >= add_to_date(now, hours=-EMAIL_WITHIN_HOURS))
        .where((visitor.last_seen.isnull()) | (message.sent_at > visitor.last_seen))
        .where(message.chatwoot_message_id > visitor.emailed_up_to)
        .where(visitor.email.isnotnull())
        .orderby(message.sent_at)
        .run(as_dict=True)
    )
    by_visitor: dict[str, list] = {}
    for row in rows:
        by_visitor.setdefault(row.visitor, []).append(row)
    for name, replies in by_visitor.items():
        try:
            email_replies(frappe.get_doc(VISITOR, name), replies)
            frappe.db.commit()  # one visitor at a time; a failure on the next must not undo this - nosemgrep
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Website chat: could not email {name} a reply")


def email_replies(visitor, replies: list):
    from frappe.utils import get_fullname

    people = sorted({get_fullname(r.author) for r in replies if r.author})
    link = resume_link(visitor)
    lines = "".join(
        f"<p style='white-space:pre-wrap'>{escape_html(r.content or '')}</p>"
        for r in replies
    )
    company = (
        frappe.db.get_single_value("Website Settings", "app_name") or "Team Back Office"
    )
    frappe.sendmail(
        recipients=[visitor.email],
        subject=_("A reply to your chat with {0}").format(company),
        message=(
            f"<p>{escape_html(_('Hi {0},').format(visitor.visitor_name))}</p>"
            f"<p>{escape_html(_('{0} answered your chat:').format(', '.join(people) or company))}</p>"
            f"{lines}"
            f"<p><a href='{escape_html(link)}'>{escape_html(_('Continue the chat'))}</a></p>"
        ),
        reference_doctype=CONVERSATION,
        reference_name=replies[0].conversation,
    )
    visitor.db_set(
        "emailed_up_to",
        max(cint(r.chatwoot_message_id) for r in replies),
        update_modified=False,
    )


def clean_up(now=None):
    """Daily: visitors' uploads once their message has its own copy, and visitors forgotten for
    another 30 days (their chats and tickets stay)."""
    now = now or now_datetime()
    for name in frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": VISITOR,
            "creation": ["<", add_to_date(now, hours=-UPLOAD_KEEP_HOURS)],
        },
        pluck="name",
    ):
        frappe.delete_doc("File", name, ignore_permissions=True, force=True)
    for name in frappe.get_all(
        VISITOR,
        filters={"expires_at": ["<", add_to_date(now, days=-REMEMBER_DAYS)]},
        pluck="name",
    ):
        frappe.delete_doc(VISITOR, name, ignore_permissions=True, force=True)
