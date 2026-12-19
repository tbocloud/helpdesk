# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Teams notices for Messages chats (docs/messages.md, "Teams notices"): a chat given to a person,
and the person in it writing again. The TBO Copilot bot is faked (enable_teams_bot): nothing
reaches Microsoft. Commits are held in these tests: what a commit would start
(`messages_notices.send_later`) runs when a test says the transaction committed (`committed`), and
the minute a chat waits for someone to open it passes when a test says so (`minute_later`)."""

import time
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime, nowdate

from helpdesk import inbox_purposes, messages_notices
from helpdesk.api import messages as api
from helpdesk.test_utils import (
    WA_MEDIA_URL,
    bot_cards,
    enable_chat_notifications,
    enable_teams_bot,
    give_teams_chat,
    make_hd_leave,
    make_sales_employee,
    make_team,
    make_ticket,
)
from helpdesk.tests.test_chat_messages import DOWNLOAD, FakeDownload
from helpdesk.tests.test_inbox_purposes import PurposesCase, agent, reading

NOTIFICATION = "HD Notification"
CONVERSATION = "HD Chat Conversation"
APPLYING = "Hi, I am applying for the support job"
AGAIN = "Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."


class NoticesCase(PurposesCase):
    def setUp(self):
        super().setUp()
        enable_teams_bot(self)
        enable_chat_notifications("Microsoft Teams")
        self.hr_chat = give_teams_chat(self.hr)
        self.bde_chat = give_teams_chat(self.bde)
        self.jobs = self.purpose("Job or internship", team=self.hr_team)
        self.spam = self.purpose("Spam", routing="Close as spam", ai_mode="Automatic")
        messages_notices.forget_later()
        self.addCleanup(messages_notices.forget_later)
        # the chats waiting their minute (Redis): only this test's
        due = messages_notices.due_key()
        frappe.cache().delete(due)  # the site's own key - nosemgrep
        self.addCleanup(frappe.cache().delete, due)
        sendmail = patch("frappe.sendmail")
        self.sendmail = sendmail.start()
        self.addCleanup(sendmail.stop)

    def committed(self):
        """The transaction committed: the notices' jobs run (at once, in tests)."""
        messages_notices.send_later()

    def write(self, text, n=0, purpose=None, **o):
        """The person's message number `n`, read as `purpose` (the jobs one) when it is read."""
        self.say(
            text, read=reading(purpose or self.jobs, 95), message_id=self.mid + n, **o
        )
        self.committed()

    def minute_later(self):
        """A minute passed: the every-minute check (`tell_due`) runs."""
        messages_notices.tell_due(now=time.time() + messages_notices.WAIT_SECONDS + 1)

    def waiting(self) -> list[str]:
        """The chats waiting their minute."""
        members = frappe.cache().zrange(  # the site's own key - nosemgrep
            messages_notices.due_key(), 0, -1
        )
        return [m.decode() if isinstance(m, bytes) else m for m in members]

    def staff_reply(self, n, text="Thanks, we will call you today"):
        self.send(
            source="account",
            message_type="outgoing",
            sender_type="user",
            channel="Channel::Whatsapp",
            content=text,
            message_id=self.mid + n,
        )
        self.committed()

    def texts(self, chat) -> list[str]:
        return [c["text"] for c in bot_cards(self, chat)]

    def link(self) -> str:
        return f"/helpdesk/messages?c={self.row().name}"

    def notices(self, user=None) -> list:
        """This chat's notices (the site may keep others)."""
        filters = {
            "reference_doctype": "HD Chat Conversation",
            "reference_name": self.row().name,
        }
        if user:
            filters["user_to"] = user
        return frappe.get_all(
            NOTIFICATION,
            filters=filters,
            fields=["user_to", "notification_type", "message", "link"],
            order_by="creation asc",
        )

    def give_up_the_chat(self):
        """Nobody has the chat any more."""
        ticket = str(self.row().hd_ticket)
        for todo in inbox_purposes.open_todos(ticket):
            inbox_purposes.cancel_todo(ticket, todo)

    def assertNothingOfTheirs(self, text: str):
        """Never what they wrote, and never "customer": the person may be a job seeker or spam."""
        self.assertNotIn("applying", text)
        self.assertNotIn("support job", text)
        self.assertNotIn("customer", text.lower())


