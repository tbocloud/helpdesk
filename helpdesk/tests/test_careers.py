import base64
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, today
from werkzeug.wrappers import Response

from helpdesk.api import careers
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import blank_pdf, make_careers_crm, render_careers, run_as_user

FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"


class TestCareers(FrappeTestCase):
    def setUp(self):
        careers.forget_openings()
        self.addCleanup(careers.forget_openings)
        self.crm = make_careers_crm()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.opening = self.crm.hr_rows["Job Opening"][0]

    def apply(self, **changes):
        application = {
            "opening": self.opening["name"],
            "applicant_name": "Asha Rao",
            "email": "asha@example.com",
            "phone": "+91 98765 43210",
            "resume_name": "../my cv.exe",
            "resume_base64": base64.b64encode(blank_pdf()).decode(),
            **changes,
        }
        return run_as_user("Guest", lambda: careers.apply(**application))

    def saved(self, method="frappe.client.insert"):
        return [c.kwargs for c in self.crm.call.call_args_list if c.args[0] == method]

    def test_only_open_published_openings_are_asked_for(self):
        careers.published_openings()
        filters = self.crm.get_list.call_args.args[2]
        self.assertIn(["publish", "=", 1], filters)
        self.assertIn(["status", "=", "Open"], filters)

    def test_past_closing_date_is_left_out(self):
        self.opening["closes_on"] = add_days(today(), -1)
        self.assertEqual(careers.published_openings(), [])

    def test_salary_shows_only_when_published(self):
        self.assertIsNone(careers.published_openings()[0]["salary"])
        self.opening["publish_salary_range"] = 1
        careers.forget_openings()
        self.assertIn("20,000", careers.published_openings()[0]["salary"])

    def test_failed_read_is_remembered(self):
        self.crm.get_list.side_effect = CRMError("down")
        for _visit in range(2):
            with self.assertRaises(careers.CareersUnavailableError):
                careers.published_openings()
        self.assertEqual(self.crm.get_list.call_count, 1)
        self.assertIn("right now", render_careers())

    def test_pages(self):
        self.opening["job_title"] = "Designer <b>"
        listed = render_careers()
        self.assertIn("Designer &lt;b&gt;", listed)
        self.assertIn("DIGITAL MARKETING<", listed)
        page = render_careers(self.opening["name"])
        self.assertIn("Design posters", page)
        self.assertNotIn("<script>alert(1)", page)
        self.assertIn('"@type":"JobPosting"', page.replace(" ", ""))
        self.assertIn("no longer open", render_careers("HR-OPN-HIDDEN"))

    def test_list_shows_a_summary_and_a_near_closing_date(self):
        self.opening["description"] = (
            "<p>Job description</p><p>Design <b>posters</b> &amp; reels<br>for our "
            f"clients {'every day ' * 30}</p>"
        )
        self.opening["closes_on"] = add_days(today(), 1)
        summary = careers.published_openings()[0]["summary"]
        self.assertTrue(summary.startswith("Design posters & reels for our clients"))
        self.assertLessEqual(len(summary), careers.MAX_SUMMARY)
        listed = render_careers()
        self.assertIn("Design posters &amp; reels", listed)
        self.assertIn("Closes tomorrow", listed)
        self.opening["closes_on"] = add_days(today(), 30)
        careers.forget_openings()
        self.assertNotIn("Closes ", render_careers())

    def test_the_website_gets_the_openings(self):
        self.opening["closes_on"] = add_days(today(), 1)
        answer = run_as_user("Guest", careers.openings)
        self.assertNotIn("unavailable", answer)
        job = answer["openings"][0]
        self.assertEqual((job["icon"], job["closes_soon"]), ("art", "Closes tomorrow"))
        self.assertNotIn("<script", job["description"])
        self.assertNotIn("lower_range", job)
        careers.forget_openings()
        self.crm.get_list.side_effect = CRMError("down")
        self.assertTrue(run_as_user("Guest", careers.openings)["unavailable"])

    def test_only_the_website_may_read_only_the_careers_calls(self):
        def allowed(origin, method):
            response = Response()
            request = SimpleNamespace(
                path=f"/api/method/{method}", headers={"Origin": origin}
            )
            careers.allow_website(response, request)
            return response.headers.get("Access-Control-Allow-Origin")

        site = "https://teambackoffice.com"
        for method in careers.WEBSITE_METHODS:
            self.assertEqual(allowed(site, method), site)
            self.assertIsNone(allowed("https://evil.example", method))
            self.assertIsNone(allowed(None, method))
        self.assertIsNone(allowed(site, "frappe.client.get_list"))
        self.assertIn(
            "helpdesk.api.careers.allow_website", frappe.get_hooks("after_request")
        )

    def test_application_is_saved_with_its_cv(self):
        self.assertEqual(self.apply(), {"ok": True, "resume_saved": True})
        doc = self.saved()[0]["doc"]
        self.assertEqual(doc["job_title"], self.opening["name"])
        self.assertEqual(doc["email_id"], "asha@example.com")
        self.assertEqual(doc["source"], careers.SOURCE)
        cv = self.saved("frappe.client.attach_file")[0]
        self.assertEqual(cv["is_private"], 1)
        self.assertTrue(cv["filename"].endswith(".pdf"))
        self.assertNotIn("/", cv["filename"])

    def test_application_stands_when_the_cv_fails(self):
        self.crm.failing_methods.add("frappe.client.attach_file")
        self.assertEqual(self.apply(), {"ok": True, "resume_saved": False})

    def test_refused_applications(self):
        text = base64.b64encode(b"just text").decode()
        for changes in (
            {"applicant_name": " "},
            {"email": "nobody"},
            {"phone": "call me"},
            {"phone": " "},
            {"phone": None},
            {"resume_base64": ""},
            {"resume_base64": text},
            {"opening": "HR-OPN-HIDDEN"},
        ):
            with self.subTest(changes), self.assertRaises(frappe.ValidationError):
                self.apply(**changes)
        self.assertEqual(self.saved(), [])

    def test_oversized_cv_is_refused(self):
        with patch.object(careers, "MAX_RESUME_BYTES", 10):
            with self.assertRaises(frappe.ValidationError):
                self.apply()

    def test_a_bot_is_answered_but_nothing_is_saved(self):
        self.assertTrue(self.apply(website="spam.example")["ok"])
        self.assertEqual(self.saved(), [])
