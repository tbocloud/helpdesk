# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""An email address's mail in Messages (phase 44, docs/messages.md).

The address's Email Account keeps receiving and sending as before: a new mail makes its HD Ticket,
and each mail of the thread is a Communication on it. For an address with an Email messaging
account whose Channels row is ticked In Messages:
- a new mail's ticket is a Messages ticket from the start (`on_ticket_before_insert`), so
  Support's new-ticket steps (acknowledgement, Copilot, triage, coordinators) skip it as they
  skip a chat's;
- each mail of the thread is kept as a message of the thread's conversation, one conversation per
  ticket (`on_communication_update`, then `EmailAdapter` in the background, as every channel's);
- a reply typed in Messages goes out as the ticket's reply, through the same account and in the
  thread (`EmailSender`); a reply sent from the ticket page is kept too;
- the AI only drafts (decision 2): nothing goes out by mail until a person sends it.
Mail of a ticket made before the address was in Messages stays in Tickets (decision 3), until a
person moves it (chat_messages.move_to_messages).

An address can also send only part of its mail here (phase 47, helpdesk/mail_sorting.py): its
account is *Only Sorted Mail*, and the AI's reading of each new mail decides.
"""

import re
import time
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, get_system_timezone

from helpdesk import channels
from helpdesk.channels import direct, shape
from helpdesk.channels.direct import DirectSender

SOURCE = "email"
TICKET = "HD Ticket"
COMMUNICATION = "Communication"
ACCOUNT = channels.MESSAGING_ACCOUNT
CONVERSATION = direct.CONVERSATION
SETTINGS = direct.SETTINGS
CHANNEL = channels.CHANNEL_TYPES[channels.EMAIL]
# a mail's attachment, kept on its Communication, as a message's file to copy
FILE_PREFIX = "email-file:"
# set while a reply typed in Messages is sent: its Communication is kept by the Messages screen
# (api/messages.send_message), never again here; the hook writes the Communication's name in it
SENDING = "mail_from_messages"
THREAD_SAVEPOINT = "mail_thread"
IMAGE_TYPES = ("png", "jpg", "jpeg", "gif", "webp")
AUDIO_TYPES = ("ogg", "oga", "opus", "mp3", "m4a", "aac", "wav", "amr")
VIDEO_TYPES = ("mp4", "mov", "webm", "3gp")


# --- which mail ------------------------------------------------------------------------------------


def account_for(email_account: str | None):
    """The enabled Email messaging account of this Email Account, or None."""
    if not email_account:
        return None
    name = frappe.db.get_value(
        ACCOUNT,
        {
            "connection": channels.EMAIL,
            "channel_account": str(email_account),
            "enabled": 1,
        },
    )
    return frappe.get_doc(ACCOUNT, name) if name else None


def in_messages(settings, account) -> bool:
    from helpdesk import chat_messages

    return bool(account) and chat_messages.in_messages_inbox(
        settings, account.inbox_id, CHANNEL
    )


def takes(account, sorting) -> bool:
    """Whether this new mail goes to Messages: as it was sorted; unsorted, unless the account takes
    sorted mail only."""
    from helpdesk import mail_sorting

    if sorting and sorting.acts:
        return sorting.to == mail_sorting.MESSAGES
    return not cint(account.get("sorted_mail_only"))


def thread_row(ticket: str | None):
    """The conversation of the mail thread this ticket is, or None."""
    if not ticket:
        return None
    return frappe.db.get_value(
        CONVERSATION,
        {"hd_ticket": str(ticket), "connection": channels.EMAIL},
        ["name", "conversation_id", "messaging_account", "channel_customer_id"],
        as_dict=True,
    )


def is_mail(row) -> bool:
    """Whether a conversation (an HD Chat Conversation row) is a mail thread."""
    return bool(row) and row.get("connection") == channels.EMAIL


# --- in --------------------------------------------------------------------------------------------


def on_ticket_before_insert(doc, method=None):
    """HD Ticket before_insert: a new mail to an address in Messages makes a Messages ticket, on
    the front-desk team (a sorted mail's: its purpose's), without the acknowledgement mail or a
    Copilot run, as a chat's does (chatwoot_bridge.create_messages_ticket). A ticket that came in
    by email is one with an email account (intake.py reads them the same way); agents' and the
    portal's never have one."""
    from helpdesk import chat_messages, inbox_purposes, mail_sorting

    try:
        # a new ticket's section is Support by default
        if (
            not doc.get("email_account")
            or doc.get("custom_section") == chat_messages.MESSAGES
            or cint(doc.get("via_customer_portal"))
        ):
            return
        sorting = mail_sorting.current(doc.email_account)
        if sorting:
            mail_sorting.mark_ticket(doc, sorting)
        settings = frappe.get_cached_doc(SETTINGS)
        if not chat_messages.enabled(settings):
            return
        account = account_for(doc.email_account)
        if not in_messages(settings, account) or not takes(account, sorting):
            return
        doc.custom_section = chat_messages.MESSAGES
        doc.custom_came_in_by = chat_messages.came_in_by(CHANNEL)
        team = (
            inbox_purposes.team_of(sorting.guess, settings)
            if sorting and sorting.acts
            else settings.get("messages_team")
        )
        if not doc.get("agent_group") and team:
            doc.agent_group = team
        doc.flags.skip_acknowledgement = True
        doc.flags.no_copilot_run = True
    except Exception:  # noqa: BLE001 - the mail still makes its ticket, in Support
        frappe.log_error(title=_("Mail not marked for Messages"))


def on_communication_update(doc, method=None):
    """Communication on_update: a mail of a thread in Messages, the customer's or a reply sent
    from the ticket page, is kept there; in the background, as every channel's message. A received
    mail is kept once Frappe has saved it whole: InboundMail's first insert holds neither its text
    nor its files, which its next save adds. Kept once however often it is saved (the event's key,
    then the message's number)."""
    from helpdesk import chat_messages

    try:
        if (
            doc.reference_doctype != TICKET
            or not doc.reference_name
            or doc.communication_type != "Communication"
            or doc.communication_medium != "Email"
            or doc.sent_or_received not in ("Received", "Sent")
        ):
            return
        if doc.flags.get("in_receive") and doc.flags.get("in_insert"):
            return
        if doc.sent_or_received == "Sent" and frappe.flags.get(SENDING) is not None:
            # a reply typed in Messages: the screen keeps it, by this name
            frappe.flags[SENDING] = doc.name
            return
        settings = frappe.get_cached_doc(SETTINGS)
        if not chat_messages.enabled(settings):
            return
        row = thread_row(doc.reference_name)
        if not row and doc.sent_or_received == "Received":
            row = start_thread(settings, doc)
        if row:
            log(row, doc)
    except Exception:  # noqa: BLE001 - the mail stands on its ticket whatever happens here
        frappe.log_error(title=_("Mail not kept in Messages"))


def start_thread(settings, comm):
    """The conversation of a mail thread, made at its first mail; only for a Messages ticket of
    an address in Messages, so the mail of a ticket made before stays in Tickets (decision 3)."""
    ticket = frappe.db.get_value(
        TICKET,
        comm.reference_name,
        [
            "name",
            "custom_section",
            "email_account",
            "contact",
            "customer",
            "status_category",
        ],
        as_dict=True,
    )
    from helpdesk import chat_messages, mail_sorting

    if not ticket or ticket.custom_section != chat_messages.MESSAGES:
        return None
    # the ticket's own address: a chat's ticket (WhatsApp, Instagram...) has none, so a mail
    # that lands on it (a reply to an update about it) never becomes a second conversation
    account = account_for(ticket.email_account)
    if not in_messages(settings, account):
        return None
    name = str(ticket.name)
    if frappe.db.exists(CONVERSATION, {"hd_ticket": name}):
        return None
    sorting = mail_sorting.current(ticket.email_account)
    frappe.db.savepoint(THREAD_SAVEPOINT)
    try:
        frappe.get_doc(
            {
                **(mail_sorting.thread_values(sorting) if sorting else {}),
                "doctype": CONVERSATION,
                "conversation_id": channels.next_number(),
                # a person answers mail: the AI never has it (decision 2)
                "status": "Resolved"
                if ticket.status_category == "Resolved"
                else "Open",
                "channel": CHANNEL,
                "connection": channels.EMAIL,
                "messaging_account": account.name,
                "channel_customer_id": name,
                "channel_key": direct.channel_key(account, name),
                "inbox_id": account.inbox_id,
                "hd_ticket": name,
                "contact": ticket.contact or None,
                "hd_customer": ticket.customer or None,
                "contact_name": (comm.sender_full_name or "")[:140],
                "contact_email": (comm.sender or "").strip().lower()[:140],
            }
        ).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        # another mail of this new thread made it a moment earlier
        frappe.db.rollback(save_point=THREAD_SAVEPOINT)
        frappe.clear_last_message()
    return thread_row(name)


def mails_of(ticket: str, limit: int) -> list:
    """The ticket's own mails, the newest `limit`, oldest first (Move to Messages)."""
    mails = frappe.get_all(
        COMMUNICATION,
        filters={
            "reference_doctype": TICKET,
            "reference_name": str(ticket),
            "communication_type": "Communication",
            "communication_medium": "Email",
            "sent_or_received": ["in", ["Received", "Sent"]],
        },
        fields=[
            "name",
            "reference_name",
            "sent_or_received",
            "sender",
            "sender_full_name",
        ],
        order_by="communication_date desc, creation desc",
        limit_page_length=limit,
    )
    return mails[::-1]


def log(row, comm) -> dict:
    """The mail logged and queued like every connection's message (36.1), once."""
    from helpdesk.chatwoot_bridge import store_delivery

    return store_delivery(
        SOURCE,
        frappe._dict(
            event="message_created",
            key=f"mail:{comm.name}",
            conversation_id=row.conversation_id,
            payload={"communication": comm.name},
        ),
    )


class EmailAdapter:
    """A logged mail, as Chatwoot would have sent it: the customer's as their message, a reply
    sent from the ticket page as staff's."""

    source = SOURCE

    def to_shape(self, event: str, payload: dict) -> list[tuple[str, dict]]:
        comm = frappe.db.get_value(
            COMMUNICATION,
            str(payload.get("communication") or ""),
            [
                "name",
                "reference_doctype",
                "reference_name",
                "sent_or_received",
                "content",
                "sender",
                "sender_full_name",
                "communication_date",
            ],
            as_dict=True,
        )
        if not comm or comm.reference_doctype != TICKET:
            return []
        row = thread_row(comm.reference_name)
        if not row:
            return []
        account = frappe.get_doc(ACCOUNT, row.messaging_account)
        message = {
            "content": mail_text(comm.content),
            "created_at": stamp(comm.communication_date),
            "channel_message_id": comm.name,
            "attachments": attachments_of(comm.name),
        }
        if comm.sent_or_received == "Received":
            customer = {
                "id": row.channel_customer_id,
                "name": comm.sender_full_name or "",
                "email": comm.sender or "",
            }
            events = direct.customer_message(account, customer, message)
        else:
            events = direct.outside_reply(account, row.channel_customer_id, message)
            for _event, shaped in events:
                if shaped.get("message_type") == "outgoing":
                    # the person who replied from the ticket page (chat_messages.staff_member)
                    shaped["sender"] = {
                        "type": "user",
                        "name": comm.sender_full_name or "",
                        "email": comm.sender or "",
                    }
        return never_pending(events)


def never_pending(events: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """A mail thread is never the AI's: a reopened one is open for people."""
    for event, payload in events:
        details = (
            payload
            if event.startswith("conversation_")
            else payload.get("conversation")
        )
        if isinstance(details, dict) and details.get("status") == "pending":
            details["status"] = "open"
    return events


def stamp(when) -> float:
    """A Communication's time (the site's local time) as epoch seconds, as the shape takes it."""
    if not when:
        return time.time()
    return (
        get_datetime(when).replace(tzinfo=ZoneInfo(get_system_timezone())).timestamp()
    )


def attachments_of(communication: str) -> list[dict]:
    """The mail's attachments, as files the copy job takes from it (`fetch_attachment`)."""
    files = frappe.get_all(
        "File",
        filters={
            "attached_to_doctype": COMMUNICATION,
            "attached_to_name": communication,
            "is_folder": 0,
        },
        fields=["name", "file_name"],
        order_by="creation asc",
    )
    return [
        {
            "file_type": file_type_of(f.file_name),
            "data_url": f"{FILE_PREFIX}{f.name}",
            "file_name": f.file_name or "",
        }
        for f in files
    ]


def file_type_of(file_name: str | None) -> str:
    extension = (
        (file_name or "").rsplit(".", 1)[-1].lower() if "." in (file_name or "") else ""
    )
    if extension in IMAGE_TYPES:
        return "image"
    if extension in AUDIO_TYPES:
        return "audio"
    if extension in VIDEO_TYPES:
        return "video"
    return "file"


def fetch_attachment(doc, row, limit: int) -> tuple[bytes, str]:
    """The copy job's fetcher for a mail's attachment (`email-file:<File>`): its content, only for
    a file of a mail of this very thread."""
    from helpdesk.chat_messages import FileTooBig, MediaNotFetched

    name = str(row.source_url or "")[len(FILE_PREFIX) :]
    file = frappe.db.get_value(
        "File",
        name,
        ["name", "attached_to_doctype", "attached_to_name", "file_name", "file_size"],
        as_dict=True,
    )
    ticket = frappe.db.get_value(CONVERSATION, doc.conversation, "hd_ticket")
    mail_ticket = (
        frappe.db.get_value(
            COMMUNICATION,
            file.attached_to_name,
            ["reference_doctype", "reference_name"],
            as_dict=True,
        )
        if file and file.attached_to_doctype == COMMUNICATION
        else None
    )
    if (
        not ticket
        or not mail_ticket
        or (mail_ticket.reference_doctype, str(mail_ticket.reference_name))
        != (TICKET, str(ticket))
    ):
        raise MediaNotFetched(_("the file isn't this mail's"))
    if cint(file.file_size) > limit:
        raise FileTooBig
    content = frappe.get_doc("File", file.name).get_content()
    if isinstance(content, str):
        content = content.encode()
    return content, file.file_name


# --- the mail's text (decision 4: the new text only) -------------------------------------------------

# where a reply's quoted earlier mail starts, in the HTML (Gmail, Apple Mail, Outlook, Thunderbird,
# Yahoo); the element and everything after it go
QUOTE_SELECTORS = (
    ".gmail_quote",
    ".gmail_signature",
    "blockquote[type=cite]",
    ".moz-cite-prefix",
    ".moz-signature",
    ".yahoo_quoted",
    "#divRplyFwdMsg",
    "#appendonsend",
    "#mail-editor-reference-message-container",
)
# and in its text, line by line
QUOTE_LINES = (
    re.compile(r"^\s*On\b.{0,300}\bwrote:\s*$", re.IGNORECASE),
    re.compile(r"^\s*-{2,}\s*Original Message\s*-{2,}\s*$", re.IGNORECASE),
    re.compile(r"^\s*-{2,}\s*Forwarded message\s*-{2,}\s*$", re.IGNORECASE),
    re.compile(r"^\s*_{20,}\s*$"),
)
# Outlook's header of the quoted mail: From: with Sent: or Date: in the next lines
HEADER_FROM = re.compile(r"^\s*\*?From:\*?\s+\S", re.IGNORECASE)
HEADER_NEXT = re.compile(r"^\s*\*?(Sent|Date|To|Subject):\*?\s", re.IGNORECASE)
# a signature: the standard "-- " line, and the phones' and Outlook's lines
SIGNATURE_LINES = (
    re.compile(r"^--\s?$"),
    re.compile(r"^\s*Sent from my \w+", re.IGNORECASE),
    re.compile(r"^\s*Get Outlook for \w+", re.IGNORECASE),
)


def mail_text(content: str | None) -> str:
    """The mail's own new text: the quoted earlier mail and the signature cut off. The whole
    mail when nothing would be left (a forward with nothing on top)."""
    full = html_text(content, trim=False)
    trimmed = cut_lines(html_text(content, trim=True))
    return trimmed or full


def html_text(content: str | None, trim: bool) -> str:
    from bs4 import BeautifulSoup

    from helpdesk.chatwoot_bridge import html_to_chat_text

    if not (content or "").strip():
        return ""
    soup = BeautifulSoup(content, "html.parser")
    for tag in soup(["style", "script", "head", "title"]):
        tag.decompose()
    if trim:
        for selector in QUOTE_SELECTORS:
            for found in soup.select(selector):
                if found.decomposed:
                    continue
                for after in list(found.find_next_siblings()):
                    after.decompose()
                found.decompose()
    return html_to_chat_text(str(soup))


def cut_lines(text: str) -> str:
    lines = text.splitlines()
    kept = []
    for index, line in enumerate(lines):
        joined = f"{line} {lines[index + 1]}" if index + 1 < len(lines) else line
        if any(p.match(line) for p in QUOTE_LINES) or (
            line.lstrip().lower().startswith("on ")
            and any(p.match(joined) for p in QUOTE_LINES[:1])
        ):
            break
        if HEADER_FROM.match(line) and any(
            HEADER_NEXT.match(after) for after in lines[index + 1 : index + 4]
        ):
            break
        if any(p.match(line) for p in SIGNATURE_LINES):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line)
    return re.sub(r"\n\s*\n+", "\n\n", "\n".join(kept)).strip()


def whole_mail(communication: str) -> str:
    """The mail as received, for "Show the whole mail": its HTML, cleaned of scripts (the screen
    shows it in a sandboxed frame too)."""
    from frappe.utils.html_utils import clean_email_html

    content = frappe.db.get_value(COMMUNICATION, communication, "content") or ""
    return clean_email_html(content)


# --- out -------------------------------------------------------------------------------------------


class EmailSender(DirectSender):
    """A person's reply typed in Messages, sent as the ticket's reply: through the address's
    email account, `Re:` the thread, with the files. Nothing else goes out by mail (decision 2):
    the AI's messages and automatic lines are refused, in words."""

    connection = channels.EMAIL

    def deliver(self, chat, text, files=None, template=None):
        if template:
            self.last_error = _("A mail takes no templates.")
            return None
        if not getattr(chat, "person_replying", False):
            self.last_error = _(
                "On mail only a person's reply goes out; the AI drafts."
            )
            return None
        ticket = chat.row.get("hd_ticket")
        if not ticket or not frappe.db.exists(TICKET, ticket):
            self.last_error = _("This mail has no ticket to reply on.")
            return None
        doc = frappe.get_doc(TICKET, ticket)
        refused = self.refused(doc)
        if refused:
            self.last_error = refused
            return None
        from helpdesk.api.ticket_ai import text_to_html

        frappe.flags[SENDING] = ""
        try:
            attachments = [
                self.kept_file(doc, name, data) for name, data, _mime in files or []
            ]
            doc.reply_via_agent(message=text_to_html(text), attachments=attachments)
            sent = frappe.flags.get(SENDING)
        except Exception as e:  # noqa: BLE001 - said in words; the caller refuses the reply
            frappe.clear_last_message()
            self.last_error = _("The mail wasn't sent: {0}").format(
                str(e).strip() or type(e).__name__
            )
            return None
        finally:
            frappe.flags.pop(SENDING, None)
        if not sent:
            self.last_error = _("The mail wasn't sent: the ticket's reply was refused.")
            return None
        return {"channel_message_id": sent}

    def sent(self, delivered: dict | None, text: str, as_ai: bool = False):
        """The reply in the shape, numbered as its Communication already is if it was kept."""
        if delivered is None:
            return None
        return shape.outgoing(
            direct.number_for(delivered.get("channel_message_id")),
            text,
            channel_message_id=delivered.get("channel_message_id"),
            as_ai=as_ai,
        )

    @staticmethod
    def refused(ticket) -> str | None:
        """Why the ticket's reply wouldn't go out as a mail, in words; None when it would."""
        if ticket.skip_email_workflow() or not cint(
            frappe.db.get_single_value("HD Settings", "enable_reply_email_via_agent")
        ):
            return _("Replies by email are off in the Helpdesk settings.")
        if not ticket.sender_email():
            return _("No email account sends this ticket's mail.")
        if not (ticket.raised_by or "").strip():
            return _("This mail has no address to reply to.")
        return None

    @staticmethod
    def kept_file(ticket, name: str, data: bytes) -> str:
        """A file the person attached, kept privately on the ticket for the reply to send (the
        same content is stored once)."""
        file = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": name,
                "content": data,
                "is_private": 1,
                "attached_to_doctype": TICKET,
                "attached_to_name": ticket.name,
            }
        ).insert(ignore_permissions=True)
        return file.name
