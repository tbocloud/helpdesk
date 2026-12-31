from datetime import datetime, time
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate

from helpdesk import overtime
from helpdesk.api import task_time as api
from helpdesk.tasky.time_sessions import day_left
from helpdesk.team_dashboard import logged_hours
from helpdesk.test_utils import (
    freeze_work_day,
    hold_commits,
    make_assignment,
    make_project,
    make_task,
    make_tasky_user,
    make_timesheet,
    run_as_user,
    set_work_settings,
)
from helpdesk.work_hours import day_limit, max_hours

LEAD = ("lead.over@overtime.example", "Latha Nair")
DEV = ("dev.over@overtime.example", "Dev Menon")
OTHER = ("other.over@overtime.example", "Oommen Paul")
SHEET = overtime.SHEET


class OvertimeCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        freeze_work_day(self, 21)
        self.addCleanup(frappe.set_user, "Administrator")
        self.today = getdate()
        set_work_settings(
            lunch_start="13:00:00",
            lunch_end="14:00:00",
            max_hours_per_day=8,
            hand_entry_days=2,
        )
        ai = patch.object(overtime, "call_haiku", side_effect=ConnectionError)
        self.ai = ai.start()
        self.addCleanup(ai.stop)
        for user in (LEAD, DEV, OTHER):
            make_tasky_user(*user)
        self.project = make_project(
            "Overtime - ERP",
            members=[(DEV[0], "Developer"), (OTHER[0], "Developer")],
        ).name
        frappe.db.set_value("Project", self.project, "project_lead", LEAD[0])
        self.first = self.new_task("Go-live data check")
        self.second = self.new_task("Print format")

    def new_task(self, subject) -> str:
        task = make_task(self.project, subject).name
        make_assignment("Task", task, DEV[0])
        frappe.db.set_value(
            "Task",
            task,
            {
                "exp_end_date": add_days(self.today, 10),
                "custom_estimated_hours": 4,
                "creation": add_days(self.today, -9),
            },
        )
        return task

    def ask(self, hours=(1.5, 0.5), start="18:30", day=None, user=DEV, **kwargs):
        tasks = [
            {"task": task, "hours": h, "work_done": "Checked the opening balances"}
            for task, h in zip((self.first, self.second), hours, strict=False)
        ]
        params = {
            "work_date": str(day or self.today),
            "from_time": start,
            "tasks": tasks,
            "reason": "The client goes live tomorrow",
            **kwargs,
        }
        return run_as_user(user[0], lambda: api.submit_overtime(**params))["name"]

    def decide(self, name, user=LEAD, **kwargs):
        return run_as_user(user[0], lambda: api.decide_overtime(name, **kwargs))

    def normal_day(self, hours=8):
        run_as_user(
            DEV[0],
            lambda: make_timesheet(
                self.project,
                hours,
                datetime.combine(self.today, time(10)),
                self.first,
            ),
        )

    def sheets(self, name) -> list:
        return frappe.get_all(
            "Timesheet",
            {"overtime_sheet": name},
            ["name", "owner", "docstatus", "total_hours"],
        )


class TestDayLimit(OvertimeCase):
    def test_a_day_holds_eight_hours_with_the_lunch_break(self):
        self.assertEqual((max_hours(self.today), day_limit(self.today)), (7, 8))

    def test_a_day_off_holds_none(self):
        with patch("helpdesk.work_hours.work_windows", return_value=[]):
            self.assertEqual(day_limit(self.today), 0)


class TestAsking(OvertimeCase):
    def test_it_waits_and_counts_nowhere(self):
        name = self.ask()
        doc = frappe.get_doc(SHEET, name)
        self.assertEqual((doc.status, doc.hours), ("Waiting", 2))
        self.assertEqual(self.sheets(name), [])
        self.assertTrue(
            frappe.db.exists(
                "HD Notification", {"user_to": LEAD[0], "reference_name": name}
            )
        )

    def test_the_work_day_is_not_overtime(self):
        with self.assertRaises(frappe.ValidationError):
            self.ask(start="16:00")
        # nor is lunch
        with self.assertRaises(frappe.ValidationError):
            self.ask(hours=(0.5,), start="13:15")

    def test_before_the_work_day_is(self):
        self.assertTrue(self.ask(start="07:30"))

    def test_not_before_it_is_worked(self):
        with self.assertRaises(frappe.ValidationError):
            self.ask(hours=(3,), start="19:30")

    def test_not_twice_for_the_same_time(self):
        self.ask()
        with self.assertRaises(frappe.ValidationError):
            self.ask(start="19:00")

    def test_not_for_a_day_too_long_ago(self):
        with self.assertRaises(frappe.ValidationError):
            self.ask(day=add_days(self.today, -20))

    def test_a_reason_and_the_work_done_are_needed(self):
        with self.assertRaises(frappe.ValidationError):
            self.ask(reason=" ")
        with self.assertRaises(frappe.ValidationError):
            self.ask(tasks=[{"task": self.first, "hours": 1}])

    def test_taking_it_back(self):
        name = self.ask()
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OTHER[0], lambda: api.withdraw_overtime(name))
        run_as_user(DEV[0], lambda: api.withdraw_overtime(name))
        with self.assertRaises(frappe.ValidationError):
            self.decide(name, approve=1)
        self.assertTrue(self.ask())


