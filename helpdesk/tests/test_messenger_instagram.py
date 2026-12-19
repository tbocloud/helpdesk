"""Phase 36.4: Facebook Messenger and Instagram straight from Meta (docs/messages.md, "36.4").

Every delivery is shaped like Meta's documented Messenger Platform examples, anonymised; Meta
itself is never called: a fake Graph API (`FakePageGraph`) and a fake file download stand in."""

import json
import os
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.utils import add_to_date, now_datetime

from helpdesk import channels
from helpdesk.channels import messenger_platform as platform
from helpdesk.channels.messenger_platform import InstagramSender, MessengerSender
from helpdesk.chatwoot_bridge import ChatConversation
from helpdesk.test_utils import (
    WA_DOWNLOAD,
    WA_GRAPH_REQUEST,
    WA_GRAPH_SLEEP,
    WA_TEST_TOKEN,
    WA_TEST_VERIFY,
    FakeMediaDownload,
    FakeWhatsAppGraph,
    connect_whatsapp,
    enable_chatwoot_bridge,
    make_image_bytes,
    meta_refusal,
    wa_signature,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, CALL_AI

ACCOUNT = "HD Messaging Account"
MESSAGE = "HD Chat Message"
CONVERSATION = "HD Chat Conversation"
EVENT = "HD Chatwoot Event"
PAGE_SECRET = "test-page-app-secret"
PAGE_VERIFY = "test-page-verify-token"
CDN_PICTURE = "https://scontent.xx.fbcdn.net/v/t1.15752-9/picture.jpg?stp=dst-jpg&oh=1"


def connect_page(name: str, connection: str, ai_replies: int = 0, **values):
    """A Facebook Page's (or Instagram account's) HD Messaging Account, switched on with test
    secrets, its Channels row in Messages (the AI off unless `ai_replies=1`)."""
    account = frappe.get_doc(
        {
            "doctype": ACCOUNT,
            "account_name": name,
            "connection": connection,
            "channel_account": values.pop(
                "channel_account", str(int(frappe.generate_hash(length=10), 16))
            ),
            "access_token": WA_TEST_TOKEN,
            "app_secret": PAGE_SECRET,
            "verify_token": PAGE_VERIFY,
            "enabled": 1,
            **values,
        }
    ).insert(ignore_permissions=True)
    settings = frappe.get_single("HD Chatwoot Settings")
    for row in settings.inboxes:
        if row.messaging_account == account.name:
            row.in_messages, row.ai_replies = 1, ai_replies
    settings.save(ignore_permissions=True)
    return account


def now_ms(seconds: float = 0) -> int:
    return int((time.time() + seconds) * 1000)


def page_delivery(connection: str, page_id: str, *items) -> dict:
    """A webhook delivery of the app's `page` (Messenger) or `instagram` subscription."""
    return {
        "object": platform.OBJECTS[connection],
        "entry": [{"id": page_id, "time": now_ms(), "messaging": list(items)}],
    }


def item(sender: str, recipient: str, **body) -> dict:
    """One of Meta's `messaging[]`: message=..., postback=..., reaction=..., delivery=...,
    read=... or referral=..."""
    return {
        "sender": {"id": sender},
        "recipient": {"id": recipient},
        "timestamp": body.pop("timestamp", None) or now_ms(),
        **body,
    }


def call_page_webhook(
    connection: str,
    payload: dict | None = None,
    signature: str | None = "sign",
    secret: str = PAGE_SECRET,
    method: str = "POST",
    args: dict | None = None,
):
    """Calls helpdesk.api.meta_messages.messenger (or .instagram) as Meta does."""
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Request

    from helpdesk.api import meta_messages

    body = json.dumps(payload or {}).encode()
    headers = {}
    if signature == "sign":
        headers["X-Hub-Signature-256"] = wa_signature(body, secret)
    elif signature:
        headers["X-Hub-Signature-256"] = signature
    builder = EnvironBuilder(
        path=f"/api/method/{platform.WEBHOOK_METHODS[connection]}",
        method=method,
        base_url="http://localhost",
        headers=headers,
        data=body if method == "POST" else None,
        content_type="application/json" if method == "POST" else None,
        query_string=args,
    )
    endpoint = (
        meta_messages.instagram
        if connection == channels.INSTAGRAM
        else meta_messages.messenger
    )
    previous = getattr(frappe.local, "request", None)
    frappe.local.request = Request(builder.get_environ())
    try:
        return endpoint()
    finally:
        frappe.local.request = previous


def refusal(code: int, subcode: int | None = None) -> dict:
    answer = meta_refusal(code)
    if subcode:
        answer["error"]["error_subcode"] = subcode
    return answer


class FakePageGraph(FakeWhatsAppGraph):
    """The Graph API as the Messenger Platform answers: a message gets its mid, a profile the
    customer's name."""

    profile = {"first_name": "Anita", "last_name": "Rao", "name": "Anita Rao"}

    def default(self, method: str, path: str) -> dict:
        if method == "POST" and path.endswith("/messages"):
            return {"recipient_id": "customer", "message_id": f"m_OUT{self.count}"}
        return {**self.profile, "id": path}

    def profile_calls(self) -> list[dict]:
        return [c for c in self.calls if c["method"] == "GET"]


class PageCase(TicketsCase):
    CONNECTION = channels.MESSENGER
    PREFIX = "ms"

    def setUp(self):
        super().setUp()
        enable_chatwoot_bridge(
            voice_notes=0, pictures_and_files=0, shared_posts=0, purposes_on=0
        )
        # Error Log is a MyISAM table: a rollback never removes its rows
        self.addCleanup(
            frappe.db.delete,
            "Error Log",
            {"method": platform.send_failed_title(self.CONNECTION)},
        )
        # our sent ids and ad clicks are kept in Redis, which the rollback doesn't reach
        for key in (platform.SENT_KEY, platform.AD_KEY):
            self.addCleanup(frappe.cache.delete_keys, key)
        self.account = connect_page(f"{self.CONNECTION} {self.cid}", self.CONNECTION)
        self.page_id = self.account.channel_account
        self.customer = f"7{self.cid}"
        self.graph = FakePageGraph()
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
        files = frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": MESSAGE,
                "attached_to_name": ["in", messages or ["-"]],
            },
            pluck="name",
        ) + frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": ACCOUNT,
                "attached_to_name": self.account.name,
            },
            pluck="name",
        )
        for name in files:
            path = frappe.get_doc("File", name).get_full_path()
            if os.path.exists(path):
                os.remove(path)

    def deliver(self, *items, answer=None):
        """One signed delivery from Meta."""
        body = page_delivery(self.CONNECTION, self.page_id, *items)
        with patch(AI_CONFIGURED, return_value=answer is not None), patch(
            CALL_AI, return_value=answer
        ):
            return call_page_webhook(self.CONNECTION, body)

    def says(
        self, text="Hi, I need help with my invoice", timestamp=None, **message
    ) -> dict:
        """The customer sends one message; returns it as Meta sent it."""
        message = {"mid": f"m_{frappe.generate_hash(length=16)}", **message}
        if text is not None:
            message["text"] = text
        self.deliver(
            item(self.customer, self.page_id, message=message, timestamp=timestamp)
        )
        return message

    def reply(self, text: str) -> tuple[str, str]:
        """A person's reply from the Messages screen: (its HD Chat Message, Meta's mid)."""
        from helpdesk.api import messages

        name = messages.send_message(self.row().name, text)["message"]
        return name, frappe.db.get_value(MESSAGE, name, "channel_message_id")

    def echo(self, mid: str, text: str = "Hi from Meta Business Suite") -> dict:
        """Meta's echo of a message the Page sent."""
        message = {"mid": mid, "is_echo": True, "text": text}
        if self.CONNECTION == channels.MESSENGER:
            message["app_id"] = 263902037430900
        return self.deliver(item(self.page_id, self.customer, message=message))

    def row(self):
        name = frappe.db.get_value(
            CONVERSATION,
            {"channel_key": f"{self.CONNECTION}:{self.page_id}:{self.customer}"},
        )
        return frappe.get_doc(CONVERSATION, name) if name else None

    def kept(self, mid: str | None = None, **filters):
        if mid:
            filters["channel_message_id"] = mid
        names = frappe.get_all(
            MESSAGE,
            filters={"conversation": self.row().name, **filters},
            pluck="name",
            order_by="creation asc",
        )
        return [frappe.get_doc(MESSAGE, name) for name in names]

    def chat(self):
        return ChatConversation(self.row(), frappe.get_single("HD Chatwoot Settings"))

    def close_window(self, hours_ago: float = 1):
        """The customer's last message was more than 24 hours ago."""
        frappe.db.set_value(
            CONVERSATION,
            self.row().name,
            "window_closes_at",
            add_to_date(now_datetime(), hours=-hours_ago),
        )


