"""Messages, step 7 (docs/messages.md): which inboxes feed Messages, the response target, the
signature on replies, and spam."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

from helpdesk import chat_messages, chatwoot_bridge
from helpdesk.test_utils import (
    enable_chatwoot_bridge,
    make_agent,
    make_chatwoot_payload,
    make_team,
    send_chatwoot_webhook,
)
from helpdesk.tests.test_chat_messages import MESSAGE, TicketsCase, epoch, kept

CONVERSATION = "HD Chat Conversation"
# the live TBO Chat's inboxes, as GET /inboxes answers
INBOXES = [
    {"id": 1, "name": "Website", "channel_type": "Channel::WebWidget"},
    {"id": 3, "name": "support@", "channel_type": "Channel::Email"},
    {"id": 4, "name": "Facebook", "channel_type": "Channel::FacebookPage"},
    {"id": 5, "name": "Instagram", "channel_type": "Channel::Instagram"},
    {"id": 6, "name": "WhatsApp", "channel_type": "Channel::Whatsapp"},
]
CHANNELS = {row["id"]: row["channel_type"] for row in INBOXES}


def inbox_row(inbox_id: int, in_messages: int = 1, ai_replies: int = 1) -> dict:
    return {
        "inbox_id": inbox_id,
        "inbox_name": f"Inbox {inbox_id}",
        "channel_type": CHANNELS.get(inbox_id, "Channel::Api"),
        "in_messages": in_messages,
        "ai_replies": ai_replies,
    }


class SettingsCase(TicketsCase):
    def configure(self, **values):
        """The Messages switches of TicketsCase, plus `values`."""
        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            reopen_hours=24,
            **values,
        )

    def write_in(self, inbox_id: int, text="Hi", message_id=None, answer=None):
        """A customer's message in that inbox, while the AI would answer `answer`."""
        return self.customer_says(
            text,
            answer=answer,
            inbox_id=inbox_id,
            channel=CHANNELS[inbox_id],
            message_id=message_id or self.mid,
        )


class TestChannels(SettingsCase):
    def test_an_empty_table_keeps_every_inbox_but_email(self):
        self.write_in(6)
        self.assertTrue(kept(self.mid))
        self.assertEqual(self.ticket().custom_came_in_by, "WhatsApp")

        email_chat = self.cid + 1
        ai = self.customer_says(
            "Your invoice is attached",
            inbox_id=3,
            channel="Channel::Email",
            conversation_id=email_chat,
            message_id=self.mid + 1,
        )
        self.assertFalse(
            frappe.db.exists(MESSAGE, {"chatwoot_message_id": self.mid + 1})
        )
        row = frappe.get_doc(CONVERSATION, {"conversation_id": email_chat})
        self.assertFalse(row.hd_ticket)
        # email has no AI either: the chat goes to a person, as with the AI switched off
        ai.assert_not_called()
        self.assertEqual(row.status, "Open")
        # an agent's reply in the email inbox is not even read
        answer = self.send(
            conversation_id=email_chat,
            message_id=self.mid + 2,
            inbox_id=3,
            channel="Channel::Email",
            message_type="outgoing",
            sender_type="user",
        )
        self.assertIn("ignored", answer)

    def test_only_ticked_inboxes_get_kept_messages_and_tickets(self):
        self.configure(inboxes=[inbox_row(6), inbox_row(4, in_messages=0)])
        self.write_in(6)
        self.assertTrue(kept(self.mid))
        self.assertEqual(self.ticket().custom_section, "Messages")

        facebook = self.cid + 1
        self.customer_says(
            "Hello page",
            inbox_id=4,
            channel=CHANNELS[4],
            conversation_id=facebook,
            message_id=self.mid + 1,
        )
        self.assertFalse(
            frappe.db.exists(MESSAGE, {"chatwoot_message_id": self.mid + 1})
        )
        row = frappe.get_doc(CONVERSATION, {"conversation_id": facebook})
        self.assertFalse(row.hd_ticket)
        # an inbox left out of Messages is treated as before Messages: its AI still answers
        self.assertEqual(self.api.posted().count("We do! What do you need?"), 2)

    def test_an_inbox_missing_from_a_filled_table_is_left_out(self):
        self.configure(inboxes=[inbox_row(6)])
        self.write_in(5)
        self.assertFalse(frappe.db.exists(MESSAGE, {"chatwoot_message_id": self.mid}))
        self.assertFalse(self.row().hd_ticket)

    def test_ai_off_for_an_inbox_hands_its_chats_to_a_person(self):
        self.configure(inboxes=[inbox_row(6, ai_replies=0)])
        ai = self.write_in(6)
        ai.assert_not_called()
        self.assertEqual(self.ticket().custom_section, "Messages")
        self.assertEqual(self.row().status, "Open")
        self.assertIn("open", self.api.statuses())
        self.assertEqual(self.api.posted(), [])

    def test_with_the_messages_section_off_the_table_changes_nothing(self):
        enable_chatwoot_bridge(
            messages_section=0, inboxes=[inbox_row(6, in_messages=0, ai_replies=0)]
        )
        self.write_in(6)
        self.assertIn("We do! What do you need?", self.api.posted())

    def test_the_messages_screen_leaves_out_inboxes_not_in_messages(self):
        from helpdesk.api import messages

        self.write_in(6)
        chat = self.row().name
        listed = {r["name"] for r in messages.get_conversations(view="all")["data"]}
        self.assertIn(chat, listed)
        self.configure(inboxes=[inbox_row(6, in_messages=0)])
        listed = {r["name"] for r in messages.get_conversations(view="all")["data"]}
        self.assertNotIn(chat, listed)
        with self.assertRaises(frappe.ValidationError):
            messages.get_conversation(chat)


