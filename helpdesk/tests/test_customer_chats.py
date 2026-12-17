"""Support → Customer chats (phase 32, steps 6 and 7): customers' ERP chats seen live, I'll answer,
replies, and files to the customer's chat."""

import base64
import json
import os
from unittest.mock import patch

import frappe
from frappe.cache_manager import clear_doctype_map

from helpdesk.api import customer_chats
from helpdesk.copilot import conversation, runs
from helpdesk.test_utils import make_agent, make_team, make_ticket
from helpdesk.tests.test_copilot_conversation import ChatCase

SETTINGS = "HD Chatwoot Settings"


def switch_customer_chats(on: int):
    frappe.db.set_single_value(SETTINGS, "customer_chats", on)
    frappe.clear_document_cache(SETTINGS, SETTINGS)


class CustomerChatsCase(ChatCase):
    def setUp(self):
        # registered first, so it runs after the rollback: the cached settings must not keep the
        # switch for the next test
        self.addCleanup(frappe.clear_document_cache, SETTINGS, SETTINGS)
        super().setUp()
        switch_customer_chats(1)
        # the audience of live updates is cached: never from another test
        frappe.cache().delete_value(customer_chats.AUDIENCE_KEY)
        self.addCleanup(frappe.cache().delete_value, customer_chats.AUDIENCE_KEY)

    def listed(self, view):
        return {
            r["name"]
            for r in customer_chats.get_customer_chats(view=view, limit=100)["data"]
        }

    def pushed_texts(self):
        return [
            (payload or {}).get("text")
            for method, payload in self.pushed
            if method == "post_message"
        ]


class TestTheList(CustomerChatsCase):
    def test_a_chat_shows_while_the_ai_talks(self):
        self.gathered()
        self.assertIn(self.chat, self.listed("ai"))
        self.assertIn(self.chat, self.listed("all"))
        row = next(
            r
            for r in customer_chats.get_customer_chats(view="all", limit=100)["data"]
            if r["name"] == self.chat
        )
        self.assertEqual((row["user"], row["customer"]), ("Ali Hassan", self.customer))
        self.assertEqual(row["state"], "AI talking")

    def test_a_customer_asking_for_a_person_waits_for_us(self):
        self.say(action="start")
        self.answers.append({"next": "handover", "text": "", "language": "en"})
        self.say(action="person")
        self.assertIn(self.chat, self.listed("waiting"))

    def test_only_the_people_who_work_tickets_see_them(self):
        outsider = make_agent("cc-outsider@example.com")
        frappe.set_user(outsider)
        with self.assertRaises(frappe.PermissionError):
            customer_chats.get_customer_chats(view="all")


class TestOneChat(CustomerChatsCase):
    def test_opening_shows_what_the_ai_gathered_and_where_the_user_was(self):
        self.gathered()
        opened = customer_chats.get_customer_chat(self.chat)
        self.assertIn(
            {"label": "Title", "value": "Sales Invoice won't submit"},
            opened["gathered"],
        )
        self.assertEqual(
            (opened["context"]["doctype"], opened["context"]["docname"]),
            ("Sales Invoice", "SINV-0042"),
        )
        texts = [m["text"] for m in opened["messages"] if m["from"] == "Customer"]
        self.assertIn("it won't submit, says margin error", texts)
        self.assertTrue(opened["can_take_over"])

    def test_the_roles_are_a_list_however_the_site_sent_them(self):
        # the TBO Support Client sends them as JSON text; the page joins a list
        self.gathered()
        roles = ["Accounts User", "Stock User"]
        for sent in (json.dumps(roles), roles, "Accounts User, Stock User"):
            with self.subTest(sent=sent):
                frappe.db.set_value(
                    "HDS Conversation",
                    self.chat,
                    "context",
                    json.dumps({"user_roles": sent}),
                )
                opened = customer_chats.get_customer_chat(self.chat)
                self.assertEqual(opened["context"]["roles"], roles)
        frappe.db.set_value("HDS Conversation", self.chat, "context", "{}")
        self.assertEqual(
            customer_chats.get_customer_chat(self.chat)["context"]["roles"], []
        )


