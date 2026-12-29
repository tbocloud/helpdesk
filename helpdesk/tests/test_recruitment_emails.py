from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime_in_timezone

from helpdesk import recruitment_emails as emails
from helpdesk.api import hr_actions
from helpdesk.api import recruitment_emails as api
from helpdesk.integrations.crm.client import CRMError
from helpdesk.patches.v16_0_3 import hr_email_defaults
from helpdesk.test_utils import (
    FakeRecruitmentERP,
    hold_commits,
    make_email_account,
    make_tasky_user,
    run_as_user,
)

HR = ("hr@recruit.example", "Hiba Rahman")
LEAD = ("lead@recruit.example", "Rahul Das")
AGENT = ("agent@recruit.example", "Anil Kumar")
ON = {
    "email_hr": 1,
    "hr_recipients": "hr@recruit.example, jobs@recruit.example",
    "email_applicants": 1,
    "which_interviews": emails.EVERY,
    "on_scheduled": 1,
    "on_changed": 1,
    "reminder_hours": 24,
    "reply_to": "jobs@recruit.example",
}


class TestRecruitmentEmails(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        frappe.set_user("Administrator")
        make_tasky_user(*HR, roles=("HR Manager",))
        make_tasky_user(*AGENT)
        make_tasky_user(*LEAD)
        frappe.db.delete("Singles", {"doctype": emails.SETTINGS})
        frappe.db.delete(emails.TOLD)
        frappe.clear_document_cache(emails.SETTINGS, emails.SETTINGS)
        for key in (emails.FAILURE_KEY, emails.TIME_ZONE_KEY):
            frappe.cache.delete_value(key)
            self.addCleanup(frappe.cache.delete_value, key)
        self.erp = FakeRecruitmentERP()
        for target, value in (
            (
                "helpdesk.integrations.crm.client.CRMClient.from_settings",
                {"return_value": self.erp},
            ),
            ("helpdesk.recruitment_emails.check_can_send", {}),
        ):
            patcher = patch(target, **value)
            patcher.start()
            self.addCleanup(patcher.stop)
        now = get_datetime_in_timezone("Asia/Kolkata").replace(tzinfo=None)
        self.now = now.replace(microsecond=0)
        self.next_week = self.now + timedelta(days=7)

    def save(self, **changes):
        return run_as_user(HR[0], lambda: api.save_settings({**ON, **changes}))

    def reword(self, kind, subject=None, body=None, interview_round=None):
        return run_as_user(
            HR[0], lambda: api.save_wording(kind, subject, body, interview_round)
        )

    def run_job(self) -> list[dict]:
        """The emails one run sends."""
        with patch("frappe.sendmail") as sendmail:
            emails.run()
        return [c.kwargs for c in sendmail.call_args_list]

    def subjects(self) -> list[str]:
        return [m["subject"].split(" on ")[0] for m in self.run_job()]

    def test_off_until_switched_on(self):
        self.erp.error = AssertionError("nothing is read while the emails are off")
        self.assertEqual(self.run_job(), [])

    def test_hr_hears_of_each_new_application_once(self):
        self.erp.add_applicant("old@example.com")
        self.save()
        self.erp.add_applicant(applicant_name="Asha <b>Rao</b>")
        self.erp.add_applicant(
            "ravi@example.com", applicant_name="Ravi", job_title=None
        )
        first, second = self.run_job()
        self.assertEqual(
            first["recipients"], ["hr@recruit.example", "jobs@recruit.example"]
        )
        self.assertIn("for Graphic designer", first["subject"])
        self.assertIn("Asha &lt;b&gt;Rao", first["message"])
        self.assertIn(
            "/helpdesk/hr/record/Job%20Applicant/asha%40example.com", first["message"]
        )
        self.assertIn("Ravi", second["subject"])
        self.assertEqual(self.run_job(), [])

    def test_an_outage_sends_the_email_later(self):
        self.save()
        self.erp.add_applicant()
        self.erp.error = CRMError("down")
        self.assertEqual(self.run_job(), [])
        self.erp.error = None
        self.assertEqual(len(self.run_job()), 1)

    def test_an_interview_is_told_moved_and_cancelled_once_each(self):
        self.save(email_hr=0)
        self.erp.add_applicant()
        interview = self.erp.add_interview("INT-1", self.next_week)
        (told,) = self.run_job()
        self.assertEqual(told["recipients"], ["asha@example.com"])
        self.assertEqual(told["reply_to"], "jobs@recruit.example")
        self.assertIn("HR round", told["message"])
        self.assertIn(emails.time_text(self.next_week), told["message"])
        self.assertIn("TBO India", told["message"])
        self.assertEqual(self.run_job(), [])

        later = self.next_week + timedelta(days=1)
        interview["scheduled_on"] = str(later.date())
        (moved,) = self.run_job()
        self.assertIn("New time", moved["subject"])
        self.assertIn(emails.date_text(self.next_week), moved["message"])
        self.assertIn(emails.date_text(later), moved["message"])
        self.assertEqual(self.run_job(), [])

        interview["status"] = "Cancelled"
        (cancelled,) = self.run_job()
        self.assertIn("is cancelled", cancelled["subject"])
        self.assertEqual(self.run_job(), [])

    def test_an_interview_email_is_delivered_once_noted(self):
        self.save(email_hr=0)
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.erp.add_interview("INT-2", self.next_week)
        noted = []

        def refuse():
            noted.append(frappe.db.count(emails.TOLD))
            raise OSError("the mail server is down")

        with patch("frappe.sendmail") as sendmail:
            sendmail.return_value.send.side_effect = refuse
            emails.run()
        self.assertEqual(noted, [1, 2])
        # the Email Queue tries again, not the next run
        self.assertEqual(self.run_job(), [])

    def test_an_interview_saved_in_the_hub_is_emailed_at_once(self):
        def queued(act) -> list[str]:
            with (
                patch("helpdesk.api.hr_actions.hr_call", return_value={}),
                patch("frappe.enqueue") as enqueue,
            ):
                run_as_user(HR[0], act)
            return [c.args[0] for c in enqueue.call_args_list if c.args]

        def save(doctype="Interview"):
            doc = {
                "doctype": doctype,
                "interview_details": [{"interviewer": LEAD[0]}],
            }
            return lambda: hr_actions.save_hr_doc(doc)

        def cancel():
            hr_actions.act_on_hr_doc("Interview", "INT-1", "cancel")

        job = "helpdesk.recruitment_emails.run"
        self.assertNotIn(job, queued(save()))
        self.save(email_hr=0)
        self.assertIn(job, queued(save()))
        self.assertIn(job, queued(cancel))
        self.assertNotIn(job, queued(save("Goal")))

    def test_the_email_says_where_the_interview_is(self):
        for place in (
            {
                "tbo_interview_mode": "Online",
                "tbo_meeting_link": "https://meet.example.com/x",
                # left from before it was changed to online
                "tbo_interview_place": "Kochi office",
            },
            {
                "tbo_interview_mode": "Offline",
                "tbo_interview_place": "Kochi office",
            },
            {},
        ):
            with self.subTest(place=place):
                said = emails.place_of(place)
                expected = {
                    "Online": "Online: https://meet.example.com/x",
                    "Offline": "Kochi office",
                }.get(place.get("tbo_interview_mode"), "to be confirmed")
                self.assertEqual(said, expected)
        for kind in ("scheduled", "interviewer_scheduled"):
            self.assertIn("{{ interview_place }}", emails.EMAILS[kind]["body"])

    def test_the_reminder_goes_once_and_not_right_after_another_email(self):
        self.save(email_hr=0, reminder_hours=2)
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.erp.add_interview("INT-SOON", self.now + timedelta(minutes=90))
        self.assertEqual(self.subjects(), ["Your interview for Graphic designer"] * 2)
        self.assertEqual(self.run_job(), [])
        near = self.next_week - timedelta(hours=1)
        with patch("helpdesk.recruitment_emails.erp_now", return_value=near):
            self.assertEqual(
                self.subjects(), ["Reminder: your Graphic designer interview"]
            )
            self.assertEqual(self.run_job(), [])

    def test_interviews_already_planned_get_only_the_reminder(self):
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.save(email_hr=0)
        self.assertEqual(self.run_job(), [])
        near = self.next_week - timedelta(hours=1)
        with patch("helpdesk.recruitment_emails.erp_now", return_value=near):
            self.assertEqual(len(self.run_job()), 1)

    def test_first_interview_only(self):
        self.save(email_hr=0, which_interviews=emails.FIRST)
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.assertEqual(len(self.run_job()), 1)
        self.erp.add_interview("INT-2", self.next_week, interview_type="Technical")
        self.assertEqual(self.run_job(), [])

    def test_chosen_rounds_with_either_hrms(self):
        self.save(email_hr=0, which_interviews=emails.CHOSEN, rounds=["Technical"])
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.erp.add_interview("INT-2", self.next_week, interview_type="Technical")
        self.erp.add_interview(
            "INT-3", self.next_week, interview_type=None, interview_round="Technical"
        )
        self.assertEqual(len(self.run_job()), 2)

    def test_a_switched_off_email_is_not_sent(self):
        self.save(email_hr=0, on_scheduled=0, on_changed=0)
        self.erp.add_applicant()
        interview = self.erp.add_interview("INT-1", self.next_week)
        self.assertEqual(self.run_job(), [])
        interview["status"] = "Cancelled"
        self.assertEqual(self.run_job(), [])

    def test_past_interviews_and_missing_addresses_are_skipped(self):
        self.save(email_hr=0)
        self.erp.add_applicant(email_id="not an address")
        self.erp.add_interview("INT-1", self.next_week)
        self.erp.add_interview("INT-PAST", self.now - timedelta(minutes=5))
        self.assertEqual(self.run_job(), [])

    def test_wording_is_saved_filled_in_and_checked(self):
        self.save(email_hr=0)
        self.reword("applicant", "New", emails.EMAILS["applicant"]["body"])
        saved = self.reword("scheduled", "Come, {{ applicant_name }}", "<p>Hi</p>")
        by_kind = {w["kind"]: w for w in saved["wording"]}
        self.assertEqual(by_kind["scheduled"]["subject"], "Come, {{ applicant_name }}")
        doc = frappe.get_doc(emails.SETTINGS)
        self.assertFalse(doc.applicant_body, "the standard wording is stored as empty")
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.assertEqual(self.run_job()[0]["subject"], "Come, Asha Rao")
        with self.assertRaisesRegex(frappe.ValidationError, "salary"):
            self.reword("scheduled", "Hi", "<p>{{ salary }}</p>")

    def test_interviewers_are_told_each_by_name(self):
        self.save(email_hr=0, email_interviewers=1)
        self.erp.add_applicant(phone_number="98765")
        interview = self.erp.add_interview(
            "INT-1",
            self.next_week,
            interview_details=[
                {"interviewer": LEAD[0]},
                {"interviewer": "guest@else.example"},
                {"interviewer": "Administrator"},
            ],
        )
        applicant, lead, guest = self.run_job()
        self.assertEqual(applicant["recipients"], ["asha@example.com"])
        self.assertEqual(lead["recipients"], [LEAD[0]])
        self.assertIn("Hello Rahul Das", lead["message"])
        self.assertIn("98765", lead["message"])
        self.assertIn("https://erp.example/app/interview/INT-1", lead["message"])
        self.assertEqual(guest["recipients"], ["guest@else.example"])
        self.assertEqual(self.run_job(), [])

        interview["status"] = "Cancelled"
        self.assertEqual(
            [m["subject"].split(":")[0] for m in self.run_job()][1:], ["Cancelled"] * 2
        )

    def test_an_interviewer_added_later_is_told_alone(self):
        self.save(email_hr=0, email_interviewers=1)
        self.erp.add_applicant()
        interview = self.erp.add_interview("INT-1", self.next_week)
        self.assertEqual(len(self.run_job()), 1)
        interview.update(interview_details=[{"interviewer": LEAD[0]}], modified="2")
        (told,) = self.run_job()
        self.assertEqual(told["recipients"], [LEAD[0]])
        self.assertEqual(self.run_job(), [])

    def test_only_interviewers(self):
        self.save(email_hr=0, email_applicants=0, email_interviewers=1)
        self.erp.add_applicant(email_id="not an address")
        self.erp.add_interview(
            "INT-1", self.next_week, interview_details=[{"interviewer": LEAD[0]}]
        )
        self.assertEqual([m["recipients"] for m in self.run_job()], [[LEAD[0]]])

    def test_interviewers_switched_on_later_hear_only_of_changes(self):
        self.save(email_hr=0)
        self.erp.add_applicant()
        interview = self.erp.add_interview(
            "INT-1", self.next_week, interview_details=[{"interviewer": LEAD[0]}]
        )
        self.assertEqual(len(self.run_job()), 1)
        self.save(email_hr=0, email_interviewers=1)
        interview["modified"] = "2"
        self.assertEqual(self.run_job(), [])
        interview["scheduled_on"] = str((self.next_week + timedelta(days=1)).date())
        self.assertEqual(len(self.run_job()), 2)

    def test_changes_while_the_emails_were_off_are_not_emailed(self):
        self.save(email_hr=0)
        self.erp.add_applicant()
        interview = self.erp.add_interview("INT-1", self.next_week)
        self.run_job()
        self.save(email_hr=0, email_applicants=0)
        interview["scheduled_on"] = str((self.next_week + timedelta(days=1)).date())
        self.save(email_hr=0)
        self.assertEqual(self.run_job(), [])

    def test_a_round_can_have_its_own_text(self):
        self.save(email_hr=0, email_interviewers=1)
        self.reword("scheduled", "Any round", "<p>Hi</p>")
        self.reword("scheduled", "Bring a laptop", "<p>Hi</p>", "Technical")
        self.erp.add_applicant()
        self.erp.add_interview("INT-1", self.next_week)
        self.erp.add_interview("INT-2", self.next_week, interview_type="Technical")
        self.assertEqual(
            [m["subject"] for m in self.run_job()], ["Any round", "Bring a laptop"]
        )
        saved = self.reword("scheduled", interview_round="Technical")
        by_kind = {w["kind"]: w for w in saved["wording"]}
        self.assertEqual(by_kind["scheduled"]["rounds"], {})
        with self.assertRaisesRegex(frappe.ValidationError, "salary"):
            self.reword("scheduled", "{{ salary }}", "", "Technical")
        with self.assertRaises(frappe.ValidationError):
            self.reword("applicant", "Hi", "", "Technical")

    def test_the_welcome_is_on_and_has_one_text(self):
        data = run_as_user(HR[0], api.get_settings)
        self.assertEqual(data["settings"]["welcome_new_employees"], 1)
        self.assertEqual(data["settings"]["celebrate_first_sign_in"], 1)
        welcome = next(w for w in data["wording"] if w["kind"] == "welcome")
        self.assertEqual(welcome["to"], "employee")
        with self.assertRaisesRegex(frappe.ValidationError, "per round"):
            self.reword("welcome", "Hi", "<p>Hi</p>", interview_round="HR round")
        with self.assertRaisesRegex(frappe.ValidationError, "nothing to fill in"):
            self.reword("welcome", "Hi {{ interview_date }}")

    def test_the_patch_keeps_the_defaults_unless_they_were_changed(self):
        # settings saved before these existed have no value for them
        frappe.db.set_single_value(emails.SETTINGS, "reply_to", "jobs@recruit.example")
        frappe.db.set_single_value(emails.SETTINGS, "celebrate_first_sign_in", 0)
        hr_email_defaults.execute()
        values = frappe.db.get_singles_dict(emails.SETTINGS)
        self.assertEqual(int(values.welcome_new_employees), 1)
        self.assertEqual(int(values.celebrate_first_sign_in), 0)
        self.assertEqual(int(values.remind_hr_days), 7)

    def test_a_changed_link_survives_saving(self):
        body = '<p>See <a href="{{ application_link }}">it</a></p>'
        self.save()
        self.reword("applicant", "New", body)
        self.erp.add_applicant()
        self.assertIn('href="http', self.run_job()[0]["message"])

    def test_the_emails_come_from_the_chosen_account(self):
        account = make_email_account("careers@recruit.example", enable_outgoing=1)
        listed = self.save(send_from=account.name)["senders"]
        self.assertIn("careers@recruit.example", [s["email_id"] for s in listed])
        self.erp.add_applicant()
        self.assertIn("careers@recruit.example", self.run_job()[0]["sender"])
        # it stops sending: the default account takes over
        frappe.db.set_value("Email Account", account.name, "enable_outgoing", 0)
        self.erp.add_applicant("ravi@example.com")
        self.assertIsNone(self.run_job()[0]["sender"])

    def test_an_account_that_does_not_send_is_refused(self):
        account = make_email_account("inbox@recruit.example", enable_outgoing=0)
        frappe.db.set_value("Email Account", account.name, "enable_outgoing", 0)
        with self.assertRaisesRegex(frappe.ValidationError, "can't send"):
            self.save(send_from=account.name)

    def test_incomplete_settings_are_refused(self):
        for changes in (
            {"hr_recipients": ""},
            {"hr_recipients": "nobody"},
            {"which_interviews": emails.CHOSEN, "rounds": []},
            {"on_scheduled": 0, "on_changed": 0, "reminder_hours": 0},
            {"reminder_hours": -1},
        ):
            with self.subTest(changes), self.assertRaises(frappe.ValidationError):
                self.save(**changes)

    def test_switching_on_needs_the_erp_site(self):
        self.erp.error = CRMError("no permission")
        with self.assertRaisesRegex(frappe.ValidationError, "no permission"):
            self.save()

    def test_a_test_goes_to_the_person_asking(self):
        for kind in emails.EMAILS:
            with patch("frappe.sendmail") as sendmail:
                run_as_user(HR[0], lambda kind=kind: api.send_test(kind))
            sent = sendmail.call_args.kwargs
            self.assertEqual(sent["recipients"], [HR[0]])
            self.assertNotIn("{{", sent["subject"] + sent["message"])

    def test_only_hr_managers_and_admins(self):
        self.assertEqual(run_as_user(HR[0], api.get_rounds), ["HR round", "Technical"])
        for call in (
            api.get_settings,
            api.get_rounds,
            lambda: api.save_settings({}),
            lambda: api.save_wording("applicant"),
            lambda: api.send_test("applicant"),
        ):
            with self.assertRaises(frappe.PermissionError):
                run_as_user(AGENT[0], call)
