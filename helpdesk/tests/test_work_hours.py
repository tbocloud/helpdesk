from datetime import datetime, time, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, now_datetime

from helpdesk.patches.v16_0_2 import clip_unlogged_time_sessions
from helpdesk.tasky import api as tasky
from helpdesk.tasky.time_sessions import (
    oldest_hand_entry_day,
    pause_timer,
    record_session,
    stop_timers_outside_work_hours,
)
from helpdesk.team_dashboard import logged_hours
from helpdesk.test_utils import (
    freeze_work_day,
    get_task_sessions,
    get_task_timesheets,
    hold_commits,
    make_assignment,
    make_project,
    make_task,
    make_tasky_user,
    make_time_session,
    make_timesheet,
    run_as_user,
    set_work_settings,
    start_task_timer,
)
from helpdesk.work_hours import (
    clip_to_windows,
    in_work_window,
    lunch_break,
    max_hours,
    work_windows,
)

DEV = ("dev.hours@work-hours.example", "Anil Joseph")


def at(day, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(getdate(day), time(hour, minute))


class WorkHoursCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.today_at_11 = freeze_work_day(self, 11)
        self.today = getdate()
        self.yesterday = add_days(self.today, -1)
        # no lunch break, the default; hours typed in for the day before only, so an
        # "older day" in these tests is any day before that (TestHandEntryWindow: more)
        set_work_settings(
            lunch_start=None, lunch_end=None, max_hours_per_day=8, hand_entry_days=1
        )
        make_tasky_user(*DEV)
        self.project = make_project(
            "Work Hours - Website", members=[(DEV[0], "Developer")]
        ).name
        self.task = self.new_task("Build the pricing page")

    def new_task(self, subject: str) -> str:
        task = make_task(self.project, subject).name
        make_assignment("Task", task, DEV[0])
        frappe.db.set_value(
            "Task",
            task,
            "creation",
            add_days(now_datetime(), -5),
            update_modified=False,
        )
        return task

    def as_dev(self, fn):
        return run_as_user(DEV[0], fn)

    def complete(self, task=None, **kwargs):
        params = {"task": task or self.task, "notes": "Done"}
        params.update(kwargs)
        return self.as_dev(lambda: tasky.complete_task(**params))


class TestWorkWindows(WorkHoursCase):
    def test_a_normal_day_is_ten_to_six_and_holds_eight_hours(self):
        windows = work_windows(self.today)
        self.assertEqual(
            (windows[0][0], windows[-1][1]), (at(self.today, 10), at(self.today, 18))
        )
        self.assertEqual(max_hours(self.today), 8)

    def test_a_lunch_break_splits_the_day_and_takes_an_hour_off_the_cap(self):
        set_work_settings(lunch_start="13:00:00", lunch_end="14:00:00")
        self.assertEqual(
            work_windows(self.today),
            [
                (at(self.today, 10), at(self.today, 13)),
                (at(self.today, 14), at(self.today, 18)),
            ],
        )
        self.assertEqual(max_hours(self.today), 7)
        self.assertFalse(in_work_window(at(self.today, 13, 30)))

    def test_lunch_is_optional(self):
        self.assertIsNone(lunch_break())

    def test_the_daily_maximum_setting_lowers_the_cap(self):
        set_work_settings(max_hours_per_day=6)
        self.assertEqual(max_hours(self.today), 6)

    def test_a_holiday_holds_no_hours(self):
        with patch(
            "helpdesk.work_calendar.holidays_of_year",
            return_value={self.today: "Holiday"},
        ):
            self.assertEqual(work_windows(self.today), [])
            self.assertEqual(max_hours(self.today), 0)
            self.assertEqual(
                clip_to_windows(at(self.today, 10), at(self.today, 12)), []
            )


class TestDayProgress(WorkHoursCase):
    """My board's progress bar (tasky.api.get_my_day): 10 to 6 with lunch 1 to 2, 7 hours."""

    def setUp(self):
        super().setUp()
        # Team capacity's 6 hours a day play no part in the bar
        set_work_settings(
            lunch_start="13:00:00", lunch_end="14:00:00", dev_hours_per_day=6
        )

    def my_day_at(self, hour: int, minute: int = 0) -> dict:
        with self.freeze_time(at(self.today, hour, minute)):
            return self.as_dev(tasky.get_my_day)

    def test_logged_hours_and_timers_are_told_apart(self):
        self.as_dev(
            lambda: make_timesheet(self.project, 2, at(self.today, 10), self.task)
        )
        self.as_dev(
            lambda: make_timesheet(self.project, 3, at(self.yesterday, 10), self.task)
        )
        make_time_session(self.task, DEV[0], at(self.today, 12), at(self.today, 12, 30))
        frappe.db.set_value(
            "Task",
            self.task,
            {
                "custom_timer_start": at(self.today, 14),
                "custom_timer_user": DEV[0],
            },
        )

        day = self.my_day_at(14, 45)

        self.assertEqual(
            (day["target"], day["logged"], day["on_timers"]),
            (7, 2, 1.25),
        )
        self.assertFalse(day["ended"])

    def test_someone_elses_timer_does_not_count(self):
        frappe.db.set_value(
            "Task",
            self.task,
            {
                "custom_timer_start": at(self.today, 10),
                "custom_timer_user": "Administrator",
            },
        )
        self.assertEqual(self.my_day_at(12)["on_timers"], 0)

    def test_the_day_waits_during_lunch(self):
        day = self.my_day_at(13, 20)
        # 3 of the day's 7 work hours are gone
        self.assertEqual(day["pace"], 3)
        self.assertEqual(day["break_until"], str(at(self.today, 14)))
        self.assertIsNone(self.my_day_at(14)["break_until"])

    def test_before_and_after_the_work_day(self):
        self.assertEqual(self.my_day_at(9)["pace"], 0)
        evening = self.my_day_at(19)
        self.assertTrue(evening["ended"])
        self.assertEqual(evening["pace"], 7)

    def test_hours_past_the_target_are_kept(self):
        self.as_dev(
            lambda: make_timesheet(self.project, 8, at(self.today, 10), self.task)
        )
        day = self.my_day_at(18)
        self.assertEqual((day["target"], day["logged"]), (7, 8))

    def test_a_short_saturday_expects_its_own_hours(self):
        with patch(
            "helpdesk.work_hours.day_hours", return_value=(time(10), time(17, 30))
        ):
            day = self.my_day_at(11)
        self.assertEqual(day["target"], 6.5)
        self.assertEqual(day["ends_at"], str(at(self.today, 17, 30)))

    def test_without_a_lunch_break_the_whole_day_is_expected(self):
        set_work_settings(lunch_start=None, lunch_end=None)
        self.assertEqual(self.my_day_at(11)["target"], 8)

    def test_a_day_off_says_why(self):
        with patch(
            "helpdesk.work_calendar.holidays_of_year",
            return_value={self.today: "Onam"},
        ):
            self.assertEqual(self.my_day_at(11), {"working": False, "day_off": "Onam"})


class TestClipping(WorkHoursCase):
    def test_a_timer_left_on_overnight_keeps_only_work_time(self):
        kept = record_session(
            self.task, at(self.yesterday, 16), at(self.today, 10, 30), DEV[0]
        )

        self.assertEqual(kept, 2.5)
        self.assertEqual(
            [(r.started_at, r.ended_at) for r in get_task_sessions(self.task)],
            [
                (at(self.yesterday, 16), at(self.yesterday, 18)),
                (at(self.today, 10), at(self.today, 10, 30)),
            ],
        )

    def test_time_before_the_day_starts_is_dropped(self):
        record_session(self.task, at(self.today, 0), at(self.today, 10, 12), DEV[0])
        self.assertEqual([r.hours for r in get_task_sessions(self.task)], [0.2])

    def test_time_at_lunch_is_dropped(self):
        set_work_settings(lunch_start="13:00:00", lunch_end="14:00:00")

        kept = record_session(
            self.task, at(self.yesterday, 12), at(self.yesterday, 15), DEV[0]
        )

        self.assertEqual(kept, 2)
        self.assertEqual([r.hours for r in get_task_sessions(self.task)], [1.0, 1.0])

    def test_nothing_is_kept_on_a_day_off(self):
        with patch(
            "helpdesk.work_calendar.holidays_of_year",
            return_value={self.yesterday: "Holiday"},
        ):
            kept = record_session(
                self.task, at(self.yesterday, 10), at(self.yesterday, 17), DEV[0]
            )
        self.assertEqual(kept, 0)
        self.assertEqual(get_task_sessions(self.task), [])

    def test_a_day_never_holds_more_than_the_cap(self):
        make_time_session(
            self.task, DEV[0], at(self.yesterday, 10), at(self.yesterday, 16)
        )

        kept = record_session(
            self.task, at(self.yesterday, 16), at(self.yesterday, 18), DEV[0]
        )

        self.assertEqual(kept, 2)
        other = self.new_task("Second task")
        # 8 hours already: a second stretch the same day is not kept
        self.assertEqual(
            record_session(
                other, at(self.yesterday, 10), at(self.yesterday, 12), DEV[0]
            ),
            0,
        )


class TestAutoStop(WorkHoursCase):
    def start(self, task, hours_ago):
        start_task_timer(task, hours_ago=hours_ago)
        frappe.db.set_value("Task", task, "custom_timer_user", DEV[0])

    def test_nothing_stops_while_a_window_is_open(self):
        self.start(self.task, 1)
        self.assertEqual(stop_timers_outside_work_hours(), [])
        self.assertTrue(frappe.db.get_value("Task", self.task, "custom_timer_start"))

    def test_the_timer_stops_when_the_day_ends_and_the_person_is_told(self):
        self.start(self.task, 1)
        with self.freeze_time(at(self.today, 18, 4)), patch(
            "helpdesk.work_reminders.notify_users"
        ) as notify:
            # started at 17:04 by the 18:04 clock: the stretch ended at 18:00
            frappe.db.set_value(
                "Task", self.task, "custom_timer_start", at(self.today, 15)
            )
            paused = stop_timers_outside_work_hours()

        self.assertEqual(paused, [self.task])
        task = frappe.db.get_value(
            "Task",
            self.task,
            ["status", "custom_timer_start", "custom_timer_elapsed"],
            as_dict=True,
        )
        # the task stays in progress with its time banked: 15:00 to 18:00
        self.assertEqual(task.status, "Working")
        self.assertIsNone(task.custom_timer_start)
        self.assertEqual(task.custom_timer_elapsed, 3)
        [row] = get_task_sessions(self.task)
        self.assertEqual(row.ended_at, at(self.today, 18))
        users, _doctype, name, subject = notify.call_args.args[:4]
        self.assertEqual((users, name), ([DEV[0]], self.task))
        self.assertIn("stopped at 6:00 pm", subject)

    def test_a_missed_close_still_stops_the_timer_at_that_days_end(self):
        # left on yesterday at 15:00 and the job didn't run at 18:00: by today's 11:00 it
        # is stopped at yesterday's close, and today's hours aren't counted as worked
        self.start(self.task, 1)
        frappe.db.set_value(
            "Task", self.task, "custom_timer_start", at(self.yesterday, 15)
        )
        with patch("helpdesk.work_reminders.notify_users") as notify:
            self.assertEqual(stop_timers_outside_work_hours(), [self.task])

        [row] = get_task_sessions(self.task)
        self.assertEqual(row.ended_at, at(self.yesterday, 18))
        self.assertEqual(
            frappe.db.get_value("Task", self.task, "custom_timer_elapsed"), 3
        )
        self.assertIn("stopped at 6:00 pm", notify.call_args.args[3])

    def test_the_timer_stops_at_lunch_when_a_lunch_break_is_set(self):
        set_work_settings(lunch_start="13:00:00", lunch_end="14:00:00")
        self.start(self.task, 1)
        with self.freeze_time(at(self.today, 13, 5)), patch(
            "helpdesk.work_reminders.notify_users"
        ):
            frappe.db.set_value(
                "Task", self.task, "custom_timer_start", at(self.today, 12)
            )
            self.assertEqual(stop_timers_outside_work_hours(), [self.task])
        self.assertEqual(get_task_sessions(self.task)[0].hours, 1.0)


class TestTimersPerPerson(WorkHoursCase):
    def test_starting_a_second_timer_keeps_the_first_running(self):
        second = self.new_task("Write the pricing copy")
        self.as_dev(lambda: tasky.move_task(self.task, "Working"))
        frappe.db.set_value("Task", self.task, "custom_timer_start", at(self.today, 10))
        self.as_dev(lambda: tasky.move_task(second, "Working"))

        self.assertEqual(
            frappe.db.get_value("Task", self.task, "custom_timer_start"),
            at(self.today, 10),
        )
        self.assertTrue(frappe.db.get_value("Task", second, "custom_timer_start"))
        self.assertEqual(get_task_sessions(self.task), [])

        # pausing one leaves the other running
        self.as_dev(lambda: tasky.stop_timer(second))
        self.assertTrue(frappe.db.get_value("Task", self.task, "custom_timer_start"))
        self.as_dev(lambda: tasky.start_timer(second))
        self.assertTrue(frappe.db.get_value("Task", second, "custom_timer_start"))
        self.assertTrue(frappe.db.get_value("Task", self.task, "custom_timer_start"))

    def test_starting_outside_work_hours_is_refused(self):
        self.as_dev(lambda: tasky.move_task(self.task, "Working"))
        pause_timer(self.task)
        with self.freeze_time(at(self.today, 19)):
            with self.assertRaises(frappe.ValidationError):
                self.as_dev(lambda: tasky.start_timer(self.task))
        self.assertIsNone(frappe.db.get_value("Task", self.task, "custom_timer_start"))

    def test_moving_to_in_progress_outside_work_hours_leaves_the_timer_paused(self):
        with self.freeze_time(at(self.today, 19)):
            self.as_dev(lambda: tasky.move_task(self.task, "Working"))
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Working")
        self.assertIsNone(frappe.db.get_value("Task", self.task, "custom_timer_start"))


class TestDailyCap(WorkHoursCase):
    def test_hours_by_hand_cannot_pass_what_the_day_has_left(self):
        cap = max_hours(self.today)
        with self.assertRaises(frappe.ValidationError):
            self.complete(days=[{"date": str(self.today), "hours": cap + 0.5}])
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Open")

        self.complete(days=[{"date": str(self.today), "hours": cap - 2}])
        other = self.new_task("Second task")
        with self.assertRaises(frappe.ValidationError):
            self.complete(other, days=[{"date": str(self.today), "hours": 2.5}])
        self.complete(other, days=[{"date": str(self.today), "hours": 2}])

        sheets = [
            frappe.get_doc("Timesheet", n)
            for n in get_task_timesheets(self.task) + get_task_timesheets(other)
        ]
        self.assertEqual(sum(ts.total_hours for ts in sheets), cap)

    def test_a_task_is_completed_without_hours_once_the_day_is_full(self):
        full = self.new_task("Filled the day")
        self.complete(
            full, days=[{"date": str(self.today), "hours": max_hours(self.today)}]
        )
        offered = self.as_dev(lambda: tasky.get_completion_days(self.task))
        self.assertTrue(offered["nothing_left"])

        result = self.complete(without_hours=True, notes="Went live <b>late</b>")

        self.assertEqual(result["status"], "Completed")
        self.assertEqual((result["hours_logged"], result["timesheet"]), (0, None))
        self.assertEqual(get_task_timesheets(self.task), [])
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {
                    "reference_doctype": "Task",
                    "reference_name": self.task,
                    "content": ("like", "%as the day was full: Went live%"),
                },
            )
        )

    def test_hours_are_still_asked_for_while_the_day_has_room(self):
        offered = self.as_dev(lambda: tasky.get_completion_days(self.task))
        self.assertFalse(offered["nothing_left"])
        with self.assertRaisesRegex(frappe.ValidationError, "Enter the hours"):
            self.complete(without_hours=True)

    def test_a_timer_day_with_room_is_logged_even_when_today_is_full(self):
        before = self.yesterday
        while not max_hours(before):
            before = add_days(before, -1)
        make_time_session(self.task, DEV[0], at(before, 10), at(before, 12))
        self.complete(
            self.new_task("Filled the day"),
            days=[{"date": str(self.today), "hours": max_hours(self.today)}],
        )
        with self.assertRaisesRegex(frappe.ValidationError, "Enter the hours"):
            self.complete(without_hours=True)
        result = self.complete(days=[{"date": str(before), "hours": 2}])
        self.assertEqual(result["hours_logged"], 2)

    def test_the_dialog_says_how_much_is_left(self):
        make_time_session(
            self.new_task("Other"), DEV[0], at(self.today, 10), at(self.today, 13)
        )

        left = self.as_dev(lambda: tasky.get_completion_days(self.task))["left"]

        self.assertEqual(left[str(self.today)], max_hours(self.today) - 3)
        self.assertIn(str(self.yesterday), left)

    def test_hours_by_hand_are_for_today_or_yesterday_only(self):
        old = self.today
        while not max_hours(old) or old > add_days(self.today, -2):
            old = add_days(old, -1)

        with self.assertRaises(frappe.ValidationError):
            self.complete(days=[{"date": str(old), "hours": 2}])
        self.complete(days=[{"date": str(self.yesterday), "hours": 2}])

    def test_what_the_timer_recorded_on_an_older_day_can_be_logged(self):
        old = add_days(self.today, -2)
        while not max_hours(old):
            old = add_days(old, -1)
        make_time_session(self.task, DEV[0], at(old, 10), at(old, 14))

        result = self.complete(days=[{"date": str(old), "hours": 4}])

        self.assertEqual(result["hours_logged"], 4)

    def test_the_timer_hours_as_the_dialog_rounds_them_can_be_logged(self):
        # 7.13 h recorded; the dialog offers it to the nearest quarter, 7.25
        old = add_days(self.today, -2)
        while not max_hours(old):
            old = add_days(old, -1)
        make_time_session(self.task, DEV[0], at(old, 10), at(old, 17), hours=7.13)

        result = self.complete(days=[{"date": str(old), "hours": 7.25}])

        self.assertEqual(result["hours_logged"], 7.25)

    def test_hours_above_the_timer_rounded_allowance_are_refused(self):
        old = add_days(self.today, -2)
        while not max_hours(old):
            old = add_days(old, -1)
        make_time_session(self.task, DEV[0], at(old, 10), at(old, 17), hours=7.13)

        # the message says what the timer recorded that day, so the limit is clear
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "timer recorded 7.13 h on it, so you can log at most 7.25 h",
        ):
            self.complete(days=[{"date": str(old), "hours": 7.75}])

    def test_a_timer_still_running_since_an_older_day_counts_for_that_day(self):
        old = add_days(self.today, -2)
        while not max_hours(old):
            old = add_days(old, -1)
        frappe.db.set_value(
            "Task",
            self.task,
            {"custom_timer_start": at(old, 10), "custom_timer_user": DEV[0]},
        )

        result = self.complete(days=[{"date": str(old), "hours": 2}])

        self.assertEqual(result["hours_logged"], 2)

    def test_after_a_day_without_hours_the_one_before_takes_hours_by_hand(self):
        # yesterday held no work hours (a Saturday the SLA lists no hours for, on a Monday):
        # the day with hours before it is "yesterday" for hours typed in
        day_off = self.yesterday
        before = add_days(day_off, -1)
        while not max_hours(before):
            before = add_days(before, -1)
        with patch(
            "helpdesk.tasky.time_sessions.max_hours",
            side_effect=lambda d: 0 if getdate(d) == day_off else max_hours(d),
        ):
            days = self.as_dev(lambda: tasky.get_completion_days(self.task))
            result = self.complete(days=[{"date": str(before), "hours": 2}])

        self.assertEqual(days["yesterday"], str(before))
        self.assertEqual(result["hours_logged"], 2)

    def test_the_oldest_hand_entry_day_is_found_past_a_break_longer_than_a_year(self):
        far = add_days(self.today, -400)
        with patch(
            "helpdesk.tasky.time_sessions.max_hours",
            side_effect=lambda d: 8 if getdate(d) <= far else 0,
        ):
            self.assertEqual(oldest_hand_entry_day(self.today, add_days(far, -5)), far)
            # nothing to find after the task was created: only today takes hours
            self.assertEqual(
                oldest_hand_entry_day(self.today, add_days(far, 1)), getdate(self.today)
            )

    def test_a_system_manager_can_back_date_with_a_reason(self):
        old = add_days(self.today, -2)
        while not max_hours(old):
            old = add_days(old, -1)
        frappe.set_user("Administrator")

        with self.assertRaises(frappe.ValidationError):
            tasky.complete_task(
                task=self.task, notes="Done", days=[{"date": str(old), "hours": 2}]
            )
        result = tasky.complete_task(
            task=self.task,
            notes="Done",
            days=[{"date": str(old), "hours": 2}],
            backdate_reason="Forgot to start the timer",
        )
        self.assertEqual(result["hours_logged"], 2)


