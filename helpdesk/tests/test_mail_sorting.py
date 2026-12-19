# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Phase 47: Sort new mail (docs/ticket-intake.md). One mailbox's mail is split before it makes a
ticket: notices ignored, support in Support, the rest in Messages by its purpose.

Mail comes in as the mailbox hands it to Frappe (CustomInboundMail with a raw mail)."""

import html
from email.message import EmailMessage
from unittest.mock import patch

import frappe

from helpdesk import chat_messages, inbox_purposes, mail_sorting
from helpdesk.api import intake as intake_api
from helpdesk.api import messages as messages_api
from helpdesk.channels import email as mail_channel
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import clear_domain_cache
from helpdesk.overrides.email_account import CustomInboundMail
from helpdesk.test_utils import (
    call_as_user,
    create_agent,
    enable_chatwoot_bridge,
    get_ticket_comments,
    make_domain_customer,
    make_email_account,
    make_pdf,
    make_portal_contact,
    set_intake_settings,
)
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI
from helpdesk.tests.test_inbox_purposes import (
    PURPOSE,
    SUMMARY_AI,
    FakeAI,
    PurposesCase,
    reading,
    reply,
)
from helpdesk.tests.test_mail_in_messages import ACCOUNT, CONVERSATION, TICKET, MailCase

LOG = "HD Intake Log"
SENDER = "news@shop.example"
BULK = {"List-Unsubscribe": "<https://shop.example/off>", "Precedence": "bulk"}


class ReadingAI(FakeAI):
    """Also keeps the instructions each job was given."""

    def __call__(self, system_prompt, user_message, **kw):
        result = super().__call__(system_prompt, user_message, **kw)
        self.calls[-1]["system"] = system_prompt
        return result


class SortingCase(MailCase, PurposesCase):
    """A mailbox of its own, sorted (On unless a test says otherwise), with no messaging account
    made by hand."""

    def setUp(self):
        super().setUp()
        enable_chatwoot_bridge(purposes_on=1)
        self.addCleanup(
            frappe.clear_document_cache, "HD Intake Settings", "HD Intake Settings"
        )
        self.addCleanup(frappe.clear_document_cache, "HD Settings", "HD Settings")
        clear_domain_cache()
        self.addCleanup(clear_domain_cache)
        self.help = self.purpose("Helpdesk", routing=inbox_purposes.SUPPORT)
        self.noise = self.purpose("Noise", routing=inbox_purposes.SPAM)
        self.jobs = self.purpose("Jobs", team=self.hr_team, team_only=1)
        self.mailbox = make_email_account(
            f"desk-{self.cid}@tbo.example", enable_incoming=1, append_to=TICKET
        )
        self.sort("On")

    def sort(self, mode, mailbox=None):
        name = (mailbox or self.mailbox).name
        set_intake_settings(
            rules=[], sorted_mailboxes=[{"email_account": name, "mode": mode}]
        )

    def raw(self, subject="Our new prices", body="Everything is 20% off.", **more):
        mail = EmailMessage()
        mail["From"] = f"{more.get('name', 'Shop')} <{more.get('sender', SENDER)}>"
        mail["To"] = self.mailbox.email_id
        mail["Subject"] = subject
        mail["Message-ID"] = more.get("message_id") or (
            f"<{frappe.generate_hash(length=12)}@mail.example>"
        )
        for header, value in (more.get("headers") or {}).items():
            mail[header] = value
        if more.get("in_reply_to"):
            mail["In-Reply-To"] = more["in_reply_to"]
        mail.set_content(body)
        for name, data in more.get("files") or ():
            mail.add_attachment(
                data, maintype="application", subtype="pdf", filename=name
            )
        return mail.as_bytes()

    def take(self, read=None, mailbox=None, raw=None, **more):
        """A new mail while the AI reads `read`: (its Communication or None, the AI's calls)."""
        ai = ReadingAI(read, reply("Thank you, we will look at it."))
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ), patch.object(frappe, "sendmail") as self.sendmail:
            communication = CustomInboundMail(
                raw or self.raw(**more), mailbox or self.mailbox, 1
            ).process()
        return communication, ai

    def ticket_of(self, communication):
        self.assertTrue(communication, "the mail opened nothing")
        return frappe.get_doc(TICKET, communication.reference_name)

    def logs(self, **filters):
        return frappe.get_all(
            LOG,
            filters={"email_account": self.mailbox.name, **filters},
            fields=["name", "action", "rule", "sender", "subject", "ticket", "purpose"]
            + ["reason", "mail_text", "raw_mail"],
            order_by="creation asc",
        )

    def open_tickets(self) -> int:
        return frappe.db.count(TICKET, {"email_account": self.mailbox.name})

    def acknowledged(self, address) -> bool:
        return any(
            address in str(c.kwargs.get("recipients") or "")
            for c in self.sendmail.call_args_list
        )