class TestLoadInboxes(SettingsCase):
    def test_load_reads_the_inboxes_with_email_off(self):
        self.api.answers["GET /inboxes"] = {"payload": INBOXES}
        answer = chat_messages.load_inboxes()
        self.assertEqual((answer["found"], answer["added"]), (5, 5))
        rows = {
            r.inbox_id: (r.inbox_name, r.channel_type, r.in_messages, r.ai_replies)
            for r in frappe.get_single("HD Chatwoot Settings").inboxes
        }
        self.assertEqual(rows[3], ("support@", "Channel::Email", 0, 0))
        self.assertEqual(rows[6], ("WhatsApp", "Channel::Whatsapp", 1, 1))
        self.assertEqual(sorted(rows), [1, 3, 4, 5, 6])

    def test_loading_again_keeps_what_was_ticked(self):
        self.configure(
            inboxes=[inbox_row(6, in_messages=0, ai_replies=0), inbox_row(9)]
        )
        self.api.answers["GET /inboxes"] = {"payload": INBOXES}
        answer = chat_messages.load_inboxes()
        self.assertEqual((answer["added"], answer["removed"]), (4, 1))
        rows = {
            r.inbox_id: (r.inbox_name, r.in_messages, r.ai_replies)
            for r in frappe.get_single("HD Chatwoot Settings").inboxes
        }
        # its name is refreshed, the switches stay as set
        self.assertEqual(rows[6], ("WhatsApp", 0, 0))
        self.assertNotIn(9, rows)

    def test_tbo_chat_not_answering_changes_nothing(self):
        self.configure(inboxes=[inbox_row(6)])
        self.api.answers["GET /inboxes"] = None
        with self.assertRaises(frappe.ValidationError):
            chat_messages.load_inboxes()
        self.assertEqual(
            [r.inbox_id for r in frappe.get_single("HD Chatwoot Settings").inboxes],
            [6],
        )

    def test_only_system_managers_load_them(self):
        from helpdesk.api import messages

        frappe.set_user(make_agent(f"loader-{self.cid}@example.com"))
        with self.assertRaises(frappe.PermissionError):
            messages.load_inboxes()


