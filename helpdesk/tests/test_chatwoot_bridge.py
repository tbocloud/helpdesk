import random
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import chatwoot_bridge
from helpdesk.test_utils import (
    ai_chat_answer,
    create_contact,
    create_customer,
    enable_chatwoot_bridge,
    get_chat_conversation,
    make_chat_conversation,
    make_chatwoot_payload,
    make_phone_contact,
    make_ticket,
    send_chat_event,
    use_test_channel,
)

# the bot's replies come from the customer chat's engine (helpdesk.copilot.conversation)
CALL_AI = "helpdesk.ai_engine.call_haiku"
AI_CONFIGURED = "helpdesk.chatwoot_bridge.is_ai_configured"


class ChatwootCase(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, "Administrator")
        commit = patch.object(frappe.db, "commit")
        commit.start()
        self.addCleanup(commit.stop)

        enable_chatwoot_bridge()
        # the AI receptionist's limits (Redis) count every test's answers: each test starts afresh
        from helpdesk import ai_receptionist

        for key in ai_receptionist.CACHE_KEYS:
            frappe.cache().delete_keys(key)
            self.addCleanup(frappe.cache().delete_keys, key)
        # other tests' rows must never collide with ours; message ids stay within an Int column
        self.cid = random.randint(10**6, 10**8)
        # a customer's message numbers come after the ones TBO Support gave what it sent (the
        # database sequence, from 1,000,000,000), as on a live channel; within an Int column
        self.mid = 2_000_000_000 + self.cid
        # the test channel (phase 36.6b): chats in the shape, what TBO Support sends recorded
        self.api = use_test_channel(self)

    def message(self, **overrides):
        overrides.setdefault("conversation_id", self.cid)
        overrides.setdefault("message_id", self.mid)
        return send_chat_event(make_chatwoot_payload("message_created", **overrides))

    def conversation_event(self, event, **overrides):
        overrides.setdefault("conversation_id", self.cid)
        return send_chat_event(make_chatwoot_payload(event, **overrides))

    def ask_ai(self, answer, **overrides):
        """Sends a customer message while the AI gives `answer` (a return value or an exception)."""
        mock = {"side_effect": answer} if isinstance(answer, Exception) else {}
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=answer, **mock
        ) as ai:
            self.message(**overrides)
        return ai

    def row(self):
        return get_chat_conversation(self.cid)

    def placeholder(self):
        return f"chat-{self.cid}@chat.invalid"


class TestReceiving(ChatwootCase):
    def test_a_delivery_is_queued_and_its_chat_kept(self):
        result = self.conversation_event("conversation_created")
        self.assertTrue(result.get("queued"))
        self.assertTrue(self.row())

    def test_the_same_message_twice_is_handled_once(self):
        # a channel's retry carries the same message again
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("Hi Anita, how can I help?")
        ) as ai:
            self.assertTrue(self.message().get("queued"))
            self.assertTrue(self.message().get("duplicate"))
        self.assertEqual(ai.call_count, 1)
        self.assertEqual(self.api.posted(), ["Hi Anita, how can I help?"])

    def test_event_is_retried_after_racing_its_sibling(self):
        race = frappe.DuplicateEntryError("Contact", "Anita Rao", None)
        with patch.object(
            chatwoot_bridge.ChatwootEvent, "handle", side_effect=[race, True]
        ) as handle, patch("helpdesk.chatwoot_bridge.start_fresh_transaction"):
            queued = self.conversation_event("conversation_created").get("queued")
        self.assertEqual(handle.call_count, 2)
        self.assertEqual(
            frappe.db.get_value("HD Chatwoot Event", queued, "status"), "Processed"
        )

    def test_event_fails_when_the_race_repeats(self):
        race = frappe.DuplicateEntryError("Contact", "Anita Rao", None)
        with patch.object(
            chatwoot_bridge.ChatwootEvent, "handle", side_effect=race
        ) as handle, patch("helpdesk.chatwoot_bridge.start_fresh_transaction"):
            queued = self.conversation_event("conversation_created").get("queued")
        self.assertEqual(handle.call_count, 2)
        self.assertEqual(
            frappe.db.get_value("HD Chatwoot Event", queued, "status"), "Failed"
        )

    def test_outgoing_messages_and_notes_get_no_answer(self):
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI) as ai:
            for n, values in enumerate(
                (
                    {"message_type": "outgoing", "sender_type": "user"},
                    {"private": True, "sender_type": "user"},
                    {"message_type": "outgoing", "sender_type": "agent_bot"},
                )
            ):
                queued = self.message(message_id=self.mid + n, **values).get("queued")
                self.assertEqual(
                    frappe.db.get_value("HD Chatwoot Event", queued, "status"),
                    "Ignored",
                )
        ai.assert_not_called()
        self.assertEqual(self.api.calls, [])