class TestWhereAMailGoes(SortingCase):
    def test_a_notice_is_ignored_and_kept_in_the_log(self):
        communication, ai = self.take(
            {**reading(self.noise, 96), "why": "A shop's newsletter"}, headers=BULK
        )
        self.assertIsNone(communication)
        self.assertEqual(self.open_tickets(), 0)
        (row,) = self.logs()
        self.assertEqual(
            (row.action, row.sender, row.subject, row.purpose, row.ticket),
            ("Ignored", SENDER, "Our new prices", self.noise, None),
        )
        self.assertEqual(row.reason, f"{self.noise}, 96% sure: A shop's newsletter")
        self.assertIn("20% off", row.mail_text)
        # the AI was told what the headers say, and which purpose is for such mail
        (call,) = ai.calls
        self.assertIn("sent to a list or by a machine", call["message"])
        self.assertIn("Subject: Our new prices", call["message"])
        self.assertIn(SENDER, call["message"])
        self.assertIn(f'"{self.noise}"', call["system"])
        self.assertIn("must act on", call["system"])
        self.assertIn(f'"{self.help}", never "{self.noise}"', call["system"])

    def test_a_notice_the_ai_is_less_sure_of_opens_a_support_ticket(self):
        communication, _ai = self.take(reading(self.noise, 89))
        ticket = self.ticket_of(communication)
        self.assertEqual(ticket.custom_section, "Support")
        self.assertFalse(ticket.custom_purpose)
        self.assertIn("it must be 90% sure", get_ticket_comments(ticket.name)[0])
        self.assertEqual(self.logs(), [])

    def test_support_opens_a_support_ticket_as_before(self):
        communication, ai = self.take(
            reading(self.help, 93),
            sender="ravi@trader.example",
            subject="Invoice can't be printed",
        )
        ticket = self.ticket_of(communication)
        self.assertEqual(
            (ticket.custom_section, ticket.custom_purpose, ticket.custom_ai_purpose),
            ("Support", self.help, self.help),
        )
        self.assertIsNone(mail_channel.thread_row(ticket.name))
        self.assertEqual(get_ticket_comments(ticket.name), [])
        self.assertEqual(ai.jobs(), ["inbox_purpose"])

    def test_a_job_application_goes_to_messages_for_its_team(self):
        communication, ai = self.take(
            reading(self.jobs, 94, name="Asha Nair", language="en"),
            sender="asha@mail.example",
            subject="Application: ERPNext developer",
            body="Please find my CV attached.",
            files=[("CV Asha.pdf", make_pdf(["Asha Nair, ERPNext developer"]))],
        )
        ticket = self.ticket_of(communication)
        self.assertEqual(
            (
                ticket.custom_section,
                ticket.custom_came_in_by,
                ticket.custom_purpose,
                ticket.agent_group,
                ticket.subject,
            ),
            (
                "Messages",
                "Email",
                self.jobs,
                self.hr_team,
                "Application: ERPNext developer",
            ),
        )
        row = frappe.get_doc(CONVERSATION, mail_channel.thread_row(ticket.name).name)
        self.assertEqual(
            (row.purpose, row.purpose_sure, row.purpose_unsure, row.purpose_ticket),
            (self.jobs, 94, 0, str(ticket.name)),
        )
        self.assertEqual(row.given_name, "Asha Nair")
        # read once, before the ticket; its attachment's name helped
        self.assertEqual(ai.jobs().count("inbox_purpose"), 1)
        self.assertIn("Attachments: CV Asha.pdf", ai.prompt("inbox_purpose"))
        self.assertEqual(get_ticket_comments(ticket.name), [])
        # as any Messages ticket: no acknowledgement
        self.assertFalse(self.acknowledged("asha@mail.example"))
        # a person of that team has it
        self.assertEqual(
            frappe.get_all(
                "ToDo",
                {"reference_name": ticket.name, "status": "Open"},
                pluck="allocated_to",
            ),
            [self.hr],
        )

    def test_the_ai_drafts_by_the_purpose(self):
        communication, _ai = self.take(
            reading(self.sales, 95), sender="buyer@mail.example", subject="A quote"
        )
        row = mail_channel.thread_row(communication.reference_name)
        self.assertEqual(
            frappe.db.get_value(CONVERSATION, row.name, "ai_draft"),
            "Thank you, we will look at it.",
        )
        self.assertFalse(self.acknowledged("buyer@mail.example"))

    def test_the_customers_reply_goes_to_its_thread_unsorted(self):
        first, _ai = self.take(reading(self.jobs, 94), sender="asha@mail.example")
        answer, ai = self.take(
            reading(self.noise, 99),
            sender="asha@mail.example",
            subject="Re: Our new prices",
            in_reply_to=f"<{first.message_id}>",
            headers=BULK,
        )
        self.assertEqual(answer.reference_name, first.reference_name)
        self.assertEqual(ai.jobs(), [])

    def test_unsure_or_the_fallback_opens_a_support_ticket_with_a_note(self):
        for read, words in (
            (reading(self.jobs, 55), f"best guess {self.jobs}, 55% sure"),
            (reading(self.other, 95), f"best guess {self.other}, 95% sure"),
            (reading("", 0), "no guess"),
        ):
            with self.subTest(words=words):
                communication, _ai = self.take(read, subject=f"Hello {words}")
                ticket = self.ticket_of(communication)
                self.assertEqual(ticket.custom_section, "Support")
                self.assertFalse(ticket.custom_purpose)
                self.assertIn(words, get_ticket_comments(ticket.name)[0])

    def test_without_an_answer_the_mail_opens_a_support_ticket(self):
        for read in (None, Exception("the AI is down")):
            with self.subTest(read=read):
                self.mailbox.flags.clear()
                communication, _ai = self.take(read, subject=f"Question {read}")
                ticket = self.ticket_of(communication)
                self.assertEqual(ticket.custom_section, "Support")
                # the comment is saved as HTML: its apostrophe may come back as &apos;
                self.assertIn(
                    "couldn't read", html.unescape(get_ticket_comments(ticket.name)[0])
                )

    def test_a_broken_ai_is_asked_once_per_fetch(self):
        self.take(Exception("the AI is down"), subject="One")
        communication, ai = self.take(reading(self.noise, 99), subject="Two")
        self.assertEqual(ai.jobs(), [])
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")

    def test_the_ai_gets_no_more_than_its_time_per_fetch(self):
        self.mailbox.flags.sorting_seconds = mail_sorting.FETCH_SECONDS - 1
        communication, ai = self.take(reading(self.noise, 99))
        self.assertEqual(ai.jobs(), [])
        self.assertTrue(communication)


