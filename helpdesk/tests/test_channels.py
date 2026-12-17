"""Phase 36.2: one message shape in, one sender out (docs/meta-direct-design.md)."""

import json
import time
from unittest.mock import patch

import frappe

from helpdesk import ai_receptionist, channels, chatwoot_bridge
from helpdesk.api import messages as messages_api
from helpdesk.channels import adapter_for
from helpdesk.channels.direct import ChatwootHistorySender
from helpdesk.chatwoot_bridge import ChatConversation
from helpdesk.test_utils import (
    FakeChannelSender,
    ai_chat_answer,
    connect_fake_channel,
    enable_chatwoot_bridge,
    make_chat_conversation,
    send_fake_channel,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI, ChatwootCase
from helpdesk.tests.test_inbox_purposes import (
    SUMMARY_AI,
    FakeAI,
    PurposesCase,
    reading,
    reply,
)

FILES = [("receipt.png", b"\x89PNG fake", "image/png")]
TEMPLATE = {
    "name": "ticket_update",
    "category": "UTILITY",
    "language": "en",
    "processed_params": {"1": "Anita", "2": "It works again."},
}


class TestChatwootsOldChats(ChatwootCase):
    """Phase 36.6b: a chat Chatwoot carried is history. Nothing can be sent on it until the
    customer writes again on a direct channel (TestTakingOverChatwootsConversation)."""

    def test_its_sender_sends_nothing_and_says_why(self):
        row = make_chat_conversation(self.cid, connection="")
        chat = ChatConversation(row, enable_chatwoot_bridge())
        self.assertEqual(channels.connection_of(row), channels.CHATWOOT)
        self.assertFalse(channels.is_direct(row))
        sender = channels.sender_for(chat)
        self.assertIsInstance(sender, ChatwootHistorySender)
        self.assertFalse(sender.can_answer_as_ai)
        self.assertIsNone(sender.send_text(chat, "Hello again"))
        self.assertIn("Chatwoot, which is switched off", sender.last_error)
        self.assertIsNone(sender.send_template(chat, "Hi", TEMPLATE))
        # a note stays in TBO Support, as on every channel
        self.assertTrue(sender.note(chat, "Called them")["private"])

    def test_a_reply_from_messages_is_refused_in_words(self):
        from helpdesk.api import messages

        enable_chatwoot_bridge(messages_section=1)
        row = make_chat_conversation(self.cid, connection="", status="Resolved")
        with self.assertRaises(frappe.ValidationError) as refused:
            messages.send_message(row.name, "Are you still there?")
        self.assertIn("switched off", str(refused.exception))
        self.assertFalse(
            frappe.db.exists("HD Chat Message", {"conversation": row.name})
        )

    def test_no_connection_reads_chatwoots_old_deliveries(self):
        # the real one: the test channel stands in for channels.adapter_for in these tests
        for source in ("account", "bot", None):
            with self.assertRaises(frappe.ValidationError):
                adapter_for(source)


class TestAdapters(ChatwootCase):
    def test_a_delivery_nobody_reads_fails_with_an_error_log(self):
        name = f"unknown:{self.cid}"
        frappe.get_doc(
            {
                "doctype": "HD Chatwoot Event",
                "event_key": name,
                "event": "message_created",
                "source": "whatsapp",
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


class DirectCase(TicketsCase):
    """Step 7: a message through a directly connected channel (the test-only fake channel)."""

    def setUp(self):
        super().setUp()
        self.account = connect_fake_channel(self, f"Fake WA {self.cid}")
        self.number = f"91{self.cid}"
        self.customer = {
            "id": self.number,
            "name": "Anita Rao",
            "phone": f"+{self.number}",
        }

    def write(self, text, answer=None, mid=None, customer=None):
        """The customer writes on the fake channel while the AI gives `answer`."""
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=answer or ai_chat_answer("We do! What do you need?")
        ):
            return send_fake_channel(
                self.account.name,
                customer or self.customer,
                messages=[
                    {
                        "id": mid or f"fake.in.{frappe.generate_hash(length=10)}",
                        "text": text,
                        "timestamp": time.time(),
                    }
                ],
            )

    def direct_row(self):
        name = frappe.db.get_value(
            "HD Chat Conversation",
            {"channel_key": f"WhatsApp:{self.account.channel_account}:{self.number}"},
        )
        return frappe.get_doc("HD Chat Conversation", name) if name else None

    def kept(self, conversation, **filters):
        return frappe.get_all(
            "HD Chat Message",
            filters={"conversation": conversation, **filters},
            fields=[
                "direction",
                "sender_type",
                "kind",
                "content",
                "chatwoot_message_id",
                "channel_message_id",
                "status",
            ],
            order_by="creation asc",
        )

    def sent(self):
        return [s["text"] for s in FakeChannelSender.outbox]


class TestTheReceptionistOnADirectChannel(DirectCase, PurposesCase):
    """A Messages chat's only AI is the receptionist: its reply goes out on the channel
    directly."""

    def test_the_ais_reply_on_a_direct_channel_is_kept_with_the_channels_id(self):
        ai = FakeAI(
            read=reading(self.sales, 92), answer=reply("We do! What do you need?")
        )
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            send_fake_channel(
                self.account.name,
                self.customer,
                messages=[
                    {
                        "id": "fake.in.receptionist",
                        "text": "Hi, do you do ERPNext?",
                        "timestamp": time.time(),
                    }
                ],
            )
        sent = self.kept(self.direct_row().name, direction="Out")
        self.assertEqual(len(sent), 1)
        self.assertEqual(
            (sent[0].sender_type, sent[0].content, sent[0].status),
            (
                "AI",
                ai_receptionist.DISCLOSURE + "\n\nWe do! What do you need?",
                "Sent",
            ),
        )
        self.assertEqual(
            sent[0].channel_message_id,
            FakeChannelSender.outbox[0]["channel_message_id"],
        )
        self.assertGreaterEqual(sent[0].chatwoot_message_id, channels.FIRST_NUMBER)
        # it went on the fake channel only
        self.assertEqual(self.api.calls, [])


class TestNotesNeverLeave(DirectCase):
    def setUp(self):
        super().setUp()
        self.write("Hi, do you do ERPNext?")
        self.chat = self.direct_row().name
        FakeChannelSender.outbox = []

    def test_a_note_from_the_messages_screen_stays_in_tbo_support(self):
        from helpdesk.api import messages

        kept = messages.send_message(self.chat, "Internal: call him back", private=1)
        self.assertEqual(self.sent(), [])
        self.assertEqual(
            frappe.db.get_value(
                "HD Chat Message", kept["message"], ["kind", "content", "direction"]
            ),
            ("Note", "Internal: call him back", "Out"),
        )
        self.assertEqual(self.api.calls, [])

    def test_a_note_with_files_stays_too(self):
        from helpdesk.channels.direct import DirectSender

        chat = ChatConversation(
            frappe.get_doc("HD Chat Conversation", self.chat),
            frappe.get_single("HD Chatwoot Settings"),
        )
        with patch.object(DirectSender, "deliver") as deliver, patch.object(
            FakeChannelSender, "deliver"
        ) as fake_deliver:
            note = chat.sender.note(chat, "Internal", files=FILES)
        deliver.assert_not_called()
        fake_deliver.assert_not_called()
        self.assertTrue(note["private"])
        self.assertGreaterEqual(note["id"], channels.FIRST_NUMBER)

    def test_a_reply_does_go_out(self):
        from helpdesk.api import messages

        kept = messages.send_message(self.chat, "Hello from TBO")
        self.assertEqual(len(FakeChannelSender.outbox), 1)
        self.assertIn("Hello from TBO", FakeChannelSender.outbox[0]["text"])
        self.assertEqual(
            frappe.db.get_value(
                "HD Chat Message", kept["message"], "channel_message_id"
            ),
            FakeChannelSender.outbox[0]["channel_message_id"],
        )


class TestOneConversationPerCustomer(DirectCase):
    def test_a_second_message_goes_on_in_the_same_conversation(self):
        self.write("Hi")
        self.write("Are you there?")
        rows = frappe.get_all(
            "HD Chat Conversation",
            filters={"messaging_account": self.account.name},
            pluck="name",
        )
        self.assertEqual(len(rows), 1)
        numbers = [m.chatwoot_message_id for m in self.kept(rows[0], direction="In")]
        self.assertEqual(len(numbers), 2)
        self.assertGreater(numbers[1], numbers[0])
        self.assertGreaterEqual(numbers[0], channels.FIRST_NUMBER)

    def test_the_same_message_twice_is_kept_once(self):
        self.assertTrue(self.write("Hi", mid="fake.same").get("queued"))
        self.assertTrue(self.write("Hi", mid="fake.same").get("duplicate"))
        self.assertEqual(len(self.kept(self.direct_row().name, direction="In")), 1)

    def test_a_resolved_conversation_reopens_for_a_person(self):
        self.write("Hi")
        row = self.direct_row()
        frappe.db.set_value("HD Chat Conversation", row.name, "status", "Resolved")
        self.write("One more question")
        # purposes off: never the ERP support chat (the owner, 17 Dec 2026)
        self.assertEqual(self.direct_row().status, "Open")
        self.assertEqual(FakeChannelSender.outbox, [])

    def test_a_batch_logs_each_message(self):
        with patch(AI_CONFIGURED, return_value=False):
            answer = send_fake_channel(
                self.account.name,
                self.customer,
                messages=[
                    {"id": "fake.batch.1", "text": "One", "timestamp": time.time()},
                    {"id": "fake.batch.2", "text": "Two", "timestamp": time.time()},
                ],
            )
        self.assertEqual(
            [d.get("queued") for d in answer["deliveries"]],
            ["fake:fake.batch.1", "fake:fake.batch.2"],
        )


class TestTakingOverChatwootsConversation(DirectCase):
    def test_by_the_customers_id_on_the_channel(self):
        old = make_chat_conversation(
            self.cid,
            # a chat Chatwoot carried
            connection="",
            channel="Channel::Whatsapp",
            channel_customer_id=self.number,
            inbox_id=6,
        )
        self.write("Hi again")
        row = frappe.get_doc("HD Chat Conversation", old.name)
        self.assertEqual(
            (row.connection, row.messaging_account, row.inbox_id, row.conversation_id),
            ("WhatsApp", self.account.name, self.account.inbox_id, self.cid),
        )
        self.assertEqual(self.direct_row().name, old.name)

    def test_on_whatsapp_by_the_stored_number(self):
        old = make_chat_conversation(
            self.cid,
            # a chat Chatwoot carried
            connection="",
            channel="Channel::Whatsapp",
            contact_phone=f"+{self.number[:2]} {self.number[2:]}",
        )
        self.write("Hi again")
        self.assertEqual(self.direct_row().name, old.name)

    def test_another_channels_chat_is_not_taken(self):
        make_chat_conversation(
            self.cid,
            # a chat Chatwoot carried
            connection="",
            channel="Channel::Instagram",
            channel_customer_id=self.number,
        )
        self.write("Hi")
        self.assertNotEqual(self.direct_row().conversation_id, self.cid)


class TestDeliveryTicks(DirectCase):
    def test_a_tick_moves_our_message_forward(self):
        self.write("Hi")
        # our message: a person's reply (purposes off, no AI answers a Messages chat)
        messages_api.send_message(self.direct_row().name, "Hello, how can we help?")
        ours = FakeChannelSender.outbox[0]["channel_message_id"]
        send_fake_channel(
            self.account.name,
            self.customer,
            statuses=[{"id": ours, "status": "delivered"}],
        )
        self.assertEqual(
            frappe.db.get_value(
                "HD Chat Message", {"channel_message_id": ours}, "status"
            ),
            "Delivered",
        )

    def test_a_tick_for_a_message_we_dont_know_changes_nothing(self):
        answer = send_fake_channel(
            self.account.name,
            self.customer,
            statuses=[{"id": "fake.unknown", "status": "read"}],
        )
        self.assertEqual(
            frappe.db.get_value("HD Chatwoot Event", answer["queued"], "status"),
            "Ignored",
        )


class TestAConnectionWithoutItsSender(DirectCase):
    def test_nothing_goes_out_and_the_screen_says_why(self):
        from helpdesk.api import messages

        # Error Log is a MyISAM table: a rollback never removes its rows
        self.addCleanup(
            frappe.db.delete,
            "Error Log",
            {"method": channels.unconnected_text("WhatsApp")},
        )
        self.write("Hi")
        chat = self.direct_row().name
        with patch.dict(channels.SENDERS, clear=True):
            with self.assertRaises(frappe.ValidationError) as refused:
                messages.send_message(chat, "Hello")
        self.assertIn("can't send on WhatsApp", str(refused.exception))
