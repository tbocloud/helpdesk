from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, date_diff, getdate

from helpdesk import content_team, division_overview, divisions
from helpdesk.api import division_overview as overview_api
from helpdesk.api import divisions as divisions_api
from helpdesk.api import leads as leads_api
from helpdesk.integrations.crm import leads
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.test_utils import (
    FakeCRM,
    FakeERPSales,
    company_role_named,
    delete_companies,
    enable_leads,
    hold_commits,
    make_assignment,
    make_crm_source,
    make_division,
    make_project,
    make_report_lead,
    make_task,
    make_tasky_user,
    make_team,
)

ANN = "ann.division@example.com"  # India employee
BOB = "bob.division@example.com"  # KSA employee
CARA = "cara.division@example.com"  # India division admin
DEV = "dev.division@example.com"  # Agent Manager: Super Admin
TABLES = (
    "HD Division",
    "HD Division Member",
    "HD CRM Source",
    "HD CRM Report Lead",
)


class DivisionCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user("Administrator")
        frappe.db.set_value("Project", {"division": ("is", "set")}, "division", None)
        for doctype in ("HD Team", "HD Department"):
            frappe.db.set_value(doctype, {"division": ("is", "set")}, "division", None)
        delete_companies()
        for table in TABLES:
            frappe.db.delete(table)
        frappe.db.delete("DefaultValue", {"defkey": divisions.ACTIVE_DEFAULT})
        frappe.clear_cache()
        for email, name in (
            (ANN, "Ann India"),
            (BOB, "Bob Saudi"),
            (CARA, "Cara Admin"),
        ):
            make_tasky_user(email, name)
        make_tasky_user(DEV, "Dev Super", roles=("Agent Manager",))
        enqueue = patch.object(frappe, "enqueue")
        enqueue.start()
        self.addCleanup(enqueue.stop)

    def make_india_and_ksa(self):
        self.india = make_division(
            "IND",
            "India",
            members=[(ANN, divisions.EMPLOYEE), (CARA, divisions.DIVISION_ADMIN)],
        )
        self.ksa = make_division(
            "KSA",
            "KSA",
            members=[(BOB, divisions.SALES_EXECUTIVE)],
            country="Saudi Arabia",
            currency="SAR",
        )


class TestDivisionIsolation(DivisionCase):
    def test_without_divisions_nothing_changes(self):
        project = make_project("Div Open Project", members=[(ANN, "Developer")])
        self.assertIsNone(divisions.division_condition("`division`", ANN))
        self.assertIsNone(project.division)
        frappe.set_user(ANN)
        self.assertIn(project.name, frappe.get_list("Project", pluck="name"))

    def test_members_see_their_division_and_unassigned_projects_only(self):
        self.make_india_and_ksa()
        team = [(ANN, "Developer"), (BOB, "Developer")]
        india = make_project("Div India Project", members=[(ANN, "Developer")])
        india.db_set("division", "IND")
        ksa = make_project("Div KSA Project", members=[(BOB, "Developer")])
        ksa.db_set("division", "KSA")
        shared = make_project("Div Shared Project", members=team)

        frappe.set_user(ANN)
        seen = frappe.get_list("Project", pluck="name")
        self.assertIn(india.name, seen)
        self.assertIn(shared.name, seen)
        self.assertNotIn(ksa.name, seen)
        self.assertFalse(frappe.has_permission("Project", "read", ksa.name))

        frappe.set_user(DEV)
        seen = frappe.get_list("Project", pluck="name")
        self.assertTrue({india.name, ksa.name, shared.name} <= set(seen))

    def test_a_task_follows_its_projects_division(self):
        self.make_india_and_ksa()
        ksa = make_project("Div KSA Tasks", members=[(BOB, "Developer")])
        ksa.db_set("division", "KSA")
        task = make_task(ksa.name, "Div KSA task")
        task.db_set("owner", ANN)

        frappe.set_user(ANN)
        self.assertNotIn(task.name, frappe.get_list("Task", pluck="name"))
        self.assertFalse(frappe.has_permission("Task", "read", task.name))

    def test_inactive_division_hides_its_records_from_members(self):
        self.make_india_and_ksa()
        project = make_project("Div Paused Project", members=[(BOB, "Developer")])
        project.db_set("division", "KSA")
        self.ksa.db_set("status", "Inactive")
        frappe.set_user(BOB)
        self.assertNotIn(project.name, frappe.get_list("Project", pluck="name"))

    def test_tasks_of_a_division_go_only_to_its_members(self):
        self.make_india_and_ksa()
        project = make_project("Div Assign Project")
        project.db_set("division", "IND")
        task = make_task(project.name, "Div assign task")
        make_assignment("Task", task.name, ANN)
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a member"):
            make_assignment("Task", task.name, BOB)

    def test_a_projects_people_must_be_in_its_division(self):
        self.make_india_and_ksa()
        project = make_project("Div People Project", members=[(BOB, "Developer")])
        project.division = "IND"
        with self.assertRaisesRegex(frappe.ValidationError, "Bob Saudi isn't a member"):
            project.save(ignore_permissions=True)

    def test_new_project_takes_the_makers_active_division(self):
        self.make_india_and_ksa()
        frappe.set_user(ANN)
        project = make_project("Div Default Project")
        self.assertEqual(project.division, "IND")

    def test_nobody_puts_a_project_in_a_division_they_arent_in(self):
        self.make_india_and_ksa()
        frappe.set_user(ANN)
        project = frappe.get_doc(
            {
                "doctype": "Project",
                "project_name": "Div Wrong Division",
                "division": "KSA",
            }
        )
        with self.assertRaises(frappe.PermissionError):
            project.insert(ignore_permissions=True)


