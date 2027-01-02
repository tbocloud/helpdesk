"""Phase 36.3: WhatsApp straight from Meta's Cloud API (docs/messages.md, "36.3").

Every delivery is shaped like Meta's documented examples, anonymised; Meta itself is never called:
a fake Graph API (`FakeWhatsAppGraph`) and a fake media download stand in for it."""

import os
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import frappe
import requests
from frappe.utils import add_days, now_datetime

from helpdesk import ai_receptionist, channels
from helpdesk import whatsapp_outreach as outreach
from helpdesk.api import messages as messages_api
from helpdesk.channels import direct, whatsapp
from helpdesk.channels.whatsapp import WhatsAppSender
from helpdesk.chatwoot_bridge import ChatConversation
from helpdesk.test_utils import (
    WA_DOWNLOAD,
    WA_GRAPH_REQUEST,
    WA_GRAPH_SLEEP,
    WA_MEDIA_URL,
    WA_TEST_TOKEN,
    WA_TEST_VERIFY,
    FakeMediaDownload,
    FakeWhatsAppGraph,
    ai_chat_answer,
    call_whatsapp_webhook,
    connect_whatsapp,
    enable_chatwoot_bridge,
    make_chat_conversation,
    make_image_bytes,
    meta_refusal,
    wa_delivery,
    wa_message,
    wa_status,
    whatsapp_template_row,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI
from helpdesk.tests.test_inbox_media import make_pdf
from helpdesk.tests.test_inbox_purposes import (
    SUMMARY_AI,
    FakeAI,
    PurposesCase,
    reading,
    reply,
)

ACCOUNT = "HD Messaging Account"
MESSAGE = "HD Chat Message"
CONVERSATION = "HD Chat Conversation"
EVENT = "HD Chatwoot Event"
FILES = [("receipt.png", b"\x89PNG fake", "image/png")]


class WhatsAppFakes:
    """Meta's Graph API, its media download and the waits between tries, faked; the account
    connected. Mixed into a FrappeTestCase whose setUp holds the commits."""

    def use_whatsapp(self, **account):
        # Error Log is a MyISAM table: a rollback never removes its rows
        self.addCleanup(
            frappe.db.delete, "Error Log", {"method": whatsapp.send_failed_title()}
        )
        self.account = connect_whatsapp(f"WA {self.cid}", **account)
        self.number_id = self.account.channel_account
        self.number = f"9198{self.cid}"
        self.graph = FakeWhatsAppGraph()
        # a real picture, of this test's own colour: Frappe checks a JPEG it keeps, and two
        # tests' copies never share a file
        self.download = FakeMediaDownload(
            data=make_image_bytes("JPEG", colour=f"#{self.cid % 0xFFFFFF:06x}")
        )
        self.sleep = MagicMock()
        for target, new in (
            (WA_GRAPH_REQUEST, self.graph),
            (WA_DOWNLOAD, self.download),
            (WA_GRAPH_SLEEP, self.sleep),
        ):
            patcher = patch(target, new)
            patcher.start()
            self.addCleanup(patcher.stop)
        # runs before the rollback: the copies on disk outlive it
        self.addCleanup(self.remove_copies)

    def remove_copies(self):
        conversations = frappe.get_all(
            CONVERSATION, filters={"messaging_account": self.account.name}, pluck="name"
        )
        messages = frappe.get_all(
            MESSAGE,
            filters={"conversation": ["in", conversations or ["-"]]},
            pluck="name",
        )
        for name in frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": MESSAGE,
                "attached_to_name": ["in", messages or ["-"]],
            },
            pluck="name",
        ):
            path = frappe.get_doc("File", name).get_full_path()
            if os.path.exists(path):
                os.remove(path)

    def deliver(self, messages=(), statuses=(), answer=None, **delivery):
        """One signed delivery from Meta; the AI answers `answer` (none: the AI is off)."""
        body = wa_delivery(self.number_id, messages, statuses, **delivery)
        with patch(AI_CONFIGURED, return_value=answer is not None), patch(
            CALL_AI, return_value=answer or ai_chat_answer("unused")
        ) as ai:
            self.last_ai = ai
            return call_whatsapp_webhook(body)

    def says(self, kind="text", answer=None, **fields) -> dict:
        """The customer sends one message of `kind`; returns it as Meta sent it."""
        if kind == "text" and "text" not in fields:
            fields["text"] = {"body": "Hi, I need help with my invoice"}
        message = wa_message(self.number, kind, **fields)
        self.deliver([message], answer=answer)
        return message

    def row(self):
        name = frappe.db.get_value(
            CONVERSATION, {"channel_key": f"WhatsApp:{self.number_id}:{self.number}"}
        )
        return frappe.get_doc(CONVERSATION, name) if name else None

    def kept(self, wamid: str | None = None, **filters):
        if wamid:
            filters["channel_message_id"] = wamid
        names = frappe.get_all(
            MESSAGE,
            filters={"conversation": self.row().name, **filters},
            pluck="name",
            order_by="creation asc",
        )
        return [frappe.get_doc(MESSAGE, name) for name in names]

    def chat(self):
        return ChatConversation(self.row(), frappe.get_single("HD Chatwoot Settings"))


class WhatsAppCase(WhatsAppFakes, TicketsCase):
    def setUp(self):
        super().setUp()
        # nothing read by the AI here: phase 35's and 34's switches off
        enable_chatwoot_bridge(
            voice_notes=0, pictures_and_files=0, shared_posts=0, purposes_on=0
        )
        self.use_whatsapp()


class TestMetasCheck(WhatsAppCase):
    GOOD = {
        "hub.mode": "subscribe",
        "hub.verify_token": WA_TEST_VERIFY,
        "hub.challenge": "1158201444",
    }

    def check(self, **args):
        return call_whatsapp_webhook(method="GET", args=args, signature=None)

    def test_the_challenge_is_answered_as_plain_text(self):
        answer = self.check(**self.GOOD)
        self.assertEqual(
            (answer.status_code, answer.get_data(as_text=True), answer.mimetype),
            (200, "1158201444", "text/plain"),
        )

    def test_anything_else_is_refused(self):
        for args in (
            {**self.GOOD, "hub.verify_token": "a guess"},
            {**self.GOOD, "hub.mode": "unsubscribe"},
            {k: v for k, v in self.GOOD.items() if k != "hub.verify_token"},
            {**self.GOOD, "hub.challenge": "<script>alert(1)</script>"},
        ):
            with self.subTest(args=args):
                self.assertEqual(self.check(**args).status_code, 403)

    def test_a_switched_off_accounts_token_is_refused(self):
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        self.assertEqual(self.check(**self.GOOD).status_code, 403)


