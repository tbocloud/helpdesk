# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Who watches the chats (docs/needs-me.md): the one person who answers for every chat and ticket
nobody has taken. Set in HD Chatwoot Settings, by hand or from "Needs me"; on the watcher's leave
days their deputy watches instead."""

import frappe

from helpdesk import chat_messages


def watcher(settings=None) -> str:
    """Who watches today: the watcher, their deputy on the watcher's leave days, else nobody."""
    from helpdesk.work_calendar import on_leave
    from helpdesk.work_reminders import enabled_users

    settings = settings or frappe.get_cached_doc(chat_messages.SETTINGS)
    people = [
        p for p in (settings.get("chat_watcher"), settings.get("chat_deputy")) if p
    ]
    if not people:
        return ""
    here = set(enabled_users(people)) - set(on_leave(None, people))
    return next((p for p in people if p in here), "")


def watcher_of(chat, settings=None) -> list[str]:
    """Today's watcher, for a chat nobody has: only someone who may see it."""
    from helpdesk import inbox_purposes

    person = watcher(settings)
    return [person] if person and inbox_purposes.may_see_chat(chat, person) else []
