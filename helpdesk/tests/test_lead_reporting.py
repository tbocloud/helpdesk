from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_datetime, getdate

from helpdesk.api import lead_reporting as settings_api
from helpdesk.crm_dashboard import sync
from helpdesk.helpdesk.doctype.hd_crm_source.hd_crm_source import HDCRMSource
from helpdesk.integrations.crm.client import CRMClient
from helpdesk.patches.v16_0_3 import companies_on_one_erp_site as companies_patch
from helpdesk.test_utils import (
    FakeCRMSite,
    fill_crm_site,
    hold_commits,
    make_crm_source,
    make_division,
    make_old_crm_source,
    make_sales_employee,
)

LEAD = "HD CRM Report Lead"
SOURCE = "Test Source"
ANN = "ann.crmdash@example.com"
BOB = "bob.crmdash@example.com"
VIEWER = "viewer.crmdash@example.com"
TABLES = (
    "HD Division Member",
    "HD Division",
    "HD Company Role",
    "HD Company Role Permission",
    LEAD,
    "HD CRM Status Map",
    "HD CRM Source",
)


class LeadReportingCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user("Administrator")
        for table in TABLES:
            frappe.db.delete(table)
        frappe.db.set_single_value("HD CRM Settings", "dashboard_currency", "INR")
        self.site = FakeCRMSite()
        # the setup and the settings page both read the CRM connection
        for target in (
            patch.object(HDCRMSource, "client", lambda doc: self.site),
            patch.object(CRMClient, "from_settings", lambda *a, **k: self.site),
        ):
            target.start()
            self.addCleanup(target.stop)
        # nothing here may reach a real queue; tests run the jobs themselves
        enqueue = patch.object(frappe, "enqueue")
        self.enqueue = enqueue.start()
        self.addCleanup(enqueue.stop)
        # a failed sync rolls back its work; the test's one transaction must survive that
        rollback = patch.object(frappe.db, "rollback")
        rollback.start()
        self.addCleanup(rollback.stop)
        self.today = getdate()

    def sync(self, source: str = SOURCE, full: bool = False):
        sync.run_job(source, full=full)

    def lead(self, name: str, source: str = SOURCE):
        return frappe.get_doc(LEAD, f"{source}::{name}")


class TestLeadReportingSync(LeadReportingCase):
    def test_sync_copies_the_mapped_fields_and_counts_each_status_once(self):
        make_crm_source(company_label="Head Office")
        fill_crm_site(self.site, self.today)
        self.sync()

        won = self.lead("L2")
        self.assertEqual(
            (won.company, won.branch, won.lead_owner, won.status, won.category),
            ("Acme", "North", ANN, "Won", "Won"),
        )
        self.assertEqual((won.won_value, won.expected_revenue), (500, 600))
        self.assertEqual(won.closing_days, 10)
        self.assertEqual(
            won.employee, ANN, "the owner is the employee when none is mapped"
        )
        # no company on the lead: the source's own
        self.assertEqual(self.lead("L5").company, "Head Office")
        self.assertEqual(
            self.lead("L5").category, "", "an unmapped status counts nowhere"
        )
        self.assertEqual(
            frappe.db.get_value("HD CRM Source", SOURCE, "leads_synced"), 5
        )
        self.assertEqual(
            frappe.db.get_value("HD CRM Source", SOURCE, "last_sync_status"), "OK"
        )

    def test_a_sync_reads_only_changes_and_a_full_one_drops_deleted_leads(self):
        make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()
        cursor = frappe.db.get_value("HD CRM Source", SOURCE, "sync_cursor")

        self.site.put("L1", status="Won", won=900)
        self.site.remove("L3")
        self.sync()
        since = str(add_to_date(get_datetime(cursor), seconds=-60))
        self.assertEqual(self.site.pages[-1]["filters"], [["modified", ">=", since]])
        self.assertEqual(self.lead("L1").category, "Won")
        self.assertTrue(
            frappe.db.exists(LEAD, f"{SOURCE}::L3"), "only a full sync drops"
        )

        self.sync(full=True)
        self.assertFalse(frappe.db.exists(LEAD, f"{SOURCE}::L3"))
        self.assertEqual(frappe.db.count(LEAD), 4)

    def test_a_new_status_mapping_recounts_without_reading_the_source(self):
        source = make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()
        pages = len(self.site.pages)

        source.append("status_map", {"status": "Demo Demanded", "category": "Open"})
        source.save()
        sync.recompute_source(SOURCE)

        self.assertEqual(self.lead("L5").category, "Open")
        self.assertEqual(len(self.site.pages), pages, "the source wasn't read")

    def test_a_failed_sync_is_recorded_and_logged_once_per_outage(self):
        make_crm_source()
        self.site.down = True
        before = frappe.db.count("Error Log")

        self.sync()
        self.sync()

        source = frappe.get_doc("HD CRM Source", SOURCE)
        self.assertEqual(source.last_sync_status, "Failed")
        self.assertIn("down", source.last_error)
        self.assertEqual(frappe.db.count("Error Log"), before + 1)

        self.site.down = False
        self.sync()
        self.assertEqual(
            frappe.db.get_value("HD CRM Source", SOURCE, "last_sync_status"), "OK"
        )

    def test_a_lead_doctype_the_site_lacks_fails_the_sync_and_keeps_the_copy(self):
        make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()
        frappe.db.set_value("HD CRM Source", SOURCE, "lead_doctype", "CRM Lead")

        self.sync(full=True)

        source = frappe.get_doc("HD CRM Source", SOURCE)
        self.assertEqual(source.last_sync_status, "Failed")
        self.assertIn("CRM Lead", source.last_error)
        self.assertEqual(frappe.db.count(LEAD), 5, "an unread site drops nothing")

    def test_a_full_read_asked_for_during_a_sync_is_queued_on_its_own(self):
        make_crm_source()
        sync.enqueue_sync(SOURCE)
        sync.enqueue_sync(SOURCE, full=True)
        ids = [c.kwargs["job_id"] for c in self.enqueue.call_args_list]
        self.assertEqual(len(set(ids)), 2, "neither swallows the other")

    def test_a_sync_recounts_only_the_leads_it_read(self):
        make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()
        # a sync re-reads the minute before its cursor; move the cursor well past L3
        self.site.clock += timedelta(minutes=5)
        self.site.put("L1", status="Contacted")
        self.sync()
        # a mark on a lead the next sync won't read stays: it isn't counted again
        frappe.db.set_value(LEAD, f"{SOURCE}::L3", "lead_source", "untouched")
        self.site.clock += timedelta(minutes=5)
        self.site.put("L1", status="Won", won=900)

        self.sync()

        self.assertEqual(self.lead("L1").category, "Won")
        self.assertEqual(self.lead("L3").lead_source, "untouched")


