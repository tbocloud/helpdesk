"""Company isolation end to end (docs/companies.md, "Who sees what"): what each person of
India and KSA sees and may do, through the hub's own APIs."""

from unittest.mock import patch

import frappe
from frappe.utils import nowdate

from helpdesk import divisions
from helpdesk.api import auth
from helpdesk.api import company_roles as roles_api
from helpdesk.api import divisions as divisions_api
from helpdesk.api import hr_report
from helpdesk.api import leads as leads_api
from helpdesk.api import proposals, sales_dashboard, work
from helpdesk.content_team import SALES_EMPLOYEE_ROLE
from helpdesk.integrations.crm import leads
from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.test_utils import (
    FakeCRM,
    company_role_named,
    enable_leads,
    give_company_role,
    make_assignment,
    make_division,
    make_done_task,
    make_hr_data,
    make_meeting,
    make_project,
    make_task,
    make_tasky_user,
    make_ticket,
    make_timesheet,
)
from helpdesk.tests.test_divisions import ANN, BOB, CARA, DEV, DivisionCase

MIA = "mia.division@example.com"  # India Company Manager
KIM = "kim.division@example.com"  # KSA Company Manager
PAT = "pat.division@example.com"  # an Employee in both companies


class IsolationCase(DivisionCase):
    """India: Cara (Company Admin), Mia (Company Manager), Ann and Pat (Employees).
    KSA: Kim (Company Manager), Bob and Pat (Employees). Dev is a Super Admin. A project
    of each company, and one of none."""

    def setUp(self):
        super().setUp()
        make_tasky_user(MIA, "Mia India")
        make_tasky_user(KIM, "Kim Saudi")
        make_tasky_user(PAT, "Pat Both")
        # everyone has a user on the ERP site, so each gets their companies there
        self.erp = FakeCRM(users=[{"name": u} for u in (ANN, BOB, CARA, MIA, KIM, PAT)])
        client = patch.object(CRMClient, "from_settings", lambda *a, **k: self.erp)
        client.start()
        self.addCleanup(client.stop)
        self.india = make_division(
            "IND",
            "India",
            members=[
                (ANN, divisions.EMPLOYEE),
                (CARA, divisions.DIVISION_ADMIN),
                (MIA, divisions.DIVISION_MANAGER),
                (PAT, divisions.EMPLOYEE),
            ],
        )
        self.ksa = make_division(
            "KSA",
            "KSA",
            members=[
                (BOB, divisions.EMPLOYEE),
                (KIM, divisions.DIVISION_MANAGER),
                (PAT, divisions.EMPLOYEE),
            ],
            country="Saudi Arabia",
            currency="SAR",
        )
        self.p_india = self.project("Iso India", "IND", [ANN, PAT])
        self.p_ksa = self.project("Iso KSA", "KSA", [BOB, PAT])
        self.p_none = self.project("Iso None", None, [ANN, BOB])
        self.t_india = make_task(self.p_india, "Iso India task")
        self.t_ksa = make_task(self.p_ksa, "Iso KSA task")
        make_assignment("Task", self.t_india.name, ANN)
        make_assignment("Task", self.t_ksa.name, BOB)

    @staticmethod
    def project(name: str, division: str | None, people: list[str]) -> str:
        doc = make_project(name, members=[(u, "Developer") for u in people])
        doc.db_set("division", division)
        return doc.name

    def projects_of(self, user: str) -> set:
        frappe.set_user(user)
        mine = {self.p_india, self.p_ksa, self.p_none}
        return set(frappe.get_list("Project", pluck="name")) & mine

    def tasks_of(self, user: str) -> set:
        frappe.set_user(user)
        mine = {self.t_india.name, self.t_ksa.name}
        return set(frappe.get_list("Task", pluck="name")) & mine


