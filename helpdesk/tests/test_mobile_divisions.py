# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt
"""TBO Smart across companies (docs/tbo-smart-api.md, Companies): one manager and one
employee in each of India, KSA and UAE, companies on the one ERP site. Each tries to
open another company's or another person's records through the mobile API, and the
server refuses."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from helpdesk.test_utils import (
    call_mobile_as,
    delete_companies,
    freeze_work_day,
    hold_commits,
    make_division,
    make_planned_task,
    make_project,
    make_tasky_user,
    set_crm_connection,
)

DIVISIONS = {
    # code: (name, currency, time zone, ERP company)
    "IN": ("India", "INR", "Asia/Kolkata", "TBO TEAM BACK OFFICE INTERNATIONAL LLP"),
    "KSA": ("KSA", "SAR", "Asia/Riyadh", "TEAM BACK OFFICE"),
    "UAE": ("UAE", "AED", "Asia/Dubai", "TEAM BACK OFFICE INTERNATIONAL"),
}
MANAGER = {
    code: f"manager.{code.lower()}@divisions-mobile.example" for code in DIVISIONS
}
EMPLOYEE = {
    code: f"employee.{code.lower()}@divisions-mobile.example" for code in DIVISIONS
}
# a second employee per division: the colleague nobody else may read
COLLEAGUE = {
    code: f"colleague.{code.lower()}@divisions-mobile.example" for code in DIVISIONS
}
TWO_DIVISIONS = "manager.gulf@divisions-mobile.example"


def refused(test, as_user, method, **kwargs):
    """`user` calling `method` is refused by the server (PermissionError)."""
    with test.assertRaises(
        frappe.PermissionError, msg=f"{as_user} → {method} {kwargs}"
    ):
        call_mobile_as(as_user, method, **kwargs)


class TestMobileDivisions(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        freeze_work_day(self, 12)
        self.addCleanup(frappe.set_user, "Administrator")
        delete_companies()
        self.tasks = {}
        self.projects = {}
        set_crm_connection()
        for code, (name, currency, tz, company) in DIVISIONS.items():
            for user in (MANAGER[code], EMPLOYEE[code], COLLEAGUE[code]):
                make_tasky_user(user, f"{code} {user.split('.')[0].title()}")
            make_division(
                code,
                name,
                members=[
                    (MANAGER[code], "Division Manager"),
                    (EMPLOYEE[code], "Employee"),
                    (COLLEAGUE[code], "Employee"),
                ],
                currency=currency,
                time_zone=tz,
                erp_company=company,
            )
            # the manager oversees the division but is not on this project's team
            project = make_project(
                f"{name} - Client go-live",
                members=[(EMPLOYEE[code], "Developer"), (COLLEAGUE[code], "Developer")],
                owner=COLLEAGUE[code],
            )
            project.db_set("division", code)
            self.projects[code] = project.name
            self.tasks[code] = {
                "employee": make_planned_task(
                    project.name,
                    f"{name}: price list",
                    EMPLOYEE[code],
                    2,
                    add_days(nowdate(), -1),
                ),
                "colleague": make_planned_task(
                    project.name,
                    f"{name}: invoice print",
                    COLLEAGUE[code],
                    2,
                    add_days(nowdate(), 2),
                ),
            }
        make_tasky_user(TWO_DIVISIONS, "Gulf Manager")
        for code in ("KSA", "UAE"):
            division = frappe.get_doc("HD Division", code)
            division.append(
                "members", {"user": TWO_DIVISIONS, "role": "Division Manager"}
            )
            division.save(ignore_permissions=True)

    # --- what the app is told ---

    def test_each_person_is_told_only_their_own_division_with_its_erp_currency_and_zone(
        self,
    ):
        # every company is on the one ERP site
        url = frappe.db.get_single_value("HD CRM Settings", "site_url")
        for code, (name, currency, tz, company) in DIVISIONS.items():
            for user in (MANAGER[code], EMPLOYEE[code]):
                me = call_mobile_as(user, "get_me")["data"]
                state = me["division"]
                self.assertEqual([d["code"] for d in state["divisions"]], [code], user)
                self.assertEqual(state["active"], code)
                self.assertFalse(state["can_switch"], user)
                d = state["divisions"][0]
                self.assertEqual(
                    (d["currency"], d["time_zone"], d["erp_url"], d["erp_company"]),
                    (currency, tz, url, company),
                )
                self.assertNotIn("api_key", str(me))
                self.assertNotIn("secret", str(me))
            self.assertEqual(
                call_mobile_as(MANAGER[code], "get_me")["data"]["view"], "management"
            )
            self.assertEqual(
                call_mobile_as(EMPLOYEE[code], "get_me")["data"]["view"], "employee"
            )

    # --- employees: only their own ---

    def test_an_employee_sees_only_their_own_tasks(self):
        for code in DIVISIONS:
            items = call_mobile_as(EMPLOYEE[code], "get_tasks")["data"]
            self.assertEqual(
                [t["name"] for t in items], [self.tasks[code]["employee"]], code
            )

    def test_an_employee_cant_open_a_colleagues_or_another_divisions_task(self):
        for code in DIVISIONS:
            employee = EMPLOYEE[code]
            for other in DIVISIONS:
                if other != code:
                    for task in self.tasks[other].values():
                        refused(self, employee, "get_task", task=task)
                        refused(self, employee, "rate_task", task=task, rating="Good")
                        refused(
                            self, employee, "add_task_comment", task=task, content="hi"
                        )
                        refused(self, employee, "start_task", task=task)

    def test_an_employee_cant_read_a_colleagues_work_or_the_team(self):
        for code in DIVISIONS:
            refused(self, EMPLOYEE[code], "get_team_member", user=COLLEAGUE[code])
            refused(self, EMPLOYEE[code], "get_team")
            for other in DIVISIONS:
                refused(
                    self, EMPLOYEE[code], "get_team_member", user=EMPLOYEE[other]
                ) if other != code else None

    def test_teammates_never_include_another_division(self):
        for code in DIVISIONS:
            people = {
                p["user"]
                for p in call_mobile_as(EMPLOYEE[code], "get_teammates")["data"]
            }
            outsiders = {
                u
                for other in DIVISIONS
                if other != code
                for u in (MANAGER[other], EMPLOYEE[other], COLLEAGUE[other])
            }
            self.assertFalse(people & outsiders, code)

    # --- managers: their division only ---

    def test_a_manager_sees_their_divisions_tasks_and_people_only(self):
        for code in DIVISIONS:
            manager = MANAGER[code]
            # their division's tasks, though they aren't on the project
            for task in self.tasks[code].values():
                self.assertEqual(
                    call_mobile_as(manager, "get_task", task=task)["data"]["name"], task
                )
            team = {
                p["user"] for p in call_mobile_as(manager, "get_team")["data"]["people"]
            }
            self.assertIn(EMPLOYEE[code], team)
            for other in DIVISIONS:
                if other == code:
                    continue
                self.assertFalse(
                    team & {EMPLOYEE[other], COLLEAGUE[other], MANAGER[other]}, code
                )
                for task in self.tasks[other].values():
                    refused(self, manager, "get_task", task=task)
                refused(self, manager, "get_team_member", user=EMPLOYEE[other])

    def test_a_manager_reads_their_teams_work_but_cant_change_it(self):
        task = self.tasks["UAE"]["employee"]
        refused(self, MANAGER["UAE"], "start_task", task=task)
        member = call_mobile_as(
            MANAGER["UAE"], "get_team_member", user=EMPLOYEE["UAE"]
        )["data"]
        self.assertTrue(member)

    # --- switching ---

    def test_only_a_manager_of_several_divisions_switches_and_only_to_theirs(self):
        for code in DIVISIONS:
            refused(self, EMPLOYEE[code], "switch_division", division=code)
            refused(self, MANAGER[code], "switch_division", division=code)
        refused(self, TWO_DIVISIONS, "switch_division", division="IN")
        refused(self, TWO_DIVISIONS, "switch_division", division=None)
        me = call_mobile_as(TWO_DIVISIONS, "get_me")["data"]
        self.assertTrue(me["division"]["can_switch"])
        for code in ("KSA", "UAE"):
            me = call_mobile_as(TWO_DIVISIONS, "switch_division", division=code)["data"]
            self.assertEqual(me["division"]["active"], code)
            team = {
                p["user"]
                for p in call_mobile_as(TWO_DIVISIONS, "get_team")["data"]["people"]
            }
            other = "UAE" if code == "KSA" else "KSA"
            self.assertIn(EMPLOYEE[code], team)
            self.assertNotIn(EMPLOYEE[other], team, f"switched to {code}")
            self.assertNotIn(EMPLOYEE["IN"], team)

    # --- boards ---

    def test_the_boards_hold_only_the_division_s_people(self):
        for code in DIVISIONS:
            board = call_mobile_as(
                EMPLOYEE[code], "get_competition", period="week", limit=50
            )["data"]
            seen = {row["user"] for row in board["team"]["leaders"]}
            outsiders = {
                u
                for other in DIVISIONS
                if other != code
                for u in (MANAGER[other], EMPLOYEE[other], COLLEAGUE[other])
            }
            self.assertFalse(seen & outsiders, code)
