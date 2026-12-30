import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import frappe
from frappe.cache_manager import clear_doctype_map
from frappe.utils import get_datetime

from helpdesk import chat_messages, chatwoot_bridge
from helpdesk.test_utils import (
    ai_chat_answer,
    create_customer,
    create_user,
    enable_chatwoot_bridge,
    make_agent,
    make_chat_conversation,
    make_chatwoot_payload,
    make_hd_leave,
    make_team,
    make_ticket,
    send_chat_event,
    set_customer_people,
)
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED, ChatwootCase

MESSAGE = "HD Chat Message"
DOWNLOAD = "helpdesk.chat_messages.requests.get"


def kept(message_id):
    return frappe.get_doc(MESSAGE, {"chatwoot_message_id": message_id})


def last_kept(conversation: str):
    """The conversation's latest message: what TBO Support just sent (its number is the newest)."""
    return frappe.get_last_doc(
        MESSAGE,
        filters={"conversation": conversation},
        order_by="chatwoot_message_id desc",
    )


def epoch(moment: datetime) -> int:
    return int(moment.replace(tzinfo=timezone.utc).timestamp())


class FakeDownload:
    """Stands in for requests.get(stream=True) as a context manager."""

    def __init__(
        self,
        data: bytes = b"\x89PNG fake",
        length: int | None = None,
        redirects: dict | None = None,
    ):
        self.data = data
        self.length = length
        self.redirects = redirects or {}  # url -> where it redirects to
        self.urls = []

    def __call__(self, url, stream=True, timeout=None, allow_redirects=True):
        self.urls.append(url)
        response = MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        response.is_redirect = url in self.redirects
        if response.is_redirect:
            response.headers = {"Location": self.redirects[url]}
            return response
        response.headers = {
            "Content-Length": str(
                len(self.data) if self.length is None else self.length
            )
        }
        response.iter_content.return_value = [self.data]
        response.raise_for_status.return_value = None
        return response


class MessagesCase(ChatwootCase):
    def setUp(self):
        # registered first, so they run after the rollback: the cached settings must not keep this
        # test's switches for the next test
        self.addCleanup(
            frappe.clear_document_cache, "HD Chatwoot Settings", "HD Chatwoot Settings"
        )
        super().setUp()
        enable_chatwoot_bridge(messages_section=1, max_file_mb=1)

    def send(self, **overrides):
        overrides.setdefault("conversation_id", self.cid)
        overrides.setdefault("message_id", self.mid)
        payload = make_chatwoot_payload("message_created", **overrides)
        for key in ("created_at", "content_attributes", "status"):
            if f"msg_{key}" in overrides:
                payload[key] = overrides[f"msg_{key}"]
        return send_chat_event(payload)

    def receipt(self, status, message_id=None, error=None):
        payload = make_chatwoot_payload(
            "message_updated",
            conversation_id=self.cid,
            message_id=message_id or self.mid,
            message_type="outgoing",
            sender_type="user",
        )
        payload["status"] = status
        if error:
            payload["content_attributes"] = {"external_error": error}
        return send_chat_event(payload)


class TestOffByDefault(ChatwootCase):
    def test_without_the_switch_nothing_is_kept_and_agents_messages_are_ignored(self):
        answer = self.message(message_type="outgoing", sender_type="user")
        self.assertEqual(
            frappe.db.get_value("HD Chatwoot Event", answer["queued"], "status"),
            "Ignored",
        )
        self.assertFalse(frappe.db.exists(MESSAGE, {"chatwoot_message_id": self.mid}))