class TestAIFirstReply(ChatwootCase):
    def test_answer_is_posted_as_the_bot(self):
        self.ask_ai(
            ai_chat_answer("Go to Print Settings and pick the Standard format."),
            content="How do I change the invoice print format?",
        )
        sent = self.api.sent("text")
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0]["as_ai"])
        self.assertEqual(
            sent[0]["text"], "Go to Print Settings and pick the Standard format."
        )
        row = self.row()
        self.assertEqual(row.ai_reply_count, 1)
        self.assertEqual(row.status, "Pending")
        self.assertFalse(row.hd_ticket)
        self.assertEqual(self.api.statuses(), [])

    def test_unknown_urls_are_removed_from_the_answer(self):
        self.ask_ai(
            ai_chat_answer("See https://phish.example.com/login for the steps.")
        )
        self.assertEqual(self.api.posted(), ["See for the steps."])

    def test_ticket_action_creates_linked_ticket_and_hands_off(self):
        self.ask_ai(
            ai_chat_answer(
                "Thanks, our team will look into the VAT on your invoices.",
                "ticket",
                ticket_subject="Invoice print shows wrong VAT",
                ticket_summary="VAT on printed invoices is 5% instead of 15%.",
            ),
            content="All my invoices print the wrong VAT amount.",
        )
        row = self.row()
        self.assertTrue(row.hd_ticket)
        self.assertEqual(row.status, "Open")
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        self.assertEqual(ticket.subject, "Invoice print shows wrong VAT")
        self.assertEqual(ticket.raised_by, self.placeholder())
        self.assertIn("5% instead of 15%", ticket.description)
        self.assertIn("All my invoices print the wrong VAT amount.", ticket.description)

        posted = self.api.posted()
        self.assertEqual(len(posted), 1)
        self.assertIn(f"#{ticket.name}", posted[0])
        self.assertTrue(posted[0].startswith("Thanks, our team"))
        self.assertEqual(self.api.statuses(), ["open"])
        # the opening message is the customer's, not the Administrator who ran the job
        opening = frappe.get_all(
            "Communication",
            filters={"reference_doctype": "HD Ticket", "reference_name": ticket.name},
            fields=["sender", "sent_or_received"],
        )
        self.assertEqual(
            opening, [{"sender": self.placeholder(), "sent_or_received": "Received"}]
        )

    def test_ai_failure_hands_off_politely(self):
        self.ask_ai(Exception("provider down"))
        self.assertEqual(self.api.posted(), [chatwoot_bridge.failure_text()])
        self.assertEqual(self.api.statuses(), ["open"])
        self.assertEqual(self.row().status, "Open")

    def test_unreadable_answer_hands_off(self):
        self.ask_ai({"response": {"raw_response": "", "parse_error": True}})
        self.assertEqual(self.api.posted(), [chatwoot_bridge.failure_text()])
        self.assertEqual(self.api.statuses(), ["open"])

    def test_human_action_hands_off_without_ticket(self):
        self.ask_ai(ai_chat_answer("Let me get a teammate for you.", "human"))
        self.assertEqual(self.api.posted(), ["Let me get a teammate for you."])
        self.assertEqual(self.api.statuses(), ["open"])
        self.assertFalse(self.row().hd_ticket)

    def test_reply_cap_hands_off_without_asking_the_ai(self):
        make_chat_conversation(self.cid, status="Pending", ai_reply_count=6)
        ai = self.ask_ai(ai_chat_answer("One more answer."))
        ai.assert_not_called()
        self.assertEqual(self.api.posted(), [chatwoot_bridge.handoff_text()])
        self.assertEqual(self.api.statuses(), ["open"])

    def test_chats_handled_by_people_get_no_ai_reply(self):
        ai = self.ask_ai(ai_chat_answer("Hello!"), status="open")
        ai.assert_not_called()
        self.assertEqual(self.api.calls, [])