class TestKnownCustomers(SortingCase):
    def test_a_customers_domain_is_never_ignored_or_asked_about(self):
        make_domain_customer(f"Acme {self.cid}", domain=f"acme{self.cid}.example")
        communication, ai = self.take(
            reading(self.noise, 99),
            sender=f"news@mail.acme{self.cid}.example",
            headers=BULK,
        )
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")
        self.assertEqual(ai.jobs(), [])

    def test_a_domain_two_customers_share_counts_too(self):
        domain = f"group{self.cid}.example"
        make_domain_customer(f"One {self.cid}", domain=domain)
        make_domain_customer(f"Two {self.cid}", email_domains=domain)
        self.assertTrue(mail_sorting.is_known_sender(f"a@{domain}"))

    def test_a_customers_contact_is_known_by_their_address(self):
        customer = make_domain_customer(f"Beta {self.cid}").name
        address = f"meera{self.cid}@freemail.example"
        self.assertFalse(mail_sorting.is_known_sender(address))
        make_portal_contact(customer, address)
        self.assertTrue(mail_sorting.is_known_sender(f"Meera <{address.upper()}>"))
        # the stand-in for unknown chat contacts is nobody's customer
        enable_chatwoot_bridge(purposes_on=1, default_customer=customer)
        self.assertFalse(mail_sorting.is_known_sender(address))


