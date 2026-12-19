from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, get_first_day, getdate, today
from openpyxl import load_workbook

from helpdesk.api import hr_recruitment
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_hrms_recruitment_rows,
    render_deck,
    run_as_user,
)

HR = "hr-rec-hr@example.com"
OTHER = "hr-rec-other@example.com"
OUTSIDER = "hr-rec-outsider@example.com"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"


class TestHrRecruitment(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(HR, "Hira", "HR")
        frappe.get_doc("User", HR).add_roles("Agent Manager")
        create_agent(OTHER, "Omid", "Other")
        create_agent(OUTSIDER, "Omar", "Outsider")
        enable_leads()
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.first = get_first_day(getdate(today()))
        self.month = str(self.first)[:7]
        self.crm.hr_rows = make_hrms_recruitment_rows(self.first, HR, OTHER)

    def report(self, month=None):
        return run_as_user(HR, lambda: hr_recruitment.get_report(month or self.month))

    def test_only_hr_and_managers_see_it(self):
        for call in (
            lambda: hr_recruitment.get_report(self.month),
            lambda: hr_recruitment.export_excel(self.month),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, call)

    def test_the_month_against_the_month_before(self):
        report = self.report()
        s = report["summary"]
        self.assertEqual(
            (s["openings"], s["new_openings"], s["closed_openings"], s["vacancies"]),
            (2, 1, 0, 3),
        )
        self.assertEqual(
            (s["applicants"], s["interviews"], s["interviewed"]), (2, 2, 2)
        )
        self.assertEqual((s["cleared"], s["interview_waiting"]), (1, 1))
        self.assertEqual((s["offers"], s["accepted"], s["acceptance_pct"]), (1, 1, 100))
        self.assertEqual(s["joined"], 1)

        before = report["previous"]
        # Support was open last month until it closed; QA wasn't posted yet
        self.assertEqual((before["openings"], before["closed_openings"]), (2, 1))
        self.assertEqual((before["applicants"], before["interviews"]), (1, 1))
        self.assertEqual(before["offers"], 0)
        self.assertIsNone(before["acceptance_pct"])

    def test_by_vacancy_recruiter_and_source(self):
        report = self.report()
        dev = next(r for r in report["by_opening"] if r["opening"] == "REC-DEV")
        # Chen applied last month, but this month's offer and joining count for Developer
        self.assertEqual(
            [
                dev[k]
                for k in ("applicants", "interviews", "offers", "accepted", "joined")
            ],
            [1, 1, 1, 1, 1],
        )
        self.assertNotIn("REC-SUP", [r["opening"] for r in report["by_opening"]])

        hira = report["by_recruiter"][0]
        self.assertEqual(hira["name"], "Hira HR")
        self.assertEqual(
            (hira["applicants"], hira["interviews"], hira["offers"]), (1, 1, 1)
        )
        self.assertEqual(
            {r["source"]: r["applicants"] for r in report["by_source"]},
            {"Referral": 1, "Website": 1},
        )

    def test_the_month_lists_every_record(self):
        report = self.report()
        asha = next(i for i in report["interviews"] if i["job_applicant"] == "APP-ASHA")
        self.assertEqual(
            (asha["applicant_name"], asha["opening"], asha["time"]),
            ("Asha", "Developer", "10:00–10:30"),
        )
        self.assertEqual([o["applicant_name"] for o in report["offers"]], ["Chen"])
        self.assertEqual(report["joined"][0]["opening"], "Developer")
        self.assertEqual(
            sorted(a["applicant_name"] for a in report["applicants"]), ["Asha", "Ben"]
        )

    def test_last_month_is_its_own_report(self):
        month = str(get_first_day(add_months(self.first, -1)))[:7]
        s = self.report(month)["summary"]
        self.assertEqual((s["applicants"], s["joined"]), (1, 0))

    def test_without_hrms_or_the_erp_site_it_says_why(self):
        self.crm.hr_rows = {}
        self.assertIn("HRMS", self.report()["missing"])
        self.crm.hr_error = CRMError("ERP is down")
        self.assertIn("ERP site", self.report()["error"])

    def test_the_excel_has_a_sheet_per_section(self):
        run_as_user(HR, lambda: hr_recruitment.export_excel(self.month))
        self.assertEqual(
            frappe.response.filename, f"recruitment-report-{self.month}.xlsx"
        )
        book = load_workbook(BytesIO(frappe.response.filecontent))
        self.assertEqual(
            book.sheetnames,
            [
                "Summary",
                "By vacancy",
                "By recruiter",
                "By source",
                "Applicants",
                "Interviews",
                "Offers",
                "Joined",
            ],
        )
        summary = {
            row[0]: row[1:] for row in book["Summary"].iter_rows(values_only=True)
        }
        self.assertEqual(summary["Applicants"], (2, 1))
        self.assertEqual(summary["Offer acceptance"][0], "100%")

    def test_the_pdf_is_a_slide_deck(self):
        with patch.object(hr_recruitment.slides, "send_deck") as send:
            run_as_user(HR, lambda: hr_recruitment.export_pdf(self.month))
        deck, title, filename = send.call_args.args
        self.assertEqual(filename, f"recruitment-report-{self.month}")
        html = render_deck(deck, title)
        for text in ("At a glance", "By vacancy", "By recruiter", "Asha", "Chen"):
            self.assertIn(text, html)