class InstagramCase(PageCase):
    CONNECTION = channels.INSTAGRAM
    PREFIX = "ig"

    def setUp(self):
        super().setUp()
        self.graph.profile = {"name": "Anita Rao", "username": "anita.rao"}


# --- Meta's check and the signature -------------------------------------------------------------


class TestMetasCheck(PageCase):
    GOOD = {
        "hub.mode": "subscribe",
        "hub.verify_token": PAGE_VERIFY,
        "hub.challenge": "1158201444",
    }

    def check(self, connection=None, **args):
        return call_page_webhook(
            connection or self.CONNECTION, method="GET", args=args, signature=None
        )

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
            {**self.GOOD, "hub.challenge": "<script>alert(1)</script>"},
        ):
            with self.subTest(args=args):
                self.assertEqual(self.check(**args).status_code, 403)

    def test_each_channel_answers_only_its_own_accounts_token(self):
        connect_whatsapp(f"WA {self.cid}")
        whatsapps = {**self.GOOD, "hub.verify_token": WA_TEST_VERIFY}
        self.assertEqual(self.check(**whatsapps).status_code, 403)
        # no Instagram account yet: the Messenger account's token doesn't open Instagram's
        self.assertEqual(self.check(channels.INSTAGRAM, **self.GOOD).status_code, 403)

    def test_a_switched_off_accounts_token_is_refused(self):
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        self.assertEqual(self.check(**self.GOOD).status_code, 403)


