from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, get_first_day, get_last_day, today

from helpdesk.api import hr_report
from helpdesk.integrations.crm.client import CRMError
from helpdesk.team_dashboard import clear_cache
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_done_task,
    make_hd_leave,
    make_hr_data,
    make_planned_task,
    make_project,
    make_timesheet,
    pages_of,
    render_deck,
    run_as_user,
)
from helpdesk.work_hours import max_hours

HR = "hr-report-hr@example.com"
WORKER = "hr-report-worker@example.com"
OUTSIDER = "hr-report-outsider@example.com"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)


class TestHrReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        clear_cache()
        self.addCleanup(clear_cache)
        create_agent(HR, "Hira", "HR")
        frappe.get_doc("User", HR).add_roles("Agent Manager")
        create_agent(WORKER, "Wafa", "Worker")
        create_agent(OUTSIDER, "Omar", "Outsider")
        enable_leads()
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        # last month: over, so every task in it is due
        self.first = get_first_day(add_months(today(), -1))
        self.month = self.first.strftime("%Y-%m")
        self.days = [
            add_days(self.first, i)
            for i in range((get_last_day(self.first) - self.first).days + 1)
            if max_hours(add_days(self.first, i))
        ]
        self.project = make_project("HR Report Project").name

    def work(self):
        """One task done on time, one done two days late and one still open past its
        due date, all Wafa's; 3 billable hours and 1 internal on her first working day,
        and a day of leave on her second."""
        d1, d2, d3 = self.days[:3]
        make_done_task(self.project, "On time", WORKER, d1, due=d2)
        make_done_task(self.project, "Late", WORKER, add_days(d1, 2), due=d1)
        make_planned_task(self.project, "Still open", WORKER, 3, d3)
        run_as_user(WORKER, lambda: make_timesheet(self.project, 3, f"{d1} 10:00:00"))
        run_as_user(
            WORKER,
            lambda: make_timesheet(self.project, 1, f"{d1} 14:00:00", billable=0),
        )
        make_hd_leave(WORKER, d2, d2)

    def report(self):
        return run_as_user(HR, lambda: hr_report.get_report(self.month))

    def person(self, report, user=WORKER):
        return next(p for p in report["people"] if p["user"] == user)

    def test_only_admins_managers_and_hr_see_it(self):
        self.assertTrue(hr_report.can_see_report(HR))
        self.assertFalse(hr_report.can_see_report(OUTSIDER))
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, lambda: hr_report.get_report(self.month))

    def test_a_persons_tasks_time_and_leave(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        p = self.person(self.report())
        self.assertEqual(
            (p["assigned"], p["completed"], p["on_time"], p["late"], p["overdue"]),
            (3, 2, 1, 1, 1),
        )
        self.assertEqual((p["timely_pct"], p["avg_delay"]), (50, 2))
        self.assertEqual((p["hours"], p["billable_pct"]), (4, 75))
        self.assertEqual((p["leave_days"], p["leave_instances"]), (1, 1))
        self.assertEqual(p["projects"], 1)
        # one of the month's working days is leave, so it isn't owed a timesheet
        self.assertEqual(p["compliance_pct"], round(100 / (len(self.days) - 1)))
        self.assertIsNone(p["salary"])

    def test_a_past_month_shows_its_tasks_as_they_were_at_its_end(self):
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        # due in the month, done only after it ended: open and overdue at its end
        make_done_task(self.project, "Done later", WORKER, today(), due=self.days[0])
        p = self.person(self.report())
        self.assertEqual((p["assigned"], p["completed"], p["overdue"]), (1, 0, 1))

    def test_someone_without_work_is_unrated_not_zero(self):
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        p = self.person(self.report(), OUTSIDER)
        self.assertEqual((p["score"], p["level"]), (None, None))

    def test_an_older_erp_site_leaves_the_hubs_numbers(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        report = self.report()
        self.assertFalse(report["erp"]["available"])
        self.assertIn("TBO Smart", report["erp"]["reason"])
        project = next(p for p in report["projects"] if p["project"] == self.project)
        self.assertEqual((project["month_hours"], project["cost"]), (4, None))
        leave = next(r for r in report["leaves"] if r["user"] == WORKER)
        self.assertEqual((leave["days"], leave["balance"]), (1, None))

    def test_erp_salaries_cost_the_projects(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = make_hr_data(
            WORKER, self.project, salary=17600, amount=10000
        )
        report = self.report()
        [(post, params)] = [
            (post, params)
            for name, post, params in self.crm.lead_calls
            if name == "get_hr_data"
        ]
        self.assertFalse(post)
        self.assertEqual(params["acting_user"], HR)
        self.assertIn(self.project, params["hub_projects"])

        p = self.person(report)
        self.assertEqual((p["department"], p["salary"]), ("Delivery", 17600))
        project = next(x for x in report["projects"] if x["project"] == self.project)
        month_hours = sum(
            max_hours(add_days(self.first, i))
            for i in range((get_last_day(self.first) - self.first).days + 1)
        )
        cost = round(4 * 17600 / month_hours, 2)
        self.assertEqual(project["cost"], cost)
        self.assertEqual(project["margin"], round(10000 - cost, 2))
        self.assertEqual(project["status_label"], "healthy")
        self.assertEqual(p["work_value"], 10000)
        leave = next(r for r in report["leaves"] if r["user"] == WORKER)
        # the reason given is hidden, even from HR
        self.assertNotIn("reason", leave["leaves"][0])
        self.assertEqual(leave["balance"], {"Casual Leave": 7})

    def test_without_salary_access_costs_stay_restricted(self):
        self.work()
        answer = make_hr_data(WORKER, self.project, salary=17600, amount=10000)
        answer["access"]["salaries"] = False
        answer["salaries"] = None
        self.crm.lead_answers["get_hr_data"] = answer
        report = self.report()
        project = next(x for x in report["projects"] if x["project"] == self.project)
        self.assertEqual((project["cost"], project["costs"]), (None, None))
        self.assertIsNone(self.person(report)["salary"])
        self.assertIn("salary access", report["review"][3]["note"])

    def test_the_review_is_five_reports_of_figures(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        review = self.report()["review"]
        self.assertEqual(
            [part["key"] for part in review],
            ["performance", "attendance", "tasks", "cost", "workload"],
        )
        tasks = {r["label"]: r for r in review[2]["rows"]}
        self.assertEqual(
            (tasks["Still overdue"]["value"], tasks["Still overdue"]["tone"]),
            ("1", "danger"),
        )
        # every row opens the people, tasks or projects behind it
        self.assertEqual(tasks["Still overdue"]["drill"], "overdue")
        self.assertTrue(all(r["drill"] for part in review for r in part["rows"]))
        self.assertIn("ERP site", review[3]["note"])

    def test_the_headcount_is_the_active_employee_records(self):
        self.crm.lead_answers["get_hr_data"] = make_hr_data(
            WORKER, self.project, salary=17600, amount=10000
        )
        report = self.report()
        self.assertEqual(report["summary"]["employees"], 1)
        self.assertEqual(report["erp"]["employees_from"], "erp")
        # the people listed are the Employees, not every agent account
        self.assertEqual([p["user"] for p in report["people"]], [WORKER])
        [(_post, params)] = [
            (post, params)
            for name, post, params in self.crm.lead_calls
            if name == "get_hr_data"
        ]
        self.assertNotIn("users", params)

    def test_without_employee_records_the_headcount_is_unknown(self):
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        report = self.report()
        if frappe.db.count("Employee", {"status": "Active"}):
            self.skipTest("this site keeps its own Employee records")
        self.assertIsNone(report["summary"]["employees"])
        self.assertIsNone(report["erp"]["employees_from"])
        # the agents are still listed, for their work
        self.assertIn(OUTSIDER, [p["user"] for p in report["people"]])

    def test_the_pdf_is_a_slide_deck(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        with patch.object(hr_report.slides, "send_deck") as send:
            run_as_user(HR, lambda: hr_report.export_pdf(self.month))
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, f"hr-report-{self.month}")
        html = render_deck(deck, title)
        for heading in ("At a glance", "Employee performance", "Monthly HR review"):
            self.assertIn(heading, html)
        self.assertIn("Wafa", html)

    def test_the_pdf_holds_only_the_picked_sections(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP

        def titles(*sections):
            def export(**options):
                return hr_report.export_pdf(self.month, **options)

            with patch.object(hr_report.slides, "send_deck") as send:
                run_as_user(
                    HR, lambda: export(pages=pages_of(export, "cover", *sections))
                )
            deck = send.call_args.args[0]
            render_deck(deck)
            return [(s["title"], len(s.get("cards", []))) for s in deck.slides[1:]]

        self.assertEqual(
            titles("timeliness", "leave"), [("Timeliness", 1), ("Leave", 1)]
        )
        self.assertEqual(titles("leave"), [("Leave", 1)])
        self.assertEqual(titles("timeliness"), [("Timeliness", 1)])
        self.assertEqual(titles("metrics"), [("Highlights", 0)])

    def filtered(self, **filters):
        return run_as_user(HR, lambda: hr_report.get_report(self.month, **filters))

    def test_filters_narrow_every_figure_to_the_people_picked(self):
        self.work()
        make_planned_task(self.project, "Someone else's", OUTSIDER, 3, self.days[2])
        self.crm.lead_answers["get_hr_data"] = make_hr_data(
            WORKER, self.project, salary=17600, amount=10000
        )
        everyone = self.filtered()
        self.assertEqual(everyone["summary"]["assigned"], 4)
        self.assertIn("Delivery", everyone["filters"]["departments"])
        self.assertIn(WORKER, [e["value"] for e in everyone["filters"]["employees"]])

        for picked in ({"department": "Delivery"}, {"employee": WORKER}):
            report = self.filtered(**picked)
            self.assertEqual([p["user"] for p in report["people"]], [WORKER])
            # the outsider's task is left out of the team's figures
            self.assertEqual(report["summary"]["assigned"], 3)
            self.assertEqual(report["summary"]["employees"], 1)
            self.assertEqual(len(report["timeliness"]["overdue"]), 1)

        nobody = self.filtered(department="Nowhere")
        self.assertEqual(nobody["people"], [])
        self.assertEqual(nobody["leaves"], [])
        self.assertEqual(
            (nobody["summary"]["assigned"], nobody["summary"]["employees"]), (0, 0)
        )

    def test_the_pdf_follows_the_filters_and_has_no_projects_table(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = make_hr_data(
            WORKER, self.project, salary=17600, amount=10000
        )
        with patch.object(hr_report.slides, "send_deck") as send:
            run_as_user(
                HR, lambda: hr_report.export_pdf(self.month, department="Delivery")
            )
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, f"hr-report-{self.month}-delivery")
        html = render_deck(deck, title)
        self.assertIn("Department: Delivery", html)
        self.assertNotIn("Hours on each project this month", html)

    def test_a_custom_range_covers_its_days_against_as_many_days_before(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        d1, d2 = self.days[:2]
        report = run_as_user(
            HR, lambda: hr_report.get_report(from_date=str(d1), to_date=str(d2))
        )
        self.assertTrue(report["custom"])
        self.assertEqual((report["first"], report["last"]), (str(d1), str(d2)))
        # the open task is due after the range ends; the late one was finished after
        # it, so as the range ended it was still open and overdue
        p = self.person(report)
        self.assertEqual(
            (p["assigned"], p["completed"], p["overdue"], p["hours"]), (2, 1, 1, 4)
        )
        days = (d2 - d1).days + 1
        first, last, _custom = hr_report.report_period(None, str(d1), str(d2))
        self.assertEqual(
            hr_report.previous_period(first, last, True),
            (add_days(d1, -days), add_days(d1, -1)),
        )
        self.assertIn(str(d2.year), report["label"])

    def test_a_custom_range_must_be_whole_and_in_order(self):
        d1, d2 = self.days[:2]
        for dates in (
            {"from_date": str(d1)},
            {"from_date": str(d2), "to_date": str(d1)},
        ):
            with self.assertRaises(frappe.ValidationError):
                run_as_user(HR, lambda dates=dates: hr_report.get_report(**dates))

    def test_the_pdf_follows_a_custom_range(self):
        self.work()
        self.crm.lead_answers["get_hr_data"] = OLDER_ERP
        d1, d2 = self.days[:2]
        with patch.object(hr_report.slides, "send_deck") as send:
            run_as_user(
                HR, lambda: hr_report.export_pdf(from_date=str(d1), to_date=str(d2))
            )
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, f"hr-report-{d1}-to-{d2}")
        self.assertIn("in the previous period", render_deck(deck, title))