class TestTryAndOff(SortingCase):
    def test_try_changes_nothing_but_says_what_the_ai_would_do(self):
        self.sort("Try")
        for read, rule, words in (
            (reading(self.noise, 97), "Would be ignored", "would ignore this mail"),
            (reading(self.jobs, 92), "Would go to Messages", "to Messages"),
        ):
            with self.subTest(rule=rule):
                communication, _ai = self.take(read, subject=f"Mail {rule}")
                ticket = self.ticket_of(communication)
                self.assertEqual(ticket.custom_section, "Support")
                self.assertFalse(ticket.custom_purpose)
                self.assertIsNone(mail_channel.thread_row(ticket.name))
                self.assertIn(words, get_ticket_comments(ticket.name)[0])
                (row,) = self.logs(rule=rule)
                self.assertEqual((row.action, row.ticket), ("Tried", ticket.name))
                self.assertFalse(row.raw_mail)

    def test_try_says_nothing_of_support_or_an_unsure_mail(self):
        self.sort("Try")
        for read in (reading(self.help, 95), reading(self.jobs, 40), None):
            communication, _ai = self.take(read, subject=f"Mail {read}")
            self.assertEqual(get_ticket_comments(communication.reference_name), [])
        self.assertEqual(self.logs(), [])

    def test_off_unlisted_or_purposes_off_is_as_before(self):
        self.sort("Off")
        communication, ai = self.take(reading(self.noise, 99), subject="Off")
        self.assertEqual((bool(communication), ai.jobs()), (True, []))

        set_intake_settings(rules=[], sorted_mailboxes=[])
        communication, ai = self.take(reading(self.noise, 99), subject="Unlisted")
        self.assertEqual((bool(communication), ai.jobs()), (True, []))

        self.sort("On")
        enable_chatwoot_bridge(purposes_on=0)
        communication, ai = self.take(reading(self.noise, 99), subject="No purposes")
        self.assertEqual((bool(communication), ai.jobs()), (True, []))
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")

    def test_switched_off_again_the_mailbox_stays_in_support(self):
        # the Messages account made for it takes sorted mail only
        self.sort("Off")
        communication, _ai = self.take()
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")

    def test_the_rules_come_first(self):
        set_intake_settings(
            rules=[
                {"label": "Shop", "sender_pattern": "shop.example", "action": "Ignore"}
            ],
            sorted_mailboxes=[{"email_account": self.mailbox.name, "mode": "On"}],
        )
        communication, ai = self.take(reading(self.jobs, 99))
        self.assertEqual((communication, ai.jobs()), (None, []))


class TestTheMailbox(SortingCase):
    def test_it_gets_its_messages_account_once_for_sorted_mail_only(self):
        account = mail_channel.account_for(self.mailbox.name)
        self.assertTrue(account.sorted_mail_only)
        settings = frappe.get_single("HD Chatwoot Settings")
        self.assertTrue(mail_channel.in_messages(settings, account))
        self.sort("Try")
        self.assertEqual(
            frappe.db.count(ACCOUNT, {"email_account": self.mailbox.name}), 1
        )

    def test_one_made_by_hand_stays_as_it_is_and_is_sorted_too(self):
        # self.inbox: every new mail goes to Messages (phase 44)
        self.sort("On", self.inbox)
        self.assertFalse(self.account.sorted_mail_only)
        communication, _ai = self.take(reading(self.help, 95), mailbox=self.inbox)
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")
        self.sort("Try", self.inbox)
        communication, _ai = self.take(
            reading(self.help, 95), mailbox=self.inbox, subject="Another"
        )
        self.assertEqual(self.ticket_of(communication).custom_section, "Messages")

    def test_off_in_messages_the_mail_opens_in_support_with_a_note(self):
        self.switch(mail_channel.account_for(self.mailbox.name), in_messages=0)
        communication, _ai = self.take(reading(self.jobs, 95))
        ticket = self.ticket_of(communication)
        self.assertEqual(ticket.custom_section, "Support")
        self.assertIn("off there", get_ticket_comments(ticket.name)[0])
        self.assertTrue(
            any(self.mailbox.name in w for w in mail_sorting.warnings()),
        )

    def test_the_settings_refuse_a_mailbox_twice_or_one_that_opens_no_tickets(self):
        row = {"email_account": self.mailbox.name, "mode": "On"}
        with self.assertRaisesRegex(frappe.ValidationError, "sorted twice"):
            set_intake_settings(rules=[], sorted_mailboxes=[row, row])
        silent = make_email_account(f"out-{self.cid}@tbo.example")
        with self.assertRaisesRegex(frappe.ValidationError, "opens no tickets"):
            self.sort("Try", silent)

    def test_an_imap_mailbox_counts_by_its_folders(self):
        names = {m["name"] for m in mail_sorting.mailboxes()}
        self.assertIn(self.mailbox.name, names)
        # as Connect Mailbox makes it: IMAP, INBOX → HD Ticket
        frappe.db.set_value(
            "Email Account", self.mailbox.name, {"use_imap": 1, "append_to": None}
        )
        names = {m["name"] for m in mail_sorting.mailboxes()}
        self.assertNotIn(self.mailbox.name, names)
        self.mailbox.reload()
        folder = self.mailbox.append(
            "imap_folder", {"folder_name": "INBOX", "append_to": TICKET}
        )
        folder.db_insert()
        names = {m["name"] for m in mail_sorting.mailboxes()}
        self.assertIn(self.mailbox.name, names)

    def test_what_is_missing_is_said_in_words(self):
        self.assertEqual(mail_sorting.warnings(), [])
        frappe.db.set_value(PURPOSE, self.noise, "enabled", 0)
        frappe.db.set_value(PURPOSE, self.jobs, "team", None)
        enable_chatwoot_bridge(purposes_on=1, messages_team=None)
        spam, homeless = mail_sorting.warnings()
        self.assertIn(inbox_purposes.SPAM, spam)
        self.assertIn(self.jobs, homeless)
        self.assertNotIn(self.sales, homeless)
        enable_chatwoot_bridge(purposes_on=0)
        self.assertEqual(len(mail_sorting.warnings()), 1)