class TestKeepingMessages(MessagesCase):
    def test_a_customers_message_without_a_sender_type_is_the_customers(self):
        # Chatwoot's webhook left "type" out of a contact's sender (demo-tbo, 4 Dec 2026): a
        # delivery without it is still the customer's
        payload = make_chatwoot_payload(
            "message_created",
            conversation_id=self.cid,
            message_id=self.mid,
            content="Job vacancy?",
            channel="Channel::Whatsapp",
        )
        del payload["sender"]["type"]
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            send_chat_event(payload)
        message = kept(self.mid)
        self.assertEqual((message.direction, message.sender_type), ("In", "Customer"))
        self.assertEqual(self.row().waiting_on, "Us")

    def test_the_patch_gives_customers_back_their_messages(self):
        from helpdesk.patches.v16_0_3 import chat_customer_messages_not_staff

        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            self.send(content="Hi")
            self.send(
                message_id=self.mid + 1,
                message_type="outgoing",
                sender_type="user",
                content="Hello",
            )
        frappe.db.set_value(MESSAGE, kept(self.mid).name, "sender_type", "Staff")
        chat_customer_messages_not_staff.execute()
        chat_customer_messages_not_staff.execute()  # again: nothing changes
        self.assertEqual(kept(self.mid).sender_type, "Customer")
        self.assertEqual(kept(self.mid + 1).sender_type, "Staff")  # ours stay ours

    def test_a_customers_whatsapp_message_is_kept_and_opens_the_window(self):
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            self.send(content="Hi, do you do ERPNext?", channel="Channel::Whatsapp")
        message = kept(self.mid)
        self.assertEqual(
            (message.direction, message.sender_type, message.kind, message.content),
            ("In", "Customer", "Text", "Hi, do you do ERPNext?"),
        )
        row = self.row()
        self.assertEqual(message.conversation, row.name)
        self.assertEqual((row.waiting_on, row.unread), ("Us", 1))
        self.assertEqual(row.last_message, "Hi, do you do ERPNext?")
        self.assertEqual(
            get_datetime(row.window_closes_at),
            get_datetime(message.sent_at) + timedelta(hours=24),
        )

    def test_the_website_chat_has_no_reply_window(self):
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            self.send(channel="Channel::WebWidget")
        self.assertIsNone(self.row().window_closes_at)

    def test_a_reply_typed_in_chatwoot_is_kept_as_the_staff_member_who_typed_it(self):
        user = create_user(f"agent-{self.cid}@example.com")
        payload = make_chatwoot_payload(
            "message_created",
            conversation_id=self.cid,
            message_id=self.mid,
            message_type="outgoing",
            sender_type="user",
            content="Yes, we do.",
        )
        payload["sender"]["email"] = user.name
        send_chat_event(payload)
        message = kept(self.mid)
        self.assertEqual(
            (message.direction, message.sender_type, message.author),
            ("Out", "Staff", user.name),
        )
        self.assertEqual(self.row().waiting_on, "Customer")
        # an agent's message never renames the contact
        self.assertEqual(self.row().contact_name, "Anita Rao")

    def test_the_ais_reply_and_private_notes(self):
        self.send(message_type="outgoing", sender_type="agent_bot", content="Hello!")
        self.send(
            message_id=self.mid + 1,
            message_type="outgoing",
            sender_type="user",
            private=True,
            content="VIP customer",
        )
        self.assertEqual(kept(self.mid).sender_type, "AI")
        note = kept(self.mid + 1)
        self.assertEqual(note.kind, "Note")
        # a note is for staff: it is not the conversation's last message
        self.assertEqual(self.row().last_message, "Hello!")

    def test_both_webhooks_delivering_the_same_message_keep_one_row(self):
        self.send(message_type="outgoing", sender_type="agent_bot")
        self.send(message_type="outgoing", sender_type="agent_bot")
        self.assertEqual(frappe.db.count(MESSAGE, {"chatwoot_message_id": self.mid}), 1)

    def test_an_older_message_arriving_late_does_not_change_the_last_message(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.send(
            message_type="outgoing",
            sender_type="agent_bot",
            content="newer",
            msg_created_at=epoch(now),
        )
        self.send(
            message_id=self.mid + 1,
            message_type="outgoing",
            sender_type="agent_bot",
            content="older",
            msg_created_at=epoch(now - timedelta(minutes=5)),
        )
        self.assertEqual(self.row().last_message, "newer")
        self.assertEqual(
            get_datetime(kept(self.mid + 1).sent_at) + timedelta(minutes=5),
            get_datetime(kept(self.mid).sent_at),
        )


class TestTheReplyWindow(MessagesCase):
    def test_the_customers_message_after_a_newer_reply_still_opens_the_window(self):
        # the AI's reply webhook came first: its preview stays, the customer's message counts
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            self.send(
                message_type="outgoing",
                sender_type="agent_bot",
                content="The AI's answer",
                msg_created_at=epoch(now),
                channel="Channel::Whatsapp",
            )
            self.send(
                message_id=self.mid + 1,
                content="My question",
                msg_created_at=epoch(now - timedelta(seconds=30)),
                channel="Channel::Whatsapp",
            )
        row = self.row()
        self.assertEqual(row.last_message, "The AI's answer")
        self.assertEqual(row.unread, 1)
        self.assertEqual(
            get_datetime(row.window_closes_at),
            get_datetime(kept(self.mid + 1).sent_at) + timedelta(hours=24),
        )

    def test_a_message_without_its_time_doesnt_hold_back_a_known_one(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            # Chatwoot gave no time: shown at the time it was kept, the window stays shut
            self.send(
                content="No time on this one",
                msg_created_at=None,
                channel="Channel::Whatsapp",
            )
            self.assertIsNone(self.row().window_closes_at)
            # a message sent a moment earlier, with its time, reaches us after it
            self.send(
                message_id=self.mid + 1,
                content="Sent a moment before",
                msg_created_at=epoch(now - timedelta(seconds=30)),
                channel="Channel::Whatsapp",
            )
        self.assertEqual(
            get_datetime(self.row().window_closes_at),
            get_datetime(kept(self.mid + 1).sent_at) + timedelta(hours=24),
        )


class TestDelivery(MessagesCase):
    def setUp(self):
        super().setUp()
        self.send(message_type="outgoing", sender_type="user", content="Our offer")

    def test_delivery_moves_forward_only(self):
        self.receipt("delivered")
        self.receipt("read")
        self.receipt("delivered")
        self.assertEqual(kept(self.mid).status, "Read")

    def test_a_failed_message_says_why(self):
        self.receipt("failed", error="Re-engagement message: more than 24 hours passed")
        message = kept(self.mid)
        self.assertEqual(message.status, "Failed")
        self.assertIn("24 hours", message.error)


class TestRepliesFromTBOSupport(MessagesCase):
    def test_a_ticket_reply_keeps_the_person_who_sent_it(self):
        user = create_user(f"agent-{self.cid}@example.com")
        ticket = make_ticket(subject="Chat ticket")
        make_chat_conversation(self.cid, hd_ticket=ticket.name, status="Open")
        conversation = chatwoot_bridge.ChatConversation.for_ticket(ticket.name)
        self.assertTrue(
            conversation.post_agent_reply("<p>We will call you.</p>", author=user.name)
        )
        message = last_kept(conversation.row.name)
        posted_id = message.chatwoot_message_id
        self.assertEqual((message.sender_type, message.author), ("Staff", user.name))
        self.assertEqual(message.hd_ticket, ticket.name)
        # the channel's echo of the same message (Messenger and Instagram send one) keeps the
        # person and fills the text
        payload = make_chatwoot_payload(
            "message_created",
            conversation_id=self.cid,
            message_id=posted_id,
            message_type="outgoing",
            sender_type="user",
            content="We will call you.",
        )
        send_chat_event(payload)
        message.reload()
        self.assertEqual(
            (message.author, message.content), (user.name, "We will call you.")
        )

    def test_copilots_stage_lines_are_the_systems(self):
        ticket = make_ticket(subject="Chat ticket")
        make_chat_conversation(self.cid, hd_ticket=ticket.name, status="Open")
        conversation = chatwoot_bridge.ChatConversation.for_ticket(ticket.name)
        conversation.post_agent_reply("Working on it", sender_type="System")
        self.assertEqual(last_kept(conversation.row.name).sender_type, "System")


class TestFiles(MessagesCase):
    def picture(self, url=None, file_type="image"):
        return {
            "id": 1,
            "file_type": file_type,
            # a customer's file on Meta's servers (Messenger, Instagram)
            "data_url": url
            or "https://cdn.fbsbx.com/v/t59.2708-21/x/receipt.png?_nc=1",
        }

    def test_a_picture_is_copied_privately(self):
        download = FakeDownload()
        with patch(DOWNLOAD, download), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(content="", attachments=[self.picture()])
        row = kept(self.mid).files[0]
        self.assertEqual(row.file_type, "Image")
        self.assertTrue(row.file)
        self.assertEqual(row.file_name, "receipt.png")
        saved = frappe.get_doc("File", {"file_url": row.file})
        path = saved.get_full_path()
        # the copy on disk outlives the rolled-back test: remove it
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        self.assertEqual(saved.is_private, 1)
        self.assertEqual(self.row().last_message, "[Image]")

    def test_a_file_over_the_limit_keeps_only_a_note(self):
        with patch(DOWNLOAD, FakeDownload(length=5 * 1024 * 1024)), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(attachments=[self.picture()])
        row = kept(self.mid).files[0]
        self.assertFalse(row.file)
        self.assertIn("bigger than 1 MB", row.note)

    def test_a_file_from_elsewhere_is_never_fetched(self):
        download = FakeDownload()
        with patch(DOWNLOAD, download), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(
                attachments=[
                    self.picture(url="http://169.254.169.254/latest/meta-data")
                ]
            )
        self.assertEqual(download.urls, [])
        self.assertIn("isn't on Meta's servers", kept(self.mid).files[0].note)

    def test_a_redirect_is_followed_only_within_metas_servers(self):
        start = "https://cdn.fbsbx.com/v/t59.2708-21/x/receipt.png?_nc=1"
        same_host = "https://scontent.xx.fbcdn.net/v/t59.2708-21/y/receipt.png"
        download = FakeDownload(redirects={start: same_host})
        with patch(DOWNLOAD, download), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(attachments=[self.picture(url=start)])
        self.assertEqual(download.urls, [start, same_host])
        row = kept(self.mid).files[0]
        self.assertTrue(row.file)
        path = frappe.get_doc("File", {"file_url": row.file}).get_full_path()
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))

    def test_a_redirect_away_from_meta_is_refused(self):
        start = "https://cdn.fbsbx.com/v/t59.2708-21/x/receipt.png?_nc=1"
        elsewhere = "https://files.example.net/bucket/receipt.png"
        download = FakeDownload(redirects={start: elsewhere})
        with patch(DOWNLOAD, download), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(attachments=[self.picture(url=start)])
        self.assertEqual(download.urls, [start])
        self.assertIn("isn't allowed to come from", kept(self.mid).files[0].note)

    def test_our_own_upload_fills_the_webhooks_row_once(self):
        # the webhook's copy came first, its file not copied (too big): the upload fills its row
        with patch(DOWNLOAD, FakeDownload(length=5 * 1024 * 1024)), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(
                message_type="outgoing",
                sender_type="user",
                content="",
                attachments=[self.picture()],
            )
        name = kept(self.mid).name
        ours = {
            "file_type": "Image",
            "file": "/private/files/our-upload.png",
            "file_name": "our-upload.png",
            "size": 10,
        }
        chat_messages.merge_files(name, [ours])
        chat_messages.merge_files(name, [ours])
        files = frappe.get_doc(MESSAGE, name).files
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].file, "/private/files/our-upload.png")
        self.assertTrue(files[0].source_url)  # what the webhook said is kept

    def test_our_own_upload_is_added_when_the_webhooks_copy_had_none(self):
        with patch(chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False):
            self.send(message_type="outgoing", sender_type="user", content="See this")
        name = kept(self.mid).name
        chat_messages.merge_files(
            name,
            [
                {
                    "file_type": "File",
                    "file": "/private/files/quote.pdf",
                    "file_name": "quote.pdf",
                    "size": 20,
                }
            ],
        )
        files = frappe.get_doc(MESSAGE, name).files
        self.assertEqual([f.file_name for f in files], ["quote.pdf"])

    def test_a_story_mention_keeps_no_media(self):
        download = FakeDownload()
        with patch(DOWNLOAD, download), patch(
            chatwoot_bridge.__name__ + ".is_ai_configured", return_value=False
        ):
            self.send(
                channel="Channel::Instagram",
                attachments=[self.picture(file_type="story_mention")],
            )
        row = kept(self.mid).files[0]
        self.assertEqual((row.file_type, row.source_url or ""), ("Story", ""))
        self.assertFalse(row.file)
        self.assertEqual(download.urls, [])