class TestHandEntryWindow(WorkHoursCase):
    """Hours can be typed in for the last `hand_entry_days` working days (7 by default)."""

    def working_days_back(self, count):
        """The `count`th working day before today, as the window counts them."""
        day, found = self.today, 0
        while found < count:
            day = add_days(day, -1)
            if max_hours(day):
                found += 1
        return day

    def old_task(self):
        task = self.new_task("Year-end closing")
        frappe.db.set_value(
            "Task",
            task,
            "creation",
            add_days(now_datetime(), -40),
            update_modified=False,
        )
        return task

    def test_by_default_the_last_seven_working_days_take_hours_by_hand(self):
        set_work_settings(hand_entry_days=0)  # unset: the default, 7
        task = self.old_task()
        seventh = self.working_days_back(7)

        days = self.as_dev(lambda: tasky.get_completion_days(task))
        result = self.complete(task, days=[{"date": str(seventh), "hours": 2}])

        self.assertEqual(days["oldest"], str(seventh))
        self.assertIn(str(seventh), days["left"])
        self.assertEqual(result["hours_logged"], 2)

    def test_a_day_before_the_window_is_refused_without_a_timer(self):
        set_work_settings(hand_entry_days=3)
        task = self.old_task()
        third, fourth = self.working_days_back(3), self.working_days_back(4)

        self.complete(task, days=[{"date": str(third), "hours": 1}])
        other = self.old_task()
        with self.assertRaisesRegex(frappe.ValidationError, "recorded nothing on it"):
            self.complete(other, days=[{"date": str(fourth), "hours": 1}])

    def test_the_window_is_at_most_sixty_working_days(self):
        with self.assertRaises(frappe.ValidationError):
            set_work_settings(hand_entry_days=61)