class TestTheSignature(PageCase):
    def test_a_signed_delivery_is_logged_and_worked(self):
        message = {"mid": "m_SIGNED1", "text": "Hi"}
        answer = self.deliver(item(self.customer, self.page_id, message=message))
        self.assertEqual(answer["queued"], "ms:m_SIGNED1")
        self.assertEqual(
            frappe.db.get_value(EVENT, answer["queued"], ["source", "status"]),
            ("messenger", "Processed"),
        )

    def test_a_wrong_or_missing_signature_is_refused(self):
        body = page_delivery(
            self.CONNECTION,
            self.page_id,
            item(self.customer, self.page_id, message={"mid": "m_X", "text": "Hi"}),
        )
        for signature, secret in (
            ("sign", "another app's secret"),
            (None, None),
            ("sha256=" + "0" * 64, None),
        ):
            with self.subTest(signature=signature):
                with self.assertRaises(frappe.AuthenticationError):
                    call_page_webhook(
                        self.CONNECTION,
                        body,
                        signature=signature,
                        secret=secret or "unused",
                    )
        self.assertFalse(frappe.db.exists(EVENT, "ms:m_X"))

    def test_a_whatsapp_apps_secret_doesnt_open_messenger(self):
        whatsapp = connect_whatsapp(f"WA {self.cid}")
        body = page_delivery(
            self.CONNECTION,
            whatsapp.channel_account,
            item(self.customer, self.page_id, message={"mid": "m_W", "text": "Hi"}),
        )
        with self.assertRaises(frappe.AuthenticationError):
            call_page_webhook(self.CONNECTION, body, secret="test-whatsapp-app-secret")

    def test_another_apps_page_is_not_read(self):
        other = connect_page(
            f"Page 2 {self.cid}", self.CONNECTION, app_secret="the other app's secret"
        )
        body = page_delivery(
            self.CONNECTION,
            other.channel_account,
            item(
                self.customer,
                other.channel_account,
                message={"mid": "m_O", "text": "Hi"},
            ),
        )
        self.assertIn(
            "isn't an enabled account",
            call_page_webhook(self.CONNECTION, body)["ignored"],
        )

    def test_another_channels_delivery_needs_no_work(self):
        body = page_delivery(channels.INSTAGRAM, self.page_id)
        self.assertIn(
            "Not a Facebook delivery",
            call_page_webhook(self.CONNECTION, body)["ignored"],
        )


# --- what comes in ------------------------------------------------------------------------------