class TestReading(MessagesCase):
    def test_created_at_in_both_forms(self):
        moment = datetime(2026, 11, 28, 6, 30, tzinfo=timezone.utc)
        from_epoch = chat_messages.sent_at({"created_at": int(moment.timestamp())})
        from_iso = chat_messages.sent_at({"created_at": "2026-11-28T06:30:00.000Z"})
        self.assertEqual(from_epoch, from_iso)
        self.assertIsNone(from_epoch.tzinfo)


class TicketsCase(MessagesCase):
    """Step 2: every Meta conversation has a ticket in the Messages section."""

    def setUp(self):
        # after the rollback: the team's assignment rule must leave Frappe's cached rule list too
        self.addCleanup(clear_doctype_map, "Assignment Rule", "HD Ticket")
        super().setUp()
        # the customer chat's per-minute limit (Redis) must not hand these chats over
        from helpdesk.copilot import conversation

        frappe.cache().delete_keys(conversation.RATE_KEY)
        self.addCleanup(frappe.cache().delete_keys, conversation.RATE_KEY)
        self.team = make_team(f"Front desk {self.cid}").name
        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            reopen_hours=24,
        )

    def customer_says(self, text, answer=None, **overrides):
        overrides.setdefault("channel", "Channel::Whatsapp")
        return self.ask_ai(
            answer or ai_chat_answer("We do! What do you need?"),
            content=text,
            **overrides,
        )

    def ticket(self):
        return frappe.get_doc("HD Ticket", self.row().hd_ticket)


class TestMessagesTickets(TicketsCase):
    def test_the_first_message_opens_a_messages_ticket_for_the_front_desk(self):
        ai = self.customer_says("Hi, do you do ERPNext?")
        ticket = self.ticket()
        self.assertEqual(
            (ticket.custom_section, ticket.custom_came_in_by, ticket.agent_group),
            ("Messages", "WhatsApp", self.team),
        )
        self.assertEqual(ticket.subject, "Hi, do you do ERPNext?")
        self.assertEqual(kept(self.mid).hd_ticket, ticket.name)
        # purposes off: a person answers, never the ERP support chat (the owner, 17 Dec 2026)
        self.assert_a_person_has_it(ai)

    def test_more_messages_stay_on_the_same_ticket(self):
        self.customer_says("Hi")
        first = self.row().hd_ticket
        ai = self.customer_says("We need payroll", message_id=self.mid + 1)
        self.assertEqual(self.row().hd_ticket, first)
        self.assertEqual(kept(self.mid + 1).hd_ticket, first)
        self.assert_a_person_has_it(ai)

    def test_without_the_tickets_a_person_answers_too(self):
        enable_chatwoot_bridge(ticket_every_conversation=0)
        ai = self.customer_says("Hello, I am applying for the support job")
        self.assertFalse(self.row().hd_ticket)
        self.assert_a_person_has_it(ai)

    def assert_a_person_has_it(self, ai):
        self.assertEqual(ai.call_count, 0)
        self.assertEqual(self.api.posted(), [])
        self.assertEqual((self.row().status, self.row().ai_reply_count), ("Open", 0))


class TestNoSupportMachinery(TicketsCase):
    def setUp(self):
        super().setUp()
        # a known customer with Copilot on: a Support ticket would get its owner, a run, notices
        self.customer = create_customer(f"Buyer {self.cid}").name
        frappe.db.set_value("HD Customer", self.customer, "custom_copilot_enabled", 1)
        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            default_customer=self.customer,
        )

    def people_and_front_desk(self):
        owner = make_agent(f"owner-{self.cid}@example.com")
        developer = make_agent(f"dev-{self.cid}@example.com")
        front = make_agent(f"front-{self.cid}@example.com")
        frappe.db.set_value("HD Customer", self.customer, "ticket_owner", owner)
        set_customer_people(self.customer, developers=[developer])
        self.customer_says("Hi")
        ticket = str(self.row().hd_ticket)
        from helpdesk.utils import add_assignment

        add_assignment(
            {
                "assign_to": [front],
                "doctype": "HD Ticket",
                "name": ticket,
                "assigned_by": front,
            },
            ignore_permissions=True,
        )
        return ticket, owner, developer, front

    def assignees(self, ticket):
        return frappe.parse_json(
            frappe.db.get_value("HD Ticket", ticket, "_assign") or "[]"
        )

    def test_moved_to_support_the_customers_people_join_the_front_desk(self):
        # review of 30 Nov: Move to Support kept only the front desk's person
        ticket, owner, developer, front = self.people_and_front_desk()
        chat_messages.move_to_support(ticket)
        for user in (front, owner, developer):
            self.assertIn(user, self.assignees(ticket))

    def test_on_leave_a_messages_chat_stays_with_its_front_desk(self):
        # review of 30 Nov: a Messages chat went to the customer's people on leave
        from helpdesk import ticket_assignment

        ticket, owner, developer, front = self.people_and_front_desk()
        make_hd_leave(front, frappe.utils.nowdate(), frappe.utils.nowdate())
        with patch("helpdesk.work_reminders.notify_users"):
            ticket_assignment.hand_over_from_leave()
        for user in (owner, developer):
            self.assertNotIn(user, self.assignees(ticket))

    def test_the_front_desks_rule_takes_a_messages_ticket_with_a_customer(self):
        # review of 8 Dec: a default customer kept the front desk's rule from assigning it
        front = make_agent(f"front-rule-{self.cid}@example.com")
        rule = frappe.new_doc("Assignment Rule")
        rule.rule = "Round Robin"
        rule.append("users", {"user": front})
        self.customer_says("Hi")
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        self.assertEqual(ticket.customer, self.customer)
        self.assertEqual(rule.get_ticket_user(ticket), front)
        # the same customer's Support ticket is still Copilot People's, never the rule's
        ticket.custom_section = "Support"
        self.assertIsNone(rule.get_ticket_user(ticket))

    def test_no_email_customer_owner_copilot_or_notices(self):
        frappe.db.set_single_value("HD Settings", "send_acknowledgement_email", 1)
        with patch(
            "helpdesk.helpdesk.doctype.hd_ticket.hd_ticket.HDTicket.send_acknowledgement_email"
        ) as email, patch("helpdesk.ticket_assignment.pick") as owner, patch(
            "helpdesk.copilot.runs.copilot_settings.is_enabled", return_value=True
        ), patch(
            "helpdesk.copilot.runs.start_run"
        ) as copilot, patch(
            "helpdesk.copilot.people.tell_leaders_of_ticket"
        ) as leaders, patch(
            "helpdesk.copilot.people.tell_coordinators"
        ) as coordinators:
            self.customer_says("Hi", email=f"buyer-{self.cid}@example.com")
        self.assertEqual(self.ticket().customer, self.customer)
        email.assert_not_called()
        owner.assert_not_called()
        copilot.assert_not_called()
        leaders.assert_not_called()
        coordinators.assert_not_called()

    def test_no_triage(self):
        self.customer_says("Hi")
        ticket = self.ticket()
        before = ticket.custom_triage_status
        from helpdesk import triage

        with patch(
            "helpdesk.ai_engine.get_hub_settings",
            return_value=frappe._dict(auto_triage_enabled=1),
        ), patch("helpdesk.triage.frappe.enqueue") as queued:
            triage.auto_triage_ticket(ticket, None)
        queued.assert_not_called()
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "custom_triage_status"),
            before,
        )