class TestLeadReportingSettings(LeadReportingCase):
    def test_a_source_refuses_mappings_that_make_no_sense(self):
        with self.assertRaisesRegex(frappe.ValidationError, "both"):
            make_crm_source(branch_field="company")
        with self.assertRaisesRegex(frappe.ValidationError, "lead status"):
            make_crm_source(status_field="")
        with self.assertRaisesRegex(frappe.ValidationError, "isn't a field name"):
            make_crm_source(team_field="Team Name")
        with self.assertRaisesRegex(frappe.ValidationError, "mapped twice"):
            make_crm_source(status_map=[{"status": "New", "category": "Open"}] * 2)
        # one amount field for both, and the owner as the employee, are fine
        make_crm_source(expected_revenue_field="won", employee_field="lead_owner")

    def test_the_site_has_one_setup(self):
        make_crm_source()
        with self.assertRaisesRegex(frappe.ValidationError, "keep one"):
            make_crm_source("Other")

    def test_the_company_field_is_required(self):
        with self.assertRaisesRegex(frappe.ValidationError, "company"):
            make_crm_source(company_field="")

    def test_saving_checks_the_mapping_against_the_sites_fields(self):
        source = make_crm_source()
        with self.assertRaisesRegex(frappe.ValidationError, "has no field nope"):
            settings_api.save_source({"team_field": "nope"})
        with self.assertRaisesRegex(frappe.ValidationError, "Currency field"):
            settings_api.save_source({"team_field": "annual_revenue"})

        self.site.down = True
        saved = settings_api.save_source({"team_field": "team"})
        self.assertIn("couldn't be checked", saved["warning"])
        self.assertEqual(source.reload().team_field, "team")

    def test_the_page_gets_the_setup_or_none(self):
        self.assertIsNone(settings_api.get_reporting()["source"])
        make_crm_source()
        self.assertEqual(settings_api.get_reporting()["source"]["name"], SOURCE)

    def test_history_says_who_changed_what(self):
        make_crm_source()
        # Frappe keeps no versions in tests unless told to
        with patch.dict(frappe.flags, {"in_test": False}):
            settings_api.save_source({"sync_every": "Daily"})
        history = settings_api.get_history("HD CRM Source", SOURCE)
        self.assertIn("Daily", history["changes"][0]["lines"][0])
        self.assertEqual(history["changes"][0]["by"], "Administrator")

    def test_only_super_admins_change_the_sites(self):
        make_crm_source()
        make_sales_employee(VIEWER, "Vee Viewer")
        frappe.set_user(VIEWER)
        for call in (
            settings_api.get_reporting,
            lambda: settings_api.save_source({"sync_every": "Daily"}),
            lambda: settings_api.set_currency("USD"),
        ):
            with self.assertRaises(frappe.PermissionError):
                call()


