from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk import task_time
from helpdesk.api import task_time as api
from helpdesk.tasky import api as tasky
from helpdesk.test_utils import (
    freeze_work_day,
    hold_commits,
    make_assignment,
    make_project,
    make_task,
    make_tasky_user,
    run_as_user,
    set_work_settings,
)

LEAD = ("lead.time@task-time.example", "Latha Nair")
DEV = ("dev.time@task-time.example", "Dev Menon")
OTHER = ("other.time@task-time.example", "Oommen Paul")
WARNING = task_time.WARNING


class TaskTimeCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        freeze_work_day(self, 16)
        self.addCleanup(frappe.set_user, "Administrator")
        set_work_settings(
            lunch_start=None,
            lunch_end=None,
            max_hours_per_day=8,
            task_time_warnings=1,
            ai_task_estimates=1,
        )
        for user in (LEAD, DEV, OTHER):
            make_tasky_user(*user)
        self.project = make_project(
            "Task Time - ERP",
            members=[(DEV[0], "Developer"), (OTHER[0], "Developer")],
        ).name
        frappe.db.set_value("Project", self.project, "project_lead", LEAD[0])
        self.task = make_task(self.project, "Payroll report").name
        make_assignment("Task", self.task, DEV[0])

    def run_timer(self, hours: float, expected: float = 0, estimate: float = 2):
        frappe.db.set_value(
            "Task",
            self.task,
            {
                "status": "Working",
                "custom_timer_start": add_to_date(now_datetime(), minutes=-hours * 60),
                "custom_timer_user": DEV[0],
                "custom_estimated_hours": estimate,
                "expected_hours": expected,
            },
        )

    def steps(self) -> list[int]:
        return frappe.get_all(
            WARNING, {"task": self.task}, pluck="step", order_by="step asc"
        )

    def told(self, user) -> list[str]:
        return frappe.get_all(
            "HD Notification",
            {
                "user_to": user[0],
                "reference_name": self.task,
                "notification_type": "Reminder",
            },
            pluck="message",
        )

    def questions(self, user=DEV) -> list[dict]:
        return run_as_user(user[0], api.get_time_questions)

    def answer(self, user=DEV, **kwargs):
        name = self.questions()[0]["name"]
        params = {"name": name, "reason": "I'm stuck on something", **kwargs}
        return run_as_user(user[0], lambda: api.answer_time_question(**params))


class TestNoticing(TaskTimeCase):
    def test_within_the_time_nothing_is_said(self):
        self.run_timer(1.5)
        task_time.watch()
        self.assertEqual(self.steps(), [])

    def test_near_the_end_is_a_reminder_not_a_question(self):
        self.run_timer(1.7)
        task_time.watch()
        task_time.watch()
        self.assertEqual(self.steps(), [80])
        self.assertEqual(self.questions(), [])
        self.assertEqual(len(self.told(DEV)), 1)

    def test_past_it_asks_why(self):
        self.run_timer(2.5)
        asked = self.questions()
        self.assertEqual(
            (asked[0]["expected"], round(asked[0]["taken"], 1)), (2.0, 2.5)
        )
        self.assertEqual(self.steps(), [100])
        self.assertEqual(self.told(LEAD), [])

    def test_a_few_minutes_past_a_short_task_are_let_go(self):
        self.run_timer(0.6, estimate=0.5)
        self.assertEqual(self.questions(), [])

    def test_the_hubs_own_expectation_counts_without_an_estimate(self):
        self.run_timer(2.5, expected=2, estimate=0)
        self.assertEqual(self.questions()[0]["expected"], 2)

    def test_without_either_nothing_is_asked(self):
        self.run_timer(5, estimate=0)
        self.assertEqual(self.questions(), [])

    def test_a_raised_estimate_ends_the_question(self):
        self.run_timer(2.5)
        self.assertEqual(len(self.questions()), 1)
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 6)
        self.assertEqual(self.questions(), [])

    def test_turned_off(self):
        set_work_settings(task_time_warnings=0)
        self.run_timer(5)
        task_time.watch()
        self.assertEqual((self.steps(), self.questions()), ([], []))

    def test_only_the_person_with_the_timer_is_asked(self):
        self.run_timer(2.5)
        self.assertEqual(self.questions(OTHER), [])

    def test_far_over_the_lead_is_told_with_the_reason(self):
        self.run_timer(3.2)
        task_time.watch()
        # they get half an hour to say why first
        self.assertEqual(self.told(LEAD), [])
        self.answer(note="Waiting on the tax table")
        told = self.told(LEAD)
        self.assertEqual(len(told), 1)
        self.assertIn("Waiting on the tax table", told[0])
        task_time.watch()
        self.assertEqual(len(self.told(LEAD)), 1)

    def test_far_over_without_a_reason_the_lead_is_told_anyway(self):
        self.run_timer(3.2)
        task_time.watch()
        frappe.db.set_value(
            WARNING,
            {"task": self.task},
            "creation",
            now_datetime() - timedelta(minutes=31),
            update_modified=False,
        )
        task_time.watch()
        self.assertIn("haven't said why", self.told(LEAD)[0])