class TestReopening(TicketsCase):
    def resolve(self, hours_ago=0):
        ticket = self.ticket()
        ticket.status = "Resolved"
        ticket.save(ignore_permissions=True)
        if hours_ago:
            ticket.db_set(
                "resolution_date",
                frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-hours_ago),
            )
        return ticket.name

    def test_resolving_says_nothing_to_the_customer(self):
        self.customer_says("Hi")
        before = len(self.api.posted())
        self.resolve()
        self.assertEqual(len(self.api.posted()), before)
        self.assertIn("resolved", self.api.statuses())

    def test_writing_again_soon_reopens_the_ticket(self):
        self.customer_says("Hi")
        first = self.resolve(hours_ago=2)
        self.customer_says("One more thing", message_id=self.mid + 1)
        self.assertEqual(self.row().hd_ticket, first)
        self.assertEqual(self.ticket().status, "Open")

    def test_writing_again_later_starts_a_new_ticket(self):
        self.customer_says("Hi")
        first = self.resolve(hours_ago=30)
        self.customer_says("New question", message_id=self.mid + 1)
        self.assertNotEqual(self.row().hd_ticket, first)
        self.assertEqual(frappe.db.get_value("HD Ticket", first, "status"), "Resolved")
        self.assertEqual(self.ticket().custom_section, "Messages")

    def test_reopened_in_tbo_chat_after_the_window_still_starts_a_new_ticket(self):
        self.customer_says("Hi")
        first = self.resolve(hours_ago=30)
        # TBO Chat says the chat is open again before the customer's message gets here
        self.conversation_event("conversation_status_changed", status="open")
        self.assertEqual(frappe.db.get_value("HD Ticket", first, "status"), "Resolved")
        self.customer_says("New question", message_id=self.mid + 1)
        self.assertNotEqual(self.row().hd_ticket, first)


class TestMoveToSupport(TicketsCase):
    def test_a_moved_ticket_is_supports_and_the_chat_becomes_its_channel(self):
        self.customer_says("Hi")
        ticket = self.row().hd_ticket
        chat_messages.move_to_support(ticket)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket, "custom_section"), "Support"
        )
        ai = self.customer_says("The invoice print is wrong", message_id=self.mid + 1)
        # a person handles Support: the AI stays out, the message is a reply on the ticket
        ai.assert_not_called()
        self.assertTrue(
            frappe.db.exists(
                "Communication",
                {
                    "reference_doctype": "HD Ticket",
                    "reference_name": ticket,
                    "content": ["like", "%invoice print is wrong%"],
                },
            )
        )
        # the earlier chat stays in Messages; only new messages become replies
        self.assertFalse(
            frappe.db.exists(
                "Communication",
                {"reference_name": ticket, "content": ["like", "%We do! What%"]},
            )
        )

    def test_only_a_messages_ticket_moves(self):
        ticket = make_ticket(subject="Email ticket")
        with self.assertRaises(frappe.ValidationError):
            chat_messages.move_to_support(ticket.name)


class TestSupportLists(TicketsCase):
    """Step 3: Support's ticket lists leave Messages tickets out."""

    def setUp(self):
        super().setUp()
        self.customer_says("Hi")
        self.chat_ticket = str(self.row().hd_ticket)
        self.support = str(make_ticket(subject=f"Support {self.cid}").name)
        older = make_ticket(subject=f"Before the field {self.cid}")
        # a ticket from before the Section field has none: it is Support's
        frappe.db.set_value("HD Ticket", older.name, "custom_section", None)
        self.older = str(older.name)
        self.ours = [self.chat_ticket, self.support, self.older]

    def listed(self, *filters):
        from helpdesk.api.doc import get_list_data

        result = get_list_data(
            "HD Ticket",
            filters=[["name", "in", self.ours], *filters],
            page_length=50,
        )
        return {str(row["name"]) for row in result["data"]}

    def test_the_tickets_list_leaves_out_messages_tickets(self):
        self.assertEqual(self.listed(), {self.support, self.older})

    def test_asking_for_the_section_shows_them(self):
        self.assertEqual(
            self.listed(["custom_section", "=", "Messages"]), {self.chat_ticket}
        )

    def test_the_phone_apps_lists_leave_them_out_too(self):
        from helpdesk.api.mobile import get_tickets

        for view in ("all-open", "unassigned"):
            names = {row["name"] for row in get_tickets(view=view, limit=500)["data"]}
            self.assertNotIn(self.chat_ticket, names, view)
            self.assertIn(self.support, names, view)

    def test_the_rule_keeps_a_section_filter_given_either_way(self):
        rows = [["HD Ticket", "custom_section", "=", "Messages"]]
        self.assertEqual(chat_messages.support_only(rows), rows)
        self.assertEqual(
            chat_messages.support_only({"custom_section": "Messages"}),
            {"custom_section": "Messages"},
        )


