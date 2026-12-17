# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Sort new mail: one mailbox's mail split before it makes a ticket (phase 47,
docs/ticket-intake.md).

A support mailbox also gets newsletters, notices and people who aren't customers: job seekers,
salespeople, partners. For a mailbox listed in Settings → Ticket intake → Sort new mail, each new
mail (never a reply) goes through these steps, after the intake rules and the built-in filter
(helpdesk/intake.py); the first that matches decides:

1. a known customer's mail opens a Support ticket: never ignored, no AI call;
2. the AI reads it as it reads a chat (the `inbox_purpose` job, the purposes of HD Inbox Purpose),
   and the purpose's own Routing says where it goes: *Close as spam* → no ticket, *Move to Support*
   → a Support ticket, *Team* → a Messages ticket for that purpose's team;
3. unsure, the fallback purpose, or no answer from the AI: a Support ticket, with a note.

Nothing here names a mailbox, a team, a person or a purpose: the mailbox is the Email Account the
mail came in through, and the rest is in the settings (the owner, 17 Dec 2026).

The mail is sorted inside the job that fetches it (overrides/email_account.py), because a ticket
that exists has already sent its acknowledgement and started its triage. So the AI gets little time,
and a mail it can't read in time opens a Support ticket.
"""

import base64
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parseaddr
from time import monotonic

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt

from helpdesk import inbox_purposes

INTAKE_SETTINGS = "HD Intake Settings"
MAILBOXES = "sorted_mailboxes"
LOG = "HD Intake Log"
TICKET = "HD Ticket"
EMAIL_ACCOUNT = "Email Account"
MESSAGING_ACCOUNT = "HD Messaging Account"
OFF, TRY, ON = MODES = ("Off", "Try", "On")
# where a mail goes
NOWHERE, SUPPORT, MESSAGES = "Nowhere", "Support", "Messages"
TRIED = "Tried"
# a mail lost to the log costs more than one in the wrong place: how sure the AI must be to ignore it
SURE_TO_IGNORE = 90
# the AI's time for one mail, and for all the mail of one fetch (its job is killed after 300)
MAIL_SECONDS = 30
FETCH_SECONDS = 120
MIN_SECONDS = 5
MAIL_CHARS = 3000
LOG_TEXT_CHARS = 20_000
# a mail bigger than this isn't kept whole in the log, so it isn't ignored either
KEEP_BYTES = 5 * 1024 * 1024
# the mail being opened now, for the hooks of its ticket and its first message (`current`)
OPENING = "sorted_mail"
# headers of mail sent to many; a hint (`hints`), since some real mail carries them too
BULK_HEADERS = ("List-Unsubscribe", "List-Id")

RULES = """This is one email to a company mailbox that also gets much automatic mail. Say what the mail is:
{spam}{support}- Mail a person wrote to TBO keeps its own purpose however short, badly written or oddly addressed it is.
- When you can't tell, give a low "sure".
Add to the JSON "why": what the mail is, in English, under 100 characters."""
SPAM_RULE = """- Automatic mail nobody at TBO needs to act on (a newsletter, a promotion, a subscription or product update,
  a sign-in or activity notice, a weekly summary, a survey), scams and bulk selling: {names}.
"""
SUPPORT_RULE = """- An automatic notice somebody at TBO must act on (a payment that failed, a domain, certificate, licence or plan
  about to expire or be closed, a security warning): {names}{never}.
"""


@dataclass(frozen=True)
class Sorting:
    """Where one new mail goes and why."""

    email_account: str
    to: str
    # On: it happens. Try: the ticket opens as before, and only says what would have happened
    acts: bool
    # the AI's reading (inbox_purposes.read_text), and the purpose it named
    reading: dict | None = None
    guess: dict | None = None
    # sure enough of that purpose to put it on the ticket
    settled: bool = False
    note: str = ""
    # an ignored mail the mailbox handed over again: it is in the log already
    logged: bool = False
    # a person opened it from the log: the rules don't apply again
    asked: bool = False

    @property
    def ignored(self) -> bool:
        return self.acts and self.to == NOWHERE

    @property
    def reason(self) -> str:
        """The purpose, how sure, and the AI's own words."""
        if not self.reading or not self.guess:
            return ""
        reason = _("{0}, {1}% sure").format(
            self.guess.purpose_name, cint(self.reading.get("sure"))
        )
        why = self.reading.get("why")
        return f"{reason}: {why}" if why else reason