class TestWhatComesIn(PageCase):
    def test_a_message_opens_a_messages_ticket_with_the_customers_name(self):
        message = self.says(timestamp=now_ms(-60))
        row = self.row()
        self.assertEqual(
            (row.connection, row.channel, row.contact_name, row.channel_customer_id),
            ("Messenger", "Channel::FacebookPage", "Anita Rao", self.customer),
        )
        self.assertTrue(row.hd_ticket)
        self.assertGreaterEqual(row.conversation_id, channels.FIRST_NUMBER)
        kept = self.kept(message["mid"])[0]
        self.assertEqual(
            (kept.direction, kept.sender_type, kept.content),
            ("In", "Customer", "Hi, I need help with my invoice"),
        )
        asked = self.graph.profile_calls()
        self.assertEqual(
            [(c["path"], c["params"], c["bearer"]) for c in asked],
            [(self.customer, {"fields": "first_name,last_name"}, True)],
        )
        # the name is asked once: the chat has it from then on
        self.says("And one more thing")
        self.assertEqual(len(self.graph.profile_calls()), 1)

    def test_without_a_name_from_meta_the_chat_still_opens(self):
        self.graph.routes[f"GET {self.customer}"] = refusal(100, 2018218)
        self.says()
        self.assertEqual(self.row().contact_name, "Facebook user")

    def test_metas_retry_of_a_message_is_a_duplicate(self):
        message = {"mid": "m_TWICE", "text": "Hi"}
        self.deliver(item(self.customer, self.page_id, message=message))
        again = self.deliver(item(self.customer, self.page_id, message=message))
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(self.kept("m_TWICE")), 1)

    def test_a_picture_is_copied_from_metas_cdn(self):
        message = self.says(
            None,
            attachments=[{"type": "image", "payload": {"url": CDN_PICTURE}}],
        )
        kept = self.kept(message["mid"])[0]
        self.assertEqual(self.download.calls, [{"url": CDN_PICTURE, "headers": {}}])
        row = kept.files[0]
        self.assertEqual((row.file_type, row.note or ""), ("Image", ""))
        saved = frappe.get_doc("File", {"file_url": row.file})
        self.assertEqual(
            (saved.is_private, saved.attached_to_doctype, saved.attached_to_name),
            (1, MESSAGE, kept.name),
        )

    def test_a_file_anywhere_else_is_not_fetched(self):
        message = self.says(
            None,
            attachments=[
                {"type": "file", "payload": {"url": "https://files.example.com/x.pdf"}}
            ],
        )
        self.assertEqual(self.download.calls, [])
        self.assertIn(
            "isn't on Meta's servers", self.kept(message["mid"])[0].files[0].note
        )

    def test_a_reply_a_reaction_a_tap_and_a_quick_reply(self):
        first = self.says("Do you do VAT returns?")
        number = self.kept(first["mid"])[0].chatwoot_message_id
        answer = self.says("I mean for Dubai", reply_to={"mid": first["mid"]})
        self.assertEqual(self.kept(answer["mid"])[0].reply_to, number)
        self.deliver(
            item(
                self.customer,
                self.page_id,
                reaction={
                    "mid": first["mid"],
                    "action": "react",
                    "reaction": "love",
                    "emoji": "❤",
                },
            )
        )
        liked = self.kept(content="❤")[0]
        self.assertEqual(liked.reply_to, number)
        taken_back = self.deliver(
            item(
                self.customer,
                self.page_id,
                reaction={"mid": first["mid"], "action": "unreact"},
            )
        )
        self.assertIn("ignored", taken_back)
        self.deliver(
            item(
                self.customer,
                self.page_id,
                postback={"mid": "m_TAP", "title": "Talk to sales", "payload": "SALES"},
            )
        )
        self.assertEqual(self.kept("m_TAP")[0].content, "Talk to sales")
        quick = self.says("Morning", quick_reply={"payload": "SLOT_AM"})
        self.assertEqual(self.kept(quick["mid"])[0].content, "Morning")

    def test_a_shared_post_and_a_story(self):
        shared = self.says(
            None,
            attachments=[
                {
                    "type": "share",
                    "payload": {
                        "url": "https://www.facebook.com/post/1",
                        "title": "Our offer",
                    },
                }
            ],
        )
        row = self.kept(shared["mid"])[0].files[0]
        self.assertEqual(row.file_type, "Share")
        self.assertIn("Our offer", row.note)
        mention = self.says(
            None,
            attachments=[{"type": "story_mention", "payload": {"url": CDN_PICTURE}}],
        )
        row = self.kept(mention["mid"])[0].files[0]
        self.assertEqual((row.file_type, row.source_url or ""), ("Story", ""))
        self.assertEqual(self.download.calls, [])
        reply = self.says(
            "Love this", reply_to={"story": {"id": "1789", "url": CDN_PICTURE}}
        )
        self.assertEqual(
            self.kept(reply["mid"])[0].content, "(A reply to our story) Love this"
        )

    def test_an_ads_details_go_on_the_message(self):
        referral = {
            "ref": "vat-check",
            "ad_id": "6045246247433",
            "source": "ADS",
            "type": "OPEN_THREAD",
            "ads_context_data": {
                "ad_title": "Free VAT check",
                "photo_url": CDN_PICTURE,
            },
        }
        message = self.says("Is it really free?", referral=referral)
        self.assertIn("Free VAT check", self.kept(message["mid"])[0].from_ad)
        # a click on an ad in a chat already there comes first, on its own
        self.deliver(
            item(
                self.customer,
                self.page_id,
                referral={
                    **referral,
                    "ads_context_data": {"ad_title": "Payroll in a day"},
                },
            )
        )
        later = self.says("Tell me about payroll")
        self.assertIn("Payroll in a day", self.kept(later["mid"])[0].from_ad)
        # an m.me link is no ad
        self.deliver(
            item(
                self.customer,
                self.page_id,
                referral={"ref": "x", "source": "SHORTLINK", "type": "OPEN_THREAD"},
            )
        )
        plain = self.says("Hello again")
        self.assertFalse(self.kept(plain["mid"])[0].from_ad)

    def test_a_deleted_message_and_unknown_events_need_no_work(self):
        self.says("Hi")
        for body in (
            {"message": {"mid": "m_GONE", "is_deleted": True}},
            {"optin": {"type": "notification_messages"}},
        ):
            with self.subTest(body=body):
                self.assertIn(
                    "ignored", self.deliver(item(self.customer, self.page_id, **body))
                )