class TestProjectsAndTasks(IsolationCase):
    def test_each_person_lists_only_their_companies_projects(self):
        self.assertEqual(self.projects_of(ANN), {self.p_india, self.p_none})
        self.assertEqual(self.projects_of(BOB), {self.p_ksa, self.p_none})
        self.assertEqual(self.projects_of(PAT), {self.p_india, self.p_ksa})
        self.assertEqual(self.projects_of(DEV), {self.p_india, self.p_ksa, self.p_none})

    def test_a_manager_reads_every_project_of_their_company_only(self):
        self.assertIn(self.p_india, self.projects_of(MIA))
        self.assertNotIn(self.p_ksa, self.projects_of(MIA))
        self.assertIn(self.p_ksa, self.projects_of(KIM))
        self.assertNotIn(self.p_india, self.projects_of(KIM))

    def test_another_companys_project_and_task_cant_be_opened(self):
        frappe.set_user(ANN)
        self.assertFalse(frappe.has_permission("Project", "read", self.p_ksa))
        self.assertFalse(frappe.has_permission("Task", "read", self.t_ksa.name))
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc("Task", self.t_ksa.name).check_permission("read")
        frappe.set_user(BOB)
        self.assertFalse(frappe.has_permission("Project", "read", self.p_india))
        self.assertFalse(frappe.has_permission("Task", "write", self.t_india.name))

    def test_tasks_follow_their_projects_company(self):
        self.assertEqual(self.tasks_of(ANN), {self.t_india.name})
        self.assertEqual(self.tasks_of(BOB), {self.t_ksa.name})
        self.assertEqual(self.tasks_of(MIA), {self.t_india.name})
        self.assertEqual(self.tasks_of(KIM), {self.t_ksa.name})

    def test_work_goes_only_to_the_companys_people(self):
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a member"):
            make_assignment("Task", self.t_india.name, BOB)
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a member"):
            make_assignment("Task", self.t_ksa.name, ANN)
        # someone in both companies takes work in either
        make_assignment("Task", self.t_ksa.name, PAT)

    def test_a_project_stays_in_its_company(self):
        frappe.set_user(ANN)
        doc = frappe.get_doc(
            {"doctype": "Project", "project_name": "Iso Wrong", "division": "KSA"}
        )
        with self.assertRaises(frappe.PermissionError):
            doc.insert(ignore_permissions=True)

    def test_a_paused_company_hides_its_work_from_its_people(self):
        self.ksa.db_set("status", "Inactive")
        frappe.clear_cache()
        self.assertNotIn(self.p_ksa, self.projects_of(BOB))
        self.assertIn(self.p_ksa, self.projects_of(DEV))


class TestTeamViews(IsolationCase):
    def team_of(self, user: str) -> set:
        frappe.set_user(user)
        return {p["user"] for p in work.get_team_workload()["people"]}

    def test_a_manager_sees_their_companys_people_only(self):
        india = self.team_of(MIA)
        self.assertTrue({ANN, CARA, PAT} <= india)
        self.assertFalse({BOB, KIM} & india)
        ksa = self.team_of(KIM)
        self.assertTrue({BOB, PAT} <= ksa)
        self.assertFalse({ANN, CARA, MIA} & ksa)

    def test_an_employee_has_no_team_view(self):
        frappe.set_user(BOB)
        with self.assertRaises(frappe.PermissionError):
            work.get_team_workload()

    def test_team_scope_follows_the_switched_company(self):
        divisions.set_active_division("KSA", DEV)
        self.assertEqual(divisions.team_scope(DEV), {BOB, KIM, PAT, DEV})
        divisions.set_active_division(None, DEV)
        self.assertIsNone(divisions.team_scope(DEV), "All companies: everyone")


