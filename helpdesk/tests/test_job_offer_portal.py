import re
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime, today
from frappe.website.serve import get_response_content

from helpdesk.api import hr_offer_email
from helpdesk.api import job_offer_portal as portal
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    fake_erp_offer,
    hold_commits,
    run_as_user,
)
from helpdesk.www import job_offer

HR = "offer-portal-hr@example.com"
OUTSIDER = "offer-portal-outsider@example.com"
OFFER = "HR-OFF-PORTAL"
MAIL = ("asha@example.com", "Job offer", "Dear Asha")
DETAILS = {
    "first_name": "Asha",
    "last_name": "Rao",
    "gender": "Female",
    "date_of_birth": "1998-04-12",
    "cell_number": "+91 9800000000",
    "current_address": "12 Lake Road",
    "permanent_address": "12 Lake Road",
    "person_to_be_contacted": "Ravi Rao",
    "relation": "Father",
    "emergency_phone_number": "+91 9800000001",
}


class TestJobOfferPortal(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(HR, "Hira", "HR")
        frappe.get_doc("User", HR).add_roles("Agent Manager")
        create_agent(OUTSIDER, "Omar", "Outsider")
        enable_leads()
        self.crm = FakeCRM()
        self.offer = fake_erp_offer(self.crm, OFFER)
        self.crm.lead_answers["search_hr_link"] = [
            {"value": "Male", "label": "Male"},
            {"value": "Female", "label": "Female"},
        ]
        self.crm.lead_answers["save_joining_details"] = {"name": OFFER}
        self.crm.lead_answers["get_hr_file"] = (b"%PDF-1.4", "application/pdf")
        self.start(
            patch(
                "helpdesk.integrations.crm.client.CRMClient.from_settings",
                return_value=self.crm,
            )
        )
        self.start(patch("helpdesk.api.hr_offer_email.check_can_send"))
        self.start(
            patch(
                "helpdesk.api.hr_hiring.document_file",
                side_effect=lambda html, title: (f"{title}.pdf", html.encode()),
            )
        )
        self.sendmail = self.start(patch("frappe.sendmail"))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    # --- steps, as HR or the applicant takes them ---

    def as_hr(self, method, *args):
        return run_as_user(HR, lambda: method(OFFER, *args))

    def sent(self) -> str:
        """The offer emailed; the token of the link in the email."""
        self.as_hr(hr_offer_email.send_offer, *MAIL)
        return self.token()

    def token(self) -> str:
        message = self.sendmail.call_args.kwargs["message"]
        return re.search(r"/job-offer\?token=([\w-]+)", message).group(1)

    @staticmethod
    def as_guest(method, *args):
        return run_as_user("Guest", lambda: method(*args))

    @staticmethod
    def page(token):
        # set as the guest: switching user empties the request's form_dict
        frappe.form_dict["token"] = token
        return job_offer.get_context(frappe._dict())

    def kept(self):
        return frappe.get_doc("HD Job Offer Letter", OFFER)

    def calls(self, name: str) -> list[dict]:
        return [
            params for called, _post, params in self.crm.lead_calls if called == name
        ]

    # --- the link ---

    def test_only_the_latest_open_link_works(self):
        first = self.sent()
        self.assertEqual(self.as_guest(portal.page_data, first)["state"], "offer")
        self.assertNotIn(first, frappe.as_json(self.kept().as_dict()))
        # the page is the offer's company's, not the hub's
        page = self.as_guest(self.page, first)
        company = self.as_guest(portal.page_data, first)["company"]
        self.assertTrue(company)
        self.assertEqual(page.brand_name, company)
        second = self.sent()
        for token in (first, "", "x" * 43):
            self.assertEqual(self.as_guest(portal.page_data, token)["state"], "invalid")
            with self.assertRaises(frappe.PermissionError):
                self.as_guest(portal.answer_offer, token, True)
        self.kept().db_set("link_expires_on", add_days(now_datetime(), -1))
        self.assertEqual(self.as_guest(portal.page_data, second)["state"], "expired")
        for method, args in (
            (portal.offer_pdf, ()),
            (portal.answer_offer, (True,)),
            (portal.save_details, (DETAILS,)),
        ):
            with self.assertRaises(frappe.PermissionError):
                self.as_guest(method, second, *args)
        self.assertEqual(self.offer["status"], "Awaiting Response")

    def test_the_page_renders_and_shows_the_letter_that_was_sent(self):
        token = self.sent()

        def page() -> str:
            frappe.form_dict.token = token
            return get_response_content("job-offer")

        html = self.as_guest(page)
        self.assertRegex(html, r'"state": ?"offer"')
        self.assertIn("Sales Executive", html)
        self.as_guest(portal.offer_pdf, token)
        self.assertEqual(frappe.response.filecontent, b"%PDF-1.4")
        asked = self.calls("get_hr_file")[-1]
        self.assertEqual(asked["file_url"], "/private/files/offer.pdf")
        self.assertEqual(asked["acting_user"], HR)

    # --- the answer ---

    def test_accepting_leads_to_the_details_which_go_only_to_the_erp(self):
        token = self.sent()
        page = self.as_guest(portal.answer_offer, token, True)
        self.assertEqual(self.offer["status"], "Accepted")
        saved = self.calls("save_hr_doc")[-1]
        self.assertEqual((saved["action"], saved["acting_user"]), ("Update", HR))
        self.assertEqual(page["state"], "details")
        about = {f["name"]: f for f in page["sections"][0]["fields"]}
        self.assertEqual(about["first_name"]["value"], "Asha")
        self.assertEqual(about["gender"]["options"], ["Female", "Male"])
        self.assertEqual(self.sendmail.call_args.kwargs["recipients"], [HR])
        # a second click changes nothing
        self.as_guest(portal.answer_offer, token, False)
        self.assertEqual(self.offer["status"], "Accepted")

        for wrong in (
            {"first_name": " "},
            {"cell_number": "call me"},
            {"date_of_birth": "2999-01-01"},
            {"date_of_birth": "soon"},
            {"blood_group": "Z"},
            {"relation": "x" * 141},
        ):
            with self.assertRaises(frappe.ValidationError):
                self.as_guest(portal.save_details, token, {**DETAILS, **wrong})
        self.assertFalse(self.calls("save_joining_details"))

        page = self.as_guest(
            portal.save_details, token, {**DETAILS, "status": "Left", "bank_name": ""}
        )
        self.assertEqual(page["state"], "done")
        sent = self.calls("save_joining_details")[-1]
        self.assertEqual((sent["job_offer"], sent["acting_user"]), (OFFER, HR))
        self.assertEqual(sent["details"], DETAILS)
        # nothing of them stays on the hub, in the page or in HR's email
        kept = frappe.as_json(self.kept().as_dict())
        told = frappe.as_json(self.sendmail.call_args.kwargs)
        for text in (kept, told, frappe.as_json(page)):
            self.assertNotIn("Lake Road", text)
            self.assertNotIn("9800000000", text)
        letter = self.as_hr(hr_offer_email.get_offer_letter)
        self.assertTrue(letter["details"]["received_on"])
        self.assertIsNone(letter["answer"]["by"])

    def test_declining_and_offers_that_cant_be_answered(self):
        token = self.sent()
        self.offer["offer_valid_till"] = add_days(today(), -1)
        self.assertEqual(
            self.as_guest(portal.answer_offer, token, True)["state"], "lapsed"
        )
        self.assertEqual(self.offer["status"], "Awaiting Response")
        self.offer["offer_valid_till"] = today()
        self.assertEqual(
            self.as_guest(portal.answer_offer, token, False)["state"], "declined"
        )
        self.assertEqual(self.offer["status"], "Rejected")
        self.assertEqual(
            self.as_guest(portal.save_details, token, DETAILS)["state"], "declined"
        )
        self.offer.update(docstatus=2)
        self.assertEqual(self.as_guest(portal.page_data, token)["state"], "closed")

    def test_an_old_link_doesnt_open_another_offer_given_the_same_number(self):
        token = self.sent()
        self.offer.update(
            creation="2026-12-27 10:00:00",
            applicant_name="Omid Other",
            status="Awaiting Response",
        )
        self.assertEqual(self.as_guest(portal.page_data, token), {"state": "closed"})
        self.as_guest(portal.answer_offer, token, True)
        self.assertEqual(self.offer["status"], "Awaiting Response")
        with self.assertRaises(frappe.DoesNotExistError):
            self.as_guest(portal.offer_pdf, token)
        letter = self.as_hr(hr_offer_email.get_offer_letter)
        self.assertFalse(letter["emails"] or letter["ready"])

    def test_the_applicant_isnt_shown_why_the_erp_refused(self):
        token = self.sent()

        def refuse(**_asked):
            raise CRMError("down", 500, "Secret detail")

        self.crm.lead_answers["get_hr_doc"] = refuse
        self.assertEqual(self.as_guest(portal.page_data, token)["state"], "unavailable")
        frappe.clear_messages()
        with self.assertRaises(frappe.ValidationError) as refused:
            self.as_guest(portal.answer_offer, token, True)
        self.assertIn("Try again", str(refused.exception))
        self.assertNotIn("Secret", frappe.as_json(frappe.get_message_log()))
        self.assertIsNone(self.kept().answered_on)

    # --- HR's part ---

    def test_hr_marks_an_offer_rejected(self):
        def answer():
            return self.as_hr(hr_offer_email.get_offer_letter)["answer"]

        token = self.sent()
        self.as_hr(hr_offer_email.mark_answer, False)
        self.assertEqual(self.offer["status"], "Rejected")
        self.assertTrue(answer()["on"] and answer()["by"])
        # the applicant didn't decline it, and can't answer it any more
        page = self.as_guest(portal.answer_offer, token, True)
        self.assertEqual(
            (page, self.offer["status"]), ({"state": "closed"}, "Rejected")
        )
        with self.assertRaises(frappe.ValidationError):
            self.as_hr(hr_offer_email.mark_answer, True)
        # changed on the form, who answered isn't known
        self.offer["status"] = "Accepted"
        self.assertEqual(answer(), {"status": "Accepted", "on": None, "by": None})

    def test_an_offer_never_emailed_can_be_rejected(self):
        self.offer.update(docstatus=0, status="Draft")
        self.as_hr(hr_offer_email.set_offer_ready, True)
        self.as_hr(hr_offer_email.mark_answer, False)
        self.assertEqual(
            (self.offer["docstatus"], self.offer["status"]), (1, "Rejected")
        )
        self.sendmail.assert_not_called()

    def test_hr_marks_an_offer_accepted_and_sends_the_details_link(self):
        self.offer.update(docstatus=0, status="Draft")
        details_mail = (MAIL[0], "Your details", "Welcome")
        for method, args in (
            (hr_offer_email.mark_answer, (True,)),
            (hr_offer_email.send_details_link, details_mail),
        ):
            # not ready, not accepted
            with self.assertRaises(frappe.ValidationError):
                self.as_hr(method, *args)
            with self.assertRaises(frappe.PermissionError):
                run_as_user(OUTSIDER, lambda m=method, a=args: m(OFFER, *a))
        self.as_hr(hr_offer_email.set_offer_ready, True)
        self.as_hr(hr_offer_email.mark_answer, True)
        self.assertEqual(
            (self.offer["docstatus"], self.offer["status"]), (1, "Accepted")
        )
        self.assertTrue(self.as_hr(hr_offer_email.get_offer_letter)["answer"]["by"])
        self.sendmail.assert_not_called()

        self.as_hr(hr_offer_email.send_details_link, *details_mail)
        token = self.token()
        page = self.as_guest(portal.page_data, token)
        self.assertEqual((page["state"], page["has_letter"]), ("details", False))
        self.as_guest(portal.save_details, token, DETAILS)
        # asked again, the form opens once more
        self.as_hr(hr_offer_email.send_details_link, *details_mail)
        self.assertEqual(
            self.as_guest(portal.page_data, self.token())["state"], "details"
        )
        # not once the employee is made
        self.crm.lead_answers["get_hr_rows"] = {
            "rows": [{"name": "EMP-1", "job_offer": OFFER}]
        }
        with self.assertRaises(frappe.ValidationError):
            self.as_hr(hr_offer_email.send_details_link, *details_mail)
