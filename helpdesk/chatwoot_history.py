# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Chatwoot's history copied into Messages before Chatwoot is switched off (phase 36.6a; the
design repo's phases/phase-36.md, "36.6", approved by the owner on 5 Dec 2026).

A System Manager starts it on Settings → TBO Chat (`helpdesk.api.chatwoot_history.start`). It runs
as a background job and reads the Chatwoot account HD Chatwoot Settings points to, with the hub's
own token, and only reads:
- every conversation of the inboxes in Messages (WhatsApp, website, Facebook, Instagram), with each
  message, note and activity line and their files; never the email inbox (decision 1);
- into HD Chat Conversation by Chatwoot's conversation number (the row the bridge made, else a new
  one, matched to a Contact as the bridge does) and HD Chat Message by Chatwoot's message number,
  each copied message ticked *Copied from Chatwoot*;
- quietly: no ticket, no AI reply or reading, no notification, nothing towards response times. A
  new chat comes in Resolved (decision 2); the ones Chatwoot still had open are listed in the report;
- safe to run again: a message already kept is skipped, so a second run goes on where the first
  stopped and adds only what came in between.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from frappe.utils.background_jobs import is_job_enqueued

from helpdesk import channels, chat_messages

SETTINGS = "HD Chatwoot Settings"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
JOB = "helpdesk.chatwoot_history.run"
JOB_ID = "helpdesk-chatwoot-history"
TIMEOUT = 4 * 60 * 60
# Chatwoot answers 25 conversations or 20 messages a page; these caps end any loop
CONVERSATION_PAGES = 400
MESSAGE_PAGES = 500
# the chat channels Messages carries: the email inbox is never copied (decision 1)
COPIED_CHANNELS = tuple(channels.CHANNEL_TYPES.values())
COPYING, DONE, FAILED, STOPPED = "Copying", "Done", "Failed", "Stopped"
LISTED = 200  # failures and open chats named in the report, at most
SAVEPOINT = "chatwoot_history"
# what keeping a message would change on a chat that the copy leaves as it was
QUIET_FIELDS = ("unread", "waiting_since")
# the counts of one conversation, undone when it fails
COUNTS = ("new_chats", "messages", "already_kept", "files", "files_not_copied")


class CopyStopped(Exception):
    """Chatwoot didn't answer for one conversation: it is listed, and the next run tries again."""


def new_report() -> dict:
    return {
        "conversations": 0,
        "new_chats": 0,
        "messages": 0,
        "already_kept": 0,
        "files": 0,
        "files_not_copied": 0,
        "left_out": 0,
        "failed_count": 0,
        "failed": [],
        "were_open_count": 0,
        "were_open": [],
        "error": "",
    }


# --- starting it and its state ----------------------------------------------------------------


def not_ready(settings) -> str:
    """Why the copy can't start, in words; "" when it can."""
    if not chat_messages.enabled(settings):
        return _("Turn on the Messages section first: the history is copied into it.")
    if not (settings.get("base_url") and cint(settings.get("account_id"))):
        return _("Fill in the Chatwoot URL and account first.")
    if not settings.get_password("api_access_token", raise_exception=False):
        return _("Fill in the Chatwoot access token first.")
    return ""


def state() -> dict:
    """The last copy, for the settings page."""
    values = frappe._dict(
        {
            field: frappe.db.get_single_value(SETTINGS, field)
            for field in (
                "history_status",
                "history_started_at",
                "history_finished_at",
                "history_report",
            )
        }
    )
    running = is_job_enqueued(JOB_ID)
    status = values.history_status or ""
    if status == COPYING and not running:
        # the worker stopped (a restart, the time limit): what was copied stays
        status = STOPPED
    try:
        report = json.loads(values.history_report or "{}")
    except ValueError:
        report = {}
    return {
        "status": status,
        "running": running,
        "started_at": values.history_started_at,
        "finished_at": values.history_finished_at,
        "report": report,
        "not_ready": not_ready(frappe.get_single(SETTINGS)),
    }


def start() -> dict:
    """Starts the copy in the background, unless it is running already."""
    settings = frappe.get_single(SETTINGS)
    why = not_ready(settings)
    if why:
        frappe.throw(why)
    if not is_job_enqueued(JOB_ID):
        set_state(
            history_status=COPYING,
            history_started_at=now_datetime(),
            history_finished_at=None,
            history_report=json.dumps(new_report()),
        )
        frappe.enqueue(
            JOB,
            queue="long",
            timeout=TIMEOUT,
            job_id=JOB_ID,
            deduplicate=True,
            enqueue_after_commit=True,
        )
    return state()