class TestMessagesScreen(TicketsCase):
    """Step 4: the Messages screen's server side (helpdesk.api.messages)."""

    def setUp(self):
        super().setUp()
        self.customer_says("Hi, do you do ERPNext?")
        self.chat = self.row().name
        self.ticket_name = str(self.row().hd_ticket)
        # the AI receptionist has the chat, as a purpose with its AI on leaves it (its answers
        # are tested in test_inbox_purposes)
        frappe.db.set_value("HD Chat Conversation", self.chat, "status", "Pending")

    def listed(self, view="all"):
        from helpdesk.api import messages

        return {
            r["name"] for r in messages.get_conversations(view=view, limit=100)["data"]
        }

    def test_the_list_and_its_views(self):
        self.assertIn(self.chat, self.listed("all"))
        self.assertIn(self.chat, self.listed("ai"))
        self.assertIn(self.chat, self.listed("waiting"))

    def test_the_list_of_one_channel(self):
        from helpdesk.api import messages

        def listed(channel):
            rows = messages.get_conversations(view="all", limit=100, channel=channel)
            return {r["name"] for r in rows["data"]}

        own = frappe.db.get_value("HD Chat Conversation", self.chat, "channel")
        self.assertTrue(own)
        self.assertIn(self.chat, listed(own))
        self.assertNotIn(self.chat, listed("Channel::Email"))

    def test_a_chat_moved_to_support_leaves_the_list(self):
        chat_messages.move_to_support(self.ticket_name)
        self.assertNotIn(self.chat, self.listed("all"))

    def test_opening_a_chat_shows_its_messages_and_marks_it_read(self):
        from helpdesk.api import messages

        opened = messages.get_conversation(self.chat)
        first = opened["messages"][0]
        self.assertEqual(
            (first["from"], first["text"]), ("Customer", "Hi, do you do ERPNext?")
        )
        self.assertEqual(opened["ticket"]["name"], self.ticket_name)
        self.assertEqual(opened["conversation"]["state"], "AI talking")
        self.assertEqual(opened["conversation"]["window"]["open"], True)
        self.assertEqual(self.row().unread, 0)

    def test_a_reply_takes_the_chat_over_from_the_ai(self):
        from helpdesk.api import messages

        sent = messages.send_message(self.chat, "Hello from TBO, how can I help?")
        message = frappe.get_doc(MESSAGE, sent["message"])
        self.assertEqual(
            (message.sender_type, message.author, message.content),
            ("Staff", "Administrator", "Hello from TBO, how can I help?"),
        )
        self.assertEqual(self.row().status, "Open")
        self.assertIn("open", self.api.statuses())
        self.assertIn("Hello from TBO, how can I help?", self.api.posted())

    def test_a_note_stays_private_and_leaves_the_ai_on(self):
        from helpdesk.api import messages

        sent = messages.send_message(self.chat, "Check their old quote", private=1)
        self.assertEqual(frappe.db.get_value(MESSAGE, sent["message"], "kind"), "Note")
        self.assertEqual(self.row().status, "Pending")

    def test_marked_unread_until_someone_opens_it(self):
        from helpdesk.api import messages

        messages.get_conversation(self.chat)
        messages.mark_unread(self.chat)
        self.assertEqual(self.row().unread, 1)
        messages.get_conversation(self.chat)
        self.assertEqual(self.row().unread, 0)

    def test_a_message_forwarded_to_a_teammate_is_a_note_and_a_notice(self):
        from helpdesk.api import messages

        member = make_agent(f"front-{self.cid}@example.com")
        make_team(self.team, members=[member])
        outsider = make_agent(f"outsider-{self.cid}@example.com")
        people = [p["user"] for p in messages.forward_people(self.chat)]
        self.assertIn(member, people)
        self.assertNotIn(outsider, people)
        message = frappe.get_all(MESSAGE, {"conversation": self.chat}, pluck="name")[0]
        posted = list(self.api.posted())

        kept_as = messages.forward_message(self.chat, message, member, "Please call")

        note = frappe.get_doc(MESSAGE, kept_as["message"])
        self.assertEqual(note.kind, "Note")
        self.assertIn("Hi, do you do ERPNext?", note.content)
        self.assertIn("Please call", note.content)
        # the AI keeps the chat, and nothing went to the customer as a reply
        self.assertEqual(self.row().status, "Pending")
        self.assertEqual(
            [t for t in self.api.posted() if t not in posted and "Forwarded" not in t],
            [],
        )
        told = frappe.get_last_doc(
            "HD Notification",
            {"user_to": member, "reference_name": self.chat},
        )
        self.assertIn(f"c={self.chat}", told.link)
        # what the customer wrote stays in the chat
        self.assertNotIn("ERPNext", told.message)
        with self.assertRaises(frappe.ValidationError):
            messages.forward_message(self.chat, message, outsider)
        with self.assertRaises(frappe.DoesNotExistError):
            messages.forward_message(self.chat, "none", member)

    def test_a_closed_window_takes_no_free_reply_but_a_note(self):
        from helpdesk.api import messages

        frappe.db.set_value(
            "HD Chat Conversation",
            self.chat,
            "window_closes_at",
            frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-1),
        )
        with self.assertRaises(frappe.ValidationError):
            messages.send_message(self.chat, "Are you there?")
        messages.send_message(self.chat, "Ask for a template", private=1)

    def test_ill_answer_gives_an_unassigned_chat_to_the_person(self):
        from helpdesk.api import messages

        frappe.db.set_value("HD Ticket", self.ticket_name, "_assign", "[]")
        messages.take_over(self.chat)
        self.assertIn(
            "Administrator",
            frappe.parse_json(
                frappe.db.get_value("HD Ticket", self.ticket_name, "_assign")
            ),
        )
        self.assertEqual(self.row().status, "Open")

    def test_a_new_team_is_saved_through_the_ticket(self):
        from helpdesk.api import messages
        from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import HDTicket

        team = make_team(f"Messages move {self.cid}", members=[])
        with patch.object(HDTicket, "on_update", autospec=True) as on_update:
            messages.assign(self.chat, team=team.name)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket_name, "agent_group"),
            team.name,
        )
        # the team change ran the ticket's own update (its assignment rule)
        self.assertEqual(on_update.call_count, 1)

    def test_someone_who_may_not_change_the_ticket_cant_assign_it(self):
        from helpdesk.api import messages

        team = make_team(f"Messages refused {self.cid}", members=[])
        before = frappe.db.get_value("HD Ticket", self.ticket_name, "agent_group")
        real = frappe.has_permission

        def no_write_on_tickets(*args, **kwargs):
            if args[:2] == ("HD Ticket", "write"):
                return False
            return real(*args, **kwargs)

        with patch.object(
            messages.frappe, "has_permission", side_effect=no_write_on_tickets
        ), self.assertRaises(frappe.PermissionError):
            messages.assign(self.chat, team=team.name)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", self.ticket_name, "agent_group"), before
        )

    def test_only_managers_and_the_front_desk_may_use_it(self):
        from helpdesk.api import messages

        outsider = make_agent(f"outsider-{self.cid}@example.com")
        frappe.set_user(outsider)
        with self.assertRaises(frappe.PermissionError):
            messages.get_conversations(view="mine")
        frappe.set_user("Administrator")
        member = make_agent(f"front-{self.cid}@example.com")
        make_team(self.team, members=[member])
        frappe.set_user(member)
        messages.get_conversations(view="mine")
        with self.assertRaises(frappe.PermissionError):
            messages.get_conversations(view="all")

    def test_the_records_are_closed_to_other_agents(self):
        message = frappe.get_all(MESSAGE, {"conversation": self.chat}, pluck="name")[0]
        outsider = make_agent(f"outsider-{self.cid}@example.com")
        member = make_agent(f"front-{self.cid}@example.com")
        make_team(self.team, members=[member])
        for user, sees in ((outsider, False), (member, True)):
            frappe.set_user(user)
            with self.subTest(user=user):
                self.assertEqual(
                    bool(frappe.get_list(chat_messages.CONVERSATION, pluck="name")),
                    sees,
                )
                self.assertEqual(bool(frappe.get_list(MESSAGE, pluck="name")), sees)
                self.assertEqual(
                    frappe.has_permission(MESSAGE, doc=message, user=user), sees
                )
                # the live updates' room is joined on the doctype, not a record
                self.assertTrue(
                    frappe.has_permission(chat_messages.CONVERSATION, user=user)
                )

    def test_the_sidebar_counts_messages_apart_from_tickets(self):
        from helpdesk.api.sidebar import get_nav_counts

        member = make_agent(f"front-{self.cid}@example.com")
        frappe.db.set_value("HD Ticket", self.ticket_name, "_assign", "[]")
        from helpdesk.utils import add_assignment

        add_assignment(
            {"assign_to": [member], "doctype": "HD Ticket", "name": self.ticket_name},
            ignore_permissions=True,
        )
        frappe.set_user(member)
        counts = get_nav_counts()
        self.assertEqual((counts["messages"], counts["tickets"]), (1, 0))