class TestTheSignature(WhatsAppCase):
    def test_a_signed_delivery_is_logged_and_worked(self):
        message = wa_message(self.number, text={"body": "Hi"})
        answer = self.deliver([message])
        self.assertEqual(answer["queued"], f"wa:{message['id']}")
        self.assertEqual(
            frappe.db.get_value(EVENT, answer["queued"], ["source", "status"]),
            ("whatsapp", "Processed"),
        )

    def test_a_wrong_or_missing_signature_is_refused(self):
        message = wa_message(self.number, text={"body": "Hi"})
        body = wa_delivery(self.number_id, [message])
        for signature, secret in (
            ("sign", "another app's secret"),
            (None, None),
            ("sha256=" + "0" * 64, None),
            ("sha256=é", None),
        ):
            with self.subTest(signature=signature, secret=secret):
                with self.assertRaises(frappe.AuthenticationError):
                    call_whatsapp_webhook(
                        body, signature=signature, secret=secret or "unused"
                    )
        self.assertFalse(frappe.db.exists(EVENT, f"wa:{message['id']}"))

    def test_another_apps_number_is_not_read(self):
        # a second number, of an app with its own secret: a delivery naming it but signed with
        # the first app's secret is not read
        other = connect_whatsapp(f"WA2 {self.cid}", app_secret="the other app's secret")
        body = wa_delivery(
            other.channel_account, [wa_message(self.number, text={"body": "Hi"})]
        )
        answer = call_whatsapp_webhook(body)
        self.assertIn("isn't an enabled account", answer["ignored"])

    def test_nothing_is_accepted_while_every_account_is_off(self):
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        with self.assertRaises(frappe.AuthenticationError):
            self.says()

    def test_a_body_over_the_limit_is_refused(self):
        with patch.object(whatsapp, "MAX_BODY_BYTES", 10):
            answer = call_whatsapp_webhook(wa_delivery(self.number_id))
        self.assertEqual(answer.status_code, 413)

    def test_other_fields_and_notices_need_no_work(self):
        answer = call_whatsapp_webhook(
            wa_delivery(self.number_id, field="account_update")
        )
        self.assertIn("ignored", answer)
        notice = wa_message(
            self.number,
            "system",
            system={"body": "User changed number", "type": "customer_changed_number"},
        )
        self.assertIn("ignored", self.deliver([notice]))


class TestWhatComesIn(WhatsAppCase):
    def test_a_text_message_with_the_customers_name_opens_a_messages_ticket(self):
        stamp = int(time.time()) - 60
        message = self.says(timestamp=stamp)
        row = self.row()
        self.assertEqual(
            (row.connection, row.channel, row.contact_name, row.contact_phone),
            ("WhatsApp", "Channel::Whatsapp", "Anita Rao", f"+{self.number}"),
        )
        self.assertGreaterEqual(row.conversation_id, channels.FIRST_NUMBER)
        kept = self.kept(message["id"])[0]
        self.assertEqual(
            (kept.direction, kept.sender_type, kept.content),
            ("In", "Customer", "Hi, I need help with my invoice"),
        )
        # Meta's time, not the time it reached us
        from frappe.utils import get_datetime

        from helpdesk import chat_messages

        self.assertEqual(
            get_datetime(kept.sent_at), chat_messages.sent_at({"created_at": stamp})
        )
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        self.assertEqual(
            (ticket.custom_section, ticket.custom_came_in_by),
            ("Messages", "WhatsApp"),
        )
        # nothing went to Chatwoot
        self.assertEqual(self.api.calls, [])

    def test_files_are_kept_by_their_media_id(self):
        pdf = f"{WA_MEDIA_URL}&pdf"
        self.graph.routes["GET MEDIA-DOC"] = {
            "url": pdf,
            "mime_type": "application/pdf",
            "file_size": "300",
        }
        self.download.by_url[pdf] = make_pdf([f"Invoice 42 for {self.cid}"])
        cases = {
            "image": (
                {"id": "MEDIA-IMG", "mime_type": "image/jpeg", "caption": "My invoice"},
                "Image",
            ),
            "audio": (
                {
                    "id": "MEDIA-VOICE",
                    "mime_type": "audio/ogg; codecs=opus",
                    "voice": True,
                },
                "Audio",
            ),
            "video": ({"id": "MEDIA-VID", "mime_type": "video/mp4"}, "Video"),
            "document": (
                {
                    "id": "MEDIA-DOC",
                    "mime_type": "application/pdf",
                    "filename": "Invoice 42.pdf",
                },
                "File",
            ),
            "sticker": (
                {"id": "MEDIA-STK", "mime_type": "image/webp", "animated": False},
                "Image",
            ),
        }
        for kind, (body, file_type) in cases.items():
            with self.subTest(kind=kind):
                message = self.says(kind, **{kind: body})
                kept = self.kept(message["id"])[0]
                self.assertEqual(
                    [(f.file_type, f.source_url) for f in kept.files],
                    [(file_type, f"whatsapp-media:{body['id']}")],
                )
                self.assertEqual(kept.content or "", body.get("caption", ""))
        named = [
            f.file_name
            for m in self.kept()
            for f in m.files
            if f.source_url == "whatsapp-media:MEDIA-DOC"
        ]
        self.assertEqual(named, ["Invoice 42.pdf"])

    def test_a_location_and_a_contact_card(self):
        place = self.says(
            "location",
            location={
                "latitude": 25.2048,
                "longitude": 55.2708,
                "name": "Our office",
                "address": "Sheikh Zayed Road, Dubai",
            },
        )
        kept = self.kept(place["id"])[0]
        self.assertEqual(kept.content, "Our office, Sheikh Zayed Road, Dubai")
        self.assertEqual(kept.files[0].file_type, "Location")
        self.assertEqual(kept.files[0].note, "Location: 25.2048, 55.2708")
        card = self.says(
            "contacts",
            contacts=[
                {
                    "name": {"formatted_name": "Ravi Kumar", "first_name": "Ravi"},
                    "phones": [{"phone": "+91 98470 00000", "type": "CELL"}],
                    "emails": [{"email": "ravi@example.com", "type": "WORK"}],
                }
            ],
        )
        kept = self.kept(card["id"])[0]
        self.assertEqual(
            (kept.files[0].file_type, kept.files[0].note),
            ("Contact", "Ravi Kumar, +91 98470 00000, ravi@example.com"),
        )

    def test_a_reply_a_reaction_and_button_taps(self):
        first = self.says(text={"body": "Do you do VAT returns?"})
        number = self.kept(first["id"])[0].chatwoot_message_id
        answer = self.says(
            text={"body": "I mean for Dubai"},
            context={"from": self.number, "id": first["id"]},
        )
        self.assertEqual(self.kept(answer["id"])[0].reply_to, number)
        liked = self.says(
            "reaction", reaction={"message_id": first["id"], "emoji": "\U0001F44D"}
        )
        kept = self.kept(liked["id"])[0]
        self.assertEqual((kept.content, kept.reply_to), ("\U0001F44D", number))
        tapped = self.says("button", button={"payload": "YES_CALL", "text": "Call me"})
        self.assertEqual(self.kept(tapped["id"])[0].content, "Call me")
        chosen = self.says(
            "interactive",
            interactive={
                "type": "list_reply",
                "list_reply": {
                    "id": "plan-2",
                    "title": "Growth plan",
                    "description": "20 users",
                },
            },
        )
        self.assertEqual(self.kept(chosen["id"])[0].content, "Growth plan")
        # a reaction taken back needs no work
        taken_back = wa_message(
            self.number, "reaction", reaction={"message_id": first["id"], "emoji": ""}
        )
        self.assertIn("ignored", self.deliver([taken_back]))

    def test_a_kind_whatsapp_doesnt_pass_on_is_kept_in_words(self):
        message = self.says(
            "unsupported",
            errors=[{"code": 131051, "title": "Message type unknown"}],
        )
        self.assertIn("doesn't pass on", self.kept(message["id"])[0].content)

    def test_an_ads_details_go_on_the_ticket_and_to_the_ai(self):
        from helpdesk import inbox_media

        message = self.says(
            text={"body": "Hi, is this offer still on?"},
            referral={
                "source_url": "https://fb.me/2Zh3iKG",
                "source_id": "120200000000000",
                "source_type": "ad",
                "headline": "ERPNext for traders",
                "body": "Starter plan, first month free",
                "media_type": "image",
                "image_url": "https://scontent.example/ad.jpg",
                "ctwa_clid": "ARAkLkA8rmlFeiCktEJQ",
            },
        )
        kept = self.kept(message["id"])[0]
        line = (
            "From our ad: ERPNext for traders — Starter plan, first month free "
            "(https://fb.me/2Zh3iKG, id 120200000000000)"
        )
        self.assertEqual(kept.from_ad, line)
        notes = frappe.get_all(
            "HD Ticket Comment",
            filters={"reference_ticket": self.row().hd_ticket},
            pluck="content",
        )
        self.assertIn(f"<p>{line}</p>", notes)
        # the purpose reader and the replies read every message through text_for_ai
        self.assertIn(f"[{line}]", inbox_media.text_for_ai(kept))


