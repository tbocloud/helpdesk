# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Phase 44: an email address's mail in Messages (docs/messages.md, "Phase 44").

Mail comes in as the mailbox hands it to Frappe (CustomInboundMail with a raw mail), so the ticket,
its Communication and the hooks run as they do on a site. Sending is caught at frappe.sendmail."""

from email.message import EmailMessage
from unittest.mock import patch

import frappe

from helpdesk import ai_receptionist, chat_messages
from helpdesk.api import messages as messages_api
from helpdesk.channels import email as mail_channel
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
) -> bytes:
    mail = EmailMessage()
    mail["From"] = f"Asha Nair <{sender}>"
    mail["To"] = to
    mail["Subject"] = subject
    mail["Message-ID"] = (
        message_id or f"<{frappe.generate_hash(length=12)}@mail.example>"
    )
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
