# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Phase 44: an email address's mail in Messages (docs/messages.md, "Phase 44").

Mail comes in as the mailbox hands it to Frappe (CustomInboundMail with a raw mail), so the ticket,
its Communication and the hooks run as they do on a site. Sending is caught at frappe.sendmail."""

import time
from email.message import EmailMessage
from email.utils import formatdate
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlparse

import frappe
import jwt
from frappe.utils import add_to_date, get_url, now_datetime

from helpdesk import ai_receptionist, chat_messages
from helpdesk.api import messages as messages_api
from helpdesk.channels import email as mail_channel
from helpdesk.channels import mail_signin
from helpdesk.chatwoot_bridge import ChatConversation
from helpdesk.overrides.email_account import CustomInboundMail
from helpdesk.test_utils import (
    ai_chat_answer,
    create_agent,
    enable_chatwoot_bridge,
    make_email_account,
    make_image_bytes,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI
from helpdesk.tests.test_inbox_purposes import (
    PURPOSE,
    SUMMARY_AI,
    FakeAI,
    PurposesCase,
    reading,
    reply,
)

ACCOUNT = "HD Messaging Account"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
TICKET = "HD Ticket"
CUSTOMER = "asha.nair@customer.example"

GMAIL_REPLY = """<div dir="ltr">Yes, Tuesday works for us.</div><br>
<div class="gmail_quote"><div dir="ltr" class="gmail_attr">On Mon, 7 Dec 2026 at 10:02, TBO
&lt;info@tbo.example&gt; wrote:<br></div><blockquote class="gmail_quote">Shall we meet on
Tuesday?</blockquote></div>"""
OUTLOOK_REPLY = """<div>Please send the quote.</div><div><br></div>
<div id="appendonsend"></div><hr><div id="divRplyFwdMsg"><b>From:</b> TBO
&lt;info@tbo.example&gt;<br><b>Sent:</b> Monday, 7 December 2026<br><b>Subject:</b> Quote</div>
<div>Here is our earlier mail.</div>"""
APPLE_REPLY = """<div>Thank you, received.</div><div><br><blockquote type="cite"><div>On 7 Dec
2026, at 10:02, TBO &lt;info@tbo.example&gt; wrote:</div><div>The invoice is attached.</div>
</blockquote></div>"""


def raw_mail(
    to: str,
    subject: str,
    body: str,
    html: str | None = None,
    sender: str = CUSTOMER,
    message_id: str | None = None,
    in_reply_to: str | None = None,
    files: tuple = (),
    date: str | None = None,
) -> bytes:
    mail = EmailMessage()
    mail["From"] = f"Asha Nair <{sender}>"
    mail["To"] = to
    mail["Subject"] = subject
    mail["Message-ID"] = (
        message_id or f"<{frappe.generate_hash(length=12)}@mail.example>"
    )
    if date:
        mail["Date"] = date
    if in_reply_to:
        mail["In-Reply-To"] = in_reply_to
        mail["References"] = in_reply_to
    mail.set_content(body)
    if html:
        mail.add_alternative(html, subtype="html")
    for name, data, maintype, subtype in files:
        mail.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return mail.as_bytes()


def to_customer(sendmail) -> list:
    """The mails a patched frappe.sendmail was asked to send to the customer."""
    return [
        call
        for call in sendmail.call_args_list
        if CUSTOMER in str(call.kwargs.get("recipients") or "")
    ]


class MailCase(TicketsCase):
    def setUp(self):
        super().setUp()
        # nothing read by the AI here unless a test says so: phase 35's and 34's switches off
        enable_chatwoot_bridge(
            voice_notes=0, pictures_and_files=0, shared_posts=0, purposes_on=0
        )
        frappe.db.set_single_value("HD Settings", "enable_reply_email_via_agent", 1)
        frappe.db.set_single_value("HD Settings", "skip_email_workflow", 0)
        self.address = f"info-{self.cid}@tbo.example"
        self.inbox = make_email_account(
            self.address, enable_incoming=1, append_to=TICKET
        )
        self.account = self.connect(self.inbox.name)

    def connect(self, email_account, in_messages=1, ai_replies=0):
        account = frappe.get_doc(
            {
                "doctype": ACCOUNT,
                "account_name": f"Mail {email_account}",
                "connection": "Email",
                "email_account": email_account,
                "enabled": 1,
            }
        ).insert(ignore_permissions=True)
        self.switch(account, in_messages=in_messages, ai_replies=ai_replies)
        return account

    def switch(self, account, **values):
        settings = frappe.get_single("HD Chatwoot Settings")
        for row in settings.inboxes:
            if row.messaging_account == account.name:
                row.update(values)
        settings.save(ignore_permissions=True)

    def receive(
        self, subject="Training for our team", body="Do you train teams?", **kw
    ):
        inbox = kw.pop("inbox", self.inbox)
        communication = CustomInboundMail(
            raw_mail(inbox.email_id, subject, body, **kw), inbox, 1
        ).process()
        self.assertTrue(communication, "the mail was not taken in")
        return communication

    def message_id(self, communication) -> str:
        return frappe.db.get_value("Communication", communication.name, "message_id")

    def thread(self, communication):
        return mail_channel.thread_row(communication.reference_name)

    def kept_messages(self, row, **filters):
        return frappe.get_all(
            MESSAGE,
            filters={"conversation": row.name, **filters},
            fields=[
                "name",
                "direction",
                "sender_type",
                "kind",
                "content",
                "channel_message_id",
            ],
            order_by="sent_at asc, chatwoot_message_id asc",
        )

    def chat(self, row):
        return ChatConversation(
            frappe.get_doc(CONVERSATION, row.name),
            frappe.get_single("HD Chatwoot Settings"),
        )


class TestMailIn(MailCase):
    def test_a_mail_to_an_address_in_messages_makes_a_messages_ticket_and_its_thread(
        self,
    ):
        communication = self.receive()
        ticket = frappe.get_doc(TICKET, communication.reference_name)
        self.assertEqual(
            (ticket.custom_section, ticket.custom_came_in_by, ticket.agent_group),
            ("Messages", "Email", self.team),
        )
        # the mail keeps its sender's subject
        self.assertEqual(ticket.subject, "Training for our team")
        row = frappe.get_doc(CONVERSATION, self.thread(communication).name)
        self.assertEqual(
            (row.connection, row.channel, row.hd_ticket, row.contact_email),
            ("Email", "Channel::Email", ticket.name, CUSTOMER),
        )
        # a mail's From is the sender's word: their tickets don't open to the AI by it
        self.assertEqual(row.identity_verified, 0)
        # a person answers mail: the AI never has it
        self.assertEqual(row.status, "Open")
        messages = self.kept_messages(row)
        self.assertEqual(
            [(m.direction, m.sender_type, m.content) for m in messages],
            [("In", "Customer", "Do you train teams?")],
        )
        self.assertEqual(messages[0].channel_message_id, communication.name)

    def test_the_customers_reply_joins_the_thread_without_the_quoted_mail(self):
        first = self.receive()
        reply = self.receive(
            subject="Re: Training for our team",
            body=(
                "Thanks, ten people.\n\nOn Mon, 7 Dec 2026 at 10:02, TBO <info@tbo.example> "
                "wrote:\n> We do. How many people?"
            ),
            in_reply_to=self.message_id(first),
        )
        self.assertEqual(reply.reference_name, first.reference_name)
        row = self.thread(first)
        self.assertEqual(
            frappe.db.count(CONVERSATION, {"hd_ticket": first.reference_name}), 1
        )
        self.assertEqual(
            [m.content for m in self.kept_messages(row)],
            ["Do you train teams?", "Thanks, ten people."],
        )

    def test_the_same_mail_is_kept_once(self):
        communication = self.receive()
        row = self.thread(communication)
        mail_channel.log(row, communication)
        self.assertEqual(len(self.kept_messages(row)), 1)

    def test_an_address_not_in_messages_stays_in_support(self):
        other = make_email_account(
            f"sales-{self.cid}@tbo.example", enable_incoming=1, append_to=TICKET
        )
        communication = self.receive(inbox=other)
        self.assertEqual(
            frappe.db.get_value(TICKET, communication.reference_name, "custom_section"),
            "Support",
        )
        self.assertIsNone(self.thread(communication))

    def test_in_messages_unticked_keeps_the_address_in_support(self):
        self.switch(self.account, in_messages=0)
        communication = self.receive()
        self.assertEqual(
            frappe.db.get_value(TICKET, communication.reference_name, "custom_section"),
            "Support",
        )
        self.assertIsNone(self.thread(communication))

    def test_a_thread_from_before_the_switch_stays_in_tickets(self):
        self.switch(self.account, in_messages=0)
        first = self.receive()
        self.switch(self.account, in_messages=1)
        reply = self.receive(
            subject="Re: Training for our team",
            body="Any news?",
            in_reply_to=self.message_id(first),
        )
        self.assertEqual(reply.reference_name, first.reference_name)
        self.assertEqual(
            frappe.db.get_value(TICKET, first.reference_name, "custom_section"),
            "Support",
        )
        self.assertIsNone(self.thread(first))

    def test_the_messages_section_off_leaves_mail_in_support(self):
        enable_chatwoot_bridge(messages_section=0)
        communication = self.receive()
        self.assertEqual(
            frappe.db.get_value(TICKET, communication.reference_name, "custom_section"),
            "Support",
        )

    def test_attachments_come_as_the_messages_files(self):
        communication = self.receive(
            files=(("photo.png", make_image_bytes("PNG"), "image", "png"),)
        )
        row = self.thread(communication)
        message = self.kept_messages(row)[0]
        files = frappe.get_all(
            "HD Chat Message File",
            filters={"parent": message.name},
            fields=["file_name", "file_type", "source_url", "file"],
        )
        self.assertEqual(
            [(f.file_name, f.file_type) for f in files], [("photo.png", "Image")]
        )
        self.assertTrue(files[0].source_url.startswith(mail_channel.FILE_PREFIX))
        # the copy job took it from the mail
        self.assertTrue(files[0].file)

    def test_a_file_of_another_thread_is_never_copied(self):
        mine = self.receive(
            files=(("photo.png", make_image_bytes("PNG"), "image", "png"),)
        )
        other = self.thread(self.receive(sender="ravi@other.example"))
        upload = frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": "Communication",
                "attached_to_name": mine.name,
            },
            pluck="name",
        )[0]
        from helpdesk.chat_messages import MediaNotFetched

        with self.assertRaises(MediaNotFetched):
            mail_channel.fetch_attachment(
                frappe._dict(conversation=other.name),
                frappe._dict(source_url=f"{mail_channel.FILE_PREFIX}{upload}"),
                10**7,
            )

    def test_spam_follows_the_senders_address_to_their_next_mail(self):
        first = self.thread(self.receive())
        frappe.db.set_value(CONVERSATION, first.name, "spam", 1)
        second = self.thread(self.receive(subject="Another offer"))
        self.assertEqual(frappe.db.get_value(CONVERSATION, second.name, "spam"), 1)

    def test_not_spam_clears_the_senders_other_threads_too(self):
        # review: the mark follows the address both ways, or a cleared sender stays spam
        first = self.thread(self.receive())
        frappe.db.set_value(CONVERSATION, first.name, "spam", 1)
        second = self.thread(self.receive(subject="Another offer"))
        cleared = chat_messages.clear_spam(self.chat(second))
        self.assertIn(first.name, cleared)
        self.assertEqual(frappe.db.get_value(CONVERSATION, first.name, "spam"), 0)
        third = self.thread(self.receive(subject="A real question"))
        self.assertEqual(frappe.db.get_value(CONVERSATION, third.name, "spam"), 0)

    def test_a_mail_on_a_chats_ticket_makes_no_second_conversation(self):
        # review: the customer answers an update about their WhatsApp chat by mail, to this
        # address. Their chat's ticket has no address of its own, and keeps its one conversation
        from helpdesk.test_utils import make_chat_conversation, make_ticket

        ticket = make_ticket(subject="Chat about training", raised_by=CUSTOMER).name
        frappe.db.set_value(TICKET, ticket, "custom_section", chat_messages.MESSAGES)
        make_chat_conversation(
            self.cid,
            channel="Channel::Whatsapp",
            connection="WhatsApp",
            hd_ticket=ticket,
        )
        comm = frappe._dict(
            reference_name=ticket,
            email_account=self.inbox.name,
            sender=CUSTOMER,
            sender_full_name="Asha Nair",
        )
        settings = frappe.get_single("HD Chatwoot Settings")
        self.assertIsNone(mail_channel.start_thread(settings, comm))
        # nor a ticket of the address that has its conversation already
        frappe.db.set_value(TICKET, ticket, "email_account", self.inbox.name)
        self.assertIsNone(mail_channel.start_thread(settings, comm))
        self.assertEqual(frappe.db.count(CONVERSATION, {"hd_ticket": ticket}), 1)


class TestMailOut(MailCase):
    def test_a_reply_from_messages_goes_out_as_the_tickets_mail_and_is_kept_once(self):
        communication = self.receive()
        row = self.thread(communication)
        with patch.object(frappe, "sendmail") as sendmail:
            messages_api.send_message(row.name, text="Yes, we train teams of any size.")
        sendmail.assert_called_once()
        sent = sendmail.call_args.kwargs
        self.assertEqual(sent["subject"], "Re: Training for our team")
        self.assertEqual(sent["recipients"], CUSTOMER)
        self.assertEqual(sent["sender"], self.address)
        replies = frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": TICKET,
                "reference_name": communication.reference_name,
                "sent_or_received": "Sent",
            },
            pluck="name",
        )
        self.assertEqual(len(replies), 1)
        out = self.kept_messages(row, direction="Out")
        self.assertEqual(
            [(m.sender_type, m.channel_message_id) for m in out],
            [("Staff", replies[0])],
        )
        self.assertIn("Yes, we train teams of any size.", out[0].content)

    def test_a_reply_from_the_ticket_page_shows_in_messages(self):
        communication = self.receive()
        ticket = frappe.get_doc(TICKET, communication.reference_name)
        with patch.object(frappe, "sendmail") as sendmail:
            ticket.reply_via_agent(message="<p>Our trainer will call you.</p>")
        # by mail once, never also "into the chat"
        sendmail.assert_called_once()
        out = self.kept_messages(self.thread(communication), direction="Out")
        self.assertEqual(
            [(m.sender_type, m.content) for m in out],
            [("Staff", "Our trainer will call you.")],
        )

    def test_a_note_is_never_sent(self):
        row = self.thread(self.receive())
        with patch.object(frappe, "sendmail") as sendmail:
            messages_api.send_message(row.name, text="Call them after 3", private=1)
        sendmail.assert_not_called()
        self.assertEqual(
            [m.kind for m in self.kept_messages(row, direction="Out")], ["Note"]
        )

    def test_nothing_but_a_persons_reply_goes_out_by_mail(self):
        chat = self.chat(self.thread(self.receive()))
        with patch.object(frappe, "sendmail") as sendmail:
            self.assertIsNone(
                chat.sender.send_text(chat, "Hello from the AI", as_ai=True)
            )
            self.assertIsNone(chat.post_as_ai("Hello from the AI"))
            self.assertFalse(
                chat.post_agent_reply("<p>Resolved</p>", sender_type="System")
            )
        sendmail.assert_not_called()
        self.assertIn("AI drafts", chat.sender.last_error)
        self.assertFalse(ai_receptionist.may_write(chat))

    def test_a_mail_thread_is_reached_only_by_mail(self):
        communication = self.receive()
        ticket = frappe.get_doc(TICKET, communication.reference_name)
        self.assertFalse(ticket.reaches_customer_without_email())


class TestTheAIOnMail(MailCase):
    def test_the_ai_drafts_and_sends_nothing(self):
        self.switch(self.account, ai_replies=1)
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("We do. How many people?")
        ), patch.object(frappe, "sendmail") as sendmail:
            communication = self.receive()
        # the team's assignment notice goes to a colleague; nothing to the customer
        self.assertEqual(to_customer(sendmail), [])
        row = frappe.get_doc(CONVERSATION, self.thread(communication).name)
        self.assertEqual(row.ai_draft, "We do. How many people?")
        self.assertEqual(row.status, "Open")
        self.assertEqual(self.kept_messages(row, direction="Out"), [])

    def test_no_draft_while_the_addresss_ai_replies_are_off(self):
        with patch(AI_CONFIGURED, return_value=True), patch(
            CALL_AI, return_value=ai_chat_answer("We do.")
        ) as ai:
            communication = self.receive()
        ai.assert_not_called()
        self.assertFalse(
            frappe.db.get_value(
                CONVERSATION, self.thread(communication).name, "ai_draft"
            )
        )


class TestMailWithPurposes(MailCase, PurposesCase):
    def setUp(self):
        super().setUp()
        enable_chatwoot_bridge(purposes_on=1)
        self.switch(self.account, ai_replies=1)

    def receive_read(self, read, answer, **kw):
        ai = FakeAI(read, answer)
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ), patch.object(frappe, "sendmail") as sendmail:
            communication = self.receive(**kw)
        return communication, ai, sendmail

    def test_an_automatic_purpose_still_only_drafts_on_mail(self):
        communication, ai, sendmail = self.receive_read(
            reading(self.sales, 92, subject="Wants ERPNext"),
            reply("We implement ERPNext for traders."),
        )
        ticket = frappe.get_doc(TICKET, communication.reference_name)
        # routed by its purpose; the subject stays the sender's own
        self.assertEqual(
            (ticket.custom_purpose, ticket.agent_group, ticket.subject),
            (self.sales, self.sales_team, "Training for our team"),
        )
        row = frappe.get_doc(CONVERSATION, self.thread(communication).name)
        self.assertEqual(row.ai_draft, "We implement ERPNext for traders.")
        self.assertEqual(self.kept_messages(row, direction="Out"), [])
        self.assertEqual(to_customer(sendmail), [])
        # the reader saw the subject
        read = next(c for c in ai.calls if c["job"] == "inbox_purpose")
        self.assertIn("Subject: Training for our team", read["message"])

    def test_a_purpose_with_the_ai_off_gets_no_draft(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        communication, ai, _sendmail = self.receive_read(
            reading(self.sales, 92), reply("We implement ERPNext.")
        )
        self.assertFalse(
            frappe.db.get_value(
                CONVERSATION, self.thread(communication).name, "ai_draft"
            )
        )
        self.assertFalse([c for c in ai.calls if c["job"] == "inbox_reply"])


class TestTheScreen(MailCase):
    def test_the_list_shows_the_subject_and_finds_it(self):
        communication = self.receive(subject=f"Quote {self.cid}")
        rows = messages_api.get_conversations(view="all", search=f"Quote {self.cid}")[
            "data"
        ]
        self.assertEqual(
            [(r["mail"], r["subject"], r["ticket"]) for r in rows],
            [(True, f"Quote {self.cid}", communication.reference_name)],
        )
        by_address = messages_api.get_conversations(view="all", search=CUSTOMER)["data"]
        self.assertIn(self.thread(communication).name, [r["name"] for r in by_address])

    def test_show_the_whole_mail(self):
        communication = self.receive(
            subject="Meeting",
            body="Yes, Tuesday works for us.",
            html=GMAIL_REPLY,
        )
        row = self.thread(communication)
        shown = messages_api.get_conversation(row.name)
        message = shown["messages"][0]
        self.assertEqual(message["text"], "Yes, Tuesday works for us.")
        self.assertTrue(message["mail"])
        whole = messages_api.get_mail(row.name, message["name"])["html"]
        self.assertIn("Shall we meet", whole)

    def test_the_whole_mail_of_another_thread_is_refused(self):
        mine = self.thread(self.receive())
        other = self.thread(self.receive(sender="ravi@other.example"))
        theirs = self.kept_messages(other)[0].name
        with self.assertRaises(frappe.DoesNotExistError):
            messages_api.get_mail(mine.name, theirs)

    def test_the_ticket_page_shows_the_mail_itself_not_a_chat(self):
        communication = self.receive()
        self.assertIsNone(
            messages_api.get_ticket_chat(communication.reference_name)["chat"]
        )

    def test_only_people_who_use_messages_open_a_mail_thread(self):
        row = self.thread(self.receive())
        outsider = create_agent(f"outsider-{self.cid}@example.com")
        frappe.set_user(outsider.name)
        with self.assertRaises(frappe.PermissionError):
            messages_api.get_conversation(row.name)
        with self.assertRaises(frappe.PermissionError):
            messages_api.get_mail(row.name, "anything")

    def test_move_to_support_takes_the_ticket_back_to_tickets(self):
        communication = self.receive()
        with patch.object(frappe, "sendmail") as sendmail:
            chat_messages.move_to_support(communication.reference_name)
        sendmail.assert_not_called()
        self.assertEqual(
            frappe.db.get_value(TICKET, communication.reference_name, "custom_section"),
            "Support",
        )


class TestTheAccount(MailCase):
    def test_an_email_account_that_receives_no_mail_is_refused(self):
        quiet = make_email_account(f"quiet-{self.cid}@tbo.example")
        with self.assertRaises(frappe.ValidationError):
            self.connect(quiet.name)

    def test_a_whatsapp_account_needs_its_number_id(self):
        # review: the form asks for it, and so does the server
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(
                {
                    "doctype": ACCOUNT,
                    "account_name": f"WhatsApp none {self.cid}",
                    "connection": "WhatsApp",
                    "enabled": 0,
                }
            ).insert(ignore_permissions=True)

    def test_an_email_account_is_needed(self):
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(
                {
                    "doctype": ACCOUNT,
                    "account_name": f"Mail none {self.cid}",
                    "connection": "Email",
                    "enabled": 1,
                }
            ).insert(ignore_permissions=True)


class TestTheMailText(MailCase):
    def test_gmail_outlook_and_apple_replies_show_only_the_new_text(self):
        self.assertEqual(
            mail_channel.mail_text(GMAIL_REPLY), "Yes, Tuesday works for us."
        )
        self.assertEqual(
            mail_channel.mail_text(OUTLOOK_REPLY), "Please send the quote."
        )
        self.assertEqual(mail_channel.mail_text(APPLE_REPLY), "Thank you, received.")

    def test_plain_quotes_and_signatures_are_cut(self):
        self.assertEqual(
            mail_channel.mail_text(
                "<p>See you then.</p><p>-- <br>Asha Nair<br>Sales</p>"
            ).splitlines()[0],
            "See you then.",
        )
        self.assertEqual(
            mail_channel.cut_lines("Got it.\n\nSent from my iPhone"), "Got it."
        )
        self.assertEqual(
            mail_channel.cut_lines(
                "Fine.\nOn Mon, 7 Dec 2026 at 10:02, TBO <info@tbo.example>\nwrote:\n> Hi"
            ),
            "Fine.",
        )
        self.assertEqual(
            mail_channel.cut_lines(
                "Done.\n\nFrom: TBO <info@tbo.example>\nSent: Monday\nTo: Asha"
            ),
            "Done.",
        )

    def test_a_forward_with_nothing_on_top_shows_the_whole_mail(self):
        text = mail_channel.mail_text(
            "<p>---------- Forwarded message ---------</p><p>The order is late.</p>"
        )
        self.assertIn("The order is late.", text)


def hours_ago(hours: float) -> str:
    """A mail's Date header, `hours` before now."""
    return formatdate(time.time() - hours * 3600)