class TestDeliveryTicks(WhatsAppCase):
    def setUp(self):
        super().setUp()
        self.says()
        # our message: a person's reply (purposes off, no AI answers a Messages chat)
        messages_api.send_message(
            self.row().name, "We can help. What is the invoice number?"
        )
        self.ours = self.graph.sent()[0]
        self.wamid = "wamid.OUT1"

    def status_of(self):
        return frappe.db.get_value(
            MESSAGE, {"channel_message_id": self.wamid}, ["status", "error"]
        )

    def test_ticks_move_our_message_forward_only(self):
        self.deliver(statuses=[wa_status(self.wamid, "delivered", self.number)])
        self.assertEqual(self.status_of()[0], "Delivered")
        self.deliver(
            statuses=[
                wa_status(self.wamid, "read", self.number),
                wa_status(self.wamid, "sent", self.number),
            ]
        )
        self.assertEqual(self.status_of()[0], "Read")

    def test_a_failure_says_metas_reason_in_words(self):
        self.deliver(
            statuses=[
                wa_status(
                    self.wamid,
                    "failed",
                    self.number,
                    errors=[
                        {
                            "code": 131047,
                            "title": "Re-engagement message",
                            "message": "Re-engagement message",
                            "error_data": {
                                "details": "Message failed to send because more than 24 hours have passed"
                            },
                        }
                    ],
                )
            ]
        )
        status, error = self.status_of()
        self.assertEqual(status, "Failed")
        self.assertIn("24 hours have passed", error)
        self.assertIn("approved template", error)

    def test_the_same_tick_twice_is_logged_once(self):
        tick = wa_status(self.wamid, "delivered", self.number)
        self.assertTrue(self.deliver(statuses=[tick]).get("queued"))
        self.assertTrue(self.deliver(statuses=[tick]).get("duplicate"))

    def test_a_tick_for_a_message_we_dont_know_is_ignored(self):
        answer = self.deliver(
            statuses=[wa_status("wamid.UNKNOWN", "read", self.number)]
        )
        self.assertEqual(
            frappe.db.get_value(EVENT, answer["queued"], "status"), "Ignored"
        )


class TestDuplicatesAndBatches(WhatsAppCase):
    def test_metas_retry_of_a_message_is_a_duplicate(self):
        message = wa_message(self.number, text={"body": "Hi"})
        self.assertTrue(self.deliver([message]).get("queued"))
        self.assertTrue(self.deliver([message]).get("duplicate"))
        self.assertEqual(len(self.kept(message["id"])), 1)

    def test_a_batch_logs_each_message_and_tick(self):
        first = wa_message(self.number, text={"body": "One"})
        second = wa_message(self.number, text={"body": "Two"})
        answer = self.deliver(
            [first, second], statuses=[wa_status("wamid.ELSEWHERE", "read")]
        )
        self.assertEqual(
            [d.get("queued") for d in answer["deliveries"]],
            [
                f"wa:{first['id']}",
                f"wa:{second['id']}",
                "wa-status:wamid.ELSEWHERE:read",
            ],
        )
        self.assertEqual(len(self.kept(direction="In")), 2)


class TestTheCustomersChat(WhatsAppCase):
    def test_their_old_chatwoot_chat_is_taken_over_by_their_number(self):
        old = make_chat_conversation(
            self.cid,
            # a chat Chatwoot carried
            connection="",
            channel="Channel::Whatsapp",
            channel_customer_id=self.number,
            inbox_id=6,
        )
        self.says()
        row = frappe.get_doc(CONVERSATION, old.name)
        self.assertEqual(
            (row.connection, row.messaging_account, row.inbox_id, row.conversation_id),
            ("WhatsApp", self.account.name, self.account.inbox_id, self.cid),
        )

    def test_else_by_the_phone_chatwoot_stored(self):
        old = make_chat_conversation(
            self.cid,
            # a chat Chatwoot carried
            connection="",
            channel="Channel::Whatsapp",
            contact_phone=f"+{self.number[:2]} {self.number[2:7]} {self.number[7:]}",
        )
        self.says()
        self.assertEqual(self.row().name, old.name)

    def test_a_resolved_chat_reopens_for_a_person(self):
        self.says()
        frappe.db.set_value(CONVERSATION, self.row().name, "status", "Resolved")
        self.says(text={"body": "One more thing"}, answer=ai_chat_answer("Sure."))
        # purposes off: never the ERP support chat (the owner, 17 Dec 2026)
        self.assertEqual(self.row().status, "Open")
        self.assertEqual(self.graph.sent(), [])


