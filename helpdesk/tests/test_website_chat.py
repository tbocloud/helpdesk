# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Phase 36.5: the website chat bubble straight to TBO Support (docs/messages.md, "36.5").

Each test calls the bubble's endpoints (helpdesk.api.website_chat) with a fake browser request:
the website's Origin, the JSON sent as text, a form for an upload. The pipeline after the delivery
is the one every connection shares (phases 32 to 36)."""

import io
import json
import os
from unittest.mock import patch
from urllib.parse import unquote

import frappe
from frappe.utils import add_to_date, now_datetime
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from helpdesk.api import messages as messages_api
from helpdesk.api import website_chat as api
from helpdesk.channels import website
from helpdesk.test_utils import (
    ai_chat_answer,
    create_agent,
    enable_chatwoot_bridge,
    make_image_bytes,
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
VISITOR = "HD Website Visitor"
CONVERSATION = "HD Chat Conversation"
MESSAGE = "HD Chat Message"
EVENT = "HD Chatwoot Event"
SITE = "https://www.example-tbo.test"
OTHER = "https://another.example"
SENDMAIL = "helpdesk.channels.website.frappe.sendmail"


class WebsiteCase(TicketsCase):
    def setUp(self):
        super().setUp()
        # nothing read by the AI here: phase 35's and 34's switches off
        enable_chatwoot_bridge(
            voice_notes=0, pictures_and_files=0, shared_posts=0, purposes_on=0
        )
        frappe.cache().delete_keys("website-chat:")
        self.addCleanup(frappe.cache().delete_keys, "website-chat:")
        self.account = self.connect(f"Website {self.cid}")
        self.key = self.account.channel_account
        # runs before the rollback: the files on disk outlive it
        self.addCleanup(self.remove_files)
        self.visitor = None

    def connect(self, name, ai_replies=0, **values):
        account = frappe.get_doc(
            {
                "doctype": ACCOUNT,
                "account_name": name,
                "connection": "Website",
                "website_addresses": f"{SITE}/\n",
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

    def remove_files(self):
        for name in frappe.get_all(
            "File",
            filters={"attached_to_doctype": ["in", [VISITOR, MESSAGE]]},
            pluck="name",
        ):
            path = frappe.get_doc("File", name).get_full_path()
            if os.path.exists(path):
                os.remove(path)

    # --- the browser ------------------------------------------------------------------------------

    def call(self, name, data=None, origin=SITE, upload=None, key=None):
        """One call of the bubble; returns (status, the answer's JSON, the CORS header)."""
        values = {"key": self.key if key is None else key, **(data or {})}
        headers = {"Origin": origin} if origin else {}
        if upload:
            file_name, content = upload
            builder = EnvironBuilder(
                path=f"/api/method/helpdesk.api.website_chat.{name}",
                method="POST",
                base_url="http://localhost",
                headers=headers,
                data={**values, "file": (io.BytesIO(content), file_name)},
            )
        else:
            builder = EnvironBuilder(
                path=f"/api/method/helpdesk.api.website_chat.{name}",
                method="POST",
                base_url="http://localhost",
                headers=headers,
                data=json.dumps(values).encode(),
                content_type="text/plain;charset=UTF-8",
            )
        previous = getattr(frappe.local, "request", None)
        previous_ip = getattr(frappe.local, "request_ip", None)
        frappe.local.request = Request(builder.get_environ())
        frappe.local.request_ip = "203.0.113.7"
        try:
            response = getattr(api, name)()
        finally:
            frappe.local.request = previous
            frappe.local.request_ip = previous_ip
        return (
            response.status_code,
            json.loads(response.get_data(as_text=True) or "{}"),
            response.headers.get("Access-Control-Allow-Origin"),
        )

    def start(self, **data):
        status, answer, _cors = self.call(
            "start",
            {
                "name": "Asha Nair",
                "email": "Asha@Example.com",
                "page": f"{SITE}/pricing",
                **data,
            },
        )
        self.assertEqual(status, 200, answer)
        self.visitor = answer
        return answer

    def mine(self, **data):
        return {
            "visitor": self.visitor["visitor"],
            "token": self.visitor["token"],
            **data,
        }

    def says(self, text, answer=None):
        with patch(AI_CONFIGURED, return_value=answer is not None), patch(
            CALL_AI, return_value=answer or ai_chat_answer("unused")
        ):
            return self.call("send", self.mine(text=text))

    def sends_file(self, name, content, answer=None):
        with patch(AI_CONFIGURED, return_value=answer is not None), patch(
            CALL_AI, return_value=answer or ai_chat_answer("unused")
        ):
            return self.call("upload", self.mine(), upload=(name, content))

    def row(self):
        name = frappe.db.get_value(
            CONVERSATION,
            {"channel_key": f"Website:{self.key}:{self.visitor['visitor']}"},
        )
        return frappe.get_doc(CONVERSATION, name) if name else None

    def shown(self, after=0):
        status, answer, _cors = self.call("messages", self.mine(after=after))
        self.assertEqual(status, 200, answer)
        return answer["messages"]

    def staff_replies(self, text, private=0):
        return messages_api.send_message(self.row().name, text, private=private)


class TestTheAccount(WebsiteCase):
    def test_it_gets_a_public_key_and_the_line_for_the_website(self):
        self.assertGreaterEqual(len(self.key), 20)
        self.assertEqual(self.account.website_addresses, SITE)
        self.assertEqual(
            self.account.website_script,
            f'<script src="{frappe.utils.get_url(website.LOADER_PATH)}" '
            f'data-key="{self.key}" async></script>',
        )

    def test_it_needs_a_real_address_before_it_is_switched_on(self):
        with self.assertRaises(frappe.ValidationError):
            self.connect(f"No address {self.cid}", website_addresses="")
        with self.assertRaises(frappe.ValidationError):
            self.connect(f"Bad address {self.cid}", website_addresses="teambackoffice")
        with self.assertRaises(frappe.ValidationError):
            self.connect(
                f"Plain http {self.cid}", website_addresses="http://teambackoffice.com"
            )


class TestTheVisitor(WebsiteCase):
    def test_a_visitors_message_reaches_messages_with_its_ticket(self):
        self.start()
        status, answer, cors = self.says("Hi, do you implement ERPNext?")
        self.assertEqual((status, cors), (200, SITE))
        self.assertEqual(
            frappe.db.get_value(EVENT, answer["queued"], ["source", "status"]),
            ("website", "Processed"),
        )
        row = self.row()
        self.assertEqual(
            (row.connection, row.channel, row.contact_name, row.contact_email),
            ("Website", "Channel::WebWidget", "Asha Nair", "asha@example.com"),
        )
        self.assertTrue(row.hd_ticket)
        (kept,) = frappe.get_all(
            MESSAGE,
            filters={"conversation": row.name},
            fields=["direction", "sender_type", "content"],
        )
        self.assertEqual(
            (kept.direction, kept.sender_type, kept.content),
            ("In", "Customer", "Hi, do you implement ERPNext?"),
        )
        visitor = frappe.get_doc(VISITOR, {"visitor_id": self.visitor["visitor"]})
        self.assertEqual(visitor.page_url, f"{SITE}/pricing")
        # only the token's hash is kept
        self.assertNotEqual(visitor.token_hash, self.visitor["token"])
        self.assertEqual(visitor.token_hash, website.token_hash(self.visitor["token"]))

    def test_name_and_email_are_needed(self):
        for data in ({"name": ""}, {"email": "not an email"}):
            status, answer, _cors = self.call(
                "start", {"name": "Asha", "email": "asha@example.com", **data}
            )
            self.assertEqual(status, 400, answer)

    def test_only_the_listed_website_and_the_visitors_own_token_open_the_chat(self):
        self.start()
        self.says("Hi")
        status, _answer, cors = self.call("messages", self.mine(), origin=OTHER)
        self.assertEqual((status, cors), (403, None))
        self.assertEqual(self.call("messages", self.mine(), origin=None)[0], 403)
        self.assertEqual(self.call("messages", self.mine(token="a guess"))[0], 403)
        other = self.call("start", {"name": "Ben", "email": "ben@example.com"})[1]
        # Ben's token doesn't open Asha's chat
        self.assertEqual(
            self.call(
                "messages",
                {"visitor": self.visitor["visitor"], "token": other["token"]},
            )[0],
            403,
        )
        self.assertEqual(self.call("messages", self.mine(), key="no-such-key")[0], 403)
        frappe.db.set_value(ACCOUNT, self.account.name, "enabled", 0)
        self.assertEqual(self.call("messages", self.mine())[0], 403)

    def test_after_30_days_the_browser_starts_a_new_chat(self):
        self.start()
        self.says("Hi")
        frappe.db.set_value(
            VISITOR,
            {"visitor_id": self.visitor["visitor"]},
            "expires_at",
            add_to_date(now_datetime(), minutes=-1),
        )
        status, answer, _cors = self.call("messages", self.mine())
        self.assertEqual(status, 403)
        self.assertEqual(answer["error"], website.FORGOTTEN)

    def test_each_visit_keeps_the_chat_for_another_30_days(self):
        self.start()
        self.shown()
        expires = frappe.db.get_value(
            VISITOR, {"visitor_id": self.visitor["visitor"]}, "expires_at"
        )
        self.assertGreater(expires, add_to_date(now_datetime(), days=29))


class TestWhatTheBubbleShows(WebsiteCase):
    def test_replies_show_and_a_note_never_does(self):
        self.start()
        self.says("Hi, do you implement ERPNext?")
        self.staff_replies("An internal note: check the CRM first", private=1)
        self.staff_replies("Yes, we do. How many users?")
        shown = self.shown()
        self.assertEqual(
            [(m["from"], m["text"]) for m in shown],
            [
                ("you", "Hi, do you implement ERPNext?"),
                ("us", "Yes, we do. How many users?"),
            ],
        )
        self.assertNotIn("internal note", json.dumps(shown))

    def test_without_the_receptionist_a_person_answers(self):
        # AI replies on, purposes off: never the ERP support chat (the owner, 17 Dec 2026)
        allow_ai_replies(self.account.name)
        self.start()
        self.says(
            "Hi, do you implement ERPNext?",
            answer=ai_chat_answer("We do! What do you need?"),
        )
        shown = self.shown()
        self.assertEqual(
            (shown[-1]["from"], shown[-1]["text"]),
            ("you", "Hi, do you implement ERPNext?"),
        )
        self.assertEqual(self.row().status, "Open")


class TestTheReceptionist(WebsiteCase, PurposesCase):
    """A Messages chat's only AI is the receptionist: on the website, its answer shows as the
    AI's."""

    def test_the_ai_answers_first_where_it_answers(self):
        self.settings(purposes_on=1)
        allow_ai_replies(self.account.name)
        self.start()
        ai = FakeAI(
            read=reading(self.sales, 92), answer=reply("We do! What do you need?")
        )
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            self.call("send", self.mine(text="Hi, do you implement ERPNext?"))
        self.assertIn("inbox_reply", ai.jobs())
        shown = self.shown()
        self.assertEqual(shown[-1]["from"], "ai")
        self.assertTrue(shown[-1]["text"].endswith("We do! What do you need?"))


def allow_ai_replies(account: str):
    settings = frappe.get_single("HD Chatwoot Settings")
    for row in settings.inboxes:
        if row.messaging_account == account:
            row.ai_replies = 1
    settings.save(ignore_permissions=True)


class TestFiles(WebsiteCase):
    def test_a_picture_and_a_pdf_are_kept_and_shown_with_links_that_expire(self):
        self.start()
        picture = make_image_bytes("PNG")
        self.assertEqual(self.sends_file("screen shot.png", picture)[0], 200)
        self.assertEqual(self.sends_file("quote.pdf", make_pdf(["Our quote"]))[0], 200)
        shown = self.shown()
        files = [f for m in shown for f in m["files"]]
        self.assertEqual([f["name"] for f in files], ["screen_shot.png", "quote.pdf"])
        self.assertEqual([f["picture"] for f in files], [True, False])
        token = files[0]["url"].split("t=", 1)[1]
        response = api.file(unquote(token))
        self.assertEqual((response.status_code, response.get_data()), (200, picture))
        self.assertEqual(response.mimetype, "image/png")
        # a changed or expired link opens nothing
        self.assertEqual(api.file(token[:-2] + "xx").status_code, 404)
        with patch(
            "helpdesk.integrations.meta.signing.now_seconds",
            return_value=int(now_datetime().timestamp())
            + website.FILE_LINK_SECONDS
            + 5,
        ):
            self.assertEqual(api.file(unquote(token)).status_code, 404)

    def test_only_pictures_and_pdfs_up_to_10_mb(self):
        self.start()
        for name, content in (
            ("tool.exe", b"MZ\x90\x00 not a picture"),
            ("page.html", b"<script>alert(1)</script>"),
            ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * website.MAX_FILE_BYTES),
        ):
            status, answer, _cors = self.sends_file(name, content)
            self.assertEqual(status, 400, (name, answer))
        self.assertFalse(
            frappe.db.exists(
                MESSAGE, {"conversation": (self.row() or frappe._dict()).name or "-"}
            )
        )

    def test_a_file_of_another_chat_is_never_copied(self):
        self.start()
        self.sends_file("mine.png", make_image_bytes("PNG"))
        upload = frappe.get_all(
            "File", filters={"attached_to_doctype": VISITOR}, pluck="name", limit=1
        )[0]
        other = frappe._dict(conversation=self.connect_other_chat())
        row = frappe._dict(source_url=f"{website.UPLOAD_PREFIX}{upload}")
        from helpdesk.chat_messages import MediaNotFetched

        with self.assertRaises(MediaNotFetched):
            website.fetch_upload(other, row, website.MAX_FILE_BYTES)

    def connect_other_chat(self):
        mine = self.visitor
        self.start()
        self.says("Hi from another visitor")
        name = self.row().name
        self.visitor = mine
        return name


