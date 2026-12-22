"""Every company is on one ERP site, the CRM connection's (docs/companies.md): a call made
on someone's behalf asks it as them, call back times are its clock time, and a saved API
secret is only sent to the site it was given for."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk import daily_sales_report
from helpdesk.api import leads as leads_api
from helpdesk.integrations.crm import leads as crm_leads
from helpdesk.integrations.crm.leads import LeadsUnavailableError
from helpdesk.test_utils import FakeCRM, hold_commits

RIYADH = "Asia/Riyadh"


class TestTheSiteAsked(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.crm = FakeCRM()
        self.crm.lead_answers["get_daily_report"] = {}

    def test_the_one_site_is_asked_as_the_person(self):
        with patch.object(crm_leads, "crm_client", return_value=self.crm) as site:
            crm_leads.call("get_daily_report", acting_user="manager@example.com")

        site.assert_called_once_with()
        self.assertEqual(
            self.crm.lead_calls[0][2]["acting_user"], "manager@example.com"
        )

    def test_the_daily_report_says_once_when_the_erp_site_is_down(self):
        frappe.db.set_single_value(
            daily_sales_report.SETTINGS, "send_daily_sales_report", 1
        )
        down = LeadsUnavailableError("The ERP site isn't answering.")
        with patch.object(daily_sales_report, "leads_on", return_value=True), patch(
            "helpdesk.recurrence.working_day_checker", return_value=lambda day: True
        ), patch.object(
            daily_sales_report,
            "recipients",
            return_value=["a@example.com", "b@example.com"],
        ), patch.object(
            daily_sales_report, "call_if_deployed", side_effect=down
        ) as asked, patch.object(
            daily_sales_report, "send_report"
        ) as sent, patch(
            "frappe.log_error"
        ) as logged:
            daily_sales_report.run()

        # asked as each manager, whoever the job runs as
        self.assertEqual(
            [c.kwargs["acting_user"] for c in asked.call_args_list],
            ["a@example.com", "b@example.com"],
        )
        sent.assert_not_called()
        self.assertEqual(
            [c.kwargs["title"] for c in logged.call_args_list],
            ["Daily sales report not sent: ERP site unavailable"],
        )


class TestCallBackTimes(FrappeTestCase):
    """The ERP site takes a call back time as its own clock time (`erp_time_zone`); the
    browser may be in another zone (a salesperson in Riyadh)."""

    def setUp(self):
        patcher = patch.object(leads_api, "erp_time_zone", return_value=RIYADH)
        patcher.start()
        self.addCleanup(patcher.stop)

    def riyadh_now(self) -> datetime:
        return datetime.now(ZoneInfo(RIYADH)).replace(
            tzinfo=None, second=0, microsecond=0
        )

    def test_a_moment_from_the_browser_becomes_the_sites_clock_time(self):
        in_an_hour = datetime.now(timezone.utc) + timedelta(hours=1)

        wall = leads_api.erp_wall_time(in_an_hour.isoformat().replace("+00:00", "Z"))

        expected = self.riyadh_now() + timedelta(hours=1)
        self.assertEqual(wall, expected.strftime("%Y-%m-%d %H:%M:%S"))

    def test_an_hour_ahead_in_riyadh_is_in_the_future_though_india_is_later(self):
        # an hour from now in Riyadh is still earlier than now in India (2.5 hours ahead)
        soon = (self.riyadh_now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")

        self.assertEqual(leads_api.erp_wall_time(soon), soon)

    def test_a_time_already_past_there_is_refused(self):
        past = datetime.now(timezone.utc) - timedelta(minutes=30)
        with self.assertRaises(frappe.ValidationError):
            leads_api.erp_wall_time(past.isoformat())
        with self.assertRaises(frappe.ValidationError):
            leads_api.erp_wall_time(
                (self.riyadh_now() - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
            )


class TestSecretGoesOnlyWhereItWasGiven(FrappeTestCase):
    """Agent Managers may edit the CRM settings: they mustn't be able to point a saved
    secret at a server of their own."""

    def setUp(self):
        hold_commits(self)

    def test_the_crm_connection_moved_elsewhere_needs_its_secret_again(self):
        settings = frappe.get_doc("HD CRM Settings")
        settings.update(
            {
                "site_url": "https://crm.example",
                "api_key": "key",
                "api_secret": "secret",
            }
        )
        settings.save(ignore_permissions=True)

        settings = frappe.get_doc("HD CRM Settings")
        settings.site_url = "https://attacker.example"
        with self.assertRaises(frappe.ValidationError):
            settings.save(ignore_permissions=True)

        settings = frappe.get_doc("HD CRM Settings")
        settings.site_url = "http://crm.example"
        with self.assertRaises(frappe.ValidationError):
            settings.save(ignore_permissions=True)
