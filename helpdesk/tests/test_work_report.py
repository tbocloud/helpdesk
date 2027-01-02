# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, now_datetime, nowdate

from helpdesk import work_report
from helpdesk.test_utils import (
    hold_commits,
    make_assignment,
    make_project,
    make_task,
    make_tasky_user,
    make_timesheet,
    set_work_settings,
)

OWNER = ("owner.report@work-report.example", "Rahul Nair")
DEV = ("dev.report@work-report.example", "Meera Pillai")
IDLE = ("idle.report@work-report.example", "Vinod Kumar")
READY = {
    "status": "ready",
    "summary": "A good week.",
    "risks": ["One task is late."],
    "needs_help": [],
}


class TestWorkReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        for user in (OWNER, DEV, IDLE):
            make_tasky_user(*user)
        self.project = make_project(
            "Work report", members=[(DEV[0], "Developer"), (IDLE[0], "Developer")]
        ).name
        set_work_settings(work_report_recipients=[{"user": OWNER[0]}])
        # the AI is never called from a test
        patcher = patch("helpdesk.team_dashboard.write_analysis", return_value=READY)
        self.analysis = patcher.start()
        self.addCleanup(patcher.stop)
        frappe.cache.delete_keys("team_dashboard")

    def task(self, subject, user, **values):
        task = make_task(self.project, subject, **values)
        make_assignment("Task", task.name, user[0])
        return task.name

    def report(self, period="today", start=None, end=None):
        today = nowdate()
        return work_report.build(period, start or today, end or today)

    def person(self, report, user):
        return next(p for p in report["people"] if p["name"] == user[1])

    def test_it_counts_done_late_and_hours_per_person(self):
        done = self.task("Print format", DEV)
        frappe.db.set_value(
            "Task",
            done,
            {
                "status": "Completed",
                "completed_on": now_datetime(),
                "exp_end_date": nowdate(),
            },
        )
        late = self.task("Old servers & <b>disks</b>", DEV)
        frappe.db.set_value("Task", late, "exp_end_date", add_days(nowdate(), -30))
        self.task("Backup check", IDLE)
        with patch(
            "helpdesk.team_dashboard.logged_hours",
            return_value=[
                {"user": DEV[0], "project": None, "department": None, "hours": 3.5}
            ],
        ):
            report = self.report()
        mine = self.person(report, DEV)
        self.assertEqual((mine["tasks"], mine["overdue"]), (1, 1))
        self.assertEqual((mine["on_time_pct"], mine["hours"]), (100, 3.5))
        self.assertIn(IDLE[1], report["no_time"])
        self.assertNotIn(DEV[1], report["no_time"])
        row = next(r for r in report["late"]["rows"] if r["name"] == late)
        self.assertEqual((row["days"], row["people"]), (30, DEV[1]))

        subject, message = work_report.compose(report)
        self.assertIn("3.5 h logged", subject)
        self.assertIn(f"/helpdesk/my-work?task={late}", message)
        # a subject is text, never markup
        self.assertIn("Old servers &amp;", message)
        self.assertNotIn("<b>disks</b>", message)
        self.assertNotIn("/app/", message)

    def test_only_a_week_or_month_has_the_ai_reading(self):
        done = self.task("Print format", DEV)
        frappe.db.set_value(
            "Task", done, {"status": "Completed", "completed_on": now_datetime()}
        )
        self.assertIsNone(self.report()["analysis"])
        self.analysis.assert_not_called()
        week = self.report("week", add_days(nowdate(), -6), nowdate())
        self.assertIn("A good week.", work_report.compose(week)[1])
        self.analysis.return_value = {"status": "unavailable", "reason": "x"}
        week = self.report("week", add_days(nowdate(), -6), nowdate())
        self.assertNotIn("In short", work_report.compose(week)[1])

    def test_it_goes_by_email_to_the_listed_people_only(self):
        frappe.db.set_value(
            "Notification Settings", OWNER[0], "enable_email_notifications", 0
        )
        with patch("frappe.sendmail") as mail:
            work_report.send("today", nowdate(), nowdate())
            self.assertEqual(
                [c.kwargs["recipients"] for c in mail.call_args_list], [OWNER[0]]
            )
            mail.reset_mock()
            set_work_settings(work_report_recipients=[])
            work_report.send("today", nowdate(), nowdate())
            mail.assert_not_called()

    def test_which_report_goes_on_which_day(self):
        def sent(day, job):
            with self.freeze_time(f"{day} 08:45:00"), patch.object(
                work_report, "send"
            ) as send:
                job()
            return [tuple(map(str, c.args)) for c in send.call_args_list]

        monday = [("week", "2026-12-28", "2027-01-03")]
        self.assertEqual(sent("2027-01-04", work_report.send_closed), monday)
        self.assertEqual(sent("2027-01-05", work_report.send_closed), [])
        # a Monday that is also the 1st sends both
        self.assertEqual(
            sent("2027-02-01", work_report.send_closed),
            [
                ("week", "2027-01-25", "2027-01-31"),
                ("month", "2027-01-01", "2027-01-31"),
            ],
        )
        with patch.object(
            work_report, "working_day_checker", return_value=lambda day: False
        ):
            self.assertEqual(sent("2027-01-03", work_report.send_daily), [])
        with patch.object(
            work_report, "working_day_checker", return_value=lambda day: True
        ):
            self.assertEqual(
                sent("2027-01-05", work_report.send_daily),
                [("today", "2027-01-05", "2027-01-05")],
            )

    def test_the_period_before(self):
        days = lambda *a: tuple(map(str, work_report._previous(*a)))  # noqa: E731
        self.assertEqual(
            days("month", getdate("2027-03-01"), getdate("2027-03-31")),
            ("2027-02-01", "2027-02-28"),
        )
        with patch.object(
            work_report,
            "working_day_checker",
            return_value=lambda day: getdate(day).weekday() < 5,
        ):
            monday = getdate("2027-01-04")
            self.assertEqual(
                days("today", monday, monday), ("2027-01-01", "2027-01-01")
            )
