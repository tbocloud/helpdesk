from unittest.mock import patch

import frappe
from frappe.utils import add_days, nowdate

from helpdesk import escalations, follow_ups
from helpdesk.api import follow_ups as api
from helpdesk.api import messages
from helpdesk.test_utils import (
    follow_up_context,
    make_assigned_ticket,
    run_as_user,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_follow_ups import (
    COORD,
    DEV,
    LAST_MONDAY,
    LEAD,
    MANAGER,
    FollowUpCase,
)


class EscalationCase(FollowUpCase):
    def setUp(self):
        super().setUp()
        self.late = self.task("Opening balances", LAST_MONDAY)
        self.read_again()

    def read_again(self):
        """What the engine finds now, as every page reads it."""
        found = follow_ups.evaluate(follow_up_context())
        reader = patch.object(follow_ups, "current", return_value=found)
        reader.start()
        self.addCleanup(reader.stop)
        return found

    def answer(self, user=DEV, days=2, reason="More work than expected", **kwargs):
        return run_as_user(
            user[0],
            lambda: api.answer_escalation(
                "Task", self.late, reason, add_days(nowdate(), days), **kwargs
            ),
        )

    def asked(self, user=DEV):
        asked = run_as_user(user[0], api.get_escalation_questions)["questions"]
        return [row["name"] for row in asked]

    def listed(self, user):
        return [row["name"] for row in follow_ups.attention_for(user[0])["rows"]]


class TestAnswering(EscalationCase):
    def test_only_whose_work_it_is_is_asked(self):
        self.assertEqual(self.asked(), [self.late])
        self.assertEqual(self.asked(LEAD), [])
        self.assertIn(self.late, self.listed(LEAD))

    def test_an_answer_ends_the_question_and_clears_everyone_elses_list(self):
        card = self.answer(note="Two more ledgers")
        self.assertFalse(card["missed"])
        self.assertEqual(self.asked(), [])
        self.assertNotIn(self.late, self.listed(LEAD))
        self.assertNotIn(self.late, self.listed(COORD))
        mine = follow_ups.attention_for(DEV[0])["rows"]
        self.assertEqual(mine[0]["answer"]["note"], "Two more ledgers")
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {
                    "reference_name": self.late,
                    "content": ("like", "%Two more ledgers%"),
                },
            )
        )
        # the managers' overview still counts it, with the answer beside it
        row = follow_ups.overview()["escalated"][0]
        self.assertEqual(
            (row["name"], row["answer"]["reason"]),
            (self.late, "More work than expected"),
        )

    def test_a_missed_day_brings_it_back_to_everyone(self):
        self.answer()
        frappe.db.set_value(
            escalations.ANSWER,
            {"reference_name": self.late},
            "until",
            add_days(nowdate(), -1),
        )
        self.assertEqual(self.asked(), [self.late])
        self.assertIn(self.late, self.listed(LEAD))
        self.assertTrue(follow_ups.attention_for(DEV[0])["rows"][0]["answer"]["missed"])

    def test_not_my_work_needs_a_line_and_stays_with_the_managers(self):
        with self.assertRaises(frappe.ValidationError):
            self.answer(reason="Not my work")
        self.answer(reason="Not my work", note="It is the design team's")
        self.assertEqual(self.asked(), [])
        self.assertIn(self.late, self.listed(LEAD))

    def test_someone_elses_work_a_far_day_and_a_made_up_reason_are_refused(self):
        with self.assertRaises(frappe.PermissionError):
            self.answer(user=LEAD)
        for values in ({"days": 30}, {"days": -1}, {"reason": "Because"}):
            with self.assertRaises(frappe.ValidationError):
                self.answer(**values)

    def test_what_isnt_escalated_takes_no_answer(self):
        self.late = self.task("Fresh work", add_days(nowdate(), 3))
        with self.assertRaises(frappe.ValidationError):
            self.answer()


class TestClosing(FollowUpCase):
    def ticket(self, subject="Hi"):
        return str(make_assigned_ticket(subject, DEV[0], status_category="Open"))

    def close(self, user, tickets, outcome="No request in it", note=""):
        return run_as_user(
            user[0], lambda: api.close_escalated_tickets(tickets, outcome, note)
        )

    def test_its_assignee_and_a_manager_close_several(self):
        mine, other = self.ticket(), self.ticket("Test")
        self.assertEqual(self.close(DEV, [mine])["closed"], [mine])
        self.assertEqual(self.close(MANAGER, [mine, other])["failed"], [])
        self.assertEqual(frappe.db.get_value("HD Ticket", other, "status"), "Closed")
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {
                    "reference_doctype": "HD Ticket",
                    "reference_name": other,
                    "content": ("like", "%No request in it%"),
                },
            )
        )

    def test_one_refused_ticket_doesnt_stop_the_others(self):
        ticket = self.ticket()
        result = self.close(MANAGER, ["999999999", ticket])
        self.assertEqual(result["closed"], [ticket])
        self.assertEqual(result["failed"][0]["name"], "999999999")

    def test_someone_elses_ticket_stays_open(self):
        ticket = self.ticket()
        result = self.close(LEAD, [ticket])
        self.assertEqual((result["closed"], len(result["failed"])), ([], 1))
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket, "status_category"), "Open"
        )

    def test_the_reason_is_required(self):
        ticket = self.ticket()
        for outcome, note in (("", ""), ("Other", " "), ("Bored", "")):
            with self.assertRaises(frappe.ValidationError):
                self.close(MANAGER, [ticket], outcome, note)


class TestChatReplies(TicketsCase):
    """A person's reply in Messages stops the ticket's first-response clock."""

    def setUp(self):
        super().setUp()
        self.customer_says("Hi, do you do ERPNext?")
        self.chat = self.row().name
        frappe.db.set_single_value(
            "HD Settings", {"auto_update_status": 1, "update_status_to": "Replied"}
        )

    def test_a_persons_reply_is_the_tickets_first_response(self):
        self.assertFalse(self.ticket().first_responded_on)
        messages.send_message(self.chat, "Hello from TBO")
        ticket = self.ticket()
        self.assertTrue(ticket.first_responded_on and ticket.last_agent_response)
        self.assertEqual((ticket.status, ticket.status_category), ("Replied", "Paused"))
        # they write again: it waits on us again
        self.customer_says("Payroll too?", message_id=self.mid + 50)
        self.assertEqual(self.ticket().status, "Open")

    def test_a_note_is_not_a_reply(self):
        messages.send_message(self.chat, "Call them", private=1)
        self.assertFalse(self.ticket().first_responded_on)

    def test_a_ticket_that_cant_be_saved_keeps_the_sent_message(self):
        with patch("helpdesk.chat_messages.record_reply", side_effect=Exception("no")):
            sent = messages.send_message(self.chat, "Hello from TBO")
        self.assertTrue(frappe.db.exists("HD Chat Message", sent["message"]))

    def test_the_patch_records_earlier_replies(self):
        from helpdesk.patches.v16_0_3 import record_chat_replies_on_tickets as fix

        with patch("helpdesk.chat_messages.tell_ticket"):
            messages.send_message(self.chat, "Hello from TBO")
        self.assertFalse(self.ticket().first_responded_on)
        fix.execute()
        ticket = self.ticket()
        self.assertTrue(ticket.first_responded_on)
        self.assertEqual(ticket.status, "Replied")
