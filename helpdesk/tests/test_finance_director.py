from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import finance_director_deck
from helpdesk.api import finance_director as report
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_division,
    make_finance_director_rows,
    render_finance_deck,
)

ACCOUNTANT = "finance.director@report.example"
AGENT = "finance.agent@report.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
METHOD = "get_finance_director_report"
OLDER_ERP = CRMError(
    "x", 417, "Failed to get method for command tbo_smart.api.hub_reports.x"
)
MONTH = "2026-11"


class TestFinanceDirectorReport(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(ACCOUNTANT, "Ada", "Accounts")
        create_agent(AGENT, "Abe", "Agent")
        frappe.get_doc("User", ACCOUNTANT).add_roles("Agent Manager")
        enable_leads(teams=())
        self.crm = FakeCRM()
        self.crm.lead_answers[METHOD] = make_finance_director_rows(MONTH)
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(ACCOUNTANT)

    def slide(self, data, key):
        return next(s for s in data["slides"] if s["id"] == key)

    def blocks(self, slide, kind):
        return [b for row in slide["rows"] for b in row["blocks"] if b["kind"] == kind]

    def pdf(self, **kwargs):
        with patch.object(finance_director_deck, "send_deck") as send:
            report.export_pdf(MONTH, **kwargs)
        return send.call_args.args

    def test_only_finance_users_see_it(self):
        frappe.set_user(AGENT)
        with self.assertRaises(frappe.PermissionError):
            report.get_report(MONTH)

    def test_an_older_erp_site_says_so_quietly(self):
        self.crm.lead_answers[METHOD] = OLDER_ERP
        frappe.clear_messages()
        data = report.get_report(MONTH)
        self.assertFalse(data["available"])
        self.assertIn("latest TBO Smart", data["message"])
        self.assertEqual(frappe.message_log, [])

    def test_the_month_with_its_year_and_the_month_before_are_read_as_the_person(self):
        report.get_report(MONTH)
        calls = [p for name, _post, p in self.crm.lead_calls if name == METHOD]
        self.assertEqual(
            [
                (c["from_date"], c["to_date"], c["series"], c["acting_user"])
                for c in calls
            ],
            [
                ("2026-11-01", "2026-11-30", 1, ACCOUNTANT),
                ("2026-10-01", "2026-10-31", 0, ACCOUNTANT),
            ],
        )

    def test_revenue_and_expense_go_to_departments_by_cost_center(self):
        data = report.get_report(MONTH)
        month, till = data["period"], data["till"]
        self.assertEqual(
            month["by_department"]["erp"], {"revenue": 10000, "expense": 5000}
        )
        self.assertEqual(month["by_department"]["dm"], {"revenue": 4000, "expense": 0})
        self.assertEqual(
            month["by_department"]["common"], {"revenue": 0, "expense": 2000}
        )
        self.assertEqual(
            (month["revenue"], month["expense"], month["profit"]), (14000, 7000, 7000)
        )
        # April to November
        self.assertEqual(len(till["by_month"]), 8)
        self.assertEqual(till["revenue"], 8 * 14000)
        self.assertEqual(data["year_start"], "2026-04-01")

    def test_expense_accounts_are_put_under_their_types(self):
        data = report.get_report(MONTH)
        by_type = data["period"]["by_type"]
        self.assertEqual(by_type["salaries"]["erp"], 5000)
        self.assertEqual(by_type["rent"]["common"], 2000)
        self.assertEqual(
            report.Figures.map_accounts(
                None,
                [
                    {
                        "name": "Hetzner Cloud - TC",
                        "account_name": "Hetzner Cloud",
                        "root_type": "Expense",
                    },
                    {
                        "name": "Audit Fees - TC",
                        "account_name": "Audit Fees",
                        "root_type": "Expense",
                    },
                    {"name": "Tea - TC", "account_name": "Tea", "root_type": "Expense"},
                ],
            ),
            {
                "Hetzner Cloud - TC": "cloud",
                "Audit Fees - TC": "fees",
                "Tea - TC": "other",
            },
        )

    def test_a_quotation_takes_its_leads_department(self):
        data = report.get_report(MONTH)
        self.assertEqual(
            [(q["name"], q["department"], q["status"]) for q in data["quotations"]],
            [("QTN-1", "erp", "converted"), ("QTN-2", "dm", "open")],
        )
        quotes = data["period"]["quotes"]
        self.assertEqual(
            (quotes["count"], quotes["converted"], quotes["rate"]), (2, 1, 50)
        )
        self.assertEqual(quotes["by_department"]["erp"]["converted_amount"], 50000)
        # a lead sold both goes through the ERP chain
        rows = make_finance_director_rows(MONTH)
        rows["quotations"][1]["lead_type"] = "ERP + Digital Marketing"
        self.crm.lead_answers[METHOD] = rows
        self.assertEqual(report.get_report(MONTH)["quotations"][1]["department"], "erp")

    def test_an_invoice_without_a_cost_center_takes_its_clients_department(self):
        [invoice] = report.get_report(MONTH)["invoices"]
        self.assertEqual(invoice["department"], "erp")
        self.assertEqual(
            (invoice["net"], invoice["tax"], invoice["balance"]), (10000, 1800, 5900)
        )
        # half paid and past its due date on the 10th
        self.assertEqual(invoice["status"], "overdue")

    def test_an_invoices_revenue_is_in_the_same_department_as_the_invoice(self):
        rows = self.crm.lead_answers[METHOD]
        day = f"{MONTH}-20"
        # quoted to the lead the customer came from, invoiced on the main cost center
        rows["quotations"].append(
            {
                "name": "QTN-9",
                "customer": "LD-9",
                "customer_name": "Unicorn",
                "date": day,
                "amount": 7000,
                "status": "Expired",
                "lead_department": None,
                "lead_type": "ERP / Software",
            }
        )
        invoice = {
            "customer_name": "Unicorn",
            "posting_date": day,
            "due_date": day,
            "total": 8260,
            "outstanding": 0,
            "status": "Paid",
        }
        rows["invoices"] += [
            {
                **invoice,
                "name": "ACC-SINV-9",
                "customer": "C009",
                "lead": "LD-9",
                "net": 7000,
                "cost_center": "Main - TC",
                "item_cost_centers": ["Main - TC"],
            },
            # its items name the department though the invoice itself doesn't
            {
                **invoice,
                "name": "ACC-SINV-10",
                "customer": "C010",
                "lead": None,
                "net": 3000,
                "cost_center": "Main - TC",
                "item_cost_centers": ["Digital Marketing - TC"],
            },
        ]
        income = {"account": "Sales - TC", "root_type": "Income"}
        rows["period_ledger"] += [
            {
                **income,
                "cost_center": "Main - TC",
                "invoice_cost_center": "Main - TC",
                "customer": "C009",
                "lead": "LD-9",
                "amount": 7000,
            },
            {
                **income,
                "cost_center": "Digital Marketing - TC",
                "invoice_cost_center": "Main - TC",
                "customer": "C010",
                "lead": None,
                "amount": 3000,
            },
            # income from a journal names no client: common
            {**income, "cost_center": "Main - TC", "amount": 500},
        ]
        data = report.get_report(MONTH)
        departments = {i["name"]: i["department"] for i in data["invoices"]}
        self.assertEqual(departments["ACC-SINV-9"], "erp")
        self.assertEqual(departments["ACC-SINV-10"], "dm")
        revenue = {k: v["revenue"] for k, v in data["period"]["by_department"].items()}
        self.assertEqual(revenue, {"erp": 17000, "dm": 7000, "common": 500})
        review = self.slide(data, "review")
        [books] = [
            b
            for b in self.blocks(review, "review")
            if any(r["label"] == "ERP revenue" for r in b["rows"])
        ]
        [erp] = [r for r in books["rows"] if r["label"] == "ERP revenue"]
        self.assertEqual(erp["now"], "₹ 17,000")

    def test_each_invoice_and_bill_sits_in_its_own_band(self):
        data = report.get_report(MONTH)
        owed, bills = data["owed"], data["bills"]
        self.assertEqual(data["as_on"], "2026-11-30")
        self.assertEqual(owed["bands"]["1_30"]["amount"], 5900)
        self.assertEqual(owed["bands"]["31_60"]["amount"], 3000)
        self.assertEqual((owed["total"], owed["overdue"]), (8900, 8900))
        # suppliers grouped, overdue from the oldest bill
        landlord = bills["parties"][0]
        self.assertEqual(
            (
                landlord["name"],
                landlord["count"],
                landlord["outstanding"],
                landlord["oldest_due"],
                landlord["days"],
            ),
            ("Landlord", 2, 3500, "2026-11-01", 29),
        )
        self.assertEqual(bills["bands"]["not_due"]["amount"], 400)
        self.assertEqual(
            [line["invoice"] for line in data["new_bills"]],
            ["ACC-PINV-1", "ACC-PINV-2"],
        )

    def test_the_slides_follow_the_sample_in_order(self):
        data = report.get_report(MONTH)
        self.assertEqual(
            [s["title"] for s in data["slides"]],
            [
                "Total till date",
                "This month: November 2026",
                "Quotations by department",
                "Quotations this month",
                "Revenue, expense and profit",
                "Expense by type",
                "Expense entries this month",
                "Invoices and collections this month",
                "Overdue ageing: clients and suppliers",
                "Outstanding clients",
                "Outstanding suppliers",
                "Pending bills to pay",
                "Cash flow",
                "Monthly finance review",
            ],
        )
        tiles = self.blocks(self.slide(data, "till_date"), "tiles")[0]["tiles"]
        self.assertEqual(
            [t["label"] for t in tiles],
            [
                "Total quotations",
                "Converted",
                "Total revenue",
                "Total expense",
                "Net profit",
                "Clients owe us",
                "Pending bills to pay",
            ],
        )
        self.assertEqual([t["strong"] for t in tiles].index(True), 4)
        self.assertEqual(tiles[2]["value"], "₹ 1.12 L")

    def test_a_chart_without_data_keeps_its_box_and_says_so(self):
        rows = make_finance_director_rows(MONTH)
        rows["quotations"] = []
        self.crm.lead_answers[METHOD] = rows
        data = report.get_report(MONTH)
        [mix] = self.blocks(self.slide(data, "this_month"), "mix")
        self.assertEqual(mix["empty"], "No quotation in this period")
        charts = self.blocks(self.slide(data, "quotations_by_department"), "columns")
        self.assertEqual(
            [c["empty"] for c in charts], ["No quotation in this period"] * 2
        )

    def test_the_pdf_is_the_pages_slides(self):
        context, filename = self.pdf()
        self.assertEqual(filename, "finance-report-2026-11")
        html = render_finance_deck(context)
        for text in (
            "Total till date",
            "Monthly finance review",
            "Landlord",
            "Follow up first",
        ):
            self.assertIn(text, html)
        self.assertIn("Finance monthly report · TBO Test Co · November 2026", html)

    def test_a_long_list_carries_on_over_slides_with_each_slides_total(self):
        rows = make_finance_director_rows(MONTH)
        rows["payables"] = [
            {
                "supplier": f"S{i}",
                "supplier_name": f"Supplier {i}",
                "invoice": f"PINV-{i:03d}",
                "posting_date": "2026-06-01",
                "due_date": "2026-07-01",
                "outstanding": 100,
            }
            for i in range(60)
        ]
        self.crm.lead_answers[METHOD] = rows
        context, _filename = self.pdf()
        bills = [
            s
            for s in context["slides"]
            if s["title"].startswith("Pending bills to pay")
        ]
        self.assertGreater(len(bills), 1)
        self.assertEqual(bills[0]["title"], f"Pending bills to pay (1 of {len(bills)})")
        html = render_finance_deck({**context, "slides": bills})
        self.assertEqual(html.count("This page"), len(bills))
        for slide in bills:
            [table] = [b for b in slide["blocks"] if b["kind"] == "table"]
            self.assertLessEqual(table["y"] + table["h"], finance_director_deck.BOTTOM)

    def test_a_table_and_its_total_always_end_above_the_footer(self):
        deck = finance_director_deck
        row = [{"text": "x"}] * 3
        table = {
            "columns": [{"label": "a", "weight": 1, "align": ""}] * 3,
            "total": row,
        }
        for room in (deck.BOTTOM - deck.TOP, 300, 120):
            for count in range(1, 70):
                table["rows"] = [row] * count
                found = deck.table_pages(table, room)
                self.assertEqual(sum(len(p) for p in found), count)
                for n, places in enumerate(found):
                    lines = deck.page_lines(table, places, n == len(found) - 1)[0]
                    space = room if n == 0 else deck.BOTTOM - deck.TOP
                    self.assertLessEqual(deck.table_height(table, len(lines)), space)
                    self.assertTrue(places)

    def test_the_tax_is_named_for_the_companys_country(self):
        data = report.get_report(MONTH)
        invoices = self.slide(data, "invoices")
        [table] = self.blocks(invoices, "table")
        self.assertIn("GST", [c["label"] for c in table["columns"]])
        # only its country matters here, so without the roles a new company sets up
        division = frappe.get_doc(
            {
                "doctype": "HD Division",
                "name": "FINUAE-TEST",
                "division_code": "FINUAE",
                "division_name": "UAE",
                "country": "United Arab Emirates",
            }
        )
        division.db_insert()
        with patch.object(report, "active_division", return_value=division.name), patch(
            "helpdesk.api.finance_report.active_division", return_value=division.name
        ):
            data = report.get_report(MONTH)
        [table] = self.blocks(self.slide(data, "invoices"), "table")
        labels = [c["label"] for c in table["columns"]]
        self.assertIn("VAT", labels)
        self.assertNotIn("GST", labels)
        tiles = self.blocks(self.slide(data, "invoices"), "tiles")[0]["tiles"]
        self.assertEqual(tiles[0]["label"], "Invoiced including VAT")

    def test_salaries_added_up_on_the_erp_site_say_so(self):
        rows = make_finance_director_rows(MONTH)
        rows["expense_entries"][0].update(voucher_no=None, remarks="", grouped=3)
        self.crm.lead_answers[METHOD] = rows
        entry = report.get_report(MONTH)["expense_entries"][0]
        self.assertEqual(entry["details"], "Salaries, 3 entries added up")

    def test_the_pdf_holds_only_the_picked_pages(self):
        with patch.object(finance_director_deck, "send_deck") as send:
            listed = report.export_pdf(MONTH, outline=1)
            send.assert_not_called()
            picked = [p for p in listed if p["section"] in ("cash", "review")]
            report.export_pdf(MONTH, pages=",".join(p["id"] for p in picked))
        context = send.call_args.args[0]
        self.assertEqual(
            [s["title"] for s in context["slides"]],
            ["Cash flow", "Monthly finance review"],
        )

    def test_all_companies_asks_for_one(self):
        frappe.set_user("Administrator")
        make_division("FINDIR", "KSA")
        frappe.set_user(ACCOUNTANT)
        with patch("helpdesk.api.finance_report.active_division", return_value=None):
            data = report.get_report(MONTH)
            with self.assertRaises(frappe.ValidationError):
                report.export_pdf(MONTH)
        self.assertFalse(data["available"])
        self.assertIn("Pick a company", data["message"])
        self.assertEqual(self.crm.lead_calls, [])