class TestCompanySetupStaysWithItsManagers(IsolationCase):
    def test_a_company_admin_opens_and_changes_their_company_only(self):
        frappe.set_user(CARA)
        self.assertEqual(divisions_api.get_division("IND")["division"]["name"], "IND")
        for call in (
            lambda: divisions_api.get_division("KSA"),
            lambda: divisions_api.save_division({"division_name": "X"}, "KSA"),
            lambda: divisions_api.set_members("KSA", []),
            lambda: divisions_api.get_division_agents("KSA"),
            lambda: divisions_api.get_audit_log("KSA"),
            lambda: divisions_api.get_audit_log(),
        ):
            with self.assertRaises(frappe.PermissionError):
                call()

    def test_employees_cant_open_any_company_setup(self):
        frappe.set_user(ANN)
        with self.assertRaises(frappe.PermissionError):
            divisions_api.get_division("IND")
        with self.assertRaises(frappe.PermissionError):
            roles_api.get_roles("IND")

    def test_a_company_super_admin_manages_their_companys_roles_only(self):
        give_company_role("IND", CARA, "Company Super Admin")
        frappe.set_user(CARA)
        self.assertEqual(
            [c["name"] for c in roles_api.get_roles()["companies"]], ["IND"]
        )
        with self.assertRaises(frappe.PermissionError):
            roles_api.save_role("KSA", "Spy", {})
        with self.assertRaises(frappe.PermissionError):
            roles_api.delete_role(company_role_named("KSA", "Employee"))

    def test_people_cant_be_given_another_companys_role(self):
        with self.assertRaises(frappe.ValidationError):
            divisions_api.set_members(
                "IND",
                [{"user": ANN, "company_role": company_role_named("KSA", "Employee")}],
            )


class TestWhatTheAppIsTold(IsolationCase):
    def test_each_person_is_told_only_their_companies(self):
        for user, expected in (
            (ANN, {"IND"}),
            (BOB, {"KSA"}),
            (PAT, {"IND", "KSA"}),
            (DEV, {"IND", "KSA"}),
        ):
            frappe.set_user(user)
            self.assertEqual(
                {d["code"] for d in divisions.mobile_divisions()["divisions"]},
                expected,
                user,
            )

    def test_people_in_two_companies_switch_those_in_one_dont(self):
        self.assertTrue(divisions.can_switch_division(PAT))
        self.assertFalse(divisions.can_switch_division(ANN))
        self.assertTrue(divisions.can_switch_division(DEV))
        with self.assertRaises(frappe.PermissionError):
            divisions.set_active_division("KSA", ANN)

    def test_overview_and_reports_only_for_the_companys_managers(self):
        self.assertEqual(divisions.overview_divisions(MIA), ["IND"])
        self.assertEqual(divisions.overview_divisions(KIM), ["KSA"])
        self.assertEqual(divisions.overview_divisions(ANN), [])
        self.assertEqual(sorted(divisions.overview_divisions(DEV)), ["IND", "KSA"])

    def test_the_app_gets_the_active_companys_role(self):
        frappe.set_user(BOB)
        user = auth.get_user()
        self.assertEqual(
            {d["name"] for d in user["divisions"]}, {"KSA"}, "only Bob's company"
        )
        self.assertIn("projects", user["company_permissions"])
        self.assertFalse(user["can_manage_company_roles"])


class TestHrShowsTheCompanysEmployees(IsolationCase):
    def setUp(self):
        super().setUp()
        enable_leads()
        for project, task, user in (
            (self.p_india, "HR India", ANN),
            (self.p_ksa, "HR KSA", BOB),
        ):
            make_done_task(project, task, user, nowdate(), due=nowdate())
        frappe.set_user(DEV)

    def report(self) -> dict:
        return hr_report.get_report(nowdate()[:7])

    def test_the_report_is_the_active_companys(self):
        self.erp.lead_answers["get_hr_data"] = lambda erp_company=None, **_: (
            make_hr_data(ANN if erp_company == "ERP IND" else BOB, "", 1000, 1000)
        )
        divisions.set_active_division("IND", DEV)
        report = self.report()
        self.assertEqual([p["user"] for p in report["people"]], [ANN])
        self.assertEqual(report["summary"]["employees"], 1)
        projects = {p["project"] for p in report["projects"]}
        self.assertIn(self.p_india, projects)
        self.assertNotIn(self.p_ksa, projects, "work of another company's people")
        divisions.set_active_division("KSA", DEV)
        self.assertEqual([p["user"] for p in self.report()["people"]], [BOB])

    def test_without_the_erp_site_it_lists_the_companys_members(self):
        self.erp.lead_answers["get_hr_data"] = CRMError("x", 500, "down")
        divisions.set_active_division("IND", DEV)
        people = {p["user"] for p in self.report()["people"]}
        self.assertIn(ANN, people)
        self.assertNotIn(BOB, people)
        divisions.set_active_division(None, DEV)
        self.assertTrue({ANN, BOB} <= {p["user"] for p in self.report()["people"]})