class TestNothingIsLost(SortingCase):
    def ignored(self, **more):
        communication, _ai = self.take(
            {**reading(self.noise, 96), "why": "A newsletter"}, **more
        )
        self.assertIsNone(communication)
        return self.logs()[-1]

    def test_make_a_ticket_opens_the_whole_mail_once(self):
        row = self.ignored(
            sender="asha@mail.example",
            subject="My CV",
            files=[("CV Asha.pdf", make_pdf(["Asha Nair, ERPNext developer"]))],
        )
        made = intake_api.make_ticket(row.name)
        ticket = frappe.get_doc(TICKET, made["ticket"])
        self.assertEqual(
            (ticket.subject, ticket.raised_by, ticket.custom_section),
            ("My CV", "asha@mail.example", "Support"),
        )
        communication = frappe.get_doc(
            "Communication",
            {"reference_name": ticket.name, "sent_or_received": "Received"},
        )
        self.assertTrue(
            frappe.db.exists("File", {"attached_to_name": communication.name})
        )
        self.assertIn("the AI had ignored", get_ticket_comments(ticket.name)[-1])
        shown = next(r for r in made["recent"] if r["name"] == row.name)
        self.assertEqual((shown["ticket"], shown["can_open"]), (ticket.name, False))
        # once
        self.assertEqual(intake_api.make_ticket(row.name)["ticket"], ticket.name)
        self.assertEqual(self.open_tickets(), 1)

    def test_the_same_mail_handed_over_twice_is_ignored_once(self):
        raw = self.raw()
        self.take(reading(self.noise, 96), raw=raw)
        communication, ai = self.take(reading(self.jobs, 96), raw=raw)
        self.assertIsNone(communication)
        self.assertEqual((ai.jobs(), len(self.logs())), ([], 1))

    def test_always_ignore_this_sender(self):
        row = self.ignored()
        saved = intake_api.always_ignore_sender(row.name)
        self.assertEqual(saved["sender"], SENDER)
        self.assertIn(SENDER, saved["settings"]["ignored_email_senders"])
        intake_api.always_ignore_sender(row.name)
        listed = frappe.db.get_single_value("HD Settings", "ignored_email_senders")
        self.assertEqual(listed.count(SENDER), 1)
        communication, ai = self.take(reading(self.jobs, 96), subject="Again")
        self.assertEqual((communication, ai.jobs()), (None, []))
        # a person may still open the one in the log
        self.assertTrue(intake_api.make_ticket(row.name)["ticket"])

    def test_a_mail_too_big_to_keep_isnt_ignored(self):
        with patch.object(mail_sorting, "KEEP_BYTES", 100):
            communication, _ai = self.take(reading(self.noise, 99))
        ticket = self.ticket_of(communication)
        self.assertIn("too big", get_ticket_comments(ticket.name)[0])

    def test_a_mail_that_cant_be_kept_opens_its_ticket(self):
        with patch("helpdesk.intake.log", side_effect=Exception("no room")):
            communication, _ai = self.take(reading(self.noise, 99))
        self.assertEqual(self.ticket_of(communication).custom_section, "Support")

    def test_a_rules_ignored_mail_has_nothing_to_open(self):
        from helpdesk import intake

        intake.log("Ignored", "A rule", SENDER, "Weekly")
        row = intake_api.recent_logs()[0]
        self.assertFalse(row["can_open"])
        with self.assertRaises(frappe.ValidationError):
            intake_api.make_ticket(row["name"])

    def test_only_managers_may(self):
        row = self.ignored()
        agent = create_agent(f"plain-{self.cid}@example.com").name
        for method in ("make_ticket", "always_ignore_sender"):
            with self.assertRaises(frappe.PermissionError):
                call_as_user(agent, f"helpdesk.api.intake.{method}", name=row.name)