class TestResponseTarget(SettingsCase):
    def setUp(self):
        super().setUp()
        self.configure(response_target_minutes=15)
        self.write_in(6)
        self.chat = self.row().name

    def waited(self, minutes):
        frappe.db.set_value(
            CONVERSATION,
            self.chat,
            "waiting_since",
            add_to_date(now_datetime(), minutes=-minutes),
        )

    def listed(self, view="all"):
        from helpdesk.api import messages

        return next(
            r
            for r in messages.get_conversations(view=view, limit=100)["data"]
            if r["name"] == self.chat
        )

    def overdue_in_sidebar(self, user):
        from helpdesk.api.sidebar import get_nav_counts

        frappe.set_user(user)
        try:
            return get_nav_counts()["messages_overdue"]
        finally:
            frappe.set_user("Administrator")

    def assignee(self):
        """The front-desk team's assignment rule gives each new ticket to its member."""
        return frappe.parse_json(self.ticket()._assign)[0]

    def test_the_wait_starts_at_the_customers_first_unanswered_message(self):
        first = self.row().waiting_since
        self.assertTrue(first)
        self.write_in(6, "Anyone there?", message_id=self.mid + 1)
        self.assertEqual(self.row().waiting_since, first)

    def test_the_ais_replies_dont_end_the_wait_a_persons_reply_does(self):
        self.send(
            message_id=self.mid + 1,
            inbox_id=6,
            channel=CHANNELS[6],
            message_type="outgoing",
            sender_type="agent_bot",
            content="We do! What do you need?",
        )
        self.assertTrue(self.row().waiting_since)
        from helpdesk.api import messages

        messages.send_message(self.chat, "Hello, I'm here")
        self.assertIsNone(self.row().waiting_since)

    def test_a_late_message_a_person_already_answered_starts_no_wait(self):
        from helpdesk.api import messages

        utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
        # the customer's first message came 5 minutes ago; a person answers now
        frappe.db.set_value(
            CONVERSATION,
            self.chat,
            "customer_last_message_at",
            add_to_date(now_datetime(), minutes=-5),
        )
        messages.send_message(self.chat, "Hello, I'm here")
        self.assertIsNone(self.row().waiting_since)
        # a message they sent 30 seconds before that answer reaches us only now
        self.send(
            message_id=self.mid + 1,
            inbox_id=6,
            channel=CHANNELS[6],
            content="One more thing",
            msg_created_at=epoch(utc_now - timedelta(seconds=30)),
        )
        self.assertEqual(kept(self.mid + 1).content, "One more thing")
        self.assertIsNone(self.row().waiting_since)
        self.assertEqual(self.row().waiting_on, "Customer")

    def test_a_message_at_the_same_moment_as_a_persons_reply_starts_no_wait(self):
        from frappe.utils.data import convert_utc_to_system_timezone

        from helpdesk.api import messages

        # CodeRabbit on #444: an equal time skipped the look for the person's reply
        moment = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        moment -= timedelta(minutes=1)
        local = convert_utc_to_system_timezone(moment).replace(tzinfo=None)
        frappe.db.set_value(
            CONVERSATION,
            self.chat,
            "customer_last_message_at",
            add_to_date(local, minutes=-5),
        )
        messages.send_message(self.chat, "Hello, I'm here")
        reply = frappe.get_all(
            MESSAGE,
            filters={"conversation": self.chat, "sender_type": "Staff"},
            pluck="name",
        )[0]
        frappe.db.set_value(MESSAGE, reply, "sent_at", local)
        frappe.db.set_value(CONVERSATION, self.chat, "last_message_at", local)
        self.send(
            message_id=self.mid + 1,
            inbox_id=6,
            channel=CHANNELS[6],
            content="Sent the same second",
            msg_created_at=epoch(moment),
        )
        self.assertEqual(get_datetime(kept(self.mid + 1).sent_at), local)
        self.assertIsNone(self.row().waiting_since)

    def test_a_chat_with_a_person_over_the_target_shows_in_the_list_and_sidebar(self):
        from helpdesk.api import messages

        messages.take_over(self.chat)
        self.waited(20)
        row = self.listed()
        self.assertTrue(row["overdue"])
        self.assertGreaterEqual(row["waiting_minutes"], 20)
        self.assertEqual(self.overdue_in_sidebar(self.assignee()), 1)
        self.waited(5)
        self.assertFalse(self.listed()["overdue"])
        self.assertEqual(self.overdue_in_sidebar(self.assignee()), 0)

    def test_the_ais_own_chats_and_no_target_never_count(self):
        self.waited(60)
        self.assertEqual(self.row().status, "Pending")
        self.assertFalse(self.listed()["overdue"])
        self.assertEqual(self.overdue_in_sidebar(self.assignee()), 0)
        from helpdesk.api import messages

        messages.take_over(self.chat)
        self.waited(60)
        self.configure(response_target_minutes=0)
        self.assertFalse(self.listed()["overdue"])
        self.assertEqual(self.overdue_in_sidebar(self.assignee()), 0)

    def test_the_sidebar_counts_my_chats_and_nobodys_not_someone_elses(self):
        from helpdesk.api import messages

        messages.take_over(self.chat)
        self.waited(20)
        colleague = make_agent(f"colleague-{self.cid}@example.com")
        make_team(self.team, members=[self.assignee(), colleague])
        self.assertEqual(self.overdue_in_sidebar(colleague), 0)
        # nobody's yet: everyone in Messages sees it
        name = str(self.ticket().name)
        frappe.db.set_value(
            "ToDo",
            {"reference_type": "HD Ticket", "reference_name": name},
            "status",
            "Cancelled",
        )
        frappe.db.set_value("HD Ticket", name, "_assign", "[]")
        self.assertEqual(self.overdue_in_sidebar(colleague), 1)

    def test_a_resolved_chat_waits_for_nobody(self):
        chat = chatwoot_bridge.ChatConversation(
            frappe.get_doc(CONVERSATION, self.chat),
            frappe.get_single("HD Chatwoot Settings"),
        )
        chat.set_values({"status": "Resolved"})
        self.assertIsNone(self.row().waiting_since)