class TestACustomerWhoHidesTheirNumber(WhatsAppCase):
    """A customer with a WhatsApp username: Meta sends its own id for them and no number."""

    def setUp(self):
        super().setUp()
        self.user_id = f"IN.1349{self.cid}"

    def writes(self, body="Hello", hidden=True):
        message = wa_message(self.number, "text", text={"body": body})
        message["from_user_id"] = self.user_id
        contact = {"profile": {"name": "Anita"}, "user_id": self.user_id}
        if hidden:
            del message["from"]
        else:
            contact["wa_id"] = self.number
        self.deliver([message], contacts=[contact])
        return message

    def chats(self):
        return frappe.get_all(
            CONVERSATION,
            filters={"messaging_account": self.account.name},
            fields=[
                "name",
                "channel_customer_id",
                "whatsapp_user_id",
                "contact_name",
                "contact_phone",
            ],
        )

    def test_a_first_message_opens_a_chat_under_metas_id(self):
        self.writes("First")
        self.writes("Second")
        [chat] = self.chats()
        self.assertEqual(
            (chat.channel_customer_id, chat.whatsapp_user_id, chat.contact_name),
            (self.user_id, self.user_id, "Anita"),
        )
        self.assertFalse(chat.contact_phone)
        self.assertEqual(frappe.db.count(MESSAGE, {"conversation": chat.name}), 2)

    def test_the_chat_goes_on_when_the_number_stops_coming(self):
        self.writes("With my number", hidden=False)
        self.writes("Without it")
        [chat] = self.chats()
        self.assertEqual(chat.channel_customer_id, self.number)
        self.assertEqual(frappe.db.count(MESSAGE, {"conversation": chat.name}), 2)

    def test_the_chat_takes_the_number_when_it_shows(self):
        self.writes("Without it")
        self.writes("With my number", hidden=False)
        [chat] = self.chats()
        self.assertEqual(
            (chat.channel_customer_id, chat.contact_phone),
            (self.number, f"+{self.number}"),
        )
        self.assertEqual(self.row().name, chat.name)

    def test_an_older_chat_learns_the_id_from_the_next_message(self):
        self.says()
        self.assertFalse(self.row().whatsapp_user_id)
        self.writes(hidden=False)
        self.assertEqual(self.row().whatsapp_user_id, self.user_id)

    def test_two_hidden_customers_have_two_chats(self):
        self.writes()
        self.user_id += "9"
        self.writes()
        self.assertEqual(len(self.chats()), 2)

    def test_a_reply_goes_to_metas_id(self):
        chat = SimpleNamespace(
            row=frappe._dict(name="test-chat", channel_customer_id=self.user_id)
        )
        WhatsAppSender(self.account.name).send_text(chat, "Hello Anita")
        [sent] = self.graph.sent()
        self.assertEqual(sent["recipient"], self.user_id)
        self.assertNotIn("to", sent)


class TestTheTimeMetaGivesDecides(WhatsAppCase):
    """Decision 2: a retried older message arrives after a newer one and gets the higher number;
    the time Meta gives decides which is newer."""

    def test_the_receptionists_check_reads_the_time_too(self):
        now = int(time.time())
        newer = wa_message(self.number, text={"body": "Second"}, timestamp=now)
        older = wa_message(self.number, text={"body": "First"}, timestamp=now - 30)
        self.deliver([newer])
        self.deliver([older])
        chat = self.chat()
        late = self.kept(older["id"])[0].chatwoot_message_id
        self.assertTrue(ai_receptionist.newer_message(chat, {"id": late}))


class TestTheReceptionistAnswersOnce(WhatsAppFakes, PurposesCase):
    """Decision 2 with the AI receptionist, a Messages chat's only AI: a late older message is
    not answered again."""

    def setUp(self):
        super().setUp()
        self.use_whatsapp()

    def deliver_read(self, messages, answer) -> FakeAI:
        ai = FakeAI(read=reading(self.sales, 92), answer=answer)
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            call_whatsapp_webhook(wa_delivery(self.number_id, messages))
        return ai

    def test_a_late_older_message_is_not_answered_again(self):
        now = int(time.time())
        newer = wa_message(self.number, text={"body": "Second"}, timestamp=now)
        older = wa_message(self.number, text={"body": "First"}, timestamp=now - 30)
        first_ai = self.deliver_read([newer], reply("Got it."))
        self.assertIn("inbox_reply", first_ai.jobs())
        late_ai = self.deliver_read([older], reply("never"))
        self.assertNotIn("inbox_reply", late_ai.jobs())
        late, first = self.kept(older["id"])[0], self.kept(newer["id"])[0]
        self.assertGreater(late.chatwoot_message_id, first.chatwoot_message_id)
        row = self.row().name
        self.assertTrue(direct.newer_message(row, {"id": late.chatwoot_message_id}))
        self.assertFalse(direct.newer_message(row, {"id": first.chatwoot_message_id}))
        self.assertEqual(
            [m["text"]["body"] for m in self.graph.sent()],
            [ai_receptionist.DISCLOSURE + "\n\nGot it."],
        )


