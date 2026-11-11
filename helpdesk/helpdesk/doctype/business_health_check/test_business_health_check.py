# Copyright (c) 2026, Quark Cyber Systems FZC and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import health_checks
from helpdesk.helpdesk.doctype.business_health_check.business_health_check import (
    BusinessHealthCheck,
)
from helpdesk.helpdesk.doctype.hd_lead_mirror.hd_lead_mirror import HDLeadMirror
from helpdesk.integrations.crm.client import CRMError
from helpdesk.patches.v16_0_2.setup_health_check_api_role import (
    API_ROLE,
    DOCTYPE,
)
from helpdesk.patches.v16_0_2.setup_health_check_api_role import (
    execute as setup_api_role,
)
from helpdesk.test_utils import (
    BUSINESS_HEALTH_CHECK_LINK,
    FakeCRM,
    create_agent,
    enable_leads,
    hold_commits,
    make_business_health_check,
)

FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
NEW_LEAD = "CRM-LEAD-2026-00042"
# the ERP site answers create_lead (and get_lead) with the lead as get_lead does
MADE_LEAD = {
    "lead": {
        "name": NEW_LEAD,
        "lead_name": "Ravi Menon",
        "lead_owner": "asha@example.com",
    },
    "timeline": [],
}
ERP_LINK = "https://example.com/erp/results/#id=2&k=" + "b" * 24
# the start of a WAV file is all the voice-note check looks at
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(32)


class TestBusinessHealthCheck(FrappeTestCase):
    def test_named_bhc_and_values_trimmed(self):
        doc = make_business_health_check(
            business_name="  Green Leaf Organics  ",
            contact_name=" Ravi ",
            phone=" +91 98950 22334 ",
            email=" ravi@example.com ",
        )
        self.assertTrue(doc.name.startswith("BHC-"))
        self.assertEqual(doc.business_name, "Green Leaf Organics")
        self.assertEqual(doc.contact_name, "Ravi")
        self.assertEqual(doc.phone, "+91 98950 22334")
        self.assertEqual(doc.email, "ravi@example.com")
        self.assertEqual(doc.report_link, BUSINESS_HEALTH_CHECK_LINK)

    def test_blank_business_name_gets_a_placeholder(self):
        doc = make_business_health_check(business_name="   ")
        self.assertEqual(doc.business_name, "Unnamed business")

    def test_a_report_link_is_mandatory(self):
        with self.assertRaises(frappe.MandatoryError):
            make_business_health_check(business_name="No Link Ltd", report_link="  ")

    def test_the_erp_check_alone_is_enough(self):
        doc = make_business_health_check(
            business_name="ERP Only Ltd",
            report_link=None,
            erp_report_link=" https://example.com/erp/results/#id=2&k="
            + "b" * 24
            + " ",
        )
        self.assertTrue(doc.erp_report_link.startswith("https://example.com/erp/"))
        self.assertFalse(doc.report_link)

    def test_api_role_gets_create_read_write_only(self):
        setup_api_role()
        setup_api_role()  # re-running must not add a second permission row
        perms = frappe.get_all(
            "Custom DocPerm",
            filters={"parent": DOCTYPE, "role": API_ROLE, "permlevel": 0},
            fields=["read", "write", "create", "delete", "submit", "cancel"],
        )
        self.assertEqual(len(perms), 1)
        p = perms[0]
        self.assertEqual((p.read, p.write, p.create), (1, 1, 1))
        self.assertEqual((p.delete, p.submit, p.cancel), (0, 0, 0))
        self.assertEqual(frappe.db.get_value("Role", API_ROLE, "desk_access"), 0)

    def test_existing_api_role_loses_desk_access(self):
        setup_api_role()
        frappe.db.set_value("Role", API_ROLE, "desk_access", 1)
        setup_api_role()
        self.assertEqual(frappe.db.get_value("Role", API_ROLE, "desk_access"), 0)