class TestTheSharedEngine(ChatwootCase):
    """The bot answers through the customer chat's engine (Copilot Phase 5): the same checks, the same budget."""

    ARTICLE = {
        "name": "print-format",
        "title": "Change the print format",
        "url": "https://tbo.example.com/helpdesk/kb-public/articles/print-format",
        "excerpt": "Open Print Settings and pick the format.",
    }

    def test_an_answer_quotes_a_matching_article_with_its_link(self):
        with patch(
            "helpdesk.chatwoot_bridge.find_related_articles",
            return_value=[self.ARTICLE],
        ):
            self.ask_ai(
                {
                    "response": {
                        "next": "answer",
                        "text": "Open Print Settings and pick the format: "
                        + self.ARTICLE["url"],
                        "sources": ["print-format"],
                    },
                    "cost": 0.003,
                }
            )
        self.assertEqual(
            self.api.posted(),
            ["Open Print Settings and pick the format: " + self.ARTICLE["url"]],
        )
        chat = frappe.get_doc(
            "HDS Conversation", {"chat": self.row().name, "channel": "TBO Chat"}
        )
        self.assertAlmostEqual(chat.cost_usd, 0.003)  # counted in the AI budget

    def test_an_answer_without_a_source_becomes_the_offer_to_raise_a_ticket(self):
        self.ask_ai(
            {
                "response": {
                    "next": "answer",
                    "text": "Just delete it.",
                    "sources": ["nope"],
                }
            }
        )
        self.assertIn("I couldn't find this in our guides", self.api.posted()[0])

    def test_copilots_stages_reach_the_chat_of_its_ticket(self):
        from helpdesk.copilot import conversation

        self.ask_ai(
            ai_chat_answer(
                "Thanks, our team will look into it.",
                "ticket",
                ticket_subject="Invoice print shows wrong VAT",
                ticket_summary="VAT on printed invoices is 5% instead of 15%.",
            )
        )
        ticket = self.row().hd_ticket
        conversation.tell_stage(
            frappe._dict(ticket=ticket, name=None),
            "Working on it",
            "We found what is happening and are working on it.",
        )
        self.assertIn(
            "We found what is happening and are working on it.", self.api.posted()[-1]
        )