class TestACustomerWhoComesBack(WhatsAppFakes, PurposesCase):
    """An open chat nobody works on starts with the AI again; one a person has stays theirs."""

    def setUp(self):
        super().setUp()
        self.use_whatsapp()

    def open_chat(self, **values):
        return make_chat_conversation(
            self.cid,
            channel="Channel::Whatsapp",
            connection="",
            channel_customer_id=self.number,
            **values,
        )

    def write(self, *texts) -> FakeAI:
        ai = FakeAI(read=reading(self.sales, 92), answer=reply("A demo is free."))
        messages = [wa_message(self.number, text={"body": t}) for t in texts]
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            call_whatsapp_webhook(wa_delivery(self.number_id, messages))
        return ai

    def staff_wrote(self, chat: str, days_ago: int):
        self.keep_message(chat, "Staff", days_ago)

    def keep_message(self, chat: str, sender_type: str, days_ago: int):
        frappe.get_doc(
            {
                "doctype": MESSAGE,
                "conversation": chat,
                "chatwoot_message_id": self.mid + 500,
                "direction": "Out",
                "sender_type": sender_type,
                "kind": "Text",
                "content": "Happy to help.",
                "sent_at": add_days(now_datetime(), -days_ago),
            }
        ).insert(ignore_permissions=True)

    def assert_the_ai_answered(self, ai):
        self.assertIn("inbox_reply", ai.jobs())
        self.assertEqual(len(self.graph.sent()), 1)
        self.assertEqual((self.row().status, self.row().ai_reply_count), ("Pending", 1))

    def assert_a_person_keeps_it(self, ai):
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.graph.sent(), [])
        self.assertEqual(self.row().status, "Open")

    def test_an_old_chat_without_a_ticket_is_answered(self):
        # 26 Dec 2026: "Hi" ten days after the chat went to a person got no answer; the replies
        # of the earlier talk don't count
        old = self.open_chat(ai_reply_count=6)
        self.keep_message(old.name, "AI", 10)
        self.assert_the_ai_answered(self.write("Hi, we need ERPNext"))
        self.assertTrue(self.row().hd_ticket)

    def test_two_messages_received_together_both_start_with_the_ai(self):
        # both are read before either is worked: the second must not hand the chat to a person
        self.open_chat()
        for number in ("one", "two"):
            events = direct.customer_message(
                self.account,
                {"id": self.number, "name": "Anita Rao"},
                {"content": "Hi", "channel_message_id": f"wamid.{self.cid}.{number}"},
            )
            self.assertEqual(
                [(name, (p.get("conversation") or p)["status"]) for name, p in events],
                [
                    ("conversation_status_changed", "pending"),
                    ("message_created", "pending"),
                ],
            )

    def test_a_person_who_wrote_lately_keeps_it(self):
        chat = self.open_chat()
        self.staff_wrote(chat.name, days_ago=2)
        self.assert_a_person_keeps_it(self.write("Thanks"))

    def test_not_a_person_who_wrote_long_ago(self):
        chat = self.open_chat()
        self.staff_wrote(chat.name, days_ago=20)
        self.assert_the_ai_answered(self.write("Hi, we need ERPNext"))

    def test_a_ticket_that_isnt_finished_stays_with_its_people(self):
        self.write("Hi, we need ERPNext")
        sent = len(self.graph.sent())
        frappe.db.set_value(CONVERSATION, self.row().name, "status", "Open")
        ai = self.write("Any news?")
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(len(self.graph.sent()), sent)
        self.assertEqual(self.row().status, "Open")

    def test_a_finished_ticket_with_the_chat_left_open_is_answered(self):
        self.write("Hi, we need ERPNext")
        first = self.row().hd_ticket
        frappe.db.set_value(
            "HD Ticket", first, {"status": "Closed", "status_category": "Resolved"}
        )
        frappe.db.set_value(
            CONVERSATION, self.row().name, {"status": "Open", "ai_reply_count": 6}
        )
        ai = self.write("Another question")
        self.assertIn("inbox_reply", ai.jobs())
        self.assertNotEqual(self.row().hd_ticket, first)
        self.assertEqual((self.row().status, self.row().ai_reply_count), ("Pending", 1))

    def test_a_purpose_with_its_ai_off_still_goes_to_a_person(self):
        self.open_chat()
        frappe.db.set_value("HD Inbox Purpose", self.sales, "ai_mode", "Off")
        self.assert_a_person_keeps_it(self.write("Hi, we need ERPNext"))

    def test_with_purposes_off_nothing_changes(self):
        self.open_chat()
        self.settings(purposes_on=0)
        self.assert_a_person_keeps_it(self.write("Hi"))

    def test_spam_and_a_chat_moved_to_support_are_left_alone(self):
        chat = self.open_chat()
        for field in ("spam", "ai_stopped"):
            with self.subTest(field):
                frappe.db.set_value(CONVERSATION, chat.name, field, 1)
                row = direct.conversation_row(chat.name)
                self.assertFalse(direct.starts_again_with_ai(row))
                frappe.db.set_value(CONVERSATION, chat.name, field, 0)


class TestFilesFromMeta(WhatsAppCase):
    def picture(self, media_id="MEDIA-1", **body):
        return self.says(
            "image", image={"id": media_id, "mime_type": "image/jpeg", **body}
        )

    def file_row(self, message):
        return self.kept(message["id"])[0].files[0]

    def test_a_picture_is_fetched_from_meta_with_the_token(self):
        message = self.picture(caption="My invoice")
        asked = [c for c in self.graph.calls if c["path"] == "MEDIA-1"]
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0]["params"], {"phone_number_id": self.number_id})
        self.assertTrue(asked[0]["bearer"])
        self.assertEqual(
            self.download.calls,
            [
                {
                    "url": WA_MEDIA_URL,
                    "headers": {"Authorization": f"Bearer {WA_TEST_TOKEN}"},
                }
            ],
        )
        kept = self.kept(message["id"])[0]
        row = kept.files[0]
        self.assertEqual(
            (row.note or "", row.file_name),
            ("", f"image-{kept.chatwoot_message_id}.jpg"),
        )
        saved = frappe.get_doc("File", {"file_url": row.file})
        self.assertEqual(
            (saved.is_private, saved.attached_to_doctype, saved.attached_to_name),
            (1, MESSAGE, kept.name),
        )

    def test_the_token_goes_only_to_metas_media_servers(self):
        for url in (
            "https://files.example.com/x.jpg",
            "http://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1",
            "https://lookaside.fbsbx.com.example.com/x",
        ):
            with self.subTest(url=url):
                media = f"MEDIA-{len(self.download.calls)}-{abs(hash(url))}"
                self.graph.routes[f"GET {media}"] = {
                    "url": url,
                    "mime_type": "image/jpeg",
                    "file_size": "11",
                }
                row = self.file_row(self.picture(media))
                self.assertFalse(row.file)
                self.assertEqual(row.note, "Not copied yet: its address isn't Meta's")
        self.assertEqual(self.download.calls, [])

    def test_a_redirect_away_from_meta_is_not_read(self):
        self.download.final_url = "https://files.example.com/elsewhere.jpg"
        row = self.file_row(self.picture())
        self.assertFalse(row.file)
        self.assertIn("isn't Meta's", row.note)
        # the token never went to the other address
        self.assertEqual([c["url"] for c in self.download.calls], [WA_MEDIA_URL])

    def test_the_size_limit_holds(self):
        # the settings' largest file is 1 MB here: Meta's own size says so before any download
        self.graph.routes["GET MEDIA-BIG"] = {
            "url": WA_MEDIA_URL,
            "mime_type": "image/jpeg",
            "file_size": str(2 * 1024 * 1024),
        }
        row = self.file_row(self.picture("MEDIA-BIG"))
        self.assertEqual((row.file, row.note), (None, "Not copied: bigger than 1 MB."))
        self.assertEqual(self.download.calls, [])
        # and while downloading, when Meta gives no size
        self.graph.routes["GET MEDIA-BIG2"] = {
            "url": WA_MEDIA_URL,
            "mime_type": "image/jpeg",
        }
        self.download.data = b"x" * (2 * 1024 * 1024)
        row = self.file_row(self.picture("MEDIA-BIG2"))
        self.assertEqual((row.file, row.note), (None, "Not copied: bigger than 1 MB."))

    def test_metas_refusal_is_kept_in_words(self):
        self.graph.routes["GET MEDIA-GONE"] = meta_refusal(
            100, "Unsupported get request. Object with ID 'MEDIA-GONE' does not exist"
        )
        row = self.file_row(self.picture("MEDIA-GONE"))
        self.assertFalse(row.file)
        self.assertTrue(row.note.startswith("Not copied yet: Meta said:"))

    def test_a_voice_note_gets_its_kind_from_meta(self):
        self.graph.routes["GET MEDIA-VOICE"] = {
            "url": WA_MEDIA_URL,
            "mime_type": "audio/ogg; codecs=opus",
            "file_size": "11",
        }
        message = self.says(
            "audio",
            audio={
                "id": "MEDIA-VOICE",
                "mime_type": "audio/ogg; codecs=opus",
                "voice": True,
            },
        )
        row = self.file_row(message)
        self.assertTrue(row.file_name.endswith(".ogg"))


