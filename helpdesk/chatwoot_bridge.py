# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""TBO Chat (Chatwoot) <-> TBO Support bridge.

Chatwoot is the front door (website chat, later WhatsApp); TBO Support stays the
system of record for tickets, SLAs and tasks. One HD Chat Conversation row links
a Chatwoot conversation to its contact, customer and ticket.

- New chat in a bot inbox (status pending): TBO Support's AI answers from the
  knowledge base, raises a ticket when the team is needed, or hands the chat to
  a person. Any AI failure hands off too, so a customer is never left waiting.
- Label "ticket" on a conversation: an agent asks for a ticket by hand.
- Customer messages on a linked chat are added to the ticket; agent replies on
  the ticket are posted back to the chat.
- Ticket resolved: the chat is told and resolved. Chat reopened by the
  customer: the ticket reopens, unless it is Closed.

Webhooks are verified and logged by `receive_webhook` (one HD Chatwoot Event row
per message or change, which also absorbs Chatwoot's retries and the same event
arriving from both the account and the bot webhook) and processed in the
background by `process_event`. Calls to Chatwoot never raise: a failure is
logged and the rest of the processing carries on.

Each event is worked once (phase 36.1): its job is queued under the event's own
RQ job id, and `process_event` claims the event (Queued → Processing) before any
work. Every 5 minutes `requeue_lost_events` queues again an event whose job was
lost (a restart, the time limit), up to 3 tries, then marks it Failed.
"""

import hashlib
import html
import json
import re
from urllib.parse import quote

import frappe
import phonenumbers
import requests
from frappe import _
from frappe.utils import (
    add_to_date,
    cint,
    escape_html,
    format_datetime,
    get_datetime,
    get_url,
    now_datetime,
    strip_html,
    validate_email_address,
)
from frappe.utils.background_jobs import is_job_enqueued
from pypika.functions import Replace

from helpdesk import (
    ai_receptionist,
    channels,
    chat_messages,
    company_knowledge,
    inbox_media,
    inbox_purposes,
    whatsapp_outreach,
)
from helpdesk.ai_engine import call_haiku
from helpdesk.ai_suggestion import find_related_articles, is_ai_configured
from helpdesk.api.ticket_ai import html_to_text, text_to_html, truncate
from helpdesk.channels import email as mail_channel
from helpdesk.channels.chatwoot import ChatwootAdapter
from helpdesk.consts import CHAT_PLACEHOLDER_DOMAIN
from helpdesk.utils import get_customers

SETTINGS = "HD Chatwoot Settings"
CONVERSATION = "HD Chat Conversation"
EVENT = "HD Chatwoot Event"

HANDLED_EVENTS = (
    "message_created",
    # delivery receipts of WhatsApp outreach (helpdesk/whatsapp_outreach.py)
    "message_updated",
    "conversation_created",
    "conversation_updated",
    "conversation_status_changed",
)
REQUEST_TIMEOUT = 15
# a file goes to Chatwoot and on to Meta: room for a large one
FILE_TIMEOUT = 120
# room for a thinking model's second, larger attempt (see call_haiku)
AI_JOB_TIMEOUT = 360
# an event's life: Queued (its job waits), Processing (claimed by the job), then one of the last three
QUEUED, PROCESSING = "Queued", "Processing"
PROCESSED, IGNORED, FAILED = "Processed", "Ignored", "Failed"
# phase 36.1: an event still waiting after this long, with no job in RQ, lost its job
LOST_AFTER_MINUTES = 10
# the webhook's job and two more from the 5-minute check; then Failed
MAX_TRIES = 3
# older events are left alone: answering a customer's message of days ago would confuse them
LOST_LOOK_BACK_HOURS = 24
LOST_BATCH = 200
TICKET_LABEL = "ticket"
CLOSED = "Closed"
DEFAULT_MAX_AI_REPLIES = 6

STATUSES = {
    "pending": "Pending",
    "open": "Open",
    "snoozed": "Open",
    "resolved": "Resolved",
}
# the messages API sends message_type as a number, webhooks as a name
MESSAGE_TYPES = {0: "incoming", 1: "outgoing", 2: "activity", 3: "template"}
CHANNEL_LABELS = {
    "Channel::WebWidget": "Website",
    "Channel::Whatsapp": "WhatsApp",
    "Channel::Api": "API",
    "Channel::Email": "Email",
    "Channel::Sms": "SMS",
    "Channel::TwilioSms": "SMS",
    "Channel::FacebookPage": "Facebook",
    "Channel::Instagram": "Instagram",
    "Channel::Telegram": "Telegram",
}
# a website visitor types any email they like; only Chatwoot's HMAC identity check proves it. A
# mail's From is the sender's word too: anyone can write any From (phase 44)
SELF_ASSERTED_CHANNELS = ("Channel::WebWidget", "Channel::Email")

MAX_TRANSCRIPT_MESSAGES = 20
MAX_MESSAGE_CHARS = 800
# a message with files: room for a voice note's transcript and what a file says (phase 35)
MAX_MEDIA_MESSAGE_CHARS = 2400
MAX_PROMPT_CHARS = 12000
MAX_DESCRIPTION_TRANSCRIPT_CHARS = 4000
MAX_SUBJECT_CHARS = 140
MAX_OPEN_TICKETS = 5
MIN_PHONE_DIGITS = 7
# a conversation's first events arrive together and race to create the same row or contact
SIBLING_RACE_ERRORS = (
    frappe.DuplicateEntryError,
    frappe.UniqueValidationError,
    frappe.QueryDeadlockError,
)
URL_PATTERN = re.compile(r"https?://[^\s<>()\"']+")
LINK_PATTERN = re.compile(
    r'(?is)<a\s[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>'
)

SUMMARY_SYSTEM_PROMPT = """You turn a support chat into a ticket for the support team.
Use only what the chat says; never invent details.
Reply with JSON only:
{"ticket_subject": "<under 100 characters: the problem, not the customer's name>",
 "ticket_summary": "<3-6 short lines: what happens, where, since when, the exact error text, what they tried>"}"""


def failure_text() -> str:
    return _(
        "Sorry, I couldn't look into this right now. I'm passing you to a teammate, who will reply here shortly."
    )


def handoff_text() -> str:
    return _(
        "I'm bringing in a teammate to help you further. They'll reply here shortly."
    )


def ticket_created_text(ticket: str) -> str:
    return _("I've created ticket #{0} for you — our team will follow up here.").format(
        ticket
    )


def resolved_text() -> str:
    return _("This has been resolved — reply here if anything else comes up.")


# --- receiving ---


def receive_webhook(source: str, raw: bytes, headers, token: str | None = None) -> dict:
    """Chatwoot's account or bot webhook (`source`): verify, deduplicate and log the delivery, then
    process it in the background (channels.chatwoot.ChatwootAdapter)."""
    return receive(ChatwootAdapter(source), raw, headers, token)


def receive(adapter, raw: bytes, headers, token: str | None = None) -> dict:
    """A delivery of any connection (its adapter, helpdesk/channels): verified, then each event in
    it deduplicated, logged and processed in the background. Chatwoot sends one event a delivery;
    Meta may send several, which answer {"ok": True, "deliveries": [...]}."""
    adapter.verify(raw, headers, token)
    results = [store_delivery(adapter.source, d) for d in adapter.deliveries(raw)]
    return results[0] if len(results) == 1 else {"ok": True, "deliveries": results}


def store_delivery(source: str, delivery: dict) -> dict:
    """One event logged as Queued and queued, once: its key makes any copy a duplicate."""
    if delivery.get("ignored"):
        return {"ok": True, "ignored": delivery["ignored"]}
    key = delivery["key"]
    if frappe.db.exists(EVENT, key):
        return {"ok": True, "duplicate": True}
    try:
        row = frappe.get_doc(
            {
                "doctype": EVENT,
                "event_key": key,
                "event": delivery["event"],
                "source": source,
                "conversation_id": cint(delivery.get("conversation_id")),
                "status": QUEUED,
                "tries": 1,
                "payload": json.dumps(delivery["payload"]),
            }
        ).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        # the other webhook delivered the same event while this one was being recorded
        frappe.clear_last_message()
        return {"ok": True, "duplicate": True}

    queue_event(row.name)
    return {"ok": True, "queued": row.name}


def queue_event(name: str, now: bool | None = None):
    """`process_event` in the background, on the messages queue, after the commit. The job's id is
    the event's own, so RQ never holds two waiting jobs for one event (`deduplicate`), and the
    5-minute check can ask whether RQ still has it (`requeue_lost_events`)."""
    now = frappe.flags.in_test if now is None else now
    frappe.enqueue(
        "helpdesk.chatwoot_bridge.process_event",
        queue=chat_messages.job_queue(),
        timeout=AI_JOB_TIMEOUT,
        # not "event": frappe.enqueue has its own parameter by that name
        event_name=name,
        job_id=event_job_id(name),
        # a job run at once has nothing in RQ to compare with
        deduplicate=not now,
        enqueue_after_commit=True,
        now=now,
    )


def event_job_id(name: str) -> str:
    """The RQ job id of an event's job (Frappe adds the site's name to it)."""
    return f"chatwoot-event-{name}"


def parse_payload(raw: bytes) -> dict:
    try:
        payload = json.loads((raw or b"").decode("utf-8") or "{}")
    except ValueError:
        frappe.throw(_("The webhook body isn't valid JSON."))
    if not isinstance(payload, dict):
        frappe.throw(_("The webhook body isn't a JSON object."))
    return payload


def ignore_reason(settings, event: str, payload: dict) -> str | None:
    """Why a delivery needs no work; None when it does. Nothing is logged for these."""
    if event not in HANDLED_EVENTS:
        return _("Event {0} isn't used.").format(event or "-")
    account_id = (payload.get("account") or {}).get("id")
    if account_id and cint(account_id) != cint(settings.account_id):
        return _("Account {0} isn't the configured account.").format(account_id)
    if not conversation_id_of(event, payload):
        return _("The delivery names no conversation.")
    # the Messages section keeps every message and its delivery: people's, the AI's, notes;
    # only for the inboxes in Messages (Channels)
    keeps_all = chat_messages.in_messages_inbox(
        settings, *chat_messages.payload_inbox(payload)
    )
    if event == "message_updated":
        if keeps_all or whatsapp_outreach.is_receipt(settings, payload):
            return None
        return _("Only WhatsApp delivery receipts are used.")
    if event != "message_created" or keeps_all:
        return None
    # our own replies, agents' replies and notes come back as outgoing or private messages
    if not is_customer_message(payload):
        return _("Only customer messages are used.")
    return None


def is_customer_message(payload: dict) -> bool:
    """A message the customer wrote (not our replies, agents' replies or private notes)."""
    return (
        message_type_of(payload) == "incoming"
        and not payload.get("private")
        and sender_type_of(payload) in ("contact", "")
    )


def event_key(event: str, payload: dict, raw: bytes) -> str:
    """Identical for the same event whichever webhook (account or bot) delivered it."""
    if event == "message_created":
        return f"message:{payload.get('id')}"
    if event == "message_updated":
        return f"message_status:{payload.get('id')}:{payload.get('status')}"
    conversation_id = conversation_id_of(event, payload)
    stamp = payload.get("updated_at") or payload.get("timestamp")
    if stamp:
        return f"{event}:{conversation_id}:{normalized_stamp(stamp)}"
    return f"{event}:{conversation_id}:{hashlib.sha256(raw or b'').hexdigest()[:32]}"


def normalized_stamp(stamp) -> str:
    """The account and bot webhooks print the same epoch time with different precision."""
    try:
        return f"{float(stamp):.6f}"
    except (TypeError, ValueError):
        return str(stamp)


def conversation_id_of(event: str, payload: dict) -> int:
    """The conversation's display id: the one Chatwoot's URLs and API use."""
    if event.startswith("message_"):
        return cint((payload.get("conversation") or {}).get("id"))
    return cint(payload.get("id"))


def message_type_of(message: dict) -> str:
    kind = message.get("message_type")
    if isinstance(kind, int):
        return MESSAGE_TYPES.get(kind, "")
    return str(kind or "")


def sender_type_of(message: dict) -> str:
    """contact, user or agent_bot."""
    sender = message.get("sender") or {}
    kind = sender.get("type") or message.get("sender_type") or ""
    return {"agentbot": "agent_bot"}.get(str(kind).lower(), str(kind).lower())


# --- processing ---


def process_event(event_name: str):
    """Background job: apply one logged delivery; a failure is recorded, never retried blindly.
    The event is claimed first, so a second job for it (queued again by the 5-minute check while
    the first one still ran somewhere) does nothing."""
    if not claim_event(event_name):
        return
    doc = frappe.get_doc(EVENT, event_name)
    previous_user = frappe.session.user
    # the job inherits Guest from the webhook; tickets and contacts need a real user
    frappe.set_user("Administrator")  # see above - nosemgrep
    try:
        status, error = apply_event(doc)
    finally:
        # back to whoever enqueued it (Guest, or the test user)
        frappe.set_user(previous_user)  # see above - nosemgrep
    doc.db_set({"status": status, "error": error})


def claim_event(name: str) -> bool:
    """Queued → Processing in one UPDATE: of two jobs for the same event, only the one whose UPDATE
    changed the row goes on (the other's waits for the row lock, then finds it Processing). The
    claim is committed at once, so a retry's rollback (apply_event) never undoes it; a job that
    dies after this leaves the event Processing, which the 5-minute check finds. Its time is the
    event's `modified`."""
    event = frappe.qb.DocType(EVENT)
    (
        frappe.qb.update(event)
        .set(event.status, PROCESSING)
        .set(event.modified, now_datetime())
        .where(event.name == name)
        .where(event.status == QUEUED)
    ).run()
    if not changed_one_row():
        return False
    frappe.db.commit()  # nosemgrep - the claim must stand whatever the work after it does
    return True


def changed_one_row() -> bool:
    """Whether the UPDATE just run changed exactly one row (DB-API's rowcount, MariaDB and
    Postgres alike, on Frappe v15 and v16)."""
    return frappe.db._cursor.rowcount == 1


def requeue_lost_events() -> int:
    """Every 5 minutes: an event whose job was lost (a deploy or Redis restart, the job's time
    limit) is queued again; after MAX_TRIES jobs it is Failed, with an Error Log, and the Messages
    screen shows it to admins. Lost means: older than 10 minutes, still Queued or Processing for
    longer than the job's time limit, and RQ no longer holds its job (one waiting in a long queue,
    as in a burst, is left alone). Events of the last day only, and nothing while the bridge is
    off. Returns how many were queued."""
    if not is_enabled():
        return 0
    now = now_datetime()
    event = frappe.qb.DocType(EVENT)
    rows = (
        frappe.qb.from_(event)
        .select(event.name, event.status, event.tries, event.modified)
        .where(event.creation < add_to_date(now, minutes=-LOST_AFTER_MINUTES))
        .where(event.creation > add_to_date(now, hours=-LOST_LOOK_BACK_HOURS))
        .where(
            (event.status == QUEUED)
            | (
                (event.status == PROCESSING)
                & (event.modified < add_to_date(now, seconds=-AI_JOB_TIMEOUT))
            )
        )
        .orderby(event.creation)
        .limit(LOST_BATCH)
        .run(as_dict=True)
    )
    queued = 0
    for row in rows:
        if is_job_enqueued(event_job_id(row.name)):
            continue
        tries = max(cint(row.tries), 1)
        if tries >= MAX_TRIES:
            give_up(row, tries)
        elif take_back(row, {"status": QUEUED, "tries": tries + 1}):
            queue_event(row.name)
            queued += 1
    return queued


def take_back(row, values: dict) -> bool:
    """The lost event's new values, only while it is as the check read it (a job that claimed or
    finished it meanwhile wins)."""
    event = frappe.qb.DocType(EVENT)
    query = frappe.qb.update(event).set(event.modified, now_datetime())
    for field, value in values.items():
        query = query.set(getattr(event, field), value)
    query.where(event.name == row.name).where(event.status == row.status).where(
        event.modified == row.modified
    ).run()
    return changed_one_row()


def give_up(row, tries: int):
    """The event is Failed, for a person to look at: its message was neither kept nor answered."""
    error = _(
        "Its job was lost {0} times (a restart or the time limit), so it was not processed."
    ).format(tries)
    if take_back(row, {"status": FAILED, "error": error}):
        frappe.log_error(
            title=_("TBO Chat event {0} was not processed").format(row.name),
            message=error,
            reference_doctype=EVENT,
            reference_name=row.name,
        )


def apply_event(doc) -> tuple[str, str | None]:
    """The event's outcome and, when it failed, the traceback."""
    for attempt in (1, 2):
        frappe.db.savepoint("chatwoot_event")
        try:
            handled = handle_event(doc)
            return (PROCESSED if handled else IGNORED), None
        except SIBLING_RACE_ERRORS:
            if attempt == 2:
                return fail_event(doc)
            # the other event committed the row or contact after this job's snapshot
            # was taken; only a new transaction can read it
            start_fresh_transaction()
            frappe.clear_last_message()
        except Exception:
            return fail_event(doc)


def handle_event(doc) -> bool:
    """The logged delivery in the shape (its connection's adapter; Chatwoot's already is), each
    event of it handled by ChatwootEvent. Returns whether anything we track changed."""
    settings = frappe.get_single(SETTINGS)
    payload = frappe.parse_json(doc.payload or "{}")
    handled = False
    for event, shaped in channels.adapter_for(doc.source).to_shape(doc.event, payload):
        handled = ChatwootEvent(settings, event, shaped).handle() or handled
    return handled


def fail_event(doc) -> tuple[str, str]:
    frappe.db.rollback(save_point="chatwoot_event")
    frappe.log_error(
        title=_("Chatwoot event {0} failed").format(doc.name),
        reference_doctype=EVENT,
        reference_name=doc.name,
    )
    return FAILED, frappe.get_traceback()


def start_fresh_transaction():
    # everything the failed attempt wrote is redone by the retry
    frappe.db.rollback()


class ChatwootEvent:
    """One webhook event, routed to the conversation it belongs to."""

    def __init__(self, settings, event: str, payload: dict):
        self.settings = settings
        self.event = event
        self.payload = payload

    def handle(self) -> bool:
        """Returns whether the event changed anything we track."""
        if self.event == "message_created":
            kept = self.keep_message()
            if not is_customer_message(self.payload):
                return kept
            return self.on_message() or kept
        if self.event == "message_updated":
            kept = self.keep_message()
            return whatsapp_outreach.on_receipt(self.settings, self.payload) or kept
        conversation = ChatConversation.sync(
            self.settings, self.payload, (self.payload.get("meta") or {}).get("sender")
        )
        if self.event == "conversation_updated":
            return conversation.on_labels(self.payload.get("labels") or [])
        if self.event == "conversation_status_changed":
            return conversation.on_status_changed()
        return True

    def keep_message(self) -> bool:
        """The Messages section: the message (or its new delivery status) kept in TBO Support."""
        if not chat_messages.enabled(self.settings):
            return False
        # only a customer's message says who the contact is; an agent's names the agent
        sender = (
            self.payload.get("sender") if is_customer_message(self.payload) else None
        )
        conversation = ChatConversation.sync(
            self.settings, self.payload.get("conversation") or {}, sender
        )
        return bool(chat_messages.keep(conversation, self.payload))

    def on_message(self) -> bool:
        # a lead answering our WhatsApp outreach is for sales, never for the support AI
        if whatsapp_outreach.on_incoming(self.settings, self.payload):
            return True
        details = self.payload.get("conversation") or {}
        conversation = ChatConversation.sync(
            self.settings, details, self.payload.get("sender")
        )
        if mail_channel.is_mail(conversation.row):
            return self.on_mail(conversation)
        in_messages = (
            chat_messages.row_in_messages(self.settings, conversation.row)
            and not conversation.in_support()
        )
        if in_messages and chat_messages.is_spam(conversation.row):
            # kept (keep_message), but no ticket and no AI until a person clears the mark
            if not cint(conversation.row.get("spam")):
                conversation.set_values({"spam": 1})
            return True
        if in_messages and chat_messages.tickets_for_all(self.settings):
            # the Messages section: every conversation has a ticket, and the AI still answers first
            conversation.open_messages_ticket(self.payload)
            # a voice note or file still being read: the purpose is read, and the chat answered,
            # once it is (phase 35's reading job calls inbox_purposes.handle then)
            if inbox_purposes.for_chats(
                self.settings
            ) and inbox_media.answer_after_reading(conversation, self.payload):
                return True
            # phase 34: the purpose read and routed, and the AI receptionist per purpose
            if inbox_purposes.handle(conversation, self.payload):
                return True
            if conversation.row.status == "Pending":
                return self.answer_first(conversation)
            return True
        if conversation.row.hd_ticket and conversation.ticket_status() == CLOSED:
            conversation.release_closed_ticket(details.get("labels") or [])
        if conversation.row.hd_ticket:
            # the answer to "Is it fixed? Reply YES or NO" closes or reopens the ticket itself
            if ai_receptionist.answer_if_fixed(conversation, self.payload):
                return True
            ai_receptionist.take_email(conversation, self.payload)
            return conversation.add_customer_message(self.payload)
        if conversation.row.status == "Pending":
            return self.answer_first(conversation)
        return False

    def on_mail(self, conversation: "ChatConversation") -> bool:
        """A customer's mail in Messages (phase 44): its ticket is the mail's own, so none is opened
        here; spam is marked; the purpose is read and routed; and the AI only drafts the reply for
        a person to send (decision 2: nothing goes out by mail by itself)."""
        if (
            not chat_messages.row_in_messages(self.settings, conversation.row)
            or conversation.in_support()
        ):
            return False
        if chat_messages.is_spam(conversation.row):
            if not cint(conversation.row.get("spam")):
                conversation.set_values({"spam": 1})
            return True
        if inbox_purposes.handle(conversation, self.payload):
            return True
        return ai_receptionist.mail_draft(conversation, self.payload)

    def answer_first(self, conversation: "ChatConversation") -> bool:
        """The AI's first reply, unless the inbox's AI is off (Channels): a person answers then.
        While purposes are on, a Messages chat is the AI receptionist's (inbox_purposes.handle):
        one that reaches here without its ticket goes to a person, never to the ERP support
        chat's questions about an error (the owner, 11 Dec 2026)."""
        if inbox_purposes.on(self.settings) and chat_messages.row_in_messages(
            self.settings, conversation.row
        ):
            return (
                conversation.hand_off()
                if conversation.sender.can_answer_as_ai
                else False
            )
        if not chat_messages.ai_replies_in(
            self.settings, conversation.row.inbox_id, conversation.row.channel
        ):
            # as with "AI answers new chats first" off; without the bot, nothing to hand over
            return (
                conversation.hand_off()
                if conversation.sender.can_answer_as_ai
                else False
            )
        if inbox_media.answer_after_reading(conversation, self.payload):
            # a voice note or file is being read: its job answers once it is (phase 35)
            return True
        return conversation.first_reply(self.payload)


class ChatConversation:
    """An HD Chat Conversation row, its Chatwoot conversation and the actions on both."""

    def __init__(self, row, settings, client: "ChatwootClient | None" = None):
        self.row = row
        self.settings = settings
        self.client = client or ChatwootClient(settings)
        # the customer's message the AI is answering: its window decides what the AI may post
        self.answering = None
        # what the last post_agent_reply did: "posted", "template", "emailed", "noted" (the ticket
        # says it could not be delivered) or "" (nothing went out)
        self.last_outcome = ""
        self._sender = None
        # a person's reply is being sent: after the 24 hours, Messenger and Instagram straight
        # from Meta take it with the Human Agent tag (messenger_platform), never anything else
        self.person_replying = False

    @property
    def conversation_id(self) -> int:
        return cint(self.row.conversation_id)

    @property
    def sender(self):
        """What sends on the chat's connection: Chatwoot, or the channel itself (phase 36.2,
        helpdesk/channels)."""
        if self._sender is None:
            self._sender = channels.sender_for(self)
        return self._sender

    @classmethod
    def for_ticket(cls, ticket: str) -> "ChatConversation | None":
        name = frappe.db.get_value(CONVERSATION, {"hd_ticket": str(ticket)})
        if not name:
            return None
        return cls(frappe.get_doc(CONVERSATION, name), frappe.get_single(SETTINGS))

    # --- the row ---

    @classmethod
    def sync(cls, settings, details: dict, sender: dict | None) -> "ChatConversation":
        """The row for this Chatwoot conversation, created or refreshed from the payload.

        Rows are written with plain updates, and only when something changed, so
        a long AI job never holds a lock that the conversation's other events
        would wait on.
        """
        conversation_id = cint(details.get("id"))
        name = frappe.db.get_value(CONVERSATION, {"conversation_id": conversation_id})
        if name:
            conversation = cls(frappe.get_doc(CONVERSATION, name), settings)
            conversation.refresh(details, sender)
            return conversation
        conversation = cls(frappe.new_doc(CONVERSATION), settings)
        conversation.row.conversation_id = conversation_id
        conversation.apply_details(details, sender)
        conversation.match_contact()
        # when another event of this conversation inserts it first, the unique
        # conversation_id raises and process_event retries in a new transaction
        conversation.row.insert(ignore_permissions=True)
        return conversation

    def refresh(self, details: dict, sender: dict | None):
        before = self.row.as_dict()
        self.apply_details(details, sender)
        if not self.row.contact:
            self.match_contact()
        changed = {
            field: self.row.get(field)
            for field in (
                "status",
                "channel",
                "inbox_id",
                "contact_name",
                "contact_email",
                "contact_phone",
                "chatwoot_contact_id",
                "channel_customer_id",
                "identity_verified",
                "contact",
                "hd_customer",
            )
            if self.row.get(field) != before.get(field)
        }
        self.set_values(changed)

    def apply_details(self, details: dict, sender: dict | None):
        """Copy what the payload knows; a missing value never erases a stored one."""
        sender = sender or (details.get("meta") or {}).get("sender") or {}
        status = STATUSES.get(str(details.get("status") or ""))
        if status:
            self.row.status = status
        if details.get("channel"):
            self.row.channel = details["channel"]
        if details.get("inbox_id"):
            self.row.inbox_id = cint(details["inbox_id"])
        if sender.get("id"):
            self.row.chatwoot_contact_id = cint(sender["id"])
        # the customer's id on the channel (a WhatsApp number, a Facebook or Instagram id): when
        # the channel moves from Chatwoot (phase 36), the customer's chat goes on in this row
        source_id = str((details.get("contact_inbox") or {}).get("source_id") or "")
        if source_id.strip():
            self.row.channel_customer_id = source_id.strip()[:140]
        if (sender.get("name") or "").strip():
            self.row.contact_name = sender["name"].strip()[:140]
        email = validate_email_address((sender.get("email") or "").strip())
        if email and "," not in email:
            self.row.contact_email = email.lower()
        if (sender.get("phone_number") or "").strip():
            self.row.contact_phone = sender["phone_number"].strip()
        meta = details.get("meta") or {}
        channel = self.row.channel or ""
        if meta or channel:
            self.row.identity_verified = int(
                bool(meta.get("hmac_verified"))
                or (bool(channel) and channel not in SELF_ASSERTED_CHANNELS)
            )

    def match_contact(self):
        """Link the chat to a TBO Support contact and customer, creating the contact if new."""
        matcher = ContactMatcher(self.row.contact_email, self.row.contact_phone)
        contact = matcher.find_contact()
        created = False
        if not contact and matcher.has_details():
            contact = matcher.create_contact(
                self.row.contact_name, self.settings.default_customer
            )
            created = True
        if contact:
            self.row.contact = contact
        default = self.settings.default_customer or None
        customer = matcher.find_customer(contact)
        if customer:
            # a real match replaces the stand-in customer an anonymous chat got
            if not self.row.hd_customer or self.row.hd_customer == default:
                self.row.hd_customer = customer
        elif not self.row.hd_customer and (created or not contact):
            self.row.hd_customer = default

    def set_values(self, values: dict):
        if not values or not self.row.name:
            return
        if values.get("status") == "Resolved":
            # a resolved chat waits for nobody (the response target, docs/messages.md step 7)
            values = {**values, "waiting_since": None}
        self.row.update(values)
        frappe.db.set_value(CONVERSATION, self.row.name, values)

    def lock(self):
        """Re-read the row under a row lock, so two jobs can't both act on the same chat."""
        values = frappe.db.get_value(
            CONVERSATION,
            self.row.name,
            ["hd_ticket", "status", "ai_reply_count", "last_synced_message_id"],
            as_dict=True,
            for_update=True,
        )
        self.row.update(values or {})

    # --- webhook events ---

    def on_labels(self, labels: list) -> bool:
        """An agent asks for a ticket by adding the label; it is created once."""
        if self.row.hd_ticket or TICKET_LABEL not in normalize_labels(labels):
            return True
        messages = self.fetch_messages()
        subject, summary = self.summarise(messages)
        self.lock()
        if self.row.hd_ticket:
            return True
        ticket = self.create_ticket(subject, summary, messages)
        self.sender.note(
            self,
            _("TBO Support ticket #{0} created: {1}").format(
                ticket, get_url(f"/helpdesk/tickets/{ticket}")
            ),
        )
        return True

    def on_status_changed(self) -> bool:
        """Reopened by the customer: the ticket reopens too, unless it was Closed."""
        if self.row.status != "Open" or not self.row.hd_ticket:
            return True
        if self.row.get("fixed_asked_at"):
            # the customer is answering "Is it fixed?": the answer decides (on_message)
            return True
        ticket = frappe.get_doc("HD Ticket", self.row.hd_ticket)
        if ticket.get("custom_section") == "Messages":
            # the customer's message decides: the ticket reopens within the reopen window, else
            # a new one starts (open_messages_ticket)
            return True
        if ticket.status_category != "Resolved" or ticket.status == CLOSED:
            return True
        ticket.status = ticket.ticket_reopen_status or "Open"
        ticket.save(ignore_permissions=True)
        return True

    # --- customer messages on a linked ticket ---

    def ticket_status(self) -> str | None:
        return frappe.db.get_value("HD Ticket", self.row.hd_ticket, "status")

    def release_closed_ticket(self, labels: list):
        """A closed ticket stays closed: the chat is unlinked and the agents are told how to open a new one."""
        ticket = self.row.hd_ticket
        self.set_values({"hd_ticket": None})
        remaining = [
            label for label in normalize_labels(labels) if label != TICKET_LABEL
        ]
        if len(remaining) != len(normalize_labels(labels)):
            # otherwise the next change to the chat would open a ticket nobody asked for
            self.sender.set_labels(self, remaining)
        self.sender.note(
            self,
            _(
                'Ticket #{0} is closed, so new messages are not added to it. Add the label "{1}" to open a new ticket.'
            ).format(ticket, TICKET_LABEL),
        )

    def add_customer_message(self, message: dict) -> bool:
        """The customer's chat message becomes a received reply on the ticket, once."""
        message_id = cint(message.get("id"))
        self.lock()
        if not self.row.hd_ticket or message_id <= cint(
            self.row.last_synced_message_id
        ):
            return False
        ticket = frappe.get_doc("HD Ticket", self.row.hd_ticket)
        communication = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Chat",
                "sent_or_received": "Received",
                "email_status": "Open",
                "status": "Linked",
                "subject": f"Re: {ticket.subject}",
                "sender": self.sender_address(),
                "sender_full_name": self.row.contact_name or None,
                "content": message_html(message),
                "reference_doctype": "HD Ticket",
                "reference_name": ticket.name,
            }
        )
        # tells on_communication_insert this came from the chat, so it isn't echoed back
        communication.flags.from_chatwoot = True
        communication.insert(ignore_permissions=True)
        self.set_values({"last_synced_message_id": message_id})
        if self.row.status == "Pending":
            # a bot inbox parks the reopened chat with the bot; the ticket's agents answer it
            self.hand_off()
        return True

    # --- AI first reply ---

    def first_reply(self, message: dict) -> bool:
        if not self.sender.can_answer_as_ai:
            # without the bot, people answer in Chatwoot as usual
            return False
        self.answering = message
        if not self.settings.ai_first_reply or not is_ai_configured():
            return self.hand_off()
        if not ai_receptionist.may_answer(self, message):
            # the window has closed, or the chat moved to Support: a person, without an AI word
            return self.hand_off()
        max_replies = cint(self.settings.max_ai_replies or DEFAULT_MAX_AI_REPLIES)
        if cint(self.row.ai_reply_count) >= max_replies:
            return self.hand_off(handoff_text())

        messages = self.fetch_messages() or [message]
        if self.newer_message_came(message, messages):
            # a newer message is on its way; its job answers with the fuller chat
            return False
        if not ai_receptionist.within_limits(self.settings, self.row):
            # the contact's limit or the month's cap: a person, without an AI message
            return self.hand_off()
        try:
            from helpdesk.copilot import conversation

            articles = self.find_articles(messages)
            # the same engine as the chat in a customer's ERP (Copilot Phase 5)
            decision = conversation.chatwoot_decision(
                self.row, self.build_prompt(messages, articles), articles
            )
            if not decision:
                raise ValueError("AI chat reply was empty or not JSON")
        except Exception:  # noqa: BLE001 - whatever failed, the customer gets a person
            # no usable answer came back: the month's answer it took goes back
            ai_receptionist.release_month_answer()
            frappe.log_error(
                title=_("TBO Chat AI reply failed for conversation {0}").format(
                    self.conversation_id
                ),
                message=frappe.get_traceback(),
            )
            return self.hand_off(failure_text())
        return self.act_on(decision, messages)

    def newer_message_came(self, message: dict, messages: list[dict]) -> bool:
        """Whether the customer wrote after `message`. Chatwoot numbers messages as they reach
        it; on a direct channel the time Meta gives decides, the number only breaking a tie
        (phase 36.3: a retried older message gets the higher number)."""
        if channels.is_direct(self.row):
            from helpdesk.channels import direct

            return direct.newer_message(self.row.name, message)
        message_id = cint(message.get("id"))
        return any(
            message_type_of(m) == "incoming" and cint(m.get("id")) > message_id
            for m in messages
        )

    def act_on(self, decision: dict, messages: list[dict]) -> bool:
        self.lock()
        if self.row.status != "Pending" or self.in_support():
            # a person or another job took the chat over while the AI was thinking
            return False
        if decision["action"] == "ticket" and self.row.hd_ticket:
            # a Messages chat has its ticket already: the AI's summary goes on it for the person
            self.note_on_ticket(decision["ticket_subject"], decision["ticket_summary"])
            return self.hand_off(decision["reply"] or handoff_text())
        if decision["action"] == "ticket":
            ticket = self.create_ticket(
                decision["ticket_subject"] or self.fallback_subject(messages),
                decision["ticket_summary"],
                messages,
            )
            from helpdesk.copilot import conversation

            conversation.tbo_chat_ticket(self.row.name, ticket)
            reply = "\n\n".join(
                part
                for part in (decision["reply"], ticket_created_text(ticket))
                if part
            )
            return self.hand_off(reply)
        if decision["action"] == "human":
            return self.hand_off(decision["reply"] or handoff_text())
        if self.post_as_ai(decision["reply"]) is None:
            return self.hand_off()
        self.set_values({"ai_reply_count": cint(self.row.ai_reply_count) + 1})
        return True

    def hand_off(self, text: str | None = None) -> bool:
        """The chat leaves the bot: open for people, and on the hand-off team when one is set."""
        if text:
            self.post_as_ai(text)
        self.sender.set_status(self, "open", as_ai=True)
        if cint(self.settings.handoff_team_id):
            self.sender.assign_team(
                self, cint(self.settings.handoff_team_id), as_ai=True
            )
        self.set_values({"status": "Open"})
        return True

    def post_as_ai(self, text: str):
        """The AI's message, checked in code first (ai_receptionist.may_write): never after the
        chat's window has closed, never on a chat moved to Support. None when not posted."""
        if not text or not ai_receptionist.may_write(self, self.answering):
            return None
        posted = self.sender.send_text(self, text, as_ai=True)
        if channels.is_direct(self.row):
            # Chatwoot's copy of the AI's message comes back by webhook and is kept then; a
            # direct channel sends no copy, so it is kept now
            self.keep_posted(posted, None, "AI")
        return posted

    def find_articles(self, messages: list[dict]) -> list[dict]:
        customer_text = [
            message_text(m) for m in messages if message_type_of(m) == "incoming"
        ]
        if not customer_text:
            return []
        # find_related_articles reads keywords from a ticket's subject and description
        articles = find_related_articles(
            frappe._dict(
                subject=customer_text[-1][:200],
                description="\n".join(reversed(customer_text)),
            )
        )
        # TBO's own facts found by meaning, while "Company knowledge in AI replies" is on (phase 33)
        articles = company_knowledge.add_to_articles(
            articles, customer_text, self.settings
        )
        # our post the customer shared: its campaign's items first, while "Shared posts" is on
        return inbox_media.add_shared_items(articles, messages, self.settings)

    def build_prompt(self, messages: list[dict], articles: list[dict]) -> str:
        knowledge, articles = company_knowledge.split(articles)
        lines = []
        if self.row.contact_name:
            lines.append(f"Customer name: {self.row.contact_name}")
        if self.row.hd_customer and self.row.hd_customer != (
            self.settings.default_customer or None
        ):
            lines.append(f"Customer organisation: {self.row.hd_customer}")
        tickets = self.open_tickets()
        if tickets:
            lines.append(
                "The customer's open tickets:\n"
                + "\n".join(f"- #{t.name} {t.subject} ({t.status})" for t in tickets)
            )
        if articles:
            lines.append(
                "Knowledge base articles:\n"
                + "\n".join(
                    f"- {a['title']}\n  URL: {a['url']}\n  Excerpt: {a['excerpt']}"
                    for a in articles
                )
            )
        else:
            lines.append("Knowledge base articles: none match this chat.")
        if knowledge:
            lines.append(company_knowledge.prompt_block(knowledge))
        lines.append("The chat so far, oldest first (the last one is the latest):")
        lines.extend(transcript_lines(messages))
        prompt = "\n\n".join(lines)
        # keep the tail: the latest messages matter most
        return prompt if len(prompt) <= MAX_PROMPT_CHARS else prompt[-MAX_PROMPT_CHARS:]

    def open_tickets(self) -> list:
        """The contact's own open tickets, and only when the chat proves who they are.

        Matching by customer would show a colleague's tickets, and a website
        visitor can type anyone's email.
        """
        if not self.row.identity_verified or not (
            self.row.contact or self.row.contact_email
        ):
            return []
        ticket = frappe.qb.DocType("HD Ticket")
        owner = []
        if self.row.contact:
            owner.append(ticket.contact == self.row.contact)
        if self.row.contact_email:
            owner.append(ticket.raised_by == self.row.contact_email)
        condition = owner[0] if len(owner) == 1 else owner[0] | owner[1]
        return (
            frappe.qb.from_(ticket)
            .select(ticket.name, ticket.subject, ticket.status)
            .where(condition)
            .where(ticket.status_category != "Resolved")
            .orderby(ticket.modified, order=frappe.qb.desc)
            .limit(MAX_OPEN_TICKETS)
            .run(as_dict=True)
        )

    # --- tickets ---

    def summarise(self, messages: list[dict]) -> tuple[str, str]:
        """(subject, summary) for a hand-made ticket: the AI's when it can, else the first message."""
        if is_ai_configured() and messages:
            try:
                result = call_haiku(
                    SUMMARY_SYSTEM_PROMPT,
                    "\n\n".join(transcript_lines(messages)),
                    job="summary",
                )
                response = result.get("response")
                if isinstance(response, dict) and not response.get("parse_error"):
                    subject = one_line(response.get("ticket_subject"))
                    summary = html_to_text(str(response.get("ticket_summary") or ""))
                    if subject:
                        return subject, summary
            except Exception:  # noqa: BLE001 - the transcript alone still makes a ticket
                frappe.log_error(
                    title=_(
                        "TBO Chat ticket summary failed for conversation {0}"
                    ).format(self.conversation_id),
                    message=frappe.get_traceback(),
                )
        return self.fallback_subject(messages), ""

    def fallback_subject(self, messages: list[dict]) -> str:
        for message in messages:
            if message_type_of(message) == "incoming":
                text = one_line(message_text(message))
                if text:
                    return truncate(text, 100)
        return _("Chat with {0}").format(self.row.contact_name or _("a customer"))

    def create_ticket(self, subject: str, summary: str, messages: list[dict]) -> str:
        """A ticket from this chat, linked to it; the caller holds the row lock."""
        ticket = frappe.get_doc(
            {
                "doctype": "HD Ticket",
                "subject": truncate(one_line(subject), MAX_SUBJECT_CHARS - 2),
                "description": self.ticket_description(summary, messages),
                "raised_by": self.sender_address(),
                "contact": self.row.contact or None,
                "customer": self.row.hd_customer or None,
            }
        )
        ticket.insert(ignore_permissions=True)
        self.attribute_opening_message(ticket.name)
        synced = max(
            [cint(m.get("id")) for m in messages]
            + [cint(self.row.last_synced_message_id)]
        )
        self.set_values(
            {"hd_ticket": str(ticket.name), "last_synced_message_id": synced}
        )
        return ticket.name

    # --- the Messages section: a ticket for every conversation (docs/messages.md) ---

    def in_support(self) -> bool:
        """The chat's ticket is a Support one: raised from the chat or moved to Support."""
        return bool(self.row.hd_ticket) and not chat_messages.in_messages(
            self.row.hd_ticket
        )

    def open_messages_ticket(self, message: dict) -> str:
        """The Messages ticket for this customer message: the open one; a resolved one reopened
        within the reopen window; or else a new one (a new topic, a new ticket)."""
        self.lock()
        name = self.row.hd_ticket
        ticket = frappe.get_doc("HD Ticket", name) if name else None
        if ticket and ticket.status_category != "Resolved":
            if ticket.status == "Replied":
                # the customer answered us: the ticket waits on us again
                ticket.status = "Open"
                ticket.save(ignore_permissions=True)
        elif ticket and self.may_reopen(ticket):
            ticket.status = "Open"
            ticket.save(ignore_permissions=True)
        else:
            name = self.create_messages_ticket(message)
        frappe.db.set_value(
            chat_messages.MESSAGE,
            {"chatwoot_message_id": cint(message.get("id"))},
            "hd_ticket",
            str(name),
            update_modified=False,
        )
        self.note_ad(str(name), message)
        return str(name)

    def note_ad(self, ticket: str, message: dict):
        """The ad the customer came from, on the ticket (phase 36.3: WhatsApp's referral)."""
        ad = chat_messages.ad_text(
            (message.get("content_attributes") or {}).get("referral")
        )
        if ad:
            frappe.get_doc(
                {
                    "doctype": "HD Ticket Comment",
                    "reference_ticket": ticket,
                    "content": f"<p>{escape_html(ad)}</p>",
                    "commented_by": "Administrator",
                }
            ).insert(ignore_permissions=True)

    def may_reopen(self, ticket) -> bool:
        """A Resolved ticket within the reopen window; a Closed one never reopens."""
        if ticket.status == CLOSED:
            return False
        hours = cint(self.settings.get("reopen_hours") or 24)
        resolved = get_datetime(ticket.resolution_date or ticket.modified)
        return now_datetime() <= add_to_date(resolved, hours=hours)

    def create_messages_ticket(self, message: dict) -> str:
        """A ticket in the Messages section for this conversation, on its front-desk team. It sends
        no email and starts no Copilot run, triage or coordinators' notice (their hooks skip the
        Messages section)."""
        text = message_text(message)
        first_line = next(
            (line.strip() for line in text.splitlines() if line.strip()), ""
        )
        channel = CHANNEL_LABELS.get(self.row.channel or "", _("Chat"))
        subject = first_line or _("{0} chat with {1}").format(
            channel, self.row.contact_name or _("a customer")
        )
        ticket = frappe.get_doc(
            {
                "doctype": "HD Ticket",
                "subject": truncate(one_line(subject), MAX_SUBJECT_CHARS - 2),
                "description": text_to_html(text) if text else "<p></p>",
                "raised_by": self.sender_address(),
                "contact": self.row.contact or None,
                "customer": self.row.hd_customer or None,
                "agent_group": self.settings.get("messages_team") or None,
                "custom_section": chat_messages.MESSAGES,
                "custom_came_in_by": chat_messages.came_in_by(self.row.channel),
            }
        )
        # the reply goes in the chat, never by email
        ticket.flags.skip_acknowledgement = True
        ticket.flags.no_copilot_run = True
        ticket.insert(ignore_permissions=True)
        self.attribute_opening_message(ticket.name)
        self.set_values(
            {
                "hd_ticket": str(ticket.name),
                "last_synced_message_id": cint(message.get("id")),
            }
        )
        return str(ticket.name)

    def note_on_ticket(self, subject: str | None, summary: str | None):
        """The AI's subject and summary on the Messages ticket, for the person who takes over."""
        name = self.row.hd_ticket
        if subject:
            frappe.db.set_value(
                "HD Ticket",
                name,
                "subject",
                truncate(one_line(subject), MAX_SUBJECT_CHARS - 2),
            )
        if summary:
            frappe.get_doc(
                {
                    "doctype": "HD Ticket Comment",
                    "reference_ticket": name,
                    "content": text_to_html(summary),
                    "commented_by": "Administrator",
                }
            ).insert(ignore_permissions=True)

    def ticket_description(self, summary: str, messages: list[dict]) -> str:
        parts = []
        if summary:
            parts.append(text_to_html(summary))
        transcript = "\n\n".join(transcript_lines(messages, bot_role="TBO AI"))
        if len(transcript) > MAX_DESCRIPTION_TRANSCRIPT_CHARS:
            transcript = "…" + transcript[-MAX_DESCRIPTION_TRANSCRIPT_CHARS:]
        if transcript:
            parts.append(f"<p><strong>{escape_html(_('Chat transcript'))}</strong></p>")
            parts.append(text_to_html(transcript))
        channel = CHANNEL_LABELS.get(self.row.channel or "", self.row.channel or "")
        if channels.is_direct(self.row):
            # no TBO Chat page to link to: the chat is in Messages
            note = escape_html(_("Raised from a chat in Messages"))
        else:
            origin = _("Raised from TBO Chat conversation #{0}").format(
                self.conversation_id
            )
            link = f"{self.settings.base_url}/app/accounts/{cint(self.settings.account_id)}/conversations/{self.conversation_id}"
            note = f'<a href="{escape_html(link)}">{escape_html(origin)}</a>'
        if channel:
            note += f" ({escape_html(channel)})"
        if not self.row.identity_verified:
            note += ". " + escape_html(
                _(
                    "The customer's email or phone was typed in the chat and isn't verified."
                )
            )
        parts.append(f"<p>{note}</p>")
        return "".join(parts)

    def attribute_opening_message(self, ticket: str):
        """HD Ticket records its description as a message from the session user (Administrator here); it is the customer's."""
        communication = frappe.qb.DocType("Communication")
        query = (
            frappe.qb.update(communication)
            .set(communication.sender, self.sender_address())
            .set(communication.communication_medium, "Chat")
            .where(communication.reference_doctype == "HD Ticket")
            .where(communication.reference_name == ticket)
            .where(communication.sent_or_received == "Received")
        )
        if self.row.contact_name:
            query = query.set(communication.sender_full_name, self.row.contact_name)
        query.run()

    def sender_address(self) -> str:
        return (
            self.row.contact_email
            or f"chat-{self.conversation_id}@{CHAT_PLACEHOLDER_DOMAIN}"
        )

    # --- messages from TBO Support ---

    def post_agent_reply(
        self,
        content: str,
        author: str | None = None,
        sender_type: str = "Staff",
        email_text: str | None = None,
    ) -> bool:
        """`email_text`: what an automatic message says instead when it can only go by email.
        True when it went into the chat; `last_outcome` says what happened either way."""
        self.last_outcome = ""
        text = html_to_chat_text(content)
        if not text:
            return False
        person = sender_type == "Staff"
        if self.window_closed() and not (person and self.people_may_reply()):
            return self.deliver_after_window(text, author, sender_type, email_text)
        self.person_replying = person
        try:
            posted = self.sender.send_text(self, text)
        finally:
            self.person_replying = False
        if posted is None:
            return False
        self.keep_posted(posted, author, sender_type)
        self.last_outcome = "posted"
        return True

    def announce_resolution(self):
        # a Messages ticket (a sale, a job, a question) closes without "This has been resolved";
        # a mail thread too: nothing goes out by mail by itself (phase 44)
        if not chat_messages.in_messages(
            self.row.hd_ticket
        ) and not mail_channel.is_mail(self.row):
            if ai_receptionist.asks_if_fixed(self):
                # a Meta chat: "Is it fixed? Reply YES or NO"; the answer closes or reopens it
                ai_receptionist.ask_if_fixed(self)
            else:
                self.post_agent_reply(resolved_text(), sender_type="System")
        self.sender.set_status(self, "resolved")
        self.set_values({"status": "Resolved"})

    # --- after the 24-hour window (WhatsApp, Instagram, Facebook; docs/messages.md) ---

    def window_closed(self) -> bool:
        """Known only with the Messages section on, which tracks the customer's last message."""
        closes = self.row.get("window_closes_at")
        return (
            chat_messages.enabled(self.settings)
            and (self.row.channel or "") in chat_messages.WINDOW_CHANNELS
            and bool(closes)
            and get_datetime(closes) <= now_datetime()
        )

    def people_may_reply(self) -> bool:
        """After the 24 hours, a person may still reply on Messenger and Instagram straight from
        Meta for 7 days, with the Human Agent tag (phase 36.4; chat_messages.people_until)."""
        until = chat_messages.people_until(self.row)
        return bool(until) and get_datetime(until) > now_datetime()

    def deliver_after_window(
        self,
        text: str,
        author: str | None,
        sender_type: str,
        email_text: str | None = None,
    ):
        """Free text can't go any more: on WhatsApp the ticket update template carries it; else an
        automatic update goes by email when the customer has an address; else the ticket says it
        was not delivered, so a person can reply another way."""
        template = self.update_template()
        if template:
            values = [
                whatsapp_outreach.clean_value(
                    (self.row.contact_name or "").split(" ")[0]
                )
                or _("there"),
                whatsapp_outreach.clean_value(text),
            ]
            content = whatsapp_outreach.render(template, values)
            posted = self.sender.send_template(
                self,
                content,
                {
                    "name": template.template_name,
                    "category": "UTILITY",
                    "language": template.language,
                    "processed_params": {"1": values[0], "2": values[1]},
                },
            )
            if posted:
                if isinstance(posted, dict) and chat_messages.enabled(self.settings):
                    chat_messages.keep(
                        self,
                        {"content": content, "message_type": "outgoing", **posted},
                        author=author,
                        sender_type=sender_type,
                        kind="Template",
                    )
                self.last_outcome = "template"
                return True
        if sender_type == "System" and ai_receptionist.email_update(
            self, email_text or text
        ):
            self.last_outcome = "emailed"
            return False
        self.note_undelivered(text)
        self.last_outcome = "noted"
        return False

    def update_template(self):
        """The ticket update template, on WhatsApp only: in use and with its two blanks."""
        name = self.settings.get("ticket_update_template")
        if not name or self.row.channel != "Channel::Whatsapp":
            return None
        template = whatsapp_outreach.find_template(name, self.settings)
        return (
            template
            if template and whatsapp_outreach.blanks_of(template) == 2
            else None
        )

    def note_undelivered(self, text: str):
        """A note on the ticket: what could not reach the customer, and why."""
        if not self.row.hd_ticket:
            return
        channel = CHANNEL_LABELS.get(self.row.channel or "", self.row.channel or "")
        if self.row.channel == "Channel::Whatsapp":
            why = _(
                "the 24-hour window closed and no ticket update template is set (Settings → TBO Chat)"
            )
        elif not channels.is_direct(self.row):
            why = _(
                "the 24-hour window closed; reply by email, or from TBO Chat within 7 days"
            )
        elif self.people_may_reply():
            # an automatic message: only a person's reply may use the Human Agent tag
            why = _(
                "the 24-hour window closed; a person may still reply here or in Messages until {0}"
            ).format(format_datetime(chat_messages.people_until(self.row)))
        else:
            why = _("the 24-hour window closed; reply by email")
        # Instagram and Facebook allow nothing automatic after the window (docs/messages.md)
        heading = (
            ""
            if self.row.channel == "Channel::Whatsapp"
            else "<p><strong>{}</strong></p>".format(
                escape_html(_("Chat window closed. Update by email."))
            )
        )
        content = heading + "<p><strong>{}</strong> {}</p>{}".format(
            escape_html(_("Not delivered on {0}:").format(channel)),
            escape_html(why),
            text_to_html(text),
        )
        if frappe.db.exists(
            "HD Ticket Comment",
            {"reference_ticket": self.row.hd_ticket, "content": content},
        ):
            # said once already (a stage tried again): never the same note twice
            return
        frappe.get_doc(
            {
                "doctype": "HD Ticket Comment",
                "reference_ticket": self.row.hd_ticket,
                "content": content,
                "commented_by": "Administrator",
            }
        ).insert(ignore_permissions=True)

    def keep_posted(self, posted, author: str | None, sender_type: str):
        """The Messages section: what TBO Support just posted, with who sent it; the webhook's
        copy of the same message arrives later and keeps this sender."""
        if posted and isinstance(posted, dict) and chat_messages.enabled(self.settings):
            chat_messages.keep(self, posted, author=author, sender_type=sender_type)

    def fetch_messages(self) -> list[dict]:
        """The latest messages, oldest first; empty when Chatwoot can't be reached."""
        messages = [m for m in self.sender.history(self) if isinstance(m, dict)]
        if not channels.is_direct(self.row):
            # a direct chat's kept messages come in the order they were sent already
            messages.sort(key=lambda m: cint(m.get("id")))
        return messages[-MAX_TRANSCRIPT_MESSAGES:]