class TestAnswering(TaskTimeCase):
    def test_an_answer_ends_the_question_until_the_next_step(self):
        self.run_timer(2.5)
        self.answer()
        self.assertEqual(self.questions(), [])
        self.run_timer(3.1)
        self.assertEqual(len(self.questions()), 1)
        self.assertEqual(self.steps(), [100, 150])

    def test_someone_else_cannot_answer(self):
        self.run_timer(2.5)
        with self.assertRaises(frappe.PermissionError):
            self.answer(OTHER)

    def test_other_needs_a_line(self):
        self.run_timer(2.5)
        with self.assertRaises(frappe.ValidationError):
            self.answer(reason="Other")

    def test_stopping_the_timer(self):
        self.run_timer(2.5)
        self.answer(reason="I left the timer running", stop=1)
        self.assertIsNone(frappe.db.get_value("Task", self.task, "custom_timer_start"))

    def test_the_lead_agrees_a_longer_time(self):
        self.run_timer(2.5)
        with self.assertRaises(frappe.ValidationError):
            self.answer(reason=task_time.TOO_SHORT, proposed_hours=2)
        name = self.answer(reason=task_time.TOO_SHORT, proposed_hours=5)["name"]
        self.assertEqual(len(self.told(LEAD)), 1)
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OTHER[0], lambda: api.agree_expected_time(name))
        with self.assertRaises(frappe.PermissionError):
            run_as_user(DEV[0], lambda: api.agree_expected_time(name))
        detail = run_as_user(LEAD[0], lambda: tasky.get_task_detail(self.task))
        self.assertTrue(detail["time"]["answers"][0]["can_agree"])
        run_as_user(LEAD[0], lambda: api.agree_expected_time(name))
        self.assertEqual(
            frappe.db.get_value("Task", self.task, "custom_estimated_hours"), 5
        )


class TestExpecting(TaskTimeCase):
    def fill(self, hours, reason="Three reports like it took two hours"):
        with patch.object(
            task_time,
            "call_haiku",
            return_value={"response": {"hours": hours, "reason": reason}},
        ) as ai:
            task_time.set_expected(self.task)
        return ai, frappe.db.get_value(
            "Task",
            self.task,
            ["expected_hours", "expected_note", "custom_estimated_hours"],
            as_dict=True,
        )

    def test_it_is_not_an_estimate(self):
        """Hours over an estimate wait for the manager; a guess must not cause that."""
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 0)
        _ai, task = self.fill(2)
        self.assertEqual((task.expected_hours, task.custom_estimated_hours), (2, 0))
        self.assertIn("Three reports", task.expected_note)

    def test_an_estimated_task_is_left_alone(self):
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 3)
        ai, _task = self.fill(2)
        ai.assert_not_called()

    def test_an_unusable_answer_falls_back_on_finished_tasks(self):
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 0)
        with patch.object(
            task_time,
            "finished_like",
            return_value=[frappe._dict(subject="Report", hours=h) for h in (1, 2, 4)],
        ):
            _ai, task = self.fill(0)
        self.assertEqual(task.expected_hours, 2)

    def test_the_run_stops_when_the_ai_is_away(self):
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 0)
        with patch.object(task_time, "call_haiku", side_effect=ConnectionError) as ai:
            self.assertEqual(task_time.fill_expected(), 0)
        self.assertEqual(ai.call_count, 1)


class TestReport(TaskTimeCase):
    def report(self, user=LEAD) -> dict:
        today = str(frappe.utils.getdate())
        data = run_as_user(user[0], lambda: api.get_time_report(today, today))
        return {row["user"]: row for row in data["people"]}

    def finish(self, taken=3, **values):
        frappe.db.set_value(
            "Task",
            self.task,
            {
                "status": "Completed",
                "completed_on": frappe.utils.nowdate(),
                "custom_estimated_hours": 2,
                "custom_actual_hours": taken,
                "custom_timer_start": None,
                **values,
            },
        )

    def test_taken_against_expected_with_the_reason(self):
        self.run_timer(2.5)
        self.answer()
        self.finish()
        row = self.report(DEV)[DEV[0]]
        self.assertEqual((row["expected"], row["taken"], row["percent"]), (2, 3, 150))
        self.assertEqual(row["reason"], "I'm stuck on something")

    def test_a_person_sees_only_themselves(self):
        self.finish()
        self.assertEqual(self.report(OTHER), {})

    def test_a_time_agreed_too_short_is_left_out(self):
        self.run_timer(2.5)
        name = self.answer(reason=task_time.TOO_SHORT, proposed_hours=5)["name"]
        run_as_user(LEAD[0], lambda: api.agree_expected_time(name))
        self.finish()
        self.assertEqual(self.report(DEV)[DEV[0]]["tasks"], 0)