class TestActiveDivision(DivisionCase):
    def test_employees_in_several_divisions_switch_between_them(self):
        self.make_india_and_ksa()
        self.india.append("members", {"user": BOB, "role": divisions.EMPLOYEE})
        self.india.save()
        make_division("UAE", "UAE", members=[(CARA, divisions.EMPLOYEE)])
        # Bob is in India and KSA and manages neither: he starts in his first
        self.assertEqual(divisions.active_division(BOB), "IND")
        self.assertTrue(divisions.division_info(BOB)["can_switch_division"])
        frappe.set_user(BOB)
        divisions_api.switch_division("KSA")
        self.assertEqual(divisions.active_division(BOB), "KSA")
        # never a company he isn't in, nor every company at once
        with self.assertRaisesRegex(frappe.PermissionError, "can't switch to"):
            divisions_api.switch_division("UAE")
        with self.assertRaisesRegex(frappe.PermissionError, "Only Super Admins see"):
            divisions_api.switch_division(None)
        self.assertEqual(divisions.active_division(BOB), "KSA")

    def test_a_manager_of_several_divisions_switches_between_them(self):
        self.make_india_and_ksa()
        self.ksa.append("members", {"user": CARA, "role": divisions.DIVISION_MANAGER})
        self.ksa.save()
        uae = make_division("UAE", "UAE", members=[(CARA, divisions.EMPLOYEE)])
        info = divisions.division_info(CARA)
        self.assertTrue(info["can_switch_division"])
        # a company she only works in is one of hers too
        self.assertEqual(
            {d["name"]: d["can_switch"] for d in info["divisions"]},
            {"IND": True, "KSA": True, uae.name: True},
        )
        self.assertEqual(info["overview_division"], "IND")

        frappe.set_user(CARA)
        divisions_api.switch_division("KSA")
        self.assertEqual(divisions.active_division(CARA), "KSA")
        self.assertEqual(divisions.division_info(CARA)["overview_division"], "KSA")
        # not every division at once
        with self.assertRaisesRegex(frappe.PermissionError, "Only Super Admins see"):
            divisions_api.switch_division(None)
        self.assertEqual(divisions.active_division(CARA), "KSA")

    def test_a_manager_of_one_division_doesnt_switch(self):
        self.make_india_and_ksa()
        self.assertFalse(divisions.division_info(CARA)["can_switch_division"])
        frappe.set_user(CARA)
        with self.assertRaisesRegex(frappe.PermissionError, "Only Super Admins"):
            divisions_api.switch_division("IND")

    def test_super_admin_starts_on_all_divisions_and_may_pick_any(self):
        self.make_india_and_ksa()
        self.assertIsNone(divisions.active_division(DEV))
        frappe.set_user(DEV)
        divisions_api.switch_division("KSA")
        self.assertEqual(divisions.active_division(DEV), "KSA")
        frappe.set_user("Administrator")
        log = divisions_api.get_audit_log()
        self.assertTrue(any("Switched to KSA" in e["lines"][0] for e in log))

    def test_user_info_lists_only_the_persons_divisions(self):
        self.make_india_and_ksa()
        info = divisions.division_info(ANN)
        self.assertEqual([d["name"] for d in info["divisions"]], ["IND"])
        self.assertEqual(info["divisions"][0]["role"], divisions.EMPLOYEE)
        self.assertFalse(info["can_manage_divisions"])
        self.assertFalse(info["can_view_division_overview"])
        self.assertTrue(divisions.division_info(CARA)["can_manage_divisions"])
        self.assertEqual(len(divisions.division_info(DEV)["divisions"]), 2)
        self.assertTrue(divisions.division_info(DEV)["can_switch_division"])
        # a Super Admin on "All divisions" opens the overview consolidated
        self.assertIsNone(divisions.division_info(DEV)["overview_division"])
        # Ann's division is hers to work in, but its overview isn't
        self.assertIsNone(divisions.division_info(ANN)["overview_division"])


class TestCompanyOnTheERPSite(DivisionCase):
    def test_every_company_is_on_the_crm_connection(self):
        self.make_india_and_ksa()
        home = object()
        with patch.object(CRMClient, "from_settings", return_value=home):
            for user in (ANN, BOB, DEV):
                self.assertIs(divisions.crm_client(user), home)
        self.assertEqual(divisions.active_company(BOB), "ERP KSA")
        self.assertEqual(divisions.active_company(ANN), "ERP IND")
        self.assertIsNone(divisions.active_company(DEV), "all companies")

    def test_the_lead_copy_is_used_only_outside_a_company(self):
        self.make_india_and_ksa()

        def down():
            frappe.throw("down", exc=leads.LeadsUnavailableError)

        with patch.object(leads_api.lead_mirror_read, "ready", return_value=True):
            frappe.set_user(DEV)
            self.assertEqual(leads_api.read_or_copy(down, lambda: "copy"), "copy")
            # the copy has no company: India's people would see KSA's leads
            frappe.set_user(ANN)
            with self.assertRaises(leads.LeadsUnavailableError):
                leads_api.read_or_copy(down, lambda: "copy")

    def test_super_admins_pick_an_erp_company(self):
        self.make_india_and_ksa()
        erp = FakeCRM()
        erp.company_rows = [
            {"name": "ERP IND", "abbr": "IND", "default_currency": "INR"},
            {"name": "TEAM BACK OFFICE", "abbr": "KSA", "default_currency": "SAR"},
        ]
        frappe.set_user(DEV)
        with patch.object(divisions_api, "crm_client", return_value=erp):
            answer = divisions_api.get_erp_companies()
        self.assertEqual(
            [c["name"] for c in answer["companies"]], ["ERP IND", "TEAM BACK OFFICE"]
        )
        self.assertEqual(answer["used"], {"ERP IND": "IND", "ERP KSA": "KSA"})
        frappe.set_user(CARA)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.get_erp_companies()


