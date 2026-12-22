"""HR Managers bring new employees in (docs/employee-onboarding.md)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import divisions
from helpdesk.api import departments, employee_onboarding
from helpdesk.api.hr_dashboard import ensure_roles
from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.test_utils import (
    company_role_named,
    delete_companies,
    hold_commits,
    make_division,
    make_tasky_user,
)

HR = "hr.onboarding@example.com"
HR_USER = "hr.user.onboarding@example.com"
BOSS = "boss.onboarding@example.com"
PM = "pm.onboarding@example.com"
ANN = "ann.onboarding@example.com"
NEW = "new.onboarding@example.com"
OUTSIDE = "out.onboarding@example.com"  # an agent in no company


class TestEmployeeOnboarding(FrappeTestCase):
    def setUp(self):
        # nothing a test makes may stay for the next one
        self.addCleanup(frappe.clear_cache)
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        enqueue = patch.object(frappe, "enqueue")
        enqueue.start()
        self.addCleanup(enqueue.stop)
        frappe.set_user("Administrator")
        ensure_roles()
        delete_companies()
        frappe.db.delete("User Invitation", {"email": NEW})
        make_tasky_user(HR, "Hana Hr", ("HR Manager",))
        make_tasky_user(HR_USER, "Uma User", ("HR User",))
        make_tasky_user(BOSS, "Bea Boss", ("Agent Manager",))
        make_tasky_user(PM, "Pia Manager", ("Project Manager",))
        make_tasky_user(ANN, "Ann Agent")
        make_division("IND", "India", [(HR, divisions.EMPLOYEE)])
        make_division("KSA", "KSA", [(ANN, divisions.EMPLOYEE)])
        frappe.set_user(HR)

    def invitation(self):
        return frappe.get_doc("User Invitation", {"email": NEW})

    def roles(self, user):
        return set(
            frappe.get_all(
                "Has Role",
                filters={"parent": user, "parenttype": "User"},
                pluck="role",
            )
        )

    def test_a_new_employee_starts_with_the_company_role_picked(self):
        erp_team = company_role_named("IND", "ERP team")
        self.assertIn(
            erp_team,
            [r.name for r in employee_onboarding.get_onboarding()["roles"]["IND"]],
        )
        result = employee_onboarding.invite(NEW, division="IND", company_role=erp_team)
        self.assertEqual(result["invited"], [NEW])
        pending = employee_onboarding.get_onboarding()["invites"]
        self.assertIn(
            (NEW, erp_team, "IND"),
            [(i.email, i.division_role, i.division) for i in pending],
        )
        # as the invite link does, signed out
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertTrue(frappe.db.get_value("HD Agent", NEW, "is_active"))
        # the role's team is their wall
        self.assertEqual(self.roles(NEW), {"Agent", "ERP Employee"})
        self.assertEqual(divisions.memberships(NEW), {"IND": divisions.EMPLOYEE})

    def test_a_new_employee_in_no_company_starts_on_the_team_picked(self):
        employee_onboarding.invite(NEW, "ERP Employee")
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertEqual(self.roles(NEW), {"Agent", "ERP Employee"})
        self.assertEqual(divisions.memberships(NEW), {})

    def test_an_invite_without_a_team_or_division_makes_a_plain_agent(self):
        employee_onboarding.invite(NEW)
        frappe.set_user("Guest")
        self.invitation().accept(ignore_permissions=True)
        self.assertEqual(self.roles(NEW), {"Agent"})
        self.assertEqual(divisions.memberships(NEW), {})

    def test_hr_cannot_give_another_role(self):
        with self.assertRaises(frappe.ValidationError):
            employee_onboarding.invite(NEW, "System Manager")
        invitation = frappe.get_doc(
            doctype="User Invitation",
            email=NEW,
            roles=[{"role": "Agent"}, {"role": "Agent Manager"}],
            app_name="helpdesk",
            redirect_to_path="/helpdesk",
        )
        with self.assertRaisesRegex(frappe.ValidationError, "not an allowed role"):
            invitation.insert(ignore_permissions=True)
        invitation.flags.onboarding_invite = True
        with self.assertRaisesRegex(frappe.ValidationError, "an agent only"):
            invitation.insert(ignore_permissions=True)

    def test_hr_stays_inside_their_own_divisions(self):
        self.assertEqual(employee_onboarding.get_onboarding()["members"], {"IND": [HR]})
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.invite(NEW, division="KSA")
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.add_to_division(HR, "KSA")
        employee_onboarding.add_to_division(ANN, "IND")
        self.assertEqual(
            divisions.memberships(ANN),
            {"IND": divisions.EMPLOYEE, "KSA": divisions.EMPLOYEE},
        )

    def test_accounts_hr_cannot_invite_are_listed(self):
        employee_onboarding.invite(NEW)
        frappe.db.set_value("HD Agent", ANN, "is_active", 0)
        result = employee_onboarding.invite(f"{NEW}, {ANN}, {PM}")
        self.assertEqual(result["already_invited"], [NEW])
        self.assertEqual(result["needs_admin"], [ANN])
        self.assertEqual(result["already_agent"], [PM])
        self.assertEqual(result["invited"], [])

    def test_hr_cancels_agent_invites_only(self):
        employee_onboarding.invite(NEW)
        employee_onboarding.cancel_invite(self.invitation().name)
        self.assertEqual(self.invitation().status, "Cancelled")
        frappe.set_user("Administrator")
        frappe.db.delete("User Invitation", {"email": NEW})
        frappe.get_doc(
            doctype="User Invitation",
            email=NEW,
            roles=[{"role": "Agent"}, {"role": "Agent Manager"}],
            app_name="helpdesk",
            redirect_to_path="/helpdesk",
        ).insert()
        frappe.set_user(HR)
        with self.assertRaises(frappe.PermissionError):
            employee_onboarding.cancel_invite(self.invitation().name)

    def test_hr_sets_a_team_but_not_their_own_or_a_managers(self):
        frappe.set_user("Administrator")
        make_tasky_user(OUTSIDE, "Omar Outside")
        frappe.set_user(HR)
        self.assertEqual(
            departments.set_department_wall(OUTSIDE, "DM Employee"), ["DM Employee"]
        )
        self.assertEqual(
            departments.get_department_walls([OUTSIDE]), {OUTSIDE: ["DM Employee"]}
        )
        for user in (HR, BOSS, PM):
            with self.assertRaises(frappe.PermissionError):
                departments.set_department_wall(user, "DM Employee")
        # in a company, their company role's team is their wall
        with self.assertRaises(frappe.ValidationError):
            departments.set_department_wall(ANN, "DM Employee")

    def test_only_hr_managers_and_admins_and_no_wider_access(self):
        self.assertFalse(is_tasky_admin(HR))
        for user in (HR_USER, ANN, PM):
            frappe.set_user(user)
            with self.assertRaises(frappe.PermissionError):
                employee_onboarding.get_onboarding()
            with self.assertRaises(frappe.PermissionError):
                employee_onboarding.invite(NEW)
            with self.assertRaises(frappe.PermissionError):
                departments.set_department_wall(ANN, "DM Employee")
        frappe.set_user(BOSS)
        self.assertEqual(employee_onboarding.invite(NEW)["invited"], [NEW])