FETCH_TOKEN = "requests_oauthlib.OAuth2Session.fetch_token"
SIGNED_IN = "mail-admin@tbo.example"


def microsoft_token(**overrides) -> dict:
    """What Microsoft's token endpoint answers a sign-in with."""
    return {
        "token_type": "Bearer",
        "access_token": "access-1",
        "refresh_token": "refresh-1",
        "expires_in": 3600,
        "scope": " ".join(mail_signin.SCOPES[:2]),
        "id_token": jwt.encode(
            {"preferred_username": SIGNED_IN}, "not-checked", algorithm="HS256"
        ),
        **overrides,
    }


class SignInCase(MailCase):
    """Connect Mailbox: Microsoft's side is the authorize link we build and the token answer."""

    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.local.flags.pop, "commit", None)
        self.addCleanup(frappe.local.response.pop, "type", None)
        self.addCleanup(frappe.local.response.pop, "location", None)
        self.mailbox = f"sales-{self.cid}@tbo.example"
        self.microsoft_app()

    def microsoft_app(self, client_id="app-id", secret="app-secret", tenant=""):
        settings = frappe.get_single("HD Chatwoot Settings")
        settings.mail_client_id = client_id
        settings.mail_client_secret = secret
        settings.mail_tenant_id = tenant
        settings.save(ignore_permissions=True)

    def mailbox_account(self, address=None, **values):
        return frappe.get_doc(
            {
                "doctype": ACCOUNT,
                "account_name": f"Mailbox {address or self.mailbox}",
                "connection": "Email",
                "mailbox_address": address or self.mailbox,
                "enabled": 1,
                **values,
            }
        ).insert(ignore_permissions=True)

    def start(self, account):
        """Connect Mailbox pressed: the authorize link and its query."""
        url = mail_signin.connect(account.name)
        return url, {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}

    def come_back(self, state, token=None, **params):
        """Microsoft sends the person back with a code (or an error)."""
        params.setdefault("code", "code-1")
        with patch(FETCH_TOKEN, return_value=token or microsoft_token()) as fetch:
            mail_signin.callback(state=state, **params)
        return fetch

    def app_of(self, address=None):
        return frappe.get_doc(
            "Connected App",
            {"provider_name": mail_signin.app_name_for(address or self.mailbox)},
        )