class TestGivenToYou(NoticesCase):
    def test_a_chat_given_to_a_person_tells_them_once_with_its_link(self):
        self.write(APPLYING)
        self.assertEqual(self.assignees(), [self.hr])
        cards = bot_cards(self, self.hr_chat)
        self.assertEqual(len(cards), 1)
        self.assertEqual(
            cards[0]["text"],
            f"New WhatsApp chat from Anita Rao given to you: {self.jobs}. "
            "The reply window closes in 23 h.",
        )
        self.assertNothingOfTheirs(cards[0]["text"])
        # the chat itself in Messages, not the ticket page
        self.assertTrue(cards[0]["links"][0].endswith(self.link()))
        (notice,) = self.notices(self.hr)
        self.assertEqual(notice.notification_type, "New Ticket")
        self.assertEqual(notice.link, f"/messages?c={self.row().name}")

    def test_a_salesperson_hears_of_their_sales_chat(self):
        # a Sales Employee is never told about tickets: the notice names the chat
        seller = make_sales_employee(f"seller-{self.cid}@example.com", "Sam Seller")
        make_team(self.sales_team, [seller])
        seller_chat = give_teams_chat(seller)
        self.sales_chat()
        self.committed()
        self.assertEqual(self.assignees(), [seller])
        (text,) = self.texts(seller_chat)
        self.assertTrue(
            text.startswith(
                f"New WhatsApp chat from Anita Rao given to you: {self.sales}."
            )
        )

    def test_never_twice_for_the_same_assignment(self):
        self.write(APPLYING)
        (todo,) = inbox_purposes.open_todos(str(self.row().hd_ticket))
        messages_notices.tell_given([todo.name])
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)

    def test_the_chats_one_transaction_gives_a_person_are_one_notice(self):
        # old chats given to a team at once (inbox_purposes.route_waiting) must not flood anyone
        self.say(APPLYING, read=reading(self.jobs, 95))
        self.say(
            "Do you have internships?",
            read=reading(self.jobs, 95),
            conversation_id=self.cid + 1,
            message_id=self.mid + 50,
            contact_id=78,
            name="Riya Menon",
            phone="+971500000002",
        )
        self.committed()
        (card,) = bot_cards(self, self.hr_chat)
        self.assertEqual(
            card["text"],
            "2 new chats given to you: Anita Rao (WhatsApp), Riya Menon (WhatsApp).",
        )
        self.assertTrue(card["links"][0].endswith("/helpdesk/messages?view=mine"))

    def test_a_notice_for_several_is_never_repeated_for_any_of_them(self):
        self.say(APPLYING, read=reading(self.jobs, 95))
        self.say(
            "Do you have internships?",
            read=reading(self.jobs, 95),
            conversation_id=self.cid + 1,
            message_id=self.mid + 50,
            contact_id=78,
            name="Riya Menon",
            phone="+971500000002",
        )
        self.committed()
        todos = frappe.get_all(
            "ToDo", filters={"allocated_to": self.hr, "status": "Open"}, pluck="name"
        )
        self.assertEqual(len(todos), 2)
        # the whole notice again, or either of its chats alone
        messages_notices.tell_given(todos)
        messages_notices.tell_given(todos[:1])
        messages_notices.tell_given(todos[1:])
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)

    def test_a_rule_assignment_the_purpose_replaced_tells_nobody(self):
        # the front desk's rule gave the new ticket to its member, then the purpose's routing gave
        # it to HR, in the same transaction: only HR hears of it
        self.write(APPLYING)
        self.assertEqual([n.user_to for n in self.notices()], [self.hr])

    def test_taking_it_yourself_tells_nobody(self):
        self.write(APPLYING)
        self.give_up_the_chat()
        frappe.set_user(self.bde)
        try:
            api._take_over(self.chat())
        finally:
            frappe.set_user("Administrator")
        self.committed()
        self.assertIn(self.bde, self.assignees())
        self.assertEqual(bot_cards(self, self.bde_chat), [])
        self.assertEqual(self.notices(self.bde), [])

    def test_assign_from_messages_tells_the_person(self):
        self.write(APPLYING)
        api.assign(self.row().name, user=self.bde)
        self.committed()
        self.assertEqual(
            self.texts(self.bde_chat),
            [
                f"New WhatsApp chat from Anita Rao given to you: {self.jobs}. "
                "The reply window closes in 23 h."
            ],
        )

    def test_with_teams_off_they_get_the_email_support_tickets_get(self):
        enable_chat_notifications("Microsoft Teams", enabled=0)
        self.write(APPLYING)
        self.assertEqual(bot_cards(self, self.hr_chat), [])
        # Frappe's own "assigned to you" email is another matter
        (mail,) = [
            c
            for c in self.sendmail.call_args_list
            if c.kwargs.get("recipients") == self.hr
            and str(c.kwargs.get("subject")).startswith("New ")
        ]
        self.assertTrue(mail.kwargs["subject"].startswith("New WhatsApp chat from"))
        self.assertNothingOfTheirs(mail.kwargs["subject"])

    def test_a_support_ticket_is_left_to_its_own_notice(self):
        from helpdesk.utils import add_assignment

        ticket = make_ticket(f"Invoice print {self.cid}", raised_by="x@client.example")
        add_assignment(
            {"assign_to": [self.hr], "doctype": "HD Ticket", "name": ticket.name},
            ignore_permissions=True,
        )
        self.assertEqual(messages_notices.forget_later(), [])