class TestAChatWithoutATicket(MessagesCase):
    """A chat without a ticket (one that came before its Channels row was ticked, or while not
    every conversation gets one) is closed, or given back to the AI, from Messages."""

    def setUp(self):
        super().setUp()
        self.chat = make_chat_conversation(
            self.cid, channel="Channel::Whatsapp", ai_reply_count=6
        ).name

    def opened(self):
        from helpdesk.api import messages

        with patch(AI_CONFIGURED, return_value=True):
            return messages.get_conversation(self.chat)

    def statuses_told(self) -> list[str]:
        return self.api.statuses()

    def test_it_is_closed_from_messages(self):
        from helpdesk.api import messages

        self.assertTrue(self.opened()["can_close"])
        self.assertEqual(messages.close_chat(self.chat), {"state": "Closed"})
        self.assertEqual(self.row().status, "Resolved")
        self.assertEqual(self.statuses_told(), ["resolved"])
        self.assertFalse(self.opened()["can_close"])

    def test_it_goes_back_to_the_ai_with_a_fresh_count(self):
        from helpdesk.api import messages

        # a Messages chat's AI is the receptionist, on the ticket its next message opens
        enable_chatwoot_bridge(purposes_on=1, ticket_every_conversation=1)
        self.assertTrue(self.opened()["can_give_back"])
        with patch(AI_CONFIGURED, return_value=True):
            self.assertEqual(
                messages.give_back_to_ai(self.chat), {"state": "AI talking"}
            )
        row = self.row()
        # else the AI, which handed over after its replies, would hand over again at once
        self.assertEqual((row.status, row.ai_reply_count), ("Pending", 0))
        self.assertEqual(self.statuses_told(), ["pending"])
        self.assertFalse(self.opened()["can_give_back"])

    def test_only_where_the_ai_answers(self):
        from helpdesk.api import messages

        for switches in (
            {"ai_first_reply": 0, "purposes_on": 1, "ticket_every_conversation": 1},
            # no receptionist: never the ERP support chat instead (the owner, 17 Dec 2026)
            {"ai_first_reply": 1, "purposes_on": 0, "ticket_every_conversation": 1},
            {"ai_first_reply": 1, "purposes_on": 1, "ticket_every_conversation": 0},
        ):
            with self.subTest(**switches):
                enable_chatwoot_bridge(messages_section=1, **switches)
                self.assertFalse(self.opened()["can_give_back"])
                with patch(AI_CONFIGURED, return_value=True), self.assertRaises(
                    frappe.ValidationError
                ):
                    messages.give_back_to_ai(self.chat)
                self.assertEqual(self.row().status, "Open")

    def test_a_chat_with_a_ticket_is_closed_on_its_ticket(self):
        from helpdesk.api import messages

        ticket = make_ticket(subject="A chat's ticket").name
        frappe.db.set_value(
            "HD Ticket", ticket, "custom_section", chat_messages.MESSAGES
        )
        frappe.db.set_value(chat_messages.CONVERSATION, self.chat, "hd_ticket", ticket)
        self.assertFalse(self.opened()["can_close"])
        with patch(AI_CONFIGURED, return_value=True), self.assertRaises(
            frappe.ValidationError
        ):
            messages.close_chat(self.chat)
        self.assertEqual(self.statuses_told(), [])

    def test_an_old_chatwoot_chat_is_closed_but_never_given_back(self):
        # Chatwoot carried it until 36.6b: history, which the AI never answers
        from helpdesk.api import messages

        old = make_chat_conversation(
            self.cid + 1, channel="Channel::Whatsapp", connection=""
        ).name
        with patch(AI_CONFIGURED, return_value=True):
            opened = messages.get_conversation(old)
        self.assertEqual((opened["can_close"], opened["can_give_back"]), (True, False))
        self.assertEqual(messages.close_chat(old), {"state": "Closed"})
        self.assertEqual(
            frappe.db.get_value(chat_messages.CONVERSATION, old, "status"), "Resolved"
        )


class TestGivingBackAChatWithItsTicket(MessagesCase):
    """A Messages chat with its ticket that a person has goes back to the AI too, while its
    purpose lets the AI answer by itself (the owner, 18 Dec 2026): a chat that came in while the
    AI was off stays with a person otherwise, until its ticket closes."""

    def setUp(self):
        super().setUp()
        from helpdesk.utils import add_assignment

        enable_chatwoot_bridge(
            messages_section=1, purposes_on=1, ticket_every_conversation=1
        )
        self.purpose = f"Other {self.cid}"
        frappe.get_doc(
            {
                "doctype": "HD Inbox Purpose",
                "purpose_name": self.purpose,
                "description": "Anything else.",
                "ai_mode": "Automatic",
            }
        ).insert(ignore_permissions=True)
        self.ticket = make_ticket(subject="A chat's ticket").name
        frappe.db.set_value(
            "HD Ticket", self.ticket, "custom_section", chat_messages.MESSAGES
        )
        self.chat = make_chat_conversation(
            self.cid,
            channel="Channel::Whatsapp",
            ai_reply_count=6,
            hd_ticket=self.ticket,
            purpose=self.purpose,
        ).name
        self.person = make_agent(f"front-{self.cid}@example.com")
        add_assignment(
            {"assign_to": [self.person], "doctype": "HD Ticket", "name": self.ticket},
            ignore_permissions=True,
        )

    def opened(self):
        from helpdesk.api import messages

        with patch(AI_CONFIGURED, return_value=True):
            return messages.get_conversation(self.chat)

    def give_back(self):
        from helpdesk.api import messages

        with patch(AI_CONFIGURED, return_value=True):
            return messages.give_back_to_ai(self.chat)

    def statuses_told(self) -> list[str]:
        return self.api.statuses()

    def refused(self):
        self.assertFalse(self.opened()["can_give_back"])
        with self.assertRaises(frappe.ValidationError):
            self.give_back()
        self.assertEqual(self.row().status, "Open")
        self.assertEqual(self.statuses_told(), [])

    def test_it_goes_back_to_the_ai_and_keeps_its_ticket_and_people(self):
        opened = self.opened()
        self.assertEqual((opened["can_close"], opened["can_give_back"]), (False, True))
        self.assertEqual(self.give_back(), {"state": "AI talking"})
        row = self.row()
        self.assertEqual(
            (row.status, row.ai_reply_count, row.hd_ticket),
            ("Pending", 0, self.ticket),
        )
        self.assertEqual(self.statuses_told(), ["pending"])
        # when the AI hands over, the ticket's people have the chat again
        self.assertIn(
            self.person,
            frappe.parse_json(frappe.db.get_value("HD Ticket", self.ticket, "_assign")),
        )
        notes = frappe.get_all(
            "HD Ticket Comment", {"reference_ticket": self.ticket}, pluck="content"
        )
        self.assertTrue(any("gave the chat back to the AI" in n for n in notes))
        self.assertFalse(self.opened()["can_give_back"])

    def test_only_while_its_purpose_lets_the_ai_answer_by_itself(self):
        for values in (
            {"ai_mode": "Off"},
            # the AI only drafts: a person sends
            {"ai_mode": "Suggest"},
            {"ai_mode": "Automatic", "routing": "Close as spam"},
            # the AI would hand the chat straight back (ai_receptionist.answer)
            {"ai_mode": "Automatic", "routing": "Team", "hand_over_when": "At once"},
        ):
            with self.subTest(**values):
                frappe.db.set_value("HD Inbox Purpose", self.purpose, values)
                self.refused()

    def test_an_unsure_chat_goes_by_the_fallback_purpose(self):
        frappe.db.set_value(chat_messages.CONVERSATION, self.chat, "purpose", None)
        fallback = frappe.get_doc("HD Inbox Purpose", self.purpose)
        with patch("helpdesk.inbox_purposes.fallback", return_value=fallback):
            self.assertTrue(self.opened()["can_give_back"])
            fallback.ai_mode = "Off"
            self.refused()

    def test_never_a_chat_moved_to_support(self):
        # the AI said its last line there, for good
        frappe.db.set_value(chat_messages.CONVERSATION, self.chat, "ai_stopped", 1)
        self.refused()
        frappe.db.set_value(chat_messages.CONVERSATION, self.chat, "ai_stopped", 0)
        frappe.db.set_value(
            "HD Ticket", self.ticket, "custom_section", chat_messages.SUPPORT
        )
        with self.assertRaises(frappe.ValidationError):
            self.give_back()
        self.assertEqual(self.row().status, "Open")

    def test_never_while_purposes_are_off(self):
        enable_chatwoot_bridge(
            messages_section=1, purposes_on=0, ticket_every_conversation=1
        )
        self.refused()

    def test_never_on_a_resolved_ticket(self):
        # its next message would open another ticket, without this one's people
        frappe.db.set_value(
            "HD Ticket",
            self.ticket,
            {"status": "Resolved", "status_category": "Resolved"},
        )
        self.refused()


