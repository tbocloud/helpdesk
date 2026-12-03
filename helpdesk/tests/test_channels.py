"""Phase 36.2: one message shape in, one sender out (docs/meta-direct-design.md)."""

import json

import frappe

from helpdesk import channels, chatwoot_bridge
from helpdesk.channels import ChatRef
from helpdesk.channels.chatwoot import ChatwootAdapter, ChatwootSender
from helpdesk.chatwoot_bridge import ChatConversation, ChatwootClient
from helpdesk.test_utils import (
    enable_chatwoot_bridge,
    make_chat_conversation,
    make_chatwoot_payload,
)
from helpdesk.tests.test_chatwoot_bridge import ChatwootCase

FILES = [("receipt.png", b"\x89PNG fake", "image/png")]
TEMPLATE = {
    "name": "ticket_update",
    "category": "UTILITY",
    "language": "en",
    "processed_params": {"1": "Anita", "2": "It works again."},
}


class TestChatwootSender(ChatwootCase):
    """The Chatwoot sender makes exactly the request of the client call it replaces."""

    def setUp(self):
        super().setUp()
        self.settings = enable_chatwoot_bridge(whatsapp_inbox_id=6)
        self.client = ChatwootClient(self.settings)
        self.sender = ChatwootSender(self.client)
        self.chat = ChatRef(self.cid)

    def assertSameRequests(self, through_client, through_sender):
        self.api.calls.clear()
        expected_answer = through_client()
        expected = list(self.api.calls)
        self.api.calls.clear()
        answer = through_sender()
        self.assertEqual(self.api.calls, expected)
        self.assertTrue(expected)
        return expected_answer, answer

    def test_text_as_a_person_and_as_the_ai(self):
        self.assertSameRequests(
            lambda: self.client.post_message(self.cid, "Hello"),
            lambda: self.sender.send_text(self.chat, "Hello"),
        )
        self.assertSameRequests(
            lambda: self.client.post_message(self.cid, "Hi, I'm TBO AI.", as_bot=True),
            lambda: self.sender.send_text(self.chat, "Hi, I'm TBO AI.", as_ai=True),
        )

    def test_files_and_notes(self):
        self.assertSameRequests(
            lambda: self.client.post_files(self.cid, "The receipt", FILES),
            lambda: self.sender.send_files(self.chat, "The receipt", FILES),
        )
        self.assertSameRequests(
            lambda: self.client.post_message(self.cid, "Internal", private=True),
            lambda: self.sender.note(self.chat, "Internal"),
        )
        self.assertSameRequests(
            lambda: self.client.post_files(self.cid, "Internal", FILES, private=True),
            lambda: self.sender.note(self.chat, "Internal", files=FILES),
        )

    def test_template_status_team_and_labels(self):
        self.assertSameRequests(
            lambda: self.client.post_template(self.cid, "Hi Anita", TEMPLATE),
            lambda: self.sender.send_template(self.chat, "Hi Anita", TEMPLATE),
        )
        for as_ai in (False, True):
            self.assertSameRequests(
                lambda as_ai=as_ai: self.client.toggle_status(
                    self.cid, "open", as_bot=as_ai
                ),
                lambda as_ai=as_ai: self.sender.set_status(
                    self.chat, "open", as_ai=as_ai
                ),
            )
        self.assertSameRequests(
            lambda: self.client.assign_team(self.cid, 4, as_bot=True),
            lambda: self.sender.assign_team(self.chat, 4, as_ai=True),
        )
        self.assertSameRequests(
            lambda: self.client.set_labels(self.cid, ["sales"]),
            lambda: self.sender.set_labels(self.chat, ["sales"]),
        )

    def test_history_and_templates(self):
        self.api.messages = [{"id": 2}, {"id": 1}]
        self.assertSameRequests(
            lambda: self.client.get_messages(self.cid),
            lambda: self.sender.history(self.chat),
        )
        self.assertEqual(self.sender.history(self.chat), [{"id": 2}, {"id": 1}])
        self.api.answers["GET /inboxes/6"] = {
            "message_templates": [{"name": "hello_world"}]
        }
        self.assertSameRequests(
            lambda: self.client.get_inbox(6),
            lambda: self.sender.templates(self.settings),
        )
        self.assertEqual(
            self.sender.templates(self.settings), [{"name": "hello_world"}]
        )

    def test_nothing_from_chatwoot_reads_as_none_or_empty(self):
        self.api.fail = True
        self.assertIsNone(self.sender.send_text(self.chat, "Hello"))
        self.assertEqual(self.sender.history(self.chat), [])
        self.assertIsNone(self.sender.templates(self.settings))

    def test_outreach_finds_the_contact_and_opens_a_conversation(self):
        self.api.answers["GET /contacts/search?q=%2B919876543210"] = {"payload": []}
        self.api.answers["POST /contacts"] = {"payload": {"contact": {"id": 41}}}
        self.api.answers["POST /conversations"] = {"id": 77}
        chat = self.sender.start_chat(self.settings, "+919876543210", "Ravi")
        self.assertEqual((chat.conversation_id, chat.contact_id), (77, 41))
        self.api.calls.clear()
        chat = self.sender.start_chat(self.settings, "+919876543210", "Ravi", 41, 77)
        # the ids the ERP remembers need no call
        self.assertEqual((chat.conversation_id, chat.contact_id), (77, 41))
        self.assertEqual(self.api.calls, [])

    def test_the_bot_token_decides_whether_the_ai_answers(self):
        self.assertTrue(self.sender.can_answer_as_ai)
        settings = enable_chatwoot_bridge(bot_access_token="")
        self.assertFalse(ChatwootSender(ChatwootClient(settings)).can_answer_as_ai)


class TestSenderFor(ChatwootCase):
    def test_a_chat_without_a_connection_is_chatwoots(self):
        row = make_chat_conversation(self.cid)
        chat = ChatConversation(row, enable_chatwoot_bridge())
        self.assertEqual(channels.connection_of(row), channels.CHATWOOT)
        sender = channels.sender_for(chat)
        self.assertIsInstance(sender, ChatwootSender)
        self.assertIs(sender.client, chat.client)


class TestChatwootAdapter(ChatwootCase):
    def test_chatwoots_webhooks_are_read_by_its_adapter(self):
        for source in ("account", "bot", None):
            adapter = channels.adapter_for(source)
            self.assertIsInstance(adapter, ChatwootAdapter)
        payload = make_chatwoot_payload("message_created", conversation_id=self.cid)
        self.assertEqual(
            channels.adapter_for("account").to_shape("message_created", payload),
            [("message_created", payload)],
        )

    def test_a_delivery_nobody_reads_fails_with_an_error_log(self):
        name = f"unknown:{self.cid}"
        frappe.get_doc(
            {
                "doctype": "HD Chatwoot Event",
                "event_key": name,
                "event": "message_created",
                "source": "bot",
                "status": "Queued",
                "payload": json.dumps({}),
            }
        ).insert(ignore_permissions=True)
        frappe.db.set_value("HD Chatwoot Event", name, "source", "carrier-pigeon")
        # Error Log is a MyISAM table: a rollback never removes its rows
        self.addCleanup(
            frappe.db.delete,
            "Error Log",
            {"reference_doctype": "HD Chatwoot Event", "reference_name": name},
        )
        chatwoot_bridge.process_event(name)
        self.assertEqual(
            frappe.db.get_value("HD Chatwoot Event", name, "status"), "Failed"
        )
