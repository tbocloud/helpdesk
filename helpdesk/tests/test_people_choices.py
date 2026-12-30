"""People pickers and filters leave out who left: a disabled account or a deactivated agent."""

import frappe
from frappe.desk.search import search_link
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.employee_handover import active_agents
from helpdesk.api.hr_report import employee_choices
from helpdesk.api.performance import get_scope
from helpdesk.test_utils import make_agent
from helpdesk.utils import only_active

HERE = "here@peoplechoices.example"
DISABLED = "disabled@peoplechoices.example"
DEACTIVATED = "deactivated@peoplechoices.example"
NO_ACCOUNT = "erp-only@peoplechoices.example"
EVERYONE = (HERE, DISABLED, DEACTIVATED)


class TestPeopleChoices(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        for user in EVERYONE:
            make_agent(user, "Peoplechoices")
        # the account is off while the agent is still marked active, and the other way round
        frappe.db.set_value("User", DISABLED, "enabled", 0)
        frappe.db.set_value("HD Agent", {"user": DEACTIVATED}, "is_active", 0)

    def test_only_people_who_still_work_here_are_offered(self):
        rows = [{"user": u} for u in (*EVERYONE, NO_ACCOUNT, None)]
        self.assertEqual(
            [r["user"] for r in only_active(rows)], [HERE, NO_ACCOUNT, None]
        )

    def test_the_erp_sites_spelling_of_an_email_matches(self):
        self.assertEqual(only_active([{"user": DISABLED.title()}]), [])

    def test_someone_already_picked_stays(self):
        rows = [{"user": u} for u in EVERYONE]
        kept = [r["user"] for r in only_active(rows, keep=(DISABLED,))]
        self.assertEqual(kept, [HERE, DISABLED])

    def test_the_search_pickers_leave_them_out(self):
        for doctype, query in (
            ("User", "helpdesk.api.agent.search_users"),
            ("HD Agent", "helpdesk.api.agent.search_agents"),
        ):
            with self.subTest(doctype):
                found = search_link(doctype, "peoplechoices", query=query)
                self.assertEqual([r["value"] for r in found], [HERE])

    def test_the_page_filters_leave_them_out(self):
        staff = {
            u: {"name": u, "department": None} for u in (*EVERYONE, "employee:HR-EMP-1")
        }
        offered = {
            "hr": [e["value"] for e in employee_choices(staff)],
            "performance": [e["user_id"] for e in get_scope()["employees"]],
            "handover": [a["name"] for a in active_agents()],
        }
        for page, users in offered.items():
            with self.subTest(page):
                self.assertIn(HERE, users)
                self.assertNotIn(DISABLED, users)
                self.assertNotIn(DEACTIVATED, users)
        # an employee without a hub account is still offered
        self.assertIn("employee:HR-EMP-1", offered["hr"])
