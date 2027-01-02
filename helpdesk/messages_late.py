# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Late replies in Messages (docs/messages.md, "Late replies").

A chat with a person whose customer still waits for a person's reply is told about, every minute,
in office hours only:

- **late**: the response target passed (HD Chatwoot Settings → Response target), counted from the
  office's opening when the customer wrote while it was closed. The people who have the chat; with
  nobody on it, whoever watches the chats (`chat_watch`), else its team.
- **still late**: it passed *Tell that person after* too, counted the same way. The person to tell
  when late, once.
- **closing**: the reply window closes within *Tell before the window closes*. The same people,
  and the person to tell when late (the purpose's, else the default). When that time falls while
  the office is closed, in the last half hour before the office closes.

Each goes once: *late* and *still late* once per wait, *closing* once per window. A chat past its window, or one
that has waited over a day already, is not told as late: switching this on never sends a notice
for every old chat. What the person wrote, and the chat's purpose, are never in a notice.
"""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime

from helpdesk import ai_receptionist, chat_messages, chat_watch, messages_notices

CONVERSATION = chat_messages.CONVERSATION
LATE, CLOSING = "late_told_at", "closing_told_at"
STILL_LATE = "late_person_told_at"
# a wait older than this (in the office's time) is no longer told as late
LATE_FOR = timedelta(hours=24)
# told this long before the office closes, when the time to tell falls while it is closed
BEFORE_CLOSING = timedelta(minutes=30)


def run(now=None):
    """Every minute: the waiting chats that are late or about to close, each told once."""
    settings = frappe.get_cached_doc(chat_messages.SETTINGS)
    target = chat_messages.response_target(settings)
    before = timedelta(hours=max(cint(settings.get("closing_notice_hours")), 0))
    longer = max(cint(settings.get("late_person_minutes")), 0)
    if not (target or before or longer) or not chat_messages.enabled(settings):
        return
    now = get_datetime(now or now_datetime())
    if not ai_receptionist.office_open(settings, now):
        return
    tagged = chat_messages.tagged_accounts()
    for row in waiting_chats(settings, now):
        closes = limit(row, tagged)
        if closes and closes <= now:
            continue
        closing = bool(before and closes) and is_closing(settings, closes - before, now)
        late = bool(target) and is_late(settings, row, target, now)
        still_late = bool(longer) and is_late(settings, row, longer, now, STILL_LATE)
        if not (closing or late or still_late):
            continue
        frappe.db.savepoint("late_reply")
        try:
            if closing or late:
                tell(row, closing, closes, settings, now)
            if still_late:
                tell_late_person(row, closes, settings, now)
        except Exception:  # noqa: BLE001 - one chat's failure leaves the others told
            frappe.db.rollback(save_point="late_reply")
            frappe.log_error(
                title=_("Messages: late-reply notice for {0} not sent").format(row.name)
            )


def waiting_chats(settings, now) -> list:
    """The chats with a person that wait for a person's reply, not yet told of both."""
    chat = frappe.qb.DocType(CONVERSATION)
    oldest = now - timedelta(days=chat_messages.PEOPLE_DAYS)
    query = (
        frappe.qb.from_(chat)
        .select(
            chat.name,
            chat.hd_ticket,
            chat.channel,
            chat.connection,
            chat.messaging_account,
            chat.window_closes_at,
            chat.waiting_since,
            chat.customer_last_message_at,
            chat.late_told_at,
            chat.late_person_told_at,
            chat.closing_told_at,
        )
        .where(chat.status == "Open")
        .where(chat.spam == 0)
        .where(chat.hd_ticket.isnotnull())
        .where(chat.waiting_since.isnotnull())
        .where(
            (chat.waiting_since >= oldest) | (chat.customer_last_message_at >= oldest)
        )
        .where(chat_messages.inbox_condition(chat, settings))
    )
    try:
        return query.run(as_dict=True)
    except Exception as e:
        # the code arrived before its migrate
        if frappe.db.is_missing_column(e):
            return []
        raise


def limit(row, tagged: set[str]):
    """Until when a person may still reply; None on a channel without a limit."""
    if (row.get("channel") or "") not in chat_messages.WINDOW_CHANNELS:
        return None
    closes = chat_messages.people_until(row, tagged) or row.get("window_closes_at")
    return get_datetime(closes) if closes else None


def is_late(settings, row, target: int, now, told: str = LATE) -> bool:
    if told_since(row[told], row.waiting_since):
        return False
    start = ai_receptionist.back_at(settings, row.waiting_since)
    return bool(start) and start + timedelta(minutes=target) <= now < start + LATE_FOR


def is_closing(settings, tell_at, now) -> bool:
    """`tell_at` came, or the office closes soon and opens again only after it."""
    if now >= tell_at:
        return True
    hours = ai_receptionist.office_hours(now.date(), settings)
    if not hours:
        return False
    shuts = datetime.combine(now.date(), hours[1])
    if now < shuts - BEFORE_CLOSING:
        return False
    opens = ai_receptionist.back_at(settings, shuts)
    return not opens or opens > tell_at


def told_since(told, moment) -> bool:
    return bool(told and moment) and get_datetime(told) >= get_datetime(moment)


def tell(row, closing: bool, closes, settings, now):
    """The people told, once: the mark is set first, so of two runs at once only one tells."""
    from helpdesk.work_reminders import notify_users

    # the wait for "late", the window (it starts at the newest message) for "closing"
    since = row.customer_last_message_at or row.waiting_since
    if closing and told_since(row.closing_told_at, since):
        return
    chat = messages_notices.chat_to_tell(row.hd_ticket, row.name)
    if not chat or chat.status != "Open":
        return
    # late with nobody on it: one person answers for it, whoever watches the chats
    people = (
        messages_notices.holders_of(chat)
        or chat_watch.watcher_of(chat, settings)
        or messages_notices.people_to_tell(chat)
    )
    if closing:
        people = list(dict.fromkeys([*people, *late_person(chat, settings)]))
    if not people:
        return
    if not mark(
        row.name,
        CLOSING if closing else LATE,
        since if closing else row.waiting_since,
        now,
    ):
        return
    if closing:
        # it says all "late" would, to the late person too
        mark(row.name, LATE, row.waiting_since, now)
        if late_person(chat, settings):
            mark(row.name, STILL_LATE, row.waiting_since, now)
    notify_users(
        people,
        CONVERSATION,
        chat.name,
        text(chat, row.waiting_since, closes, now),
        link=messages_notices.link_to(chat),
        notification_type=messages_notices.NOTICE,
        once=False,
    )


def tell_late_person(row, closes, settings, now):
    """The person to tell when a reply is late, once: the customer still waits."""
    from helpdesk.work_reminders import notify_users

    chat = messages_notices.chat_to_tell(row.hd_ticket, row.name)
    if not chat or chat.status != "Open":
        return
    people = late_person(chat, settings)
    if not people or not mark(row.name, STILL_LATE, row.waiting_since, now):
        return
    notify_users(
        people,
        CONVERSATION,
        chat.name,
        text(chat, row.waiting_since, closes, now),
        link=messages_notices.link_to(chat),
        notification_type=messages_notices.NOTICE,
        once=False,
    )


def late_person(chat, settings) -> list[str]:
    """The person to tell when a reply is late: the purpose's, else the default. Only someone who
    may see the chat: a job chat's default person, outside HR, is not told of it."""
    from helpdesk import inbox_purposes
    from helpdesk.work_reminders import enabled_users

    person = (
        chat.purpose
        and frappe.db.get_value(inbox_purposes.PURPOSE, chat.purpose, "late_person")
    ) or settings.get("late_person")
    if not person or not inbox_purposes.may_see_chat(chat, person):
        return []
    return enabled_users([person])


def mark(conversation: str, field: str, since, now) -> bool:
    """The notice's mark set, unless one from after `since` stands."""
    from helpdesk.chatwoot_bridge import changed_one_row

    chat = frappe.qb.DocType(CONVERSATION)
    (
        frappe.qb.update(chat)
        .set(chat[field], now)
        .where(chat.name == conversation)
        .where(chat[field].isnull() | (chat[field] < since))
    ).run()
    return changed_one_row()


def text(chat, since, closes, now) -> str:
    """ "Asha Nair has waited 45 min for a reply on WhatsApp. The reply window closes in 3 h." """
    who = messages_notices.shown_name(chat) or _("Someone")
    waited = duration(now - get_datetime(since))
    kind, channel = messages_notices.channel_of(chat)
    if kind == messages_notices.BY_MAIL:
        line = _("{0} has waited {1} for a reply by mail.").format(who, waited)
    elif kind == messages_notices.ON_WEBSITE:
        line = _("{0} has waited {1} for a reply on the website chat.").format(
            who, waited
        )
    elif kind == messages_notices.NAMED:
        line = _("{0} has waited {1} for a reply on {2}.").format(who, waited, channel)
    else:
        line = _("{0} has waited {1} for a reply.").format(who, waited)
    if not closes:
        return line
    left = _("The reply window closes in {0}.").format(duration(closes - now))
    return messages_notices.sentences(line, left)


def duration(span: timedelta) -> str:
    minutes = max(int(span.total_seconds() // 60), 1)
    if minutes < 60:
        return _("{0} min").format(minutes)
    if minutes < 48 * 60:
        return _("{0} h").format(minutes // 60)
    return _("{0} days").format(minutes // (24 * 60))