class TestSalespersonPickers(IsolationCase):
    """The ERP site's owners are every company's; the pickers offer the active one's sales
    team only."""

    def setUp(self):
        super().setUp()
        enable_leads()
        # Mia is in India but not in sales
        for user in (ANN, BOB):
            frappe.get_doc("User", user).add_roles("Sales User", SALES_EMPLOYEE_ROLE)
        self.everyone = [ANN, BOB, MIA]
        self.erp.lead_answers["get_options"] = {
            "stages": [],
            "owners": [{"email": u, "full_name": u} for u in self.everyone],
        }
        frappe.set_user(DEV)

    def test_the_owner_picker_follows_the_company(self):
        def offered() -> list[str]:
            return [p["email"] for p in leads_api.get_options(fresh=1)["salespeople"]]

        divisions.set_active_division("IND", DEV)
        self.assertEqual(offered(), [ANN])
        divisions.set_active_division("KSA", DEV)
        self.assertEqual(offered(), [BOB])
        divisions.set_active_division(None, DEV)
        self.assertEqual(offered(), [ANN, BOB])
        owners = leads_api.get_options(fresh=1)["owners"]
        self.assertEqual([o["email"] for o in owners], self.everyone)

    def test_the_dashboard_offers_the_company_but_counts_all_its_revenue(self):
        rows = [{"user": u, "full_name": u} for u in (ANN, BOB)]
        self.erp.lead_answers.update(
            get_overview={"totals": {}, "people": rows, "by_owner": []},
            get_proposal_money={
                "available": True,
                "invoices": [
                    {"lead_owner": ANN, "amount": 100},
                    {"lead_owner": BOB, "amount": 40},
                ],
                "invoices_total": 2,
            },
        )
        divisions.set_active_division("IND", DEV)
        page = sales_dashboard.get_team_dashboard(period="month", fresh=1)
        self.assertEqual([p["user"] for p in page["overview"]["people"]], [ANN])
        self.assertEqual(
            [(r["user"], r["invoiced"]) for r in page["revenue"]],
            [(ANN, 100), (BOB, 40)],
        )


class TestTheSalesDashboardPicker(IsolationCase):
    """The ERP site's Sales Users are every company's; the picker offers the active one's."""

    def setUp(self):
        super().setUp()
        enable_leads()
        for user in (ANN, BOB):
            frappe.get_doc("User", user).add_roles(SALES_EMPLOYEE_ROLE)
        self.rows = [{"user": u, "full_name": u} for u in (ANN, BOB)]
        self.erp.lead_answers.update(
            get_overview={"totals": {}, "people": self.rows, "by_owner": []},
            get_lead_intake={"days": [], "people": self.rows},
        )
        frappe.set_user(DEV)

    def offered(self, company: str | None, part: str = "sales_users", **params) -> list:
        divisions.set_active_division(company, DEV)
        page = sales_dashboard.get_team_dashboard(fresh=1, **params)
        rows = page["overview"]["people"] if part == "overview" else page[part]
        return [r["user"] for r in rows]

    def test_it_follows_the_active_company(self):
        self.assertEqual(self.offered("IND"), [ANN])
        self.assertEqual(self.offered("KSA"), [BOB])
        self.assertEqual(self.offered(None), [ANN, BOB])

    def test_someone_already_picked_stays(self):
        self.assertEqual(self.offered("IND", owner=BOB), [ANN, BOB])

    def test_the_fallback_follows_it_too(self):
        self.assertEqual(self.offered("IND", part="overview"), [ANN])