class TestDivisionSettings(DivisionCase):
    def test_division_validation(self):
        with self.assertRaisesRegex(frappe.ValidationError, "capital letters"):
            make_division("india!")
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a time zone"):
            make_division("IND", time_zone="Mars/Olympus")
        make_division("IND", erp_company="TEAM BACK OFFICE")
        # one hub company per ERP company
        with self.assertRaises(frappe.UniqueValidationError):
            make_division("IN2", erp_company="TEAM BACK OFFICE")
        with self.assertRaisesRegex(frappe.ValidationError, "listed twice"):
            make_division(
                "UAE",
                members=[(ANN, divisions.EMPLOYEE), (ANN, divisions.SALES_MANAGER)],
            )

    def test_the_administrator_becomes_a_member(self):
        division = make_division("UAE", division_admin=CARA)
        self.assertEqual(
            [(m.user, m.role) for m in division.members],
            [(CARA, divisions.DIVISION_ADMIN)],
        )

    def test_a_division_admin_runs_only_their_division_and_its_local_settings(self):
        self.make_india_and_ksa()
        frappe.set_user(CARA)
        self.assertEqual(
            [d.name for d in divisions_api.get_divisions()["divisions"]], ["IND"]
        )
        with self.assertRaises(frappe.PermissionError):
            divisions_api.get_division("KSA")
        divisions_api.save_division(
            {"time_zone": "Asia/Kolkata", "currency": "USD"}, name="IND"
        )
        india = frappe.get_doc("HD Division", "IND")
        self.assertEqual(india.time_zone, "Asia/Kolkata")
        self.assertEqual(india.currency, "INR")
        with self.assertRaises(frappe.PermissionError):
            divisions_api.save_division(
                {"division_code": "UAE", "division_name": "UAE"}
            )

    def test_only_super_admins_make_group_admins(self):
        self.make_india_and_ksa()
        frappe.set_user(CARA)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.set_members(
                "IND",
                [
                    {"user": CARA, "role": divisions.DIVISION_ADMIN},
                    {"user": ANN, "role": divisions.GROUP_ADMIN},
                ],
            )
        divisions_api.set_members(
            "IND",
            [
                {"user": CARA, "role": divisions.DIVISION_ADMIN},
                {"user": ANN, "role": divisions.SALES_MANAGER},
            ],
        )
        self.assertEqual(divisions.memberships(ANN), {"IND": divisions.SALES_MANAGER})

    def test_teams_move_between_divisions_only_for_super_admins(self):
        self.make_india_and_ksa()
        make_team("Div KSA Team")
        frappe.db.set_value("HD Team", "Div KSA Team", "division", "KSA")
        frappe.set_user(CARA)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.set_units("IND", ["Div KSA Team"], [])
        frappe.set_user(DEV)
        divisions_api.set_units("IND", ["Div KSA Team"], [])
        self.assertEqual(
            frappe.db.get_value("HD Team", "Div KSA Team", "division"), "IND"
        )

    def test_unassigned_projects_move_unless_their_people_are_elsewhere(self):
        self.make_india_and_ksa()
        fits = make_project("Div Fits India", members=[(ANN, "Developer")])
        stays = make_project("Div Stays Out", members=[(BOB, "Developer")])
        frappe.set_user(DEV)
        result = divisions_api.assign_unassigned_projects("IND")
        self.assertIn(stays.name, result["skipped"])
        self.assertEqual(frappe.db.get_value("Project", fits.name, "division"), "IND")
        self.assertFalse(frappe.db.get_value("Project", stays.name, "division"))


class TestDivisionOverview(DivisionCase):
    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        frappe.db.set_single_value("HD CRM Settings", "dashboard_currency", "INR")
        self.site = FakeERPSales(customers={"ERP IND": 7, "ERP KSA": 3})
        client = patch.object(division_overview, "crm_client", lambda: self.site)
        client.start()
        self.addCleanup(client.stop)
        frappe.cache.delete_keys(division_overview.CACHE_PREFIX)
        self.today = getdate()

    def test_only_managers_and_super_admins_see_the_overview(self):
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_overview()
        frappe.set_user(CARA)
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_overview(division="KSA")
        self.assertEqual(overview_api.get_overview()["kpis"]["divisions"], 1)

    def test_figures_come_from_the_records(self):
        project = make_project("Div Overview Project", members=[(ANN, "Developer")])
        project.db_set("division", "IND")
        late = make_task(
            project.name, "Div late", exp_end_date=add_days(self.today, -2)
        )
        make_assignment("Task", late.name, ANN)
        self.site.add_quotation("Ordered", 1000, self.today, "ERP IND")
        self.site.add_quotation("Lost", 400, self.today, "ERP IND")
        self.site.add_quotation(
            "Open", 600, add_days(self.today, -800), "ERP IND"
        )  # out of period
        # another company's quotation on the same site
        self.site.add_quotation("Ordered", 50, self.today, "TEAM BACK OFFICE")
        # KSA hasn't named its ERP company yet
        self.ksa.db_set("erp_company", None)

        frappe.set_user(DEV)
        result = overview_api.get_overview(from_date=str(add_days(self.today, -30)))
        kpis = result["kpis"]
        self.assertEqual(kpis["divisions"], 2)
        self.assertEqual(kpis["employees"], 3)
        self.assertEqual(kpis["customers"], 7)
        self.assertEqual(kpis["quotations"], 2)
        self.assertEqual(kpis["sales_value"], 1000)
        self.assertEqual(kpis["active_projects"], 1)
        self.assertEqual(kpis["pending_activities"], 1)
        india = next(r for r in result["rows"] if r["name"] == "IND")
        self.assertEqual(india["overdue_tasks"], 1)
        self.assertEqual(india["quotation_conversion"], 50.0)
        ksa = next(r for r in result["rows"] if r["name"] == "KSA")
        # no ERP company: unknown, never zero
        self.assertIsNone(ksa["customers"])
        self.assertTrue(ksa["erp_error"])
        ann = next(p for p in result["top_people"] if p["user"] == ANN)
        self.assertEqual((ann["open"], ann["overdue"]), (1, 1))

    def test_a_site_that_cant_answer_is_named_not_counted(self):
        self.site.down = True
        frappe.set_user(DEV)
        result = overview_api.get_overview(division="IND")
        self.assertIsNone(result["kpis"]["customers"])
        self.assertEqual(result["errors"][0]["division"], "India")

    def test_every_report_builds_and_exports(self):
        self.site.add_quotation("Ordered", 1000, self.today, "ERP IND")
        frappe.set_user(DEV)
        keys = [r["key"] for r in overview_api.get_reports()["reports"]]
        self.assertEqual(len(keys), 9)
        for key in keys:
            report = overview_api.get_report(key)
            self.assertTrue(report["columns"], key)
        overview_api.export_report("quotations", "xlsx", division="IND")
        self.assertTrue(frappe.response.filename.endswith(".xlsx"))
        self.assertTrue(
            frappe.db.exists(
                "Activity Log",
                {"subject": ("like", "Exported Company-wise quotations%")},
            )
        )