class TestLeadMoneyByCompany(LeadReportingCase):
    def test_each_leads_money_is_at_its_companys_rate(self):
        make_division("IND", "India", erp_company="Acme", exchange_rate=1)
        make_division(
            "KSA", "KSA", erp_company="Beta", exchange_rate=22, currency="SAR"
        )
        make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()

        self.assertEqual(
            self.lead("L2").won_value, 500, "Acme is in the reporting currency"
        )
        self.assertEqual(self.lead("L4").won_value, 300 * 22, "Beta at its rate")

    def test_a_new_rate_recounts_the_copy(self):
        ksa = make_division("KSA", "KSA", erp_company="Beta", exchange_rate=22)
        make_crm_source()
        fill_crm_site(self.site, self.today)
        self.sync()

        ksa.exchange_rate = 23
        ksa.save()
        self.assertIn(
            "crm_dashboard::recount::" + SOURCE,
            [c.kwargs.get("job_id") for c in self.enqueue.call_args_list],
        )
        sync.recompute_source(SOURCE)
        self.assertEqual(self.lead("L4").won_value, 300 * 23)


class TestCompaniesOnOneERPSitePatch(FrappeTestCase):
    """Moving to companies on one ERP site keeps one lead reporting setup, the one on the
    CRM connection, and never throws away every setup when none was marked so."""

    def setUp(self):
        hold_commits(self)
        if not frappe.db.has_column("HD CRM Source", "site_url"):
            self.skipTest("the table no longer has the old columns")
        for table in ("HD CRM Source", "HD CRM Status Map", "HD CRM Report Lead"):
            frappe.db.delete(table)
        frappe.db.set_single_value(
            "HD CRM Settings", "site_url", "https://tbo.teambackoffice.com"
        )
        # the doctypes it drops are gone here already, and DDL would commit the test
        removed = patch.object(companies_patch, "REMOVED", ())
        removed.start()
        self.addCleanup(removed.stop)

    def left(self) -> dict:
        return dict(
            frappe.db.sql(
                "select source, count(*) from `tabHD CRM Report Lead` group by source"
            )
        )

    def test_the_setup_on_the_crm_connections_own_url_is_kept_with_its_copy(self):
        make_old_crm_source("India", "http://localhost:8001", leads=3)
        make_old_crm_source("TBO", "https://TBO.teambackoffice.com/", leads=2)
        make_old_crm_source("KSA", "https://erp.teambackoffice.com", enabled=0, leads=1)
        companies_patch.execute()
        self.assertEqual(frappe.get_all("HD CRM Source", pluck="name"), ["TBO"])
        self.assertEqual(self.left(), {"TBO": 2})
        source = frappe.db.get_value(
            "HD CRM Source", "TBO", ["sync_cursor", "company_field"], as_dict=True
        )
        self.assertEqual(
            (source.sync_cursor or "", source.company_field), ("", "company")
        )
        self.assertTrue(frappe.db.exists("HD CRM Status Map", {"parent": "TBO"}))

    def test_one_marked_for_the_crm_connection_wins(self):
        make_old_crm_source("India", use_crm_connection=1, leads=1)
        make_old_crm_source("TBO", "https://tbo.teambackoffice.com", leads=2)
        companies_patch.execute()
        self.assertEqual(frappe.get_all("HD CRM Source", pluck="name"), ["India"])
        self.assertEqual(self.left(), {"India": 1})

    def test_with_none_on_it_the_busiest_enabled_setup_stays_without_its_copy(self):
        make_old_crm_source("India", "http://localhost:8001", leads=3)
        make_old_crm_source("KSA", "https://erp.teambackoffice.com", enabled=0, leads=5)
        companies_patch.execute()
        self.assertEqual(frappe.get_all("HD CRM Source", pluck="name"), ["India"])
        # another site's leads: the next sync reads the CRM connection's instead
        self.assertEqual(self.left(), {})
        self.assertTrue(frappe.db.exists("HD CRM Status Map", {"parent": "India"}))
        self.assertFalse(frappe.db.exists("HD CRM Status Map", {"parent": "KSA"}))