class ContactMatcher:
    """Finds the TBO Support contact and customer behind a chat's email or phone."""

    def __init__(self, email: str | None, phone: str | None):
        self.email = (email or "").strip().lower()
        self.phone = (phone or "").strip()

    def has_details(self) -> bool:
        return bool(self.email or self.national_number())

    def find_contact(self) -> str | None:
        return self.contact_by_email() or self.contact_by_phone()

    def contact_by_email(self) -> str | None:
        if not self.email:
            return None
        contact = frappe.db.get_value("Contact", {"email_id": self.email})
        if contact:
            return contact
        return frappe.db.get_value(
            "Contact Email",
            {"email_id": self.email, "parenttype": "Contact"},
            "parent",
        )

    def contact_by_phone(self) -> str | None:
        """Compares national numbers, so +971 50 123 4567 matches a stored 050-1234567."""
        number = self.national_number()
        if not number:
            return None
        pattern = f"%{number}"
        contact = frappe.qb.DocType("Contact")
        rows = (
            frappe.qb.from_(contact)
            .select(contact.name)
            .where(
                normalized_phone(contact.mobile_no).like(pattern)
                | normalized_phone(contact.phone).like(pattern)
            )
            .orderby(contact.modified, order=frappe.qb.desc)
            .limit(1)
            .run(pluck="name")
        )
        if rows:
            return rows[0]
        phone = frappe.qb.DocType("Contact Phone")
        rows = (
            frappe.qb.from_(phone)
            .select(phone.parent)
            .where(phone.parenttype == "Contact")
            .where(normalized_phone(phone.phone).like(pattern))
            .limit(1)
            .run(pluck="parent")
        )
        return rows[0] if rows else None

    def national_number(self) -> str:
        """The number without country code or trunk zero; empty when too short to match safely."""
        if not self.phone:
            return ""
        digits = re.sub(r"\D", "", self.phone)
        try:
            parsed = phonenumbers.parse(
                self.phone if self.phone.startswith("+") else f"+{digits}", None
            )
            digits = str(parsed.national_number)
        except phonenumbers.NumberParseException:
            digits = digits.lstrip("0")
        return digits if len(digits) >= MIN_PHONE_DIGITS else ""

    def find_customer(self, contact: str | None) -> str | None:
        """The contact's customer when it has exactly one, else a customer with this email or phone."""
        if contact:
            customers = get_customers(contact=contact)
            if len(customers) == 1:
                return customers[0]
            if customers:
                return None
        if self.email:
            customer = frappe.db.get_value("HD Customer", {"email_id": self.email})
            if customer:
                return customer
        number = self.national_number()
        if number:
            customer = frappe.qb.DocType("HD Customer")
            rows = (
                frappe.qb.from_(customer)
                .select(customer.name)
                .where(normalized_phone(customer.mobile_no).like(f"%{number}"))
                .limit(1)
                .run(pluck="name")
            )
            if rows:
                return rows[0]
        return None

    def create_contact(self, name: str | None, customer: str | None) -> str:
        contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": (name or self.email or self.phone or _("Chat contact"))[
                    :140
                ],
            }
        )
        if self.email:
            contact.append("email_ids", {"email_id": self.email, "is_primary": 1})
        if self.phone:
            contact.append(
                "phone_nos", {"phone": self.phone, "is_primary_mobile_no": 1}
            )
        contact.insert(ignore_permissions=True)
        if customer:
            doc = frappe.get_doc("HD Customer", customer)
            doc.append("contacts", {"contact_name": contact.name})
            doc.save(ignore_permissions=True)
        return contact.name