class TestEchoes(PageCase):
    def setUp(self):
        super().setUp()
        self.says()
        self.graph.calls.clear()

    def test_our_own_message_comes_back_and_is_skipped(self):
        _name, mid = self.reply("Please send the invoice number")
        before = len(self.kept())
        self.assertIn("Our own message", self.echo(mid)["ignored"])
        self.assertEqual(len(self.kept()), before)

    def test_a_reply_typed_in_metas_apps_is_kept_and_the_ai_stops(self):
        frappe.db.set_value(CONVERSATION, self.row().name, "status", "Pending")
        self.echo("m_SUITE1", "We are open until 6 today")
        kept = self.kept("m_SUITE1")[0]
        self.assertEqual(
            (kept.direction, kept.sender_type, kept.author, kept.content),
            ("Out", "Staff", None, "We are open until 6 today"),
        )
        self.assertEqual(self.row().status, "Open")

    def test_an_echo_to_someone_without_a_chat_starts_nothing(self):
        stranger = f"9{self.cid}"
        answer = self.deliver(
            item(
                self.page_id,
                stranger,
                message={"mid": "m_SUITE2", "is_echo": True, "text": "Hi"},
            )
        )
        self.assertTrue(answer["queued"])
        self.assertFalse(frappe.db.exists(MESSAGE, {"channel_message_id": "m_SUITE2"}))
        self.assertFalse(
            frappe.db.exists(CONVERSATION, {"channel_customer_id": stranger})
        )


class TestDeliveryTicks(PageCase):
    def setUp(self):
        super().setUp()
        self.says()
        self.first, self.first_mid = self.reply("First answer")
        self.second, _mid = self.reply("Second answer")

    def status(self, name):
        return frappe.db.get_value(MESSAGE, name, "status")

    def test_delivered_by_its_ids_then_read_up_to_a_time(self):
        self.deliver(
            item(
                self.customer,
                self.page_id,
                delivery={"mids": [self.first_mid], "watermark": now_ms()},
            )
        )
        self.assertEqual(
            (self.status(self.first), self.status(self.second)), ("Delivered", "Sent")
        )
        self.deliver(item(self.customer, self.page_id, read={"watermark": now_ms(5)}))
        self.assertEqual(
            (self.status(self.first), self.status(self.second)), ("Read", "Read")
        )

    def test_a_read_older_than_our_message_leaves_it(self):
        self.deliver(
            item(self.customer, self.page_id, read={"watermark": now_ms(-3600)})
        )
        self.assertEqual(
            (self.status(self.first), self.status(self.second)), ("Sent", "Sent")
        )

    def test_a_tick_for_a_message_we_dont_know_changes_nothing(self):
        self.deliver(
            item(self.customer, self.page_id, delivery={"mids": ["m_UNKNOWN"]})
        )
        self.assertEqual(self.status(self.first), "Sent")