class TestDeciding(OvertimeCase):
    def test_approved_it_is_a_timesheet_beside_the_normal_day(self):
        self.normal_day()
        name = self.ask()
        self.decide(name, approve=1)
        sheet = self.sheets(name)[0]
        self.assertEqual(
            (sheet.owner, sheet.docstatus, sheet.total_hours), (DEV[0], 1, 2)
        )
        self.assertEqual(
            frappe.db.get_value("Task", self.first, "custom_actual_hours"), 1.5
        )
        hours = sum(
            r["hours"]
            for r in logged_hours(self.today, self.today)
            if r["user"] == DEV[0]
        )
        self.assertEqual(hours, 10)

    def test_it_does_not_use_up_the_normal_day(self):
        self.normal_day(5)
        self.decide(self.ask(), approve=1)
        self.assertEqual(day_left(DEV[0], self.today), 3)

    def test_part_of_it(self):
        name = self.ask()
        rows = {r.task: r.name for r in frappe.get_doc(SHEET, name).tasks}
        hours = {rows[self.first]: 1, rows[self.second]: 0}
        with self.assertRaises(frappe.ValidationError):
            self.decide(name, approve=1, hours=hours)
        result = self.decide(
            name, approve=1, hours=hours, note="The print format could wait"
        )
        self.assertEqual(result, {"status": "Partly approved", "approved_hours": 1})
        self.assertEqual(self.sheets(name)[0].total_hours, 1)

    def test_never_more_than_was_asked(self):
        name = self.ask()
        row = frappe.get_doc(SHEET, name).tasks[0].name
        with self.assertRaises(frappe.ValidationError):
            self.decide(name, approve=1, hours={row: 5}, note="More")

    def test_declined_with_a_note(self):
        name = self.ask()
        with self.assertRaises(frappe.ValidationError):
            self.decide(name, approve=0)
        self.decide(name, approve=0, note="It could wait")
        self.assertEqual(self.sheets(name), [])
        with self.assertRaises(frappe.ValidationError):
            self.decide(name, approve=1)

    def test_not_ones_own_and_not_a_teammate(self):
        name = self.ask()
        for user in (DEV, OTHER):
            with self.assertRaises(frappe.PermissionError):
                self.decide(name, user, approve=1)
        frappe.db.set_value("Project", self.project, "project_lead", DEV[0])
        with self.assertRaises(frappe.PermissionError):
            self.decide(name, DEV, approve=1)

    def test_who_sees_it(self):
        name = self.ask()

        def seen(user, team):
            data = run_as_user(user[0], lambda: api.get_overtime_sheets(team))
            return [s["name"] for s in data["sheets"]], data["waiting"]

        self.assertEqual(seen(LEAD, 1), ([name], 1))
        self.assertEqual(seen(DEV, 0), ([name], 0))
        self.assertEqual(seen(OTHER, 1), ([], 0))
        # the suggestion is for whoever decides
        own = run_as_user(DEV[0], api.get_overtime_sheets)["sheets"][0]
        self.assertEqual((own["verdict"], own["points"]), (None, []))


class TestWasItNeeded(OvertimeCase):
    def marks(self, name) -> dict:
        points = frappe.parse_json(frappe.db.get_value(SHEET, name, "points"))
        return {p["text"]: p["mark"] for p in points}

    def test_a_full_day_and_a_due_task_look_fair(self):
        self.normal_day()
        frappe.db.set_value("Task", self.first, "exp_end_date", add_days(self.today, 1))
        name = self.ask()
        self.assertEqual(frappe.db.get_value(SHEET, name, "verdict"), "Fair")

    def test_a_short_day_with_nothing_due_is_to_check(self):
        self.normal_day(3)
        name = self.ask()
        self.assertEqual(frappe.db.get_value(SHEET, name, "verdict"), "Check")
        self.assertEqual(
            self.marks(name)["3 h of the normal day's 7 h was logged"], "check"
        )

    def test_a_task_far_over_its_time_is_pointed_out(self):
        frappe.db.set_value("Task", self.second, "custom_actual_hours", 9)
        self.assertIn(
            "Print format has taken 9 h 30 min, 4 h expected", self.marks(self.ask())
        )

    def test_the_ai_answer_is_used_when_it_can_be(self):
        self.ai.side_effect = None
        self.ai.return_value = {
            "response": {"verdict": "Mostly fair", "note": "A go-live."}
        }
        name = self.ask()
        self.assertEqual(
            frappe.db.get_value(SHEET, name, ["verdict", "verdict_note"]),
            ("Mostly fair", "A go-live."),
        )