class ChatwootClient:
    """Chatwoot's REST API. Every failure is logged and answered with None, never raised."""

    def __init__(self, settings):
        self.root = (settings.base_url or "").rstrip("/")
        self.base = f"{self.root}/api/v1/accounts/{cint(settings.account_id)}"
        self.user_token = settings.get_password(
            "api_access_token", raise_exception=False
        )
        self.bot_token = settings.get_password(
            "bot_access_token", raise_exception=False
        )
        # the Platform App's token, for TBO Chat sign-in (helpdesk.chatwoot_sso)
        self.platform_token = settings.get_password(
            "platform_api_token", raise_exception=False
        )

    def get_inbox(self, inbox_id: int):
        return self.request("GET", f"/inboxes/{inbox_id}")

    def list_inboxes(self):
        """The account's inboxes: {"payload": [{id, name, channel_type, ...}]}."""
        return self.request("GET", "/inboxes")

    def search_contacts(self, query: str):
        return self.request("GET", f"/contacts/search?q={quote(query)}")

    def create_contact(self, inbox_id: int, name: str, phone: str):
        return self.request(
            "POST",
            "/contacts",
            {"inbox_id": inbox_id, "name": name, "phone_number": phone},
        )

    def create_conversation(self, inbox_id: int, contact_id: int):
        return self.request(
            "POST", "/conversations", {"inbox_id": inbox_id, "contact_id": contact_id}
        )

    def post_template(self, conversation_id: int, content: str, template: dict):
        """A WhatsApp template message: `content` is its text with the blanks filled in,
        `template` is {name, language, category, processed_params}."""
        return self.request(
            "POST",
            f"/conversations/{conversation_id}/messages",
            {
                "content": content,
                "message_type": "outgoing",
                "private": False,
                "template_params": template,
            },
        )

    def get_messages(self, conversation_id: int, before: int | None = None):
        """The latest 20 messages, oldest first; with `before`, the 20 before that message."""
        path = f"/conversations/{conversation_id}/messages"
        if before:
            path += f"?before={cint(before)}"
        return self.request("GET", path)

    # --- the copy of Chatwoot's history (phase 36.6, helpdesk.chatwoot_history): reads only ---

    def list_conversations(self, page: int):
        """One page (25) of every conversation of the account, oldest first:
        {"data": {"payload": [...]}}."""
        return self.request(
            "GET",
            "/conversations?status=all&assignee_type=all&sort_by=created_at_asc"
            f"&page={cint(page)}",
        )

    def get_contact(self, contact_id: int):
        """The contact with its inboxes and their source ids (the customer's id on each)."""
        return self.request("GET", f"/contacts/{cint(contact_id)}")

    def post_message(
        self,
        conversation_id: int,
        content: str,
        private: bool = False,
        as_bot: bool = False,
    ):
        return self.request(
            "POST",
            f"/conversations/{conversation_id}/messages",
            {
                "content": content,
                "message_type": "outgoing",
                "private": private,
                "content_type": "text",
            },
            as_bot=as_bot,
        )

    def post_files(
        self,
        conversation_id: int,
        content: str,
        files: list[tuple[str, bytes, str]],
        private: bool = False,
    ):
        """A message with files, as a person: `files` are (name, content, MIME type). Chatwoot takes
        them as a multipart form, under attachments[]."""
        path = f"/conversations/{conversation_id}/messages"
        return self.send(
            "POST",
            self.base + path,
            path,
            self.user_token,
            None,
            form={
                "content": content,
                "message_type": "outgoing",
                "private": "true" if private else "false",
            },
            files=[("attachments[]", file) for file in files],
        )

    def toggle_status(self, conversation_id: int, status: str, as_bot: bool = False):
        return self.request(
            "POST",
            f"/conversations/{conversation_id}/toggle_status",
            {"status": status},
            as_bot=as_bot,
        )

    def assign_team(self, conversation_id: int, team_id: int, as_bot: bool = False):
        return self.request(
            "POST",
            f"/conversations/{conversation_id}/assignments",
            {"team_id": team_id},
            as_bot=as_bot,
        )

    def set_labels(self, conversation_id: int, labels: list[str]):
        """Chatwoot replaces the conversation's labels with this list."""
        return self.request(
            "POST", f"/conversations/{conversation_id}/labels", {"labels": labels}
        )

    def request(
        self, method: str, path: str, body: dict | None = None, as_bot: bool = False
    ):
        # the bot may only post, toggle and assign; everything else goes through the bridge user
        token = (self.bot_token if as_bot else None) or self.user_token
        return self.send(method, self.base + path, path, token, body)

    def platform_request(self, method: str, path: str, body: dict | None = None):
        """Chatwoot's Platform API (/platform/api/v1), with the Platform App's token."""
        return self.send(
            method,
            f"{self.root}/platform/api/v1{path}",
            f"/platform/api/v1{path}",
            self.platform_token,
            body,
        )

    def send(
        self,
        method: str,
        url: str,
        path: str,
        token: str | None,
        body,
        form: dict | None = None,
        files: list | None = None,
    ):
        # only `path` is logged: never a token, a request body or a successful answer
        if not token:
            frappe.log_error(
                title=_("TBO Chat request skipped"),
                message=f"{method} {path}: no access token in {SETTINGS}",
            )
            return None
        # a multipart form (files) goes as data + files; everything else as JSON
        payload = {"data": form, "files": files} if files else {"json": body}
        try:
            response = requests.request(
                method,
                url,
                # dashes, not underscores: proxies such as Caddy/nginx drop
                # underscore header names, and Chatwoot reads both spellings
                headers={"Api-Access-Token": token, "Accept": "application/json"},
                timeout=REQUEST_TIMEOUT if not files else FILE_TIMEOUT,
                **payload,
            )
        except requests.RequestException:
            frappe.log_error(
                title=_("TBO Chat request failed"),
                message=f"{method} {path}\n{frappe.get_traceback()}",
            )
            return None
        if response.status_code >= 400:
            frappe.log_error(
                title=_("TBO Chat request failed"),
                message=f"{method} {path}: HTTP {response.status_code}\n{(response.text or '')[:1000]}",
            )
            return None
        try:
            return response.json()
        except ValueError:
            return {}


