from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, get_first_day, get_last_day, today

from helpdesk.api import project_report
from helpdesk.integrations.crm.client import CRMError
from helpdesk.team_dashboard import clear_cache
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    create_customer,
    enable_leads,
    hold_commits,
    make_customer_project,
    make_done_task,
    make_planned_task,
    make_project,
    make_project_finance,
    make_support_contract,
    make_timesheet,
    render_deck,
    run_as_user,
)
from helpdesk.work_hours import max_hours

HEAD = "project-report-head@example.com"
LEAD = "project-report-lead@example.com"
WORKER = "project-report-worker@example.com"
IDLE = "project-report-idle@example.com"
OUTSIDER = "project-report-outsider@example.com"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)


class TestProjectReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        clear_cache()
        self.addCleanup(clear_cache)
        create_agent(HEAD, "Hana", "Head")
        frappe.get_doc("User", HEAD).add_roles("Agent Manager")
        create_agent(LEAD, "Lina", "Lead")
        frappe.get_doc("User", LEAD).add_roles("Project Manager")
        create_agent(WORKER, "Wafa", "Worker")
        create_agent(IDLE, "Ilham", "Idle")
        create_agent(OUTSIDER, "Omar", "Outsider")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers["get_project_finance"] = OLDER_ERP
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        # last month: over, so every task in it is due
        self.first = get_first_day(add_months(today(), -1))
        self.last = get_last_day(self.first)
        self.days = [
            add_days(self.first, i)
            for i in range((self.last - self.first).days + 1)
            if max_hours(add_days(self.first, i))
        ]

    def project(self, name, end=None, status="Open", lead=None):
        doc = make_project(name, members=[(WORKER, "Developer")])
        doc.db_set(
            {"expected_end_date": end, "status": status, "project_lead": lead},
            update_modified=False,
        )
        return doc.name

    def work(self, project):
        """Wafa's month on `project`: a 2-hour task done on time, a 1-hour task still
        open past its due date, and 6 hours logged on the done one."""
        d1, d2 = self.days[:2]
        done = make_done_task(
            project, "Done", WORKER, d1, due=d2, custom_estimated_hours=2
        )
        make_planned_task(project, "Open", WORKER, 1, d1)
        run_as_user(
            WORKER, lambda: make_timesheet(project, 6, f"{d1} 10:00:00", task=done)
        )

    def report(self, user=HEAD, **filters):
        return run_as_user(
            user,
            lambda: project_report.get_report(
                str(self.first), str(self.last), **filters
            ),
        )

    def row(self, report, project):
        return next(r for r in report["projects"] if r["project"] == project)

    def test_who_sees_it(self):
        self.assertTrue(project_report.can_see_report(HEAD))
        self.assertTrue(project_report.can_see_report(LEAD))
        self.assertFalse(project_report.can_see_report(OUTSIDER))
        with self.assertRaises(frappe.PermissionError):
            self.report(OUTSIDER)

    def test_a_project_manager_sees_only_their_projects(self):
        mine = self.project("PR Lina's", lead=LEAD)
        other = self.project("PR Someone else's")
        names = [r["project"] for r in self.report(LEAD)["projects"]]
        self.assertIn(mine, names)
        self.assertNotIn(other, names)

    def test_each_projects_status(self):
        delayed = self.project("PR Delayed", end=add_days(today(), -3))
        pending = self.project("PR Pending", end=add_days(today(), 30))
        active = self.project("PR Active", end=add_days(today(), 30))
        make_done_task(active, "Started", WORKER, self.days[0])
        held = self.project("PR Held", status="On hold")
        done = self.project("PR Done", status="Completed")
        report = self.report()
        states = {
            name: self.row(report, name)["state"]
            for name in (delayed, pending, active, held, done)
        }
        self.assertEqual(
            states,
            {
                delayed: "delayed",
                pending: "pending",
                active: "active",
                held: "on_hold",
                done: "completed",
            },
        )
        self.assertEqual(self.row(report, delayed)["days_late"], 3)
        self.assertEqual(
            report["summary"]["total"],
            sum(report["summary"][s] for s in project_report.STATES),
        )

    def test_a_projects_progress_hours_and_why_it_needs_attention(self):
        project = self.project("PR Progress", end=add_days(today(), 30), lead=LEAD)
        self.work(project)
        row = self.row(self.report(), project)
        self.assertEqual(
            row["tasks"], {"total": 2, "completed": 1, "pending": 1, "overdue": 1}
        )
        self.assertEqual(row["completion_pct"], 50)
        self.assertEqual((row["estimated_hours"], row["actual_hours"]), (3, 6))
        self.assertEqual(row["over_estimate_pct"], 100)
        self.assertEqual(row["manager_name"], "Lina Lead")
        self.assertEqual(row["contributions"][0]["user"], WORKER)
        self.assertEqual(row["contributions"][0]["hours"], 6)
        self.assertIn("100% over its estimated hours", row["attention"])
        # the ERP site is older: payments are unknown, not 0
        self.assertIsNone(row["payment_status"])
        self.assertIsNone(row["received"])

    def test_tasks_and_hours_stand_at_the_ranges_end(self):
        project = self.project("PR Later", end=add_days(today(), 30))
        # done and logged only after the range: open, overdue and unlogged in it
        make_done_task(project, "Done later", WORKER, today(), due=self.days[0])
        run_as_user(WORKER, lambda: make_timesheet(project, 4, f"{today()} 10:00:00"))
        row = self.row(self.report(), project)
        self.assertEqual(
            row["tasks"], {"total": 1, "completed": 0, "pending": 1, "overdue": 1}
        )
        self.assertEqual(row["actual_hours"], 0)

    def test_only_projects_that_ran_in_the_range(self):
        before = add_days(self.first, -40)
        ended = self.project("PR Ended before", end=add_days(self.first, -10))
        frappe.db.set_value("Project", ended, "status", "Completed")
        worked = self.project("PR Ended, worked on", end=add_days(self.first, -10))
        frappe.db.set_value("Project", worked, "status", "Completed")
        run_as_user(
            WORKER, lambda: make_timesheet(worked, 2, f"{self.days[0]} 10:00:00")
        )
        late = self.project("PR Late, still open", end=add_days(self.first, -10))
        later = self.project("PR Starts later", end=add_days(self.last, 60))
        frappe.db.set_value(
            "Project", later, "expected_start_date", add_days(self.last, 5)
        )
        for name in (ended, worked, late):
            frappe.db.set_value("Project", name, "expected_start_date", before)
        names = [r["project"] for r in self.report()["projects"]]
        self.assertNotIn(ended, names)
        self.assertNotIn(later, names)
        self.assertIn(worked, names)
        self.assertIn(late, names)

    def test_payments_from_the_erp_site(self):
        project = self.project("PR Paid", end=add_days(today(), 30))
        unbilled = self.project("PR Unbilled", end=add_days(today(), 30))
        self.crm.lead_answers["get_project_finance"] = make_project_finance(
            project, 10000, 4000, add_days(today(), -10)
        )
        report = self.report()
        # no quotation or invoice: its money reads "—", not 0
        none = self.row(report, unbilled)
        self.assertEqual(
            (none["received"], none["outstanding"], none["payment_status"]),
            (None, None, None),
        )
        row = self.row(report, project)
        self.assertEqual(
            (row["amount"], row["received"], row["outstanding"], row["overdue_amount"]),
            (10000, 4000, 6000, 6000),
        )
        # 4,000 of 10,000 received, the rest invoiced and overdue
        self.assertEqual(row["payment_status"], "partly_paid")
        self.assertEqual((row["to_invoice"], row["pending_amount"]), (0, 6000))
        self.assertEqual(
            (report["summary"]["fully_paid"], report["summary"]["pending_payments"]),
            (0, 1),
        )
        self.assertTrue(any("overdue" in reason for reason in row["attention"]))
        self.assertEqual(report["summary"]["overdue_payments"], 1)
        self.assertEqual(report["currency"], "INR")

    def test_a_persons_tasks_and_estimates_in_the_range(self):
        project = self.project("PR Person", end=add_days(today(), 30))
        self.work(project)
        p = next(p for p in self.report()["people"] if p["user"] == WORKER)
        self.assertEqual(
            (p["assigned"], p["completed"], p["pending"], p["overdue"]), (2, 1, 1, 1)
        )
        self.assertEqual((p["estimated_hours"], p["task_hours"]), (3, 6))
        self.assertEqual(p["hours"], 6)

    def test_filters_narrow_the_projects_and_the_team(self):
        project = self.project("PR Narrow", end=add_days(today(), 30))
        self.work(project)
        self.project("PR Other", end=add_days(today(), -1))
        report = self.report(project=project)
        self.assertEqual([r["project"] for r in report["projects"]], [project])
        self.assertEqual([p["user"] for p in report["people"]], [WORKER])
        self.assertEqual(
            project_report.report_title(report), "Project report: PR Narrow"
        )
        delayed = self.report(status="delayed")
        self.assertTrue(all(r["state"] == "delayed" for r in delayed["projects"]))
        mine = self.report(member=WORKER)
        self.assertEqual([p["user"] for p in mine["people"]], [WORKER])
        self.assertIn(project, [r["project"] for r in mine["projects"]])

    def test_the_team_department_by_department(self):
        project = self.project("PR Department", end=add_days(today(), 30))
        self.work(project)
        self.project("PR No Department", end=add_days(today(), 30))
        visible = project_report.visible_employees

        def with_departments(**narrow):
            people = visible(**narrow)
            for p in people:
                p.department = {WORKER: "Delivery", IDLE: "Admin"}.get(p.user_id)
            return people

        with patch.object(project_report, "visible_employees", with_departments):
            everyone = self.report()
            delivery = self.report(department="Delivery")
            nobody = self.report(department="Nowhere")
        self.assertIn("Delivery", everyone["options"]["departments"])
        departments = [p["department"] for p in everyone["people"]]
        self.assertEqual(departments[:2], ["Admin", "Delivery"])
        self.assertTrue(all(d is None for d in departments[2:]))
        self.assertEqual([p["user"] for p in delivery["people"]], [WORKER])
        self.assertIn(project, [r["project"] for r in delivery["projects"]])
        self.assertEqual((nobody["people"], nobody["projects"]), ([], []))

    def test_the_downloads_carry_the_daily_hours(self):
        project = self.project("PR Daily", end=add_days(today(), 30))
        self.work(project)
        report = run_as_user(
            HEAD,
            lambda: project_report.build(
                project_report.read_filters(
                    str(self.first), str(self.last), None, None, None, None, None
                ),
                daily=True,
            ),
        )
        self.assertEqual(report["daily_hours"][WORKER], {str(self.days[0]): 6})
        sheet = dict(project_report.excel_sheets(report))["Daily hours"]
        days = (self.last - self.first).days + 1
        self.assertEqual(len(sheet[0]), days + 3)
        wafa = next(r for r in sheet if r[0] == "Wafa Worker")
        self.assertEqual(wafa[-1], 6)
        self.assertEqual(wafa[2 + (self.days[0] - self.first).days], 6)
        html = render_deck(project_report.project_deck(report), "Project Head report")
        self.assertIn("Daily logged hours", html)

    def test_a_backwards_or_too_long_range_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            run_as_user(
                HEAD,
                lambda: project_report.get_report(str(self.last), str(self.first)),
            )
        with self.assertRaises(frappe.ValidationError):
            run_as_user(
                HEAD,
                lambda: project_report.get_report(
                    str(self.first), str(add_days(self.first, 400))
                ),
            )

    def test_the_insights_are_cards_whose_rows_open_lists(self):
        project = self.project("PR Insights", end=add_days(today(), -2))
        self.work(project)
        report = self.report()
        self.assertEqual(
            [card["key"] for card in report["insights"]],
            ["projects", "team", "progress"],
        )
        attention = report["insights"][0]["rows"][0]
        self.assertEqual(attention["drill"], "attention")
        self.assertEqual(attention["tone"], "danger")
        self.assertTrue(all(r["drill"] for c in report["insights"] for r in c["rows"]))

    def test_the_amc_overview(self):
        customer = "PR AMC Client"
        create_customer(customer)
        running = make_customer_project(customer, "PR AMC running")
        ended = make_customer_project(customer, "PR AMC ended")
        by_hand = make_customer_project(customer, "PR AMC by hand")
        make_support_contract(
            customer,
            add_days(today(), -30),
            add_days(today(), 300),
            project=running,
            contract_name="Running AMC",
            contract_value=80000,
        )
        # the ended project's AMC was renewed once, then not again
        make_support_contract(
            customer,
            add_days(today(), -800),
            add_days(today(), -401),
            project=ended,
            contract_name="First AMC",
            contract_value=50000,
        )
        make_support_contract(
            customer,
            add_days(today(), -400),
            add_days(today(), -35),
            project=ended,
            contract_name="Ended AMC",
            contract_value=60000,
        )
        # under AMC by hand, with no contract: counted, but not as active
        frappe.db.set_value("Project", by_hand, "amc_status", "Under AMC")
        # a completed project still needs attention once its AMC has expired
        frappe.db.set_value("Project", ended, "status", "Completed")
        report = self.report(customer=customer)
        s = report["summary"]
        self.assertEqual((s["under_amc"], s["active_amc"], s["amc_expired"]), (2, 1, 1))
        currency = frappe.db.get_default("currency")
        self.assertEqual(s["amc_revenue"], [{"currency": currency, "amount": 190000}])
        self.assertEqual(s["attention"], 1)
        self.assertTrue(
            self.row(report, ended)["attention"][0].startswith("AMC expired")
        )
        self.assertEqual(self.row(report, running)["attention"], [])
        row = self.row(report, ended)
        self.assertEqual(row["amc_status"], "AMC Expired")
        self.assertEqual(
            (row["amc"]["contract_name"], row["amc"]["days_left"]), ("Ended AMC", -35)
        )
        self.assertEqual((row["amc"]["value"], row["amc"]["revenue"]), (60000, 110000))
        self.assertFalse(row["amc"]["running"])
        self.assertTrue(self.row(report, running)["amc"]["running"])
        self.assertIsNone(self.row(report, by_hand)["amc"])
        # the PDF's AMC slides: each project's latest contract
        html = render_deck(project_report.project_deck(report), "Project Head report")
        for text in ("AMC overview", "AMC-wise details", "Ended AMC", "Running AMC"):
            self.assertIn(text, html)
        self.assertNotIn("First AMC", html)
        amc_sheet = dict(project_report.excel_sheets(report))["AMC"]
        self.assertEqual(len(amc_sheet), 4)

    def test_the_downloads(self):
        project = self.project("PR Download", end=add_days(today(), 30))
        self.work(project)
        report = self.report()
        sheets = project_report.excel_sheets(report)
        self.assertEqual(
            [name for name, _rows in sheets],
            [
                "Summary",
                "Projects",
                "Time per person",
                "Payments",
                "AMC",
                "Team",
                "Daily hours",
                "Workload",
                "Insights",
                "Tasks in range",
            ],
        )
        self.assertTrue(project_report.workbook(sheets).startswith(b"PK"))
        html = render_deck(project_report.project_deck(report), "Project Head report")
        for heading in ("Overall project summary", "Management insights"):
            self.assertIn(heading, html)
        self.assertIn("PR Download", html)
