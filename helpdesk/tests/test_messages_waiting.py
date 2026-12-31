# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Messages → Waiting for a reply (docs/messages.md): what the list holds and its order, chats
given to someone or closed together, and who is told late."""

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk.api import customer_chats
from helpdesk.api import messages_waiting as api
from helpdesk.test_utils import give_teams_chat, make_agent
from helpdesk.tests.test_customer_chats import CustomerChatsCase
from helpdesk.tests.test_inbox_purposes import agent
from helpdesk.tests.test_messages_late import CONVERSATION, LateCase
from helpdesk.tests.test_messages_notices import APPLYING


class TestWaiting(LateCase):
    def chat(self, n: int, hours: float, **values) -> str:
        """Another chat, waiting `hours`."""
        now = now_datetime()
        return (
            frappe.get_doc(
                {
                    "doctype": CONVERSATION,
                    "conversation_id": self.cid + n,
                    "channel": "Channel::Whatsapp",
                    "contact_name": f"Order {self.cid} {n}",
                    "status": "Open",
                    "waiting_on": "Us",
                    "last_message_at": now - timedelta(hours=hours),
                    "waiting_since": now - timedelta(hours=hours),
                    "window_closes_at": now + timedelta(hours=24 - hours),
                    **values,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def rows(self) -> list[dict]:
        return [
            r
            for r in api.get_waiting()["rows"]
            if r["title"].startswith(f"Order {self.cid}")
        ]

    def test_the_longest_wait_first_and_only_who_waits(self):
        short = self.chat(1, 0.5)
        long = self.chat(2, 5)
        past = self.chat(3, 30)
        self.chat(4, 3, waiting_on="Customer")
        self.chat(5, 3, status="Pending")
        self.chat(6, 3, status="Resolved")
        self.chat(7, 3, spam=1)
        rows = self.rows()
        self.assertEqual([r["name"] for r in rows], [past, long, short])
        self.assertEqual([r["over"] for r in rows], [True, False, False])
        # the target is 30 minutes
        self.assertTrue(all(r["late"] for r in rows))
        self.assertAlmostEqual(rows[1]["minutes"], 300, delta=1)

    def test_only_for_those_who_work_messages(self):
        frappe.set_user(make_agent("mw-outsider@example.com"))
        with patch.object(customer_chats, "can_use", return_value=False):
            for call in (
                api.get_waiting,
                api.get_people,
                lambda: api.give_chats(["x"], "a@example.com"),
                lambda: api.close_chats(["x"], "Duplicate"),
            ):
                with self.assertRaises(frappe.PermissionError):
                    call()

    def boss(self) -> str:
        """The person to tell when a reply is late, for the job chats."""
        boss = agent("mw-boss@example.com", "Bina", "Boss")
        frappe.get_doc("User", boss).add_roles("Agent Manager")
        give_teams_chat(boss)
        frappe.db.set_value("HD Inbox Purpose", self.jobs, "late_person", boss)
        return boss

    # --- together ---------------------------------------------------------------------------

    def test_closed_with_why_and_nothing_is_sent(self):
        self.write(APPLYING)
        name, ticket = self.row().name, self.row().hd_ticket
        without_ticket = self.chat(1, 2)
        sent = len(self.api.posted())
        result = api.close_chats(
            [name, without_ticket, "nothing-here"], "No request in it", "<b>Hello</b>"
        )
        self.assertEqual(result["done"], [name, without_ticket])
        self.assertEqual([f["name"] for f in result["failed"]], ["nothing-here"])
        for chat in (name, without_ticket):
            self.assertEqual(
                frappe.db.get_value(CONVERSATION, chat, "status"), "Resolved"
            )
        self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), "Closed")
        self.assertEqual(len(self.api.posted()), sent)
        said = frappe.get_all(
            "Comment",
            filters={
                "reference_doctype": "HD Ticket",
                "reference_name": str(ticket),
                "content": ["like", "%No request in it%"],
            },
            pluck="content",
        )
        self.assertEqual(len(said), 1)
        self.assertNotIn("<b>", said[0])

    def test_a_reason_is_needed_to_close(self):
        for outcome, note in (("", ""), ("Bored", ""), ("Other", " ")):
            with self.subTest(outcome=outcome):
                with self.assertRaises(frappe.ValidationError):
                    api.close_chats(["x"], outcome, note)
        with self.assertRaises(frappe.ValidationError):
            api.close_chats([], "Duplicate")
        with self.assertRaises(frappe.ValidationError):
            api.close_chats([str(n) for n in range(51)], "Duplicate")

    def test_given_only_to_someone_who_can_open_it(self):
        self.write(APPLYING)
        name = self.row().name
        self.give_up_the_chat()
        frappe.db.set_value("HD Inbox Purpose", self.jobs, "team_only", 1)
        refused = api.give_chats([name], self.bde)
        self.assertEqual(refused["done"], [])
        self.assertIn("can't open this chat", refused["failed"][0]["why"])
        self.assertEqual(self.assignees(), [])
        self.assertEqual(api.give_chats([name], self.hr)["done"], [name])
        self.assertEqual(self.assignees(), [self.hr])

    # --- who is told ------------------------------------------------------------------------

    def test_the_late_person_hears_after_their_own_time_once(self):
        boss = self.boss()
        self.settings(late_person_minutes=120)
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:30")), [self.hr])
        self.assertEqual(self.told(self.at("11:59")), [])
        self.assertEqual(self.told(self.at("12:00")), [boss])
        self.assertEqual(self.told(self.at("12:01")), [])
        # a new wait starts again
        self.wrote(self.at("14:00"))
        self.assertEqual(self.told(self.at("14:30")), [self.hr])
        self.assertEqual(self.told(self.at("16:00")), [boss])

    def test_the_late_person_alone_without_a_target(self):
        boss = self.boss()
        self.settings(response_target_minutes=0, late_person_minutes=60)
        self.wrote(self.at("10:00"))
        self.assertEqual(self.told(self.at("10:59")), [])
        self.assertEqual(self.told(self.at("11:00")), [boss])

    def test_a_closing_notice_says_it_for_the_late_person_too(self):
        boss = self.boss()
        self.settings(late_person_minutes=120)
        self.wrote(
            self.at("10:00"), window_closes_at=self.at("15:00")
        )  # told from 11:00
        self.assertEqual(self.told(self.at("11:00")), [self.hr, boss])
        self.assertEqual(self.told(self.at("12:00")), [])

    def test_the_settings_are_changed_here_by_those_who_may(self):
        saved = api.save_notices(15, self.hr, 90)
        self.assertEqual(
            (saved["target"], saved["person"], saved["person_after"]), (15, self.hr, 90)
        )
        self.assertTrue(saved["can_change"])
        for wrong in ((15, "", 90), (60, self.hr, 30), (-1, "", 0), (2000, "", 0)):
            with self.subTest(wrong=wrong):
                with self.assertRaises(frappe.ValidationError):
                    api.save_notices(*wrong)
        frappe.set_user(self.hr)
        self.assertFalse(api.get_waiting()["notices"]["can_change"])
        with self.assertRaises(frappe.PermissionError):
            api.save_notices(15)


class TestErpChats(CustomerChatsCase):
    def waiting(self) -> list[dict]:
        return [r for r in api.get_waiting()["rows"] if r["name"] == self.chat]

    def test_waits_from_the_hand_over_until_a_person_answers(self):
        self.say(action="start")
        self.assertEqual(self.waiting(), [])
        self.answers.append({"next": "handover", "text": "", "language": "en"})
        self.say(action="person")
        (row,) = self.waiting()
        self.assertTrue(row["erp"])
        self.assertEqual(row["key"], f"erp:{self.chat}")

    def test_from_the_first_message_a_person_has_not_answered(self):
        now = now_datetime()
        names = [frappe.generate_hash(length=10) for _ in range(3)]
        rows = [
            (names[0], "Customer", "Text", -9),
            (names[0], "Assistant", "Hand-over", -8),
            (names[0], "Customer", "Text", -7),
            (names[1], "Assistant", "Hand-over", -8),
            (names[1], "Agent", "Text", -6),
            (names[1], "Customer", "Text", -5),
            (names[1], "Customer", "Text", -4),
            (names[2], "Customer", "Text", -8),
            (names[2], "Agent", "Text", -6),
        ]
        messages = [
            frappe._dict(
                conversation=c, direction=d, kind=k, creation=add_to_date(now, hours=h)
            )
            for c, d, k, h in rows
        ]
        with patch.object(api.frappe, "get_all", return_value=messages):
            since, answered = api._erp_since(names)
        self.assertEqual(answered, {names[2]})
        self.assertEqual(
            since,
            {
                names[0]: add_to_date(now, hours=-8),
                names[1]: add_to_date(now, hours=-5),
            },
        )
