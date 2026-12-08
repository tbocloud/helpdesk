from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.helpdesk.doctype.timesheet.timesheet import Timesheet
from helpdesk.tasky import api as tasky
from helpdesk.test_utils import (
    freeze_work_day,
    get_task_timesheets,
    hold_commits,
    make_assignment,
    make_employee,
    make_project,
    make_task,
    make_tasky_user,
    run_as_user,
)

PM = ("pm.complete@complete-task.example", "Anjali Pillai")
LEAD = ("lead.complete@complete-task.example", "Rahul Nair")
DEV = ("dev.complete@complete-task.example", "Meera Joseph")
OTHER_DEV = ("other.complete@complete-task.example", "Vivek Kumar")


class TestCompleteTask(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        # hours are checked against the work day: not a weekend or a day with no hours
        freeze_work_day(self)
        self.addCleanup(frappe.set_user, "Administrator")

        make_tasky_user(*PM, roles=("Project Manager",))
        for user in (LEAD, DEV, OTHER_DEV):
            make_tasky_user(*user)

        self.project = make_project(
            "Complete Task - ERP Rollout",
            members=[
                (LEAD[0], "Developer"),
                (DEV[0], "Developer"),
                (OTHER_DEV[0], "Developer"),
            ],
            owner=PM[0],
        ).name
        frappe.db.set_value("Project", self.project, "project_lead", LEAD[0])
        self.task = make_task(self.project, "Map chart of accounts").name
        make_assignment("Task", self.task, DEV[0])

    def complete(self, user=DEV, **kwargs):
        params = {"task": self.task, "hours_worked": 2.5, "notes": "Accounts mapped"}
        params.update(kwargs)
        return run_as_user(user[0], lambda: tasky.complete_task(**params))

    def assert_not_completed(self):
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Open")
        self.assertEqual(get_task_timesheets(self.task), [])

    def test_hours_are_required(self):
        for hours in (None, "", 0, "0", -1, "two", 24.5):
            with self.assertRaises(frappe.ValidationError, msg=repr(hours)):
                self.complete(hours_worked=hours)
        self.assert_not_completed()

    def test_notes_are_required(self):
        for notes in (None, "", "   \n "):
            with self.assertRaises(frappe.ValidationError):
                self.complete(notes=notes)
        self.assert_not_completed()

    def test_completion_logs_a_submitted_timesheet(self):
        result = self.complete(notes="  Accounts mapped to the GCC template  ")

        self.assertEqual(result["status"], "Completed")
        self.assertEqual(result["timesheet_status"], "Submitted")
        self.assertEqual(get_task_timesheets(self.task), [result["timesheet"]])

        ts = frappe.get_doc("Timesheet", result["timesheet"])
        self.assertEqual(ts.owner, DEV[0])
        self.assertEqual(ts.docstatus, 1)
        self.assertEqual(ts.total_hours, 2.5)
        self.assertFalse(ts.employee)
        [log] = ts.time_logs
        self.assertEqual(log.task, self.task)
        self.assertEqual(log.project, self.project)
        self.assertEqual(log.hours, 2.5)
        self.assertEqual(log.description, "Accounts mapped to the GCC template")
        self.assertTrue(log.completed)
        # the logged time ends now
        self.assertLess(
            abs(
                (
                    frappe.utils.get_datetime(log.to_time) - frappe.utils.now_datetime()
                ).total_seconds()
            ),
            120,
        )

        mine = run_as_user(DEV[0], tasky.get_my_timesheets)
        self.assertIn(result["timesheet"], [t["name"] for t in mine])

    def test_a_task_with_the_longest_subject_still_completes(self):
        # a content task's subject is cut at 140; "Task: " in front made the
        # timesheet's title too long, and completing it failed
        frappe.db.set_value("Task", self.task, "subject", "Writer: " + "x" * 132)

        result = self.complete()

        self.assertEqual(result["status"], "Completed")
        title = frappe.db.get_value("Timesheet", result["timesheet"], "title")
        self.assertEqual(len(title), 140)
        self.assertTrue(title.startswith("Task: Writer: x"))

    def test_timesheet_links_the_employee_when_there_is_one(self):
        employee = make_employee(DEV[0], "Meera Joseph").name
        result = self.complete()
        self.assertEqual(
            frappe.db.get_value("Timesheet", result["timesheet"], "employee"), employee
        )

    def test_tracked_time_is_not_counted_twice(self):
        # a paused timer already added its 1.5h to actual hours
        frappe.db.set_value(
            "Task",
            self.task,
            {"custom_actual_hours": 1.5, "custom_timer_elapsed": 1.5},
        )
        self.complete(hours_worked=2)
        actual, elapsed = frappe.db.get_value(
            "Task", self.task, ["custom_actual_hours", "custom_timer_elapsed"]
        )
        self.assertEqual(actual, 2)
        self.assertEqual(elapsed, 0)

    def test_review_project_still_records_the_time(self):
        frappe.db.set_value("Project", self.project, "review_before_done", 1)
        result = self.complete()

        self.assertEqual(result["status"], "Pending Review")
        self.assertEqual(
            frappe.db.get_value("Task", self.task, "status"), "Pending Review"
        )
        self.assertEqual(result["timesheet_status"], "Submitted")
        self.assertEqual(get_task_timesheets(self.task), [result["timesheet"]])

        # the lead signs off without logging hours of their own
        run_as_user(LEAD[0], lambda: tasky.approve_task(task=self.task))
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Completed")
        self.assertEqual(len(get_task_timesheets(self.task)), 1)

    def test_sent_for_review_waits_for_the_lead_on_any_project(self):
        # dropped on In review on a project that doesn't ask for reviews
        result = self.complete(for_review=True)

        self.assertEqual(result["status"], "Pending Review")
        self.assertEqual(
            frappe.db.get_value("Task", self.task, "status"), "Pending Review"
        )
        self.assertEqual(get_task_timesheets(self.task), [result["timesheet"]])
        self.assertTrue(
            frappe.db.exists(
                "HD Notification",
                {"user_to": LEAD[0], "reference_name": self.task},
            )
        )

        run_as_user(LEAD[0], lambda: tasky.approve_task(task=self.task))
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Completed")

    def test_completing_without_review_still_completes(self):
        result = self.complete(for_review="0")
        self.assertEqual(result["status"], "Completed")

    def test_one_click_approve_offers_the_rating_only_to_a_rater(self):
        frappe.db.set_value("Task", self.task, "status", "Pending Review")
        result = run_as_user(LEAD[0], lambda: tasky.approve_task(task=self.task))
        # the lead reviews it, so may still rate it; nothing is rated yet
        self.assertTrue(result["quality"]["can_rate"])
        self.assertIsNone(result["quality"]["rating"])

        # someone who worked on it may approve it but never rate it
        own = make_task(self.project, "Import opening balances").name
        make_assignment("Task", own, LEAD[0])
        frappe.db.set_value("Task", own, "status", "Pending Review")
        result = run_as_user(LEAD[0], lambda: tasky.approve_task(task=own))
        self.assertEqual(result["status"], "Completed")
        self.assertFalse(result["quality"]["can_rate"])

    def test_failed_timesheet_fails_the_completion(self):
        with patch.object(
            Timesheet, "validate", side_effect=frappe.ValidationError("disk full")
        ), self.assertRaises(frappe.ValidationError):
            self.complete()
        self.assert_not_completed()

    def test_failed_submit_keeps_a_draft_timesheet(self):
        with patch.object(
            Timesheet,
            "before_submit",
            create=True,
            side_effect=frappe.ValidationError("period closed"),
        ):
            result = self.complete()

        self.assertEqual(result["status"], "Completed")
        self.assertEqual(result["timesheet_status"], "Draft")
        ts = frappe.get_doc("Timesheet", result["timesheet"])
        self.assertEqual(ts.docstatus, 0)
        self.assertEqual(ts.total_hours, 2.5)

    def test_completed_task_cannot_be_completed_again(self):
        self.complete()
        with self.assertRaises(frappe.ValidationError):
            self.complete()
        self.assertEqual(len(get_task_timesheets(self.task)), 1)

    def test_only_someone_who_may_edit_the_task_can_complete_it(self):
        with self.assertRaises(frappe.PermissionError):
            self.complete(user=OTHER_DEV)
        self.assert_not_completed()


class TestLogPartialWork(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.now = freeze_work_day(self)
        self.addCleanup(frappe.set_user, "Administrator")

        for user in (LEAD, DEV):
            make_tasky_user(*user)
        self.project = make_project(
            "Partial Work - ERP Rollout", members=[(DEV[0], "Developer")]
        ).name
        self.task = make_task(self.project, "Import item master").name
        make_assignment("Task", self.task, DEV[0])
        frappe.db.set_value("Task", self.task, "status", "Working")

    def log(self, hours=2, user=DEV, **kwargs):
        params = {
            "task": self.task,
            "days": [{"date": str(frappe.utils.getdate()), "hours": hours}],
            "notes": "Half the items imported",
        }
        params.update(kwargs)
        return run_as_user(user[0], lambda: tasky.log_partial_work(**params))

    def test_logs_the_hours_and_keeps_the_task_in_progress(self):
        result = self.log()

        self.assertEqual(result["status"], "Working")
        self.assertEqual(result["hours_logged"], 2)
        self.assertEqual(get_task_timesheets(self.task), [result["timesheet"]])
        ts = frappe.get_doc("Timesheet", result["timesheet"])
        self.assertEqual(ts.owner, DEV[0])
        [log] = ts.time_logs
        self.assertEqual(log.hours, 2)
        self.assertEqual(log.description, "Half the items imported")
        self.assertFalse(log.completed)

    def test_the_timer_stops_and_its_time_is_not_counted_twice(self):
        # a paused timer already added its 1.5h to actual hours
        frappe.db.set_value(
            "Task",
            self.task,
            {"custom_actual_hours": 1.5, "custom_timer_elapsed": 1.5},
        )
        self.log(hours=2)
        actual, elapsed, start = frappe.db.get_value(
            "Task",
            self.task,
            ["custom_actual_hours", "custom_timer_elapsed", "custom_timer_start"],
        )
        self.assertEqual(actual, 2)
        self.assertEqual(elapsed, 0)
        self.assertIsNone(start)

    def test_completing_later_logs_only_the_rest(self):
        self.log(hours=2)
        result = run_as_user(
            DEV[0],
            lambda: tasky.complete_task(
                task=self.task, hours_worked=1, notes="Rest imported"
            ),
        )
        self.assertEqual(result["status"], "Completed")
        self.assertEqual(len(get_task_timesheets(self.task)), 2)
        self.assertEqual(
            frappe.db.get_value("Task", self.task, "custom_actual_hours"), 3
        )

    def test_hours_over_the_estimate_are_refused(self):
        frappe.db.set_value("Task", self.task, "custom_estimated_hours", 1)
        with self.assertRaises(frappe.ValidationError):
            self.log(hours=2)
        self.assertEqual(get_task_timesheets(self.task), [])

    def test_notes_and_hours_are_required(self):
        with self.assertRaises(frappe.ValidationError):
            self.log(notes="  ")
        with self.assertRaises(frappe.ValidationError):
            self.log(hours=0)
        self.assertEqual(get_task_timesheets(self.task), [])

    def test_a_closed_task_takes_no_more_hours(self):
        frappe.db.set_value("Task", self.task, "status", "Completed")
        with self.assertRaises(frappe.ValidationError):
            self.log()

    def test_someone_without_access_cannot_log(self):
        with self.assertRaises(frappe.PermissionError):
            self.log(user=LEAD)

    def test_a_running_timer_is_logged_once(self):
        frappe.db.set_value(
            "Task",
            self.task,
            {
                "custom_timer_start": frappe.utils.add_to_date(self.now, hours=-1),
                "custom_timer_user": DEV[0],
            },
        )
        self.log(hours=1)

        start = frappe.db.get_value("Task", self.task, "custom_timer_start")
        self.assertIsNone(start)
        # its stretch is in the timesheet, so completing doesn't offer it again
        days = run_as_user(
            DEV[0], lambda: tasky.get_completion_days(task=self.task)
        )["days"]
        self.assertEqual(days, [])
        self.assertFalse(
            frappe.db.exists(
                "HD Task Time Session", {"task": self.task, "logged": 0}
            )
        )