class TestManualLog(WorkHoursCase):
    """The Timesheets page's Log time dialog (create_timesheet)."""

    def log(self, **kwargs):
        params = {"title": "Weekly meeting", "project": self.project, "hours": 2}
        params.update(kwargs)
        return self.as_dev(lambda: tasky.create_timesheet(**params))

    def log_start(self, name):
        return frappe.db.get_value("Timesheet Detail", {"parent": name}, "from_time")

    def test_hours_go_on_the_day_they_were_worked(self):
        sheet = self.log(date=str(self.yesterday))
        self.assertEqual(getdate(self.log_start(sheet["name"])), self.yesterday)

    def test_without_a_date_it_is_today_and_ends_now(self):
        start = self.log_start(self.log()["name"])
        # the frozen clock keeps ticking
        self.assertAlmostEqual(start, at(self.today, 9), delta=timedelta(minutes=1))

    def test_a_day_takes_no_more_than_its_hours_across_timesheets(self):
        self.log(hours=6)
        with self.assertRaisesRegex(frappe.ValidationError, "at most 2 h more"):
            self.log(hours=2.5)
        self.log(hours=2)

        days = self.as_dev(tasky.get_manual_log_days)
        self.assertEqual(days["left"][str(self.today)], 0)
        self.assertEqual(days["left"][str(self.yesterday)], 8)

    def test_refuses_days_that_cannot_hold_hours(self):
        for day in (add_days(self.today, 1), add_days(self.today, -30), "not a date"):
            with self.subTest(day=day), self.assertRaises(frappe.ValidationError):
                self.log(date=str(day))
        with patch("helpdesk.tasky.time_sessions.day_limit", return_value=0):
            with self.assertRaisesRegex(frappe.ValidationError, "not a working day"):
                self.log()

    def test_refuses_a_day_before_the_task_was_created(self):
        frappe.db.set_value(
            "Task", self.task, "creation", now_datetime(), update_modified=False
        )
        with self.assertRaisesRegex(frappe.ValidationError, "before this task"):
            self.log(task=self.task, date=str(self.yesterday))

    def test_refuses_no_hours(self):
        for hours in (0, -1, "", "nan"):
            with self.subTest(hours=hours), self.assertRaises(frappe.ValidationError):
                self.log(hours=hours)


