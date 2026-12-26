# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The Copilot panel's Today card (copilot/today.py): what needs the person, and only theirs."""

import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, add_to_date, now_datetime, nowdate

from helpdesk.api import copilot_chat
from helpdesk.copilot import people, today
from helpdesk.test_utils import (
    create_agent,
    make_assigned_ticket,
    make_assignment,
    make_project,
    make_task,
)
from helpdesk.tests.test_copilot_assistant import APPROVAL, AssistantCase


class TestCopilotToday(AssistantCase):
    def setUp(self):
        super().setUp()
        self.other = create_agent("today.other@example.com").name
        # what another test file left waiting is not this one's
        frappe.db.set_value(
            "HD Ticket", {"custom_copilot_waiting": 1}, "custom_copilot_waiting", 0
        )

    def card(self, user=None) -> dict:
        """The person's card, by key; a part that failed and was logged fails the test."""
        frappe.set_user(user or self.dev)
        with patch("frappe.log_error") as logged:
            items = copilot_chat.get_today()
        logged.assert_not_called()
        frappe.set_user("Administrator")
        self.order = [item["level"] for item in items]
        return {item["key"]: item for item in items}

    def task(self, subject: str, due, user=None) -> str:
        self.project = getattr(self, "project", None) or make_project("Today card").name
        name = make_task(self.project, subject).name
        frappe.db.set_value("Task", name, {"exp_end_date": due, "status": "Open"})
        make_assignment("Task", name, user or self.dev)
        return name

    def test_nobody_is_shown_another_persons_things(self):
        run, _approval = self.pending_fix()
        self.task("Late report", add_days(nowdate(), -10))
        self.assertIn("decision:fix", self.card())
        others = self.card(self.other)
        self.assertNotIn("decision:fix", others)
        self.assertNotIn("overdue_tasks", others)
        self.assertNotIn(str(run.ticket), json.dumps(others))

    def test_a_fix_shows_its_card_in_the_chat_and_decides_nothing(self):
        run, approval = self.pending_fix()
        item = self.card()["decision:fix"]
        self.assertEqual(item["level"], "urgent")
        self.assertEqual(
            item["lines"][0]["text"], f"Ticket #{run.ticket}: Volume discount wrong"
        )
        frappe.set_user(self.dev)
        chat = copilot_chat.show_decision(**item["action"]["show"])
        last = chat["messages"][-1]["card"]
        self.assertEqual(last["actions"][0]["verb"], "approve")
        self.assertEqual(last["actions"][0]["data"]["approval"], approval.name)
        self.assertEqual(
            frappe.db.get_value(APPROVAL, approval.name, "status"), "Pending"
        )

    def test_another_persons_decision_is_not_shown_by_name(self):
        _run, approval = self.pending_fix()
        frappe.set_user(self.other)
        chat = copilot_chat.show_decision("fix", approval.name)
        last = chat["messages"][-1]["card"]
        self.assertIn("no longer waits", last["lines"][0])
        self.assertFalse(last["actions"])

    def test_work_is_split_into_late_and_due_today(self):
        late = [self.task(f"Late {n}", add_days(nowdate(), -10 - n)) for n in range(5)]
        due = self.task("Due now", nowdate())
        self.task("Later", add_days(nowdate(), 9))
        ticket = make_assigned_ticket(
            "Past its time",
            self.dev,
            status_category="Open",
            resolution_by=add_to_date(now_datetime(), hours=-3),
        )
        card = self.card()
        self.assertEqual(
            (card["overdue_tasks"]["count"], card["overdue_tasks"]["more"]), (5, 2)
        )
        # the longest late first
        self.assertEqual(
            card["overdue_tasks"]["lines"][0]["to"], f"/my-work?task={late[-1]}"
        )
        self.assertEqual(
            [line["to"] for line in card["tasks_today"]["lines"]],
            [f"/my-work?task={due}"],
        )
        self.assertEqual(
            card["overdue_tickets"]["lines"][0]["to"], f"/tickets/{ticket}"
        )
        self.assertEqual(self.order, sorted(self.order, key=today.LEVELS.index))

    def test_choosing_who_takes_a_ticket_is_asked_of_who_may(self):
        ticket = make_assigned_ticket("Who takes it", self.other)
        frappe.db.set_value(
            "HD Ticket",
            ticket,
            {"custom_copilot_waiting": 1, "status_category": "Open"},
        )
        with patch.object(
            people, "may_assign", side_effect=lambda user, _customer: user == self.dev
        ):
            self.assertEqual(
                self.card()["to_assign"]["action"]["to"], f"/tickets/{ticket}"
            )
            self.assertNotIn("to_assign", self.card(self.other))

    def test_chats_are_theirs_or_nobodys_and_can_still_be_answered(self):
        def row(name, group="waiting", who=(), minutes=5, overdue=False):
            return {
                "name": name,
                "contact_name": name,
                "group": group,
                "assignees": [{"user": u} for u in who],
                "waiting_minutes": minutes,
                "overdue": overdue,
            }

        rows = [
            row("mine", who=[self.dev], minutes=125),
            row("nobodys"),
            row("theirs", who=[self.other]),
            row("too-late", group="over"),
        ]
        with (
            patch("helpdesk.chat_messages.can_use", return_value=True),
            patch(
                "helpdesk.api.messages.get_conversations", return_value={"data": rows}
            ),
        ):
            item = self.card()["chats"]
            self.assertEqual([r["text"] for r in item["lines"]], ["mine", "nobodys"])
            self.assertEqual(item["detail"], "The longest has waited 2 hours")
            self.assertEqual(item["level"], "today")
            rows[0]["overdue"] = True
            self.assertEqual(self.card()["chats"]["level"], "urgent")

    def test_the_real_chat_lists_can_be_read(self):
        """Unpatched, for someone who may use both pages: no part fails."""
        frappe.get_doc("User", self.dev).add_roles("Agent Manager")
        self.card()

    def test_one_part_failing_leaves_the_rest(self):
        self.pending_fix()
        frappe.set_user(self.dev)
        with (
            patch("helpdesk.api.work.get_due_now", side_effect=ValueError),
            patch("frappe.log_error") as logged,
        ):
            items = copilot_chat.get_today()
        logged.assert_called_once()
        self.assertEqual([i["key"] for i in items], ["decision:fix"])

    def test_customers_may_not_read_it(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            copilot_chat.get_today()
