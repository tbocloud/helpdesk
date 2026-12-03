# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""TBO Chat's AI receptionist (TBO Copilot phase 32; docs/messages.md, step 7).

The AI that answers TBO Chat (WhatsApp, Instagram, Facebook and the website chat) is its own AI
job, `inbox_reply`, with its own model, fallback, usage, cost and errors on the AI models page.
The customers' ERP chats keep the job `chat`. Around it, checks in code, not only in the prompt:

- it never writes after a chat's 24-hour window has closed (WhatsApp, Instagram, Facebook);
- a limit per contact (a minute and a day) and a monthly cap for the job: past either, a person
  takes the chat without an AI message;
- on a chat moved to Support it says one last line, then never writes in that chat again;
- a Support ticket from a Meta chat asks "Is it fixed? Reply YES or NO" when resolved: YES closes
  it, NO reopens it with a note;
- after the window, Instagram and Facebook get no automatic message: the update goes by email
  when there is an address (the AI asks for one when the chat moves to Support), else the
  ticket says so.
"""

import re

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import (
    add_months,
    add_to_date,
    cint,
    escape_html,
    get_datetime,
    getdate,
    now_datetime,
    nowdate,
    validate_email_address,
)

from helpdesk import chat_messages
from helpdesk.consts import CHAT_PLACEHOLDER_DOMAIN

JOB = "inbox_reply"
CONVERSATION = "HD Chat Conversation"
TICKET = "HD Ticket"
USAGE_LOG = "HDS AI Usage Log"
# the settings' limits (HD Chatwoot Settings → AI receptionist); blank or 0 means the default
DEFAULTS = {
    "ai_contact_per_minute": 5,
    "ai_contact_per_day": 30,
    "ai_month_cap": 3000,
}
RATE_KEY = "ai-receptionist-rate:"
MONTH_KEY = "ai-receptionist-month-answers"
MONTH_SECONDS = 60
# the month's answers taken so far, counted atomically before each AI call (`reserve_month_answer`)
MONTH_TAKEN_KEY = "ai-receptionist-month-taken:"
MONTH_TAKEN_SECONDS = 40 * 86400
CAP_TOLD_KEY = "ai-receptionist-cap-told:"
CACHE_KEYS = (RATE_KEY, MONTH_KEY, MONTH_TAKEN_KEY, CAP_TOLD_KEY)
# an answer takes up to a few minutes: a window that closes sooner counts as closed already
ANSWER_MARGIN_MINUTES = 10
# Meta allows no automatic message after their window, and their contacts come without an email
EMAIL_CHANNELS = ("Channel::Instagram", "Channel::FacebookPage")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
YES_WORDS = ("yes", "y", "yeah", "yep", "yup", "yess", "fixed", "نعم")
NO_WORDS = ("no", "n", "nope", "not", "nah", "لا")
# a yes with any of these is no answer ("Fixed? No, it still fails."): the ordinary reply path
# reopens the ticket; "t" is what is left of "isn't" or "doesn't" once the punctuation goes
DOUBT_WORDS = frozenset(NO_WORDS) | {
    "never",
    "t",
    "still",
    "but",
    "again",
    "fail",
    "fails",
    "failed",
    "failing",
    "broken",
}


# --- when the AI may write ------------------------------------------------------------------------


def window_open(
    conversation, message: dict | None = None, margin_minutes: int = 0
) -> bool:
    """Whether the chat's 24-hour window (WhatsApp, Instagram, Facebook) is still open, with
    `margin_minutes` to spare; a channel without a window is always open. The window runs from
    the customer's last message: `message` (the one being answered), or the last one the Messages
    section kept. When neither is known, the window counts as closed."""
    row = conversation.row
    if (row.channel or "") not in chat_messages.WINDOW_CHANNELS:
        return True
    closes = []
    if row.get("window_closes_at") and chat_messages.enabled(conversation.settings):
        closes.append(get_datetime(row.window_closes_at))
    # a message without a readable time says nothing about the window
    moment = chat_messages.parse_sent_at(message) if message else None
    if moment:
        closes.append(add_to_date(moment, hours=chat_messages.WINDOW_HOURS))
    return bool(closes) and max(closes) > add_to_date(
        now_datetime(), minutes=margin_minutes
    )


def stopped(conversation) -> bool:
    """The chat moved to Support: the AI said its last line there."""
    return bool(cint(conversation.row.get("ai_stopped")))


def may_answer(conversation, message: dict) -> bool:
    """Before the AI starts on a customer's message: not stopped, and the window stays open long
    enough for the answer."""
    return not stopped(conversation) and window_open(
        conversation, message, ANSWER_MARGIN_MINUTES
    )


def may_write(conversation, message: dict | None = None) -> bool:
    """Checked at the moment the AI posts anything."""
    return not stopped(conversation) and window_open(conversation, message)


# --- the limits -----------------------------------------------------------------------------------


def limit(settings, field: str) -> int:
    return cint(settings.get(field)) or DEFAULTS[field]


def within_limits(settings, row) -> bool:
    """The monthly cap for the job, then the contact's own limit. Each answer counts once: True
    takes one of the month's answers (`reserve_month_answer`), which the caller gives back with
    `release_month_answer` when the AI then gives no answer."""
    if not reserve_month_answer(settings):
        return False
    if within_contact_limit(settings, row):
        return True
    release_month_answer()
    return False


def contact_key(row) -> str:
    """One contact on every channel when TBO Support knows them; else their Chatwoot contact."""
    if row.get("contact"):
        return f"contact:{row.contact}"
    if cint(row.get("chatwoot_contact_id")):
        return f"chatwoot:{cint(row.chatwoot_contact_id)}"
    return f"conversation:{cint(row.conversation_id)}"


def within_contact_limit(settings, row) -> bool:
    """AI answers a minute and a day per contact, as the ERP chat's `_rate_ok` counts its
    messages; a contact who writes from many chats or numbers still counts as one."""
    cache = frappe.cache()
    who = contact_key(row)
    for window, field in (
        (60, "ai_contact_per_minute"),
        (86400, "ai_contact_per_day"),
    ):
        key = cache.make_key(f"{RATE_KEY}{who}:{window}")
        cache.set(
            key, 0, ex=window, nx=True
        )  # the site's own key (make_key) - nosemgrep
        if cache.incr(key) > limit(settings, field):
            return False
    return True


def _this_month() -> str:
    return nowdate()[:7]


def month_answers(month: str | None = None) -> int:
    """The job's answers in `month` ("2026-12"; this month by default), from the AI usage log,
    counted again at most every minute. Each month has its own cached count, so the count of the
    month before never starts the next one."""
    month = month or _this_month()
    cache = frappe.cache()
    key = f"{MONTH_KEY}:{month}"
    # with an expiry: never kept in this process's own cache
    cached = cache.get_value(key, expires=True)
    if cached is not None:
        return cint(cached)
    first = getdate(f"{month}-01")
    log = frappe.qb.DocType(USAGE_LOG)
    count = cint(
        (
            frappe.qb.from_(log)
            .select(Count(log.name))
            .where(log.job == JOB)
            .where(log.status == "Success")
            .where(log.creation >= first)
            .where(log.creation < add_months(first, 1))
        ).run()[0][0]
    )
    cache.set_value(key, count, expires_in_sec=MONTH_SECONDS)
    return count


def _month_taken_name(month: str | None = None) -> str:
    return f"{MONTH_TAKEN_KEY}{month or _this_month()}"


def reserve_month_answer(settings) -> bool:
    """Take one of the month's answers before the AI is asked, atomically (Redis INCR), so two
    chats at the last place can't both pass. The count starts from the usage log (`month_answers`)
    when the month's key is new or Redis lost it."""
    cap = limit(settings, "ai_month_cap")
    cache = frappe.cache()
    # one month for both: the key and the count that starts it
    month = _this_month()
    key = cache.make_key(_month_taken_name(month))
    cache.set(
        key, month_answers(month), ex=MONTH_TAKEN_SECONDS, nx=True
    )  # the site's own key (make_key) - nosemgrep
    if cache.incr(key) <= cap:
        return True
    cache.decr(key)
    _tell_cap_reached(cap)
    return False


