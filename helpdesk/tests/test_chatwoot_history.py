"""Phase 36.6a: Chatwoot's history copied into Messages, quietly (helpdesk.chatwoot_history)."""

import json
import random
import re
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime, now_datetime

from helpdesk import chatwoot_history
from helpdesk.api import chatwoot_history as history_api
from helpdesk.api import messages as messages_api
from helpdesk.test_utils import (
    CHATWOOT_TEST_URL,
    create_user,
    enable_chatwoot_bridge,
    make_chat_conversation,
)

REQUEST = "helpdesk.chatwoot_bridge.requests.request"
DOWNLOAD = "helpdesk.chat_messages.requests.get"
MESSAGE = "HD Chat Message"
CONVERSATION = "HD Chat Conversation"
MB = 1024 * 1024
START = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
ERROR_TITLES = ("TBO Chat request failed", "Chatwoot conversation %")


class FakeChatwoot:
    """Stands in for requests.request in helpdesk.chatwoot_bridge: one Chatwoot account answering
    like its API: 25 conversations a page, the latest 20 messages or the 20 before `before`,
    oldest first, and a contact with its inboxes. A URL containing one of `failing` answers 500.
    """

    def __init__(self):
        self.conversations: list[dict] = []
        self.messages: dict[int, list[dict]] = {}
        self.contacts: dict[int, dict] = {}
        self.failing: set[str] = set()
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method, url, json=None, headers=None, timeout=None, **kwargs):
        self.calls.append((method, url))
        response = MagicMock()
        response.status_code, response.text = 200, ""
        if any(part in url for part in self.failing):
            response.status_code = 500
            return response
        parsed = urlparse(url)
        path, query = parsed.path, parse_qs(parsed.query)
        if path.endswith("/conversations"):
            page = int(query["page"][0])
            batch = self.conversations[(page - 1) * 25 : page * 25]
            response.json.return_value = {"data": {"meta": {}, "payload": batch}}
            return response
        found = re.search(r"/conversations/(\d+)/messages$", path)
        if found:
            kept = sorted(self.messages.get(int(found[1]), []), key=lambda m: m["id"])
            if query.get("before"):
                kept = [m for m in kept if m["id"] < int(query["before"][0])]
            response.json.return_value = {"meta": {}, "payload": kept[-20:]}
            return response
        found = re.search(r"/contacts/(\d+)$", path)
        if found:
            response.json.return_value = {
                "payload": self.contacts.get(int(found[1]), {})
            }
            return response
        response.status_code = 404
        return response

    def add(
        self,
        cid: int,
        channel: str,
        messages: list[dict],
        status: str = "resolved",
        inbox_id: int = 7,
        contact: dict | None = None,
        source_id: str = "",
    ):
        contact = {"id": cid + 1, "name": "", **(contact or {})}
        self.conversations.append(
            {
                "id": cid,
                "inbox_id": inbox_id,
                "status": status,
                # Chatwoot's list names the channel under meta, not at the top as webhooks do
                "meta": {"sender": contact, "channel": channel},
            }
        )
        self.messages[cid] = messages
        self.contacts[contact["id"]] = {
            "id": contact["id"],
            "contact_inboxes": (
                [{"source_id": source_id, "inbox": {"id": inbox_id}}]
                if source_id
                else []
            ),
        }


class Downloads:
    """Stands in for requests.get(stream=True): a small picture, or a too-big one for a URL
    containing "big"."""

    def __init__(self):
        self.urls = []

    def __call__(self, url, stream=True, timeout=None, allow_redirects=True):
        self.urls.append(url)
        data = b"\x89PNG fake"
        response = MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        response.is_redirect = False
        response.headers = {
            "Content-Length": str(5 * MB if "big" in url else len(data))
        }
        response.iter_content.return_value = [data]
        response.raise_for_status.return_value = None
        return response


def says(mid, cid, minute, content="", kind=0, private=False, sender="contact", **more):
    """A message as Chatwoot's messages API gives it (message_type as a number)."""
    return {
        "id": mid,
        "conversation_id": cid,
        "message_type": kind,
        "content": content,
        "created_at": int((START + timedelta(minutes=minute)).timestamp()),
        "private": private,
        "status": "sent",
        "content_attributes": {},
        "sender": {"id": 3, "name": "Someone", "type": sender},
        "attachments": [],
        **more,
    }


