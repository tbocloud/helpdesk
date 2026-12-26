from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api import lead_email
from helpdesk.api import leads as leads_api
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    create_agent,
    enable_leads,
    give_email_account,
    hold_commits,
    lead_mail_recipient,
    make_email_account,
    make_email_template,
)

MANAGER = "mail.manager@leads.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
SALES = "Sales Desk"


class TestLeadEmail(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(MANAGER, "Mira", "Mail")
        enable_leads()
        frappe.db.set_value("Email Account", {}, "enable_outgoing", 0)
        self.account = make_email_account(
            "sales@leads.example", email_account_name=SALES
        )
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)
        frappe.set_user(MANAGER)

    def send(self, recipients, **values):
        """send_lead_email as the dialog posts it: (result, the queued job's kwargs)."""
        params = {
            "recipients": recipients,
            "sender": SALES,
            "subject": "Hello {{ first_name }}",
            "message": "<p>Dear {{ lead_name }} of {{ doc.company_name }}</p>",
            **values,
        }
        with patch.object(lead_email.frappe, "enqueue") as enqueue:
            result = lead_email.send_lead_email(**params)
        return result, enqueue.call_args.kwargs

    def run_job(self, job):
        """The queued job, run here with sendmail caught: its calls."""
        self.crm.lead_answers.setdefault("log_message_sent", {})
        args = {
            k: v
            for k, v in job.items()
            if k not in ("queue", "timeout", "enqueue_after_commit")
        }
        with patch.object(lead_email.frappe, "sendmail") as sendmail:
            lead_email.send_and_log(**args)
        return sendmail

    def test_the_options_list_outgoing_accounts_and_templates(self):
        frappe.set_user("Administrator")
        make_email_account("own@leads.example", email_account_name="Own Box")
        give_email_account(MANAGER, "Own Box")
        make_email_template("Lead intro", "Hi {{ lead_name }}", "<p>Intro</p>")
        frappe.set_user(MANAGER)
        options = lead_email.get_lead_email_options()
        self.assertEqual(
            [s["name"] for s in options["senders"]][:2], ["Own Box", SALES]
        )
        intro = next(t for t in options["templates"] if t["name"] == "Lead intro")
        self.assertEqual(
            (intro["subject"], intro["message"]), ("Hi {{ lead_name }}", "<p>Intro</p>")
        )

    def test_each_lead_gets_its_own_email_filled_in_for_it(self):
        result, job = self.send(
            [
                lead_mail_recipient(
                    "LEAD-1",
                    "anu@client.example",
                    lead_name="Anu <Raj>",
                    company_name="Vastu",
                ),
                lead_mail_recipient("LEAD-2", "ben@client.example", lead_name="Ben"),
            ],
            cc="boss@leads.example",
        )
        self.assertEqual(result, {"queued": 2, "skipped": []})
        self.assertEqual((job["user"], job["sender"]), (MANAGER, "sales@leads.example"))
        sendmail = self.run_job(job)
        first = sendmail.call_args_list[0].kwargs
        self.assertEqual(first["recipients"], ["anu@client.example"])
        self.assertEqual(first["cc"], ["boss@leads.example"])
        self.assertEqual(first["sender"], "sales@leads.example")
        self.assertEqual(first["subject"], "Hello Anu")
        # the lead's name is the ERP site's text: escaped in the message
        self.assertEqual(first["message"], "<p>Dear Anu &lt;Raj&gt; of Vastu</p>")
        self.assertEqual(sendmail.call_count, 2)

    def test_leads_without_a_usable_address_are_skipped_and_repeats_sent_once(self):
        result, job = self.send(
            [
                lead_mail_recipient("LEAD-1", "anu@client.example"),
                lead_mail_recipient("LEAD-2", "ANU@client.example"),
                lead_mail_recipient("LEAD-3", "", lead_name="No Mail"),
                lead_mail_recipient("LEAD-4", "not-an-address"),
            ]
        )
        self.assertEqual(result["queued"], 1)
        self.assertEqual([s["lead"] for s in result["skipped"]], ["LEAD-3", "LEAD-4"])
        self.assertEqual([r["lead"] for r in job["to_send"]], ["LEAD-1"])

    def test_nothing_is_sent_when_no_lead_has_an_address(self):
        with self.assertRaises(frappe.ValidationError):
            self.send([lead_mail_recipient("LEAD-1")])

    def test_only_an_outgoing_account_may_send(self):
        frappe.set_user("Administrator")
        make_email_account(
            "off@leads.example", email_account_name="Off Box", enable_outgoing=0
        )
        frappe.set_user(MANAGER)
        with self.assertRaises(frappe.ValidationError):
            self.send(
                [lead_mail_recipient("LEAD-1", "a@client.example")], sender="Off Box"
            )

    def test_a_wrong_cc_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            self.send([lead_mail_recipient("LEAD-1", "a@client.example")], cc="boss@")

    def test_a_template_placeholder_is_not_run_as_jinja(self):
        _, job = self.send(
            [lead_mail_recipient("LEAD-1", "a@client.example")],
            subject="{{ frappe.session.user }}",
        )
        sendmail = self.run_job(job)
        self.assertEqual(
            sendmail.call_args.kwargs["subject"], "{{ frappe.session.user }}"
        )

    def test_the_emails_land_on_the_timelines_as_the_sender(self):
        _, job = self.send(
            [lead_mail_recipient("LEAD-1", "a@client.example", lead_name="Anu")]
        )
        self.run_job(job)
        ((_name, post, params),) = self.crm.lead_calls
        self.assertTrue(post)
        self.assertEqual(
            (params["name"], params["channel"], params["acting_user"]),
            ("LEAD-1", "email", MANAGER),
        )
        self.assertEqual(params["text"], "Hello Anu\n\nDear Anu of")

    def test_a_timeline_the_erp_site_refuses_does_not_stop_the_rest(self):
        self.crm.lead_answers["log_message_sent"] = CRMError("x", 403, "no")
        _, job = self.send(
            [
                lead_mail_recipient("LEAD-1", "a@client.example"),
                lead_mail_recipient("LEAD-2", "b@client.example"),
            ]
        )
        logged = frappe.db.count("Error Log")
        sendmail = self.run_job(job)
        self.assertEqual((sendmail.call_count, len(self.crm.lead_calls)), (2, 2))
        # nobody watches the job: each refusal is kept where an admin can see it
        self.assertEqual(frappe.db.count("Error Log"), logged + 2)

    def test_select_all_reads_every_page_of_the_list(self):
        rows = [
            {
                "name": f"LEAD-{i}",
                "lead_name": f"L{i}",
                "email_id": f"l{i}@x.example",
                "tbo_stage": "New Lead",
            }
            for i in range(150)
        ]

        def page(start=0, page_length=20, **params):
            return {"rows": rows[start : start + page_length], "total": len(rows)}

        with patch.object(leads_api, "list_leads", side_effect=page) as listed:
            picked = leads_api.pick_all_leads(view="all", stage="New Lead", start=40)
        self.assertEqual(len(picked), 150)
        self.assertEqual(
            picked[0],
            {
                "name": "LEAD-0",
                "lead_name": "L0",
                "company_name": None,
                "email_id": "l0@x.example",
            },
        )
        # the list's filters reach every page; its own page does not
        self.assertEqual(listed.call_args.kwargs["stage"], "New Lead")
        self.assertEqual(listed.call_args.kwargs["start"], 100)