class TestWroteAgain(NoticesCase):
    def test_once_until_a_person_replies(self):
        self.write(APPLYING)
        self.minute_later()
        self.assertEqual(self.row().status, "Open")
        # the first message: only the "given to you" notice
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        self.write("Here is my CV", 1)
        self.minute_later()
        again = "Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."
        self.assertEqual(self.texts(self.hr_chat)[1:], [again])
        self.assertTrue(
            bot_cards(self, self.hr_chat)[1]["links"][0].endswith(self.link())
        )
        self.write("Are you there?", 2)
        self.minute_later()
        self.assertEqual(self.texts(self.hr_chat)[1:], [again])
        self.staff_reply(3)
        self.write("Thank you, what time?", 4)
        self.minute_later()
        self.assertEqual(self.texts(self.hr_chat)[1:], [again, again])
        for text in self.texts(self.hr_chat):
            self.assertNothingOfTheirs(text)
            self.assertNotIn("CV", text)
            self.assertNotIn("what time", text)

    def test_a_chat_closed_or_reopened_tells_afresh(self):
        self.write(APPLYING)
        self.write("Here is my CV", 1)
        self.minute_later()
        name = self.row().name
        self.assertTrue(frappe.db.get_value(CONVERSATION, name, "wrote_again_told_at"))
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        ticket.status = "Resolved"
        ticket.save(ignore_permissions=True)
        self.assertIsNone(
            frappe.db.get_value(CONVERSATION, name, "wrote_again_told_at")
        )

    def test_not_while_the_ai_is_talking(self):
        self.sales_chat()
        self.committed()
        self.assertEqual(self.row().status, "Pending")
        self.assertEqual(len(bot_cards(self, self.bde_chat)), 1)
        self.sales_chat(message_id=self.mid + 1)
        self.committed()
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.bde_chat)), 1)

    def test_a_file_on_its_own_counts_as_writing_again(self):
        self.write(APPLYING)
        self.minute_later()
        cv = {
            "id": 1,
            "file_type": "file",
            # files come from Meta's media servers only (phase 36.6b)
            "data_url": WA_MEDIA_URL,
        }
        with patch(DOWNLOAD, FakeDownload(b"%PDF-1.4 fake")):
            self.say(
                "",
                read=reading(self.jobs, 95),
                message_id=self.mid + 1,
                attachments=[cv],
            )
        self.committed()
        self.minute_later()
        self.assertEqual(
            self.texts(self.hr_chat)[1:],
            ["Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."],
        )

    def test_nothing_before_the_minute_one_after_it(self):
        self.write(APPLYING)
        self.minute_later()
        self.write("Here is my CV", 1)
        # the person who has it may be reading it right now
        messages_notices.tell_due()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        self.assertEqual(self.waiting(), [self.row().name])
        self.minute_later()
        self.assertEqual(
            self.texts(self.hr_chat)[1:],
            ["Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."],
        )
        self.assertEqual(self.waiting(), [])

    def test_read_within_the_minute_tells_nobody(self):
        self.write(APPLYING)
        self.minute_later()
        self.write("Here is my CV", 1)
        api.get_conversation(self.row().name)
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        self.assertEqual(self.waiting(), [])

    def test_a_reply_ends_the_wait(self):
        self.write(APPLYING)
        self.minute_later()
        self.write("Here is my CV", 1)
        self.assertEqual(self.waiting(), [self.row().name])
        self.staff_reply(2)
        self.assertEqual(self.waiting(), [])
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        # their next message waits afresh
        self.write("Thank you, what time?", 3)
        self.assertEqual(self.waiting(), [self.row().name])
        self.minute_later()
        self.assertEqual(self.texts(self.hr_chat)[1:], [AGAIN])

    def test_a_message_answered_before_its_check_tells_nobody(self):
        self.write(APPLYING)
        self.minute_later()
        self.write("Here is my CV", 1)
        # a reply from the phone, which leaves the chat unread, while the check has the chat already
        self.send(
            source="account",
            message_type="outgoing",
            sender_type="user",
            channel="Channel::Whatsapp",
            content="Thanks, we will call you today",
            message_id=self.mid + 2,
        )
        messages_notices.forget_later()
        frappe.db.set_value(CONVERSATION, self.row().name, "unread", 1)
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        self.assertIsNone(
            frappe.db.get_value(CONVERSATION, self.row().name, "wrote_again_told_at")
        )
        self.write("Thank you, what time?", 3)
        self.minute_later()
        self.assertEqual(self.texts(self.hr_chat)[1:], [AGAIN])

    def test_a_disabled_account_is_not_told_and_leaves_no_mark(self):
        self.write(APPLYING)
        self.minute_later()
        # nobody else to fall back on: the front desk is that person too
        make_team(self.team, [self.hr])
        frappe.db.set_value("User", self.hr, "enabled", 0)
        self.write("Here is my CV", 1)
        self.minute_later()
        self.assertEqual(self.notices(self.hr)[1:], [])
        self.assertIsNone(
            frappe.db.get_value(CONVERSATION, self.row().name, "wrote_again_told_at")
        )
        # back at work: the next message tells them
        frappe.db.set_value("User", self.hr, "enabled", 1)
        self.write("Are you there?", 2)
        self.minute_later()
        self.assertEqual(self.texts(self.hr_chat)[1:], [AGAIN])

    def test_a_disabled_holder_lets_the_front_desk_hear(self):
        front = agent(f"front-{self.cid}@example.com", "Fran", "Desk")
        self.write(APPLYING)
        self.minute_later()
        make_team(self.team, [front])
        frappe.db.set_value("User", self.hr, "enabled", 0)
        self.write("Here is my CV", 1)
        self.minute_later()
        self.assertEqual([n.message for n in self.notices(front)], [AGAIN])

    def test_two_messages_in_the_minute_are_one_notice(self):
        self.write(APPLYING)
        self.minute_later()
        self.write("Here is my CV", 1)
        self.write("And my portfolio", 2)
        self.assertEqual(self.waiting(), [self.row().name])
        self.minute_later()
        self.assertEqual(
            self.texts(self.hr_chat)[1:],
            ["Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."],
        )

    def test_the_check_runs_every_minute(self):
        self.assertIn(
            "helpdesk.messages_notices.tell_due",
            frappe.get_hooks("scheduler_events")["cron"]["* * * * *"],
        )

    def test_with_nobody_on_it_the_team_working_today_hears(self):
        away = agent(f"away-{self.cid}@example.com", "Away", "Bee")
        make_team(self.hr_team, [self.hr, away])
        away_chat = give_teams_chat(away)
        make_hd_leave(away, nowdate(), nowdate())
        self.write(APPLYING)
        self.give_up_the_chat()
        self.write("Here is my CV", 1)
        self.minute_later()
        self.assertEqual(
            self.texts(self.hr_chat)[1:],
            ["Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."],
        )
        self.assertEqual(bot_cards(self, away_chat), [])

    def test_else_the_front_desk_working_today(self):
        front = agent(f"front-{self.cid}@example.com", "Fran", "Desk")
        front_chat = give_teams_chat(front)
        self.write(APPLYING)
        make_team(self.team, [front])
        make_hd_leave(self.hr, nowdate(), nowdate())
        self.give_up_the_chat()
        self.write("Here is my CV", 1)
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)
        self.assertEqual(
            self.texts(front_chat),
            ["Anita Rao wrote again on WhatsApp. The reply window closes in 23 h."],
        )