# --- out ----------------------------------------------------------------------------------------


class TestTheSender(PageCase):
    def setUp(self):
        super().setUp()
        self.sender = MessengerSender(self.account.name)
        self.chat = SimpleNamespace(
            row=frappe._dict(name="test-chat", channel_customer_id=self.customer)
        )

    def test_text_goes_to_the_customer_as_a_reply(self):
        posted = self.sender.send_text(self.chat, "Hello Anita")
        call = self.graph.calls[0]
        self.assertEqual(
            (call["method"], call["path"], call["bearer"]),
            ("POST", "me/messages", True),
        )
        self.assertNotIn(WA_TEST_TOKEN, str(call["params"]))
        self.assertEqual(
            self.graph.sent(),
            [
                {
                    "recipient": {"id": self.customer},
                    "message": {"text": "Hello Anita"},
                    "messaging_type": "RESPONSE",
                }
            ],
        )
        self.assertEqual(
            (posted["channel_message_id"], posted["status"]), ("m_OUT1", "sent")
        )

    def test_a_long_text_goes_in_parts(self):
        text = ("A line of the answer.\n" * 300).strip()
        posted = self.sender.send_text(self.chat, text)
        bodies = [m["message"]["text"] for m in self.graph.sent()]
        self.assertGreater(len(bodies), 1)
        self.assertTrue(all(len(b) <= 2000 for b in bodies))
        self.assertEqual(posted["channel_message_id"], "m_OUT1")

    def test_a_file_is_uploaded_with_the_message(self):
        picture = make_image_bytes("PNG")
        posted = self.sender.send_files(
            self.chat, "Your receipt", [("receipt.png", picture, "image/png")]
        )
        text, upload = self.graph.calls
        self.assertEqual(text["json"]["message"], {"text": "Your receipt"})
        self.assertEqual(upload["files"], {"filedata": "receipt.png"})
        self.assertEqual(json.loads(upload["data"]["recipient"]), {"id": self.customer})
        self.assertEqual(
            json.loads(upload["data"]["message"]),
            {"attachment": {"type": "image", "payload": {"is_reusable": False}}},
        )
        self.assertEqual(upload["data"]["messaging_type"], "RESPONSE")
        self.assertEqual(posted["channel_message_id"], "m_OUT1")

    def test_instagram_names_its_own_permission(self):
        from helpdesk.integrations.meta.graph import MetaError

        words = platform.error_words(
            channels.INSTAGRAM, MetaError("Meta said: (#10) refused", code=10)
        )
        self.assertIn("Meta said: (#10) refused (error 10)", words)
        self.assertIn("instagram_manage_messages", words)

    def test_metas_refusals_in_words(self):
        for answer, words in (
            (refusal(10, 2018278), "24 hours have passed"),
            (refusal(551, 1545041), "isn't receiving messages"),
            (refusal(200, 2018028), "people with a role"),
            # Standard access, a system user's token (live, 18 Dec 2026): Meta's code 10 alone
            (
                meta_refusal(
                    10,
                    "(#10) Cannot message users who are not admins, developers or "
                    "testers of the app",
                ),
                "made by a person who is an admin of the Page",
            ),
            (refusal(190), "Page token"),
            # Meta's own reason shows, not only a guess at a permission
            (meta_refusal(200, "(#200) Requires pages_messaging"), "Requires"),
        ):
            with self.subTest(words=words):
                self.graph.routes["POST me/messages"] = answer
                self.assertIsNone(self.sender.send_text(self.chat, "Hello"))
                self.assertIn(words, self.sender.last_error)
        self.assertTrue(
            frappe.db.exists(
                "Error Log", {"method": platform.send_failed_title(self.CONNECTION)}
            )
        )

    def test_no_templates_and_a_note_never_reaches_meta(self):
        self.assertIsNone(self.sender.send_template(self.chat, "Hi", {"name": "x"}))
        self.assertIn("no templates", self.sender.last_error)
        self.sender.note(self.chat, "Internal: VIP")
        self.assertEqual(self.graph.calls, [])

    def test_a_switched_off_account_sends_nothing(self):
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        self.assertIsNone(MessengerSender(self.account.name).send_text(self.chat, "Hi"))
        self.assertEqual(self.graph.calls, [])