class TestAbuse(WebsiteCase):
    def test_the_spam_trap_is_answered_and_nothing_kept(self):
        before = frappe.db.count(VISITOR)
        status, answer, _cors = self.call(
            "start", {"name": "Bot", "email": "bot@example.com", "trap": "http://spam"}
        )
        self.assertEqual((status, answer), (200, {"ok": True}))
        self.assertEqual(frappe.db.count(VISITOR), before)

    def test_too_many_messages_at_once_wait(self):
        self.start()
        calls, _seconds = website.LIMITS["send-visitor"]
        for i in range(calls):
            self.assertEqual(self.says(f"message {i}")[0], 200)
        status, answer, _cors = self.says("one too many")
        self.assertEqual(status, 429, answer)

    def test_a_message_is_at_most_4000_characters(self):
        self.start()
        self.assertEqual(self.says("x" * (website.MAX_TEXT + 1))[0], 400)


class TestMissedReplies(WebsiteCase):
    def reply_seen_at(self, minutes_ago_seen):
        self.start()
        self.says("Can you send me a quote?")
        self.staff_replies("Sure, here it is: 400 USD a month.")
        sent = frappe.db.get_value(
            MESSAGE,
            {"conversation": self.row().name, "direction": "Out"},
            "sent_at",
        )
        frappe.db.set_value(
            VISITOR,
            {"visitor_id": self.visitor["visitor"]},
            "last_seen",
            add_to_date(sent, minutes=minutes_ago_seen),
        )
        return sent

    def test_a_reply_unseen_for_two_minutes_is_emailed_once_with_a_link_back(self):
        sent = self.reply_seen_at(-1)
        with patch(SENDMAIL) as sendmail:
            website.email_missed_replies(now=add_to_date(sent, minutes=1))
            sendmail.assert_not_called()
            website.email_missed_replies(now=add_to_date(sent, minutes=3))
            website.email_missed_replies(now=add_to_date(sent, minutes=4))
        sendmail.assert_called_once()
        mail = sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], ["asha@example.com"])
        self.assertIn("Sure, here it is: 400 USD a month.", mail["message"])
        link = mail["message"].split("href='", 1)[1].split("'", 1)[0]
        self.assertTrue(link.startswith(f"{SITE}/pricing?tbo_chat="))
        # the link opens the chat in another browser, once; the old token stops working
        code = unquote(link.split("tbo_chat=", 1)[1].replace("&amp;", "&"))
        status, answer, _cors = self.call("resume", {"code": code})
        self.assertEqual(status, 200, answer)
        self.assertEqual(answer["visitor"], self.visitor["visitor"])
        self.assertEqual(self.call("messages", self.mine())[0], 403)
        self.visitor = answer
        self.assertEqual(
            self.shown()[-1]["text"].split("\n")[0],
            "Sure, here it is: 400 USD a month.",
        )
        self.assertEqual(self.call("resume", {"code": code})[0], 403)

    def test_a_reply_the_visitor_saw_is_not_emailed(self):
        sent = self.reply_seen_at(1)
        with patch(SENDMAIL) as sendmail:
            website.email_missed_replies(now=add_to_date(sent, minutes=5))
        sendmail.assert_not_called()


class TestTheTestPage(WebsiteCase):
    def test_system_managers_try_the_bubble_on_tbo_support(self):
        response = api.test_page(self.key)
        self.assertIn(website.script_line(self.key), response.get_data(as_text=True))
        agent = create_agent(f"website.agent.{self.cid}@example.com").name
        frappe.set_user(agent)
        self.addCleanup(frappe.set_user, "Administrator")
        with self.assertRaises(frappe.PermissionError):
            api.test_page(self.key)


class TestCleanUp(WebsiteCase):
    def test_uploads_and_long_forgotten_visitors_go(self):
        self.start()
        self.sends_file("mine.png", make_image_bytes("PNG"))
        later = add_to_date(now_datetime(), days=website.REMEMBER_DAYS * 2 + 1)
        website.clean_up(now=later)
        self.assertFalse(frappe.db.exists("File", {"attached_to_doctype": VISITOR}))
        self.assertFalse(
            frappe.db.exists(VISITOR, {"visitor_id": self.visitor["visitor"]})
        )
        # the chat and its copy of the file stay
        self.assertTrue(frappe.db.exists("File", {"attached_to_doctype": MESSAGE}))