class TestSignature(SettingsCase):
    def setUp(self):
        super().setUp()
        self.configure(reply_signature="— {first_name}, TBO")
        self.write_in(6)
        self.chat = self.row().name

    def test_a_persons_reply_is_signed(self):
        from helpdesk.api import messages

        sent = messages.send_message(self.chat, "Our prices are attached")
        signed = "Our prices are attached\n\n— Administrator, TBO"
        self.assertEqual(self.api.posted()[-1], signed)
        self.assertEqual(
            frappe.db.get_value(MESSAGE, sent["message"], "content"), signed
        )

    def test_the_ais_replies_and_notes_are_not(self):
        from helpdesk.api import messages

        self.assertEqual(self.api.posted()[0], "We do! What do you need?")
        messages.send_message(self.chat, "Call them tomorrow", private=1)
        self.assertEqual(self.api.posted(private=True)[-1], "Call them tomorrow")

    def test_without_a_signature_the_text_goes_as_typed(self):
        from helpdesk.api import messages

        self.configure(reply_signature="")
        messages.send_message(self.chat, "Plain reply")
        self.assertEqual(self.api.posted()[-1], "Plain reply")

    def test_the_signature_counts_towards_the_length_limit(self):
        from helpdesk.api import messages

        with self.assertRaises(frappe.ValidationError):
            messages.send_message(self.chat, "x" * messages.MAX_TEXT)