class TestTheSender(WhatsAppCase):
    def setUp(self):
        super().setUp()
        self.sender = WhatsAppSender(self.account.name)
        self.chat = SimpleNamespace(
            row=frappe._dict(name="test-chat", channel_customer_id=self.number)
        )

    def test_text_goes_to_the_customers_number_with_the_token_in_the_header(self):
        posted = self.sender.send_text(self.chat, "Hello Anita")
        self.assertEqual(self.graph.calls[0]["path"], f"{self.number_id}/messages")
        self.assertTrue(self.graph.calls[0]["bearer"])
        self.assertNotIn(WA_TEST_TOKEN, str(self.graph.calls[0]["params"]))
        self.assertEqual(
            self.graph.sent(),
            [
                {
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    "to": self.number,
                    "type": "text",
                    "text": {"body": "Hello Anita", "preview_url": False},
                }
            ],
        )
        self.assertEqual(
            (posted["channel_message_id"], posted["status"], posted["content"]),
            ("wamid.OUT1", "sent", "Hello Anita"),
        )
        self.assertGreaterEqual(posted["id"], channels.FIRST_NUMBER)

    def test_a_long_text_goes_in_parts(self):
        text = ("A line of the answer.\n" * 300).strip()
        posted = self.sender.send_text(self.chat, text)
        bodies = [m["text"]["body"] for m in self.graph.sent()]
        self.assertGreater(len(bodies), 1)
        self.assertTrue(all(len(b) <= 4096 for b in bodies))
        self.assertEqual(posted["channel_message_id"], "wamid.OUT1")

    def test_a_template_with_its_blanks_in_order(self):
        self.sender.send_template(
            self.chat,
            "Hi Anita, it works again.",
            {
                "name": "ticket_update",
                "category": "UTILITY",
                "language": "en_US",
                "processed_params": {"2": "It works again.", "1": "Anita"},
            },
        )
        self.assertEqual(
            self.graph.sent()[0]["template"],
            {
                "name": "ticket_update",
                "language": {"code": "en_US"},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": "Anita"},
                            {"type": "text", "text": "It works again."},
                        ],
                    }
                ],
            },
        )
        self.sender.send_template(
            self.chat,
            "Hi",
            {
                "name": "order_ready",
                "language": "en",
                "processed_params": {"first_name": "Anita"},
            },
        )
        self.assertEqual(
            self.graph.sent()[1]["template"]["components"][0]["parameters"],
            [{"type": "text", "text": "Anita", "parameter_name": "first_name"}],
        )

    def test_files_are_uploaded_then_sent_by_their_media_id(self):
        posted = self.sender.send_files(
            self.chat,
            "Your invoice and receipt",
            [
                ("invoice.pdf", b"%PDF-1.4 fake", "application/pdf"),
                ("receipt.png", b"\x89PNG fake", "image/png"),
                ("note.ogg", b"OggS fake", "audio/ogg"),
            ],
        )
        uploads = [c for c in self.graph.calls if c["path"].endswith("/media")]
        self.assertEqual(
            [(c["data"], c["files"]) for c in uploads],
            [
                (
                    {"messaging_product": "whatsapp", "type": "application/pdf"},
                    {"file": "invoice.pdf"},
                ),
                (
                    {"messaging_product": "whatsapp", "type": "image/png"},
                    {"file": "receipt.png"},
                ),
                (
                    {"messaging_product": "whatsapp", "type": "audio/ogg"},
                    {"file": "note.ogg"},
                ),
            ],
        )
        sent = self.graph.sent()
        self.assertEqual([m["type"] for m in sent], ["document", "image", "audio"])
        self.assertEqual(
            sent[0]["document"],
            {
                "id": "media-1",
                "filename": "invoice.pdf",
                "caption": "Your invoice and receipt",
            },
        )
        self.assertNotIn("caption", sent[1]["image"])
        self.assertEqual(sent[2]["audio"], {"id": "media-5"})
        self.assertEqual(posted["channel_message_id"], "wamid.OUT2")

    def test_a_voice_note_alone_takes_no_caption_so_the_text_goes_first(self):
        self.sender.send_files(
            self.chat, "Listen", [("note.ogg", b"OggS", "audio/ogg")]
        )
        self.assertEqual([m["type"] for m in self.graph.sent()], ["text", "audio"])

    def test_a_file_too_big_for_whatsapp_sends_nothing(self):
        posted = self.sender.send_files(
            self.chat,
            "Photo",
            [
                ("ok.pdf", b"%PDF", "application/pdf"),
                ("big.jpg", b"x" * (5 * 1024 * 1024 + 1), "image/jpeg"),
            ],
        )
        self.assertIsNone(posted)
        self.assertEqual(self.graph.calls, [])
        self.assertEqual(
            self.sender.last_error,
            "big.jpg is bigger than WhatsApp takes for this kind of file (5 MB).",
        )

    def test_metas_refusals_in_words(self):
        for code, words in (
            (131047, "24 hours have passed"),
            (131026, "can't receive WhatsApp messages"),
            (131030, "test number may only write"),
            (190, "add a new permanent token"),
            (132001, "doesn't exist in that language"),
        ):
            with self.subTest(code=code):
                self.graph.routes["POST /messages"] = meta_refusal(code)
                self.assertIsNone(self.sender.send_text(self.chat, "Hello"))
                self.assertIn(words, self.sender.last_error)
        self.graph.routes["POST /messages"] = meta_refusal(999999, "Something new")
        self.sender.send_text(self.chat, "Hello")
        self.assertEqual(self.sender.last_error, "Meta said: Something new")

    def test_too_many_messages_is_tried_again_after_a_wait(self):
        self.graph.routes["POST /messages"] = [
            meta_refusal(130429, "Rate limit hit"),
            meta_refusal(131056, "Pair rate limit hit"),
            {"messages": [{"id": "wamid.AT-LAST"}]},
        ]
        posted = self.sender.send_text(self.chat, "Hello")
        self.assertEqual(posted["channel_message_id"], "wamid.AT-LAST")
        self.assertEqual(self.sleep.call_args_list, [call(2), call(5)])

    def test_still_too_many_after_the_tries_says_so(self):
        self.graph.routes["POST /messages"] = meta_refusal(130429, "Rate limit hit")
        self.assertIsNone(self.sender.send_text(self.chat, "Hello"))
        self.assertEqual(len(self.graph.sent()), 3)
        self.assertIn("Too many messages at once", self.sender.last_error)

    def test_meta_busy_on_its_side_is_tried_again(self):
        self.graph.routes["POST /media"] = [
            meta_refusal(1, "An unknown error occurred", status=500),
            {"id": "media-after-wait"},
        ]
        self.sender.send_files(
            self.chat, "", [("receipt.png", b"\x89PNG", "image/png")]
        )
        self.assertEqual(self.graph.sent()[0]["image"], {"id": "media-after-wait"})

    def test_a_message_meta_didnt_answer_is_never_sent_twice(self):
        self.graph.routes["POST /messages"] = requests.Timeout()
        self.assertIsNone(self.sender.send_text(self.chat, "Hello"))
        self.assertEqual(len(self.graph.calls), 1)
        self.assertIn("may or may not have gone out", self.sender.last_error)

    def test_a_switched_off_account_sends_nothing(self):
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        sender = WhatsAppSender(self.account.name)
        self.assertFalse(sender.can_answer_as_ai)
        self.assertIsNone(sender.send_text(self.chat, "Hello"))
        self.assertIn("switched off", sender.last_error)
        self.assertEqual(self.graph.calls, [])

    def test_a_note_never_reaches_meta(self):
        note = self.sender.note(self.chat, "Internal: call him back", files=FILES)
        self.assertTrue(note["private"])
        self.assertEqual(self.graph.calls, [])

    def test_the_approved_templates_every_page(self):
        def template(name, status="APPROVED"):
            return {
                "name": name,
                "language": "en",
                "status": status,
                "category": "UTILITY",
                "components": [{"type": "BODY", "text": f"{name} {{{{1}}}}"}],
                "id": f"id-{name}",
            }

        self.graph.routes["GET /message_templates"] = [
            {
                "data": [template("hello_world"), template("draft", "PENDING")],
                "paging": {
                    "cursors": {"before": "QVFI1", "after": "QVFI2"},
                    "next": "https://graph.facebook.com/v25.0/1/message_templates?after=QVFI2",
                },
            },
            {
                "data": [template("ticket_update"), template("rejected", "REJECTED")],
                "paging": {"cursors": {"before": "QVFI2", "after": "QVFI3"}},
            },
        ]
        found = self.sender.templates()
        self.assertEqual([t["name"] for t in found], ["hello_world", "ticket_update"])
        asked = [
            c for c in self.graph.calls if c["path"].endswith("/message_templates")
        ]
        self.assertEqual(
            [c["path"] for c in asked],
            [f"{self.account.waba_id}/message_templates"] * 2,
        )
        self.assertEqual([c["params"].get("after") for c in asked], [None, "QVFI2"])
        self.assertEqual(asked[0]["params"]["limit"], 100)

    def test_templates_meta_wont_give_are_none_in_words(self):
        self.graph.routes["GET /message_templates"] = meta_refusal(
            200, "Permissions error"
        )
        self.assertIsNone(self.sender.templates())
        self.assertIn("whatsapp_business_management", self.sender.last_error)