class TestTicketSync(ChatwootCase):
    def setUp(self):
        super().setUp()
        self.ticket = make_ticket(
            subject="Chat: payroll export fails",
            raised_by=f"chat-{self.cid}@chat.invalid",
        )
        make_chat_conversation(self.cid, hd_ticket=self.ticket.name)

    def received(self):
        return frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": self.ticket.name,
                "sent_or_received": "Received",
                "content": ("like", "%still broken%"),
            },
            pluck="communication_medium",
        )

    def test_agent_reply_is_posted_to_the_chat_without_email(self):
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        self.ticket.reply_via_agent(
            message='<p>Please update to <a href="https://tbo.example.com/fix">the fix</a>.</p>',
            to=self.placeholder(),
        )
        sent = self.api.sent("text")
        self.assertEqual(len(sent), 1)
        self.assertFalse(sent[0]["as_ai"])
        self.assertEqual(
            sent[0]["text"], "Please update to [the fix](https://tbo.example.com/fix)."
        )
        self.assertFalse(
            frappe.db.exists("Email Queue Recipient", {"recipient": self.placeholder()})
        )

    def test_customer_message_becomes_a_ticket_reply_once(self):
        self.message(content="It is still broken today.", status="open")
        self.message(content="It is still broken today.", status="open")
        self.assertEqual(self.received(), ["Chat"])
        self.assertEqual(self.row().last_synced_message_id, self.mid)
        # nothing echoes back to the chat, and no AI answers a linked chat
        self.assertEqual(self.api.calls, [])

    def test_messages_already_on_the_ticket_are_skipped(self):
        frappe.db.set_value(
            "HD Chat Conversation", self.row().name, "last_synced_message_id", self.mid
        )
        self.message(content="It is still broken today.", status="open")
        self.assertEqual(self.received(), [])

    def test_resolved_ticket_resolves_the_chat(self):
        self.ticket.reload()
        self.ticket.status = "Resolved"
        self.ticket.save()
        self.assertEqual(self.api.posted(), [chatwoot_bridge.resolved_text()])
        self.assertEqual(self.api.statuses(), ["resolved"])
        self.assertEqual(self.row().status, "Resolved")

    def test_reopened_chat_reopens_the_ticket(self):
        frappe.db.set_value(
            "HD Ticket",
            self.ticket.name,
            {"status": "Resolved", "status_category": "Resolved"},
        )
        self.conversation_event("conversation_status_changed", status="open")
        # the reopen status is a setting (Open by default)
        self.assertNotEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "status_category"),
            "Resolved",
        )

    def test_closed_ticket_stays_closed(self):
        frappe.db.set_value(
            "HD Ticket",
            self.ticket.name,
            {"status": "Closed", "status_category": "Resolved"},
        )
        self.conversation_event("conversation_status_changed", status="open")
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket.name, "status"), "Closed"
        )
        self.message(content="It is still broken today.", status="open")
        self.assertEqual(self.received(), [])
        self.assertFalse(self.row().hd_ticket)
        notes = self.api.posted(private=True)
        self.assertEqual(len(notes), 1)
        self.assertIn(f"#{self.ticket.name} is closed", notes[0])


class TestContactMatching(ChatwootCase):
    def test_matches_contact_and_customer_by_email(self):
        contact = create_contact("Meera", "meera@chatwoot-match.example", user=False)[
            "contact"
        ]
        customer = create_customer(
            "Chatwoot Match Traders", contacts=[{"contact_name": contact}]
        )
        self.conversation_event(
            "conversation_created", email="Meera@chatwoot-match.example"
        )
        row = self.row()
        self.assertEqual(row.contact, contact)
        self.assertEqual(row.hd_customer, customer.name)
        self.assertEqual(row.contact_email, "meera@chatwoot-match.example")

    def test_matches_contact_by_phone_in_another_format(self):
        contact = make_phone_contact("Faisal", "058-765-4329")
        self.conversation_event(
            "conversation_created",
            phone="+971587654329",
            channel="Channel::Whatsapp",
        )
        row = self.row()
        self.assertEqual(row.contact, contact.name)
        self.assertTrue(row.identity_verified)

    def test_unknown_contact_is_created_under_the_default_customer(self):
        customer = create_customer("Chatwoot Website Visitors")
        enable_chatwoot_bridge(default_customer=customer.name)
        email = f"visitor-{self.cid}@chatwoot-new.example"
        self.conversation_event("conversation_created", name="Ravi K", email=email)
        row = self.row()
        self.assertTrue(row.contact)
        self.assertEqual(frappe.db.get_value("Contact", row.contact, "email_id"), email)
        self.assertEqual(row.hd_customer, customer.name)
        self.assertIn(
            row.contact,
            [
                c.contact_name
                for c in frappe.get_doc("HD Customer", customer.name).contacts
            ],
        )
        self.assertFalse(row.identity_verified)

    def test_anonymous_visitor_creates_no_contact(self):
        self.conversation_event("conversation_created")
        row = self.row()
        self.assertFalse(row.contact)
        self.assertFalse(row.hd_customer)
