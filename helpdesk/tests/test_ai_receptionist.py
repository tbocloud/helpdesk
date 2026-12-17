"""TBO Chat's AI receptionist (phase 32, docs/messages.md step 7): its own AI job, the 24-hour
window checked in code, its limits, its last line on Move to Support, and "Is it fixed?"."""

import html
import time
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk import ai_receptionist, chat_messages, chatwoot_bridge
from helpdesk.test_utils import (
    ai_chat_answer,
    create_customer,
    enable_chatwoot_bridge,
    make_chat_conversation,
    make_chatwoot_payload,
    make_ticket,
    send_chatwoot_webhook,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI, ChatwootCase

SENDER_EMAIL = "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.HDTicket.sender_email"
UPDATE = "anita.rao@example.com"


class ReceptionistCase(ChatwootCase):
    def setUp(self):
        # registered first, so it runs after the rollback: the cached settings must not keep
        # this test's limits for the next test
        self.addCleanup(
            frappe.clear_document_cache, "HD Chatwoot Settings", "HD Chatwoot Settings"
        )
        super().setUp()


class TestTheJob(ReceptionistCase):
    def test_the_reply_runs_as_its_own_job(self):
        ai = self.ask_ai(ai_chat_answer("Hi Anita, how can I help?"))
        self.assertEqual(ai.call_args.kwargs["job"], "inbox_reply")
        self.assertEqual(self.api.posted(), ["Hi Anita, how can I help?"])

    def test_its_quality_signals_name_the_job(self):
        start = now_datetime()
        self.ask_ai(ai_chat_answer("Let me get a teammate for you.", "human"))
        self.assertTrue(
            frappe.db.exists(
                "HDS AI Quality Event",
                {"job": "inbox_reply", "kind": "Hand-over", "creation": [">=", start]},
            )
        )

    def test_the_erp_chats_rate_limit_is_not_its_own(self):
        # anonymous chats share the stand-in customer: the ERP chat's per-customer limit would
        # silence them all together
        with patch("helpdesk.copilot.conversation._rate_ok", return_value=False):
            self.ask_ai(ai_chat_answer("Hello!"))
        self.assertEqual(self.api.posted(), ["Hello!"])


class TestTheWindow(ReceptionistCase):
    """The AI never writes after WhatsApp's, Instagram's or Facebook's 24 hours: checked in code."""

    def say(self, hours_ago=0, answer=None, **overrides):
        overrides.setdefault("conversation_id", self.cid)
        overrides.setdefault("message_id", self.mid)
        overrides.setdefault("channel", "Channel::Whatsapp")
        payload = make_chatwoot_payload("message_created", **overrides)
        payload["created_at"] = int(time.time() - hours_ago * 3600)
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=answer or ai_chat_answer("Hello!")
        ) as ai:
            send_chatwoot_webhook("bot", payload)
        return ai

    def test_a_message_answered_after_the_window_gets_no_ai_word(self):
        ai = self.say(hours_ago=25)
        ai.assert_not_called()
        self.assertEqual(self.api.posted(), [])
        # a person has the chat now
        self.assertEqual(self.api.statuses(), ["open"])
        self.assertEqual(self.row().status, "Open")

    def test_a_window_about_to_close_counts_as_closed(self):
        ai = self.say(hours_ago=23.95)
        ai.assert_not_called()
        self.assertEqual(self.api.posted(), [])

    def test_within_the_window_the_ai_answers(self):
        self.say(hours_ago=2)
        self.assertEqual(self.api.posted(), ["Hello!"])

    def test_the_website_chat_has_no_window(self):
        self.say(hours_ago=30, channel="Channel::WebWidget")
        self.assertEqual(self.api.posted(), ["Hello!"])

    def test_no_ai_message_goes_out_once_the_window_has_closed(self):
        enable_chatwoot_bridge(messages_section=1)
        closed = add_to_date(now_datetime(), hours=-1)
        row = make_chat_conversation(
            self.cid,
            status="Pending",
            channel="Channel::Whatsapp",
            window_closes_at=closed,
        )
        chat = chatwoot_bridge.ChatConversation(
            row, frappe.get_single("HD Chatwoot Settings")
        )
        self.assertIsNone(chat.post_as_ai("Are you still there?"))
        chat.hand_off(chatwoot_bridge.handoff_text())
        self.assertEqual(self.api.posted(), [])
        self.assertEqual(self.api.statuses(), ["open"])

    def test_a_message_without_its_time_counts_as_a_closed_window(self):
        payload = make_chatwoot_payload(
            "message_created",
            conversation_id=self.cid,
            message_id=self.mid,
            channel="Channel::Whatsapp",
        )
        payload.pop("created_at", None)
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("Hello!")
        ) as ai:
            send_chatwoot_webhook("bot", payload)
        ai.assert_not_called()
        self.assertEqual(self.api.posted(), [])

    def test_an_unknown_window_counts_as_closed(self):
        # without the Messages section and without the customer's message, nobody knows when
        # the window closes: the AI stays quiet
        row = make_chat_conversation(self.cid, channel="Channel::Instagram")
        chat = chatwoot_bridge.ChatConversation(
            row, frappe.get_single("HD Chatwoot Settings")
        )
        self.assertIsNone(chat.post_as_ai("Hello?"))
        self.assertEqual(self.api.calls, [])