class TestBusinessHealthCheckLead(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        enable_leads()
        self.crm = FakeCRM()
        self.crm.lead_answers["create_lead"] = MADE_LEAD
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)

    def sent(self, method):
        return [params for name, _post, params in self.crm.lead_calls if name == method]

    def test_create_lead_sends_the_details_and_notes_the_report(self):
        doc = make_business_health_check(
            business_name="Green Leaf Organics",
            contact_name="Ravi Menon",
            phone="+91 98950 22334",
            email="ravi@example.com",
            problem_summary="• Dealers pay 60 days late",
        )
        self.assertEqual(
            doc.create_lead(),
            {
                "lead": NEW_LEAD,
                "lead_name": "Ravi Menon",
                "lead_owner": "asha@example.com",
                "noted": True,
            },
        )

        self.assertEqual(
            self.sent("create_lead")[0]["data"],
            {
                "lead_name": "Ravi Menon",
                "company_name": "Green Leaf Organics",
                "mobile_no": "+91 98950 22334",
                "email_id": "ravi@example.com",
            },
        )
        note = self.sent("add_note")[0]
        self.assertEqual(note["name"], NEW_LEAD)
        self.assertIn(doc.name, note["note"])
        self.assertIn(BUSINESS_HEALTH_CHECK_LINK, note["note"])
        self.assertIn("• Dealers pay 60 days late", note["note"])
        self.assertEqual(
            frappe.db.get_value(DOCTYPE, doc.name, ["lead", "lead_name", "lead_owner"]),
            (NEW_LEAD, "Ravi Menon", "asha@example.com"),
        )

    def test_the_new_lead_form_sends_its_own_fields_and_remarks(self):
        doc = make_business_health_check(business_name="Green Leaf Organics")
        result = doc.create_lead(
            data={
                "lead_name": " Ravi Menon ",
                "company_name": "Green Leaf Organics",
                "email_id": "",
                "source": "Business Health Check",
                "next_follow_up": "2026-11-20",
                "remarks": " Call after 4 pm ",
                "lead_owner": "asha@example.com",
                "website": "https://example.com",
            }
        )
        self.assertEqual(result["lead"], NEW_LEAD)
        self.assertEqual(
            self.sent("create_lead")[0]["data"],
            {
                "lead_name": "Ravi Menon",
                "company_name": "Green Leaf Organics",
                "source": "Business Health Check",
                "lead_owner": "asha@example.com",
                "next_follow_up": "2026-11-20",
            },
        )
        self.assertEqual(self.sent("add_note")[0]["note"], "Call after 4 pm")

    def test_empty_remarks_add_no_note(self):
        doc = make_business_health_check(business_name="Quiet Ltd")
        self.assertTrue(doc.create_lead(data={"lead_name": "Asha"})["noted"])
        self.assertEqual(self.sent("add_note"), [])

    def test_a_form_without_a_name_or_company_is_refused(self):
        doc = make_business_health_check(business_name="Blank Ltd")
        with self.assertRaises(frappe.ValidationError):
            doc.create_lead(data={"lead_name": "  ", "email_id": "a@example.com"})
        self.assertEqual(self.sent("create_lead"), [])

    def test_the_lead_form_opens_with_the_record_and_every_report(self):
        self.crm.lead_answers["get_options"] = {"sources": ["Website"]}
        doc = make_business_health_check(
            business_name="ERP Only Ltd",
            contact_name="Anitha",
            report_link=None,
            erp_report_link=ERP_LINK,
        )
        form = doc.get_lead_form()
        self.assertEqual(form["options"]["sources"], ["Website"])
        self.assertEqual(form["values"]["lead_name"], "Anitha")
        self.assertEqual(form["values"]["company_name"], "ERP Only Ltd")
        self.assertIn(f"ERP check report: {ERP_LINK}", form["values"]["remarks"])
        self.assertNotIn("None", form["values"]["remarks"])

    def test_the_lead_form_shows_why_when_the_erp_site_refuses(self):
        doc = make_business_health_check(business_name="Refused Ltd")
        for refusal in (
            CRMError("x", 502, ""),
            CRMError("x", 403, "an integration user, not a person"),
        ):
            self.crm.lead_answers["get_options"] = refusal
            with self.assertRaises(frappe.ValidationError):
                doc.get_lead_form()
            frappe.cache.delete_keys("hd_leads:")

    def test_a_typed_lead_id_gets_its_name(self):
        self.crm.lead_answers["get_lead"] = {
            "lead": {
                "name": "CRM-LEAD-0005",
                "lead_name": "Asha Nair",
                "lead_owner": "asha@example.com",
            }
        }
        doc = make_business_health_check(business_name="Linked Ltd")
        doc.lead = " CRM-LEAD-0005 "
        doc.save()
        self.assertEqual(
            (doc.lead, doc.lead_name, doc.lead_owner),
            ("CRM-LEAD-0005", "Asha Nair", "asha@example.com"),
        )
        self.assertEqual([c["name"] for c in self.sent("get_lead")], ["CRM-LEAD-0005"])

        doc.contact_name = "Asha"
        doc.save()  # the same lead: not looked up again
        self.assertEqual(len(self.sent("get_lead")), 1)

        doc.lead = ""
        doc.save()
        self.assertEqual((doc.lead, doc.lead_name, doc.lead_owner), (None, None, None))

    def test_an_unknown_lead_id_is_refused(self):
        self.crm.lead_answers["get_lead"] = CRMError("x", 404, "")
        doc = make_business_health_check(business_name="Typo Ltd")
        doc.lead = "CRM-LEAD-9999"
        with self.assertRaises(frappe.ValidationError):
            doc.save()
        self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, "lead"))

    def test_a_typed_lead_id_is_kept_when_the_erp_is_down(self):
        self.crm.lead_answers["get_lead"] = CRMError("x", 502, "")
        doc = make_business_health_check(business_name="Offline Ltd")
        doc.lead = "CRM-LEAD-0005"
        doc.save()
        self.assertEqual(
            frappe.db.get_value(DOCTYPE, doc.name, ["lead", "lead_name"]),
            ("CRM-LEAD-0005", None),
        )

    def test_an_unnamed_business_sends_no_company(self):
        doc = make_business_health_check(contact_name="Meena")
        doc.create_lead()
        self.assertEqual(self.sent("create_lead")[0]["data"], {"lead_name": "Meena"})

    def test_a_check_makes_one_lead_only(self):
        doc = make_business_health_check(business_name="Once Ltd")
        doc.create_lead()
        with self.assertRaises(frappe.ValidationError):
            doc.create_lead()
        self.assertEqual(len(self.sent("create_lead")), 1)

    def test_a_possible_duplicate_is_asked_about_first(self):
        refusal = "Possible duplicate of CRM-LEAD-0001 (Asha)"
        self.crm.lead_answers["create_lead"] = CRMError(
            "x", 409, refusal, user_message=refusal
        )
        doc = make_business_health_check(business_name="Repeat Co", phone="+91 1")
        self.assertEqual(doc.create_lead(), {"duplicate": refusal})
        self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, "lead"))
        self.assertEqual(self.sent("add_note"), [])

        self.crm.lead_answers["create_lead"] = MADE_LEAD
        self.assertEqual(doc.create_lead(allow_duplicate=1)["lead"], NEW_LEAD)
        self.assertEqual(self.sent("create_lead")[-1]["allow_duplicate"], 1)

    def test_other_erp_errors_are_shown(self):
        self.crm.lead_answers["create_lead"] = CRMError("x", 502, "")
        doc = make_business_health_check(business_name="Down Ltd")
        with self.assertRaises(frappe.ValidationError):
            doc.create_lead()
        self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, "lead"))

    def test_a_failed_note_keeps_the_lead(self):
        self.crm.lead_answers["add_note"] = CRMError("x", 502, "")
        doc = make_business_health_check(business_name="Note Fails Ltd")
        self.assertFalse(doc.create_lead()["noted"])
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "lead"), NEW_LEAD)

    def test_create_lead_needs_leads_turned_on(self):
        frappe.db.set_single_value("HD CRM Settings", "enable_leads", 0)
        doc = make_business_health_check(business_name="Off Ltd")
        with self.assertRaises(frappe.PermissionError):
            doc.create_lead()
        self.assertEqual(self.crm.lead_calls, [])


