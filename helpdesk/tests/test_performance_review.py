# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# See license.txt

import json
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from helpdesk import performance_review as review
from helpdesk.api import performance_review as api
from helpdesk.test_utils import (
    hold_commits,
    make_assignment,
    make_held_task,
    make_project,
    make_task,
    make_tasky_user,
    set_work_settings,
)

BOSS = ("boss@perf-review.example", "Anita Joseph")
LEAD = ("lead@perf-review.example", "Rahul Nair")
DEV = ("dev@perf-review.example", "Vinod Kumar")
MATE = ("mate@perf-review.example", "Meera Pillai")
READY = {"summary": "You finished one task.", "cause": "", "do": ["Ask for help."]}


def figures(**values) -> dict:
    """A person's figures in a full week with nothing wrong, changed by `values`."""
    return {
        "done": 5,
        "late": 0,
        "dated": 5,
        "on_time": 5,
        "pace": 1.0,
        "team_pace": None,
        "needs_hours": True,
        "hours_available": 40,
        "hours_recorded": 36,
        "quality": None,
        "open": 2,
        **values,
    }


class TestPerformanceReview(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_tasky_user(*BOSS, roles=("Agent Manager",))
        make_tasky_user(*LEAD, roles=("Project Manager",))
        make_tasky_user(*DEV)
        make_tasky_user(*MATE)
        self.project = make_project(
            "Performance review",
            members=[
                (LEAD[0], "Project Manager"),
                (DEV[0], "Developer"),
                (MATE[0], "Developer"),
            ],
        ).name
        set_work_settings(performance_reviews=1)
        # the AI is never called from a test
        patcher = patch(
            "helpdesk.performance_review.call_haiku", return_value={"response": READY}
        )
        self.ai = patcher.start()
        self.addCleanup(patcher.stop)
        on = patch("helpdesk.ai_suggestion.is_ai_configured", return_value=True)
        on.start()
        self.addCleanup(on.stop)
        frappe.cache.delete_keys("team_dashboard")
        self.start, self.end = review.last_week()

    def task(self, subject, user=DEV, **values):
        task = make_task(self.project, subject)
        make_assignment("Task", task.name, user[0])
        if values:
            frappe.db.set_value("Task", task.name, values)
        return task.name

    def finished(self, subject, expected, taken, user=DEV):
        return self.task(
            subject,
            user,
            status="Completed",
            completed_on=self.start,
            exp_end_date=self.end,
            expected_hours=expected,
            custom_actual_hours=taken,
        )

    def mine(self, user=DEV):
        frappe.cache.delete_keys("team_dashboard")
        return review.measure(self.start, self.end, [user[0]])[user[0]]

    def stored(self, state=review.BEHIND, weeks_ago=0, user=DEV, **values):
        start = add_days(self.start, -7 * weeks_ago)
        empty = {"state": state, "score": 40} | {
            k: []
            for k in (
                "late_tasks",
                "still_tasks",
                "held_tasks",
                "slow_tasks",
                "empty_days",
            )
        }
        return frappe.get_doc(
            {
                "doctype": review.REVIEW,
                "user": user[0],
                "week_start": start,
                "week_end": add_days(start, 6),
                "state": state,
                "score": 40,
                "weak_weeks": 1,
                "figures": json.dumps(empty),
                "reading": "{}",
                **values,
            }
        ).insert(ignore_permissions=True)

    def notices(self, user):
        return frappe.get_all(
            "HD Notification",
            {"user_to": user[0], "reference_doctype": review.REVIEW},
            pluck="message",
        )

    # --- the figures ---

    def test_taken_time_is_set_against_the_expected_time(self):
        self.finished("Stock report", 4, 9)
        self.finished("Print format", 2, 2)
        f = self.mine()
        self.assertEqual((f["tasks"], f["on_time"], f["dated"]), (2, 2, 2))
        self.assertEqual((f["expected"], f["taken"], f["pace"]), (6, 11, 1.83))
        self.assertEqual([t["subject"] for t in f["slow_tasks"]], ["Stock report"])
        self.assertEqual((f["over"], f["timed"]), (1, 2))

    def test_what_lies_outside_the_person_is_left_out_of_the_pace(self):
        changed = self.finished("Invoice layout", 2, 10)
        short = self.finished("Import of items", 1, 5)
        self.finished("Small fix", 1, 1)
        for task, reason, agreed in (
            (changed, "The client changed what they want", None),
            (short, "The expected time is too short", LEAD[0]),
        ):
            warning = frappe.get_doc(
                {
                    "doctype": "HD Task Time Warning",
                    "task": task,
                    "user": DEV[0],
                    "step": 200,
                    "expected_hours": 1,
                    "proposed_hours": 5,
                    "reason": reason,
                    "answered_on": f"{self.start} 12:00:00",
                }
            ).insert(ignore_permissions=True)
            warning.db_set("agreed_by", agreed)
        f = self.mine()
        self.assertEqual(f["pace"], 1)
        self.assertEqual(
            [(t["subject"], t["outside"]) for t in f["slow_tasks"]],
            [("Invoice layout", True)],
        )

    def test_late_standing_and_held_tasks(self):
        old = add_days(nowdate(), -40)
        late = self.task("Old servers", exp_end_date=old, creation=old)
        working = self.task("Half done", status="Working", creation=old)
        self.task("Not started", creation=old)
        held = make_held_task(
            self.project, "Waits for client", "Waiting on customer", 9
        )
        make_assignment("Task", held, DEV[0])
        f = self.mine()
        self.assertEqual([t["task"] for t in f["late_tasks"]], [late])
        self.assertEqual({t["task"] for t in f["still_tasks"]}, {late, working})
        self.assertEqual([(t["task"], t["days"]) for t in f["held_tasks"]], [(held, 9)])
        self.assertEqual((f["open"], f["late"]), (4, 1))

    def test_hours_are_the_working_days_less_leave(self):
        day = self.start
        while not review.day_limit(day):
            day = add_days(day, 1)
        limits = sum(review.day_limit(add_days(self.start, i)) for i in range(7))
        logged = {(DEV[0], getdate(day)): 20.0}
        with patch("helpdesk.performance_review._logged_by_day", return_value=logged):
            f = self.mine()
            self.assertEqual(f["hours_available"], round(limits, 1))
            # one long day never makes up for an empty one
            self.assertEqual(f["hours_recorded"], round(review.day_limit(day), 1))
            self.assertNotIn(str(day), f["empty_days"])
            away = {DEV[0]: {getdate(day): 1}}
            with patch(
                "helpdesk.performance_review.leave_fractions", return_value=away
            ):
                less = self.mine()
        self.assertEqual(
            less["hours_available"], round(limits - review.day_limit(day), 1)
        )

    # --- the score ---

    def test_a_good_week_and_a_weak_one(self):
        self.assertEqual(review.score(figures())["state"], review.STEADY)
        weak = review.score(
            figures(done=2, late=4, dated=4, on_time=1, pace=2.5, hours_recorded=16)
        )
        self.assertEqual(weak["state"], review.BEHIND)
        self.assertEqual(weak["parts"]["finished"], 33)
        self.assertIsNone(weak["parts"]["quality"])

    def test_a_plan_too_tight_for_everybody_costs_less(self):
        alone = review.score(figures(pace=2.0))["parts"]["pace"]
        like_the_team = review.score(figures(pace=2.0, team_pace=2.0))["parts"]["pace"]
        self.assertEqual((alone, like_the_team), (50, 75))

    def test_empty_timesheets_are_no_way_out(self):
        r = review.score(figures(hours_recorded=4))
        self.assertEqual((r["state"], r["score"]), (review.RECORDS, None))
        self.assertIn(review.RECORDS, review.WEAK_STATES)
        # a week half unknown is never a good one
        half = review.score(figures(hours_recorded=19))
        self.assertEqual((half["state"], half["score"]), (review.WATCH, 69))
        self.assertEqual(
            review.score(figures(hours_recorded=20))["state"], review.STEADY
        )
        # a salesperson's visits are on no timesheet
        sales = review.score(figures(hours_recorded=0, needs_hours=False))
        self.assertEqual(sales["state"], review.STEADY)
        none = figures(done=0, dated=0, on_time=0, open=0, hours_recorded=0, pace=None)
        self.assertEqual(review.score(none)["state"], review.NO_WORK)
        self.assertEqual(
            review.score({**none, "hours_available": 0})["state"], review.AWAY
        )

    # --- each week ---

    def test_everyone_gets_one_review_and_management_none(self):
        self.finished("Stock report", 4, 9)
        review.make_reviews(self.start)
        self.assertEqual(len(self.notices(DEV)), 1)
        self.assertFalse(frappe.db.exists(review.REVIEW, {"user": BOSS[0]}))
        self.assertEqual(review.make_reviews(self.start), [])
        self.assertEqual(len(self.notices(DEV)), 1)

    def test_nothing_runs_while_it_is_off(self):
        set_work_settings(performance_reviews=0)
        with patch("frappe.enqueue") as queued:
            review.make_weekly()
        queued.assert_not_called()
        self.stored(weak_weeks=3)
        review.tell_leads()
        self.assertEqual(self.notices(BOSS), [])

    def test_weak_weeks_in_a_row(self):
        count = lambda: review.weak_weeks(
            DEV[0], self.start, review.BEHIND
        )  # noqa: E731
        self.assertEqual(count(), 1)
        weak = self.stored(weeks_ago=2, weak_weeks=1)
        self.stored(review.AWAY, weeks_ago=1, weak_weeks=0)
        self.assertEqual(count(), 2)
        self.assertEqual(review.weak_weeks(DEV[0], self.start, review.STEADY), 0)
        weak.db_set("decision", review.FAIR)
        self.assertEqual(count(), 1)

    def test_the_lead_hears_after_two_and_management_after_three(self):
        late = [{"project": self.project, "task": "x"}]
        shape = {
            "late_tasks": late,
            "still_tasks": [],
            "held_tasks": [],
            "slow_tasks": [],
        }
        doc = self.stored(weak_weeks=1, figures=json.dumps(shape))
        review.tell_leads()
        self.assertEqual(self.notices(LEAD), [])
        doc.db_set("weak_weeks", 2)
        review.tell_leads()
        self.assertEqual(len(self.notices(LEAD)), 1)
        self.assertEqual(self.notices(BOSS), [])
        doc.db_set({"weak_weeks": 3, "told_on": None})
        review.tell_leads()
        self.assertEqual(len(self.notices(BOSS)), 1)
        self.assertEqual(self.notices(DEV), [])

    def test_the_ai_gets_no_names_and_invents_no_numbers(self):
        self.finished("Stock report", 4, 9)
        f = self.mine()
        self.assertTrue(review.reading(f)["ai"])
        sent = self.ai.call_args.args[1]
        self.assertNotIn(DEV[0], sent)
        self.assertNotIn(DEV[1], sent)
        self.ai.return_value = {"response": {**READY, "summary": "You lost 77 hours."}}
        plain = review.reading(f)
        self.assertFalse(plain["ai"])
        self.assertNotIn("77", plain["summary"])
        self.ai.side_effect = Exception("down")
        self.assertFalse(review.reading(f)["ai"])

    # --- who sees, answers and decides ---

    def test_who_sees_whom(self):
        self.stored()
        for user, sees in ((BOSS, True), (LEAD, True), (DEV, True), (MATE, False)):
            frappe.set_user(user[0])
            listed = [p["user"] for p in api.get_reviews()["people"]] if sees else []
            if sees:
                self.assertIn(DEV[0], listed)
                self.assertEqual(api.get_person(DEV[0])["user"], DEV[0])
            else:
                self.assertRaises(frappe.PermissionError, api.get_person, DEV[0])
                people = [p["user"] for p in api.get_reviews()["people"]]
                self.assertNotIn(DEV[0], people)

    def test_the_person_answers_and_the_lead_decides(self):
        doc = self.stored()
        frappe.set_user(MATE[0])
        self.assertRaises(
            frappe.PermissionError, api.answer_review, doc.name, "Not mine"
        )
        frappe.set_user(DEV[0])
        self.assertRaises(frappe.ValidationError, api.answer_review, doc.name, " ")
        api.answer_review(doc.name, "Waited for access", review.HELP)
        self.assertEqual(api.get_person()["review"]["answer"], "Waited for access")
        # nobody decides on their own week
        self.assertRaises(
            frappe.PermissionError, api.decide_review, doc.name, review.FAIR
        )
        self.assertTrue(self.notices(BOSS))
        frappe.set_user(LEAD[0])
        api.decide_review(doc.name, "Talk planned", "Monday at ten")
        self.assertIn("Monday at ten", self.notices(DEV)[0])

    def test_projects_held_up(self):
        old = add_days(nowdate(), -40)
        self.task("Old servers", exp_end_date=old, creation=old)
        frappe.set_user(BOSS[0])
        row = next(
            p for p in api.get_reviews()["projects"] if p["project"] == self.project
        )
        self.assertEqual((row["late"], row["still"]), (1, 1))
        self.assertEqual(row["people"], [DEV[1]])