def set_state(**values):
    frappe.db.set_single_value(SETTINGS, values)


# --- the copy -----------------------------------------------------------------------------------


def run(client=None):
    """Background job: one copy. `client` stands in for Chatwoot in tests."""
    from helpdesk.chatwoot_bridge import ChatwootClient

    settings = frappe.get_single(SETTINGS)
    HistoryCopy(settings, client or ChatwootClient(settings)).run()


class HistoryCopy:
    def __init__(self, settings, client):
        self.settings = settings
        self.client = client
        self.report = new_report()
        self.source_ids: dict[int, dict[int, str]] = {}

    def run(self):
        why = not_ready(self.settings)
        if why:
            self.report["error"] = why
            self.save(FAILED, finished=True)
            return
        self.save(COPYING)
        try:
            done = self.copy_all()
        except Exception:
            frappe.log_error(title=_("Chatwoot's history couldn't be copied"))
            self.report["error"] = _(
                "The copy stopped on an error (in the Error Log). Copy again to go on: what was copied stays."
            )
            done = False
        self.save(DONE if done else FAILED, finished=True)

    def copy_all(self) -> bool:
        """Every conversation, oldest first; False when Chatwoot stopped answering the list."""
        for page in range(1, CONVERSATION_PAGES + 1):
            answer = self.client.list_conversations(page)
            if answer is None:
                self.report["error"] = _(
                    "Chatwoot didn't answer the list of conversations (page {0}). Copy again to go on: what was copied stays."
                ).format(page)
                return False
            batch = conversations_of(answer)
            if not batch:
                return True
            for details in batch:
                self.one(details)
            self.save(COPYING)
        return True

    def one(self, details: dict):
        """One conversation, in a transaction of its own: a failure is listed and undone, and the
        copy goes on with the next."""
        cid = cint(details.get("id"))
        channel = str(
            details.get("channel") or (details.get("meta") or {}).get("channel") or ""
        )
        if not cid:
            return
        if channel not in COPIED_CHANNELS or not chat_messages.in_messages_inbox(
            self.settings, details.get("inbox_id"), channel
        ):
            self.report["left_out"] += 1
            return
        self.report["conversations"] += 1
        counts = {key: self.report[key] for key in COUNTS}
        frappe.db.savepoint(SAVEPOINT)
        try:
            self.copy_conversation(cid, {**details, "channel": channel})
        except Exception as e:  # noqa: BLE001 - one chat must not stop the rest
            frappe.db.rollback(save_point=SAVEPOINT)
            # its counts are undone with it; that it was seen stays
            self.report.update(counts)
            if not isinstance(e, CopyStopped):
                frappe.log_error(
                    title=_("Chatwoot conversation {0} couldn't be copied").format(cid)
                )
            self.failed(cid, str(e) or type(e).__name__)
            return
        frappe.db.commit()  # one conversation at a time: a failure later keeps what is copied - nosemgrep

    def copy_conversation(self, cid: int, details: dict):
        name = frappe.db.get_value(CONVERSATION, {"conversation_id": cid})
        if name:
            from helpdesk.chatwoot_bridge import ChatConversation

            chat = ChatConversation(frappe.get_doc(CONVERSATION, name), self.settings)
            quiet = {field: chat.row.get(field) for field in QUIET_FIELDS}
        else:
            chat = self.new_chat(cid, details)
            quiet = {"unread": 0, "waiting_since": None}
        copied = 0
        for message in self.messages(cid):
            copied += self.copy_message(chat, message)
        if copied:
            chat.set_values(
                {
                    field: value
                    for field, value in quiet.items()
                    if chat.row.get(field) != value
                }
            )
        # open in Chatwoot, closed here: someone should look (decision 2), at every run
        if open_in_chatwoot(details) and chat.row.status == "Resolved":
            self.report["were_open_count"] += 1
            if len(self.report["were_open"]) < LISTED:
                self.report["were_open"].append(
                    {
                        "chat": chat.row.name,
                        "conversation": cid,
                        "channel": chat.row.channel or "",
                        "customer": chat.row.contact_name or "",
                        "last_message_at": str(chat.row.last_message_at or ""),
                    }
                )

    def new_chat(self, cid: int, details: dict):
        """A chat the hub never saw, as the bridge would have made it, but Resolved (decision 2)."""
        from helpdesk.chatwoot_bridge import ChatConversation

        chat = ChatConversation(frappe.new_doc(CONVERSATION), self.settings)
        chat.row.conversation_id = cid
        sender = (details.get("meta") or {}).get("sender") or {}
        source_id = self.source_id(sender.get("id"), details.get("inbox_id"))
        if source_id and not (details.get("contact_inbox") or {}).get("source_id"):
            # the customer's id on the channel: a direct channel goes on in this chat
            details = {**details, "contact_inbox": {"source_id": source_id}}
        chat.apply_details(details, sender)
        chat.match_contact()
        chat.row.status = "Resolved"
        chat.row.insert(ignore_permissions=True)
        self.report["new_chats"] += 1
        return chat

    def source_id(self, contact_id, inbox_id) -> str:
        """The customer's id on the inbox's channel, from their Chatwoot contact; "" when Chatwoot
        doesn't say (the chat is copied without it)."""
        contact_id, inbox_id = cint(contact_id), cint(inbox_id)
        if not contact_id:
            return ""
        if contact_id not in self.source_ids:
            answer = self.client.get_contact(contact_id) or {}
            contact = answer.get("payload") if isinstance(answer, dict) else None
            self.source_ids[contact_id] = {
                cint((row.get("inbox") or {}).get("id")): str(
                    row.get("source_id") or ""
                )
                for row in (contact or {}).get("contact_inboxes") or []
                if isinstance(row, dict)
            }
        return self.source_ids[contact_id].get(inbox_id, "").strip()

    def messages(self, cid: int) -> list[dict]:
        """Every message of the conversation, oldest first."""
        found: dict[int, dict] = {}
        before = None
        for _page in range(MESSAGE_PAGES):
            answer = self.client.get_messages(cid, before=before)
            if answer is None:
                raise CopyStopped(_("Chatwoot didn't answer for its messages"))
            new = {
                cint(m.get("id")): m
                for m in payload_of(answer)
                if isinstance(m, dict) and cint(m.get("id")) not in found
            }
            new.pop(0, None)
            if not new:
                break
            found.update(new)
            before = min(new)
        return [found[number] for number in sorted(found)]

    def copy_message(self, chat, message: dict) -> int:
        """1 when the message was copied, 0 when it was kept already."""
        if frappe.db.exists(MESSAGE, {"chatwoot_message_id": cint(message.get("id"))}):
            self.report["already_kept"] += 1
            return 0
        files = chat_messages.file_rows(message)
        doc = chat_messages.new_message(chat.row, message, files=files)
        doc.copied_from_chatwoot = 1
        doc.insert(ignore_permissions=True)
        # the chat's last message and date, as keeping it would set them
        chat_messages.touch(chat, doc, files)
        if chat_messages.copy_rows(doc):
            doc.save(ignore_permissions=True)
        for row in doc.files:
            if row.file:
                self.report["files"] += 1
            elif row.file_type in chat_messages.COPY_TYPES and row.source_url:
                self.report["files_not_copied"] += 1
        self.report["messages"] += 1
        return 1

    def failed(self, cid: int, why: str):
        self.report["failed_count"] += 1
        if len(self.report["failed"]) < LISTED:
            self.report["failed"].append({"conversation": cid, "why": why[:300]})

    def save(self, status: str, finished: bool = False):
        values = {"history_status": status, "history_report": json.dumps(self.report)}
        if finished:
            values["history_finished_at"] = now_datetime()
        set_state(**values)
        frappe.db.commit()  # the settings page follows the copy while it runs - nosemgrep


def open_in_chatwoot(details: dict) -> bool:
    """Open, pending (with the bot) or snoozed in Chatwoot."""
    return str(details.get("status") or "").lower() in ("open", "pending", "snoozed")


def conversations_of(answer) -> list[dict]:
    """The conversations of one page: Chatwoot's {"data": {"payload": [...]}}."""
    if not isinstance(answer, dict):
        return []
    data = answer.get("data") if isinstance(answer.get("data"), dict) else answer
    batch = data.get("payload")
    return [c for c in batch if isinstance(c, dict)] if isinstance(batch, list) else []


def payload_of(answer) -> list:
    if isinstance(answer, list):
        return answer
    if isinstance(answer, dict) and isinstance(answer.get("payload"), list):
        return answer["payload"]
    return []