# --- hooks from TBO Support ---


def on_communication_insert(doc, method=None):
    """Communication after_insert: an agent's reply on a chat ticket goes to the chat too."""
    try:
        if (
            doc.reference_doctype != "HD Ticket"
            or doc.sent_or_received != "Sent"
            or doc.communication_type != "Communication"
            or doc.flags.from_chatwoot
            or not is_enabled()
        ):
            return
        chat = frappe.db.get_value(
            CONVERSATION,
            {"hd_ticket": str(doc.reference_name)},
            ["name", "connection"],
            as_dict=True,
        )
        if not chat or mail_channel.is_mail(chat):
            # a mail thread's reply went out as a mail already (phase 44)
            return
        frappe.enqueue(
            "helpdesk.chatwoot_bridge.post_agent_reply",
            queue=chat_messages.job_queue(),
            communication=doc.name,
            enqueue_after_commit=True,
            now=frappe.flags.in_test,
        )
    except Exception:  # noqa: BLE001 - the agent's reply must go through whatever happens here
        frappe.log_error(
            title=_("TBO Chat reply not queued"), message=frappe.get_traceback()
        )


def on_ticket_update(doc, method=None):
    """HD Ticket on_update: a chat ticket that becomes resolved tells the chat and resolves it."""
    try:
        before = doc.get_doc_before_save()
        if (
            not before
            or doc.status_category != "Resolved"
            or before.status_category == "Resolved"
            or not is_enabled()
        ):
            return
        conversation = frappe.db.get_value(
            # ticket names are numbers; a string keeps the lookup on the index
            CONVERSATION,
            {"hd_ticket": str(doc.name), "status": ("!=", "Resolved")},
        )
        if conversation:
            frappe.enqueue(
                "helpdesk.chatwoot_bridge.announce_resolution",
                queue=chat_messages.job_queue(),
                conversation=conversation,
                enqueue_after_commit=True,
                now=frappe.flags.in_test,
            )
    except Exception:  # noqa: BLE001 - resolving the ticket must not fail over the chat
        frappe.log_error(
            title=_("TBO Chat resolution not queued"), message=frappe.get_traceback()
        )