class TestRepliesFromTBOSupport(WhatsAppCase):
    def setUp(self):
        super().setUp()
        self.says()
        self.graph.calls.clear()

    def test_a_persons_reply_and_note_from_the_messages_screen(self):
        from helpdesk.api import messages

        kept = messages.send_message(self.row().name, "Please send the invoice number")
        self.assertIn(
            "Please send the invoice number", self.graph.sent()[0]["text"]["body"]
        )
        self.assertEqual(
            frappe.db.get_value(
                MESSAGE, kept["message"], ["channel_message_id", "sender_type"]
            ),
            ("wamid.OUT1", "Staff"),
        )
        self.graph.calls.clear()
        note = messages.send_message(self.row().name, "Internal: VIP", private=1)
        self.assertEqual(self.graph.calls, [])
        self.assertEqual(frappe.db.get_value(MESSAGE, note["message"], "kind"), "Note")

    def test_a_refusal_shows_on_the_screen_in_words(self):
        from helpdesk.api import messages

        self.graph.routes["POST /messages"] = meta_refusal(131047)
        with self.assertRaises(frappe.ValidationError) as refused:
            messages.send_message(self.row().name, "Hello again")
        self.assertIn("24 hours have passed", str(refused.exception))


class TestOutreachFromTheAccount(WhatsAppCase):
    def setUp(self):
        super().setUp()
        self.settings = enable_chatwoot_bridge(
            whatsapp_inbox_id=self.account.inbox_id,
            whatsapp_templates=[whatsapp_template_row()],
            whatsapp_auto_send=1,
        )
        self.lead = f"+{self.number}"

    def test_outreach_sends_from_the_account_and_keeps_the_message(self):
        self.assertIsInstance(outreach.sender(self.settings), WhatsAppSender)
        self.assertTrue(outreach.inbox_ready(self.settings))
        sent = outreach.deliver(
            self.settings,
            self.lead,
            "Palm Resort",
            {"first_name": "Palm", "why_call": "You take bookings by phone only"},
            contact_id="77",
            conversation_id="4242",
        )
        template = self.graph.sent()[0]
        self.assertEqual(
            (template["to"], template["template"]["name"]), (self.number, "tbo_intro")
        )
        row = self.row()
        self.assertEqual(
            (row.contact_name, row.contact_phone, row.connection),
            ("Palm Resort", self.lead, "WhatsApp"),
        )
        self.assertEqual(
            (sent["conversation_id"], sent["contact_id"]),
            (str(row.conversation_id), ""),
        )
        kept = self.kept(direction="Out")[0]
        self.assertEqual(
            (kept.kind, kept.channel_message_id, str(kept.chatwoot_message_id)),
            ("Template", "wamid.OUT1", sent["message_id"]),
        )
        self.assertEqual(self.api.calls, [])

    def test_its_ticks_reach_the_erp(self):
        sent = outreach.deliver(
            self.settings, self.lead, "Palm Resort", {"first_name": "Palm"}
        )
        with patch.object(outreach, "erp", return_value={"matched": True}) as erp:
            self.deliver(statuses=[wa_status("wamid.OUT1", "delivered", self.number)])
        erp.assert_called_once_with(
            "whatsapp_status",
            post=True,
            message_id=sent["message_id"],
            status="delivered",
            error=None,
        )

    def test_the_templates_come_from_meta(self):
        self.graph.routes["GET /message_templates"] = {
            "data": [
                {
                    "name": "spring_offer",
                    "language": "en",
                    "status": "APPROVED",
                    "components": [{"type": "BODY", "text": "Hi {{1}}, spring offer."}],
                }
            ],
            "paging": {"cursors": {"before": "A", "after": "A"}},
        }
        counts = outreach.sync_templates(self.settings)
        self.assertEqual(counts, {"found": 1, "added": 1, "removed": 1})
        settings = frappe.get_single("HD Chatwoot Settings")
        self.assertEqual(
            [(t.template_name, t.enabled) for t in settings.whatsapp_templates],
            [("tbo_intro", 0), ("spring_offer", 1)],
        )