def release_month_answer():
    """An answer taken for an AI call that gave none goes back to the month."""
    cache = frappe.cache()
    name = _month_taken_name()
    # exists() adds the site's prefix itself; decr() takes the full key
    if cache.exists(name):
        cache.decr(cache.make_key(name))


def _tell_cap_reached(cap: int):
    told = f"{CAP_TOLD_KEY}{nowdate()[:7]}"
    if not frappe.cache().get_value(told, expires=True):
        frappe.cache().set_value(told, 1, expires_in_sec=40 * 86400)
        frappe.log_error(
            title=_("TBO Chat's AI receptionist reached its monthly cap"),
            message=_(
                "{0} AI answers this month. Until next month, or until the cap is raised in HD Chatwoot Settings → AI receptionist, new chats go to a person without an AI message."
            ).format(cap),
        )


# --- Move to Support ------------------------------------------------------------------------------


def support_line(conversation, ticket: str) -> str:
    customer = frappe.db.get_value(TICKET, ticket, "customer")
    if customer and customer != (conversation.settings.get("default_customer") or None):
        return _(
            "Our support team for {0} has this now and will update you here."
        ).format(customer)
    return _("Our support team has this now and will update you here.")


def email_question() -> str:
    return _("So we can also update you by email, what is your email address?")