class TestFilesAndTemplates(TicketsCase):
    """Step 5: files from the reply box, WhatsApp templates, live updates."""

    def setUp(self):
        super().setUp()
        self.customer_says("Hi, can you send your price list?")
        self.chat = self.row().name

    def upload(self, name="plan.png", content=b"\x89PNG plan", owner=None):
        file = frappe.get_doc(
            {"doctype": "File", "file_name": name, "is_private": 1, "content": content}
        ).insert(ignore_permissions=True)
        if owner:
            file.db_set("owner", owner)
        path = file.get_full_path()
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return file

    def test_a_picture_goes_with_the_reply(self):
        from helpdesk.api import messages

        file = self.upload()
        sent = messages.send_message(self.chat, "Our plans", files=[file.file_url])
        call = self.api.sent("files")[-1]
        self.assertEqual((call["text"], call["files"]), ("Our plans", ["plan.png"]))
        row = frappe.get_doc(MESSAGE, sent["message"])
        self.assertEqual(
            (row.files[0].file_type, row.files[0].file), ("Image", file.file_url)
        )
        self.assertEqual(
            frappe.db.get_value(
                "File", file.name, ["attached_to_doctype", "attached_to_name"]
            ),
            (MESSAGE, row.name),
        )

    def test_only_ones_own_fresh_uploads_go(self):
        from helpdesk.api import messages

        other = make_agent(f"other-{self.cid}@example.com")
        theirs = self.upload(name="theirs.txt", content=b"theirs", owner=other)
        with self.assertRaises(frappe.ValidationError):
            messages.send_message(self.chat, "x", files=[theirs.file_url])

    def test_a_file_over_the_limit_is_refused(self):
        from helpdesk.api import messages

        big = self.upload(name="big.txt", content=b"0" * (2 * 1024 * 1024))
        with self.assertRaises(frappe.ValidationError):
            messages.send_message(self.chat, "", files=[big.file_url])

    def test_whatsapp_templates_are_offered_and_sent(self):
        from helpdesk.api import messages

        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            whatsapp_templates=[
                {
                    "template_name": "tbo_update",
                    "language": "en",
                    "enabled": 1,
                    "body": "Hi {{1}}, an update from TBO: {{2}}",
                }
            ],
        )
        offered = messages.get_templates(self.chat)["templates"]
        self.assertEqual(
            [(t["name"], t["blanks"]) for t in offered], [("tbo_update", 2)]
        )
        with self.assertRaises(frappe.ValidationError):
            messages.send_template(self.chat, "tbo_update", ["Anita"])
        sent = messages.send_template(
            self.chat, "tbo_update", ["Anita", "we will call you today"]
        )
        call = self.api.sent("template")[-1]
        self.assertEqual(call["template"]["name"], "tbo_update")
        self.assertEqual(
            call["template"]["processed_params"],
            {"1": "Anita", "2": "we will call you today"},
        )
        row = frappe.get_doc(MESSAGE, sent["message"])
        self.assertEqual(
            (row.kind, row.author, row.content),
            (
                "Template",
                "Administrator",
                "Hi Anita, an update from TBO: we will call you today",
            ),
        )

    def test_templates_are_for_whatsapp_only(self):
        from helpdesk.api import messages

        frappe.db.set_value(
            "HD Chat Conversation", self.chat, "channel", "Channel::Instagram"
        )
        self.assertEqual(messages.get_templates(self.chat)["templates"], [])
        with self.assertRaises(frappe.ValidationError):
            messages.send_template(self.chat, "tbo_update", ["a", "b"])

    def test_each_new_message_tells_the_screens(self):
        with patch("helpdesk.chat_messages.frappe.publish_realtime") as published:
            self.customer_says("One more question", message_id=self.mid + 1)
        events = [(c.args[:2], c.kwargs.get("room")) for c in published.call_args_list]
        # only to the room of those who may read conversations, never the whole site
        self.assertIn(
            (
                (
                    "helpdesk:chat-message",
                    {"conversation": self.chat, "direction": "In"},
                ),
                "doctype:HD Chat Conversation",
            ),
            events,
        )

    def test_our_record_of_a_reply_wins_over_the_webhook_that_came_first(self):
        payload = make_chatwoot_payload(
            "message_created",
            conversation_id=self.cid,
            message_id=self.mid + 5,
            message_type="outgoing",
            sender_type="user",
            content="Sent from TBO Support",
        )
        send_chat_event(payload)
        self.assertFalse(kept(self.mid + 5).author)
        chat = chatwoot_bridge.ChatConversation(
            frappe.get_doc("HD Chat Conversation", self.chat),
            frappe.get_single("HD Chatwoot Settings"),
        )
        chat_messages.keep(
            chat, {"id": self.mid + 5}, author="Administrator", sender_type="Staff"
        )
        self.assertEqual(kept(self.mid + 5).author, "Administrator")


class TestAfterTheWindow(TicketsCase):
    """Step 5b: replies and Copilot's lines on a chat ticket after the 24-hour window."""

    TEMPLATE = {
        "template_name": "tbo_ticket_update",
        "language": "en",
        "enabled": 1,
        "body": "Hi {{1}}, an update on your request: {{2}}",
    }

    def setUp(self):
        super().setUp()
        self.customer_says("The invoice print is wrong")
        self.ticket_name = str(self.row().hd_ticket)
        chat_messages.move_to_support(self.ticket_name)
        self.close_window()

    def close_window(self, hours=-1):
        frappe.db.set_value(
            "HD Chat Conversation",
            self.row().name,
            "window_closes_at",
            frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=hours),
        )

    def chat(self):
        return chatwoot_bridge.ChatConversation.for_ticket(self.ticket_name)

    def with_template(self):
        enable_chatwoot_bridge(
            messages_section=1,
            ticket_every_conversation=1,
            messages_team=self.team,
            whatsapp_templates=[self.TEMPLATE],
            ticket_update_template="tbo_ticket_update",
        )

    def notes(self):
        return frappe.get_all(
            "HD Ticket Comment",
            filters={"reference_ticket": self.ticket_name},
            pluck="content",
        )

    def test_on_whatsapp_the_update_goes_as_the_template(self):
        self.with_template()
        self.assertTrue(
            self.chat().post_agent_reply(
                "<p>We fixed the invoice print.</p>", author="Administrator"
            )
        )
        call = self.api.sent("template")[-1]
        self.assertEqual(
            call["template"]["processed_params"],
            {"1": "Anita", "2": "We fixed the invoice print."},
        )
        latest = frappe.get_all(
            MESSAGE,
            filters={"conversation": self.row().name, "kind": "Template"},
            fields=["author", "content"],
        )
        self.assertEqual(
            latest,
            [
                {
                    "author": "Administrator",
                    "content": "Hi Anita, an update on your request: We fixed the invoice print.",
                }
            ],
        )

    def test_without_the_template_the_ticket_says_it_was_not_delivered(self):
        before = len(self.api.posted())
        self.assertFalse(self.chat().post_agent_reply("<p>We fixed it.</p>"))
        self.assertEqual(len(self.api.posted()), before)
        self.assertTrue(any("Not delivered on WhatsApp" in n for n in self.notes()))

    def test_instagram_and_facebook_never_send_after_the_window(self):
        self.with_template()
        frappe.db.set_value(
            "HD Chat Conversation", self.row().name, "channel", "Channel::Instagram"
        )
        before = len(self.api.posted())
        self.assertFalse(self.chat().post_agent_reply("<p>We fixed it.</p>"))
        self.assertEqual(len(self.api.posted()), before)
        self.assertTrue(any("Not delivered on Instagram" in n for n in self.notes()))

    def test_an_open_window_takes_the_text_itself(self):
        self.with_template()
        self.close_window(hours=5)
        self.assertTrue(self.chat().post_agent_reply("<p>We fixed it.</p>"))
        self.assertEqual(self.api.posted()[-1], "We fixed it.")

    def as_chatwoots_old_chat(self):
        # Chatwoot carried it until 36.6b: its sender sends nothing (TestChatwootsOldChats)
        frappe.db.set_value("HD Chat Conversation", self.row().name, "connection", "")

    def history_notes(self):
        return [n for n in self.notes() if "Not delivered on WhatsApp" in n]

    def test_on_a_chat_chatwoot_carried_the_note_gives_that_reason(self):
        # the template is set and found; Chatwoot being off is why it can't go
        self.with_template()
        self.as_chatwoots_old_chat()
        before = len(self.api.sent())
        self.assertFalse(
            self.chat().post_agent_reply("<p>We fixed it.</p>", author="Administrator")
        )
        self.assertEqual(len(self.api.sent()), before)
        notes = self.history_notes()
        self.assertEqual(len(notes), 1)
        self.assertIn("Chatwoot, which is switched off", notes[0])
        self.assertNotIn("ticket update template", notes[0])

    def test_in_the_window_a_chat_chatwoot_carried_notes_the_reply(self):
        self.close_window(hours=5)
        self.as_chatwoots_old_chat()
        chat = self.chat()
        self.assertFalse(
            chat.post_agent_reply("<p>We fixed it.</p>", author="Administrator")
        )
        self.assertEqual(chat.last_outcome, "noted")
        notes = self.history_notes()
        self.assertEqual(len(notes), 1)
        self.assertIn("Chatwoot, which is switched off", notes[0])
        self.assertIn("We fixed it.", notes[0])
        # the same reply again (a job tried twice): never the same note twice
        self.chat().post_agent_reply("<p>We fixed it.</p>", author="Administrator")
        self.assertEqual(len(self.history_notes()), 1)