class TestSpam(SettingsCase):
    def setUp(self):
        super().setUp()
        self.write_in(6, "Win a prize! Click here")
        self.chat = self.row().name
        self.first_ticket = self.ticket().name

    def views(self):
        from helpdesk.api import messages

        return {
            view
            for view in ("all", "waiting", "ai", "spam")
            if self.chat
            in {
                r["name"]
                for r in messages.get_conversations(view=view, limit=100)["data"]
            }
        }

    def test_mark_as_spam_closes_the_ticket_and_the_chat(self):
        from helpdesk.api import messages

        messages.mark_spam(self.chat)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.first_ticket, "status"), "Closed"
        )
        row = self.row()
        self.assertEqual((row.spam, row.spam_marked_by), (1, "Administrator"))
        self.assertIn("resolved", self.api.statuses())
        self.assertEqual(self.views(), {"spam"})
        self.assertTrue(messages.get_conversation(self.chat)["spam"])

    def test_new_messages_are_kept_but_open_no_ticket_and_get_no_ai(self):
        from helpdesk.api import messages

        messages.mark_spam(self.chat)
        before = len(self.api.posted())
        ai = self.write_in(6, "Click now!!", message_id=self.mid + 1)
        self.assertTrue(kept(self.mid + 1))
        ai.assert_not_called()
        self.assertEqual(len(self.api.posted()), before)
        self.assertEqual(str(self.row().hd_ticket), str(self.first_ticket))
        self.assertEqual(frappe.db.count("HD Ticket", {"name": self.first_ticket}), 1)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.first_ticket, "status"), "Closed"
        )

    def test_the_contacts_chat_outside_messages_is_left_alone(self):
        from helpdesk.api import messages

        email_chat = self.cid + 1
        self.customer_says(
            "Your invoice is attached",
            inbox_id=3,
            channel="Channel::Email",
            conversation_id=email_chat,
            message_id=self.mid + 1,
        )
        email_row = frappe.get_doc(CONVERSATION, {"conversation_id": email_chat})
        before = len(self.api.calls_to(f"/conversations/{email_chat}/toggle_status"))

        messages.mark_spam(self.chat)

        self.assertFalse(frappe.db.get_value(CONVERSATION, email_row.name, "spam"))
        self.assertEqual(
            len(self.api.calls_to(f"/conversations/{email_chat}/toggle_status")),
            before,
        )

    def test_the_contacts_new_conversation_stays_spam_too(self):
        from helpdesk.api import messages

        messages.mark_spam(self.chat)
        other = self.cid + 1
        ai = self.customer_says(
            "Another prize",
            inbox_id=6,
            channel=CHANNELS[6],
            conversation_id=other,
            message_id=self.mid + 1,
        )
        ai.assert_not_called()
        row = frappe.get_doc(CONVERSATION, {"conversation_id": other})
        self.assertEqual((row.spam, row.hd_ticket), (1, None))

    def test_not_spam_lets_the_next_message_open_a_ticket_and_the_ai_answer(self):
        from helpdesk.api import messages

        messages.mark_spam(self.chat)
        messages.clear_spam(self.chat)
        self.assertEqual(self.row().spam, 0)
        self.write_in(6, "Sorry, real question", message_id=self.mid + 1)
        self.assertNotEqual(str(self.row().hd_ticket), str(self.first_ticket))
        self.assertEqual(self.ticket().custom_section, "Messages")
        self.assertEqual(self.api.posted()[-1], "We do! What do you need?")

    def test_only_people_who_may_use_messages_mark_spam(self):
        from helpdesk.api import messages

        frappe.set_user(make_agent(f"spam-outsider-{self.cid}@example.com"))
        with self.assertRaises(frappe.PermissionError):
            messages.mark_spam(self.chat)
        with self.assertRaises(frappe.PermissionError):
            messages.clear_spam(self.chat)

    def test_the_contacts_chat_in_support_is_left_alone(self):
        from helpdesk.api import messages

        other = self.cid + 1
        self.customer_says(
            "My ERP report fails",
            inbox_id=6,
            channel=CHANNELS[6],
            conversation_id=other,
            message_id=self.mid + 1,
        )
        support = frappe.get_doc(CONVERSATION, {"conversation_id": other})
        chat_messages.move_to_support(support.hd_ticket)
        messages.mark_spam(self.chat)
        support.reload()
        self.assertEqual(support.spam, 0)
        self.assertNotEqual(
            frappe.db.get_value("HD Ticket", support.hd_ticket, "status"), "Closed"
        )
        # and its customer's messages still reach the Support ticket
        with patch.object(
            chatwoot_bridge.ChatConversation, "add_customer_message", return_value=True
        ) as added:
            send_chatwoot_webhook(
                "bot",
                make_chatwoot_payload(
                    "message_created",
                    conversation_id=other,
                    message_id=self.mid + 2,
                    inbox_id=6,
                    channel=CHANNELS[6],
                    status="open",
                ),
            )
        added.assert_called_once()