class TestDivisionSales(DivisionCase):
    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        frappe.db.set_single_value("HD CRM Settings", "dashboard_currency", "INR")
        self.ksa.db_set("exchange_rate", 20)
        self.answer = {
            "people": [
                {
                    "user": ANN,
                    "full_name": "Ann India",
                    "won": 2,
                    "won_value": 5000,
                    "new": 10,
                    "calls": 30,
                    "contacted": 8,
                    "follow_ups_overdue": 1,
                },
                {"user": CARA, "full_name": "Cara Admin", "new": 3},
                {"user": BOB, "full_name": "Bob Saudi", "won": 1, "won_value": 100},
                # on the site, in no hub company: counted nowhere
                {"user": "stranger@example.com", "won": 9, "won_value": 9000},
            ],
        }
        read = patch.object(division_overview, "read_sales", self.read)
        read.start()
        self.addCleanup(read.stop)
        targets = patch.object(
            division_overview, "won_targets", lambda divisions, *a: {"IND": 10000}
        )
        targets.start()
        self.addCleanup(targets.stop)

    def read(self, start, end, fresh):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def test_sales_and_activity_per_company_from_its_members(self):
        frappe.set_user(DEV)
        result = overview_api.get_division_sales()
        rows = {r["name"]: r for r in result["divisions"]}
        india = rows["IND"]
        self.assertEqual((india["won_value"], india["target"]), (5000, 10000))
        self.assertEqual((india["calls"], india["new"], india["won"]), (30, 13, 2))
        self.assertEqual((rows["KSA"]["won"], rows["KSA"]["won_value"]), (1, 100))
        # in the reporting currency, KSA at its rate
        self.assertEqual(result["totals"]["won_value"], 5000 + 100 * 20)
        self.assertEqual(
            [(p["user"], p["division_name"]) for p in result["top_people"]],
            [(ANN, "India"), (BOB, "KSA")],
        )

    def test_a_site_that_cant_answer_is_named_for_every_company(self):
        self.answer = CRMError("The ERP site didn't answer.")
        frappe.set_user(DEV)
        result = overview_api.get_division_sales()
        self.assertTrue(all(r["error"] for r in result["divisions"]))
        self.assertIsNone(result["totals"]["won_value"])

    def test_a_division_admin_sees_their_division_only(self):
        frappe.set_user(CARA)
        result = overview_api.get_division_sales()
        self.assertEqual([r["name"] for r in result["divisions"]], ["IND"])
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_division_sales()


class TestDivisionSalesMoney(DivisionCase):
    """A company's won value is what was invoiced, never the won value typed on the lead."""

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        self.site = FakeERPSales()
        client = patch.object(division_overview, "crm_client", lambda: self.site)
        client.start()
        self.addCleanup(client.stop)
        frappe.cache.delete_keys(division_overview.CACHE_PREFIX)
        self.today = getdate()

    def test_salespeople_are_worth_what_was_invoiced_on_their_leads(self):
        self.site.lead_answers = {
            "get_sales_activity": {
                "people": [{"user": ANN, "won": 1, "won_value": 5000}]
            },
            "get_proposal_money": {
                "invoices": [
                    {"lead_owner": ANN, "amount": 700},
                    {"lead_owner": ANN, "amount": 50},
                    {"lead_owner": CARA, "amount": 20},
                    {"lead_owner": None, "amount": 9},
                ],
                "invoices_total": 4,
            },
        }
        read = division_overview.read_sales(self.today, self.today, 1)
        # Cara did nothing in the period, but her lead was invoiced
        self.assertEqual(
            {p["user"]: p["won_value"] for p in read["people"]}, {ANN: 750, CARA: 20}
        )

    def test_an_older_site_is_named_not_shown_as_zero(self):
        self.site.lead_answers = {
            "get_sales_activity": {"people": []},
            "get_proposal_money": {"totals": {"won_value": 5000}},
        }
        with self.assertRaises(CRMError):
            division_overview.read_sales(self.today, self.today, 1)

    def test_a_period_with_more_invoices_than_are_listed_is_read_in_parts(self):
        def money(from_date, to_date, **_params):
            days = date_diff(to_date, from_date) + 1
            return {
                "invoices": [{"lead_owner": ANN, "amount": 10}] * min(days, 3),
                "invoices_total": days,
            }

        self.site.lead_answers = {"get_proposal_money": money}
        self.assertEqual(
            leads.invoiced_by_owner(self.site, add_days(self.today, -9), self.today),
            {ANN: 100},
        )

    def test_the_dashboard_shows_the_companys_invoices(self):
        self.site.add_invoice(1200, self.today, "ERP IND")
        self.site.add_invoice(300, self.today, "ERP KSA")
        self.site.add_invoice(90, add_days(self.today, -800), "ERP IND")
        frappe.set_user(DEV)
        day = str(self.today)
        card = overview_api.get_division_dashboard("IND", day, day)["card"]
        self.assertEqual(card["invoiced"], 1200)
        self.site.down = True
        frappe.cache.delete_keys(division_overview.CACHE_PREFIX)
        card = overview_api.get_division_dashboard("IND", day, day)["card"]
        self.assertIsNone(card["invoiced"])

    def test_targets_are_the_invoiced_ones_else_older_won_value_ones(self):
        month = self.today.replace(day=1)
        for user, measures in (
            (ANN, {"invoiced": 900, "won_value": 400}),
            (CARA, {"won_value": 100}),
        ):
            doc = frappe.new_doc("HD Sales Target")
            doc.update({"employee": user, "month": month})
            for measure, target in measures.items():
                doc.append(
                    "criteria",
                    {
                        "criterion": measure,
                        "value_type": "Amount",
                        "target_value": target,
                        "measure": measure,
                    },
                )
            doc.flags.ignore_validate = True
            doc.insert(ignore_permissions=True)
        found = division_overview.won_targets(["IND"], self.today, self.today)
        self.assertEqual(found, {"IND": 1000})