# --- the settings ----------------------------------------------------------------------------------


def mode_of(email_account: str | None) -> str:
    """How this mailbox's new mail is sorted: Off unless it is listed."""
    for row in frappe.get_cached_doc(INTAKE_SETTINGS).get(MAILBOXES) or []:
        if row.email_account == email_account:
            return row.mode if row.mode in MODES else OFF
    return OFF


def mailboxes() -> list[dict]:
    """The Email Accounts whose new mail opens tickets: the ones that can be sorted."""
    folders = frappe.get_all(
        "IMAP Folder",
        filters={"append_to": TICKET, "parenttype": EMAIL_ACCOUNT},
        pluck="parent",
    )
    return [
        {"name": a.name, "email_id": a.email_id}
        for a in frappe.get_all(
            EMAIL_ACCOUNT,
            filters={"enable_incoming": 1},
            fields=["name", "email_id", "append_to", "use_imap"],
            order_by="name",
        )
        if (a.name in folders if a.use_imap else a.append_to == TICKET)
    ]


def validate_mailboxes(doc):
    """HD Intake Settings' Sort new mail table: each mailbox once, and only one that opens tickets."""
    rows = doc.get(MAILBOXES) or []
    able = {m["name"] for m in mailboxes()} if rows else set()
    seen = set()
    for row in rows:
        if row.mode not in MODES:
            row.mode = TRY
        if row.email_account in seen:
            frappe.throw(
                _("{0} is sorted twice; keep one row.").format(row.email_account)
            )
        seen.add(row.email_account)
        if row.mode != OFF and row.email_account not in able:
            frappe.throw(
                _(
                    "{0} opens no tickets: its Email Account must receive mail and append it to HD Ticket."
                ).format(row.email_account)
            )


def open_in_messages(doc):
    """HD Intake Settings saved: each sorted mailbox gets its Messages account once, for sorted mail
    only, so a job seeker's mail has a thread there. One made by hand (phase 44) is left as it is."""
    for row in doc.get(MAILBOXES) or []:
        if row.mode != OFF:
            ensure_account(row.email_account)


def ensure_account(email_account: str):
    from helpdesk import channels
    from helpdesk.channels.email import SETTINGS

    address = frappe.db.get_value(EMAIL_ACCOUNT, email_account, "email_id") or ""
    for filters in (
        {"channel_account": email_account},
        {"mailbox_address": address.strip().lower()},
    ):
        if frappe.db.exists(
            MESSAGING_ACCOUNT, {"connection": channels.EMAIL, **filters}
        ):
            return
    account = frappe.get_doc(
        {
            "doctype": MESSAGING_ACCOUNT,
            "account_name": _("{0} (sorted mail)").format(email_account),
            "connection": channels.EMAIL,
            "email_account": email_account,
            "sorted_mail_only": 1,
            "enabled": 1,
        }
    ).insert(ignore_permissions=True)
    # its Channels row is made off; AI replies on mail are only ever drafts
    settings = frappe.get_single(SETTINGS)
    for row in settings.inboxes:
        if row.messaging_account == account.name:
            row.update({"in_messages": 1, "ai_replies": 1})
    settings.save(ignore_permissions=True)


