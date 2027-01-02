# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Teams notices for Messages chats (docs/messages.md, "Teams notices").

Two short notices, sent the way a Support ticket's "assigned to you" is (work_reminders, an
HD Notification of type New Ticket): the helpdesk bell, and a Teams message from the TBO Copilot
bot, or an email, as HD Chat Settings says. They name the chat (HD Chat Conversation), not its
ticket: a Sales Employee is never told about tickets, and sales chats are theirs.

- **Given to you**: a Messages chat assigned to a person (ToDo after_insert), whatever gave it:
  purpose routing, the front desk's rule, Read again, a purpose set by hand, Assign. None when the
  person took it themselves (I'll answer) and none for the automation's own users; once for each
  assignment.
- **Wrote again**: the person in a chat that is with a person (not the AI's) writes again and
  nobody opens it within a minute (`tell_due`, every minute: the chat waits in a Redis sorted set
  meanwhile). The people who have the chat are told; with nobody on it, the ticket team's people
  working today, else the front desk's. One notice until a person replies (`wrote_again_told_at`).
  None for the message that opened the ticket or got it assigned: the first notice covers that one.
  Someone chatting with them reads each message as it comes, so hears nothing.

Both are decided once the transaction commits: an assignment that routing replaced a moment later
in the same transaction (the front desk's rule, then the purpose's team) tells nobody, and the
chats one transaction gives a person (old chats given to a team at once) are one notice. Neither
carries what the person wrote: only their name, the channel, the purpose and the link to the chat
in Messages. Spam, a chat whose purpose closes it as spam and a closed chat get none.
"""

import contextlib
import time
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime
from redis.exceptions import RedisError

from helpdesk import chat_messages

TICKET = "HD Ticket"
TODO = "ToDo"
MEMBER = "HD Team Member"
CONVERSATION = chat_messages.CONVERSATION
MESSAGE = chat_messages.MESSAGE
# the type a Support ticket's "assigned to you" has: delivered to Teams or by email, with the
# new-ticket tone in the helpdesk
NOTICE = "New Ticket"
GIVEN_KEY = "messages-given:{0}"
# the assignments a chat keeps as told (HD Chat Conversation.given_told_todos), newest last
TOLD_KEPT = 20
# this transaction's notices to decide once it commits (`later`), on frappe.local
PENDING = "messages_notices_pending"
# the chats named in one notice for several
NAMED_AT_MOST = 3
# "wrote again" waits this long for someone to open the chat: {conversation: when it is due}
DUE_KEY = "helpdesk:messages-wrote-again-due"
WAIT_SECONDS = 60
WEBSITE, API, MAIL = "Channel::WebWidget", "Channel::Api", "Channel::Email"
# what kind of chat a notice names (`channel_of`)
BY_MAIL, ON_WEBSITE, NAMED = "mail", "website", "named"
CHAT_FIELDS = [
    "name",
    "hd_ticket",
    "status",
    "spam",
    "channel",
    "connection",
    "contact_name",
    "contact_phone",
    "contact_email",
    "window_closes_at",
    "unread",
]
TICKET_FIELDS = [
    "name",
    "creation",
    "custom_section",
    "status_category",
    "custom_purpose",
    "agent_group",
]


# --- after the commit -------------------------------------------------------------------------------


def later(method: str, **kwargs):
    """`method` of this module in the background once this transaction commits; nothing if it is
    rolled back (as frappe.publish_realtime's after_commit). Not frappe.enqueue's own
    enqueue_after_commit: in tests that runs at once, before the rest of the transaction (the
    purpose's routing) has had its say. Nothing while installing, migrating or importing."""
    if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_import:
        return
    if not hasattr(frappe.local, PENDING):
        setattr(frappe.local, PENDING, [])
        frappe.db.after_commit.add(send_later)
        frappe.db.after_rollback.add(forget_later)
    getattr(frappe.local, PENDING).append((method, kwargs))


def send_later():
    """After the commit: the transaction's assignments told in one job; the chats the person
    wrote in wait a minute for someone to open them (`tell_due`), and a person's reply ends the
    wait, in the order they came."""
    pending = forget_later()
    todos = [kwargs["todo"] for method, kwargs in pending if method == "tell_given"]
    if todos:
        _enqueue("tell_given", {"todos": todos})
    for method, kwargs in pending:
        if method == "due":
            wait_a_minute(kwargs["conversation"])
        elif method == "answered":
            stop_waiting(kwargs["conversation"])


def forget_later() -> list:
    pending = getattr(frappe.local, PENDING, None) or []
    if hasattr(frappe.local, PENDING):
        delattr(frappe.local, PENDING)
    return pending


def _enqueue(method: str, kwargs: dict):
    frappe.enqueue(
        f"helpdesk.messages_notices.{method}",
        queue="short",
        now=frappe.flags.in_test,
        **kwargs,
    )


# --- given to you -----------------------------------------------------------------------------------


def on_todo_insert(doc, method=None):
    """ToDo after_insert: a ticket given to a person by someone or something else; told after the
    commit, if it is a Messages chat's (`tell_given`)."""
    if doc.reference_type != TICKET or not doc.reference_name or doc.status != "Open":
        return
    if doc.allocated_to in machine_users():
        return
    if not doc.assignment_rule and doc.assigned_by == doc.allocated_to:
        # they took it themselves (I'll answer, Assign to me): nothing to tell them
        return
    if not chat_messages.in_messages(doc.reference_name):
        return
    later("tell_given", todo=doc.name)


def tell_given(todos: list[str]):
    """Background job: each person told which chats are theirs now, one notice for each person;
    not for an assignment that is gone (a team's rule that routing replaced), a chat that is spam
    or closed, or an assignment told already (alone or in a notice for several)."""
    from helpdesk.work_reminders import enabled_users, new_notification

    given: dict[str, list] = {}
    for todo in dict.fromkeys(todos):
        row = frappe.db.get_value(
            TODO,
            todo,
            ["name", "status", "allocated_to", "reference_type", "reference_name"],
            as_dict=True,
        )
        if not row or row.status != "Open" or row.reference_type != TICKET:
            continue
        if frappe.db.exists("HD Notification", {"dedupe_key": GIVEN_KEY.format(todo)}):
            continue
        chat = chat_to_tell(row.reference_name)
        if not chat or todo in told_todos(chat.name):
            continue
        given.setdefault(row.allocated_to, []).append((todo, chat))
    for user in enabled_users(given):
        # each chat named once, though two of its assignments were theirs
        chats = list({chat.name: chat for _todo, chat in given[user]}.values())
        one = len(chats) == 1
        new_notification(
            user,
            CONVERSATION,
            chats[0].name,
            given_text(chats[0]) if one else several_given_text(chats),
            link_to(chats[0]) if one else "/messages?" + urlencode({"view": "mine"}),
            notification_type=NOTICE,
            # a notice for several keeps the first one's assignment; each chat keeps its own
            dedupe_key=GIVEN_KEY.format(given[user][0][0]),
        )
        for todo, chat in given[user]:
            keep_told(chat.name, todo)


def told_todos(conversation: str) -> list[str]:
    """The chat's assignments told already (`keep_told`); none before the migrate."""
    chat = frappe.qb.DocType(CONVERSATION)
    try:
        rows = (
            frappe.qb.from_(chat)
            .select(chat.given_told_todos)
            .where(chat.name == conversation)
        ).run()
    except Exception as e:
        if frappe.db.is_missing_column(e):
            return []
        raise
    return (rows[0][0] or "").split() if rows else []


def keep_told(conversation: str, todo: str):
    """The assignment kept as told on its chat, in the notice's own transaction: a notice that is
    rolled back keeps nothing. The newest TOLD_KEPT stay."""
    told = [t for t in told_todos(conversation) if t != todo] + [todo]
    chat = frappe.qb.DocType(CONVERSATION)
    try:
        (
            frappe.qb.update(chat)
            .set(chat.given_told_todos, "\n".join(told[-TOLD_KEPT:]))
            .where(chat.name == conversation)
        ).run()
    except Exception as e:
        # the code arrived before its migrate: the notice's own key still keeps it to one
        if frappe.db.is_missing_column(e):
            return
        raise


def given_text(chat) -> str:
    """ "New WhatsApp chat from Abhay krishna given to you: Job or internship. The reply window
    closes in 2 h." Never what they wrote."""
    who = shown_name(chat) or _("someone")
    kind, channel = channel_of(chat)
    if kind == BY_MAIL:
        text = _("New mail from {0} given to you").format(who)
    elif kind == ON_WEBSITE:
        text = _("New website chat from {0} given to you").format(who)
    elif kind == NAMED:
        text = _("New {0} chat from {1} given to you").format(channel, who)
    else:
        text = _("New chat from {0} given to you").format(who)
    if chat.get("purpose"):
        text = f"{text}: {chat.purpose}"
    return sentences(f"{text}.", window_text(chat))


def several_given_text(chats: list) -> str:
    """ "3 new chats given to you: Abhay krishna (WhatsApp), Asha Nair (mail), Riya (website chat)."
    with at most NAMED_AT_MOST named, then "and 2 more"."""
    names = []
    for chat in chats[:NAMED_AT_MOST]:
        who = shown_name(chat) or _("someone")
        kind, channel = channel_of(chat)
        where = {BY_MAIL: _("mail"), ON_WEBSITE: _("website chat")}.get(kind, channel)
        names.append(f"{who} ({where})" if where else who)
    text = _("{0} new chats given to you: {1}").format(len(chats), ", ".join(names))
    more = len(chats) - NAMED_AT_MOST
    if more > 0:
        text = _("{0} and {1} more").format(text, more)
    return f"{text}."


# --- wrote again ------------------------------------------------------------------------------------


# what is not a message written by the person or by staff: a note, an activity line
NOT_WRITTEN = ("Note", "Activity")


def on_message_kept(conversation: str, doc):
    """A message just kept (chat_messages.keep): after the person's own, the chat waits a minute
    for someone to open it (`tell_due`); a person's reply clears the wrote-again mark and ends
    the wait (a reply from the phone leaves the chat unread)."""
    # a file, picture or voice note on its own counts too; only notes and activity lines don't
    if doc.kind in NOT_WRITTEN:
        return
    if doc.direction == "In" and doc.sender_type == "Customer":
        later("due", conversation=conversation)
    elif doc.direction == "Out" and doc.sender_type == "Staff":
        clear_told(conversation)
        later("answered", conversation=conversation)


def due_key() -> str:
    return frappe.cache().make_key(DUE_KEY)


def wait_a_minute(conversation: str):
    """The chat checked a minute from now; a chat already waiting keeps its time, so several
    messages in that minute are one check. Without Redis, no notice: nothing else fails."""
    with contextlib.suppress(RedisError):
        frappe.cache().zadd(  # the site's own key (due_key) - nosemgrep
            due_key(), {conversation: time.time() + WAIT_SECONDS}, nx=True
        )


def stop_waiting(conversation: str):
    """A person replied: the chat no longer waits its minute. The person's next message waits
    afresh."""
    with contextlib.suppress(RedisError):
        frappe.cache().zrem(due_key(), conversation)  # the site's own key - nosemgrep


def tell_due(now: float | None = None):
    """Every minute: the chats whose wait is over, each checked for its newest message from the
    person (`tell_wrote_again`). Each is taken from the set first (ZREM), so of two runs at once
    only one checks it."""
    cache = frappe.cache()
    try:
        due = cache.zrangebyscore(  # the site's own key (due_key) - nosemgrep
            due_key(), "-inf", time.time() if now is None else now
        )
    except RedisError:
        return
    for member in due:
        try:
            taken = cache.zrem(due_key(), member)  # the site's own key - nosemgrep
        except RedisError:
            return
        if not taken:
            # another run took it
            continue
        conversation = member.decode() if isinstance(member, bytes) else member
        message = frappe.db.get_value(
            MESSAGE,
            {
                "conversation": conversation,
                "direction": "In",
                "sender_type": "Customer",
                "kind": ("not in", list(NOT_WRITTEN)),
            },
            "name",
            order_by="creation desc",
        )
        if not message:
            continue
        frappe.db.savepoint("wrote_again")
        try:
            tell_wrote_again(message)
        except Exception:  # noqa: BLE001 - one chat's failure leaves the others told
            frappe.db.rollback(save_point="wrote_again")
            frappe.log_error(
                title=_("Messages: wrote-again notice for {0} not sent").format(
                    conversation
                )
            )


def on_ticket_update(doc, method=None):
    """HD Ticket on_update: a Messages chat closed or reopened tells afresh when the person writes
    again."""
    if doc.get("custom_section") == chat_messages.MESSAGES and doc.has_value_changed(
        "status_category"
    ):
        clear_told(ticket=doc.name)


def clear_told(conversation: str | None = None, ticket: str | None = None):
    """The wrote-again mark cleared, on that conversation or on the ticket's."""
    chat = frappe.qb.DocType(CONVERSATION)
    query = (
        frappe.qb.update(chat)
        .set(chat.wrote_again_told_at, None)
        .where(chat.wrote_again_told_at.isnotnull())
    )
    query = (
        query.where(chat.name == conversation)
        if conversation
        else query.where(chat.hd_ticket == ticket)
    )
    try:
        query.run()
    except Exception as e:
        # the code arrived before its migrate: nobody was told yet
        if frappe.db.is_missing_column(e):
            return
        raise


def tell_wrote_again(message: str):
    """The people with the chat told that the person wrote again; once until a person replies. Not
    while the AI talks, not once someone opened the chat or replied, and not for the message that
    opened the ticket or got it assigned."""
    from helpdesk.work_reminders import notify_users

    msg = frappe.db.get_value(
        MESSAGE,
        message,
        ["name", "conversation", "hd_ticket", "direction", "creation"],
        as_dict=True,
    )
    if not msg or msg.direction != "In" or not msg.hd_ticket:
        return
    chat = chat_to_tell(msg.hd_ticket, msg.conversation)
    if (
        not chat
        or chat.status != "Open"
        # someone has the chat open, or opened it since
        or not cint(chat.unread)
    ):
        return
    if opened_the_ticket(msg) or got_it_assigned(msg) or answered(msg):
        return
    people = people_to_tell(chat)
    if not people or not claim(chat.name, chat.marks_from):
        return
    notify_users(
        people,
        CONVERSATION,
        chat.name,
        wrote_again_text(chat),
        link=link_to(chat),
        notification_type=NOTICE,
        once=False,
    )


def opened_the_ticket(msg) -> bool:
    """The ticket's first message from the person: it opened the ticket."""
    return not frappe.db.exists(
        MESSAGE,
        {
            "hd_ticket": msg.hd_ticket,
            "direction": "In",
            "sender_type": "Customer",
            "creation": ("<", msg.creation),
        },
    )


def answered(msg) -> bool:
    """A person replied after the message (a check that started before the reply came)."""
    return bool(
        frappe.db.exists(
            MESSAGE,
            {
                "conversation": msg.conversation,
                "direction": "Out",
                "sender_type": "Staff",
                "kind": ("not in", list(NOT_WRITTEN)),
                "creation": (">", msg.creation),
            },
        )
    )


def got_it_assigned(msg) -> bool:
    """The message got the chat assigned (a reopened ticket, a returning person, a hand-over):
    its assignment is newer than it, and its own notice says it all."""
    return bool(
        frappe.db.exists(
            TODO,
            {
                "reference_type": TICKET,
                "reference_name": msg.hd_ticket,
                "status": "Open",
                "creation": (">=", msg.creation),
            },
        )
    )


def holders_of(chat) -> list[str]:
    """The people who have the chat and can get a notice (an enabled account)."""
    from helpdesk import inbox_purposes
    from helpdesk.work_reminders import enabled_users

    machines = machine_users()
    return enabled_users(
        t.allocated_to
        for t in inbox_purposes.open_todos(chat.hd_ticket)
        if t.allocated_to not in machines
    )


def people_to_tell(chat) -> list[str]:
    """The people who have the chat; with nobody on it, the ticket team's people working today who
    may see it, else the front desk's, else whoever watches the chats. Only people who can get a
    notice: the mark is set only when someone is told."""
    from helpdesk import chat_watch, inbox_purposes
    from helpdesk.work_reminders import enabled_users

    holders = holders_of(chat)
    if holders:
        return holders
    machines = machine_users()
    front_desk = frappe.db.get_single_value(chat_messages.SETTINGS, "messages_team")
    for team in dict.fromkeys(t for t in (chat.agent_group, front_desk) if t):
        members = frappe.get_all(MEMBER, filters={"parent": team}, pluck="user")
        working = enabled_users(
            u
            for u in inbox_purposes.available(members)
            if u not in machines and inbox_purposes.may_see_chat(chat, u)
        )
        if working:
            return working
    return chat_watch.watcher_of(chat)


def claim(conversation: str, marks_from) -> bool:
    """The wrote-again mark set, unless one stands: of two jobs at once, one tells. A mark from
    before `marks_from` (the ticket's start: a new ticket on the same chat) no longer stands."""
    from helpdesk.chatwoot_bridge import changed_one_row

    chat = frappe.qb.DocType(CONVERSATION)
    try:
        (
            frappe.qb.update(chat)
            .set(chat.wrote_again_told_at, now_datetime())
            .where(chat.name == conversation)
            .where(
                chat.wrote_again_told_at.isnull()
                | (chat.wrote_again_told_at < marks_from)
            )
        ).run()
    except Exception as e:
        # the code arrived before its migrate: no mark to keep the notice to one, so none
        if frappe.db.is_missing_column(e):
            return False
        raise
    return changed_one_row()


def wrote_again_text(chat) -> str:
    """ "Abhay krishna wrote again on WhatsApp. The reply window closes in 2 h." Never what they
    wrote."""
    who = shown_name(chat) or _("Someone")
    kind, channel = channel_of(chat)
    if kind == BY_MAIL:
        text = _("{0} wrote again by mail").format(who)
    elif kind == ON_WEBSITE:
        text = _("{0} wrote again on the website chat").format(who)
    elif kind == NAMED:
        text = _("{0} wrote again on {1}").format(who, channel)
    else:
        text = _("{0} wrote again").format(who)
    return sentences(f"{text}.", window_text(chat))


# --- the chat ---------------------------------------------------------------------------------------


def chat_to_tell(ticket: str, conversation: str | None = None):
    """The Messages chat of `ticket` (that `conversation`, if given) with its purpose and team,
    while a notice may go: the ticket open and in Messages, the chat not spam, not closed, its
    purpose not one that closes it as spam."""
    from helpdesk import inbox_purposes

    doc = frappe.db.get_value(TICKET, str(ticket), TICKET_FIELDS, as_dict=True)
    if (
        not doc
        or doc.custom_section != chat_messages.MESSAGES
        or doc.status_category == "Resolved"
    ):
        return None
    where = {"hd_ticket": doc.name}
    if conversation:
        where["name"] = conversation
    chat = frappe.db.get_value(
        CONVERSATION,
        where,
        CHAT_FIELDS,
        as_dict=True,
        order_by="modified desc",
    )
    if not chat or cint(chat.spam) or chat.status == "Resolved":
        return None
    purpose = inbox_purposes.get(doc.custom_purpose)
    if purpose and purpose.routing == inbox_purposes.SPAM:
        return None
    chat.update(
        purpose=purpose.name if purpose else None,
        agent_group=doc.agent_group,
        marks_from=get_datetime(doc.creation),
    )
    return chat


def shown_name(chat) -> str:
    """Who the chat is with, as Messages shows them: their name, else their number or address."""
    for field in ("contact_name", "contact_phone", "contact_email"):
        value = " ".join(str(chat.get(field) or "").split())
        if value:
            return value
    return ""


def channel_of(chat) -> tuple[str, str]:
    """(BY_MAIL, ""), (ON_WEBSITE, ""), (NAMED, "WhatsApp") for WhatsApp, Instagram, Facebook...,
    or ("", "") when the channel has no name worth saying."""
    from helpdesk.channels import email
    from helpdesk.chatwoot_bridge import CHANNEL_LABELS

    channel = chat.get("channel") or ""
    if email.is_mail(chat) or channel == MAIL:
        return BY_MAIL, ""
    if channel == WEBSITE:
        return ON_WEBSITE, ""
    label = "" if channel == API else CHANNEL_LABELS.get(channel, "")
    return (NAMED, label) if label else ("", "")


def window_text(chat) -> str:
    """How long a reply may still go out, for the channels whose reply window closes (WhatsApp,
    Instagram, Facebook); "" once it has closed."""
    closes = chat.get("window_closes_at")
    if (chat.get("channel") or "") not in chat_messages.WINDOW_CHANNELS or not closes:
        return ""
    minutes = int((get_datetime(closes) - now_datetime()).total_seconds() // 60)
    if minutes < 1:
        return ""
    left = (
        _("{0} h").format(minutes // 60)
        if minutes >= 60
        else _("{0} min").format(minutes)
    )
    return _("The reply window closes in {0}.").format(left)


def link_to(chat) -> str:
    """The chat itself in Messages (HD Notification adds /helpdesk)."""
    return "/messages?" + urlencode({"c": chat.name})


def sentences(*parts: str) -> str:
    return " ".join(p for p in parts if p)


def machine_users() -> set[str]:
    from helpdesk import inbox_purposes
    from helpdesk.automation import SYSTEM_USERS

    return inbox_purposes.machine_users() | set(SYSTEM_USERS)
