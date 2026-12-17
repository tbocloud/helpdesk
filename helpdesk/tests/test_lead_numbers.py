from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import call_batches
from helpdesk.api import leads as leads_api
from helpdesk.api import pending_calls
from helpdesk.integrations.crm.client import CRMError
from helpdesk.integrations.crm.leads import LeadsForbiddenError, LeadsUnavailableError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    lead_number,
)

BDE = "numbers.bde@leads.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
NEW = "98950 11111"


class TestLeadNumbers(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(BDE, "Bina", "Numbers")
        enable_leads()
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(BDE)

    def sent(self, method):
        ((name, post, params),) = [c for c in self.crm.lead_calls if c[0] == method]
        return post, params

    def test_a_number_is_posted_as_the_signed_in_person_with_trimmed_details(self):
        self.crm.lead_answers["add_lead_number"] = {"numbers": [lead_number(NEW)]}
        result = leads_api.add_lead_number(
            "LEAD-1",
            f"  {NEW} ",
            label="Decision-maker",
            person=" Anil ",
            make_primary="1",
            note="  after 5 pm ",
            on_call=1,
        )
        self.assertEqual(result["numbers"][0]["number"], NEW)
        post, params = self.sent("add_lead_number")
        self.assertTrue(post)
        self.assertEqual(
            (params["acting_user"], params["lead"], params["number"]),
            (BDE, "LEAD-1", NEW),
        )
        self.assertEqual(
            (params["label"], params["person"], params["note"]),
            ("Decision-maker", "Anil", "after 5 pm"),
        )
        self.assertEqual((params["make_primary"], params["on_call"]), (1, 1))

    def test_a_blank_number_is_refused_before_the_erp_site_is_asked(self):
        with self.assertRaises(frappe.ValidationError):
            leads_api.add_lead_number("LEAD-1", "  ")
        self.assertEqual(self.crm.lead_calls, [])

    def test_a_change_clears_the_cached_reads(self):
        self.crm.lead_answers["update_lead_number"] = {"numbers": []}
        with patch.object(leads_api, "clear_cached_reads") as clear:
            leads_api.update_lead_number("LEAD-1", "n-1", status="Wrong number")
        clear.assert_called_once()
        _post, params = self.sent("update_lead_number")
        self.assertEqual(
            (params["number_id"], params["status"]), ("n-1", "Wrong number")
        )

    def test_only_a_manager_removes_a_number(self):
        self.crm.lead_answers["remove_lead_number"] = CRMError("x", 403, "no")
        with self.assertRaises(LeadsForbiddenError) as raised:
            leads_api.remove_lead_number("LEAD-1", "n-1")
        self.assertIn("manager", str(raised.exception))

    def test_an_older_erp_site_cannot_keep_more_than_one_number(self):
        self.crm.lead_answers["add_lead_number"] = CRMError(
            "x", 417, "Failed to get method for command tbo_smart.api.hub_leads.x"
        )
        with self.assertRaises(LeadsUnavailableError):
            leads_api.add_lead_number("LEAD-1", NEW)

    def test_the_number_called_goes_with_the_result(self):
        self.crm.lead_answers["log_call"] = {"name": "CALL-1"}
        self.crm.lead_answers["record_call_outcome"] = {}
        leads_api.log_call("LEAD-1", "Wrong number", number=f" {NEW} ")
        call_batches.record_call_outcome("a", "Wrong number", number=NEW)
        self.assertEqual(self.sent("log_call")[1]["number"], NEW)
        self.assertEqual(self.sent("record_call_outcome")[1]["number"], NEW)

    def test_a_call_to_the_main_number_sends_no_number(self):
        self.crm.lead_answers["log_call"] = {"name": "CALL-1"}
        leads_api.log_call("LEAD-1", "Connected")
        self.assertIsNone(self.sent("log_call")[1].get("number"))

    def test_a_pending_call_remembers_the_number_that_was_dialled(self):
        calls = pending_calls.start_call(
            "LEAD-1", "Asha Traders", NEW, via="phone", number=NEW
        )["calls"]
        self.assertEqual((calls[0]["phone"], calls[0]["number"]), (NEW, NEW))
        calls = pending_calls.start_call("LEAD-2", "Other", "9847012345")["calls"]
        self.assertIsNone(calls[1]["number"])
        frappe.cache.delete_value(pending_calls.key_of(BDE))

    # --- the person whose number is already on a lead goes on it as a contact ---

    def test_a_contact_is_a_note_on_the_lead_with_the_number(self):
        self.crm.lead_answers["add_note"] = {}
        result = leads_api.add_lead_contact(
            "LEAD-1",
            "  Ravi Menon ",
            number=NEW,
            email="ravi@client.example",
            company="",
            remarks=" Accounts head ",
        )
        self.assertEqual(result, {"email_filled": False})
        post, params = self.sent("add_note")
        self.assertTrue(post)
        self.assertEqual((params["name"], params["acting_user"]), ("LEAD-1", BDE))
        self.assertEqual(
            params["note"],
            f"New contact: Ravi Menon\nNumber: {NEW}\nEmail: ravi@client.example\n"
            "Remarks: Accounts head",
        )
        # no email asked for: the lead is not changed
        self.assertFalse([c for c in self.crm.lead_calls if c[0] == "update_lead"])

    def test_the_typed_email_fills_a_lead_without_one_when_asked(self):
        self.crm.lead_answers.update(add_note={}, update_lead={})
        result = leads_api.add_lead_contact(
            "LEAD-1", "Ravi", email="ravi@client.example", fill_email=1
        )
        self.assertTrue(result["email_filled"])
        _post, params = self.sent("update_lead")
        self.assertEqual(params["data"], {"email_id": "ravi@client.example"})

    def test_an_email_the_erp_site_refuses_leaves_the_contact_added(self):
        self.crm.lead_answers.update(
            add_note={}, update_lead=CRMError("x", 409, "email taken")
        )
        result = leads_api.add_lead_contact(
            "LEAD-1", "Ravi", email="ravi@client.example", fill_email=1
        )
        self.assertFalse(result["email_filled"])
        self.sent("add_note")

    def test_contact_notes_leave_the_timeline_for_the_contacts(self):
        call = {"kind": "call", "text": "Connected"}
        detail = leads_api.add_contacts(
            {
                "timeline": [
                    {
                        "kind": "note",
                        "at": "2026-12-15 10:00:00",
                        "who_name": "Asha",
                        "text": f"New contact: Ravi Menon\nNumber: {NEW}\n"
                        "Company: tbo\nRemarks: Accounts head\nsees the bills",
                    },
                    call,
                    {"kind": "note", "text": "Spoke to the owner"},
                    {"kind": "ai", "text": "New contact: not a note"},
                ]
            }
        )
        self.assertEqual(
            detail["contacts"],
            [
                {
                    "name": "Ravi Menon",
                    "number": NEW,
                    "company": "tbo",
                    "remarks": "Accounts head\nsees the bills",
                    "added_by": "Asha",
                    "added_on": "2026-12-15 10:00:00",
                }
            ],
        )
        self.assertEqual(
            [e.get("text") for e in detail["timeline"]],
            ["Connected", "Spoke to the owner", "New contact: not a note"],
        )

    def test_a_contact_needs_a_name(self):
        with self.assertRaises(frappe.ValidationError):
            leads_api.add_lead_contact("LEAD-1", "  ", number=NEW)
        self.assertEqual(self.crm.lead_calls, [])
