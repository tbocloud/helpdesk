from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import finance_report as report
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_division,
    make_finance_report,
    render_deck,
)

ACCOUNTANT = "finance.accountant@report.example"
AGENT = "finance.agent@report.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)


class TestFinanceReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(ACCOUNTANT, "Ada", "Accounts")
        create_agent(AGENT, "Abe", "Agent")
        frappe.get_doc("User", ACCOUNTANT).add_roles("Agent Manager")
        enable_leads(teams=())
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(ACCOUNTANT)

    def review(self, data):
        """{card key: {"note", "rows": {label: row}}} of section 9."""
        return {
            card["key"]: {
                "note": card["note"],
                "rows": {r["label"]: r for r in card["rows"]},
            }
            for card in data["review"]
        }

    def test_only_admins_managers_and_accounts_see_it(self):
        self.assertTrue(report.can_see_report(ACCOUNTANT))
        self.assertFalse(report.can_see_report(AGENT))
        frappe.set_user(AGENT)
        with self.assertRaises(frappe.PermissionError):
            report.get_report("2026-11")

    def test_a_month_that_hasnt_started_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            report.get_report("2999-01")

    def test_an_older_erp_site_says_so_quietly(self):
        self.crm.lead_answers["get_finance_report"] = OLDER_ERP
        frappe.clear_messages()
        data = report.get_report("2026-11")
        self.assertFalse(data["available"])
        self.assertIn("latest TBO Smart", data["message"])
        self.assertEqual(frappe.message_log, [])

    def test_the_month_and_the_month_before_are_read_as_the_person(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        data = report.get_report("2026-11")
        calls = [
            p for name, _post, p in self.crm.lead_calls if name == "get_finance_report"
        ]
        self.assertEqual(
            [(c["from_date"], c["to_date"], c["acting_user"]) for c in calls],
            [
                ("2026-11-01", "2026-11-30", ACCOUNTANT),
                ("2026-10-01", "2026-10-31", ACCOUNTANT),
            ],
        )
        self.assertIn("tbo_smart.api.hub_reports", self.crm.lead_paths[0])
        self.assertTrue(data["available"])
        self.assertEqual(data["previous"]["invoiced"], 2000)

    def test_statuses_are_counted_in_groups(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        data = report.get_report("2026-11")
        quotes, invoices = data["quotation_counts"], data["invoice_counts"]
        self.assertEqual(quotes["accepted"], {"count": 1, "amount": 2000})
        self.assertEqual(quotes["lost"], {"count": 1, "amount": 1000})
        self.assertEqual(quotes["all"]["count"], 2)
        self.assertEqual(invoices["paid"]["count"], 1)
        self.assertEqual(invoices["unpaid"], {"count": 1, "amount": 1000})
        self.assertEqual([i["group"] for i in data["invoices"]], ["paid", "unpaid"])

    def test_the_review_is_figures_with_the_risks_beside_them(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        data = report.get_report("2026-11")
        review = self.review(data)
        self.assertEqual(
            [card["key"] for card in data["review"]],
            ["revenue", "receivables", "spending", "cash"],
        )
        rate = review["revenue"]["rows"]["Collected of the period's invoicing"]
        self.assertEqual((rate["value"], rate["tone"]), ("50%", "danger"))
        self.assertIn("Only 50%", review["revenue"]["note"])
        very_late = review["receivables"]["rows"]["Owed for more than 90 days"]
        self.assertEqual((very_late["value"], very_late["tone"]), ("40%", "danger"))
        self.assertIn("Acme", review["receivables"]["note"])
        budget = review["spending"]["rows"]["Against budget"]
        self.assertEqual(budget["tone"], "danger")
        self.assertIn("over", budget["value"])
        self.assertEqual(review["cash"]["rows"]["Net cash flow"]["tone"], "danger")
        # every row with rows behind it names the list the page opens
        self.assertEqual(rate["drill"], "collected")
        self.assertEqual(very_late["drill"], "very_late")

    def test_a_calm_month_has_no_risks(self):
        calm = make_finance_report(collected=2000, net_cash_flow=500)
        calm["receivables"][0]["buckets"] = {"not_due": 1000}
        calm["expenses"]["by_category"][0]["budget"] = 2000
        self.crm.lead_answers["get_finance_report"] = calm
        review = self.review(report.get_report("2026-11"))
        self.assertIsNone(review["revenue"]["note"])
        self.assertIsNone(review["receivables"]["note"])
        self.assertIsNone(review["cash"]["note"])
        self.assertEqual(
            review["spending"]["rows"]["Against budget"]["tone"], "success"
        )
        self.assertIsNone(
            review["receivables"]["rows"]["Clients more than 60 days overdue"]["tone"]
        )

    def test_the_pdf_is_a_slide_deck_of_every_section(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        with patch.object(report.slides, "send_deck") as send:
            report.export_pdf("2026-11")
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, "finance-report-2026-11")
        html = render_deck(deck, title)
        for heading in ("Monthly financial summary", "Monthly finance review"):
            self.assertIn(heading, html)
        self.assertIn("Paper Co", html)
        # no salaries for this viewer: no per-person slide, and the deck says why
        self.assertNotIn("Payroll by employee", html)
        self.assertIn("restricted to HR Managers", html)

    def test_the_pdf_holds_only_the_picked_pages(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        with patch.object(report.slides, "send_deck") as send:
            listed = report.export_pdf("2026-11", outline=1)
            send.assert_not_called()
            picked = [p for p in listed if p["section"] in ("cover", "billing", "cash")]
            # a page of a picked section can be left out on its own
            left_out = next(p for p in picked if p["title"] == "Invoices raised")
            picked.remove(left_out)
            report.export_pdf("2026-11", pages=",".join(p["id"] for p in picked))
        deck, title, _filename = send.call_args.args
        self.assertEqual(
            [s["title"] for s in deck.slides[1:]],
            ["Quotations and invoices", "Cash flow"],
        )
        # the cover's headline figures are the summary's, so they go with it
        self.assertEqual(deck.slides[0]["hero"], [])
        self.assertNotIn("Paper Co", render_deck(deck, title))
        with self.assertRaises(frappe.ValidationError):
            report.export_pdf("2026-11", pages="cash.00000000")

    def test_clients_show_by_name_with_their_id(self):
        data = make_finance_report()
        for row in data["receivables"] + data["forecast"]:
            row.update(customer="C25024", customer_name="Acme Trading LLC")
        for row in data["invoices"]:
            row.update(customer="C25024", customer_name="Acme Trading LLC")
        for row in data["payables"]:
            row.update(supplier="SUP-0042", supplier_name="Paper Co Pvt Ltd")
        self.crm.lead_answers["get_finance_report"] = data
        review = self.review(report.get_report("2026-11"))
        self.assertIn("Acme Trading LLC", review["receivables"]["note"])
        self.assertNotIn("C25024", review["receivables"]["note"])
        with patch.object(report.slides, "send_deck") as send:
            report.export_pdf("2026-11")
        html = render_deck(*send.call_args.args[:2])
        for text in ("Acme Trading LLC", "C25024", "Paper Co Pvt Ltd", "SUP-0042"):
            self.assertIn(text, html)

    def test_an_older_erp_site_without_names_shows_the_ids(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        review = self.review(report.get_report("2026-11"))
        self.assertIn("Acme", review["receivables"]["note"])

    def test_it_says_whose_erp_site_the_figures_are_from(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        data = report.get_report("2026-11")
        # no divisions: the CRM connection's site, nothing to say
        self.assertEqual((data["division"], data["all_divisions"]), (None, False))
        frappe.set_user("Administrator")
        division = make_division("FINKSA", "KSA").name
        frappe.set_user(ACCOUNTANT)
        with patch.object(report, "active_division", return_value=division):
            data = report.get_report("2026-11")
        self.assertEqual((data["division"], data["all_divisions"]), ("KSA", False))

    def test_all_companies_asks_for_one_instead_of_the_groups_empty_books(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        frappe.set_user("Administrator")
        make_division("FINKSA", "KSA")
        frappe.set_user(ACCOUNTANT)
        with patch.object(report, "active_division", return_value=None):
            data = report.get_report("2026-11")
            with self.assertRaises(frappe.ValidationError):
                report.export_pdf("2026-11")
        self.assertEqual((data["available"], data["all_divisions"]), (False, True))
        self.assertIn("Pick a company", data["message"])
        self.assertEqual(self.crm.lead_calls, [])

    def test_a_custom_range_is_set_against_as_many_days_before(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        data = report.get_report(from_date="2026-11-01", to_date="2026-11-15")
        calls = [
            (p["from_date"], p["to_date"])
            for name, _post, p in self.crm.lead_calls
            if name == "get_finance_report"
        ]
        self.assertEqual(
            calls, [("2026-11-01", "2026-11-15"), ("2026-10-17", "2026-10-31")]
        )
        self.assertTrue(data["custom"])
        self.assertEqual(
            (data["label"], data["previous_label"]),
            ("1 Nov – 15 Nov 2026", "17 Oct – 31 Oct 2026"),
        )
        # the ERP's budget is a month's: the range gets its share by days
        [travel] = data["expenses"]["by_category"]
        self.assertEqual(travel["budget"], round(900 * 15 / (365.25 / 12), 2))

    def test_a_custom_range_must_be_whole_and_in_order(self):
        for dates in (
            {"from_date": "2026-11-01"},
            {"from_date": "2026-11-15", "to_date": "2026-11-01"},
            {"from_date": "2025-01-01", "to_date": "2026-11-01"},
        ):
            with self.assertRaises(frappe.ValidationError):
                report.get_report(**dates)

    def test_the_pdf_follows_a_custom_range(self):
        self.crm.lead_answers["get_finance_report"] = make_finance_report()
        with patch.object(report.slides, "send_deck") as send:
            report.export_pdf(from_date="2026-11-01", to_date="2026-11-15")
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, "finance-report-2026-11-01-to-2026-11-15")
        html = render_deck(deck, title)
        self.assertIn("1 Nov – 15 Nov 2026", html)
        self.assertIn("in the previous period", html)