class TestAfterTheWindow(PageCase):
    """After 24 hours only a person may reply, for 7 days, once Meta approved the Human Agent tag
    (decision 2); never the AI, never an automatic message."""

    def setUp(self):
        super().setUp()
        self.says()
        self.graph.calls.clear()
        self.close_window()

    def tag(self, approved=1):
        frappe.db.set_value(ACCOUNT, self.account.name, "human_agent_tag", approved)

    def test_a_persons_reply_goes_with_the_human_agent_tag(self):
        from helpdesk.api import messages

        self.tag()
        listed = messages.get_conversation(self.row().name)["conversation"]["window"]
        self.assertEqual(
            (listed["open"], listed["people"], listed["direct"]), (False, True, True)
        )
        messages.send_message(self.row().name, "Sorry for the wait: it is fixed")
        sent = self.graph.sent()[0]
        self.assertEqual(
            (sent["messaging_type"], sent["tag"]), ("MESSAGE_TAG", "HUMAN_AGENT")
        )

    def test_without_the_tag_the_reply_is_refused_in_words(self):
        from helpdesk.api import messages

        with self.assertRaises(frappe.ValidationError) as refused:
            messages.send_message(self.row().name, "Hello again")
        self.assertIn("24 hours have passed", str(refused.exception))
        self.assertEqual(self.graph.calls, [])

    def test_seven_days_after_nothing_goes(self):
        from helpdesk.api import messages

        self.tag()
        self.close_window(hours_ago=6 * 24 + 1)
        self.assertFalse(
            messages.get_conversation(self.row().name)["conversation"]["window"][
                "people"
            ]
        )
        with self.assertRaises(frappe.ValidationError) as refused:
            messages.send_message(self.row().name, "Hello again")
        self.assertIn("7 days have passed", str(refused.exception))

    def test_the_ai_never_uses_the_tag(self):
        self.tag()
        chat = self.chat()
        self.assertIsNone(chat.sender.send_text(chat, "An AI answer", as_ai=True))
        self.assertIn("24 hours have passed", chat.sender.last_error)
        self.assertEqual(self.graph.calls, [])

    def test_a_ticket_reply_goes_but_an_automatic_message_doesnt(self):
        self.tag()
        chat = self.chat()
        self.assertTrue(
            chat.post_agent_reply("<p>Here is the fix</p>", author="Administrator")
        )
        self.assertEqual(self.graph.sent()[0]["tag"], "HUMAN_AGENT")
        self.graph.calls.clear()
        self.assertFalse(chat.post_agent_reply("<p>Resolved</p>", sender_type="System"))
        self.assertEqual(self.graph.calls, [])
        note = frappe.get_all(
            "HD Ticket Comment",
            filters={"reference_ticket": self.row().hd_ticket},
            pluck="content",
            order_by="creation desc",
            limit=1,
        )[0]
        self.assertIn("a person may still reply", note)


# --- Instagram ----------------------------------------------------------------------------------