class TestTheLimits(ReceptionistCase):
    def say(self, message_id, conversation_id=None):
        return self.ask_ai(
            ai_chat_answer(f"Answer {message_id}"),
            message_id=message_id,
            conversation_id=conversation_id or self.cid,
        ).call_count

    def test_a_contacts_limit_a_minute_hands_over_without_an_ai_message(self):
        enable_chatwoot_bridge(ai_contact_per_minute=2)
        calls = [self.say(self.mid + n) for n in range(3)]
        self.assertEqual(calls, [1, 1, 0])
        self.assertEqual(
            self.api.posted(), [f"Answer {self.mid}", f"Answer {self.mid + 1}"]
        )
        self.assertEqual(self.api.statuses(), ["open"])

    def test_a_contact_counts_once_across_chats(self):
        enable_chatwoot_bridge(ai_contact_per_day=1)
        self.assertEqual(self.say(self.mid), 1)
        # another conversation of the same Chatwoot contact
        self.assertEqual(self.say(self.mid + 1, conversation_id=self.cid + 1), 0)
        self.assertEqual(self.api.posted(), [f"Answer {self.mid}"])

    def test_the_monthly_cap_hands_over_and_is_told_once(self):
        with patch.object(
            ai_receptionist, "month_answers", return_value=3000
        ), patch.object(frappe, "log_error") as told:
            self.assertEqual(self.say(self.mid), 0)
            self.assertEqual(self.say(self.mid + 1, conversation_id=self.cid + 1), 0)
        self.assertEqual(self.api.posted(), [])
        self.assertEqual(self.api.statuses(), ["open", "open"])
        titles = [c.kwargs.get("title") for c in told.call_args_list]
        self.assertEqual(
            titles.count("TBO Chat's AI receptionist reached its monthly cap"), 1
        )

    def test_two_chats_at_the_last_place_take_it_once(self):
        # the usage log reads 2,999 for a minute: the first call takes the last answer
        enable_chatwoot_bridge(ai_month_cap=3000)
        with patch.object(ai_receptionist, "month_answers", return_value=2999):
            self.assertEqual(self.say(self.mid), 1)
            self.assertEqual(self.say(self.mid + 1, conversation_id=self.cid + 1), 0)
        self.assertEqual(self.api.posted(), [f"Answer {self.mid}"])

    def test_an_answer_the_ai_never_gave_goes_back(self):
        enable_chatwoot_bridge(ai_month_cap=3000)
        with patch.object(
            ai_receptionist, "month_answers", return_value=2999
        ), patch.object(frappe, "log_error"):
            failed = self.ask_ai(
                RuntimeError("the model is down"),
                message_id=self.mid,
                conversation_id=self.cid,
            )
            self.assertEqual(failed.call_count, 1)
            # the failed call's answer went back: the next chat still gets the last one
            self.assertEqual(self.say(self.mid + 1, conversation_id=self.cid + 1), 1)

    def test_a_higher_cap_lets_it_answer(self):
        enable_chatwoot_bridge(ai_month_cap=5000)
        with patch.object(ai_receptionist, "month_answers", return_value=3000):
            self.assertEqual(self.say(self.mid), 1)

    def test_the_month_counts_the_jobs_answers(self):
        before = ai_receptionist.month_answers()
        for job, status in (
            ("inbox_reply", "Success"),
            ("inbox_reply", "Success"),
            ("inbox_reply", "Failed"),
            ("chat", "Success"),
        ):
            frappe.get_doc(
                {
                    "doctype": "HDS AI Usage Log",
                    "model": "test-model",
                    "job": job,
                    "status": status,
                    "input_tokens": 10,
                    "output_tokens": 10,
                }
            ).insert(ignore_permissions=True)
        # counted again after a minute
        self.assertEqual(ai_receptionist.month_answers(), before)
        frappe.cache().delete_keys(ai_receptionist.MONTH_KEY)
        self.assertEqual(ai_receptionist.month_answers(), before + 2)

    def test_a_new_month_starts_from_its_own_count(self):
        # months far ahead, so the real month's counters are never touched
        cache = frappe.cache()
        self.addCleanup(cache.delete_keys, ai_receptionist.MONTH_KEY)
        self.addCleanup(cache.delete_keys, ai_receptionist.MONTH_TAKEN_KEY)
        self.addCleanup(cache.delete_keys, ai_receptionist.CAP_TOLD_KEY)
        cap = frappe._dict(ai_month_cap=2)
        # March reaches the cap in its last seconds
        for _ in range(2):
            log = frappe.get_doc(
                {
                    "doctype": "HDS AI Usage Log",
                    "model": "test-model",
                    "job": "inbox_reply",
                    "status": "Success",
                    "input_tokens": 10,
                    "output_tokens": 10,
                }
            ).insert(ignore_permissions=True)
            log.db_set("creation", "2031-03-31 23:59:50", update_modified=False)
        with patch.object(ai_receptionist, "nowdate", return_value="2031-03-31"):
            self.assertEqual(ai_receptionist.month_answers(), 2)  # counted and cached
        # ten seconds later it is April: March's cached count doesn't start April's
        with patch.object(
            ai_receptionist, "nowdate", return_value="2031-04-01"
        ), patch.object(frappe, "log_error"):
            self.assertTrue(ai_receptionist.reserve_month_answer(cap))
            self.assertTrue(ai_receptionist.reserve_month_answer(cap))
            self.assertFalse(ai_receptionist.reserve_month_answer(cap))

    def test_blank_limits_mean_the_defaults(self):
        blank = frappe._dict(ai_contact_per_minute=0)
        self.assertEqual(ai_receptionist.limit(blank, "ai_contact_per_minute"), 5)
        self.assertEqual(ai_receptionist.limit(blank, "ai_contact_per_day"), 30)
        self.assertEqual(ai_receptionist.limit(blank, "ai_month_cap"), 3000)