class TestIllAnswer(CustomerChatsCase):
    def test_it_raises_a_ticket_without_copilot_and_the_customer_sees_the_person(self):
        self.gathered()
        answer = customer_chats.take_over(self.chat)
        doc = self.doc()
        self.assertEqual(doc.ticket, answer["ticket"])
        self.assertEqual(doc.state, "With a person")
        self.assertFalse(frappe.db.exists("HDS Copilot Run", {"ticket": doc.ticket}))
        self.assertIn(
            "Administrator",
            frappe.parse_json(frappe.db.get_value("HD Ticket", doc.ticket, "_assign")),
        )
        texts = self.pushed_texts()
        self.assertTrue(any("is raised" in (t or "") for t in texts), texts)
        self.assertTrue(any("joined the chat" in (t or "") for t in texts), texts)

    def test_a_reply_reaches_the_customers_chat(self):
        self.gathered()
        customer_chats.send_reply(self.chat, "We are checking the margin rule now.")
        self.assertIn("We are checking the margin rule now.", self.pushed_texts())
        self.assertEqual(self.doc().state, "With a person")
        self.assertTrue(
            frappe.db.exists(
                "Communication",
                {
                    "reference_doctype": "HD Ticket",
                    "reference_name": self.doc().ticket,
                    "sent_or_received": "Sent",
                },
            )
        )

    def test_taking_over_a_raised_ticket_stops_copilots_run(self):
        frappe.db.set_value("HD Customer", self.customer, "custom_copilot_enabled", 1)
        with patch("helpdesk.copilot.assistant.send"):
            self.gathered()
            ticket = self.say(action="raise")["ticket"]
            run = runs.active_run(ticket)
            self.assertTrue(run)

            customer_chats.take_over(self.chat)

        self.assertEqual(
            frappe.db.get_value("HDS Copilot Run", run.name, "state"), "Cancelled"
        )
        self.assertEqual(self.doc().state, "With a person")
        # taken, not waiting: the chat leaves the waiting list
        self.assertNotIn(self.chat, self.listed("waiting"))

    def test_an_ai_turn_that_started_before_a_takeover_writes_nothing(self):
        self.say(action="start")
        chat = self.chat

        def taken_while_thinking(*args, **kwargs):
            # a person presses I'll answer while the model is still thinking
            frappe.db.set_value(
                conversation.CONVERSATION, chat, "state", "With a person"
            )
            return {
                "response": {
                    "fields": {"title": "Invoice", "actual": "It fails"},
                    "next": "summary",
                    "text": "Here is what I have.",
                    "language": "en",
                },
                "cost": 0.001,
            }

        with patch("helpdesk.ai_engine.call_haiku", side_effect=taken_while_thinking):
            self.say("it won't submit")

        self.assertEqual(self.doc().state, "With a person")
        self.assertFalse(
            frappe.db.exists(
                conversation.MESSAGE, {"conversation": chat, "kind": "Summary"}
            )
        )

    def test_a_closed_chat_is_not_taken_over(self):
        self.gathered()
        self.doc().db_set("state", "Closed")
        with self.assertRaises(frappe.ValidationError):
            customer_chats.take_over(self.chat)


class TestUnreadableFile(CustomerChatsCase):
    def test_a_file_that_cant_be_read_leaves_the_message_for_the_resend(self):
        self.gathered()
        doc = self.doc()
        message = frappe.get_last_doc(
            conversation.MESSAGE, filters={"conversation": doc.name}
        )
        message.db_set("delivered", 0)
        with patch.object(
            conversation, "_files_to_send", side_effect=OSError("the file is gone")
        ), patch.object(conversation.client_api, "hub_api") as hub, patch.object(
            frappe, "log_error"
        ):
            self.assertFalse(conversation._deliver(doc, message))
        hub.assert_not_called()
        self.assertEqual(
            frappe.db.get_value(conversation.MESSAGE, message.name, "delivered"), 0
        )

    def test_the_resend_goes_on_past_a_file_it_cant_read(self):
        from helpdesk.copilot import delivery

        self.gathered()
        doc = self.doc()
        older = conversation._record(doc, "Agent", "Text", "Here is the file")
        newer = conversation._record(doc, "Agent", "Text", "And a line after it")

        def files_of(conn, message):
            if message.name == older.name:
                raise OSError("the file is gone")
            return []

        self.pushed.clear()
        with patch.object(conversation, "_files_to_send", side_effect=files_of), patch(
            "helpdesk.ticket_puller._log_once"
        ) as logged:
            delivery.resend_undelivered(
                now=frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=5)
            )
        sent = [p["hub_ref"] for method, p in self.pushed if method == "post_message"]
        # the site isn't down: the newer message still goes, the older one waits
        self.assertIn(newer.name, sent)
        self.assertNotIn(older.name, sent)
        self.assertEqual(
            frappe.db.get_value(conversation.MESSAGE, older.name, "delivered"), 0
        )
        self.assertEqual(
            frappe.db.get_value(conversation.MESSAGE, newer.name, "delivered"), 1
        )
        titles = [c.args[0] for c in logged.call_args_list]
        self.assertEqual(
            titles, [f"Copilot chat message's file could not be read: {older.name}"]
        )