def warnings() -> list[str]:
    """What keeps sorting from working as it should, in words, for the settings page."""
    settings = frappe.get_cached_doc(inbox_purposes.SETTINGS)
    if not inbox_purposes.on(settings):
        return [
            _(
                "Nothing is sorted yet: turn on the Messages section and “Read each chat's purpose” in HD Chatwoot Settings."
            )
        ]
    found = []
    purposes = inbox_purposes.purposes()
    if not any(p.routing == inbox_purposes.SPAM for p in purposes):
        found.append(
            _(
                "No purpose has the routing “{0}”, so the AI never ignores a mail."
            ).format(inbox_purposes.SPAM)
        )
    homeless = [
        p.purpose_name
        for p in purposes
        if p.routing == inbox_purposes.TEAM
        and not cint(p.is_fallback)
        and not inbox_purposes.team_of(p, settings)
    ]
    if homeless:
        found.append(
            _(
                "No team gets this mail in Messages: {0}. Choose a team for each purpose, or a front-desk team."
            ).format(", ".join(homeless))
        )
    for row in frappe.get_cached_doc(INTAKE_SETTINGS).get(MAILBOXES) or []:
        if row.mode != OFF and not messages_open(settings, row.email_account):
            found.append(
                _(
                    "{0} is off in Messages (HD Chatwoot Settings → Channels), so all its mail opens Support tickets."
                ).format(row.email_account)
            )
    return found


def messages_open(settings, email_account: str | None) -> bool:
    """Whether this mailbox has its account in Messages, switched on."""
    from helpdesk.channels import email

    return email.in_messages(settings, email.account_for(email_account))


# --- one new mail ----------------------------------------------------------------------------------


def sort(mail) -> Sorting | None:
    """Where this new mail (CustomInboundMail) goes; None when its mailbox isn't sorted. Never
    raises: a mail that can't be sorted opens its ticket as before."""
    try:
        return _sort(mail)
    except Exception:  # noqa: BLE001 - the mail still opens its ticket
        frappe.log_error(title=_("New mail not sorted"))
        return None


def _sort(mail) -> Sorting | None:
    account = mail.email_account.name
    mode = mode_of(account)
    settings = frappe.get_cached_doc(inbox_purposes.SETTINGS)
    if mode == OFF or not inbox_purposes.on(settings):
        return None
    acts = mode == ON
    if is_known_sender(mail.from_email, settings):
        return Sorting(account, SUPPORT, acts)
    if acts and is_logged(mail):
        return Sorting(account, NOWHERE, acts, logged=True)
    reading = read(mail)
    if not reading:
        note = _("The AI couldn't read this mail, so it opened here unsorted.")
        return Sorting(account, SUPPORT, acts, note=note if acts else "")
    return place(mail, settings, acts, reading)


def place(mail, settings, acts: bool, reading: dict) -> Sorting:
    """The reading turned into a place, by the purpose's own Routing."""
    account = mail.email_account.name
    guess = inbox_purposes.get(reading.get("purpose"))
    sure = cint(reading.get("sure"))
    result = {"reading": reading, "guess": guess}
    if (
        not guess
        or cint(guess.is_fallback)
        or sure < inbox_purposes.sure_enough(settings)
    ):
        best = (
            _("best guess {0}, {1}% sure").format(guess.purpose_name, sure)
            if guess
            else _("no guess")
        )
        note = _(
            "The AI wasn't sure what this mail is ({0}), so it opened here. If it isn't support, move it to Messages."
        ).format(best)
        return Sorting(account, SUPPORT, acts, note=note if acts else "", **result)
    if guess.routing == inbox_purposes.SUPPORT:
        return Sorting(account, SUPPORT, acts, settled=True, **result)
    if guess.routing == inbox_purposes.SPAM:
        return place_unwanted(mail, settings, acts, sure, result)
    if acts and not messages_open(settings, account):
        note = _(
            "The AI would send this mail to Messages ({0}, {1}% sure), but this mailbox is off there."
        ).format(guess.purpose_name, sure)
        return Sorting(account, SUPPORT, acts, note=note, **result)
    sorting = Sorting(account, MESSAGES, acts, settled=True, **result)
    if acts:
        return sorting
    note = _("Trial sorting: the AI would send this mail to Messages. {0}").format(
        sorting.reason
    )
    return Sorting(account, MESSAGES, acts, note=note, **result)


