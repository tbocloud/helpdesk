from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import offboarding
from helpdesk.api.company_roles import people_by_role
from helpdesk.automation import automation_user
from helpdesk.integrations.crm import leavers
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    hold_commits,
    make_agent,
    make_division,
    make_tasky_user,
)
from helpdesk.utils import only_active

FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
GONE = "gone@crm-leavers.example"
BY_COMPANY_EMAIL = "by.email@crm-leavers.example"
REHIRED = "rehired@crm-leavers.example"
STAYS = "stays@crm-leavers.example"
SHARED = "sales@crm-leavers.example"
ADMIN = "admin@crm-leavers.example"
MANAGER = "manager@crm-leavers.example"


class TestCRMLeavers(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(
            frappe.clear_document_cache, "HD CRM Settings", "HD CRM Settings"
        )
        for user in (GONE, BY_COMPANY_EMAIL, REHIRED, STAYS, SHARED):
            make_agent(user, "Crmleavers")
        make_tasky_user(ADMIN, "Arun Kumar", roles=("System Manager",))
        make_tasky_user(MANAGER, "Joseph Thomas", roles=("Agent Manager",))
        self.switch(1)
        self.crm = FakeCRM()
        self.crm.employee_rows = [
            # the ERP site's spelling of an email may differ
            {"name": "E1", "status": "Left", "user_id": GONE.title()},
            {"name": "E2", "status": "Left", "company_email": BY_COMPANY_EMAIL},
            {"name": "E3", "status": "Left", "user_id": REHIRED},
            {"name": "E4", "status": "Active", "company_email": REHIRED},
            {"name": "E5", "status": "Active", "user_id": STAYS},
            {"name": "E6", "status": "Left", "user_id": ADMIN},
            {"name": "E7", "status": "Left", "user_id": "Administrator"},
            {"name": "E8", "status": "Left", "user_id": automation_user()},
            {"name": "E9", "status": "Left", "user_id": "nobody@crm-leavers.example"},
        ]

    def switch(self, on: int):
        frappe.db.set_single_value(
            "HD CRM Settings", {"enabled": 1, "disable_left_employees": on}
        )
        frappe.clear_document_cache("HD CRM Settings", "HD CRM Settings")

    def run_job(self):
        with patch(FROM_SETTINGS, return_value=self.crm):
            leavers.run()

    def enabled(self, user: str) -> bool:
        return bool(frappe.db.get_value("User", user, "enabled"))

    def test_who_left_is_disabled_and_deactivated(self):
        self.run_job()
        for user in (GONE, BY_COMPANY_EMAIL):
            self.assertFalse(self.enabled(user), user)
            self.assertFalse(frappe.db.get_value("HD Agent", user, "is_active"), user)
            self.assertEqual(only_active([{"user": user}]), [])
        self.assertFalse(self.enabled(ADMIN))
        for user in (REHIRED, STAYS, SHARED, "Administrator", automation_user()):
            self.assertTrue(self.enabled(user), user)
        reasons = frappe.get_all(
            offboarding.LOG, filters={"user": GONE}, pluck="reason"
        )
        self.assertEqual(reasons, [leavers.REASON])

    def test_managers_are_told_once(self):
        self.run_job()
        self.run_job()
        told = frappe.get_all(
            "HD Notification", filters={"user_to": MANAGER}, pluck="message"
        )
        self.assertEqual(len(told), 1)
        self.assertIn(leavers.REASON, told[0])

    def test_a_disabled_leavers_second_address_disables_nobody_else(self):
        frappe.db.set_value("User", GONE, "enabled", 0)
        self.crm.employee_rows = [
            {"name": "E1", "status": "Left", "user_id": GONE, "company_email": SHARED}
        ]
        self.run_job()
        self.assertTrue(self.enabled(SHARED))

    def test_one_failure_does_not_stop_the_others(self):
        disable = offboarding.disable

        def refuse_one(person):
            disable(person)
            if person["user"] == BY_COMPANY_EMAIL:
                raise ValueError("refused")

        with patch.object(offboarding, "disable", side_effect=refuse_one):
            self.run_job()
        self.assertFalse(self.enabled(GONE))
        self.assertTrue(self.enabled(BY_COMPANY_EMAIL))

    def test_nobody_changes_when_off_or_the_erp_site_fails(self):
        self.switch(0)
        self.run_job()
        self.assertTrue(self.enabled(GONE))
        self.switch(1)
        self.crm.leave_error = CRMError("down")
        self.run_job()
        self.assertTrue(self.enabled(GONE))

    def test_rotation_skips_who_left(self):
        self.run_job()
        rule = frappe.new_doc("Assignment Rule")
        rule.update({"document_type": "Task", "rule": "Round Robin"})
        for user in (GONE, STAYS):
            rule.append("users", {"user": user})
        self.assertEqual(rule.get_user(frappe._dict()), STAYS)
        self.assertEqual([u.user for u in rule.users], [GONE, STAYS])
        # everyone in the rule left: nobody is picked, and the save doesn't fail
        rule.users = rule.users[:1]
        self.assertIsNone(rule.get_user(frappe._dict()))

    def test_the_company_role_page_leaves_them_out(self):
        company = make_division(
            "LVT", members=[(GONE, "Employee"), (STAYS, "Employee")]
        )
        self.run_job()
        listed = {
            p["user"]
            for people in people_by_role(company.name).values()
            for p in people
        }
        self.assertIn(STAYS, listed)
        self.assertNotIn(GONE, listed)
