from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, nowdate

from helpdesk.api import ceo_report as api
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_finance_report,
    make_hr_data,
    make_project,
    make_sales_overview,
    make_ticket,
    render_deck,
)

BOSS = "ceo.boss@report.example"
AGENT = "ceo.agent@report.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)
PIPELINE = {
    "Contacted": ("Open", "blue", 6),
    "Positive / Interested": ("Ongoing", "green", 4),
}
TOTALS = {
    "new": 9,
    "meetings": 3,
    "quotations_sent": 2,
    "won": 1,
    "lost": 3,
    "overdue": 4,
}


class TestCeoReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(BOSS, "Cara", "Chief")
        create_agent(AGENT, "Abe", "Agent")
        frappe.get_doc("User", BOSS).add_roles("Agent Manager", "System Manager")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers.update(
            {
                "get_finance_report": make_finance_report(),
                "get_hr_data": make_hr_data(BOSS, "none", 1000, 1000),
                "get_project_finance": OLDER_ERP,
                "get_options": {"stages": [], "departments": []},
                "get_overview": make_sales_overview(PIPELINE, TOTALS),
                "list_leads": {"rows": [], "total": 0},
                "get_proposal_money": {
                    "currency": "INR",
                    "totals": {"proposals_value": 640000},
                },
            }
        )
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(BOSS)

    def part(self, key, month=None):
        part = api.get_part(key, month)
        return part, {c["key"]: c for c in part["cards"]}

    def test_only_admins_and_managers_see_it(self):
        self.assertTrue(api.can_see_report(BOSS))
        self.assertFalse(api.can_see_report(AGENT))
        frappe.set_user(AGENT)
        for ask in (lambda: api.get_part("support"), api.export_pdf):
            with self.assertRaises(frappe.PermissionError):
                ask()

    def test_an_unknown_part_or_a_month_to_come_is_refused(self):
        for args in (("payroll", None), ("support", "2999-01")):
            with self.assertRaises(frappe.ValidationError):
                api.get_part(*args)

    def test_finance_adds_cash_cover_and_one_clients_share(self):
        part, cards = self.part("finance")
        self.assertTrue(part["available"])
        # 9,500 in the bank over last month's 5,000 payroll and 1,000 expenses
        self.assertIn("1.6", cards["cover"]["value"])
        self.assertEqual(cards["cover"]["tone"], api.WATCH)
        # 2,000 invoiced, two people on the payroll
        self.assertIn("1,000", cards["per_person"]["value"])
        self.assertIn("50%", cards["collected"]["sub"])
        self.assertEqual(cards["invoiced"]["delta"], 0)
        # 400 is 90+ days late, so the department needs acting on now
        self.assertEqual(part["status"], api.BAD)
        texts = " ".join(n["text"] for n in part["notes"])
        self.assertIn("Acme owes 100%", texts)

    def test_finance_without_costs_last_month_has_no_cover(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report(
            payroll=0, expenses=0
        )
        _part, cards = self.part("finance")
        self.assertEqual(cards["cover"]["value"], "—")
        self.assertIsNone(cards["cover"]["tone"])

    def test_an_older_erp_site_says_why_instead_of_zero(self):
        self.crm.lead_answers["get_finance_report"] = OLDER_ERP
        part, cards = self.part("finance")
        self.assertFalse(part["available"])
        self.assertIn("TBO Smart", part["reason"])
        self.assertEqual((cards, part["status"]), ({}, None))

    def test_sales_matches_the_sales_head_report(self):
        part, cards = self.part("sales")
        self.assertTrue(part["available"], part["reason"])
        self.assertEqual(cards["new_leads"]["value"], "9")
        self.assertEqual(cards["pipeline"]["value"], "10")
        # one won of four decided
        self.assertIn("25%", cards["won"]["sub"])
        self.assertEqual(cards["follow_ups"]["value"], "4")
        self.assertEqual(part["status"], api.WATCH)

    def test_people_and_projects(self):
        make_project("CEO report project", members=[(AGENT, "Developer")])
        part, cards = self.part("people")
        self.assertTrue(part["available"], part["reason"])
        self.assertEqual(cards["people"]["value"], "1")
        part, cards = self.part("projects")
        self.assertTrue(part["available"], part["reason"])
        # the ERP site is older: no payments, not "0 overdue"
        self.assertEqual(cards["payments"]["value"], "—")
        self.assertTrue(cards["payments"]["sub"])

    def test_support_counts_this_months_tickets(self):
        _part, before = self.part("support")
        last_month = str(add_months(nowdate(), -1))[:7]
        _part, earlier = self.part("support", last_month)
        make_ticket(subject="CEO report ticket")
        _part, after = self.part("support")
        for key in ("tickets", "open_tickets"):
            self.assertEqual(int(after[key]["value"]), int(before[key]["value"]) + 1)
        # last month's figure under the card is what last month's own report says
        self.assertIn(earlier["tickets"]["value"], after["tickets"]["delta_text"])

    def test_the_slides_carry_every_part_and_say_what_is_missing(self):
        self.crm.lead_answers["get_finance_report"] = OLDER_ERP
        first = api.month_start(None)
        parts = [api.read_part(key, first) for key in api.PARTS]
        html = render_deck(api.ceo_deck(parts, "December 2026"), "CEO report")
        for title in api.part_titles().values():
            self.assertIn(title, html)
        self.assertIn("Not available", html)
        self.assertIn("Follow-ups overdue", html)
        self.assertIn("Needs your attention", html)

    def test_the_slides_hold_only_the_picked_parts(self):
        with patch.object(api.slides, "send_deck") as send:
            api.export_pdf(sections="support,people")
        deck = send.call_args.args[0]
        self.assertEqual(deck.slides[0]["lede"], "People (HR) · Support")
        html = render_deck(deck, "CEO report")
        for left_out in ("Amount invoiced", "Follow-ups overdue"):
            self.assertNotIn(left_out, html)