class TestOtherOpenTickets(CustomerChatsCase):
    def setUp(self):
        # after the rollback: the team's assignment rule must leave Frappe's cached rule list too,
        # or the next module's tickets look for a rule that is gone
        self.addCleanup(clear_doctype_map, "Assignment Rule", "HD Ticket")
        super().setUp()

    def test_only_tickets_the_person_may_read_are_listed(self):
        viewer = make_agent("cc-viewer@example.com")
        other = make_agent("cc-other-team@example.com")
        team = make_team("Customer Chats Other Team", members=[other])
        hidden = make_ticket("Another team's ticket", customer=self.customer)
        frappe.db.set_value("HD Ticket", hidden.name, "agent_group", team.name)
        shown = make_ticket("A ticket for anyone", customer=self.customer)
        frappe.db.set_single_value(
            "HD Settings",
            {
                "restrict_tickets_by_agent_group": 1,
                "do_not_restrict_tickets_without_an_agent_group": 1,
            },
        )
        self.addCleanup(
            frappe.db.set_single_value,
            "HD Settings",
            "restrict_tickets_by_agent_group",
            0,
        )
        frappe.set_user(viewer)

        listed = {t["name"] for t in customer_chats._open_tickets(self.customer, None)}

        self.assertIn(str(shown.name), listed)
        self.assertNotIn(str(hidden.name), listed)


class TestLiveUpdates(CustomerChatsCase):
    def test_each_message_goes_only_to_the_people_who_may_see_it(self):
        with patch.object(
            customer_chats, "audience", return_value=["a@example.com", "b@example.com"]
        ), patch("helpdesk.api.customer_chats.frappe.publish_realtime") as published:
            self.say(action="start")
        ours = [
            c for c in published.call_args_list if c.args[0] == customer_chats.EVENT
        ]
        self.assertTrue(ours)
        self.assertEqual(
            {c.kwargs.get("user") for c in ours}, {"a@example.com", "b@example.com"}
        )
        for c in ours:
            self.assertNotIn("text", c.args[1])

    def test_the_tbo_chat_mirror_sends_nothing(self):
        doc = frappe.get_doc(
            {"doctype": conversation.CONVERSATION, "channel": "TBO Chat"}
        ).insert(ignore_permissions=True)
        with patch("helpdesk.api.customer_chats.frappe.publish_realtime") as published:
            conversation._record(doc, "Customer", "Text", "hi")
        self.assertFalse(
            [c for c in published.call_args_list if c.args[0] == customer_chats.EVENT]
        )


class TestTheSwitch(CustomerChatsCase):
    """HD Chatwoot Settings → Customer chats in Support, off by default."""

    def test_off_closes_every_call_the_menu_and_the_count(self):
        from helpdesk.api.auth import get_user
        from helpdesk.api.sidebar import get_nav_counts

        self.say(action="start")
        self.answers.append({"next": "handover", "text": "", "language": "en"})
        self.say(action="person")
        self.assertEqual(get_nav_counts()["customer_chats"], 1)
        switch_customer_chats(0)
        for call in (
            lambda: customer_chats.get_customer_chats(view="all"),
            lambda: customer_chats.get_customer_chat(self.chat),
            lambda: customer_chats.take_over(self.chat),
            lambda: customer_chats.send_reply(self.chat, "Hello"),
        ):
            with self.subTest(call=call), self.assertRaises(frappe.PermissionError):
                call()
        self.assertFalse(get_user()["can_use_customer_chats"])
        self.assertEqual(get_nav_counts()["customer_chats"], 0)
        # the chat itself goes on: the AI still answers and keeps the messages
        self.assertEqual(self.doc().state, "Before a person")

    def test_off_sends_no_live_updates(self):
        switch_customer_chats(0)
        with patch.object(
            customer_chats, "audience", return_value=["a@example.com"]
        ), patch("helpdesk.api.customer_chats.frappe.publish_realtime") as published:
            self.say(action="start")
        self.assertFalse(
            [c for c in published.call_args_list if c.args[0] == customer_chats.EVENT]
        )

    def test_on_opens_them_to_the_people_who_work_tickets_only(self):
        from helpdesk.api.auth import get_user

        self.assertTrue(get_user()["can_use_customer_chats"])
        outsider = make_agent("cc-switch-outsider@example.com")
        frappe.set_user(outsider)
        self.assertFalse(get_user()["can_use_customer_chats"])