class TestMoveToSupport(TicketsCase):
    """The AI's last line when a Messages chat moves to Support; then it stops for good."""

    def move(self, text="The invoice print is wrong", **overrides):
        self.customer_says(text, **overrides)
        self.ticket_name = str(self.row().hd_ticket)
        self.before = len(self.api.calls_to("/messages"))
        chat_messages.move_to_support(self.ticket_name)
        return self.api.calls_to("/messages")[self.before :]

    def test_the_ai_says_its_last_line_and_stops(self):
        posts = self.move()
        self.assertEqual(
            [p["body"]["content"] for p in posts],
            ["Our support team has this now and will update you here."],
        )
        self.assertEqual(posts[0]["token"], "ai-bot-token")
        row = self.row()
        self.assertTrue(row.ai_stopped)
        self.assertFalse(row.email_asked)
        # the bot had the chat: the ticket's people have it now
        self.assertEqual(row.status, "Open")
        self.assertEqual(self.api.statuses()[-1], "open")

    def test_the_line_names_the_customer(self):
        self.customer_says("The invoice print is wrong")
        ticket = str(self.row().hd_ticket)
        customer = create_customer(f"Gulf Traders {self.cid}").name
        frappe.db.set_value("HD Ticket", ticket, "customer", customer)
        chat_messages.move_to_support(ticket)
        self.assertEqual(
            self.api.posted()[-1],
            f"Our support team for {customer} has this now and will update you here.",
        )

    def test_after_the_window_there_is_no_line_but_the_ai_stops(self):
        self.customer_says("The invoice print is wrong")
        frappe.db.set_value(
            "HD Chat Conversation",
            self.row().name,
            "window_closes_at",
            add_to_date(now_datetime(), hours=-1),
        )
        before = len(self.api.posted())
        chat_messages.move_to_support(str(self.row().hd_ticket))
        self.assertEqual(len(self.api.posted()), before)
        self.assertTrue(self.row().ai_stopped)

    def test_the_ai_never_answers_this_chat_again(self):
        self.move()
        frappe.db.set_value(
            "HD Ticket",
            self.ticket_name,
            {"status": "Closed", "status_category": "Resolved"},
        )
        before = len(self.api.posted(private=False))
        ai = self.customer_says(
            "Hello again", message_id=self.mid + 1, status="pending"
        )
        ai.assert_not_called()
        self.assertEqual(len(self.api.posted(private=False)), before)
        self.assertEqual(self.row().status, "Open")

    def test_copilots_progress_lines_and_peoples_replies_still_go(self):
        from helpdesk.copilot import conversation

        # no AI answered this chat (purposes off: a person has it), so no reply made its TBO
        # Chat record: the move makes it, and Copilot's lines still reach the customer
        self.move()
        conversation.tell_stage(
            frappe._dict(ticket=self.ticket_name, name=None),
            "Working on it",
            "We found what is happening and are working on it.",
        )
        self.assertEqual(
            self.api.posted()[-1], "We found what is happening and are working on it."
        )
        chat = chatwoot_bridge.ChatConversation.for_ticket(self.ticket_name)
        self.assertTrue(chat.post_agent_reply("<p>A fix is on its way.</p>"))
        self.assertEqual(self.api.posted()[-1], "A fix is on its way.")

    def test_instagram_asks_once_for_an_email_and_keeps_the_answer(self):
        posts = self.move(channel="Channel::Instagram")
        self.assertEqual(
            posts[0]["body"]["content"],
            "Our support team has this now and will update you here. "
            + ai_receptionist.email_question(),
        )
        self.assertTrue(self.row().email_asked)

        self.customer_says(
            f"Sure, it is {UPDATE.upper()}.",
            message_id=self.mid + 1,
            channel="Channel::Instagram",
            status="open",
        )
        self.assertEqual(self.row().update_email, UPDATE)
        notes = frappe.get_all(
            "HD Ticket Comment",
            filters={"reference_ticket": self.ticket_name},
            pluck="content",
        )
        # the note is escaped HTML; Frappe v15 writes the apostrophe as &apos;
        self.assertTrue(
            any(UPDATE in n and "isn't verified" in html.unescape(n) for n in notes)
        )
        # still the customer's reply on the ticket, as any message after the move
        self.assertTrue(
            frappe.db.exists(
                "Communication",
                {
                    "reference_name": self.ticket_name,
                    "sent_or_received": "Received",
                    "content": ["like", "%Sure, it is%"],
                },
            )
        )
        # the contact's own email stays as Chatwoot says: a typed address is never verified
        self.assertFalse(self.row().contact_email)

    def test_a_known_email_is_not_asked_for(self):
        posts = self.move(channel="Channel::FacebookPage", email=UPDATE)
        self.assertEqual(
            [p["body"]["content"] for p in posts],
            ["Our support team has this now and will update you here."],
        )
        self.assertFalse(self.row().email_asked)

    def test_whatsapp_is_not_asked_for_an_email(self):
        self.move()
        self.assertFalse(self.row().email_asked)


