from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, get_first_day, get_last_day, today

from helpdesk import project_report_rules as rules
from helpdesk.api import project_report
from helpdesk.integrations.crm.client import CRMError
from helpdesk.report_slides import read_sections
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
    render_project_deck,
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

    def download(self, **filters):
        """The report as the PDF and the Excel file get it."""
        return run_as_user(
            HEAD,
            lambda: project_report.build(
                project_report.read_filters(str(self.first), str(self.last), **filters),
                downloads=True,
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
            sum(report["summary"][s] for s in rules.STATES),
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

    def test_a_task_made_after_the_range_is_not_counted_in_it(self):
        project = self.project("PR Made later", end=add_days(today(), 30))
        make_planned_task(project, "Made since", WORKER, 5, add_days(today(), 5))
        make_planned_task(project, "Entered late", WORKER, 2, self.days[0])
        row = self.row(self.report(), project)
        self.assertEqual((row["tasks"]["total"], row["estimated_hours"]), (1, 2))
        now = run_as_user(HEAD, project_report.get_report)
        self.assertEqual(self.row(now, project)["tasks"]["total"], 2)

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
            project,
            10000,
            4000,
            add_days(today(), -10),
            terms=[("Advance", 40), ("Go-live", 60)],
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
        # 4,000 of 10,000 received, just its first term; the rest invoiced and overdue
        self.assertEqual(row["payment_status"], "advance")
        self.assertEqual(
            [(t["received"], t["overdue"], t["state"]) for t in row["terms"]],
            [(4000, 0, "received"), (0, 6000, "overdue")],
        )
        self.assertEqual((row["to_invoice"], row["pending_amount"]), (0, 6000))
        pay = report["payments"]
        self.assertEqual((pay["linked"], pay["fully"], pay["advance_only"]), (1, 0, 1))
        self.assertEqual(
            pay["amount"],
            pay["received"] + pay["overdue"] + pay["due"] + pay["not_due"],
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
        report = self.download()
        self.assertEqual(report["daily_hours"][WORKER], {str(self.days[0]): 6})
        sheet = dict(project_report.excel_sheets(report))["Daily hours"]
        days = (self.last - self.first).days + 1
        self.assertEqual(len(sheet[0]), days + 3)
        wafa = next(r for r in sheet if r[0] == "Wafa Worker")
        self.assertEqual(wafa[-1], 6)
        self.assertEqual(wafa[2 + (self.days[0] - self.first).days], 6)
        html = render_project_deck(report)
        self.assertIn("Team contribution", html)
        # a range that is over says which day its figures are from
        self.assertIn("tasks and hours as", html)

    def test_a_deck_without_tasks_does_not_call_them_done(self):
        project = self.project("PR No Tasks", end=add_days(today(), 30))
        html = render_project_deck(self.download(project=project))
        self.assertIn("No tasks in this report.", html)
        self.assertNotIn("Every task in this report is done.", html)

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

    def test_the_decisions_name_the_projects_and_people_behind_them(self):
        finished = self.project("PR Finished late", end=add_days(today(), -2))
        make_done_task(finished, "All done", WORKER, self.days[0])
        report = self.report(project=finished)
        decisions = {d["key"]: d for d in report["decisions"]}
        self.assertEqual(decisions["finished"]["projects"], [finished])
        self.assertEqual(decisions["no_lead"]["projects"], [finished])
        led = self.report(project=self.project("PR Led", lead=LEAD))
        self.assertNotIn("no_lead", [d["key"] for d in led["decisions"]])

    def test_every_view_of_the_hours_adds_up_to_the_same_total(self):
        project = self.project("PR Hours", end=add_days(today(), 30))
        day = self.days[0]
        # more in a day than the work day: every hour counts, everywhere
        run_as_user(
            WORKER,
            lambda: (
                make_timesheet(project, 7, f"{day} 08:00:00"),
                make_timesheet(project, 5.5, f"{day} 15:30:00"),
            ),
        )
        report = self.report(project=project)
        entries = run_as_user(
            HEAD,
            lambda: project_report.get_time_entries(
                str(self.first), str(self.last), project=project, member=WORKER
            ),
        )
        totals = {
            "summary": report["summary"]["range_hours"],
            "project": self.row(report, project)["range_hours"],
            "types": sum(g["range_hours"] for g in report["by_type"]),
            "leads": sum(g["range_hours"] for g in report["by_lead"]),
            "people": sum(p["hours"] for p in report["people"]),
            "matrix": report["timesheets"]["total"],
            "days": sum(report["daily_hours"][WORKER].values()),
            "entries": sum(e["hours"] for e in entries),
        }
        self.assertEqual(totals, dict.fromkeys(totals, 12.5))

    def test_time_entries_only_of_projects_you_can_see(self):
        other = self.project("PR Not Lina's")
        with self.assertRaises(frappe.PermissionError):
            run_as_user(LEAD, lambda: project_report.get_time_entries(project=other))
        with self.assertRaises(frappe.PermissionError):
            run_as_user(OUTSIDER, project_report.get_time_entries)

    def test_ongoing_test_and_typed_projects(self):
        ongoing = self.project("PR Ongoing")
        no_date = self.project("PR No end date")
        test = self.project("PR Test portal")
        frappe.db.set_value("Project", ongoing, "ongoing", 1)
        frappe.db.set_value("Project", test, "exclude_from_reports", 1)
        frappe.db.set_value("Project", no_date, "project_type", "Internal")
        run_as_user(WORKER, lambda: make_timesheet(test, 3, f"{self.days[0]} 10:00:00"))
        report = self.report()
        names = [r["project"] for r in report["projects"]]
        self.assertNotIn(test, names)
        self.assertNotIn(test, [r["project"] for r in report["timesheets"]["rows"]])
        self.assertTrue(self.row(report, ongoing)["ongoing"])
        internal = self.report(project_type="Internal")
        names = [r["project"] for r in internal["projects"]]
        self.assertIn(no_date, names)
        self.assertNotIn(ongoing, names)
        # an ongoing project isn't missing its end date
        self.assertEqual(self.report(project=ongoing)["summary"]["no_end_date"], 0)
        self.assertEqual(self.report(project=no_date)["summary"]["no_end_date"], 1)

    def test_an_ongoing_project_has_no_end_date_and_dates_are_in_order(self):
        doc = make_project("PR Dates")
        doc.update({"expected_end_date": add_days(today(), 5), "ongoing": 1})
        doc.save(ignore_permissions=True)
        self.assertIsNone(doc.expected_end_date)
        doc.uat_start_date = today()
        doc.uat_planned_signoff = add_days(today(), -1)
        with self.assertRaises(frappe.ValidationError):
            doc.save(ignore_permissions=True)

    def test_the_delivery_tracker(self):
        project = self.project("PR Delivery", end=add_days(today(), 30))
        frappe.db.set_value(
            "Project",
            project,
            {
                "expected_start_date": add_days(today(), -40),
                "uat_start_date": add_days(today(), -10),
                "uat_planned_signoff": add_days(today(), -4),
                "planned_go_live": add_days(today(), 6),
            },
        )
        row = self.row(self.report(project=project), project)
        d = row["delivery"]
        self.assertEqual(d["phase"], "uat")
        # built until the day before UAT: 30 days, both ends counted
        self.assertEqual(d["implementation_days"], 30)
        self.assertEqual((d["uat_days_late"], d["go_live_days_late"]), (4, -6))
        self.assertEqual(
            [bar["kind"] for bar in row["timeline"]],
            ["implementation", "uat", "go_live"],
        )
        # not signed off yet: UAT runs on to today
        self.assertEqual(row["timeline"][1]["to"], today())

    def test_a_done_share_is_rounded_down(self):
        self.assertEqual(rules.done_pct(216, 217), 99)
        self.assertEqual(rules.done_pct(3, 3), 100)
        self.assertIsNone(rules.done_pct(0, 0))

    def test_an_open_task_without_a_due_date_has_its_own_group(self):
        groups = [rules.due_group(left) for left in (-1, 0, 7, 8, None)]
        self.assertEqual(groups, ["overdue", "today", "week", "later", "none"])

    def test_the_attention_limits_come_from_the_settings(self):
        project = self.project("PR Limits", end=add_days(today(), 30))
        self.work(project)
        settings = frappe.get_doc("HD Work Settings")
        settings.update(
            {"attention_overdue_tasks": 1, "attention_over_estimate_pct": 200}
        )
        settings.save(ignore_permissions=True)
        reasons = self.row(self.report(), project)["attention"]
        self.assertEqual(reasons, ["1 overdue tasks"])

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
        report = self.download(customer=customer)
        s = report["summary"]
        self.assertEqual((s["under_amc"], s["active_amc"], s["amc_expired"]), (3, 1, 1))
        groups = {g["key"]: g["count"] for g in report["amc"]}
        self.assertEqual(
            groups,
            {"active": 1, "in_90": 0, "in_60": 0, "in_30": 0, "expired": 1, "none": 1},
        )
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
        html = render_project_deck(report)
        for text in (
            "AMC overview",
            "AMC contract list",
            "PR AMC ended",
            "Renew or close",
        ):
            self.assertIn(text, html)
        amc_sheet = dict(project_report.excel_sheets(report))["AMC"]
        self.assertEqual(len(amc_sheet), 4)

    def test_the_downloads(self):
        project = self.project("PR Download", end=add_days(today(), 30))
        self.work(project)
        report = self.download()
        sheets = project_report.excel_sheets(report)
        self.assertEqual(
            [name for name, _rows in sheets],
            [
                "Summary",
                "Projects",
                "Project types",
                "Project leads",
                "Project members",
                "Delivery",
                "Open tasks",
                "Payments",
                "Payment terms",
                "AMC",
                "Team",
                "Timesheets",
                "Time entries",
                "Daily hours",
                "Workload",
                "Decisions",
                "Tasks in range",
            ],
        )
        self.assertTrue(project_report.workbook(sheets).startswith(b"PK"))
        html = render_project_deck(report)
        for heading in ("Projects by status", "Management insights"):
            self.assertIn(heading, html)
        self.assertIn("PR Download", html)

    def test_a_download_holds_only_the_picked_sections(self):
        project = self.project("PR Picked", end=add_days(today(), 30))
        self.work(project)
        report = self.download()
        picked = read_sections("tasks,hours", rules.SECTIONS)
        self.assertEqual(
            [name for name, _rows in project_report.excel_sheets(report, picked)],
            ["Open tasks", "Timesheets", "Time entries"],
        )
        html = render_project_deck(report, "tasks", "hours")
        self.assertIn("Due task list", html)
        for left_out in ("Projects by status", "Management insights"):
            self.assertNotIn(left_out, html)
        self.assertEqual(read_sections(None, rules.SECTIONS), set(rules.SECTIONS))
        with self.assertRaises(frappe.ValidationError):
            read_sections("tasks,salaries", rules.SECTIONS)