def place_unwanted(mail, settings, acts: bool, sure: int, result: dict) -> Sorting:
    """Mail the AI took for noise: ignored only when it is very sure and the mail can be kept."""
    account = mail.email_account.name
    needed = max(SURE_TO_IGNORE, inbox_purposes.sure_enough(settings))
    name = result["guess"].purpose_name
    too_big = len(raw_bytes(mail)) > KEEP_BYTES
    if sure >= needed and not too_big:
        sorting = Sorting(account, NOWHERE, acts, **result)
        if acts:
            return sorting
        note = _("Trial sorting: the AI would ignore this mail. {0}").format(
            sorting.reason
        )
        return Sorting(account, NOWHERE, acts, note=note, **result)
    if not acts:
        return Sorting(account, SUPPORT, acts, **result)
    note = (
        _(
            "The AI took this mail for {0}, but it is too big to keep in the log, so it wasn't ignored."
        ).format(name)
        if sure >= needed
        else _(
            "The AI took this mail for {0}, {1}% sure: it must be {2}% sure to ignore a mail."
        ).format(name, sure, needed)
    )
    return Sorting(account, SUPPORT, acts, note=note, **result)


def is_known_sender(address: str | None, settings=None) -> bool:
    """A contact of an HD Customer, or an address on a customer's own domain. The customer that
    stands in for unknown chat contacts (Default Customer) counts as none."""
    from helpdesk.helpdesk.doctype.hd_customer.hd_customer import customers_for_email

    address = (parseaddr(address or "")[1] or "").strip().lower()
    if "@" not in address:
        return False
    stand_in = inbox_purposes.settings_of(settings).get("default_customer") or None
    if customers_for_email(address) - {stand_in}:
        return True
    contacts = frappe.get_all(
        "Contact Email",
        filters={"email_id": address, "parenttype": "Contact"},
        pluck="parent",
    ) + frappe.get_all("Contact", filters={"email_id": address}, pluck="name")
    customers = (
        frappe.get_all(
            "HD Customer Member",
            filters={"contact_name": ["in", contacts], "parenttype": "HD Customer"},
            pluck="parent",
        )
        if contacts
        else []
    )
    return bool(set(customers) - {stand_in})


def read(mail) -> dict | None:
    """The AI's reading of the mail; None when it couldn't, or had no time left. After one failure
    the rest of this fetch isn't asked again: each mail would wait for the same broken AI."""
    from helpdesk.ai_engine import time_budget

    # the Email Account is loaded anew for every fetch, so its flags last just that long
    flags = mail.email_account.flags
    left = FETCH_SECONDS - flt(flags.get("sorting_seconds"))
    if flags.get("sorting_failed") or left < MIN_SECONDS:
        return None
    started = monotonic()
    choices = inbox_purposes.purposes()
    try:
        with time_budget(min(MAIL_SECONDS, left)):
            return inbox_purposes.read_text(
                mail_lines(mail),
                choices=choices,
                about=hints(mail),
                rules=rules_for(choices),
                chars=MAIL_CHARS,
            )
    except Exception:  # noqa: BLE001 - the mail opens a Support ticket
        flags.sorting_failed = True
        frappe.log_error(
            title=_("The AI couldn't sort new mail of {0}").format(
                mail.email_account.name
            )
        )
        return None
    finally:
        flags.sorting_seconds = (
            flt(flags.get("sorting_seconds")) + monotonic() - started
        )


def rules_for(choices: list) -> str:
    """What the reader is told about mail, in the names the purposes have on this site."""

    def named(routing):
        return " / ".join(
            f'"{p.purpose_name}"' for p in choices if p.routing == routing
        )

    spam, support = named(inbox_purposes.SPAM), named(inbox_purposes.SUPPORT)
    never = f", never {spam}" if spam else ""
    return RULES.format(
        spam=SPAM_RULE.format(names=spam) if spam else "",
        support=SUPPORT_RULE.format(names=support, never=never) if support else "",
    )