class FixedCase(TicketsCase):
    """A Messages chat moved to Support, about to be resolved."""

    CHANNEL = "Channel::Whatsapp"

    def setUp(self):
        super().setUp()
        self.customer_says("The invoice print is wrong", channel=self.CHANNEL)
        self.ticket_name = str(self.row().hd_ticket)
        chat_messages.move_to_support(self.ticket_name)

    def resolve(self):
        ticket = frappe.get_doc("HD Ticket", self.ticket_name)
        ticket.status = "Resolved"
        ticket.save(ignore_permissions=True)

    def answer(self, text, message_id=None):
        return self.customer_says(
            text,
            message_id=message_id or self.mid + 2,
            channel=self.CHANNEL,
            status="open",
        )

    def ticket_value(self, field):
        return frappe.db.get_value("HD Ticket", self.ticket_name, field)

    def notes(self):
        return frappe.get_all(
            "HD Ticket Comment",
            filters={"reference_ticket": self.ticket_name},
            pluck="content",
        )

    def close_window(self):
        frappe.db.set_value(
            "HD Chat Conversation",
            self.row().name,
            "window_closes_at",
            add_to_date(now_datetime(), hours=-1),
        )


class TestIsItFixed(FixedCase):
    def test_a_meta_chat_is_asked_if_it_is_fixed(self):
        self.resolve()
        self.assertEqual(self.api.posted()[-1], ai_receptionist.fixed_question())
        self.assertTrue(self.row().fixed_asked_at)
        self.assertEqual(self.api.statuses()[-1], "resolved")

    def test_yes_keeps_it_resolved_and_thanks_the_customer(self):
        self.resolve()
        ai = self.answer("Yes!")
        ai.assert_not_called()
        self.assertEqual(self.ticket_value("status_category"), "Resolved")
        self.assertEqual(self.ticket_value("custom_customer_confirmation"), "Confirmed")
        self.assertEqual(
            self.api.posted()[-1],
            "Thank you for confirming. Write here any time you need us.",
        )
        self.assertEqual(self.api.statuses()[-1], "resolved")
        self.assertFalse(self.row().fixed_asked_at)
        # the answer is not a reply on the ticket, which would reopen it
        self.assertFalse(
            frappe.db.exists(
                "Communication",
                {
                    "reference_name": self.ticket_name,
                    "sent_or_received": "Received",
                    "content": ["like", "%Yes!%"],
                },
            )
        )

    def test_no_reopens_it_with_a_note(self):
        self.resolve()
        self.answer("No, the totals are still wrong")
        self.assertNotEqual(self.ticket_value("status_category"), "Resolved")
        self.assertEqual(self.ticket_value("custom_customer_confirmation"), "Reopened")
        self.assertTrue(
            any(
                "Replied NO in the chat: No, the totals are still wrong" in n
                for n in self.notes()
            )
        )
        self.assertEqual(
            self.api.posted()[-1],
            "Thank you. The ticket is open again, and a person from our team is on it.",
        )
        self.assertFalse(self.row().fixed_asked_at)

    def test_anything_else_is_an_ordinary_reply(self):
        self.resolve()
        self.answer("Thanks. What about payroll?")
        self.assertFalse(self.row().fixed_asked_at)
        self.assertNotEqual(self.ticket_value("status_category"), "Resolved")
        self.assertFalse(self.ticket_value("custom_customer_confirmation"))
        self.assertTrue(
            frappe.db.exists(
                "Communication",
                {
                    "reference_name": self.ticket_name,
                    "sent_or_received": "Received",
                    "content": ["like", "%What about payroll%"],
                },
            )
        )

    def test_the_reopened_chat_waits_for_the_answer(self):
        self.resolve()
        # Chatwoot reopens the conversation when the customer writes, maybe before the message
        self.conversation_event(
            "conversation_status_changed", status="open", channel=self.CHANNEL
        )
        self.assertEqual(self.ticket_value("status"), "Resolved")
        self.answer("yes")
        self.assertEqual(self.ticket_value("custom_customer_confirmation"), "Confirmed")

    def test_the_answer_counts_once(self):
        self.resolve()
        self.answer("yes")
        self.answer("yes", message_id=self.mid + 3)
        # the second "yes" is an ordinary message on a closed ticket
        self.assertEqual(
            self.api.posted().count(
                "Thank you for confirming. Write here any time you need us."
            ),
            1,
        )

    def test_after_whatsapps_window_the_question_goes_as_the_template(self):
        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            whatsapp_templates=[
                {
                    "template_name": "tbo_ticket_update",
                    "language": "en",
                    "enabled": 1,
                    "body": "Hi {{1}}, an update on your request: {{2}}",
                }
            ],
            ticket_update_template="tbo_ticket_update",
        )
        self.close_window()
        self.resolve()
        call = self.api.calls_to("/messages")[-1]
        self.assertEqual(
            call["body"]["template_params"]["processed_params"],
            {"1": "Anita", "2": ai_receptionist.fixed_question()},
        )
        self.assertTrue(self.row().fixed_asked_at)

    def test_yes_and_no_in_words(self):
        for text, answer in (
            ("YES", True),
            ("yes it is fixed, thanks", True),
            ("Yep 👍", True),
            ("نعم", True),
            ("no", False),
            ("Not yet", False),
            ("لا", False),
            ("Thanks a lot", None),
            ("", None),
            # a yes that also says it isn't fixed is no answer: the reply reopens the ticket
            ("Fixed? No, it still fails.", None),
            ("yes but it isn't working", None),
            ("Yes, it failed again", None),
        ):
            self.assertEqual(ai_receptionist.yes_or_no(text), answer, text)

    def test_a_yes_that_says_it_still_fails_reopens_the_ticket(self):
        self.resolve()
        self.answer("Fixed? No, it still fails.")
        self.assertNotEqual(self.ticket_value("status"), "Closed")
        self.assertNotEqual(self.ticket_value("status_category"), "Resolved")
        self.assertFalse(self.ticket_value("custom_customer_confirmation"))