class TestBusinessHealthCheckVoiceNote(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")

    def test_voice_note_is_kept_privately_on_the_record(self):
        doc = make_business_health_check(business_name="Voice Ltd")
        url = doc.save_voice_note(WAV)["file_url"]
        self.assertTrue(url.startswith(f"/private/files/voice-note-{doc.name}"))
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "voice_note"), url)
        file = frappe.get_doc("File", {"file_url": url})
        self.assertEqual(
            (file.attached_to_doctype, file.attached_to_name, file.attached_to_field),
            (DOCTYPE, doc.name, "voice_note"),
        )
        self.assertEqual(file.is_private, 1)

    def test_only_audio_is_kept(self):
        doc = make_business_health_check(business_name="Not Audio Ltd")
        with self.assertRaises(frappe.ValidationError):
            doc.save_voice_note(b"%PDF-1.4 not a recording")
        with self.assertRaises(frappe.ValidationError):
            doc.save_voice_note(b"")
        self.assertFalse(frappe.db.get_value(DOCTYPE, doc.name, "voice_note"))

    def test_voice_note_needs_write_permission(self):
        doc = make_business_health_check(business_name="Read Only Ltd")
        create_agent("voice.reader@bhc.example", "Reader")
        frappe.set_user("voice.reader@bhc.example")
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(DOCTYPE, doc.name).save_voice_note(WAV)

    def test_recordings_are_told_apart_by_their_first_bytes(self):
        kind = BusinessHealthCheck.voice_extension
        self.assertEqual(kind(b"\x1aE\xdf\xa3" + bytes(8)), "webm")
        self.assertEqual(kind(b"OggS" + bytes(8)), "ogg")
        self.assertEqual(kind(WAV), "wav")
        self.assertEqual(kind(b"\x00\x00\x00\x20ftypM4A "), "m4a")
        self.assertEqual(kind(b"ID3\x04" + bytes(8)), "mp3")
        self.assertIsNone(kind(b"<?php echo 1; ?>"))