class TestDivisionDashboards(DivisionCase):
    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        source = make_crm_source("ERP leads").name
        today = getdate()
        for lead, status, category, employee, lead_source in (
            ("I1", "Lead", "Open", ANN, "Website"),
            ("I2", "Interested", "Open", ANN, "Cold Calling"),
            ("I3", "Converted", "Converted", CARA, "Website"),
            ("I4", "Do Not Contact", "Lost", CARA, "Website"),
        ):
            make_report_lead(
                source,
                lead,
                status,
                category,
                today,
                company="ERP IND",
                employee=employee,
                lead_source=lead_source,
                expected_revenue=100,
            )
        ksa = {"company": "ERP KSA"}
        make_report_lead(source, "K1", "Lead", "Open", today, employee=BOB, **ksa)
        make_report_lead(source, "K2", "Meeting", "", today, employee=BOB, **ksa)
        # out of the period
        make_report_lead(source, "K3", "Lead", "Open", add_days(today, -800), **ksa)
        # another company of the site, which isn't one of the hub's
        make_report_lead(source, "X1", "Lead", "Open", today, company="Elsewhere")

    def test_every_status_per_division(self):
        frappe.set_user(DEV)
        result = overview_api.get_lead_status()
        kpis = result["kpis"]
        self.assertEqual(kpis["total"], 6)
        self.assertEqual((kpis["open"], kpis["converted"], kpis["lost"]), (3, 1, 1))
        # a status the site's mapping leaves out is counted, never dropped
        self.assertEqual(kpis["other"], 1)
        self.assertEqual(kpis["open_value"], 200)
        lead = next(s for s in result["statuses"] if s["status"] == "Lead")
        self.assertEqual(lead["divisions"], {"IND": 1, "KSA": 1})
        self.assertEqual(result["statuses"][-1]["group"], "Other")
        india = next(d for d in result["divisions"] if d["name"] == "IND")
        self.assertEqual(india["conversion_rate"], 25.0)
        ann = next(p for p in result["people"] if p["employee"] == ANN)
        self.assertEqual((ann["name"], ann["total"]), ("Ann India", 2))

    def test_filters_narrow_the_leads_not_the_choices(self):
        frappe.set_user(DEV)
        result = overview_api.get_lead_status(division="IND", lead_source="Website")
        self.assertEqual(result["kpis"]["total"], 3)
        self.assertEqual([d["name"] for d in result["divisions"]], ["IND"])
        self.assertEqual(result["filters"]["lead_sources"], ["Cold Calling", "Website"])
        self.assertEqual(overview_api.get_lead_status(group="Lost")["kpis"]["total"], 1)
        only = overview_api.get_lead_status(status="Lead", employee=BOB)
        self.assertEqual(only["kpis"]["total"], 1)
        self.assertEqual(only["people"][0]["division"], "KSA")

    def test_only_the_divisions_a_manager_may_see(self):
        frappe.set_user(CARA)
        result = overview_api.get_lead_status()
        self.assertEqual([d["name"] for d in result["divisions"]], ["IND"])
        self.assertNotIn(BOB, [p["employee"] for p in result["people"]])
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_lead_status(division="KSA")
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_lead_status()

    def test_a_card_per_division(self):
        project = make_project("Div Card Project", members=[(ANN, "Developer")])
        project.db_set("division", "IND")
        late = make_task(
            project.name, "Div card late", exp_end_date=add_days(getdate(), -2)
        )
        make_assignment("Task", late.name, ANN)
        frappe.set_user(DEV)
        cards = {c["name"]: c for c in overview_api.get_division_cards()["cards"]}
        self.assertEqual(set(cards), {"IND", "KSA"})
        india = cards["IND"]
        self.assertEqual(india["admins"], ["Cara Admin"])
        self.assertEqual((india["people"], india["leads"]), (2, 4))
        self.assertEqual((india["active_projects"], india["overdue_tasks"]), (1, 1))
        self.assertEqual(india["site"]["name"], "ERP leads")
        self.assertEqual(cards["KSA"]["admins"], [])
        # a manager gets only their own division's card
        frappe.set_user(CARA)
        cards = overview_api.get_division_cards()["cards"]
        self.assertEqual([c["name"] for c in cards], ["IND"])

    def test_a_divisions_dashboard(self):
        project = make_project("Div Dash Project", members=[(ANN, "Developer")])
        project.db_set("division", "IND")
        frappe.set_user(CARA)
        dash = overview_api.get_division_dashboard("IND")
        self.assertEqual(dash["card"]["name"], "IND")
        self.assertEqual([p["name"] for p in dash["projects"]], [project.name])
        self.assertEqual(
            dash["lead_groups"],
            {"Open": 2, "Won": 0, "Converted": 1, "Lost": 1, "Other": 0},
        )
        ann = next(p for p in dash["people"] if p["user"] == ANN)
        self.assertEqual((ann["role"], ann["leads"]), (divisions.EMPLOYEE, 2))
        cara = next(p for p in dash["people"] if p["user"] == CARA)
        self.assertEqual(cara["won_leads"], 1)
        with self.assertRaises(frappe.PermissionError):
            overview_api.get_division_dashboard("KSA")