PNG = b"\x89PNG\r\n\x1a\n a screenshot"


def a_pdf() -> bytes:
    """A real one-page PDF: Frappe reads a PDF's content when it is saved."""
    from io import BytesIO

    from pypdf import PdfWriter

    writer, out = PdfWriter(), BytesIO()
    writer.add_blank_page(width=72, height=72)
    writer.write(out)
    return out.getvalue()


PDF = a_pdf()


class TestFilesToTheChat(CustomerChatsCase):
    """Step 7: pictures and PDFs from the reply box reach a site whose app takes them (`chat_files`)."""

    def setUp(self):
        super().setUp()
        self.gathered()

    def upload(self, name="screen.png", content=PNG, owner=None):
        file = frappe.get_doc(
            {"doctype": "File", "file_name": name, "is_private": 1, "content": content}
        ).insert(ignore_permissions=True)
        if owner:
            file.db_set("owner", owner)
        path = file.get_full_path()
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return file

    def site_takes_files(self, takes=True):
        caps = ["hub_api_v1", "chat_v1", *(["chat_files"] if takes else [])]
        frappe.db.set_value(
            "HDS Support Connection",
            self.connection,
            "client_capabilities",
            json.dumps(caps),
        )

    def posted(self):
        return [payload for method, payload in self.pushed if method == "post_message"]

    def on_ticket(self):
        return set(
            frappe.get_all(
                "File",
                filters={
                    "attached_to_doctype": "HD Ticket",
                    "attached_to_name": str(self.doc().ticket),
                },
                pluck="file_url",
            )
        )

    def our_messages(self):
        return frappe.get_all(
            conversation.MESSAGE,
            filters={
                "conversation": self.chat,
                "direction": "Agent",
                "files": ["is", "set"],
            },
            fields=["name", "text", "files", "delivered"],
        )

    def test_a_picture_and_a_pdf_reach_a_site_that_takes_files(self):
        self.site_takes_files()
        picture, steps = self.upload(), self.upload("steps.pdf", PDF)
        answer = customer_chats.send_reply(
            self.chat, "Here is the fix", files=[picture.file_url, steps.file_url]
        )
        self.assertTrue(answer["files_sent"])
        self.assertNotIn("note", answer)
        sent = self.posted()[-1]
        self.assertEqual(sent["text"], "Here is the fix")
        self.assertEqual(
            [(f["file_name"], base64.b64decode(f["content"])) for f in sent["files"]],
            [("screen.png", PNG), ("steps.pdf", PDF)],
        )
        # kept on the ticket, as the ticket page's attachments, and on the chat's message
        self.assertEqual(self.on_ticket(), {picture.file_url, steps.file_url})
        [kept] = self.our_messages()
        self.assertTrue(kept.delivered)
        self.assertEqual(
            [f["file_url"] for f in json.loads(kept.files)],
            [picture.file_url, steps.file_url],
        )
        opened = customer_chats.get_customer_chat(self.chat)
        self.assertTrue(opened["can_send_files"])
        shown = next(m for m in opened["messages"] if m["name"] == kept.name)
        self.assertEqual(
            [(f["type"], f["url"]) for f in shown["files"]],
            [("Image", picture.file_url), ("PDF", steps.file_url)],
        )

    def test_a_site_without_the_update_gets_the_text_and_the_person_a_note(self):
        self.site_takes_files(False)
        picture = self.upload()
        answer = customer_chats.send_reply(
            self.chat, "See the picture", files=[picture.file_url]
        )
        self.assertFalse(answer["files_sent"])
        self.assertIn(
            "can't receive files yet; update the TBO Support Client app",
            answer["note"],
        )
        sent = self.posted()[-1]
        self.assertEqual(sent["text"], "See the picture")
        self.assertNotIn("files", sent)
        self.assertEqual(self.on_ticket(), {picture.file_url})  # never dropped
        self.assertEqual(self.our_messages(), [])
        self.assertFalse(customer_chats.get_customer_chat(self.chat)["can_send_files"])

    def test_files_alone_to_a_site_without_the_update_send_nothing_and_say_so(self):
        self.site_takes_files(False)
        customer_chats.take_over(self.chat)
        before = len(self.posted())
        picture = self.upload()
        answer = customer_chats.send_reply(self.chat, "", files=[picture.file_url])
        self.assertEqual(len(self.posted()), before)
        self.assertIn("Nothing went to the chat", answer["note"])
        self.assertEqual(self.on_ticket(), {picture.file_url})

    def test_files_alone_reach_a_site_that_takes_them(self):
        self.site_takes_files()
        picture = self.upload()
        answer = customer_chats.send_reply(self.chat, "", files=[picture.file_url])
        self.assertTrue(answer["files_sent"])
        sent = self.posted()[-1]
        self.assertEqual((sent["text"], len(sent["files"])), ("", 1))

    def test_only_ones_own_fresh_pictures_and_pdfs_within_the_limits_go(self):
        self.site_takes_files()
        other = make_agent("cc-files-other@example.com")
        refused = {
            "someone else's": [self.upload(owner=other).file_url],
            "not a picture": [self.upload("notes.txt", b"plain words").file_url],
            "an svg": [self.upload("logo.svg", b"<svg></svg>").file_url],
            "a png that is not one": [
                self.upload("fake.png", b"MZ not a png").file_url
            ],
            # (a PDF that is not one never uploads: Frappe reads every PDF it saves)
            "unknown": ["/private/files/nowhere.png"],
        }
        for reason, files in refused.items():
            with self.subTest(reason), self.assertRaises(frappe.ValidationError):
                customer_chats.send_reply(self.chat, "x", files=files)
        # different contents: Frappe keeps one file for the same content
        two = [self.upload().file_url, self.upload("b.png", PNG + b"2").file_url]
        with patch.object(conversation, "MAX_CHAT_FILES", 1), self.assertRaises(
            frappe.ValidationError
        ):
            customer_chats.send_reply(self.chat, "x", files=two)
        with patch.object(conversation, "MAX_CHAT_FILE_MB", 0), self.assertRaises(
            frappe.ValidationError
        ):
            customer_chats.send_reply(self.chat, "x", files=two[:1])
        with patch.object(conversation, "MAX_CHAT_TOTAL_MB", 0), self.assertRaises(
            frappe.ValidationError
        ):
            customer_chats.send_reply(self.chat, "x", files=two[:1])
        # nothing went, and nobody took the chat over
        self.assertEqual(self.posted(), [])
        self.assertNotEqual(self.doc().state, "With a person")

    def test_a_reply_not_delivered_goes_again_with_its_files(self):
        self.site_takes_files()
        customer_chats.take_over(self.chat)
        picture = self.upload()
        with patch(
            "helpdesk.client_api.hub_api", side_effect=RuntimeError("down")
        ), patch("helpdesk.copilot.conversation.frappe.log_error") as logged:
            customer_chats.send_reply(self.chat, "", files=[picture.file_url])
        logged.assert_called_once()  # (an Error Log outlives the test's rollback)
        [kept] = self.our_messages()
        self.assertFalse(kept.delivered)
        delivered = conversation._deliver(
            self.doc(), frappe.get_doc(conversation.MESSAGE, kept.name), quiet=True
        )
        self.assertTrue(delivered)
        sent = self.posted()[-1]
        self.assertEqual(sent["hub_ref"], kept.name)
        self.assertEqual(base64.b64decode(sent["files"][0]["content"]), PNG)

    def test_our_files_are_not_the_customers_attachments(self):
        self.site_takes_files()
        customer_chats.send_reply(self.chat, "x", files=[self.upload().file_url])
        self.assertEqual(conversation._files(self.doc()), [])

    def test_files_handed_over_for_one_ticket_never_go_with_another(self):
        self.site_takes_files()
        customer_chats.take_over(self.chat)
        frappe.flags[conversation.REPLY_FILES_FLAG] = {
            "ticket": "another",
            "files": [conversation.chat_file(self.upload(), PNG)],
        }
        self.addCleanup(frappe.flags.pop, conversation.REPLY_FILES_FLAG, None)
        ticket = frappe.get_doc("HD Ticket", self.doc().ticket)
        ticket.reply_via_agent(message="<p>From the ticket page</p>")
        sent = self.posted()[-1]
        self.assertEqual(sent["text"], "From the ticket page")
        self.assertNotIn("files", sent)
        self.assertIsNone(frappe.flags.get(conversation.REPLY_FILES_FLAG))

    def test_what_a_customers_chat_takes(self):
        kinds = {
            ("a.PNG", PNG): "Image",
            ("a.jpg", b"\xff\xd8\xff\xe0 jpeg"): "Image",
            ("a.gif", b"GIF89a gif"): "Image",
            ("a.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 "): "Image",
            ("a.pdf", PDF): "PDF",
            ("a.svg", b"<svg/>"): None,
            ("a.html", b"<html>"): None,
            ("a.png", PDF): None,
            ("a", PNG): None,
        }
        for (name, content), kind in kinds.items():
            with self.subTest(name):
                self.assertEqual(conversation.chat_file_type(name, content), kind)