class TestTheOldLineWithoutTheSection(ReceptionistCase):
    def test_a_resolved_whatsapp_ticket_says_it_was_resolved(self):
        ticket = make_ticket(
            subject="Chat: payroll export fails",
            raised_by=f"chat-{self.cid}@chat.invalid",
        )
        make_chat_conversation(
            self.cid, hd_ticket=ticket.name, channel="Channel::Whatsapp"
        )
        ticket.reload()
        ticket.status = "Resolved"
        ticket.save()
        self.assertEqual(self.api.posted(), [chatwoot_bridge.resolved_text()])
        self.assertFalse(self.row().fixed_asked_at)


class TestUpdatesAfterTheWindow(FixedCase):
    """Instagram and Facebook take no automatic message after 24 hours: email, or a note."""

    CHANNEL = "Channel::Instagram"

    def setUp(self):
        super().setUp()
        self.close_window()
        self.before = len(self.api.calls_to("/messages"))
        sender = patch(
            SENDER_EMAIL,
            return_value=frappe._dict(
                name="TBO Support Mail", email_id="support@tbo.example.com"
            ),
        )
        sender.start()
        self.addCleanup(sender.stop)
        mail = patch.object(frappe, "sendmail")
        self.mail = mail.start()
        self.addCleanup(mail.stop)

    def chat(self):
        return chatwoot_bridge.ChatConversation.for_ticket(self.ticket_name)

    def mailed(self):
        return [
            c.kwargs
            for c in self.mail.call_args_list
            if c.kwargs.get("recipients") == [UPDATE]
        ]

    def give_email(self):
        frappe.db.set_value(
            "HD Chat Conversation", self.row().name, "update_email", UPDATE
        )

    def test_an_automatic_update_goes_by_email(self):
        self.give_email()
        self.assertFalse(
            self.chat().post_agent_reply(
                "<p>We found the cause.</p>", sender_type="System"
            )
        )
        self.assertEqual(len(self.api.calls_to("/messages")), self.before)
        [mail] = self.mailed()
        self.assertIn("We found the cause.", mail["message"])
        self.assertEqual(mail["reference_name"], self.ticket_name)
        self.assertTrue(
            any(
                f"Chat window closed. Sent by email to {UPDATE}" in n
                for n in self.notes()
            )
        )

    def test_without_an_email_the_ticket_says_update_by_email(self):
        self.assertFalse(
            self.chat().post_agent_reply(
                "<p>We found the cause.</p>", sender_type="System"
            )
        )
        self.assertEqual(len(self.api.calls_to("/messages")), self.before)
        self.assertEqual(self.mailed(), [])
        self.assertTrue(
            any(
                "Chat window closed. Update by email." in n
                and "We found the cause." in n
                for n in self.notes()
            )
        )

    def test_a_stage_noted_on_the_ticket_stays_undelivered_and_is_noted_once(self):
        from helpdesk.copilot import conversation

        doc = frappe._dict(ticket=self.ticket_name, chat="test")
        stage = MagicMock(kind="Stage", text="We found the cause.")
        # tried, then tried again by the five-minute resend
        self.assertFalse(conversation._deliver_to_tbo_chat(doc, stage))
        self.assertFalse(conversation._deliver_to_tbo_chat(doc, stage))
        stage.db_set.assert_not_called()
        self.assertEqual(
            len([n for n in self.notes() if "We found the cause." in n]), 1
        )

    def test_a_stage_that_went_by_email_is_delivered(self):
        from helpdesk.copilot import conversation

        self.give_email()
        stage = MagicMock(kind="Stage", text="We found the cause.")
        self.assertTrue(
            conversation._deliver_to_tbo_chat(
                frappe._dict(ticket=self.ticket_name, chat="test"), stage
            )
        )
        stage.db_set.assert_called_once_with("delivered", 1, update_modified=False)

    def test_a_persons_reply_is_not_emailed_by_the_chat(self):
        self.give_email()
        self.assertFalse(
            self.chat().post_agent_reply("<p>Hi Anita</p>", author="Administrator")
        )
        self.assertEqual(self.mailed(), [])
        self.assertTrue(
            any("Chat window closed. Update by email." in n for n in self.notes())
        )

    def test_the_resolved_ticket_is_told_by_email_without_the_question(self):
        self.give_email()
        self.resolve()
        self.assertEqual(len(self.api.calls_to("/messages")), self.before)
        [mail] = self.mailed()
        self.assertIn("This has been resolved", mail["message"])
        self.assertNotIn("Reply YES or NO", mail["message"])
        self.assertFalse(self.row().fixed_asked_at)

    def test_facebook_too(self):
        frappe.db.set_value(
            "HD Chat Conversation", self.row().name, "channel", "Channel::FacebookPage"
        )
        self.give_email()
        self.chat().post_agent_reply("<p>Fixed tonight.</p>", sender_type="System")
        self.assertEqual(len(self.api.calls_to("/messages")), self.before)
        self.assertEqual(len(self.mailed()), 1)