def asks_for_email(conversation) -> bool:
    """Instagram and Facebook give no email address, and allow no update after 24 hours: the AI
    asks once, when the chat moves to Support."""
    row = conversation.row
    return (
        (row.channel or "") in EMAIL_CHANNELS
        and not cint(row.get("email_asked"))
        and not email_address(conversation)
    )


def hand_to_support(conversation, ticket: str) -> bool:
    """A chat moved to Support: the AI's last line while the window is open (on Instagram and
    Facebook with the ask for an email address), then the AI stops on this chat for good.
    Copilot's progress lines and people's replies still reach the chat. Returns whether the line
    went."""
    if stopped(conversation):
        return False
    values = {"ai_stopped": 1}
    posted = None
    if may_write(conversation):
        text = support_line(conversation, ticket)
        ask = asks_for_email(conversation)
        if ask:
            text = f"{text} {email_question()}"
        posted = conversation.post_as_ai(text)
        if posted is not None and ask:
            values["email_asked"] = 1
    conversation.set_values(values)
    if conversation.row.status == "Pending":
        # the bot had the chat: the ticket's people have it now
        conversation.sender.set_status(conversation, "open", as_ai=True)
        conversation.set_values({"status": "Open"})
    return posted is not None


def take_email(conversation, message: dict) -> str | None:
    """The address the customer gave after the AI asked: kept for updates, noted on the ticket.
    It is typed in the chat, so it is never the contact's own (verified) email."""
    row = conversation.row
    if not cint(row.get("email_asked")) or row.get("update_email"):
        return None
    match = EMAIL.search(str(message.get("content") or ""))
    email = validate_email_address(match.group(0).strip(".")) if match else ""
    if not email or "," in email:
        return None
    email = email.lower()
    conversation.set_values({"update_email": email})
    if row.hd_ticket:
        note(
            row.hd_ticket,
            _(
                "The customer gave {0} for updates by email. It was typed in the chat and isn't verified."
            ).format(email),
        )
    return email


# --- updates by email after the window ------------------------------------------------------------


def email_address(conversation) -> str | None:
    """Where updates may go by email: the address the customer gave in the chat, the chat
    contact's, or the TBO Support contact's; never a chat placeholder."""
    row = conversation.row
    candidates = [row.get("update_email"), row.get("contact_email")]
    if row.get("contact"):
        candidates.append(frappe.db.get_value("Contact", row.contact, "email_id"))
    for candidate in candidates:
        email = validate_email_address((candidate or "").strip())
        if (
            email
            and "," not in email
            and not email.lower().endswith("@" + CHAT_PLACEHOLDER_DOMAIN)
        ):
            return email.lower()
    return None


def email_update(conversation, text: str) -> str | None:
    """An automatic update the chat can no longer carry, sent by email instead. The ticket notes
    what went where. Returns the address; None when there is none, or no outgoing account."""
    ticket_name = conversation.row.hd_ticket
    address = email_address(conversation) if ticket_name else None
    if not address:
        return None
    from helpdesk.api.ticket_ai import text_to_html

    ticket = frappe.get_doc(TICKET, ticket_name)
    account = ticket.sender_email()
    if not account or not account.get("email_id"):
        return None
    frappe.sendmail(
        recipients=[address],
        sender=account.email_id,
        subject=_("Update on your request #{0}: {1}").format(
            ticket.name, ticket.subject
        ),
        message=text_to_html(text),
        reference_doctype=TICKET,
        reference_name=ticket.name,
        reply_to=ticket.reply_to_address(account),
    )
    note(
        ticket.name,
        "<p><strong>{}</strong></p>{}".format(
            escape_html(_("Chat window closed. Sent by email to {0}:").format(address)),
            text_to_html(text),
        ),
        escaped=True,
    )
    return address