class TestSpam(NoticesCase):
    def test_spam_gets_nothing(self):
        self.write("Win a free phone!!!", purpose=self.spam, answer=None)
        self.assertEqual(self.notices(), [])
        self.write("Click here", 1, purpose=self.spam)
        self.minute_later()
        self.assertEqual(self.notices(), [])

    def test_a_chat_marked_spam_by_a_person_gets_nothing_more(self):
        self.write(APPLYING)
        api.mark_spam(self.row().name)
        self.committed()
        self.write("Hello?", 1)
        self.minute_later()
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)

    def test_a_closed_chat_gets_nothing(self):
        self.write(APPLYING)
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        (todo,) = inbox_purposes.open_todos(ticket.name)
        ticket.status = "Closed"
        ticket.save(ignore_permissions=True)
        messages_notices.tell_given([todo.name])
        self.assertEqual(len(bot_cards(self, self.hr_chat)), 1)


class TestTheWords(NoticesCase):
    """The texts for each kind of chat: the person's name as Messages shows it, never "customer"
    and never what they wrote."""

    def fake(self, **values):
        return frappe._dict({"name": "C-1", **values})

    def test_several_chats_at_once(self):
        chats = [
            self.fake(channel="Channel::Whatsapp", contact_name="Abhay krishna"),
            self.fake(
                channel="Channel::Email", connection="Email", contact_name="Asha"
            ),
            self.fake(channel="Channel::WebWidget", contact_phone="+91 97441 16248"),
            self.fake(channel="Channel::Api"),
            self.fake(channel="Channel::Instagram", contact_name="riya"),
        ]
        self.assertEqual(
            messages_notices.several_given_text(chats),
            "5 new chats given to you: Abhay krishna (WhatsApp), Asha (mail), "
            "+91 97441 16248 (website chat) and 2 more.",
        )

    def test_each_kind_of_chat(self):
        soon = now_datetime() + timedelta(hours=2, minutes=5)
        cases = [
            (
                self.fake(
                    channel="Channel::Whatsapp",
                    contact_name="Abhay krishna",
                    window_closes_at=soon,
                    purpose="Job or internship",
                ),
                "New WhatsApp chat from Abhay krishna given to you: Job or internship. "
                "The reply window closes in 2 h.",
                "Abhay krishna wrote again on WhatsApp. The reply window closes in 2 h.",
            ),
            (
                self.fake(
                    channel="Channel::Instagram",
                    contact_name="abhay.k",
                    window_closes_at=now_datetime() + timedelta(minutes=40, seconds=30),
                ),
                "New Instagram chat from abhay.k given to you. "
                "The reply window closes in 40 min.",
                "abhay.k wrote again on Instagram. The reply window closes in 40 min.",
            ),
            (
                self.fake(
                    channel="Channel::FacebookPage",
                    contact_name="Abhay Krishna",
                    window_closes_at=now_datetime() - timedelta(minutes=1),
                ),
                "New Facebook chat from Abhay Krishna given to you.",
                "Abhay Krishna wrote again on Facebook.",
            ),
            (
                self.fake(channel="Channel::WebWidget", contact_email="a@x.example"),
                "New website chat from a@x.example given to you.",
                "a@x.example wrote again on the website chat.",
            ),
            (
                self.fake(
                    channel="Channel::Email",
                    connection="Email",
                    contact_name="Asha Nair",
                    purpose="Sales",
                ),
                "New mail from Asha Nair given to you: Sales.",
                "Asha Nair wrote again by mail.",
            ),
            (
                self.fake(channel="Channel::Whatsapp", contact_phone="+91 97441 16248"),
                "New WhatsApp chat from +91 97441 16248 given to you.",
                "+91 97441 16248 wrote again on WhatsApp.",
            ),
            (
                self.fake(channel="Channel::Api"),
                "New chat from someone given to you.",
                "Someone wrote again.",
            ),
        ]
        for chat, given, again in cases:
            with self.subTest(given):
                self.assertEqual(messages_notices.given_text(chat), given)
                self.assertEqual(messages_notices.wrote_again_text(chat), again)
                self.assertNotIn("customer", given.lower() + again.lower())