class TestMoveToMessages(SortingCase):
    def support_ticket(self, **more):
        communication, _ai = self.take(reading(self.jobs, 50), **more)
        return self.ticket_of(communication)

    def move(self, ticket, purpose=None):
        ai = ReadingAI(reading(self.noise, 99), reply("A draft."))
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ), patch.object(frappe, "sendmail"):
            return messages_api.move_to_messages(ticket.name, purpose), ai

    def test_a_mail_that_isnt_support_moves_to_its_purposes_team(self):
        ticket = self.support_ticket(
            sender="asha@mail.example", subject="Vacancy?", body="Any vacancy?"
        )
        options = messages_api.move_to_messages_options(ticket.name)
        self.assertTrue(options["can_move"])
        # the AI's own unsure guess is offered first
        self.assertEqual(options["purpose"], self.jobs)
        names = [p["name"] for p in options["purposes"]]
        self.assertIn(self.sales, names)
        self.assertNotIn(self.noise, names)
        self.assertNotIn(self.help, names)

        moved, ai = self.move(ticket, self.jobs)
        ticket.reload()
        self.assertEqual(
            (ticket.custom_section, ticket.custom_purpose, ticket.agent_group),
            ("Messages", self.jobs, self.hr_team),
        )
        row = frappe.get_doc(CONVERSATION, moved["conversation"])
        self.assertEqual((row.hd_ticket, row.purpose), (ticket.name, self.jobs))
        self.assertEqual([m.content for m in self.kept_messages(row)], ["Any vacancy?"])
        # a person said what it is: the AI isn't asked
        self.assertNotIn("inbox_purpose", ai.jobs())
        with self.assertRaisesRegex(frappe.ValidationError, "already in Messages"):
            self.move(ticket, self.jobs)

    def test_it_may_go_to_support_and_come_back(self):
        communication, _ai = self.take(reading(self.jobs, 95))
        ticket = self.ticket_of(communication)
        chat_messages.move_to_support(ticket.name)
        moved, _ai = self.move(ticket, self.sales)
        ticket.reload()
        self.assertEqual(
            (ticket.custom_section, ticket.agent_group), ("Messages", self.sales_team)
        )
        self.assertEqual(frappe.db.count(CONVERSATION, {"hd_ticket": ticket.name}), 1)
        self.assertEqual(
            len(self.kept_messages(frappe._dict(name=moved["conversation"]))), 1
        )

    def test_a_person_must_say_what_it_is(self):
        ticket = self.support_ticket()
        for purpose in (None, self.noise, self.help):
            with self.assertRaisesRegex(frappe.ValidationError, "what the mail"):
                self.move(ticket, purpose)

    def test_a_ticket_without_a_mailbox_in_messages_stays(self):
        portal = frappe.get_doc(
            {"doctype": TICKET, "subject": "From the portal", "raised_by": SENDER}
        ).insert(ignore_permissions=True)
        self.assertFalse(messages_api.move_to_messages_options(portal.name)["can_move"])
        ticket = self.support_ticket()
        account = mail_channel.account_for(self.mailbox.name)
        self.switch(account, in_messages=0)
        self.assertFalse(messages_api.move_to_messages_options(ticket.name)["can_move"])
        with self.assertRaisesRegex(frappe.ValidationError, "off in Messages"):
            self.move(ticket, self.jobs)

    def test_someone_who_may_not_change_the_ticket_isnt_offered_it(self):
        ticket = self.support_ticket()
        with patch.object(frappe, "has_permission", return_value=False):
            self.assertFalse(
                messages_api.move_to_messages_options(ticket.name)["can_move"]
            )
            with self.assertRaises(frappe.PermissionError):
                messages_api.move_to_messages(ticket.name, self.jobs)
