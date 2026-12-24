from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, fmt_money, getdate, nowdate

from helpdesk import sales_motivation
from helpdesk.api import sales_targets as api
from helpdesk.test_utils import (
    FakeCRM,
    enable_leads,
    hold_commits,
    make_presales_executive,
    make_sales_head,
    make_sales_target,
)

HEAD = "head@motivation.example"
PERSON = "arun@motivation.example"
OTHER = "fidha@motivation.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
THIS_MONTH = getdate(nowdate()).strftime("%Y-%m")
NEXT_MONTH = add_months(getdate(nowdate()), 1).strftime("%Y-%m")


def amount(value: float, measure: str = "invoiced") -> list[dict]:
    return [
        {
            "criterion": "Target Amount",
            "value_type": "Amount",
            "target": value,
            "measure": measure,
        },
        {
            "criterion": "Client Meeting",
            "value_type": "Number",
            "target": 5,
            "measure": "meetings",
        },
    ]


class TestSalesMotivation(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        make_sales_head(HEAD, "Hana Head")
        make_presales_executive(PERSON, "Arun Babu")
        make_presales_executive(OTHER, "Fidha V")
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers["get_overview"] = {"totals": {"meetings": 2}}
        self.crm.lead_answers["get_proposal_money"] = {"totals": {"invoiced": 240000}}
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(HEAD)

    def mails(self):
        with patch("frappe.sendmail") as sendmail:
            frappe.set_user("Administrator")
            sales_motivation.send_motivation_mails()
        return {c.kwargs["recipients"][0]: c.kwargs for c in sendmail.call_args_list}

    def test_each_salesperson_hears_target_achieved_pending_and_days_left(self):
        make_sales_target(PERSON, THIS_MONTH, amount(300000))
        mail = self.mails()[PERSON]
        self.assertIn("Keep Going, Arun!", mail["subject"])
        self.assertIn("Days Left", mail["subject"])
        frappe.set_user("Administrator")
        for figure in (300000, 240000, 60000):
            self.assertIn(fmt_money(figure, 0, api.currency()), mail["message"])
        self.assertIn("/helpdesk/sales/dashboard", mail["message"])

    def test_a_reached_target_is_congratulated(self):
        make_sales_target(PERSON, THIS_MONTH, amount(200000))
        mail = self.mails()[PERSON]
        self.assertIn("Target Achieved, Arun!", mail["subject"])
        self.assertIn("Congratulations!", mail["message"])

    def test_no_mail_without_a_revenue_target_or_readable_figures(self):
        # only a meetings target: nothing to say about revenue
        make_sales_target(OTHER, THIS_MONTH, amount(0)[1:])
        # next month's target isn't this month's
        make_sales_target(PERSON, NEXT_MONTH, amount(300000))
        self.assertEqual(self.mails(), {})
        # an ERP site that doesn't count invoiced money: no mail rather than a wrong one
        make_sales_target(PERSON, THIS_MONTH, amount(300000))
        self.crm.lead_answers["get_proposal_money"] = {"totals": {}}
        self.assertEqual(self.mails(), {})

    def test_a_period_target_sums_the_months_it_touches(self):
        make_sales_target(PERSON, THIS_MONTH, amount(300000))
        make_sales_target(OTHER, THIS_MONTH, amount(100000))
        make_sales_target(PERSON, NEXT_MONTH, amount(50000))
        today = nowdate()
        self.assertEqual(api.get_period_target(today, today)["target"], 400000)
        self.assertEqual(
            api.get_period_target(today, today, owner=PERSON)["target"], 300000
        )
        end = str(add_months(getdate(today), 1))
        self.assertEqual(
            api.get_period_target(today, end, owner=PERSON)["target"], 350000
        )
        frappe.set_user(PERSON)
        with self.assertRaises(frappe.PermissionError):
            api.get_period_target(today, today)