def mail_lines(mail) -> list[str]:
    """The mail as data for the AI: who, what about, what is attached, and its text."""
    from helpdesk.channels.email import html_text

    head = [
        f"From: {mail.from_real_name or ''} <{mail.from_email or ''}>",
        f"Subject: {mail.subject or ''}",
    ]
    files = [str(a.get("fname") or "") for a in mail.attachments or []]
    if any(files):
        head.append(f"Attachments: {', '.join(f for f in files if f)}")
    # the whole text: a forwarded mail says what it is below the line
    return ["\n".join(head), html_text(mail.content, trim=False)]


def hints(mail) -> list[str]:
    """What the mail's own headers say of it."""
    if is_bulk(mail):
        return [
            "The mail's headers: sent to a list or by a machine. A hint only: some mail people wrote has them too."
        ]
    return []


def is_bulk(mail) -> bool:
    headers = mail.mail
    precedence = str(headers.get("Precedence") or "").strip().lower()
    automatic = str(headers.get("Auto-Submitted") or "no").strip().lower()
    return (
        any(headers.get(h) for h in BULK_HEADERS)
        or precedence in ("bulk", "list", "junk")
        or automatic != "no"
    )


# --- its ticket -------------------------------------------------------------------------------------


@contextmanager
def opening(sorting: Sorting | None):
    """While Frappe makes the mail's ticket and message, their hooks find how it was sorted."""
    before = frappe.flags.get(OPENING)
    frappe.flags[OPENING] = sorting
    try:
        yield
    finally:
        frappe.flags[OPENING] = before


def current(email_account: str | None) -> Sorting | None:
    """How the mail being opened now was sorted, for a ticket of its own mailbox."""
    sorting = frappe.flags.get(OPENING)
    if sorting and email_account and sorting.email_account == email_account:
        return sorting
    return None


def mark_ticket(doc, sorting: Sorting):
    """HD Ticket before_insert: what the AI read goes on the ticket, so it isn't read again."""
    if not sorting.acts:
        return
    # phase 34's reader (inbox_purposes.on_ticket_insert) leaves it alone
    doc.flags.mail_sorted = True
    if sorting.guess:
        doc.custom_ai_purpose = sorting.guess.name
        doc.custom_purpose = sorting.guess.name if sorting.settled else None


def thread_values(sorting: Sorting) -> dict:
    """What the AI read, for the new thread in Messages: routed by it there
    (inbox_purposes.read_at_intake), not read a second time."""
    reading = sorting.reading or {}
    return {
        "purpose": sorting.guess.name if sorting.guess else None,
        "purpose_sure": cint(reading.get("sure")),
        "language": reading.get("language") or None,
        "given_name": reading.get("name") or None,
        "given_company": reading.get("company") or None,
    }


def opened(sorting: Sorting | None, communication):
    """The mail has its ticket: the note for its people, and a line in the log on Try."""
    if not sorting or not sorting.note or not communication:
        return
    if communication.reference_doctype != TICKET or not communication.reference_name:
        return
    from helpdesk import intake

    try:
        ticket = str(communication.reference_name)
        intake.add_comment(ticket, f"<p>{escape_html(sorting.note)}</p>")
        if not sorting.acts:
            intake.log(
                TRIED,
                _("Would be ignored")
                if sorting.to == NOWHERE
                else _("Would go to Messages"),
                communication.sender,
                communication.subject,
                ticket,
                **details(sorting),
            )
    except Exception:  # noqa: BLE001 - the ticket stands without its note
        frappe.log_error(title=_("Sorted mail's note not kept"))


# --- an ignored mail ---------------------------------------------------------------------------------


def details(sorting: Sorting) -> dict:
    return {
        "email_account": sorting.email_account,
        "purpose": sorting.guess.purpose_name if sorting.guess else "",
        "reason": sorting.reason,
    }


