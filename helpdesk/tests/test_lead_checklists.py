"""A lead's discovery checklists (docs/lead-checklists.md)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime

from helpdesk.api import lead_checklists as api
from helpdesk.api.meetings import _lead_checklist_state
from helpdesk.lead_checklists import BOTH_TYPE, CONTENT_TYPE, DIGITAL, ERP_TYPE, ERPNEXT
from helpdesk.test_utils import (
    checklist_lead,
    create_agent,
    enable_leads,
    make_crm_source,
    make_lead_meeting,
    make_unattached_file,
)

GET_LEAD = "helpdesk.api.leads.get_lead"
SELLER = "checklist.seller@example.com"
OTHER = "checklist.other@example.com"
LEAD = "LEAD-CK-1"


class TestLeadChecklists(FrappeTestCase):
    def setUp(self):
        enable_leads()
        frappe.db.delete("HD Lead Checklist")
        for user in (SELLER, OTHER):
            create_agent(user)
        self.addCleanup(frappe.set_user, "Administrator")

    def lead(self, name=LEAD, lead_type=ERP_TYPE, **fields):
        patcher = patch(
            GET_LEAD, return_value=checklist_lead(name, lead_type, **fields)
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def save(self, answers, lead=LEAD, checklist=ERPNEXT, **params):
        return api.save_lead_checklist(lead, checklist, answers, **params)

    def doc(self, checklist=ERPNEXT):
        return frappe.get_doc(
            "HD Lead Checklist",
            frappe.db.get_value("HD Lead Checklist", {"checklist": checklist}),
        )

    def test_each_lead_type_gets_its_checklists(self):
        for lead_type, expected in (
            (ERP_TYPE, [ERPNEXT]),
            (CONTENT_TYPE, [DIGITAL]),
            (BOTH_TYPE, [ERPNEXT, DIGITAL]),
            (None, [ERPNEXT, DIGITAL]),
        ):
            with patch(GET_LEAD, return_value=checklist_lead(LEAD, lead_type)):
                got = api.get_lead_checklists(LEAD)
            self.assertEqual([c["name"] for c in got["checklists"]], expected)
            self.assertTrue(
                all(c["ready"] and c["sections"] for c in got["checklists"])
            )

    def test_a_checklist_saved_before_the_type_changed_still_comes(self):
        self.lead(lead_type=ERP_TYPE)
        self.save({"brand_name": {"notes": "Acme Pvt Ltd"}})
        with patch(GET_LEAD, return_value=checklist_lead(LEAD, CONTENT_TYPE)):
            got = api.get_lead_checklists(LEAD)
        self.assertEqual([c["name"] for c in got["checklists"]], [ERPNEXT, DIGITAL])
        self.assertEqual(
            got["checklists"][0]["answers"]["brand_name"],
            {"done": True, "round": 1, "notes": "Acme Pvt Ltd"},
        )

    def test_saving_keeps_the_checklists_own_items_in_their_shape(self):
        self.lead(lead_name="Asha Traders")
        saved = self.save(
            {
                "meeting_when": "  3 Dec, 11am  ",
                "brand_name": {"done": 1, "notes": " Acme "},
                "year_established": {"done": True},
                "industry": "not a check",
                "unknown_item": "dropped",
                "stakeholders": [
                    {"role": "Decision maker", "name": "Ravi", "x": "dropped"}
                ],
                "module_sales": {"done": True},
                "branches": [{"location": f"B{i}"} for i in range(40)],
            }
        )
        answers = saved["answers"]
        self.assertNotIn("unknown_item", answers)
        self.assertEqual(answers["meeting_when"], "3 Dec, 11am")
        self.assertEqual(
            answers["brand_name"], {"done": True, "round": 1, "notes": "Acme"}
        )
        self.assertEqual(answers["industry"], {"done": False, "notes": ""})
        # nothing is ticked by hand: an item without notes isn't covered
        self.assertEqual(answers["year_established"], {"done": False, "notes": ""})
        # a box to tick is ticked by hand
        self.assertEqual(
            answers["module_sales"], {"done": True, "round": 1, "notes": ""}
        )
        # an open table keeps the rows written in, its own columns only, up to the cap
        self.assertEqual(len(answers["branches"]), 30)
        self.assertEqual(
            answers["stakeholders"],
            [
                {
                    "done": True,
                    "round": 1,
                    "role": "Decision maker",
                    "name": "Ravi",
                    "designation": "",
                    "phone": "",
                    "email": "",
                    "notes": "",
                }
            ],
        )
        self.assertEqual(saved["ticked"], 2)  # one check and one module
        doc = frappe.get_doc("HD Lead Checklist", "LEAD-CK-1-erpnext")
        self.assertEqual((doc.lead_name, doc.lead_type), ("Asha Traders", ERP_TYPE))

    def test_saving_again_changes_the_same_checklist(self):
        self.lead()
        self.save({"industry": {"notes": "Yes"}})
        self.save({"brand_name": {"notes": "Yes"}})
        rows = frappe.get_all("HD Lead Checklist", fields=["name", "ticked"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].ticked, 1)

    def test_each_item_keeps_the_meeting_it_was_covered_in(self):
        self.lead()
        self.save({"brand_name": {"notes": "Yes"}}, meeting_no=1, notes="Met the owner")
        saved = self.save(
            {"brand_name": {"notes": "Yes"}, "industry": {"notes": "Yes"}},
            meeting_no=2,
            notes="Went through modules",
        )
        answers = saved["answers"]
        self.assertEqual(answers["brand_name"]["round"], 1)
        self.assertEqual(answers["industry"]["round"], 2)
        self.assertEqual(
            [(m["no"], m["notes"], m["label"]) for m in saved["meetings"]],
            [
                (1, "Met the owner", "1st meeting"),
                (2, "Went through modules", "2nd meeting"),
            ],
        )
        # emptied and written in again later: the later meeting
        self.save({"industry": {"notes": "Yes"}}, meeting_no=2)
        again = self.save(
            {"industry": {"notes": "Yes"}, "brand_name": {"notes": "Yes"}}, meeting_no=3
        )
        self.assertEqual(again["answers"]["brand_name"]["round"], 3)
        self.assertEqual(again["answers"]["industry"]["round"], 2)
        # saving the 2nd meeting without notes keeps the notes it had
        self.save({"industry": {"notes": "Yes"}}, meeting_no=2)
        self.assertEqual(
            frappe.parse_json(self.doc().meetings)[1]["notes"], "Went through modules"
        )

    def test_rows_are_added_to_a_list_and_the_empty_ones_dropped(self):
        self.lead()
        saved = self.save(
            {
                "brand_name_more": [
                    {"topic": " GST number ", "notes": "29ABC"},
                    {"topic": "", "notes": ""},
                    "not a row",
                ],
                "branches": [{"location": ""}, {"location": "Kochi"}],
            }
        )
        answers = saved["answers"]
        self.assertEqual(
            answers["brand_name_more"],
            [{"done": True, "round": 1, "topic": "GST number", "notes": "29ABC"}],
        )
        self.assertEqual([row["location"] for row in answers["branches"]], ["Kochi"])
        # the rows added don't count towards the list's progress
        self.assertEqual(saved["ticked"], 0)

    def test_a_yes_no_question_keeps_its_detail_only_on_a_yes(self):
        self.lead()
        saved = self.save(
            {
                "has_website": {"answer": "Yes", "detail": " https://asha.example "},
                "linkedin": {"answer": "No", "detail": "dropped"},
                "brochure": {"answer": "Maybe"},
            }
        )
        answers = saved["answers"]
        self.assertEqual(
            answers["has_website"],
            {
                "done": True,
                "round": 1,
                "answer": "Yes",
                "detail": "https://asha.example",
            },
        )
        self.assertEqual(
            answers["linkedin"],
            {"done": True, "round": 1, "answer": "No", "detail": ""},
        )
        self.assertEqual(
            answers["brochure"],
            {
                "done": False,
                "answer": "",
                "detail": "",
                "file": "",
                "file_url": "",
                "file_name": "",
            },
        )
        self.assertEqual(saved["ticked"], 2)

    def test_a_brochure_file_is_kept_on_a_yes_and_attached_to_the_checklist(self):
        self.lead()
        frappe.set_user(SELLER)
        upload = make_unattached_file("asha-brochure.txt")
        brochure = self.save({"brochure": {"answer": "Yes", "file": upload.name}})[
            "answers"
        ]["brochure"]
        self.assertEqual(brochure["file"], upload.name)
        self.assertEqual(brochure["file_url"], upload.file_url)
        self.assertEqual(brochure["file_name"], "asha-brochure.txt")
        upload.reload()
        self.assertEqual(
            (upload.attached_to_doctype, upload.attached_to_name),
            ("HD Lead Checklist", self.doc().name),
        )
        # kept while the answer stays Yes, dropped on a No
        again = self.save({"brochure": {"answer": "Yes", "file": upload.name}})
        self.assertEqual(again["answers"]["brochure"]["file"], upload.name)
        dropped = self.save({"brochure": {"answer": "No", "file": upload.name}})
        self.assertEqual(dropped["answers"]["brochure"]["file"], "")

    def test_a_file_someone_else_uploaded_is_not_kept(self):
        self.lead()
        frappe.set_user(OTHER)
        theirs = make_unattached_file("their-file.txt")
        frappe.set_user(SELLER)
        brochure = self.save({"brochure": {"answer": "Yes", "file": theirs.name}})[
            "answers"
        ]["brochure"]
        self.assertEqual(brochure["file"], "")
        self.assertFalse(frappe.db.get_value("File", theirs.name, "attached_to_name"))

    def test_the_brochure_opens_for_whoever_may_open_the_lead(self):
        self.lead()
        frappe.set_user(SELLER)
        upload = make_unattached_file("asha-profile.txt")
        self.save({"brochure": {"answer": "Yes", "file": upload.name}})
        frappe.set_user(OTHER)
        self.assertTrue(frappe.get_doc("File", upload.name).is_downloadable())
        with patch(GET_LEAD, side_effect=frappe.PermissionError):
            self.assertFalse(frappe.get_doc("File", upload.name).is_downloadable())

    def test_the_pdf_names_the_attached_file(self):
        self.assertEqual(
            api.yes_no_line(
                {"answer": "Yes", "detail": "", "file_name": "asha-brochure.pdf"}
            ),
            "Yes: asha-brochure.pdf attached",
        )

    def test_a_checklist_is_carried_through_at_most_ten_meetings(self):
        self.lead()
        self.assertEqual(self.save({}, meeting_no=2)["meetings"][0]["no"], 2)
        with self.assertRaises(frappe.ValidationError):
            self.save({}, meeting_no=11)

    def test_a_box_with_notes_keeps_them_only_while_ticked(self):
        self.lead()
        answers = self.save(
            {
                "whatsapp": {"done": True, "notes": " Meta API "},
                "email_sms": {"done": False, "notes": "dropped"},
            }
        )["answers"]
        self.assertEqual(
            answers["whatsapp"], {"done": True, "round": 1, "notes": "Meta API"}
        )
        self.assertEqual(answers["email_sms"], {"done": False, "notes": ""})

    def test_a_fixed_table_keeps_exactly_its_rows(self):
        self.lead(lead_type=CONTENT_TYPE)
        saved = self.save(
            {"accounts": [{"account": "@asha", "platform": "typed over"}]},
            checklist=DIGITAL,
        )
        accounts = saved["answers"]["accounts"]
        self.assertEqual(len(accounts), 9)
        self.assertEqual(accounts[0]["account"], "@asha")
        # its label column isn't stored, and a row written in is covered
        self.assertNotIn("platform", accounts[0])
        self.assertTrue(accounts[0]["done"])
        self.assertFalse(accounts[1]["done"])

    def test_a_digital_table_without_boxes_has_no_ticks(self):
        self.lead(lead_type=CONTENT_TYPE)
        saved = self.save(
            {"names": [{"done": True, "preferred": "@asha"}]}, checklist=DIGITAL
        )
        self.assertEqual(
            saved["answers"]["names"][0], {"preferred": "@asha", "approved": ""}
        )
        self.assertEqual(saved["ticked"], 0)

    def test_an_unknown_checklist_is_refused(self):
        self.lead()
        with self.assertRaises(frappe.ValidationError):
            self.save({}, checklist="Payroll")

    def test_someone_who_may_not_open_the_lead_gets_nothing(self):
        with patch(GET_LEAD, side_effect=frappe.PermissionError):
            with self.assertRaises(frappe.PermissionError):
                api.get_lead_checklists(LEAD)
            with self.assertRaises(frappe.PermissionError):
                self.save({})
            with self.assertRaises(frappe.PermissionError):
                api.download_lead_checklist(ERPNEXT, lead=LEAD)
            with self.assertRaises(frappe.PermissionError):
                api.get_lead_checklist_status(LEAD)

    def test_the_status_says_whether_anything_is_left(self):
        self.lead(lead_type=BOTH_TYPE)
        self.assertEqual(
            api.get_lead_checklist_status(LEAD), {"complete": False, "meetings": 0}
        )
        everything = {
            item["id"]: {"notes": "Yes"}
            for section in api.translated(ERPNEXT)["sections"]
            for part in section["parts"]
            if part["kind"] == "checks"
            for item in part["items"]
        }
        everything.update(
            {
                item["id"]: {"answer": "No"}
                for section in api.translated(ERPNEXT)["sections"]
                for part in section["parts"]
                if part["kind"] == "yesno"
                for item in part["items"]
            }
        )
        everything.update(
            {
                item["id"]: {"done": True}
                for section in api.translated(ERPNEXT)["sections"]
                for part in section["parts"]
                if part["kind"] == "picks"
                for item in part["items"]
            }
        )
        everything.update(
            {
                part["id"]: [{c["id"]: "Yes" for c in part["columns"][1:]}]
                * len(part["rows"])
                for section in api.translated(ERPNEXT)["sections"]
                for part in section["parts"]
                if part["kind"] == "table" and part["rows"]
            }
        )
        self.save(everything)
        # the lead also needs the Digital Marketing checklist
        self.assertEqual(
            api.get_lead_checklist_status(LEAD), {"complete": False, "meetings": 1}
        )
        frappe.db.set_value(
            "HD Lead Checklist", {"checklist": ERPNEXT}, "lead_type", ERP_TYPE
        )
        self.assertTrue(api.get_lead_checklist_status(LEAD)["complete"])

    def test_a_meeting_knows_which_meeting_with_its_lead_it_is(self):
        now = now_datetime()
        first = make_lead_meeting(LEAD, add_days(now, -7))
        make_lead_meeting(LEAD, add_days(now, -3), status="Cancelled")
        second = make_lead_meeting(LEAD, now)
        state = _lead_checklist_state(frappe.get_doc("HD Meeting", second))
        self.assertEqual(
            state, {"lead_meeting_no": 2, "lead_checklist_complete": False}
        )
        self.assertEqual(
            _lead_checklist_state(frappe.get_doc("HD Meeting", first))[
                "lead_meeting_no"
            ],
            1,
        )

    def test_the_list_shows_a_person_their_own_and_a_manager_all(self):
        self.lead()
        frappe.set_user(SELLER)
        self.save({}, lead=LEAD)
        frappe.set_user(OTHER)
        self.save({}, lead="LEAD-CK-2")
        listed = api.list_lead_checklists()["rows"]
        self.assertEqual([r.lead for r in listed], ["LEAD-CK-2"])
        self.assertEqual(listed[0]["meetings"], [{"no": 1, "label": "1st meeting"}])
        frappe.set_user("Administrator")
        self.assertEqual(api.list_lead_checklists()["total"], 2)
        self.assertEqual(api.list_lead_checklists(search="LEAD-CK-2")["total"], 1)

    def test_the_full_pdf_prints_every_meeting_and_where_each_item_was_covered(self):
        self.lead(lead_name="Asha Traders")
        self.save(
            {
                "has_website": {"answer": "Yes", "detail": "https://asha.example"},
                "brand_name": {"notes": "Yes"},
            },
            notes="Owner keen on stock",
        )
        with patch("shutil.which", return_value=None):  # the printable page, not a PDF
            api.download_lead_checklist(ERPNEXT, lead=LEAD)
        html = frappe.response.filecontent
        for text in (
            "https://asha.example",
            "Asha Traders",
            "Full record",
            "Owner keen on stock",
        ):
            self.assertIn(text, html)
        self.assertIn("Covered in", html)

    def test_a_meeting_pdf_has_what_it_covered_what_is_pending_and_its_notes(self):
        self.lead(lead_name="Asha Traders")
        self.save({"brand_name": {"notes": "Yes"}}, meeting_no=1)
        self.save(
            {
                "brand_name": {"notes": "Yes"},
                "industry": {"done": True, "notes": "Pharma distribution"},
            },
            meeting_no=2,
            notes="Second visit",
        )
        with patch("shutil.which", return_value=None):
            api.download_lead_checklist(ERPNEXT, lead=LEAD, meeting_no=2)
        html = frappe.response.filecontent
        self.assertIn("2nd meeting summary", html)
        self.assertIn("Second visit", html)
        self.assertIn("Pharma distribution", html)
        self.assertIn("Still pending", html)
        self.assertIn("1 covered in earlier meetings.", html)
        self.assertTrue(frappe.response.filename.endswith("_2nd_meeting.html"))
        with self.assertRaises(frappe.ValidationError):
            api.download_lead_checklist(ERPNEXT, lead=LEAD, meeting_no=5)

    def test_the_blank_form_has_no_lead(self):
        with patch("shutil.which", return_value=None):
            api.download_lead_checklist(DIGITAL)
        html = frappe.response.filecontent
        self.assertIn("Client requirement form", html)
        self.assertNotIn("Asha Traders", html)


SITE = "helpdesk.api.lead_checklists.leads_site"


class TestChecklistsPerERPSite(FrappeTestCase):
    """Each division's ERP site numbers its leads on its own, so the same lead name on two
    sites is two leads: each keeps its own checklists."""

    # the same setup, without running TestLeadChecklists' tests again
    setUp = TestLeadChecklists.setUp
    lead = TestLeadChecklists.lead
    save = TestLeadChecklists.save

    def on_site(self, site: str):
        patcher = patch(SITE, return_value=site)
        patcher.start()
        self.addCleanup(patcher.stop)
        return patcher

    def answers(self) -> dict:
        return api.get_lead_checklists(LEAD)["checklists"][0]["answers"]

    def test_the_same_lead_name_on_another_site_has_its_own_checklist(self):
        ksa = make_crm_source("KSA Checklist Site").name
        self.lead()
        india = self.on_site("")
        self.save({"brand_name": {"notes": "India Traders"}})
        india.stop()

        self.on_site(ksa)
        # the KSA lead of the same name starts empty, and saving it leaves India's alone
        self.assertNotIn("brand_name", self.answers())
        self.save({"brand_name": {"notes": "Riyadh Traders"}})
        self.assertEqual(self.answers()["brand_name"]["notes"], "Riyadh Traders")
        listed = api.list_lead_checklists()["rows"]
        self.assertEqual([r.lead for r in listed], [LEAD])
        self.assertEqual(len(listed), 1)

        rows = frappe.get_all(
            "HD Lead Checklist",
            filters={"lead": LEAD},
            fields=["name", "crm_source", "answers"],
            order_by="creation asc",
        )
        self.assertEqual([r.crm_source for r in rows], [None, ksa])
        self.assertIn("India Traders", rows[0].answers)
        # the CRM connection's keep the name they always had
        self.assertEqual(rows[0].name, f"{LEAD}-erpnext")
        self.assertTrue(rows[1].name.endswith("ksa-checklist-site"))

    def test_the_site_of_a_division_reading_the_crm_connection_is_the_crm_connection(
        self,
    ):
        from helpdesk import divisions

        cases = (
            (None, None, ""),
            ("IN", frappe._dict(name="India ERP", use_crm_connection=1), ""),
            ("KSA", frappe._dict(name="KSA ERP", use_crm_connection=0), "KSA ERP"),
        )
        for division, source, expected in cases:
            with patch.object(
                divisions, "active_division", return_value=division
            ), patch.object(divisions, "division_source", return_value=source):
                self.assertEqual(divisions.leads_site(), expected)