class TestReports(WorkHoursCase):
    def test_a_day_in_the_scoreboard_never_counts_more_than_the_work_day(self):
        # two logs of 12 h and 8 h on one day: 20 hours can't have been worked
        make_timesheet(self.project, 12, at(self.yesterday, 10))
        make_timesheet(self.project, 8, at(self.yesterday, 10, 30))

        [row] = [
            r
            for r in logged_hours(self.yesterday, self.yesterday)
            if r["project"] == self.project
        ]

        self.assertAlmostEqual(row["hours"], max_hours(self.yesterday), places=2)

    def test_a_task_completed_today_does_not_dump_its_history_on_today(self):
        record_session(
            self.task, at(self.yesterday, 10), at(self.yesterday, 18), DEV[0]
        )
        frappe.db.set_value("Task", self.task, "custom_actual_hours", 8)
        self.complete(
            days=[
                {"date": str(self.yesterday), "hours": 8},
                {"date": str(self.today), "hours": 0.5},
            ]
        )

        today = [
            r
            for r in logged_hours(self.today, self.today)
            if r["project"] == self.project
        ]

        self.assertEqual(sum(r["hours"] for r in today), 0.5)


class TestClipPatch(WorkHoursCase):
    def test_saved_sessions_are_clipped_and_duplicates_removed_once(self):
        other = self.new_task("Second task")
        # the overnight timer, split at midnight the way it was saved, and a twin
        make_time_session(self.task, DEV[0], at(self.yesterday, 16), at(self.today, 0))
        make_time_session(self.task, DEV[0], at(self.today, 0), at(self.today, 10, 12))
        make_time_session(other, DEV[0], at(self.today, 9), at(self.today, 11))
        make_time_session(other, DEV[0], at(self.today, 9), at(self.today, 11))
        logged = make_time_session(
            self.task, DEV[0], at(self.yesterday, 1), at(self.yesterday, 9), logged=1
        )

        clip_unlogged_time_sessions.execute()
        first = {
            t: [(r.started_at, r.ended_at, r.hours) for r in get_task_sessions(t)]
            for t in (self.task, other)
        }
        clip_unlogged_time_sessions.execute()
        second = {
            t: [(r.started_at, r.ended_at, r.hours) for r in get_task_sessions(t)]
            for t in (self.task, other)
        }

        self.assertEqual(first, second)
        # yesterday 16:00 to 18:00 stays; the midnight to 10:12 piece keeps 12 minutes;
        # the logged session is left alone
        self.assertEqual(
            first[self.task],
            [
                (at(self.yesterday, 1), at(self.yesterday, 9), 8.0),
                (at(self.yesterday, 16), at(self.yesterday, 18), 2.0),
                (at(self.today, 10), at(self.today, 10, 12), 0.2),
            ],
        )
        self.assertEqual(first[other], [(at(self.today, 10), at(self.today, 11), 1.0)])
        self.assertEqual(
            frappe.db.get_value("HD Task Time Session", logged.name, "logged"), 1
        )