class TestTheERPSiteGetsTheCompany(IsolationCase):
    def test_each_persons_lead_calls_carry_their_company(self):
        self.assertEqual(
            leads.with_company(leads.API, ANN, {}), {"erp_company": "ERP IND"}
        )
        self.assertEqual(
            leads.with_company(leads.API, BOB, {}), {"erp_company": "ERP KSA"}
        )
        divisions.set_active_division("KSA", DEV)
        self.assertEqual(
            leads.with_company(leads.API, DEV, {}), {"erp_company": "ERP KSA"}
        )
        divisions.set_active_division(None, DEV)
        self.assertEqual(leads.with_company(leads.API, DEV, {}), {})

    def test_hr_calls_carry_the_company_too(self):
        self.assertEqual(
            leads.with_company("tbo_smart.api.hub_hr", ANN, {}),
            {"erp_company": "ERP IND"},
        )

    def test_someone_in_two_companies_switches_whose_leads_they_get(self):
        # they start in their first company and switch to the other; their projects
        # stay those of both
        self.assertEqual(
            leads.with_company(leads.API, PAT, {}), {"erp_company": "ERP IND"}
        )
        divisions.set_active_division("KSA", PAT)
        self.assertEqual(
            leads.with_company(leads.API, PAT, {}), {"erp_company": "ERP KSA"}
        )
        self.assertEqual(divisions.team_scope(PAT), {BOB, KIM, PAT})
        self.assertEqual(self.projects_of(PAT), {self.p_india, self.p_ksa})

    def test_every_member_gets_only_their_companies_on_the_site(self):
        for company in ("IND", "KSA"):
            doc = frappe.get_doc(divisions.DIVISION, company)
            divisions_api.set_members(
                company,
                [{"user": m.user, "company_role": m.company_role} for m in doc.members],
            )
        given = set(self.erp.company_calls)
        self.assertIn((ANN, "ERP IND"), given)
        self.assertIn((BOB, "ERP KSA"), given)
        self.assertNotIn((ANN, "ERP KSA"), given)
        self.assertNotIn((BOB, "ERP IND"), given)
        self.assertTrue({(PAT, "ERP IND"), (PAT, "ERP KSA")} <= given)

    def test_proposals_find_projects_of_the_company_worked_in(self):
        frappe.set_user(ANN)
        self.assertEqual(proposals.this_division(), {"division": "IND"})
        frappe.set_user(BOB)
        self.assertEqual(proposals.this_division(), {"division": "KSA"})


