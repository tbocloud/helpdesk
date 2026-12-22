# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt

"""A project's tasks, person by person: the Checklist and the Board list each
person's tasks together, people A-Z, each one's by due date (docs/task-order.md)."""

import json

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from helpdesk.tasky import api
from helpdesk.test_utils import (
    create_agent,
    hold_commits,
    make_planned_task,
    make_project,
)
from helpdesk.test_utils import make_task_in_status as make_task

# named so A-Z by name differs from A-Z by email
ZARA = ("zara.order@person-order.example", "Anjali")
ANU = ("anu.order@person-order.example", "Bindu")
BEN = ("ben.order@person-order.example", "Chitra")
PHASE = "Build"


def day(n: int) -> str:
    return add_days(nowdate(), n)


class TestPersonOrder(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        frappe.set_user("Administrator")
        for email, first_name in (ZARA, ANU, BEN):
            create_agent(email, first_name, "Order")
        self.project = make_project("Person order rollout").name

    def task(self, subject, who=None, due=None, status="Open", **values) -> str:
        return make_task(
            self.project,
            subject,
            status,
            custom_phase=PHASE,
            exp_end_date=due,
            _assign=json.dumps([p[0] for p in who] if who else []),
            **values,
        )

    def subjects(self, tasks) -> list[str]:
        return [t["subject"] for t in tasks]

    def test_the_checklist_lists_each_persons_tasks_by_due_date(self):
        # made in a mixed order, as tasks come in
        self.task("Ben later", [BEN], day(5))
        self.task("Nobody's", None, day(1))
        self.task("Zara undated", [ZARA])
        self.task("Anu soon", [ANU], day(1))
        self.task("Zara soon", [ZARA], day(2))
        self.task("Ben soon", [BEN], day(3))
        # with two people, under the first: the one its row shows
        self.task("Anu and Zara", [ANU, ZARA], day(4))
        self.task("Zara overdue", [ZARA], day(-2))

        expected = [
            # Anjali (zara@), Bindu (anu@), Chitra (ben@), then no one
            "Zara overdue",
            "Zara soon",
            "Zara undated",
            "Anu soon",
            "Anu and Zara",
            "Ben soon",
            "Ben later",
            "Nobody's",
        ]
        phase = api.get_phase_tasks(self.project, PHASE)
        self.assertEqual(self.subjects(phase), expected)
        # the unphased and filtered lists come from the dashboard, in the same order
        dashboard = api.get_project_dashboard(self.project)
        self.assertEqual(self.subjects(dashboard["tasks"]), expected)

    def test_the_project_board_reads_person_by_person(self):
        self.task("Ben open", [BEN], day(1))
        self.task("Zara open later", [ZARA], day(6))
        self.task("Zara open soon", [ZARA], day(2))
        self.task("Anu working", [ANU], day(3), status="Working")
        self.task("Ben working", [BEN], day(1), status="Working")
        self.task("Zara done first", [ZARA], status="Completed", completed_on=day(-3))
        self.task("Ben done", [BEN], status="Completed", completed_on=day(-1))
        self.task("Zara done last", [ZARA], status="Completed", completed_on=day(-1))

        columns = api.get_kanban_tasks(self.project)["columns"]

        self.assertEqual(
            self.subjects(columns["Open"]),
            ["Zara open soon", "Zara open later", "Ben open"],
        )
        self.assertEqual(
            self.subjects(columns["Working"]), ["Anu working", "Ben working"]
        )
        # finished: person by person, each one's latest first
        self.assertEqual(
            self.subjects(columns["Completed"]),
            ["Zara done last", "Zara done first", "Ben done"],
        )

    def test_my_own_board_keeps_its_order(self):
        # really assigned (a ToDo), as the personal board looks them up
        make_planned_task(self.project, "Older", ZARA[0], 1, day(1))
        make_planned_task(self.project, "Newer", ZARA[0], 1, day(9))

        frappe.set_user(ZARA[0])
        columns = api.get_kanban_tasks()["columns"]
        # newest first, as before: it is one person's anyway
        self.assertEqual(self.subjects(columns["Open"]), ["Newer", "Older"])
