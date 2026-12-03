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
    send_chatwoot_webhook,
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


def make_messaging_account(name: str, connection: str = "WhatsApp", **values):
    """An HD Messaging Account (phase 36.2): off, with its Channels row."""
    return frappe.get_doc(
        {
            "doctype": "HD Messaging Account",
            "account_name": name,
            "connection": connection,
            "channel_account": values.pop("channel_account", f"{name}-id"),
            **values,
        }
    ).insert(ignore_permissions=True)


class SchemaCase(ChatwootCase):
    def setUp(self):
        # registered first, so it runs after the rollback: the cached settings must not keep
        # this test's Channels rows
        self.addCleanup(
            frappe.clear_document_cache, "HD Chatwoot Settings", "HD Chatwoot Settings"
        )
        super().setUp()


class TestNumbers(SchemaCase):
    def test_direct_numbers_start_above_chatwoots_and_grow(self):
        first, second = channels.next_number(), channels.next_number()
        self.assertGreaterEqual(first, channels.FIRST_NUMBER)
        self.assertGreater(second, first)


class TestChatwootRowsStayChatwoots(SchemaCase):
    def test_a_chatwoot_chat_has_no_connection_and_keeps_the_customers_id(self):
        payload = make_chatwoot_payload(
            "message_created", conversation_id=self.cid, message_id=self.mid
        )
        payload["conversation"]["contact_inbox"] = {"source_id": "919876543210"}
        send_chatwoot_webhook("account", payload)
        row = frappe.get_doc(
            "HD Chat Conversation", {"conversation_id": self.cid}
        ).as_dict()
        self.assertFalse(row.connection)
        self.assertEqual(row.channel_customer_id, "919876543210")
        self.assertFalse(row.channel_key)
        self.assertEqual(channels.connection_of(row), channels.CHATWOOT)


class TestMessagingAccount(SchemaCase):
    def channels_row(self, account, settings=None):
        settings = settings or frappe.get_single("HD Chatwoot Settings")
        return next(r for r in settings.inboxes if r.messaging_account == account.name)

    def test_an_account_gets_its_channels_row_switched_off(self):
        account = make_messaging_account(f"WA {self.cid}")
        self.assertGreaterEqual(account.inbox_id, channels.FIRST_NUMBER)
        row = self.channels_row(account)
        self.assertEqual(
            (row.inbox_id, row.inbox_name, row.channel_type),
            (account.inbox_id, account.account_name, "Channel::Whatsapp"),
        )
        self.assertEqual((row.in_messages, row.ai_replies), (0, 0))

    def test_an_account_is_connected_once(self):
        make_messaging_account(f"WA {self.cid}", channel_account="555")
        with self.assertRaises(frappe.ValidationError):
            make_messaging_account(f"WA2 {self.cid}", channel_account="555")

    def test_a_direct_row_never_changes_the_rule_for_tbo_chats_inboxes(self):
        from helpdesk import chat_messages

        enable_chatwoot_bridge(messages_section=1, inboxes=[])
        account = make_messaging_account(f"WA {self.cid}")
        settings = frappe.get_single("HD Chatwoot Settings")
        # no TBO Chat inbox loaded yet: every one but email is in, as before
        self.assertTrue(
            chat_messages.in_messages_inbox(settings, 3, "Channel::WebWidget")
        )
        self.assertFalse(chat_messages.in_messages_inbox(settings, 4, "Channel::Email"))
        # the account's own row says it: off until an admin ticks it
        self.assertFalse(
            chat_messages.in_messages_inbox(
                settings, account.inbox_id, "Channel::Whatsapp"
            )
        )
        self.channels_row(account, settings).in_messages = 1
        settings.save(ignore_permissions=True)
        self.assertTrue(
            chat_messages.in_messages_inbox(
                settings, account.inbox_id, "Channel::Whatsapp"
            )
        )

    def test_the_list_condition_follows_the_same_rule(self):
        from helpdesk import chat_messages

        enable_chatwoot_bridge(messages_section=1, inboxes=[])
        account = make_messaging_account(f"WA {self.cid}")
        web = make_chat_conversation(self.cid, inbox_id=3)
        direct = make_chat_conversation(
            self.cid + 1, inbox_id=account.inbox_id, channel="Channel::Whatsapp"
        )
        settings = frappe.get_single("HD Chatwoot Settings")

        def listed():
            chat = frappe.qb.DocType("HD Chat Conversation")
            return set(
                frappe.qb.from_(chat)
                .select(chat.name)
                .where(chat.name.isin([web.name, direct.name]))
                .where(chat_messages.inbox_condition(chat, settings))
                .run(pluck=True)
            )

        self.assertEqual(listed(), {web.name})
        self.channels_row(account, settings).in_messages = 1
        settings.save(ignore_permissions=True)
        self.assertEqual(listed(), {web.name, direct.name})

    def test_load_inboxes_keeps_the_direct_rows(self):
        from helpdesk import chat_messages

        account = make_messaging_account(f"WA {self.cid}")
        self.api.answers["GET /inboxes"] = {
            "payload": [
                {"id": 3, "name": "Website", "channel_type": "Channel::WebWidget"}
            ]
        }
        chat_messages.load_inboxes()
        settings = frappe.get_single("HD Chatwoot Settings")
        self.assertEqual(
            sorted(row_key(r) for r in settings.inboxes),
            sorted([(3, ""), (account.inbox_id, account.name)]),
        )


def row_key(row) -> tuple:
    return (int(row.inbox_id), row.messaging_account or "")


class TestChannelMessageId(SchemaCase):
    def test_a_message_keeps_the_channels_own_id(self):
        from helpdesk import chat_messages

        settings = enable_chatwoot_bridge(messages_section=1, inboxes=[])
        chat = ChatConversation(make_chat_conversation(self.cid), settings)
        number = channels.next_number()
        kept = chat_messages.keep(
            chat,
            {
                "id": number,
                "channel_message_id": "wamid.TEST" + str(number),
                "content": "Hello",
                "message_type": "incoming",
                "sender": {"type": "contact"},
            },
        )
        self.assertEqual(
            frappe.db.get_value("HD Chat Message", kept, "channel_message_id"),
            "wamid.TEST" + str(number),
        )