def post_agent_reply(communication: str):
    """Background job: post an agent's ticket reply into the linked chat."""
    row = frappe.db.get_value(
        "Communication",
        communication,
        ["reference_name", "content", "sender"],
        as_dict=True,
    )
    if not row:
        return
    conversation = ChatConversation.for_ticket(row.reference_name)
    if conversation:
        author = frappe.db.get_value("User", {"name": row.sender, "enabled": 1})
        conversation.post_agent_reply(row.content, author=author or None)


def announce_resolution(conversation: str):
    """Background job: tell the chat its ticket is resolved and resolve the conversation."""
    ChatConversation(
        frappe.get_doc(CONVERSATION, conversation), frappe.get_single(SETTINGS)
    ).announce_resolution()


def is_enabled() -> bool:
    return bool(frappe.db.get_single_value(SETTINGS, "enabled"))


# --- text ---


def remove_unknown_urls(text: str, articles: list[dict]) -> str:
    """The customer reads this unreviewed, so only the article URLs we gave the model survive (and
    a company knowledge item's links and file, its `urls`)."""
    allowed = [
        url for a in articles for url in (a.get("url"), *(a.get("urls") or ())) if url
    ]

    def keep(match):
        url = match.group(0).rstrip(".,;:!?")
        if any(url == a or url.startswith(a + "#") for a in allowed):
            return match.group(0)
        return ""

    text = URL_PATTERN.sub(keep, text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def transcript_lines(
    messages: list[dict], bot_role: str = "You (assistant)"
) -> list[str]:
    """The chat as [role] blocks; the AI prompt calls the bot "you", a ticket names it."""
    lines = []
    for message in messages:
        kind = message_type_of(message)
        if kind not in ("incoming", "outgoing") or message.get("private"):
            continue
        text = truncate(
            message_text(message),
            MAX_MEDIA_MESSAGE_CHARS
            if message.get("attachments")
            else MAX_MESSAGE_CHARS,
        )
        if not text:
            continue
        if kind == "incoming":
            role = "Customer"
        elif sender_type_of(message) == "agent_bot":
            role = bot_role
        else:
            role = "Agent"
        lines.append(f"[{role}]\n{text}")
    return lines


def message_text(message: dict) -> str:
    """A chat message as the AI reads it: its text and its attachments, with what was heard in its
    voice notes and read in its pictures and files, and our post it shared (phase 35)."""
    return inbox_media.text_for_ai(message)


def message_html(message: dict) -> str:
    """A chat message as ticket HTML, attachments as links (Chatwoot serves them)."""
    parts = [text_to_html(html_to_text(str(message.get("content") or "")))]
    for attachment in message.get("attachments") or []:
        url = str((attachment or {}).get("data_url") or "")
        if url.startswith(("https://", "http://")):
            label = _("Attachment ({0})").format(attachment.get("file_type") or "file")
            parts.append(
                f'<p><a href="{escape_html(url)}">{escape_html(label)}</a></p>'
            )
    return "".join(parts) or "<p></p>"


def html_to_chat_text(content: str | None) -> str:
    """An agent's HTML reply as chat text, links kept as Markdown (Chatwoot renders it)."""

    def as_markdown(match):
        url = html.unescape(match.group(1)).strip()
        label = html.unescape(strip_html(match.group(2))).strip()
        if not url.startswith(("https://", "http://", "mailto:")):
            return label
        return url if not label or label == url else f"[{label}]({url})"

    return html_to_text(LINK_PATTERN.sub(as_markdown, content or ""))


def normalize_labels(labels) -> list[str]:
    return [str(label).strip().lower() for label in labels or [] if str(label).strip()]


def one_line(value) -> str:
    return " ".join(str(value or "").split())


def normalized_phone(field):
    """`field` with the usual separators removed, for comparing phone numbers in SQL."""
    for separator in (" ", "-", "(", ")", "+", "."):
        field = Replace(field, separator, "")
    return field