class TestBusinessHealthCheckMerge(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")

    def test_the_newer_records_lead_moves_with_its_name(self):
        older = make_business_health_check(business_name="Spice Co")
        newer = make_business_health_check(business_name="Spice Co")
        newer.db_set({"lead": "CRM-LEAD-0009", "lead_name": "Anitha"})
        newer.merge_into(older.name)
        older.reload()
        self.assertEqual((older.lead, older.lead_name), ("CRM-LEAD-0009", "Anitha"))

    def test_newer_findings_move_onto_the_older_record(self):
        older = make_business_health_check(
            business_name="Kerala Spice Traders",
            phone="+919447012345",
            report_link=None,
            erp_report_link="https://example.com/erp/results/#id=1&k=" + "e" * 24,
            erp_summary="• Needs stock and GST",
            lead="CRM-LEAD-0007",
        )
        newer = make_business_health_check(
            business_name="KST",
            contact_name="Anitha",
            problem_summary="• Dealers pay late",
        )
        newer.save_voice_note(WAV)
        self.assertEqual(newer.merge_into(older.name), {"name": older.name})

        older.reload()
        # who the client is: the older record's values stay, gaps are filled
        self.assertEqual(older.business_name, "Kerala Spice Traders")
        self.assertEqual(older.contact_name, "Anitha")
        # what the checks found: from both
        self.assertEqual(older.report_link, BUSINESS_HEALTH_CHECK_LINK)
        self.assertEqual(older.erp_summary, "• Needs stock and GST")
        self.assertEqual(older.problem_summary, "• Dealers pay late")
        self.assertEqual(older.lead, "CRM-LEAD-0007")
        self.assertTrue(older.voice_note)
        self.assertEqual(
            frappe.db.get_value(
                "File", {"file_url": older.voice_note}, "attached_to_name"
            ),
            older.name,
        )
        self.assertFalse(frappe.db.exists(DOCTYPE, newer.name))

    def test_a_record_is_not_merged_into_itself(self):
        doc = make_business_health_check(business_name="Self Ltd")
        with self.assertRaises(frappe.ValidationError):
            doc.merge_into(doc.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_merging_needs_write_permission(self):
        older = make_business_health_check(business_name="Older Ltd")
        newer = make_business_health_check(business_name="Newer Ltd")
        create_agent("merge.reader@bhc.example", "Reader")
        frappe.set_user("merge.reader@bhc.example")
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc(DOCTYPE, newer.name).merge_into(older.name)
        frappe.set_user("Administrator")
        self.assertTrue(frappe.db.exists(DOCTYPE, newer.name))


class TestHealthChecksVisibility(FrappeTestCase):
    """Managers see every check; everyone else only the checks whose lead they own."""

    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.bde = "bhc.bde@example.com"
        create_agent(self.bde)
        self.mine = make_business_health_check(business_name="Mine Ltd")
        self.mine.db_set({"lead": "CRM-LEAD-0101", "lead_owner": self.bde})
        self.theirs = make_business_health_check(business_name="Theirs Ltd")
        self.theirs.db_set({"lead": "CRM-LEAD-0102", "lead_owner": "x@example.com"})
        self.no_lead = make_business_health_check(business_name="No Lead Ltd")

    def names(self):
        return set(frappe.get_list(DOCTYPE, pluck="name", limit_page_length=0))

    def test_an_agent_sees_only_the_checks_of_their_leads(self):
        frappe.set_user(self.bde)
        names = self.names()
        self.assertIn(self.mine.name, names)
        self.assertNotIn(self.theirs.name, names)
        self.assertNotIn(self.no_lead.name, names)
        self.assertTrue(frappe.has_permission(DOCTYPE, "read", self.mine.name))
        self.assertFalse(frappe.has_permission(DOCTYPE, "read", self.theirs.name))

        listed = health_checks.get_health_checks()
        self.assertEqual([row.name for row in listed["rows"]], [self.mine.name])
        self.assertEqual(listed["total"], 1)
        self.assertFalse(listed["can_see_all"])
        with self.assertRaises(frappe.PermissionError):
            health_checks.get_health_check(self.theirs.name)

    def test_a_manager_sees_every_check(self):
        manager = "bhc.manager@example.com"
        create_agent(manager)
        frappe.get_doc("User", manager).add_roles("Agent Manager")
        frappe.set_user(manager)
        names = self.names()
        self.assertTrue({self.mine.name, self.theirs.name, self.no_lead.name} <= names)
        listed = health_checks.get_health_checks(lead="without", search="No Lead")
        self.assertEqual([row.name for row in listed["rows"]], [self.no_lead.name])
        self.assertTrue(listed["can_see_all"])

    def test_the_websites_api_user_sees_every_check(self):
        setup_api_role()
        api_user = "bhc.api@example.com"
        create_agent(api_user)
        frappe.get_doc("User", api_user).add_roles(API_ROLE)
        frappe.set_user(api_user)
        self.assertTrue({self.theirs.name, self.no_lead.name} <= self.names())

    def test_a_lead_given_to_them_shows_the_check(self):
        frappe.set_user(self.bde)
        self.assertNotIn(self.no_lead.name, self.names())
        frappe.set_user("Administrator")
        self.no_lead.db_set({"lead": "CRM-LEAD-0103", "lead_owner": self.bde})
        frappe.set_user(self.bde)
        self.assertIn(self.no_lead.name, self.names())


def mirror_lead(name: str, **row) -> HDLeadMirror:
    """The hub's copy of one ERP lead (docs/lead-mirror.md), as the sync writes it."""
    return HDLeadMirror.upsert(
        {
            "name": name,
            "row": {"lead_name": name, "lead_owner": "ann@erp.example", **row},
            "payload": {"lead": {}},
            "modified": "2031-03-04 05:06:07",
        }
    )


class TestBusinessHealthCheckLeadMirror(FrappeTestCase):
    """With the hub's copy of the ERP's leads, a check reads its lead from the copy and
    follows the lead's owner when the ERP gives it to someone else."""

    def setUp(self):
        hold_commits(self)
        enable_leads()
        self.addCleanup(frappe.set_user, "Administrator")
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_typed_lead_id_is_read_from_the_copy(self):
        mirror_lead(
            "CRM-LEAD-0201", lead_name="Asha Nair", lead_owner="asha@example.com"
        )
        doc = make_business_health_check(business_name="Copy Ltd")
        doc.lead = "CRM-LEAD-0201"
        doc.save()
        self.assertEqual(
            (doc.lead_name, doc.lead_owner), ("Asha Nair", "asha@example.com")
        )
        self.assertEqual(self.crm.lead_calls, [])  # the ERP site wasn't asked

    def test_a_lead_given_to_someone_else_moves_the_check(self):
        mirror_lead("CRM-LEAD-0202", lead_name="Ravi", lead_owner="asha@example.com")
        doc = make_business_health_check(business_name="Moves Ltd")
        doc.lead = "CRM-LEAD-0202"
        doc.save()
        modified = frappe.db.get_value(DOCTYPE, doc.name, "modified")

        mirror_lead(
            "CRM-LEAD-0202", lead_name="Ravi Menon", lead_owner="ben@example.com"
        )
        self.assertEqual(
            frappe.db.get_value(DOCTYPE, doc.name, ["lead_name", "lead_owner"]),
            ("Ravi Menon", "ben@example.com"),
        )
        # the website's sync order (modified) is left alone
        self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "modified"), modified)

    def test_managers_find_leads_in_the_copy(self):
        mirror_lead("CRM-LEAD-0203", lead_name="Meena", company_name="Kerala Spices")
        mirror_lead("CRM-LEAD-0204", lead_name="Other", company_name="Elsewhere")
        found = health_checks.find_leads("kerala")
        self.assertTrue(found["mirror"])
        self.assertEqual([lead.name for lead in found["leads"]], ["CRM-LEAD-0203"])
        self.assertEqual(health_checks.find_leads("k")["leads"], [])

        agent = "bhc.finder@example.com"
        create_agent(agent)
        frappe.set_user(agent)
        with self.assertRaises(frappe.PermissionError):
            health_checks.find_leads("kerala")