class TestInstagram(InstagramCase):
    def test_a_message_opens_an_instagram_chat_with_the_name(self):
        message = self.says()
        self.assertTrue(frappe.db.exists(EVENT, f"ig:{message['mid']}"))
        row = self.row()
        self.assertEqual(
            (row.connection, row.channel, row.contact_name),
            ("Instagram", "Channel::Instagram", "Anita Rao"),
        )
        self.assertEqual(
            self.graph.profile_calls()[0]["params"], {"fields": "name,username"}
        )

    def test_the_username_when_there_is_no_name(self):
        self.graph.profile = {"username": "anita.rao"}
        self.says()
        self.assertEqual(self.row().contact_name, "@anita.rao")

    def test_read_up_to_a_message(self):
        self.says()
        first, _mid = self.reply("First answer")
        second, mid = self.reply("Second answer")
        self.deliver(item(self.customer, self.page_id, read={"mid": mid}))
        self.assertEqual(
            [frappe.db.get_value(MESSAGE, n, "status") for n in (first, second)],
            ["Read", "Read"],
        )

    def test_a_long_text_goes_in_parts_of_1000_bytes(self):
        sender = InstagramSender(self.account.name)
        chat = SimpleNamespace(
            row=frappe._dict(name="c", channel_customer_id=self.customer)
        )
        text = ("مرحبا، فاتورتك جاهزة " * 60).strip()
        sender.send_text(chat, text)
        bodies = [m["message"]["text"] for m in self.graph.sent()]
        self.assertGreater(len(bodies), 1)
        self.assertTrue(all(len(b.encode()) <= 1000 for b in bodies))
        self.assertEqual(" ".join(bodies).split(), text.split())

    def test_a_picture_goes_by_a_link_instagram_fetches_for_15_minutes(self):
        from helpdesk.api import meta_messages
        from helpdesk.integrations.meta import signing

        sender = InstagramSender(self.account.name)
        chat = SimpleNamespace(
            row=frappe._dict(name="c", channel_customer_id=self.customer)
        )
        picture = make_image_bytes("PNG", colour=f"#{(self.cid + 7) % 0xFFFFFF:06x}")
        posted = sender.send_files(chat, "", [("receipt.png", picture, "image/png")])
        self.assertEqual(posted["channel_message_id"], "m_OUT1")
        attachment = self.graph.sent()[0]["message"]["attachment"]
        self.assertEqual(attachment["type"], "image")
        link = urlparse(attachment["payload"]["url"])
        self.assertTrue(link.path.endswith(platform.FILE_METHOD))
        token = parse_qs(link.query)["t"][0]
        served = meta_messages.file(token)
        self.assertEqual(
            (served.status_code, served.mimetype, served.get_data()),
            (200, "image/png", picture),
        )
        later = signing.now_seconds() + platform.FILE_LINK_SECONDS + 1
        with patch.object(signing, "now_seconds", return_value=later):
            self.assertEqual(meta_messages.file(token).status_code, 404)
        self.assertEqual(meta_messages.file(token + "x").status_code, 404)
        # its copy goes a day later
        platform.clean_up(
            now=add_to_date(now_datetime(), hours=platform.FILE_KEEP_HOURS + 1)
        )
        self.assertEqual(meta_messages.file(token).status_code, 404)

    def test_a_file_instagram_doesnt_take_sends_nothing(self):
        sender = InstagramSender(self.account.name)
        chat = SimpleNamespace(
            row=frappe._dict(name="c", channel_customer_id=self.customer)
        )
        word = (
            "notes.docx",
            b"PK\x03\x04 a word file",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        self.assertIsNone(sender.send_files(chat, "The notes", [word]))
        self.assertIn("Instagram takes only", sender.last_error)
        self.assertEqual(self.graph.calls, [])

    def test_an_echo_from_the_instagram_app_is_kept(self):
        self.says()
        self.echo("ig_SUITE1", "Thanks for writing!")
        self.assertEqual(self.kept("ig_SUITE1")[0].sender_type, "Staff")


# --- the account --------------------------------------------------------------------------------


class TestTheAccountsSettings(PageCase):
    def test_it_is_switched_on_only_with_what_it_needs(self):
        doc = frappe.get_doc(
            {
                "doctype": ACCOUNT,
                "account_name": f"Page {self.cid} b",
                "connection": channels.MESSENGER,
                "channel_account": "not digits",
                "enabled": 1,
            }
        )
        with self.assertRaises(frappe.ValidationError):
            doc.insert(ignore_permissions=True)
        doc.channel_account = str(self.cid + 11)
        with self.assertRaises(frappe.ValidationError):
            doc.insert(ignore_permissions=True)
        doc.enabled = 0
        doc.insert(ignore_permissions=True)
        self.assertTrue(
            doc.webhook_url.endswith("/api/method/helpdesk.api.meta_messages.messenger")
        )
        doc.connection = channels.INSTAGRAM
        doc.save(ignore_permissions=True)
        self.assertTrue(
            doc.webhook_url.endswith("/api/method/helpdesk.api.meta_messages.instagram")
        )