class TestDivisionSalesRoles(DivisionCase):
    """Every member gets their company on the ERP site (a User Permission on Company), and
    Division Admins and Division Sales Users their sales role there, whose lead rules decide
    which of the company's leads they see: a Sales Manager every one, a Sales User their
    own. Ann is a Sales Manager on the site, Cara (India's Division Admin) a Sales User
    there and Bob has no user there."""

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        self.erp = FakeCRM(
            users=[
                {
                    "name": ANN,
                    "roles": [{"role": "Sales Manager"}, {"role": "Blogger"}],
                },
                {"name": CARA, "roles": [{"role": "Sales User"}]},
            ]
        )
        client = patch.object(CRMClient, "from_settings", lambda *a, **k: self.erp)
        client.start()
        self.addCleanup(client.stop)

    def roles(self, user):
        return {r["role"] for r in self.erp.users[user]["roles"]}

    def set_india_members(self, *members):
        return divisions_api.set_members(
            "IND", [{"user": u, "role": r} for u, r in members]
        )

    def test_a_new_erp_company_gives_every_member_its_company(self):
        result = divisions_api.save_division({"erp_company": "ERP India"}, "IND")
        self.assertEqual(result["erp_problems"], [])
        self.assertEqual(self.roles(CARA), {"Sales User", "Sales Manager"})
        self.assertEqual(self.roles(ANN), {"Sales Manager", "Blogger"}, "an employee")
        self.assertEqual(
            sorted(self.erp.company_calls),
            [
                (ANN, "-ERP IND"),
                (ANN, "ERP India"),
                (CARA, "-ERP IND"),
                (CARA, "ERP India"),
            ],
        )

    def test_a_division_sales_user_keeps_only_their_own_leads(self):
        result = self.set_india_members(
            (ANN, divisions.DIVISION_SALES_USER), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertEqual(result["erp_problems"], [])
        # Sales Manager would show her every lead; her other roles stay
        self.assertEqual(self.roles(ANN), {"Sales User", "Blogger"})
        self.assertEqual(
            self.erp.role_calls[:2], [(ANN, "-Sales Manager"), (ANN, "Sales User")]
        )

    def test_every_save_sets_whoever_isnt_right_on_the_site_yet(self):
        # Cara isn't a Sales Manager on the site yet: the save fixes her
        self.set_india_members(
            (ANN, divisions.EMPLOYEE), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertEqual(self.erp.role_calls, [(CARA, "Sales Manager")])
        # already right there: nothing is written again
        self.set_india_members(
            (ANN, divisions.EMPLOYEE), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertEqual(self.erp.role_calls, [(CARA, "Sales Manager")])

    def test_who_leaves_their_only_company_loses_it_and_the_sales_roles(self):
        result = self.set_india_members((CARA, divisions.DIVISION_ADMIN))
        self.assertEqual(result["erp_problems"], [])
        self.assertIn((ANN, "-ERP IND"), self.erp.company_calls)
        # with no User Permission on Company left the site would show her every company
        self.assertEqual(self.roles(ANN), {"Blogger"})

    def test_a_division_admin_moved_to_employee_keeps_the_company_not_sales_manager(
        self,
    ):
        self.set_india_members(
            (ANN, divisions.EMPLOYEE), (CARA, divisions.DIVISION_ADMIN)
        )
        self.set_india_members((ANN, divisions.EMPLOYEE), (CARA, divisions.EMPLOYEE))
        self.assertNotIn((CARA, "-ERP IND"), self.erp.company_calls)
        self.assertEqual(self.roles(CARA), {"Sales User"})

    def test_who_is_still_in_another_company_keeps_what_that_one_gives(self):
        self.ksa.append("members", {"user": CARA, "role": divisions.DIVISION_ADMIN})
        self.ksa.save(ignore_permissions=True)
        self.erp.users[CARA]["roles"] = [{"role": "Sales Manager"}]
        self.set_india_members((ANN, divisions.EMPLOYEE))
        self.assertIn((CARA, "-ERP IND"), self.erp.company_calls)
        self.assertNotIn((CARA, "-ERP KSA"), self.erp.company_calls)
        self.assertEqual(self.roles(CARA), {"Sales Manager"})

    def test_a_new_erp_company_takes_the_old_one_away(self):
        divisions_api.save_division({"erp_company": "ERP India"}, "IND")
        self.assertIn((ANN, "-ERP IND"), self.erp.company_calls)
        self.assertIn((CARA, "-ERP IND"), self.erp.company_calls)
        self.assertIn("Sales Manager", self.roles(CARA), "still India's admin")

    def test_deleting_a_company_takes_it_away_on_the_site(self):
        result = divisions_api.delete_division("KSA")
        self.assertEqual(result["erp_problems"], [])
        self.assertIn((BOB, "-ERP KSA"), self.erp.company_calls)

    def test_what_the_site_cant_do_is_reported_per_person(self):
        self.erp.users[ANN]["roles"].append({"role": "System Manager"})
        result = self.set_india_members(
            (ANN, divisions.DIVISION_SALES_USER),
            (BOB, divisions.DIVISION_SALES_USER),
            (CARA, divisions.DIVISION_ADMIN),
        )
        problems = result["erp_problems"]
        self.assertEqual(len(problems), 2)
        self.assertIn("System Manager on the ERP site", problems[0])
        self.assertIn("Bob Saudi has no enabled user on the ERP site", problems[1])
        self.assertEqual(frappe.db.count("HD Division Member", {"parent": "IND"}), 3)

    def test_without_an_erp_company_nothing_is_sent(self):
        self.india.db_set("erp_company", None)
        result = self.set_india_members((ANN, divisions.DIVISION_SALES_USER))
        self.assertEqual(result["erp_problems"], [])
        self.assertEqual((self.erp.role_calls, self.erp.company_calls), ([], []))

    def test_the_two_roles_open_the_leads_page_in_their_division(self):
        make_team("Leads Only Team", [])
        enable_leads(teams=("Leads Only Team",))
        self.assertFalse(leads.can_use_leads(ANN), "an employee outside the team")
        self.set_india_members(
            (ANN, divisions.DIVISION_SALES_USER), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertTrue(leads.can_use_leads(ANN))
        self.assertTrue(leads.can_use_leads(CARA))
        self.assertFalse(leads.can_use_leads(BOB), "a Sales Executive in KSA")

    def test_the_two_roles_get_the_sales_screens_as_manager_or_salesperson(self):
        self.set_india_members(
            (ANN, divisions.DIVISION_SALES_USER), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertTrue(content_team.is_sales_employee(ANN))
        self.assertTrue(content_team.is_sales_employee(CARA))
        self.assertFalse(content_team.is_sales_employee(DEV), "a Super Admin")
        # neither is a BD, so the sales user's lists hold their own and allocated leads (the
        # ERP site's Sales User rule); the team's figures stay the admin's
        self.assertFalse(content_team.is_sales_bd_role(ANN))
        self.assertFalse(content_team.is_sales_bd_role(CARA))
        self.assertTrue(divisions.is_division_sales_user(ANN))
        self.assertFalse(divisions.is_division_sales_user(CARA))
        self.assertFalse(divisions.is_division_sales_user(DEV), "a Super Admin")
        frappe.set_user(ANN)
        self.assertRaises(frappe.PermissionError, leads_api.refuse_team)
        frappe.set_user(CARA)
        leads_api.refuse_team()
        frappe.set_user("Administrator")
        self.assertEqual(divisions.scoreboard_people(ANN), {ANN})
        self.assertEqual(divisions.scoreboard_people(CARA), {ANN, CARA})
        self.assertIsNone(divisions.scoreboard_people(DEV))
        # everyone in a division sees their division's people only (TBO Smart isolation)
        self.assertIn(BOB, divisions.scoreboard_people(BOB), "KSA's Sales Executive")
        self.assertNotIn(
            ANN, divisions.scoreboard_people(BOB), "India's people stay out"
        )

    def test_the_two_roles_get_the_sales_area_of_the_sidebar(self):
        self.assertFalse(content_team.in_sales(ANN), "before they are given a role")
        self.set_india_members(
            (ANN, divisions.DIVISION_SALES_USER), (CARA, divisions.DIVISION_ADMIN)
        )
        self.assertTrue(content_team.in_sales(ANN))
        self.assertTrue(content_team.in_sales(CARA))

    def test_a_division_admin_sets_up_lead_departments_on_their_divisions_site(self):
        from helpdesk.api import lead_bank as lead_bank_api
        from helpdesk.api import leads as leads_api

        enable_leads()
        self.set_india_members((CARA, divisions.DIVISION_ADMIN))
        self.erp.lead_answers.update(
            save_lead_department={"name": "KSA"}, save_referral_settings={"ok": True}
        )
        frappe.set_user(CARA)
        leads_api.save_lead_department({"department_name": "KSA", "members": [CARA]})
        lead_bank_api.save_referral_settings({"regions": [], "cap": 0})
        # sent to the ERP site as Cara, who is a Sales Manager there: the site decides
        sent = [(name, kw["acting_user"]) for name, _, kw in self.erp.lead_calls]
        self.assertEqual(
            sent, [("save_lead_department", CARA), ("save_referral_settings", CARA)]
        )
        self.assertIn("Sales Manager", self.roles(CARA))


class TestDivisionAgents(DivisionCase):
    """A division's admins see its agents and bring people into it (docs/companies.md,
    "Agents of a division"): Cara runs India, Ann works in it, Bob in KSA."""

    NEW = "new.division.agent@example.com"

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        frappe.db.delete("User Invitation", {"email": self.NEW})
        frappe.set_user(CARA)

    def test_an_admin_sees_only_their_divisions_agents(self):
        agents = divisions_api.get_division_agents("IND")
        self.assertEqual(
            {a["user"]: a["role"] for a in agents["agents"]},
            {ANN: divisions.EMPLOYEE, CARA: divisions.DIVISION_ADMIN},
        )
        self.assertNotIn(divisions.GROUP_ADMIN, agents["roles"])
        with self.assertRaises(frappe.PermissionError):
            divisions_api.get_division_agents("KSA")

    def test_an_agent_already_here_joins_now_without_an_invite(self):
        result = divisions_api.invite_to_division(
            "IND", BOB, divisions.DIVISION_SALES_USER
        )
        self.assertEqual(result["added"], [BOB])
        self.assertEqual(
            divisions.memberships(BOB),
            {"IND": divisions.DIVISION_SALES_USER, "KSA": divisions.SALES_EXECUTIVE},
        )
        self.assertFalse(frappe.db.exists("User Invitation", {"email": BOB}))
        again = divisions_api.invite_to_division("IND", BOB, divisions.EMPLOYEE)
        self.assertEqual(again["already_member"], [BOB])

    def test_someone_new_is_invited_as_an_agent_and_joins_on_accepting(self):
        result = divisions_api.invite_to_division(
            "IND", self.NEW, divisions.DIVISION_SALES_USER
        )
        self.assertEqual(result["invited"], [self.NEW])
        invitation = frappe.get_doc("User Invitation", {"email": self.NEW})
        self.assertEqual([r.role for r in invitation.roles], ["Agent"])
        # the company rule named is given as its ready-made company role
        self.assertEqual(
            (invitation.division, invitation.division_role),
            ("IND", company_role_named("IND", "Sales User")),
        )
        pending = divisions_api.get_division_agents("IND")["invites"]
        self.assertEqual([i["email"] for i in pending], [self.NEW])
        again = divisions_api.invite_to_division("IND", self.NEW, divisions.EMPLOYEE)
        self.assertEqual(again["already_invited"], [self.NEW])

        frappe.set_user("Administrator")
        invitation.accept(ignore_permissions=True)
        self.assertTrue(frappe.db.get_value("HD Agent", self.NEW, "is_active"))
        self.assertEqual(
            divisions.memberships(self.NEW), {"IND": divisions.DIVISION_SALES_USER}
        )

    def test_an_admin_cant_give_group_admin_or_bring_people_elsewhere(self):
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a role"):
            divisions_api.invite_to_division("IND", self.NEW, divisions.GROUP_ADMIN)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.invite_to_division("KSA", self.NEW, divisions.EMPLOYEE)
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.invite_to_division("IND", self.NEW, divisions.EMPLOYEE)

    def test_a_division_invite_can_be_cancelled_by_its_admins_only(self):
        divisions_api.invite_to_division("IND", self.NEW, divisions.EMPLOYEE)
        name = frappe.db.get_value("User Invitation", {"email": self.NEW})
        frappe.set_user(BOB)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.cancel_division_invite("IND", name)
        frappe.set_user(CARA)
        divisions_api.cancel_division_invite("IND", name)
        self.assertEqual(
            frappe.db.get_value("User Invitation", name, "status"), "Cancelled"
        )

    def test_a_plain_invite_still_needs_an_inviting_role(self):
        invitation = frappe.get_doc(
            doctype="User Invitation",
            email=self.NEW,
            roles=[{"role": "Agent"}],
            app_name="helpdesk",
            redirect_to_path="/helpdesk",
            division="IND",
            division_role=divisions.EMPLOYEE,
        )
        # no division_invite flag: Cara holds no inviting role of her own
        with self.assertRaisesRegex(frappe.ValidationError, "not an allowed role"):
            invitation.insert(ignore_permissions=True)


class TestCompanyOnTheERPSiteCalls(DivisionCase):
    """The person's active company goes with TBO Smart's lead and report calls as
    `erp_company`, so the ERP site answers for that company only."""

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        self.erp = FakeCRM()
        client = patch.object(CRMClient, "from_settings", lambda *a, **k: self.erp)
        client.start()
        self.addCleanup(client.stop)

    def sent(self):
        return self.erp.lead_calls[-1][2]

    def test_lead_and_report_calls_carry_the_active_company(self):
        frappe.set_user(CARA)
        leads.call("get_overview")
        self.assertEqual(self.sent()["erp_company"], "ERP IND")
        leads.call("get_finance_report", api="tbo_smart.api.hub_reports")
        self.assertEqual(self.sent()["erp_company"], "ERP IND")

    def test_other_apis_and_all_companies_send_none(self):
        frappe.set_user(CARA)
        leads.call("get_proposal", api="tbo_smart.api.hub_proposals")
        self.assertNotIn("erp_company", self.sent())
        frappe.set_user("Administrator")
        leads.call("get_overview")
        self.assertNotIn("erp_company", self.sent(), "All companies")

    def test_a_caller_naming_the_company_keeps_it_none_included(self):
        frappe.set_user(CARA)
        leads.call("create_lead", erp_company="ERP KSA")
        self.assertEqual(self.sent()["erp_company"], "ERP KSA")
        leads.call("create_lead", erp_company=None)
        self.assertNotIn("erp_company", self.sent())


class TestCompanySettingsReachItsPeople(DivisionCase):
    """A company's time zone and language become its people's, unless they chose their
    own; its rate to the reporting currency can come from the ERP site each day."""

    def setUp(self):
        super().setUp()
        self.make_india_and_ksa()
        system = frappe.utils.get_system_timezone()
        frappe.db.set_value("User", ANN, {"time_zone": system, "language": "en"})
        frappe.db.set_value("User", CARA, "time_zone", "Europe/London")

    def zone(self, user):
        return frappe.db.get_value("User", user, "time_zone")

    def test_people_on_the_default_take_the_companys_time_zone_and_language(self):
        self.india.update({"time_zone": "Asia/Dubai", "language": "ar"})
        self.india.save(ignore_permissions=True)
        self.assertEqual(self.zone(ANN), "Asia/Dubai")
        self.assertEqual(frappe.db.get_value("User", ANN, "language"), "ar")
        self.assertEqual(self.zone(CARA), "Europe/London", "her own choice")
        # following the company: a new time zone reaches her too
        self.india.time_zone = "Asia/Riyadh"
        self.india.save(ignore_permissions=True)
        self.assertEqual(self.zone(ANN), "Asia/Riyadh")
        self.assertEqual(self.zone(CARA), "Europe/London")

    def rates(self, answer):
        frappe.db.set_single_value("HD CRM Settings", "dashboard_currency", "INR")
        erp = FakeCRM()
        erp.lead_answers["get_exchange_rate"] = answer
        with patch.object(CRMClient, "from_settings", lambda *a, **k: erp):
            from helpdesk.helpdesk.doctype.hd_division.hd_division import (
                update_exchange_rates,
            )

            update_exchange_rates()
        return erp

    def test_the_rate_comes_from_the_erp_site_each_day(self):
        erp = self.rates(22.15)
        self.assertEqual(
            frappe.db.get_value("HD Division", "KSA", "exchange_rate"), 22.15
        )
        self.assertEqual(frappe.db.get_value("HD Division", "IND", "exchange_rate"), 1)
        self.assertEqual(
            [p for name, _, p in erp.lead_calls if name == "get_exchange_rate"],
            [{"from_currency": "SAR", "to_currency": "INR"}],
            "only SAR: INR is the reporting currency",
        )

    def test_a_typed_rate_stays_and_a_missing_one_changes_nothing(self):
        self.ksa.db_set("exchange_rate", 21)
        self.rates(0)
        self.assertEqual(frappe.db.get_value("HD Division", "KSA", "exchange_rate"), 21)
        self.ksa.db_set("rate_from_erp", 0)
        self.rates(25)
        self.assertEqual(frappe.db.get_value("HD Division", "KSA", "exchange_rate"), 21)