class TestConnectMailbox(SignInCase):
    def test_connect_opens_microsofts_sign_in_for_the_mailbox(self):
        account = self.mailbox_account()
        url, query = self.start(account)
        self.assertTrue(
            url.startswith(
                "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize?"
            )
        )
        self.assertEqual(query["client_id"], "app-id")
        self.assertEqual(query["redirect_uri"], get_url(mail_signin.CALLBACK))
        self.assertEqual(query["login_hint"], self.mailbox)
        self.assertEqual(query["prompt"], "select_account")
        self.assertEqual(query["scope"].split(), list(mail_signin.SCOPES))
        app = self.app_of()
        self.assertEqual(app.redirect_uri, get_url(mail_signin.CALLBACK))
        self.assertEqual(app.get_password("client_secret"), "app-secret")
        cache = frappe.get_doc("Token Cache", f"{app.name}-Administrator")
        self.assertEqual(cache.state, query["state"])

    def test_the_tenant_and_a_second_press_use_the_same_app(self):
        account = self.mailbox_account()
        self.start(account)
        self.microsoft_app(tenant="tenant-1")
        url, _query = self.start(account)
        self.assertIn("/tenant-1/oauth2/v2.0/authorize?", url)
        self.assertEqual(
            frappe.db.count(
                "Connected App",
                {"provider_name": mail_signin.app_name_for(self.mailbox)},
            ),
            1,
        )
        self.assertIn("/tenant-1/", self.app_of().token_uri)

    def test_a_mailbox_app_keeps_our_return_address_other_apps_keep_frappes(self):
        self.start(self.mailbox_account())
        app = self.app_of()
        app.save(ignore_permissions=True)
        self.assertEqual(app.redirect_uri, get_url(mail_signin.CALLBACK))
        other = frappe.get_doc(
            {"doctype": "Connected App", "provider_name": f"Other {self.cid}"}
        ).insert(ignore_permissions=True)
        self.assertIn("connected_app.callback", other.redirect_uri)

    def test_connect_needs_the_microsoft_app_and_the_right_to_edit(self):
        account = self.mailbox_account()
        self.microsoft_app(client_id="", secret="")
        with self.assertRaises(frappe.ValidationError):
            mail_signin.connect(account.name)
        self.microsoft_app()
        agent = create_agent(f"agent-{self.cid}@tbo.example").name
        frappe.set_user(agent)
        with self.assertRaises(frappe.PermissionError):
            mail_signin.connect(account.name)

    def test_coming_back_makes_the_email_account_and_links_it(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        fetch = self.come_back(query["state"])

        self.assertEqual(fetch.call_args.kwargs["code"], "code-1")
        self.assertEqual(fetch.call_args.kwargs["client_secret"], "app-secret")
        self.assertEqual(frappe.local.response["type"], "redirect")
        self.assertEqual(
            frappe.local.response["location"],
            "/app/hd-messaging-account/" + quote(account.name),
        )
        self.assertTrue(frappe.local.flags.commit)
        account.reload()
        self.assertEqual(account.email_account, self.mailbox)
        self.assertEqual(account.channel_account, self.mailbox)
        self.assertIn("Connected", account.mailbox_status)
        self.assertIn(SIGNED_IN, account.mailbox_status)
        inbox = frappe.get_doc("Email Account", account.email_account)
        self.assertEqual(inbox.email_id, self.mailbox)
        self.assertEqual(inbox.auth_method, "OAuth")
        self.assertEqual(inbox.connected_app, self.app_of().name)
        self.assertEqual(inbox.connected_user, "Administrator")
        self.assertEqual(
            (inbox.email_server, inbox.smtp_server),
            ("outlook.office365.com", "smtp.office365.com"),
        )
        self.assertTrue(inbox.enable_incoming and inbox.enable_outgoing)
        self.assertEqual(
            [(f.folder_name, f.append_to) for f in inbox.imap_folder],
            [("INBOX", TICKET)],
        )
        # a new account: its old unread mail stays in the mailbox
        self.assertTrue(inbox.hd_connected_since)
        cache = frappe.get_doc("Token Cache", f"{inbox.connected_app}-Administrator")
        self.assertFalse(cache.state)
        self.assertEqual(cache.get_password("access_token"), "access-1")

    def test_an_email_account_already_there_is_switched_to_the_sign_in(self):
        make_email_account(
            self.mailbox,
            email_account_name=f"Sales {self.cid}",
            enable_incoming=1,
            append_to=TICKET,
        )
        account = self.mailbox_account()
        _url, query = self.start(account)
        self.come_back(query["state"])
        account.reload()
        self.assertEqual(account.email_account, f"Sales {self.cid}")
        self.assertEqual(
            frappe.db.get_value("Email Account", account.email_account, "auth_method"),
            "OAuth",
        )
        # it was reading mail already: no first sync to hold back
        self.assertFalse(
            frappe.db.get_value(
                "Email Account", account.email_account, "hd_connected_since"
            )
        )

    def test_a_cancelled_sign_in_is_said_on_the_account(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        fetch = self.come_back(
            query["state"],
            code=None,
            error="access_denied",
            error_description="The user cancelled the sign-in.",
        )
        fetch.assert_not_called()
        account.reload()
        self.assertFalse(account.email_account)
        self.assertIn("The user cancelled the sign-in.", account.mailbox_status)
        self.assertFalse(frappe.db.exists("Email Account", {"email_id": self.mailbox}))
        self.assertFalse(
            frappe.db.get_value(
                "Token Cache", {"connected_app": self.app_of().name}, "state"
            )
        )

    def test_microsofts_error_is_kept_as_plain_text(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        self.come_back(
            query["state"],
            code=None,
            error="access_denied",
            error_description="<img src=x onerror=alert(1)>Refused",
        )
        status = frappe.db.get_value(ACCOUNT, account.name, "mailbox_status")
        self.assertIn("Refused", status)
        self.assertNotIn("<", status)

    def test_a_failed_connection_is_said_and_leaves_nothing_half_made(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        refused = frappe.ValidationError("IMAP: authentication failed")
        with patch(
            "frappe.email.doctype.email_account.email_account.EmailAccount.validate",
            side_effect=refused,
        ):
            self.come_back(query["state"])
        account.reload()
        self.assertFalse(account.email_account)
        self.assertIn("IMAP: authentication failed", account.mailbox_status)
        self.assertFalse(frappe.db.exists("Email Account", {"email_id": self.mailbox}))
        self.assertEqual(frappe.local.response["type"], "redirect")

    def test_a_failure_after_the_email_account_was_made_takes_it_back(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        with patch(
            "helpdesk.helpdesk.doctype.hd_messaging_account.hd_messaging_account."
            "HDMessagingAccount.check_email",
            side_effect=frappe.ValidationError("Not this one"),
        ):
            self.come_back(query["state"])
        self.assertIn(
            "Not this one", frappe.db.get_value(ACCOUNT, account.name, "mailbox_status")
        )
        self.assertFalse(frappe.db.exists("Email Account", {"email_id": self.mailbox}))
        # the token was kept: pressing Connect Mailbox again starts afresh
        self.assertEqual(
            frappe.get_doc(
                "Token Cache", f"{self.app_of().name}-Administrator"
            ).get_password("access_token"),
            "access-1",
        )

    def test_a_wrong_or_used_state_and_another_persons_sign_in_are_refused(self):
        account = self.mailbox_account()
        _url, query = self.start(account)
        with self.assertRaises(frappe.PermissionError):
            self.come_back("not-the-state")
        frappe.set_user(create_agent(f"agent-{self.cid}@tbo.example").name)
        with self.assertRaises(frappe.PermissionError):
            self.come_back(query["state"])
        frappe.set_user("Administrator")
        self.come_back(query["state"])
        with self.assertRaises(frappe.PermissionError):
            self.come_back(query["state"])

    def test_a_guest_is_sent_to_log_in_first(self):
        frappe.set_user("Guest")
        path = "/api/method/helpdesk.channels.mail_signin.callback?code=c&state=s"
        with patch.object(
            frappe.local, "request", SimpleNamespace(full_path=path), create=True
        ):
            mail_signin.callback(code="c", state="s")
        self.assertEqual(frappe.local.response["type"], "redirect")
        self.assertTrue(frappe.local.response["location"].startswith("/login?"))
        self.assertIn("redirect-to=", frappe.local.response["location"])

    def test_the_settings_show_the_address_to_give_microsoft(self):
        settings = frappe.get_single("HD Chatwoot Settings")
        settings.save(ignore_permissions=True)
        self.assertEqual(settings.mail_redirect_uri, get_url(mail_signin.CALLBACK))


class TestSupportMailbox(SignInCase):
    """support@ is connected from its Email Account and stays in Tickets (decision 1)."""

    def setUp(self):
        super().setUp()
        self.support = f"support-{self.cid}@tbo.example"
        # the hub's support@ today: sending only, TBO Chat reads the mail
        self.support_inbox = make_email_account(self.support, append_to=TICKET)

    def test_support_signs_in_from_its_email_account_and_takes_over_reading(self):
        url = mail_signin.connect_email_account(self.support_inbox.name)
        query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.assertEqual(query["login_hint"], self.support)
        self.come_back(query["state"])

        self.assertEqual(
            frappe.local.response["location"],
            "/app/email-account/" + quote(self.support_inbox.name),
        )
        inbox = frappe.get_doc("Email Account", self.support_inbox.name)
        self.assertEqual(inbox.auth_method, "OAuth")
        self.assertEqual(inbox.email_server, "outlook.office365.com")
        self.assertTrue(inbox.enable_incoming and inbox.enable_outgoing)
        self.assertIn("Connected", inbox.hd_mailbox_status)
        self.assertIn(SIGNED_IN, inbox.hd_mailbox_status)
        # it wasn't reading mail: what TBO Chat already handled stays in the mailbox
        self.assertTrue(inbox.hd_connected_since)
        self.assertFalse(
            frappe.db.exists(ACCOUNT, {"mailbox_address": self.support}),
            "support@ got a Messages account",
        )

    def test_its_new_mail_opens_a_support_ticket_and_older_mail_stays_out(self):
        mail_signin.connect_email_account(self.support_inbox.name)
        state = frappe.db.get_value(
            "Token Cache", {"connected_app": self.app_of(self.support).name}, "state"
        )
        self.come_back(state)
        frappe.db.set_value(
            "Email Account",
            self.support_inbox.name,
            "hd_connected_since",
            add_to_date(now_datetime(), hours=-1),
        )
        inbox = frappe.get_doc("Email Account", self.support_inbox.name)

        def mail(subject, hours):
            return CustomInboundMail(
                raw_mail(
                    self.support,
                    subject,
                    "The invoice won't post.",
                    date=hours_ago(hours),
                ),
                inbox,
                1,
                None,
                TICKET,
            ).process()

        self.assertIsNone(mail("Handled in TBO Chat", 3))
        new = mail("ERP is down", 0.1)
        self.assertEqual(
            frappe.db.get_value(TICKET, new.reference_name, "custom_section"), "Support"
        )
        self.assertIsNone(self.thread(new))

    def test_a_failure_is_said_on_the_email_account(self):
        mail_signin.connect_email_account(self.support_inbox.name)
        state = frappe.db.get_value(
            "Token Cache", {"connected_app": self.app_of(self.support).name}, "state"
        )
        self.come_back(state, code=None, error="access_denied")
        inbox = frappe.get_doc("Email Account", self.support_inbox.name)
        self.assertIn("access_denied", inbox.hd_mailbox_status)
        self.assertEqual(inbox.auth_method or "Basic", "Basic")
        self.assertFalse(inbox.enable_incoming)

    def test_connecting_an_email_account_needs_the_right_to_edit_it(self):
        frappe.set_user(create_agent(f"agent-{self.cid}@tbo.example").name)
        with self.assertRaises(frappe.PermissionError):
            mail_signin.connect_email_account(self.support_inbox.name)


class TestTheMailboxAccount(SignInCase):
    def test_an_account_switched_on_waits_for_its_mailbox(self):
        account = self.mailbox_account(address=self.mailbox.upper())
        self.assertEqual(account.mailbox_address, self.mailbox)
        self.assertEqual(account.channel_account, self.mailbox)
        self.assertTrue(account.enabled)

    def test_one_account_per_mailbox(self):
        self.mailbox_account()
        with self.assertRaises(frappe.ValidationError):
            self.mailbox_account(account_name=f"Again {self.cid}")

    def test_the_email_account_must_be_the_mailboxs(self):
        account = self.mailbox_account()
        account.email_account = self.inbox.name
        with self.assertRaises(frappe.ValidationError):
            account.save(ignore_permissions=True)

    def test_a_hand_made_link_fills_the_mailbox_address(self):
        self.assertEqual(self.account.mailbox_address, self.address)


class TestMailBeforeTheConnection(MailCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_value(
            "Email Account",
            self.inbox.name,
            "hd_connected_since",
            add_to_date(now_datetime(), hours=-1),
        )

    def test_older_new_mail_stays_in_the_mailbox_newer_comes_in(self):
        old = CustomInboundMail(
            raw_mail(self.address, "An old question", "Hello?", date=hours_ago(3)),
            self.inbox,
            1,
        ).process()
        self.assertIsNone(old)
        self.assertFalse(frappe.db.exists(TICKET, {"subject": "An old question"}))
        new = self.receive(subject="A new question", date=hours_ago(0.1))
        self.assertTrue(self.thread(new))

    def test_a_reply_to_a_thread_always_comes_in(self):
        first = self.receive(subject="Training", date=hours_ago(0.1))
        reply_mail = self.receive(
            subject="Re: Training",
            body="Tuesday works.",
            in_reply_to=self.message_id(first),
            date=hours_ago(3),
        )
        self.assertEqual(reply_mail.reference_name, first.reference_name)

    def test_an_account_never_connected_by_sign_in_takes_all_its_mail(self):
        frappe.db.set_value(
            "Email Account", self.inbox.name, "hd_connected_since", None
        )
        self.assertTrue(
            self.receive(subject="An old question", date=hours_ago(3)).reference_name
        )