def note(ticket: str, content: str, escaped: bool = False):
    """A note on the ticket for its people."""
    frappe.get_doc(
        {
            "doctype": "HD Ticket Comment",
            "reference_ticket": ticket,
            "content": content if escaped else f"<p>{escape_html(content)}</p>",
            "commented_by": "Administrator",
        }
    ).insert(ignore_permissions=True)


# --- "Is it fixed? Reply YES or NO" ---------------------------------------------------------------


def fixed_question() -> str:
    return _("This has been resolved. Is it fixed? Reply YES or NO.")


def asks_if_fixed(conversation) -> bool:
    """A Support ticket from a Meta chat asks when it is resolved, with the Messages section on
    (which knows the chat's window)."""
    return chat_messages.enabled(conversation.settings) and (
        conversation.row.channel or ""
    ) in (chat_messages.WINDOW_CHANNELS)


def ask_if_fixed(conversation) -> bool:
    """The question goes in the chat (after WhatsApp's window, as the ticket update template).
    After Instagram's or Facebook's window it can't: the email says it was resolved instead, or
    the ticket says the update must go by email."""
    from helpdesk.chatwoot_bridge import resolved_text

    asked = conversation.post_agent_reply(
        escape_html(fixed_question()), sender_type="System", email_text=resolved_text()
    )
    if asked:
        conversation.set_values({"fixed_asked_at": now_datetime()})
    return asked


def yes_or_no(text) -> bool | None:
    """True for a plain yes, False for a no, None for anything else (an ordinary message). A yes
    that also says no, "still" or "fails" is not a yes."""
    words = re.sub(r"[^\w\s]", " ", str(text or "").lower()).split()
    if not words or len(words) > 12:
        return None
    if words[0] in YES_WORDS:
        return None if DOUBT_WORDS.intersection(words[1:]) else True
    if words[0] in NO_WORDS:
        return False
    return None


def answer_if_fixed(conversation, message: dict) -> bool:
    """The customer's answer to "Is it fixed?": YES confirms the fix (the ticket closes, as the
    ERP chat's "It's fixed" does), NO reopens it with a note. Anything else, or a ticket no
    longer resolved, is an ordinary message. Returns whether the message was the answer."""
    row = conversation.row
    if not row.get("fixed_asked_at") or not frappe.db.get_value(
        # the same answer must not count twice: read again under the row's lock
        CONVERSATION,
        row.name,
        "fixed_asked_at",
        for_update=True,
    ):
        return False
    conversation.set_values({"fixed_asked_at": None})
    answer = yes_or_no(message.get("content"))
    ticket = row.hd_ticket
    state = (
        frappe.db.get_value(TICKET, ticket, ["status", "status_category"], as_dict=True)
        if ticket and answer is not None
        else None
    )
    if not state or state.status_category != "Resolved" or state.status == "Closed":
        return False
    from helpdesk.api.ticket_ai import html_to_text
    from helpdesk.copilot import customer, runs

    # the answer is not a reply on the ticket: a received reply would reopen it
    conversation.set_values(
        {
            "last_synced_message_id": max(
                cint(message.get("id")), cint(row.last_synced_message_id)
            )
        }
    )
    if answer:
        customer.decide_resolution(ticket, True, actor=runs.CUSTOMER)
        conversation.post_agent_reply(
            escape_html(
                _("Thank you for confirming. Write here any time you need us.")
            ),
            sender_type="System",
        )
        conversation.sender.set_status(conversation, "resolved")
        conversation.set_values({"status": "Resolved"})
        return True
    said = html_to_text(str(message.get("content") or ""))[:500]
    customer.decide_resolution(
        ticket,
        False,
        _("Replied NO in the chat: {0}").format(said),
        actor=runs.CUSTOMER,
    )
    conversation.post_agent_reply(
        escape_html(
            _(
                "Thank you. The ticket is open again, and a person from our team is on it."
            )
        ),
        sender_type="System",
    )
    if row.status == "Pending":
        conversation.hand_off()
    return True
    if not conversation.sender.can_answer_as_ai:
    """Whether the customer wrote after `message`: by Chatwoot's numbers, or on a direct channel
    by the time Meta gives (phase 36.3)."""
    from helpdesk import channels

    if channels.is_direct(conversation.row):
        from helpdesk.channels import direct

        return direct.newer_message(conversation.row.name, message)