class TestTheJobsSettingsMove(ReceptionistCase):
    """The patch: TBO Chat keeps the models the job `chat` chose for it."""

    def setUp(self):
        super().setUp()
        self.addCleanup(
            frappe.clear_document_cache, "HDS Hub Settings", "HDS Hub Settings"
        )
        frappe.db.delete(
            "HDS AI Job",
            {"parenttype": "HDS Hub Settings", "job": ["in", ["chat", "inbox_reply"]]},
        )

    def add_row(self, job, **values):
        frappe.get_doc(
            {
                "doctype": "HDS AI Job",
                "parent": "HDS Hub Settings",
                "parenttype": "HDS Hub Settings",
                "parentfield": "ai_jobs",
                "idx": 90,
                "job": job,
                **values,
            }
        ).db_insert()

    def rows(self, job):
        return frappe.get_all(
            "HDS AI Job",
            filters={"parenttype": "HDS Hub Settings", "job": job},
            fields=["openai_model", "allow_fallback"],
        )

    def test_the_chat_jobs_choices_are_copied_once(self):
        from helpdesk.patches.v16_0_3 import inbox_reply_from_chat

        self.add_row("chat", openai_model="gpt-6-luna", allow_fallback="Off")
        inbox_reply_from_chat.execute()
        inbox_reply_from_chat.execute()
        self.assertEqual(
            self.rows("inbox_reply"),
            [{"openai_model": "gpt-6-luna", "allow_fallback": "Off"}],
        )

    def test_nothing_without_a_choice_for_chat(self):
        from helpdesk.patches.v16_0_3 import inbox_reply_from_chat

        inbox_reply_from_chat.execute()
        self.assertEqual(self.rows("inbox_reply"), [])