class TestARecordsCompany(IsolationCase):
    """A record's company: its project's, else that of whoever it is given to, else of
    whoever made it (docs/companies.md, "A record's company")."""

    @staticmethod
    def listed(doctype: str, user: str) -> set:
        frappe.set_user(user)
        return set(frappe.get_list(doctype, pluck="name"))

    @staticmethod
    def company(doctype: str, name: str) -> str | None:
        return frappe.db.get_value(doctype, name, "division")

    def test_a_task_takes_its_projects_company(self):
        self.assertEqual(self.company("Task", self.t_india.name), "IND")
        self.assertEqual(self.company("Task", self.t_ksa.name), "KSA")

    def test_a_projects_tasks_move_with_it(self):
        project = make_project("Iso Moving")
        task = make_task(project.name, "Iso moving task")
        project.reload()
        project.division = "KSA"
        project.save(ignore_permissions=True)
        self.assertEqual(self.company("Task", task.name), "KSA")

    def test_a_task_outside_a_project_takes_its_assignees_company(self):
        frappe.set_user(ANN)
        task = make_task(None, "Iso loose task")
        self.assertEqual(task.division, "IND")
        frappe.set_user("Administrator")
        make_assignment("Task", task.name, BOB)
        self.assertEqual(self.company("Task", task.name), "KSA")
        # its maker still sees it; the other company's manager doesn't
        self.assertIn(task.name, self.listed("Task", ANN))
        self.assertIn(task.name, self.listed("Task", BOB))
        self.assertNotIn(task.name, self.listed("Task", MIA))

    def test_a_task_stays_when_its_assignee_is_in_its_company(self):
        frappe.set_user(ANN)
        task = make_task(None, "Iso loose shared task")
        make_assignment("Task", task.name, PAT)
        self.assertEqual(self.company("Task", task.name), "IND")

    def test_someone_in_two_companies_gets_work_in_the_makers_company(self):
        divisions.set_active_division("KSA", DEV)
        frappe.set_user(DEV)
        task = make_task(None, "Iso two company task")
        make_assignment("Task", task.name, PAT)
        # not Pat's first company (India): the one Dev works in
        self.assertEqual(self.company("Task", task.name), "KSA")

    def test_a_ticket_takes_its_agents_company(self):
        frappe.set_user(BOB)
        ticket = make_ticket("Iso KSA ticket", raised_by="iso.customer@example.com")
        self.assertEqual(ticket.division, "KSA")
        self.assertNotIn(ticket.name, self.listed("HD Ticket", ANN))
        self.assertFalse(frappe.has_permission("HD Ticket", "read", ticket.name))
        self.assertIn(ticket.name, self.listed("HD Ticket", KIM))

    def test_a_customers_ticket_takes_the_company_of_whoever_takes_it(self):
        ticket = make_ticket(
            "Iso customer ticket", raised_by="iso.customer@example.com"
        )
        self.assertFalse(ticket.division)
        self.assertIn(ticket.name, self.listed("HD Ticket", ANN))
        frappe.set_user("Administrator")
        make_assignment("HD Ticket", ticket.name, BOB)
        self.assertEqual(self.company("HD Ticket", ticket.name), "KSA")
        self.assertNotIn(ticket.name, self.listed("HD Ticket", ANN))
        self.assertIn(ticket.name, self.listed("HD Ticket", BOB))

    def test_a_timesheet_takes_its_projects_company_else_its_makers(self):
        when = frappe.utils.now_datetime()
        self.assertEqual(make_timesheet(self.p_ksa, 1, when).division, "KSA")
        frappe.set_user(ANN)
        self.assertEqual(make_timesheet(self.p_none, 1, when).division, "IND")

    def test_a_meeting_takes_its_tasks_company(self):
        starts = frappe.utils.add_days(frappe.utils.now_datetime(), 1)
        about_task = make_meeting("Task", self.t_ksa.name, starts, [BOB], BOB)
        self.assertEqual(about_task.division, "KSA")
        self.assertNotIn(about_task.name, self.listed("HD Meeting", MIA))
        self.assertIn(about_task.name, self.listed("HD Meeting", DEV))

    def test_a_meeting_stays_with_the_people_in_it(self):
        starts = frappe.utils.add_days(frappe.utils.now_datetime(), 1)
        internal = make_meeting("", "", starts, [ANN], BOB)
        self.assertEqual(internal.division, "KSA")
        self.assertIn(internal.name, self.listed("HD Meeting", ANN))
        self.assertNotIn(internal.name, self.listed("HD Meeting", MIA))

    def test_the_patch_gives_existing_records_a_company(self):
        from helpdesk.patches.v16_0_3 import company_on_records

        task = make_task(None, "Iso old task")
        make_assignment("Task", task.name, BOB)
        ticket = make_ticket("Iso old ticket", raised_by="iso.customer@example.com")
        make_assignment("HD Ticket", ticket.name, BOB)
        for doctype, name in (("Task", task.name), ("HD Ticket", ticket.name)):
            frappe.db.set_value(doctype, name, "division", None)
        frappe.db.set_value("Task", self.t_india.name, "division", None)
        company_on_records.execute()
        self.assertEqual(self.company("Task", task.name), "KSA")
        self.assertEqual(self.company("HD Ticket", ticket.name), "KSA")
        self.assertEqual(self.company("Task", self.t_india.name), "IND")
        # a project without a company keeps none: its people need not be in its lead's
        self.assertFalse(self.company("Project", self.p_none))