class TestTheAccountsSettings(WhatsAppCase):
    def test_it_is_switched_on_only_with_what_it_needs(self):
        account = frappe.get_doc(
            {
                "doctype": ACCOUNT,
                "account_name": f"WA3 {self.cid}",
                "connection": "WhatsApp",
                "channel_account": "1234567",
            }
        ).insert(ignore_permissions=True)
        self.assertTrue(
            account.webhook_url.endswith(
                "/api/method/helpdesk.api.meta_messages.whatsapp"
            )
        )
        account.enabled = 1
        with self.assertRaises(frappe.ValidationError):
            account.save(ignore_permissions=True)
        account.reload()
        account.update(
            {
                "enabled": 1,
                "waba_id": "WABA one",
                "access_token": "t",
                "app_secret": "s",
                "verify_token": "v",
            }
        )
        with self.assertRaises(frappe.ValidationError):
            account.save(ignore_permissions=True)

    def test_the_secrets_never_go_back_to_the_browser(self):
        doc = frappe.get_doc(ACCOUNT, self.account.name)
        for field, value in (
            ("access_token", WA_TEST_TOKEN),
            ("verify_token", WA_TEST_VERIFY),
        ):
            self.assertNotEqual(doc.get(field), value)
            self.assertNotIn(value, frappe.as_json(doc.as_dict()))
            self.assertEqual(doc.get_password(field), value)

    def test_a_system_users_token_is_kept_whole(self):
        # Arun, 7 Dec 2026: Meta's system-user token is 204 characters, and the form cut it at
        # Frappe's default length of 140
        self.assertEqual(
            frappe.get_meta(ACCOUNT).get_field("access_token").length, 1000
        )
        token = "EAA" + "x" * 201
        doc = frappe.get_doc(ACCOUNT, self.account.name)
        doc.access_token = token
        doc.save(ignore_permissions=True)
        self.assertEqual(
            frappe.get_doc(ACCOUNT, doc.name).get_password("access_token"), token
        )


class TestOneMessageAllTheWay(WhatsAppFakes, PurposesCase):
    """A customer's WhatsApp message straight from Meta: kept, a Messages ticket, its purpose
    read, and the AI receptionist's answer sent back by the WhatsApp sender."""

    def setUp(self):
        super().setUp()
        self.use_whatsapp()

    def test_kept_ticketed_read_and_answered_on_whatsapp(self):
        from helpdesk import ai_receptionist

        ai = FakeAI(
            read=reading(self.sales, 92, name="Anita", company="Gulf Traders"),
            answer=reply("We implement ERPNext for traders."),
        )
        message = wa_message(
            self.number, text={"body": "Hi, we need ERPNext for 20 users"}
        )
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            answer = call_whatsapp_webhook(wa_delivery(self.number_id, [message]))
        self.assertEqual(
            frappe.db.get_value(EVENT, answer["queued"], "status"), "Processed"
        )
        row = self.row()
        # kept
        kept = self.kept(message["id"])[0]
        self.assertEqual(
            (kept.direction, kept.content), ("In", "Hi, we need ERPNext for 20 users")
        )
        # a Messages ticket, from WhatsApp
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        self.assertEqual(
            (ticket.custom_section, ticket.custom_came_in_by), ("Messages", "WhatsApp")
        )
        # its purpose read
        self.assertEqual(row.purpose, self.sales)
        self.assertIn("inbox_purpose", ai.jobs())
        self.assertIn("inbox_reply", ai.jobs())
        # the receptionist's answer, sent by the WhatsApp sender to the customer's number
        expected = ai_receptionist.DISCLOSURE + "\n\nWe implement ERPNext for traders."
        self.assertEqual(
            [(m["to"], m["text"]["body"]) for m in self.graph.sent()],
            [(self.number, expected)],
        )
        reply_row = self.kept(direction="Out")[0]
        self.assertEqual(
            (
                reply_row.sender_type,
                reply_row.content,
                reply_row.channel_message_id,
                reply_row.status,
            ),
            ("AI", expected, "wamid.OUT1", "Sent"),
        )
        # and Chatwoot was never asked anything
        self.assertEqual(self.api.calls, [])


class TestIllAnswerOnADirectChat(WhatsAppCase):
    """On a chat straight from Meta, "I'll answer" has no Chatwoot to tell."""

    def test_ill_answer_takes_a_direct_chat_from_the_ai(self):
        from helpdesk.api import messages

        self.says(answer=ai_chat_answer("Hello!"))
        row = self.row()
        frappe.db.set_value(CONVERSATION, row.name, "status", "Pending")
        messages.take_over(row.name)
        self.assertEqual(frappe.db.get_value(CONVERSATION, row.name, "status"), "Open")
        # no one else to tell: Chatwoot isn't asked
        self.assertEqual(self.api.calls, [])