def raw_bytes(mail) -> bytes:
    raw = mail.raw_message
    return raw if isinstance(raw, bytes) else str(raw or "").encode()


def is_logged(mail) -> bool:
    """The same mail was ignored before (a mailbox may hand a mail over twice)."""
    return bool(mail.message_id) and bool(
        frappe.db.exists(
            LOG,
            {
                "email_account": mail.email_account.name,
                "message_id": mail.message_id,
                "action": "Ignored",
            },
        )
    )


def keep_ignored(mail, sorting: Sorting) -> bool:
    """The ignored mail in the log, whole, for Make a ticket. False when it couldn't be kept: then
    it isn't ignored."""
    from helpdesk import intake
    from helpdesk.channels.email import html_text

    if sorting.logged:
        return True
    try:
        intake.log(
            intake.IGNORED,
            _("Sort new mail"),
            mail.from_email,
            mail.subject,
            mail_text=html_text(mail.content, trim=False)[:LOG_TEXT_CHARS],
            message_id=mail.message_id or "",
            raw_mail=base64.b64encode(zlib.compress(raw_bytes(mail))).decode(),
            **details(sorting),
        )
    except Exception:  # noqa: BLE001 - not kept, so it opens a ticket
        frappe.log_error(title=_("Ignored mail not kept"))
        return False
    return True


def make_ticket(name: str, user: str) -> str:
    """*Make a ticket*: the mail the AI ignored opens its Support ticket as if it had just come in,
    with its files; once. Returns the ticket."""
    from helpdesk import intake
    from helpdesk.automation import as_automation_user
    from helpdesk.overrides.email_account import CustomInboundMail

    row = frappe.db.get_value(
        LOG,
        name,
        ["ticket", "email_account", "raw_mail", "reason"],
        as_dict=True,
        for_update=True,
    )
    if not row:
        frappe.throw(_("This mail is no longer in the log."))
    if row.ticket:
        return str(row.ticket)
    if not row.raw_mail:
        frappe.throw(_("Only a mail the AI ignored can be made a ticket."))
    if not frappe.db.exists(EMAIL_ACCOUNT, row.email_account):
        frappe.throw(_("No Email Account named {0}.").format(row.email_account))
    mail = CustomInboundMail(
        zlib.decompress(base64.b64decode(row.raw_mail)),
        frappe.get_doc(EMAIL_ACCOUNT, row.email_account),
        append_to=TICKET,
    )
    with as_automation_user(), opening(
        Sorting(row.email_account, SUPPORT, acts=True, asked=True)
    ):
        communication = mail.process_as_is()
    if not communication or communication.reference_doctype != TICKET:
        frappe.throw(_("The mail didn't open a ticket."))
    ticket = str(communication.reference_name)
    frappe.db.set_value(LOG, name, {"ticket": ticket, "raw_mail": None})
    intake.add_comment(
        ticket,
        "<p>{0}</p>".format(
            escape_html(
                _("{0} opened this mail, which the AI had ignored ({1}).").format(
                    frappe.utils.get_fullname(user), row.reason
                )
            )
        ),
    )
    return ticket


def always_ignore(name: str) -> str:
    """*Always ignore this sender*: added to Always ignore mail from (HD Settings), which every new
    mail meets before the AI. Returns the address."""
    from helpdesk.email_filter import sender_matches

    sender = (frappe.db.get_value(LOG, name, "sender") or "").strip().lower()
    if "@" not in sender:
        frappe.throw(_("This mail has no sender address."))
    listed = frappe.db.get_single_value("HD Settings", "ignored_email_senders") or ""
    if not sender_matches(listed, sender):
        lines = [line for line in (listed.strip(), sender) if line]
        frappe.db.set_single_value(
            "HD Settings", "ignored_email_senders", "\n".join(lines)
        )
        frappe.clear_document_cache("HD Settings", "HD Settings")
    return sender