class HistoryCase(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(
            frappe.clear_document_cache, "HD Chatwoot Settings", "HD Chatwoot Settings"
        )
        self.addCleanup(frappe.set_user, "Administrator")
        commit = patch.object(frappe.db, "commit")
        commit.start()
        self.addCleanup(commit.stop)
        enable_chatwoot_bridge(messages_section=1, max_file_mb=1)
        self.started = now_datetime()
        self.addCleanup(self.drop_error_logs)
        self.chatwoot = FakeChatwoot()
        request = patch(REQUEST, self.chatwoot)
        request.start()
        self.addCleanup(request.stop)
        self.downloads = Downloads()
        download = patch(DOWNLOAD, self.downloads)
        download.start()
        self.addCleanup(download.stop)
        # other tests' rows must never collide with ours; message ids (100 a chat) stay below
        # the direct channels' numbers (1,000,000,000)
        self.base = random.randint(10**6, 9 * 10**6)

    def drop_error_logs(self):
        # Error Log rows outlive the rollback: only this test's go (the title is in `method`)
        for title in ERROR_TITLES:
            frappe.db.delete(
                "Error Log",
                {"creation": [">=", self.started], "method": ["like", title]},
            )

    def cid(self, n: int) -> int:
        return self.base + n

    def mid(self, conversation: int, n: int) -> int:
        return conversation * 100 + n

    def copy(self):
        chatwoot_history.run()
        return frappe.get_single("HD Chatwoot Settings")

    def report(self) -> dict:
        return json.loads(
            frappe.db.get_single_value("HD Chatwoot Settings", "history_report")
        )

    def chat(self, cid: int):
        return frappe.get_doc(CONVERSATION, {"conversation_id": cid})

    def copied(self, cid: int) -> list:
        return frappe.get_all(
            MESSAGE,
            filters={"conversation": self.chat(cid).name},
            fields=["chatwoot_message_id", "kind", "direction", "copied_from_chatwoot"],
            order_by="chatwoot_message_id asc",
        )

    def whatsapp_chat(self, cid: int, count: int = 25, status: str = "open"):
        """A WhatsApp chat with `count` messages: the customer's, staff's, a note and an activity
        line, and a picture."""
        messages = []
        for n in range(1, count + 1):
            kind = 0 if n % 2 else 1
            messages.append(
                says(
                    self.mid(cid, n),
                    cid,
                    n,
                    f"line {n}",
                    kind=kind,
                    sender="contact" if kind == 0 else "user",
                )
            )
        if count >= 5:
            messages[1] = says(
                self.mid(cid, 2),
                cid,
                2,
                "only for us",
                kind=1,
                private=True,
                sender="user",
            )
            messages[3] = says(
                self.mid(cid, 4), cid, 4, "Conversation was reopened", kind=2
            )
            messages[4]["attachments"] = [
                {
                    "file_type": "image",
                    "data_url": f"{CHATWOOT_TEST_URL}/rails/active_storage/photo.png",
                }
            ]
        self.chatwoot.add(
            cid,
            "Channel::Whatsapp",
            messages,
            status=status,
            contact={"name": "Ravi Kumar", "phone_number": "+971500000123"},
            source_id="971500000123",
        )
        return messages


class TestTheCopy(HistoryCase):
    def test_a_first_copy_brings_each_chat_and_message_quietly(self):
        whatsapp, website, email = self.cid(1), self.cid(2), self.cid(3)
        self.whatsapp_chat(whatsapp, count=25, status="open")
        self.chatwoot.add(
            website,
            "Channel::WebWidget",
            [
                says(self.mid(website, n), website, 100 + n, f"web {n}")
                for n in (1, 2, 3)
            ],
            inbox_id=1,
            contact={"name": "Lena", "email": "lena.p366@example.com"},
        )
        self.chatwoot.add(
            email,
            "Channel::Email",
            [says(self.mid(email, 1), email, 5, "a mail")],
            inbox_id=3,
        )
        tickets = frappe.db.count("HD Ticket")

        settings = self.copy()

        self.assertEqual(settings.history_status, "Done")
        self.assertTrue(settings.history_finished_at)
        report = self.report()
        self.assertEqual(
            {
                k: report[k]
                for k in ("conversations", "new_chats", "messages", "files", "left_out")
            },
            {
                "conversations": 2,
                "new_chats": 2,
                "messages": 28,
                "files": 1,
                "left_out": 1,
            },
        )
        # the email inbox is never copied (decision 1)
        self.assertFalse(frappe.db.exists(CONVERSATION, {"conversation_id": email}))
        # every message, in order, ticked; notes and activity lines kept as such
        rows = self.copied(whatsapp)
        self.assertEqual(
            [r.chatwoot_message_id for r in rows],
            [self.mid(whatsapp, n) for n in range(1, 26)],
        )
        self.assertTrue(all(r.copied_from_chatwoot for r in rows))
        self.assertEqual(rows[1].kind, "Note")
        self.assertEqual(rows[3].kind, "Activity")
        picture = frappe.get_doc(
            MESSAGE, {"chatwoot_message_id": self.mid(whatsapp, 5)}
        )
        self.assertTrue(picture.files[0].file)
        # quiet: closed, nothing unread or waiting, no ticket made (decision 2)
        chat = self.chat(whatsapp)
        self.assertEqual(chat.status, "Resolved")
        self.assertFalse(chat.unread)
        self.assertFalse(chat.waiting_since)
        self.assertEqual(chat.last_message, "line 25")
        self.assertEqual(chat.channel_customer_id, "971500000123")
        self.assertEqual(frappe.db.count("HD Ticket"), tickets)
        # the open one is listed for a person to look at
        self.assertEqual(report["were_open_count"], 1)
        self.assertEqual(report["were_open"][0]["chat"], chat.name)
        self.assertEqual(report["were_open"][0]["customer"], "Ravi Kumar")
        # Chatwoot is only read
        self.assertEqual({method for method, _url in self.chatwoot.calls}, {"GET"})
        # the Messages screen says which messages were copied
        shown = messages_api.get_conversation(chat.name)["messages"]
        self.assertTrue(shown and all(m["copied"] for m in shown))

    def test_a_second_run_doubles_nothing(self):
        cid = self.cid(1)
        self.whatsapp_chat(cid, count=5)
        self.copy()
        self.copy()
        report = self.report()
        self.assertEqual(
            (report["messages"], report["already_kept"], report["new_chats"]), (0, 5, 0)
        )
        self.assertEqual(len(self.copied(cid)), 5)
        # still open in Chatwoot and closed here: the second report lists it too
        self.assertEqual(report["were_open_count"], 1)

    def test_a_chat_the_bridge_already_has_keeps_its_state(self):
        cid = self.cid(1)
        messages = self.whatsapp_chat(cid, count=5)
        waiting = now_datetime()
        row = make_chat_conversation(
            cid,
            channel="Channel::Whatsapp",
            status="Open",
            unread=1,
            waiting_since=waiting,
        )
        frappe.get_doc(
            {
                "doctype": MESSAGE,
                "conversation": row.name,
                "chatwoot_message_id": messages[-1]["id"],
                "direction": "In",
                "sender_type": "Customer",
                "kind": "Text",
                "content": "line 5",
                "sent_at": now_datetime(),
            }
        ).insert(ignore_permissions=True)

        self.copy()

        chat = self.chat(cid)
        self.assertEqual(chat.name, row.name)
        self.assertEqual((chat.status, chat.unread), ("Open", 1))
        self.assertEqual(get_datetime(chat.waiting_since), get_datetime(waiting))
        report = self.report()
        self.assertEqual(
            (report["new_chats"], report["messages"], report["already_kept"]), (0, 4, 1)
        )
        # a chat staff already work is not "left open by Chatwoot"
        self.assertEqual(report["were_open_count"], 0)
        kept = {r.chatwoot_message_id: r.copied_from_chatwoot for r in self.copied(cid)}
        self.assertEqual(kept[messages[-1]["id"]], 0)
        self.assertEqual(kept[messages[0]["id"]], 1)

    def test_files_too_big_and_stories_are_noted(self):
        cid = self.cid(1)
        messages = [
            says(
                self.mid(cid, 1),
                cid,
                1,
                attachments=[
                    {
                        "file_type": "image",
                        "data_url": f"{CHATWOOT_TEST_URL}/rails/big.png",
                    }
                ],
            ),
            says(
                self.mid(cid, 2),
                cid,
                2,
                attachments=[
                    {
                        "file_type": "ig_story",
                        "data_url": "https://lookaside.fbsbx.com/story",
                    }
                ],
            ),
        ]
        self.chatwoot.add(cid, "Channel::Instagram", messages, inbox_id=5)

        self.copy()

        big = frappe.get_doc(MESSAGE, {"chatwoot_message_id": self.mid(cid, 1)})
        self.assertFalse(big.files[0].file)
        self.assertIn("bigger than 1 MB", big.files[0].note)
        story = frappe.get_doc(MESSAGE, {"chatwoot_message_id": self.mid(cid, 2)})
        self.assertIn("isn't kept", story.files[0].note)
        report = self.report()
        self.assertEqual((report["files"], report["files_not_copied"]), (0, 1))

    def test_a_chat_chatwoot_doesnt_answer_for_is_listed_and_the_next_run_brings_it(
        self,
    ):
        first, second = self.cid(1), self.cid(2)
        self.whatsapp_chat(first, count=3)
        self.whatsapp_chat(second, count=3)
        self.chatwoot.failing.add(f"/conversations/{second}/messages")

        settings = self.copy()

        self.assertEqual(settings.history_status, "Done")
        report = self.report()
        self.assertEqual(report["failed_count"], 1)
        self.assertEqual(report["failed"][0]["conversation"], second)
        # nothing half-made for it, and its counts undone
        self.assertFalse(frappe.db.exists(CONVERSATION, {"conversation_id": second}))
        self.assertEqual((report["new_chats"], report["messages"]), (1, 3))
        self.assertEqual(len(self.copied(first)), 3)

        self.chatwoot.failing.clear()
        self.copy()
        self.assertEqual(len(self.copied(second)), 3)
        self.assertEqual(self.report()["failed_count"], 0)

    def test_chatwoot_not_answering_the_list_stops_the_copy(self):
        self.whatsapp_chat(self.cid(1), count=2)
        self.chatwoot.failing.add("/conversations?")

        settings = self.copy()

        self.assertEqual(settings.history_status, "Failed")
        self.assertIn("didn't answer the list of conversations", self.report()["error"])

    def test_many_pages_of_chats_are_read(self):
        for n in range(1, 28):
            cid = self.cid(n)
            self.chatwoot.add(
                cid,
                "Channel::WebWidget",
                [says(self.mid(cid, 1), cid, n, f"hi {n}")],
                inbox_id=1,
            )

        self.copy()

        self.assertEqual(self.report()["new_chats"], 27)


class TestStartingIt(HistoryCase):
    def test_it_needs_messages_on_and_a_token(self):
        enable_chatwoot_bridge(messages_section=0)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        with self.assertRaises(frappe.ValidationError):
            chatwoot_history.start()
        self.assertIn("Messages", chatwoot_history.state()["not_ready"])

    def test_it_starts_once_in_the_background(self):
        with (
            patch.object(chatwoot_history, "is_job_enqueued", return_value=False),
            patch("frappe.enqueue") as enqueue,
        ):
            state = chatwoot_history.start()
        self.assertEqual(enqueue.call_args.args[0], chatwoot_history.JOB)
        self.assertEqual(enqueue.call_args.kwargs["job_id"], chatwoot_history.JOB_ID)
        self.assertEqual(state["status"], "Stopped")  # the patched queue runs nothing
        with (
            patch.object(chatwoot_history, "is_job_enqueued", return_value=True),
            patch("frappe.enqueue") as enqueue,
        ):
            state = chatwoot_history.start()
        enqueue.assert_not_called()
        self.assertEqual((state["status"], state["running"]), ("Copying", True))

    def test_only_system_managers_may_copy(self):
        frappe.set_user(create_user("agent.p366@example.com").name)
        with self.assertRaises(frappe.PermissionError):
            history_api.get_state()
        with self.assertRaises(frappe.PermissionError):
            history_api.start()