class TestTicketChat(TicketsCase):
    """Phase 39: the ticket page shows the chat a ticket came from (get_ticket_chat)."""

    def setUp(self):
        super().setUp()
        self.customer_says("Hi, do you do ERPNext?")
        self.chat = self.row().name
        self.ticket_name = str(self.row().hd_ticket)

    def ticket_chat(self, ticket=None):
        from helpdesk.api import messages

        return messages.get_ticket_chat(ticket or self.ticket_name)

    def texts(self, chat):
        return [m["text"] for m in chat["messages"]]

    def test_a_messages_ticket_shows_its_chat_and_replies_as_messages_does(self):
        # Chatwoot's webhook copy of the AI's answer is what keeps it
        self.send(
            message_id=self.mid + 1,
            message_type="outgoing",
            sender_type="agent_bot",
            content="We do! What do you need?",
            channel="Channel::Whatsapp",
        )
        chat = self.ticket_chat()["chat"]
        self.assertEqual(chat["conversation"]["name"], self.chat)
        self.assertEqual(chat["conversation"]["channel_key"], "Channel::Whatsapp")
        self.assertEqual(chat["messages"][0]["text"], "Hi, do you do ERPNext?")
        self.assertIn("We do! What do you need?", self.texts(chat))
        self.assertEqual(chat["starts_at"], chat["messages"][0]["name"])
        self.assertTrue(chat["messages_ticket"])
        self.assertEqual((chat["reply"], chat["open_in_messages"]), ("messages", True))

    def test_a_ticket_reader_outside_messages_reads_it_and_is_sent_to_messages(self):
        reader = make_agent(f"reader-{self.cid}@example.com")
        frappe.set_user(reader)
        chat = self.ticket_chat()["chat"]
        self.assertIn("Hi, do you do ERPNext?", self.texts(chat))
        self.assertEqual((chat["reply"], chat["open_in_messages"]), ("", False))
        self.assertIn("Messages team", chat["why_no_reply"])

    def test_a_support_person_sees_the_whole_chat_of_a_ticket_moved_to_support(self):
        chat_messages.move_to_support(self.ticket_name)
        self.customer_says("The invoice print is wrong", message_id=self.mid + 1)
        frappe.set_user(make_agent(f"support-{self.cid}@example.com"))
        chat = self.ticket_chat()["chat"]
        texts = self.texts(chat)
        # the part from before the move too, which the Messages screen no longer opens
        self.assertIn("Hi, do you do ERPNext?", texts)
        self.assertIn("The invoice print is wrong", texts)
        self.assertFalse(chat["messages_ticket"])
        self.assertEqual(chat["reply"], "ticket")

    def test_a_ticket_reply_reaches_the_chat_and_shows_once(self):
        chat_messages.move_to_support(self.ticket_name)
        ticket = frappe.get_doc("HD Ticket", self.ticket_name)
        ticket.reply_via_agent(
            message="<p>We are fixing the print.</p>", to=ticket.raised_by
        )
        self.assertIn("We are fixing the print.", self.api.posted())
        staff = frappe.get_all(
            MESSAGE,
            filters={"conversation": self.chat, "sender_type": "Staff"},
            pluck="chatwoot_message_id",
        )
        self.assertEqual(len(staff), 1)
        # Chatwoot's webhook copy of the same reply arrives later: still one message
        self.send(
            message_id=staff[0],
            message_type="outgoing",
            sender_type="user",
            content="We are fixing the print.",
        )
        shown = [
            m for m in self.ticket_chat()["chat"]["messages"] if m["from"] == "Staff"
        ]
        self.assertEqual(
            [(m["id"], m["text"]) for m in shown],
            [(staff[0], "We are fixing the print.")],
        )

    def test_the_whole_chat_with_the_earlier_ticket_before_where_this_one_starts(self):
        first = self.ticket_name
        # two days back, each message keeping its place: our reply's number (the database
        # sequence) is below the test customer's, so equal times would put the reply first
        for m in frappe.get_all(
            MESSAGE, {"conversation": self.chat}, ["name", "sent_at"]
        ):
            frappe.db.set_value(
                MESSAGE, m.name, "sent_at", frappe.utils.add_to_date(m.sent_at, days=-2)
            )
        ticket = frappe.get_doc("HD Ticket", first)
        ticket.status = "Resolved"
        ticket.save(ignore_permissions=True)
        ticket.db_set(
            "resolution_date",
            frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-30),
        )
        self.customer_says("A new question", message_id=self.mid + 1)
        second = str(self.row().hd_ticket)
        self.assertNotEqual(second, first)

        chat = self.ticket_chat(second)["chat"]
        self.assertEqual(chat["messages"][0]["text"], "Hi, do you do ERPNext?")
        starts = next(m for m in chat["messages"] if m["name"] == chat["starts_at"])
        self.assertEqual((starts["text"], starts["ticket"]), ("A new question", second))
        self.assertEqual(chat["reply"], "messages")

        # the earlier ticket still shows the chat; replies go on in the newer one
        earlier = self.ticket_chat(first)["chat"]
        self.assertEqual(earlier["messages"][0]["text"], "Hi, do you do ERPNext?")
        self.assertEqual((earlier["reply"], earlier["chat_ticket"]), ("", second))
        self.assertIn(second, earlier["why_no_reply"])

    def test_a_chat_only_its_team_sees_stays_hidden(self):
        with patch("helpdesk.inbox_purposes.may_see_chat", return_value=False):
            answer = self.ticket_chat()
        self.assertEqual(answer, {"chat": None, "hidden": True})

    def test_a_ticket_without_a_chat_has_none(self):
        email = make_ticket(subject="Invoice print shows the old VAT number")
        self.assertEqual(self.ticket_chat(email.name), {"chat": None, "hidden": False})

    def test_peoples_comments_show_as_notes_and_the_automations_dont(self):
        person = make_agent(f"notes-{self.cid}@example.com")
        for by, content in (
            (person, "<p>Called them.<br>They want a demo &amp; a quote.</p>"),
            ("Administrator", "<p>Copilot checked the customer.</p>"),
        ):
            frappe.get_doc(
                {
                    "doctype": "HD Ticket Comment",
                    "reference_ticket": self.ticket_name,
                    "commented_by": by,
                    "content": content,
                }
            ).insert(ignore_permissions=True)
        with patch("helpdesk.automation.automation_user", return_value="Administrator"):
            chat = self.ticket_chat()["chat"]
        notes = [m for m in chat["messages"] if m["kind"] == "Note"]
        self.assertEqual(
            [(n["text"], n["from"]) for n in notes],
            [("Called them.\nThey want a demo & a quote.", "Staff")],
        )
