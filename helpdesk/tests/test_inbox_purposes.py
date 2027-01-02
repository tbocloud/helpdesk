"""Phase 34 (docs/messages.md, "Phase 34"): purposes and the AI receptionist. The purpose read
from the first messages (`inbox_purpose`), the chat routed to its team and person, what each
purpose does (spam, Move to Support, the ERP lead, the CV), the receptionist per purpose (Off,
Suggest, Automatic), its hand-over rules, office hours and disclosure, staff's tools, email to
the general addresses, and the Messages report."""

import json
import time
from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.utils import add_days, now_datetime, nowdate

from helpdesk import ai_receptionist, chat_messages, inbox_purposes
from helpdesk.api import messages as api
from helpdesk.test_utils import (
    create_agent,
    enable_chatwoot_bridge,
    enable_leads,
    get_chat_conversation,
    make_chat_conversation,
    make_chatwoot_payload,
    make_email_account,
    make_hd_leave,
    make_sales_employee,
    make_team,
    make_ticket_type,
    send_chat_event,
)
from helpdesk.tests.test_chat_messages import TicketsCase
from helpdesk.tests.test_chatwoot_bridge import AI_CONFIGURED

PURPOSE = "HD Inbox Purpose"
CALL_AI = "helpdesk.ai_engine.call_haiku"
# the bridge's own summary (`summarise`) calls the AI through its import
SUMMARY_AI = "helpdesk.chatwoot_bridge.call_haiku"
FOR_REPLY = "helpdesk.company_knowledge.for_reply"
LEAD_API = "helpdesk.inbox_purposes.lead_api"
OFFICE_OPEN = "helpdesk.ai_receptionist.office_open"
# the real one, for the office hours' own tests (the others patch it open)
OFFICE_OPEN_REALLY = ai_receptionist.office_open
PHONE = "+971501234567"
ITEM = {
    "name": "KN-TEST1",
    "title": "ERPNext implementation",
    "url": "",
    "urls": [],
    "excerpt": "TBO implements ERPNext for traders. A starter plan is 5000 AED a year.",
    "source": "Company knowledge",
    "kind": "Service",
    "price_allowed": True,
    "prices": ["5000"],
    "valid_to": "",
}


def agent(email: str, first: str, last: str) -> str:
    """An active agent; their user's name."""
    return create_agent(email, first, last).name


def reading(purpose="", sure=90, **more) -> dict:
    """What the purpose reader (job inbox_purpose) answers."""
    return {
        "purpose": purpose,
        "sure": sure,
        "language": more.get("language", "en"),
        "name": more.get("name", ""),
        "company": more.get("company", ""),
        "subject": more.get("subject", ""),
    }


def reply(text, step="answer", sources=("KN-TEST1",), details=None, reason=""):
    """What the AI receptionist (job inbox_reply) answers."""
    return {
        "next": step,
        "text": text,
        "sources": list(sources) if step == "answer" else [],
        "details": details or {},
        "reason": reason,
    }


class FakeAI:
    """call_haiku by job: the purpose reader's reading, the receptionist's reply and the
    bridge's summary. An Exception is raised; None answers unreadably."""

    def __init__(self, read=None, answer=None):
        self.read, self.answer = read, answer
        self.calls = []

    def __call__(
        self, system_prompt, user_message, ticket_name=None, job=None, images=None
    ):
        self.calls.append({"job": job, "message": user_message})
        if job == "inbox_purpose":
            response = self.read
        elif job == "inbox_reply":
            response = self.answer
        else:
            response = {
                "ticket_subject": "Wants ERPNext",
                "ticket_summary": "They want ERPNext for 20 users.",
            }
        if isinstance(response, Exception):
            raise response
        return {
            "response": response if response is not None else {"parse_error": True},
            "usage": {},
            "cost": 0,
            "model": "test-model",
        }

    def jobs(self) -> list[str]:
        return [c["job"] for c in self.calls]

    def prompt(self, job: str) -> str:
        return next(c["message"] for c in self.calls if c["job"] == job)


class PurposesCase(TicketsCase):
    def setUp(self):
        super().setUp()
        # the site's own purposes (the starting set) step aside for the test's own
        for name in frappe.get_all(PURPOSE, pluck="name"):
            frappe.db.set_value(PURPOSE, name, {"enabled": 0, "is_fallback": 0})
        self.bde = agent(f"bde-{self.cid}@example.com", "Bina", "Sales")
        self.sales_team = make_team(f"Sales {self.cid}", [self.bde]).name
        self.hr = agent(f"hr-{self.cid}@example.com", "Hari", "People")
        self.hr_team = make_team(f"HR {self.cid}", [self.hr]).name
        self.settings(purposes_on=1)
        self.sales = self.purpose(
            "Sales",
            team=self.sales_team,
            ai_mode="Automatic",
            knowledge_purpose="Sales",
            instructions="Mention the free demo.",
            ask_for="Name\nCompany\nWhat they need",
        )
        self.other = self.purpose("Other", is_fallback=1, ai_mode="Automatic")
        opened = patch(OFFICE_OPEN, return_value=True)
        opened.start()
        self.addCleanup(opened.stop)
        found = patch(FOR_REPLY, return_value=[ITEM])
        self.knowledge = found.start()
        self.addCleanup(found.stop)

    def settings(self, **values):
        return enable_chatwoot_bridge(
            **{
                "messages_section": 1,
                "ticket_every_conversation": 1,
                "messages_team": self.team,
                "reopen_hours": 24,
                "purpose_sure_percent": 70,
                "returning_days": 30,
                **values,
            }
        )

    def purpose(self, label, **values) -> str:
        name = f"{label} {self.cid}"
        frappe.get_doc(
            {
                "doctype": PURPOSE,
                "purpose_name": name,
                "description": f"{label} chats.",
                "ai_mode": "Off",
                **values,
            }
        ).insert(ignore_permissions=True)
        return name

    def say(self, text="Hi, we need ERPNext for 20 users", read=None, answer=None, **o):
        """A customer's message while the AI reads `read` and answers `answer`."""
        ai = FakeAI(read, answer)
        o.setdefault("conversation_id", self.cid)
        o.setdefault("message_id", self.mid)
        o.setdefault("channel", "Channel::Whatsapp")
        o.setdefault("phone", PHONE)
        created = o.pop("seconds_ago", None)
        payload = make_chatwoot_payload("message_created", content=text, **o)
        if created is not None:
            payload["created_at"] = int(time.time() - created)
        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, ai), patch(
            SUMMARY_AI, ai
        ):
            send_chat_event(payload)
        return ai

    def sales_chat(self, answer=None, **o):
        return self.say(
            read=reading(self.sales, 92, name="Anita", company="Gulf Traders"),
            answer=answer or reply("We implement ERPNext for traders."),
            **o,
        )

    def chat(self):
        from helpdesk.chatwoot_bridge import ChatConversation

        return ChatConversation(self.row(), frappe.get_single("HD Chatwoot Settings"))

    def assignees(self) -> list[str]:
        return frappe.get_all(
            "ToDo",
            filters={
                "reference_type": "HD Ticket",
                "reference_name": str(self.row().hd_ticket),
                "status": "Open",
            },
            pluck="allocated_to",
        )

    def notes(self) -> str:
        return " ".join(
            frappe.get_all(
                "HD Ticket Comment",
                filters={"reference_ticket": str(self.row().hd_ticket)},
                pluck="content",
            )
        )

    def public_posts(self) -> list[str]:
        return self.api.posted(private=False)


class TestTheSettings(PurposesCase):
    def test_the_starting_set_comes_once_with_every_ai_off(self):
        names = [p["purpose_name"] for p in inbox_purposes.STARTING_SET]
        frappe.db.delete(PURPOSE, {"name": ["in", names]})
        frappe.db.set_value(PURPOSE, self.other, "is_fallback", 0)
        with patch.object(frappe.db, "count", return_value=0):
            self.assertEqual(inbox_purposes.ensure_starting_set(), len(names))
        made = {p.name: p for p in inbox_purposes.purposes() if p.name in names}
        self.assertEqual(set(made), set(names))
        self.assertEqual({p.ai_mode for p in made.values()}, {"Off"})
        # no team is chosen in code: the owner picks them in settings
        self.assertEqual({p.team for p in made.values()}, {None})
        self.assertTrue(made["Sales enquiry"].creates_lead)
        jobs = made["Job or internship"]
        self.assertTrue(jobs.keeps_cv and jobs.team_only)
        self.assertEqual(made["Support"].routing, "Move to Support")
        self.assertEqual(made["Spam"].routing, "Close as spam")
        self.assertTrue(made["Other"].is_fallback)
        # a site with purposes keeps its own
        self.assertEqual(inbox_purposes.ensure_starting_set(), 0)

    def test_one_purpose_is_used_when_the_ai_is_unsure(self):
        with self.assertRaises(frappe.ValidationError):
            self.purpose("Second fallback", is_fallback=1)

    def test_knowledge_kinds_are_known_kinds(self):
        with self.assertRaises(frappe.ValidationError):
            self.purpose("Odd kinds", knowledge_kinds="Gossip")
        name = self.purpose("Kinds", knowledge_kinds="service\nOffer\nservice")
        self.assertEqual(
            frappe.db.get_value(PURPOSE, name, "knowledge_kinds"), "Service\nOffer"
        )

    def test_spam_never_makes_a_lead(self):
        name = self.purpose("Junk", routing="Close as spam", creates_lead=1)
        self.assertFalse(frappe.db.get_value(PURPOSE, name, "creates_lead"))

    def test_with_the_switch_off_a_person_answers(self):
        from helpdesk.test_utils import ai_chat_answer

        self.settings(purposes_on=0)
        ai = self.say(answer=ai_chat_answer("Hello! What do you need?")["response"])
        # nothing read, and no AI answers: never the ERP support chat (the owner, 17 Dec 2026)
        self.assertNotIn("inbox_purpose", ai.jobs())
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts(), [])
        self.assertEqual(self.row().status, "Open")
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        self.assertEqual((ticket.agent_group, ticket.custom_purpose), (self.team, None))

    def test_a_removed_email_account_doesnt_stop_switching_off(self):
        # review of #458: off, a stale account saves; on, it's refused
        settings = frappe.get_single("HD Chatwoot Settings")
        settings.purposes_on = 0
        settings.purpose_email_accounts = f"Gone {self.cid}"
        settings.save(ignore_permissions=True)
        settings.purposes_on = 1
        with self.assertRaises(frappe.ValidationError):
            settings.save(ignore_permissions=True)

    def test_the_switch_shows_without_a_ticket_for_every_conversation(self):
        # review of #458: a manager can always switch purposes off
        import os

        path = os.path.join(
            os.path.dirname(chat_messages.__file__),
            "helpdesk/doctype/hd_chatwoot_settings/hd_chatwoot_settings.json",
        )
        with open(path) as f:
            fields = {d["fieldname"]: d for d in json.load(f)["fields"]}
        self.assertFalse(fields["purposes_on"].get("depends_on"))
        # the monthly WhatsApp warning runs with purposes off too: its setting shows
        self.assertEqual(
            fields["whatsapp_month_warning"].get("depends_on"), "messages_section"
        )

    def test_purposes_without_a_ticket_for_every_conversation_warn(self):
        # the owner, 11 Dec 2026: chats are read by purpose only on their Messages tickets
        title = "Purposes need the Messages tickets"
        with patch.object(frappe, "msgprint") as shown:
            self.settings(ticket_every_conversation=0)
        self.assertIn(title, [c.kwargs.get("title") for c in shown.call_args_list])
        # said once: a later save that changes none of the switches (Load inboxes) is quiet
        with patch.object(frappe, "msgprint") as shown:
            self.settings(ticket_every_conversation=0)
        self.assertNotIn(title, [c.kwargs.get("title") for c in shown.call_args_list])
        with patch.object(frappe, "msgprint") as shown:
            self.settings()
        self.assertNotIn(title, [c.kwargs.get("title") for c in shown.call_args_list])

    def test_without_the_tickets_a_new_chat_goes_to_a_person(self):
        # the owner, 11 Dec 2026: never the ERP support chat's questions about an error
        from helpdesk.test_utils import ai_chat_answer

        with patch.object(frappe, "msgprint"):
            self.settings(ticket_every_conversation=0)
        ai = self.say(
            "Hello", answer=ai_chat_answer("What error do you see?")["response"]
        )
        self.assertNotIn("chat", ai.jobs())
        self.assertEqual(self.public_posts(), [])
        self.assertEqual(self.row().status, "Open")

    def test_no_inbox_job_is_coming_any_more(self):
        from helpdesk import ai_engine

        # phases 32 to 35 are all built: the purpose reader, voice notes and files take models
        for job in ("inbox_reply", "inbox_purpose", "inbox_voice", "inbox_files"):
            self.assertNotIn(job, ai_engine.COMING_JOBS)


class TestReading(PurposesCase):
    def contact(self, channel: str = "Channel::Whatsapp") -> str:
        """A customer's contact on `channel`: WhatsApp proves the number, a website chat
        nothing (the bridge sets identity_verified by the channel)."""
        from helpdesk.test_utils import create_customer

        customer = create_customer(f"Gulf Traders {self.cid}").name
        make_chat_conversation(
            self.cid,
            status="Pending",
            channel=channel,
            inbox_id=3,
            hd_customer=customer,
        )
        return customer

    def test_the_reader_hears_a_new_contact_isnt_a_known_customer(self):
        # the owner, 11 Dec 2026: a first-time contact isn't a customer with an error
        prompt = self.sales_chat().prompt("inbox_purpose")
        self.assertIn(inbox_purposes.KNOWN_LINES[False], prompt)
        self.assertNotIn(inbox_purposes.KNOWN_LINES[True], prompt)

    def test_the_reader_hears_a_known_customer(self):
        self.contact()
        prompt = self.sales_chat().prompt("inbox_purpose")
        self.assertIn(inbox_purposes.KNOWN_LINES[True], prompt)

    def test_a_mail_thread_isnt_called_known_or_not(self):
        # a mail's From proves nothing, read as a thread in Messages too
        def chat(channel):
            return frappe._dict(
                row=frappe._dict(channel=channel), settings=frappe._dict()
            )

        self.assertIsNone(
            inbox_purposes.sender_known(chat(chat_messages.EMAIL_CHANNEL))
        )
        self.assertIs(inbox_purposes.sender_known(chat("Channel::Whatsapp")), False)

    def test_a_customer_not_proven_isnt_called_known(self):
        # a website visitor can type anyone's email
        self.contact("Channel::WebWidget")
        prompt = self.sales_chat(channel="Channel::WebWidget").prompt("inbox_purpose")
        self.assertIn(inbox_purposes.KNOWN_LINES[False], prompt)

    def test_the_first_message_is_read_by_its_own_job(self):
        ai = self.say(
            read=reading(
                self.sales,
                92,
                name="Anita",
                company="Gulf Traders",
                subject="ERPNext for 20 users",
            ),
            answer=reply("We implement ERPNext for traders."),
        )
        self.assertEqual(ai.jobs()[0], "inbox_purpose")
        self.assertIn("Hi, we need ERPNext for 20 users", ai.prompt("inbox_purpose"))
        self.assertIn(f"- {self.sales}: Sales chats.", ai.prompt("inbox_purpose"))
        row = self.row()
        self.assertEqual(
            (row.purpose, row.purpose_sure, row.purpose_unsure, row.language),
            (self.sales, 92, 0, "en"),
        )
        self.assertEqual((row.given_name, row.given_company), ("Anita", "Gulf Traders"))
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        self.assertEqual(
            (ticket.custom_purpose, ticket.custom_ai_purpose, ticket.subject),
            (self.sales, self.sales, "ERPNext for 20 users"),
        )

    def test_an_unsure_reading_stays_with_the_front_desk_marked(self):
        self.say(
            "Hello", read=reading(self.sales, 40), answer=reply("Hi! How can we help?")
        )
        row = self.row()
        self.assertEqual((row.purpose, row.purpose_unsure), (None, 1))
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        self.assertEqual(ticket.agent_group, self.team)
        self.assertIsNone(ticket.custom_purpose)
        # the AI's guess is kept for the accuracy count
        self.assertEqual(ticket.custom_ai_purpose, self.sales)
        self.assertIn("AI unsure", self.notes())

    def test_a_purpose_that_is_not_a_purpose_is_unsure(self):
        self.say(read=reading("Weather", 99), answer=reply("Hi!"))
        self.assertEqual((self.row().purpose, self.row().purpose_unsure), (None, 1))

    def test_an_unreadable_reading_leaves_the_chat_with_the_front_desk(self):
        self.say(read=None, answer=reply("We implement ERPNext for traders."))
        row = self.row()
        self.assertTrue(row.purpose_unsure)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "agent_group"), self.team
        )
        # the fallback purpose's AI still answers
        self.assertTrue(self.public_posts())

    def test_a_routing_failure_leaves_the_chat_with_the_front_desk(self):
        with patch.object(
            inbox_purposes, "route", side_effect=frappe.ValidationError("broken")
        ):
            self.sales_chat()
        row = self.row()
        # the message is kept, the ticket stays with the front desk, and the AI still answers
        self.assertTrue(
            frappe.db.exists(chat_messages.MESSAGE, {"chatwoot_message_id": self.mid})
        )
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "agent_group"), self.team
        )
        self.assertFalse(row.purpose)
        self.assertTrue(self.public_posts())

    def test_a_routing_failure_with_the_fallback_off_goes_to_a_person(self):
        # review of #458 had the bridge answer first here; the owner, 11 Dec 2026: never the ERP
        # support chat's questions about an error, so the fallback's Off mode: a person, without
        # an AI word
        frappe.db.set_value(PURPOSE, self.other, "ai_mode", "Off")
        with patch.object(
            inbox_purposes, "route", side_effect=frappe.ValidationError("broken")
        ):
            ai = self.sales_chat()
        row = self.row()
        self.assertFalse(row.purpose)
        self.assertNotIn("chat", ai.jobs())
        self.assertEqual(self.public_posts(), [])
        self.assertEqual(row.status, "Open")

    def test_read_again_sees_the_newest_messages(self):
        # review of #458: five greetings, then the question that makes the purpose clear
        for i in range(5):
            self.say(
                f"Hello {i}",
                read=reading("", 0),
                answer=reply("Hi! How can we help?"),
                message_id=self.mid + i,
            )
        self.say(
            "We want a quote for ERPNext",
            read=reading("", 0),
            answer=reply("Happy to help."),
            message_id=self.mid + 5,
        )
        ticket = str(self.row().hd_ticket)
        first = inbox_purposes.ticket_texts(self.chat(), ticket)
        again = inbox_purposes.ticket_texts(self.chat(), ticket, again=True)
        self.assertNotIn("quote", " ".join(first))
        self.assertIn("quote", " ".join(again))
        self.assertIn("Hello 0", " ".join(again))
        self.assertEqual(len(again), inbox_purposes.READ_MESSAGES)

    def test_a_new_reading_replaces_the_old_suggestion(self):
        # review of #458: an Off purpose read later leaves no earlier suggestion to "Do it"
        self.sales_chat()
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        chat = self.chat()
        chat.set_values({"ai_suggestion": "close_spam"})
        inbox_purposes.apply_reading(
            chat, str(chat.row.hd_ticket), reading(self.sales, 90)
        )
        self.assertFalse(self.row().ai_suggestion)

    def test_an_unsure_chat_is_read_again_from_the_next_message(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi! How can we help?"))
        self.sales_chat(message_id=self.mid + 1)
        row = self.row()
        self.assertEqual((row.purpose, row.purpose_reads), (self.sales, 2))
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "agent_group"),
            self.sales_team,
        )
        self.assertEqual(self.assignees(), [self.bde])

    def test_a_sure_purpose_is_not_read_again(self):
        self.sales_chat()
        ai = self.sales_chat(message_id=self.mid + 1)
        self.assertNotIn("inbox_purpose", ai.jobs())

    def test_reading_stops_after_three_tries(self):
        for n in range(4):
            ai = self.say(
                "Hello",
                read=reading("", 0),
                answer=reply("Hi!"),
                message_id=self.mid + n,
            )
        self.assertNotIn("inbox_purpose", ai.jobs())
        self.assertEqual(self.row().purpose_reads, 3)

    def test_not_read_again_once_a_person_replied(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        self.send(
            message_id=self.mid + 1,
            message_type="outgoing",
            sender_type="user",
            content="Hello, Hari here.",
        )
        frappe.db.set_value(
            chat_messages.MESSAGE,
            {"chatwoot_message_id": self.mid + 1},
            "hd_ticket",
            self.row().hd_ticket,
        )
        ai = self.sales_chat(message_id=self.mid + 2, status="open")
        self.assertNotIn("inbox_purpose", ai.jobs())


class TestRouting(PurposesCase):
    def test_the_purpose_sets_the_team_type_and_priority(self):
        kind = make_ticket_type(f"Sales lead {self.cid}")
        frappe.db.set_value(
            PURPOSE, self.sales, {"ticket_type": kind, "priority": "High"}
        )
        self.sales_chat()
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        self.assertEqual(
            (ticket.agent_group, ticket.ticket_type, ticket.priority),
            (self.sales_team, kind, "High"),
        )
        # the front desk's rule assignment made way for the sales team's person
        self.assertEqual(self.assignees(), [self.bde])

    def test_the_least_busy_person_working_today(self):
        busy = agent(f"busy-{self.cid}@example.com", "Busy", "Bee")
        away = agent(f"away-{self.cid}@example.com", "Away", "Bee")
        make_team(self.sales_team, [busy, self.bde, away])
        make_hd_leave(away, nowdate(), add_days(nowdate(), 2))
        frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": self.bde,
                "reference_type": "HD Ticket",
                "description": "Another chat",
                "status": "Open",
            }
        ).insert(ignore_permissions=True)
        self.sales_chat()
        self.assertEqual(self.assignees(), [busy])

    def test_a_returning_contact_goes_back_to_their_person(self):
        earlier = make_chat_conversation(
            self.cid + 1, chatwoot_contact_id=77, channel="Channel::Whatsapp"
        )
        self.keep_reply(earlier.name, self.hr, days_ago=10)
        self.sales_chat()
        self.assertEqual(self.assignees(), [self.hr])

    def test_not_after_the_returning_days(self):
        earlier = make_chat_conversation(
            self.cid + 1, chatwoot_contact_id=77, channel="Channel::Whatsapp"
        )
        self.keep_reply(earlier.name, self.hr, days_ago=40)
        self.sales_chat()
        self.assertEqual(self.assignees(), [self.bde])

    def test_not_while_that_person_is_on_leave(self):
        earlier = make_chat_conversation(
            self.cid + 1, chatwoot_contact_id=77, channel="Channel::Whatsapp"
        )
        self.keep_reply(earlier.name, self.hr, days_ago=3)
        make_hd_leave(self.hr, nowdate(), nowdate())
        self.sales_chat()
        self.assertEqual(self.assignees(), [self.bde])

    def test_a_salesperson_may_take_a_messages_chat(self):
        seller = make_sales_employee(f"seller-{self.cid}@example.com", "Sam Seller")
        make_team(self.sales_team, [seller])
        self.sales_chat()
        self.assertEqual(self.assignees(), [seller])

    def test_a_salesperson_still_gets_no_support_ticket(self):
        from helpdesk.test_utils import make_ticket
        from helpdesk.utils import add_assignment

        seller = make_sales_employee(f"seller-{self.cid}@example.com", "Sam Seller")
        ticket = make_ticket(subject="An ERP problem")
        with self.assertRaises(frappe.ValidationError):
            add_assignment(
                {"assign_to": [seller], "doctype": "HD Ticket", "name": str(ticket)},
                ignore_permissions=True,
            )

    def test_a_persons_own_assignment_stays_when_read_again(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        ticket = str(self.row().hd_ticket)
        helper = agent(f"helper-{self.cid}@example.com", "Hel", "Per")
        frappe.set_user(helper)
        from helpdesk.utils import add_assignment

        add_assignment(
            {"assign_to": [helper], "doctype": "HD Ticket", "name": ticket},
            ignore_permissions=True,
        )
        frappe.set_user("Administrator")
        self.sales_chat(message_id=self.mid + 1)
        self.assertIn(helper, self.assignees())
        self.assertNotIn(self.bde, self.assignees())

    def keep_reply(self, conversation: str, author: str, days_ago: int):
        frappe.get_doc(
            {
                "doctype": chat_messages.MESSAGE,
                "conversation": conversation,
                "chatwoot_message_id": self.mid + 500,
                "direction": "Out",
                "sender_type": "Staff",
                "author": author,
                "kind": "Text",
                "content": "Happy to help.",
                "sent_at": add_days(now_datetime(), -days_ago),
            }
        ).insert(ignore_permissions=True)


class TestWaitingChats(PurposesCase):
    """A chat that came in while its purpose had no team (or no front desk was set) went to
    nobody; a team set later reaches it (the owner, 18 Dec 2026: "change it so old chats get
    assigned")."""

    JOB = "helpdesk.inbox_purposes.route_waiting"

    def setUp(self):
        super().setUp()
        # no front desk: a chat of a purpose without a team goes to nobody
        self.settings(messages_team="")
        self.partner = self.purpose("Partner")

    def waiting_chat(self, purpose=None, sure=92):
        self.say(
            "We would like to resell ERPNext",
            read=reading(purpose or self.partner, sure),
            answer=reply("Thanks!"),
        )
        self.assertEqual(self.assignees(), [])
        self.assertFalse(self.ticket().agent_group)

    def give_team(self, purpose: str, team: str):
        doc = frappe.get_doc(PURPOSE, purpose)
        doc.team = team
        doc.save(ignore_permissions=True)

    def test_a_team_set_on_the_purpose_reaches_its_waiting_chat(self):
        self.waiting_chat()
        self.give_team(self.partner, self.hr_team)
        self.assertEqual(self.ticket().agent_group, self.hr_team)
        self.assertEqual(self.assignees(), [self.hr])
        self.assertIn("came in before its team was set", self.notes())

    def test_a_chat_a_person_took_stays_with_them(self):
        from helpdesk.utils import add_assignment

        self.waiting_chat()
        helper = agent(f"helper-{self.cid}@example.com", "Hel", "Per")
        frappe.set_user(helper)
        add_assignment(
            {"assign_to": [helper], "doctype": "HD Ticket", "name": self.ticket().name},
            ignore_permissions=True,
        )
        frappe.set_user("Administrator")
        self.give_team(self.partner, self.hr_team)
        self.assertEqual(self.assignees(), [helper])
        self.assertFalse(self.ticket().agent_group)

    def test_a_closed_chat_is_left_alone(self):
        self.waiting_chat()
        frappe.db.set_value("HD Ticket", self.ticket().name, "status", "Closed")
        self.give_team(self.partner, self.hr_team)
        self.assertEqual(self.assignees(), [])

    def test_spam_is_left_alone(self):
        spam = self.purpose("Junk", routing=inbox_purposes.SPAM)
        self.waiting_chat(spam, 97)
        self.give_team(spam, self.hr_team)
        self.assertEqual(self.assignees(), [])
        self.assertEqual(inbox_purposes.route_waiting(purpose=spam), 0)

    def test_a_team_set_queues_the_routing_and_a_team_cleared_doesnt(self):
        with patch(self.JOB) as job:
            self.give_team(self.partner, self.hr_team)
            job.assert_called_once_with(purpose=self.partner, front_desk=False)
            job.reset_mock()
            self.give_team(self.partner, "")
            job.assert_not_called()

    def test_nothing_is_queued_while_purposes_are_off(self):
        self.settings(purposes_on=0, messages_team="")
        with patch(self.JOB) as job:
            self.give_team(self.partner, self.hr_team)
            self.settings(purposes_on=0, messages_team=self.team)
        job.assert_not_called()

    def test_the_front_desk_set_reaches_an_unsure_chat(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        self.assertEqual(self.assignees(), [])
        self.settings(messages_team=self.team)
        self.assertEqual(self.ticket().agent_group, self.team)
        self.assertEqual(len(self.assignees()), 1)

    def test_the_front_desk_set_reaches_a_chat_of_a_purpose_without_a_team(self):
        self.waiting_chat()
        self.settings(messages_team=self.team)
        self.assertEqual(self.ticket().agent_group, self.team)
        self.assertEqual(len(self.assignees()), 1)

    def test_the_purpose_used_when_unsure_reaches_an_unsure_chat(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        self.assertEqual(self.assignees(), [])
        self.give_team(self.other, self.hr_team)
        self.assertEqual(self.ticket().agent_group, self.hr_team)
        self.assertEqual(self.assignees(), [self.hr])

    def test_a_returning_contact_goes_to_their_person(self):
        self.waiting_chat()
        earlier = make_chat_conversation(
            self.cid + 1, chatwoot_contact_id=77, channel="Channel::Whatsapp"
        )
        frappe.get_doc(
            {
                "doctype": chat_messages.MESSAGE,
                "conversation": earlier.name,
                "chatwoot_message_id": self.mid + 500,
                "direction": "Out",
                "sender_type": "Staff",
                "author": self.bde,
                "kind": "Text",
                "content": "Happy to help.",
                "sent_at": add_days(now_datetime(), -3),
            }
        ).insert(ignore_permissions=True)
        self.give_team(self.partner, self.hr_team)
        self.assertEqual(self.assignees(), [self.bde])

    def test_an_older_chat_that_cant_go_anywhere_doesnt_keep_a_newer_one_out(self):
        self.say(
            "We would like to resell ERPNext",
            read=reading(self.partner, 92),
            answer=reply("Thanks!"),
            conversation_id=self.cid + 1,
            message_id=self.mid + 1,
            contact_id=88,
            name="Ravi Kumar",
            phone="+971500000088",
        )
        older = str(get_chat_conversation(self.cid + 1).hd_ticket)
        frappe.db.set_value(
            "HD Ticket",
            older,
            "creation",
            add_days(now_datetime(), -1),
            update_modified=False,
        )
        self.waiting_chat()
        newer = str(self.ticket().name)
        real = inbox_purposes.route_one_waiting

        def route_one(conversation, ticket):
            # the older one stands for a chat whose team has nobody working today
            return 0 if ticket == older else real(conversation, ticket)

        # one routed per run, one looked at per page: the older one alone filled the run before
        with patch.object(inbox_purposes, "WAITING_CAP", 1), patch.object(
            inbox_purposes, "WAITING_PAGE", 1
        ), patch.object(
            inbox_purposes, "route_one_waiting", side_effect=route_one
        ) as routed:
            self.give_team(self.partner, self.hr_team)
        self.assertEqual([c.args[1] for c in routed.call_args_list], [older, newer])
        self.assertEqual(self.assignees(), [self.hr])

    def test_a_run_the_database_undid_stops_and_leaves_the_chats(self):
        from pymysql.err import OperationalError

        self.waiting_chat()
        frappe.db.set_value(PURPOSE, self.partner, "team", self.hr_team)

        def rollback(save_point=None, **kwargs):
            if save_point:
                # the savepoint went with the transaction
                raise OperationalError(1305, "SAVEPOINT route_waiting does not exist")

        failures = (
            # a deadlock: MariaDB undid the transaction
            OperationalError(1213, "Deadlock found when trying to get lock"),
            # anything else, after which the savepoint is gone too
            RuntimeError("lost the connection"),
        )
        for failure in failures:
            with self.subTest(failure=failure), patch.object(
                inbox_purposes, "route_one_waiting", side_effect=failure
            ), patch.object(frappe.db, "rollback", side_effect=rollback) as undo, patch(
                "frappe.log_error"
            ) as logged:
                self.assertEqual(inbox_purposes.route_waiting(purpose=self.partner), 0)
                # the whole transaction rolled back once more, for Frappe's own after-commit work
                undo.assert_any_call()
                self.assertEqual(logged.call_count, 1)
                self.assertIn("the run was undone", logged.call_args.kwargs["title"])
        self.assertEqual(self.assignees(), [])

    def test_the_patch_routes_the_waiting_chats(self):
        from helpdesk.patches.v16_0_3 import purpose_waiting_chats

        self.waiting_chat()
        frappe.db.set_value(PURPOSE, self.partner, "team", self.hr_team)
        purpose_waiting_chats.execute()
        self.assertEqual(self.assignees(), [self.hr])
        # once is enough: it has its person now
        self.assertEqual(inbox_purposes.route_all_waiting(), 0)

    def test_the_patch_does_nothing_without_teams_or_with_purposes_off(self):
        self.waiting_chat()
        self.assertEqual(inbox_purposes.route_all_waiting(), 0)
        self.settings(purposes_on=0, messages_team="")
        frappe.db.set_value(PURPOSE, self.partner, "team", self.hr_team)
        self.assertEqual(inbox_purposes.route_all_waiting(), 0)
        self.assertEqual(self.assignees(), [])


class TestSupportAndSpam(PurposesCase):
    def setUp(self):
        super().setUp()
        self.support = self.purpose(
            "Support", routing="Move to Support", ai_mode="Automatic"
        )
        self.spam = self.purpose("Spam", routing="Close as spam", ai_mode="Automatic")

    def known_customer(self):
        from helpdesk.test_utils import create_customer

        customer = create_customer(f"Gulf Traders {self.cid}").name
        make_chat_conversation(
            self.cid,
            status="Pending",
            channel="Channel::Whatsapp",
            inbox_id=3,
            hd_customer=customer,
            identity_verified=1,
        )
        return customer

    def test_a_known_customers_support_chat_moves_to_support(self):
        customer = self.known_customer()
        ai = self.say(
            "Our invoice print is broken", read=reading(self.support, 95), answer=None
        )
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        self.assertEqual(ticket.custom_section, "Support")
        self.assertEqual(
            self.public_posts()[-1],
            f"Our support team for {customer} has this now and will update you here.",
        )
        self.assertTrue(self.row().ai_stopped)
        # the AI receptionist says nothing more
        self.assertNotIn("inbox_reply", ai.jobs())

    def test_an_unknown_contacts_support_chat_stays_in_messages(self):
        self.say("My ERP is broken", read=reading(self.support, 95), answer=reply("Hi"))
        ticket = frappe.get_doc("HD Ticket", self.row().hd_ticket)
        self.assertEqual(
            (ticket.custom_section, ticket.agent_group), ("Messages", self.team)
        )

    def test_suggest_mode_suggests_the_move_for_one_click(self):
        frappe.db.set_value(PURPOSE, self.support, "ai_mode", "Suggest")
        self.known_customer()
        self.say(
            "Our invoice print is broken",
            read=reading(self.support, 95),
            answer=reply("Which invoice?", step="question"),
        )
        row = self.row()
        self.assertEqual(row.ai_suggestion, "Move to Support")
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "custom_section"),
            "Messages",
        )
        self.assertEqual(api.accept_suggestion(row.name), {"done": "Move to Support"})
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "custom_section"), "Support"
        )
        self.assertFalse(self.row().ai_suggestion)

    def test_spam_is_closed_by_the_ai(self):
        ai = self.say("Win a free iPhone!!!", read=reading(self.spam, 97))
        row = self.row()
        self.assertTrue(row.spam)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "status"), "Closed"
        )
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts(), [])

    def test_spam_in_off_mode_is_left_to_people(self):
        frappe.db.set_value(PURPOSE, self.spam, "ai_mode", "Off")
        self.say("Win a free iPhone!!!", read=reading(self.spam, 97))
        row = self.row()
        self.assertFalse(row.spam)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "status"), "Open"
        )
        # nobody is given a spam chat; it waits with the front desk
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "agent_group"), self.team
        )


class FakeLeads:
    """TBO Smart's hub leads API (lead_api): `found` for the duplicate check."""

    def __init__(self, found=None, refuse=None):
        self.found = found or []
        self.refuse = refuse
        self.calls = []

    def __call__(self, owner, method, post=False, **params):
        self.calls.append({"owner": owner, "method": method, **params})
        if method == "find_duplicate_leads":
            return self.found
        if method == "create_lead":
            if self.refuse:
                raise self.refuse
            return {"name": "LD-0001"}
        return {}

    def made(self) -> list[dict]:
        return [c for c in self.calls if c["method"] == "create_lead"]


class TestSales(PurposesCase):
    def setUp(self):
        super().setUp()
        enable_leads()
        frappe.db.set_value(PURPOSE, self.sales, "creates_lead", 1)

    def chat_with(self, leads, **o):
        with patch(LEAD_API, leads):
            return self.sales_chat(**o)

    def test_a_sales_chat_makes_one_lead_owned_by_the_person_in_it(self):
        leads = FakeLeads()
        self.chat_with(leads)
        self.chat_with(leads, message_id=self.mid + 1)
        made = leads.made()
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]["owner"], self.bde)
        self.assertEqual(
            made[0]["data"],
            {
                "lead_name": "Anita",
                "company_name": "Gulf Traders",
                "email_id": "",
                "mobile_no": PHONE,
                "source": "WhatsApp",
                "lead_owner": self.bde,
            },
        )
        # the duplicate check by phone and email came first, as the owner
        self.assertEqual(leads.calls[0]["method"], "find_duplicate_leads")
        self.assertEqual(leads.calls[0]["phone"], PHONE)
        # the lead's timeline gets the chat
        note = next(c for c in leads.calls if c["method"] == "add_note")
        self.assertEqual(note["name"], "LD-0001")
        self.assertIn(f"/helpdesk/messages?c={self.row().name}", note["note"])
        row = self.row()
        self.assertEqual((row.erp_lead, row.lead_owner), ("LD-0001", self.bde))
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "custom_erp_lead"),
            "LD-0001",
        )

    def test_an_existing_lead_is_linked_not_made_again(self):
        leads = FakeLeads(found=[{"name": "LD-0009", "matched_on": ["phone"]}])
        self.chat_with(leads)
        self.assertEqual(leads.made(), [])
        self.assertEqual(self.row().erp_lead, "LD-0009")

    def test_a_lead_with_only_the_same_company_is_no_duplicate(self):
        leads = FakeLeads(found=[{"name": "LD-0009", "matched_on": ["company"]}])
        self.chat_with(leads)
        self.assertEqual(len(leads.made()), 1)

    def test_without_a_phone_or_email_the_lead_waits_for_one(self):
        leads = FakeLeads()
        self.chat_with(leads, channel="Channel::Instagram", phone="")
        self.assertEqual(leads.made(), [])
        self.assertIn("No ERP lead yet", self.notes())
        # the AI collects an email in its next answer: the lead follows
        self.chat_with(
            leads,
            message_id=self.mid + 1,
            channel="Channel::Instagram",
            phone="",
            answer=reply(
                "Thank you, Anita.",
                details={
                    "Name": "Anita",
                    "Company": "Gulf Traders",
                    "What they need": "anita@gulf.example",
                },
            ),
        )
        self.assertEqual(len(leads.made()), 1)
        self.assertEqual(leads.made()[0]["data"]["email_id"], "anita@gulf.example")

    def test_the_erp_sites_refusal_is_noted(self):
        leads = FakeLeads(refuse=Exception("Possible duplicate of LD-0003 (Anil)"))
        self.chat_with(leads)
        self.assertFalse(self.row().erp_lead)
        self.assertIn("Possible duplicate of LD-0003", self.notes())

    def test_suggest_mode_offers_the_lead_for_one_click(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Suggest")
        leads = FakeLeads()
        self.chat_with(leads)
        self.assertEqual(leads.made(), [])
        self.assertEqual(self.row().ai_suggestion, "Create lead")
        with patch(LEAD_API, leads):
            api.create_lead(self.row().name)
        self.assertEqual(self.row().erp_lead, "LD-0001")
        self.assertEqual(leads.made()[0]["owner"], self.bde)

    def test_leads_off_makes_none(self):
        frappe.db.set_single_value("HD CRM Settings", "enable_leads", 0)
        leads = FakeLeads()
        self.chat_with(leads)
        self.assertEqual(leads.calls, [])
        self.assertIn("leads are off", self.notes())


class TestJobs(PurposesCase):
    def setUp(self):
        super().setUp()
        self.jobs = self.purpose(
            "Jobs",
            team=self.hr_team,
            ai_mode="Automatic",
            keeps_cv=1,
            team_only=1,
            knowledge_purpose="Jobs",
        )
        self.front = agent(f"front-{self.cid}@example.com", "Fran", "Desk")
        make_team(self.team, [self.front])

    def job_chat(self, **o):
        return self.say(
            "Do you have a vacancy for an accountant?",
            read=reading(self.jobs, 90),
            answer=reply("We have one opening for an accountant."),
            **o,
        )

    def cv(self) -> str:
        """The customer's CV, as Messages keeps a file: a private File on their message."""
        message = frappe.get_doc(
            chat_messages.MESSAGE, {"chatwoot_message_id": self.mid}
        )
        file = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": f"cv-{self.cid}.txt",
                "is_private": 1,
                "content": b"Hari's CV: ten years of accounts.",
                "attached_to_doctype": chat_messages.MESSAGE,
                "attached_to_name": message.name,
            }
        ).insert(ignore_permissions=True)
        message.append(
            "files",
            {"file_type": "File", "file": file.file_url, "file_name": file.file_name},
        )
        message.save(ignore_permissions=True)
        return file.file_url

    def ticket_files(self) -> list[str]:
        return frappe.get_all(
            "File",
            filters={
                "attached_to_doctype": "HD Ticket",
                "attached_to_name": str(self.row().hd_ticket),
            },
            pluck="file_url",
        )

    def test_the_cv_is_kept_on_the_ticket(self):
        self.job_chat()
        url = self.cv()
        inbox_purposes.files_copied(
            frappe.get_doc(chat_messages.MESSAGE, {"chatwoot_message_id": self.mid})
        )
        self.assertEqual(self.ticket_files(), [url])
        # once
        self.assertEqual(inbox_purposes.keep_files(self.chat()), 0)

    def test_a_purpose_that_keeps_no_cv_leaves_files_in_the_chat(self):
        self.sales_chat()
        self.cv()
        self.assertEqual(inbox_purposes.keep_files(self.chat()), 0)
        self.assertEqual(self.ticket_files(), [])

    def test_only_the_team_sees_job_chats(self):
        self.job_chat()
        row = self.row()
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        frappe.set_user(self.front)
        self.assertNotIn(row.name, self.listed())
        with self.assertRaises(frappe.PermissionError):
            api.get_conversation(row.name)
        self.assertFalse(
            frappe.has_permission("HD Ticket", doc=ticket, user=self.front)
        )
        self.assertFalse(
            frappe.has_permission(chat_messages.CONVERSATION, doc=row, user=self.front)
        )
        self.assertNotIn(
            str(ticket.name), frappe.get_list("HD Ticket", pluck="name", limit=0)
        )
        frappe.set_user(self.hr)
        self.assertIn(row.name, self.listed())
        self.assertTrue(frappe.has_permission("HD Ticket", doc=ticket, user=self.hr))
        frappe.set_user("Administrator")

    def test_with_purposes_off_no_purpose_hides_anything(self):
        self.job_chat()
        self.assertIn(self.jobs, inbox_purposes.hidden_purposes(self.front))
        self.settings(purposes_on=0)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        self.assertEqual(inbox_purposes.hidden_purposes(self.front), [])
        self.assertIsNone(inbox_purposes.ticket_condition(self.front, None))

    def later_sales_ticket(self) -> tuple[str, str]:
        """A job chat whose ticket closed, then a sales question on the same chat: (the job
        ticket, the sales ticket)."""
        self.job_chat()
        jobs_ticket = str(self.row().hd_ticket)
        frappe.db.set_value(
            "HD Ticket",
            jobs_ticket,
            {"status": "Closed", "status_category": "Resolved"},
        )
        self.sales_chat(message_id=self.mid + 1)
        sales_ticket = str(self.row().hd_ticket)
        self.assertNotEqual(jobs_ticket, sales_ticket)
        self.assertEqual(self.row().purpose, self.sales)
        return jobs_ticket, sales_ticket

    def test_an_earlier_job_ticket_stays_hidden_after_the_chat_moves_on(self):
        # review of #458: the chat's purpose is Sales now; the job ticket's messages stay HR's
        jobs_ticket, sales_ticket = self.later_sales_ticket()
        url = self.cv()
        job_message = frappe.get_doc(
            chat_messages.MESSAGE, {"chatwoot_message_id": self.mid}
        )
        file = frappe.get_doc("File", {"file_url": url})
        try:
            frappe.set_user(self.front)
            texts = [
                m["text"] for m in api.get_conversation(self.row().name)["messages"]
            ]
            self.assertIn("Hi, we need ERPNext for 20 users", texts)
            self.assertNotIn("Do you have a vacancy for an accountant?", texts)
            self.assertFalse(
                frappe.has_permission(
                    chat_messages.MESSAGE, doc=job_message, user=self.front
                )
            )
            self.assertFalse(frappe.has_permission("File", doc=file, user=self.front))
            listed = frappe.get_list(
                chat_messages.MESSAGE,
                filters={"conversation": self.row().name},
                pluck="name",
                limit=0,
            )
            self.assertNotIn(job_message.name, listed)
            self.assertTrue(listed)
            self.assertNotIn(
                jobs_ticket,
                [t["name"] for t in api.get_conversation(self.row().name)["earlier"]],
            )
            # the ticket page's chat of the sales ticket leaves the job ticket out too
            frappe.set_user(self.bde)
            chat = api.get_ticket_chat(sales_ticket)["chat"]
            self.assertNotIn(
                "Do you have a vacancy for an accountant?",
                [m["text"] for m in chat["messages"]],
            )
            # HR still sees all of it
            frappe.set_user(self.hr)
            texts = [
                m["text"] for m in api.get_conversation(self.row().name)["messages"]
            ]
            self.assertIn("Do you have a vacancy for an accountant?", texts)
        finally:
            frappe.set_user("Administrator")

    def test_a_customers_manager_doesnt_see_a_job_ticket_of_theirs(self):
        # review of #458: the purpose's rule comes before a customer manager's access
        from helpdesk.test_utils import (
            add_contact_in_customer,
            create_contact,
            create_customer,
            make_customer_ticket,
        )

        manager = create_contact("Mona", f"mona-{self.cid}@example.com")
        customer = create_customer(f"Gulf Jobs {self.cid}")
        add_contact_in_customer(customer, manager["contact"], is_manager=True)
        self.job_chat()
        jobs_ticket = str(self.row().hd_ticket)
        frappe.db.set_value("HD Ticket", jobs_ticket, "customer", customer.name)
        other = make_customer_ticket(customer.name, "An ERP question")
        doc = frappe.get_doc("HD Ticket", jobs_ticket)
        user = manager["user"]
        self.assertFalse(frappe.has_permission("HD Ticket", doc=doc, user=user))
        self.assertTrue(
            frappe.has_permission(
                "HD Ticket", doc=frappe.get_doc("HD Ticket", other), user=user
            )
        )
        try:
            frappe.set_user(user)
            names = frappe.get_list("HD Ticket", pluck="name", limit=0)
        finally:
            frappe.set_user("Administrator")
        self.assertNotIn(jobs_ticket, [str(n) for n in names])
        self.assertIn(str(other), [str(n) for n in names])

    def test_a_machines_assignment_outside_the_new_team_goes(self):
        # review of #458: routed to HR with nobody free there, the front desk's rule's
        # assignment goes; a person's own stays
        from helpdesk.test_utils import make_ticket
        from helpdesk.utils import add_assignment

        def assigned(name):
            return frappe.get_all(
                "ToDo",
                filters={
                    "reference_type": "HD Ticket",
                    "reference_name": name,
                    "status": "Open",
                },
                pluck="allocated_to",
            )

        jobs = inbox_purposes.get(self.jobs)
        for by, stays in (("Administrator", False), (self.bde, True)):
            ticket = make_ticket(subject=f"A job question {by}")
            name = str(getattr(ticket, "name", ticket))
            add_assignment(
                {"assign_to": [self.front], "doctype": "HD Ticket", "name": name},
                ignore_permissions=True,
            )
            frappe.db.set_value(
                "ToDo",
                {"reference_type": "HD Ticket", "reference_name": name},
                "assigned_by",
                by,
            )
            inbox_purposes.place(
                name, self.hr_team, jobs, None, {"custom_purpose": self.jobs}
            )
            self.assertEqual(self.front in assigned(name), stays, by)

    def test_files_are_kept_by_the_purpose_of_their_ticket(self):
        # review of #458: a job ticket's CV is kept on it, though the chat is a sales one now
        jobs_ticket, _sales = self.later_sales_ticket()
        url = self.cv()
        inbox_purposes.files_copied(
            frappe.get_doc(chat_messages.MESSAGE, {"chatwoot_message_id": self.mid})
        )
        self.assertIn(
            url,
            frappe.get_all(
                "File",
                filters={
                    "attached_to_doctype": "HD Ticket",
                    "attached_to_name": jobs_ticket,
                },
                pluck="file_url",
            ),
        )

    def test_with_purposes_off_no_cv_is_kept_on_the_ticket(self):
        # review of #458: switched off, the message's own copy only
        self.job_chat()
        self.cv()
        self.settings(purposes_on=0)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        inbox_purposes.files_copied(
            frappe.get_doc(chat_messages.MESSAGE, {"chatwoot_message_id": self.mid})
        )
        self.assertEqual(self.ticket_files(), [])

    def test_earlier_tickets_keep_a_job_ticket_given_to_the_person(self):
        # review of #458: the ticket's own rule, its assignment included
        from helpdesk.utils import add_assignment

        jobs_ticket, _sales = self.later_sales_ticket()
        add_assignment(
            {"assign_to": [self.front], "doctype": "HD Ticket", "name": jobs_ticket},
            ignore_permissions=True,
        )
        try:
            frappe.set_user(self.front)
            earlier = api.get_conversation(self.row().name)["earlier"]
        finally:
            frappe.set_user("Administrator")
        self.assertIn(jobs_ticket, [t["name"] for t in earlier])

    def test_summarise_leaves_an_earlier_job_ticket_out(self):
        # review of #458: the summary reads only the messages the person may see
        self.later_sales_ticket()
        ai = FakeAI()
        try:
            frappe.set_user(self.front)
            with patch(SUMMARY_AI, ai), patch(AI_CONFIGURED, return_value=True):
                api.summarise(self.row().name)
        finally:
            frappe.set_user("Administrator")
        prompt = ai.prompt("summary")
        self.assertIn("ERPNext for 20 users", prompt)
        self.assertNotIn("vacancy for an accountant", prompt)

    def test_a_job_ticket_an_agent_raised_stays_in_their_list(self):
        # review of #458: the list keeps what has_permission opens
        self.job_chat()
        ticket = str(self.row().hd_ticket)
        frappe.db.set_value("HD Ticket", ticket, "raised_by", self.front)
        try:
            frappe.set_user(self.front)
            names = [
                str(n) for n in frappe.get_list("HD Ticket", pluck="name", limit=0)
            ]
        finally:
            frappe.set_user("Administrator")
        self.assertIn(ticket, names)

    def test_a_routing_failure_on_a_new_ticket_doesnt_use_the_earlier_purpose(self):
        # review of #458: the job ticket's purpose and details, restored by the rollback, aren't
        # the new ticket's: the fallback's mode answers without them (the owner, 11 Dec 2026),
        # and the next message is read again
        self.job_chat()
        jobs_ticket = str(self.row().hd_ticket)
        frappe.db.set_value(
            chat_messages.CONVERSATION,
            self.row().name,
            "details",
            json.dumps({"Name": "Ravi Applicant"}),
        )
        frappe.db.set_value(
            "HD Ticket",
            jobs_ticket,
            {"status": "Closed", "status_category": "Resolved"},
        )
        frappe.db.set_value(PURPOSE, self.other, "ask_for", "Name")
        with patch.object(
            inbox_purposes, "route", side_effect=frappe.ValidationError("broken")
        ):
            ai = self.sales_chat(message_id=self.mid + 1)
        row = self.row()
        new_ticket = str(row.hd_ticket)
        self.assertNotEqual(new_ticket, jobs_ticket)
        self.assertEqual((row.purpose, row.details), (None, None))
        prompt = ai.prompt("inbox_reply")
        self.assertIn(f"Purpose of this chat: {self.other}", prompt)
        self.assertNotIn("Ravi Applicant", prompt)
        self.assertNotIn("chat", ai.jobs())
        # read again from the next message
        self.sales_chat(message_id=self.mid + 2)
        row = self.row()
        self.assertEqual((row.purpose, row.purpose_ticket), (self.sales, new_ticket))

    def test_a_failed_read_again_keeps_the_tickets_purpose(self):
        # review of #458: the same ticket's purpose stays, and its mode answers
        self.job_chat()
        chat = self.chat()
        chat.set_values({"purpose_reads": 0})
        with patch.object(
            inbox_purposes, "route", side_effect=frappe.ValidationError("broken")
        ), patch.object(
            inbox_purposes, "needs_reading", return_value=True
        ), patch.object(
            ai_receptionist, "take_turn"
        ) as turn:
            self.say(
                "And the salary?", read=reading(self.jobs, 90), message_id=self.mid + 1
            )
        self.assertEqual(self.row().purpose, self.jobs)
        turn.assert_called_once()

    def test_a_person_moving_the_chat_takes_everyone_outside_the_team_off(self):
        # review of #458: nobody free in HR, a person's change still takes the others off,
        # their own assignments too
        from helpdesk.utils import add_assignment

        self.sales_chat()
        name = str(self.row().hd_ticket)
        add_assignment(
            {"assign_to": [self.front], "doctype": "HD Ticket", "name": name},
            ignore_permissions=True,
        )
        frappe.db.set_value(
            "ToDo",
            {"reference_name": name, "allocated_to": self.front},
            "assigned_by",
            self.bde,
        )
        with patch.object(
            inbox_purposes, "team_person", return_value=None
        ), patch.object(inbox_purposes, "returning_person", return_value=None):
            api.set_purpose(self.row().name, self.jobs)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", name, "agent_group"), self.hr_team
        )
        self.assertNotIn(self.front, self.assignees())
        self.assertNotIn(self.bde, self.assignees())

    def test_the_open_assignment_itself_is_withdrawn(self):
        # review of #458: Frappe's remove by person may pick a finished ToDo of theirs
        from helpdesk.test_utils import make_ticket
        from helpdesk.utils import add_assignment

        ticket = make_ticket(subject="A job question")
        name = str(getattr(ticket, "name", ticket))
        add_assignment(
            {"assign_to": [self.front], "doctype": "HD Ticket", "name": name},
            ignore_permissions=True,
        )
        done = frappe.get_doc(
            {
                "doctype": "ToDo",
                "allocated_to": self.front,
                "reference_type": "HD Ticket",
                "reference_name": name,
                "status": "Closed",
                "description": "An earlier step, done",
            }
        ).insert(ignore_permissions=True)
        # the finished one was edited after the open one was made
        frappe.db.set_value(
            "ToDo",
            done.name,
            "modified",
            now_datetime() + timedelta(minutes=5),
            update_modified=False,
        )
        # the clean-up itself: the move's team rule may reopen finished ToDos on its own
        inbox_purposes.drop_outsiders(name, self.hr_team)
        self.assertEqual(frappe.db.get_value("ToDo", done.name, "status"), "Closed")
        self.assertFalse(
            frappe.db.exists(
                "ToDo",
                {"reference_name": name, "allocated_to": self.front, "status": "Open"},
            )
        )

    def finished(self, ticket: str, user: str) -> str:
        """A finished assignment (Closed) of `user` on the ticket."""
        return (
            frappe.get_doc(
                {
                    "doctype": "ToDo",
                    "allocated_to": user,
                    "reference_type": "HD Ticket",
                    "reference_name": ticket,
                    "status": "Closed",
                    "description": "An earlier step, done",
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def test_a_finished_assignment_outside_the_team_isnt_reopened(self):
        # Frappe's assignment rule reopens every finished assignment when the ticket is saved:
        # the front desk's would open the job chat to them again
        from helpdesk.test_utils import make_ticket

        ticket = make_ticket(subject="A job question")
        name = str(getattr(ticket, "name", ticket))
        fronts = self.finished(name, self.front)
        hrs = self.finished(name, self.hr)
        inbox_purposes.place(
            name,
            self.hr_team,
            inbox_purposes.get(self.jobs),
            self.hr,
            {"custom_purpose": self.jobs},
        )
        # and at any later save
        frappe.get_doc("HD Ticket", name).save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("ToDo", fronts, "status"), "Cancelled")
        self.assertFalse(
            frappe.has_permission(
                "HD Ticket", doc=frappe.get_doc("HD Ticket", name), user=self.front
            )
        )
        # the team's own stays theirs
        self.assertNotEqual(frappe.db.get_value("ToDo", hrs, "status"), "Cancelled")

    def test_a_withdrawn_assignment_stays_withdrawn_through_close_and_reopen(self):
        # review of #463: a rule whose close condition is met closes every ToDo, withdrawn ones
        # too, and the next save reopens them all
        from helpdesk.test_utils import make_ticket

        rule = frappe.get_doc(
            "Assignment Rule",
            frappe.db.get_value("HD Team", self.hr_team, "assignment_rule"),
        )
        rule.close_condition = "status == 'Closed'"
        rule.save(ignore_permissions=True)
        ticket = make_ticket(subject="A job question")
        name = str(getattr(ticket, "name", ticket))
        fronts = self.finished(name, self.front)
        inbox_purposes.place(
            name,
            self.hr_team,
            inbox_purposes.get(self.jobs),
            self.hr,
            {"custom_purpose": self.jobs},
        )
        for status in ("Closed", "Open"):
            doc = frappe.get_doc("HD Ticket", name)
            doc.status = status
            doc.save(ignore_permissions=True)
        self.assertEqual(frappe.db.get_value("ToDo", fronts, "status"), "Cancelled")
        self.assertFalse(
            frappe.has_permission(
                "HD Ticket", doc=frappe.get_doc("HD Ticket", name), user=self.front
            )
        )

    def test_a_finished_assignment_stays_for_a_purpose_every_team_sees(self):
        from helpdesk.test_utils import make_ticket

        ticket = make_ticket(subject="An ERPNext question")
        name = str(getattr(ticket, "name", ticket))
        fronts = self.finished(name, self.front)
        inbox_purposes.place(
            name,
            self.sales_team,
            inbox_purposes.get(self.sales),
            self.bde,
            {"custom_purpose": self.sales},
        )
        self.assertNotEqual(frappe.db.get_value("ToDo", fronts, "status"), "Cancelled")

    def test_a_cv_is_kept_without_a_ticket_for_every_conversation(self):
        # review of #458: purposes on, a person may still set Jobs on a chat's ticket
        self.job_chat()
        url = self.cv()
        frappe.db.set_single_value(
            "HD Chatwoot Settings", "ticket_every_conversation", 0
        )
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        inbox_purposes.files_copied(
            frappe.get_doc(chat_messages.MESSAGE, {"chatwoot_message_id": self.mid})
        )
        self.assertEqual(self.ticket_files(), [url])

    def listed(self) -> list[str]:
        return [r["name"] for r in api.get_conversations(view="team")["data"]] + [
            r["name"] for r in api.get_conversations(view="waiting")["data"]
        ]


class TestTheReceptionist(PurposesCase):
    def test_a_first_message_that_cant_be_routed_is_answered_by_the_fallback(self):
        # the owner, 11 Dec 2026: Other's mode answers, never the ERP support chat's questions
        # about an error
        with patch.object(
            inbox_purposes, "route", side_effect=frappe.ValidationError("broken")
        ):
            ai = self.say(
                "Hello",
                read=reading(self.sales, 92),
                answer=reply("Hello! How can we help?", step="question"),
            )
        self.assertNotIn("chat", ai.jobs())
        self.assertIn(f"Purpose of this chat: {self.other}", ai.prompt("inbox_reply"))
        self.assertEqual(
            self.public_posts(),
            [ai_receptionist.DISCLOSURE + "\n\nHello! How can we help?"],
        )

    def test_it_answers_with_the_purposes_instructions_and_knowledge(self):
        ai = self.sales_chat()
        self.assertEqual(
            self.public_posts(),
            [ai_receptionist.DISCLOSURE + "\n\nWe implement ERPNext for traders."],
        )
        prompt = ai.prompt("inbox_reply")
        self.assertIn(f"Purpose of this chat: {self.sales}", prompt)
        self.assertIn("Mention the free demo.", prompt)
        self.assertIn("Ask for (one at a time", prompt)
        self.assertEqual(self.knowledge.call_args.kwargs["purpose"], "Sales")
        self.assertEqual(self.row().ai_reply_count, 1)

    def item(self, title, kind, text="What it is."):
        return (
            frappe.get_doc(
                {
                    "doctype": "HD Company Knowledge",
                    "title": title,
                    "kind": kind,
                    "text": text,
                    "status": "Published",
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def test_hi_gets_who_tbo_is_and_what_it_does_without_the_ai(self):
        # the owner, 2 Jan 2027: "say who we are"
        frappe.db.delete("HD Company Knowledge")
        self.item("ERPNext solutions", "Service")
        self.item("India office", "Office hours and contact")
        ai = self.say("Hi!", read=reading(self.other, 92))
        self.assertNotIn("inbox_reply", ai.jobs())
        (post,) = self.public_posts()
        self.assertTrue(post.startswith("Hello, and welcome to Team Back Office"))
        self.assertIn("• ERPNext solutions\n\nWhat can we help", post)
        self.assertNotIn("India office", post)
        self.assertEqual(post.count("AI assistant"), 1)
        self.assertEqual(self.row().status, "Pending")

        # said once: the next one is the AI's
        ai = self.say(
            "hello",
            message_id=self.mid + 1,
            answer=reply("What do you need?", step="question"),
        )
        self.assertIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts()[-1], "What do you need?")

    def test_the_settings_own_welcome(self):
        self.settings(purposes_on=1, ai_welcome="TBO here. What do you need?")
        self.say("good morning sir", read=reading(self.other, 92))
        self.assertEqual(
            self.public_posts(),
            [ai_receptionist.DISCLOSURE + "\n\nTBO here. What do you need?"],
        )

    def test_a_greeting_with_a_need_is_the_ais(self):
        for text, hello in (
            ("Hi", True),
            ("hello TBO", True),
            ("Good evening, sir", True),
            ("Hi, we need ERPNext", False),
            ("history", False),
        ):
            self.assertEqual(ai_receptionist.is_greeting(text), hello, text)

    def test_person_before_any_need_asks_what_it_is_about(self):
        self.settings(purposes_on=1, ai_until_person=1, ai_welcome="TBO here.")
        self.say("hi", read=reading(self.other, 92))
        self.say("person", message_id=self.mid + 1, read=reading(self.other, 92))
        post = self.public_posts()[-1]
        self.assertIn("your name, your company and what you need", post)
        self.assertIn("Until then you can ask me", post)
        self.assertEqual(
            (self.row().status, self.row().handover_reason),
            ("Open", "asked for a person"),
        )

    def test_person_after_the_need_is_said_isnt_asked_again(self):
        self.sales_chat()
        self.sales_chat(text="person", message_id=self.mid + 1)
        self.assertNotIn("your company and what you need", self.public_posts()[-1])
        self.assertIn("I'm bringing in a teammate", self.public_posts()[-1])

    def test_the_ai_always_knows_who_tbo_is(self):
        frappe.db.delete("HD Company Knowledge")
        about = self.item("About Team Back Office", "About TBO")
        ai = self.sales_chat()
        self.assertIn(about, ai.prompt("inbox_reply"))

    def test_the_disclosure_comes_once(self):
        self.sales_chat()
        self.sales_chat(message_id=self.mid + 1, answer=reply("A demo is free."))
        self.assertEqual(self.public_posts()[-1], "A demo is free.")

    def test_typing_person_hands_over_without_asking_the_ai(self):
        self.sales_chat()
        ai = self.say("person", message_id=self.mid + 1, answer=reply("never"))
        self.assertNotIn("inbox_reply", ai.jobs())
        row = self.row()
        self.assertEqual(
            (row.status, row.handover_reason), ("Open", "asked for a person")
        )
        self.assertEqual(
            frappe.db.get_value("HD Ticket", row.hd_ticket, "custom_handover_reason"),
            "asked for a person",
        )
        # the person gets a summary on the ticket
        self.assertIn("Handed over by the AI: asked for a person.", self.notes())
        self.assertIn("They want ERPNext for 20 users.", self.notes())

    def test_a_refund_or_a_price_negotiation_hands_over(self):
        self.sales_chat()
        ai = self.say(
            "Can you give a discount on the yearly plan?",
            message_id=self.mid + 1,
            answer=reply("never"),
        )
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(
            self.row().handover_reason, "a complaint, refund, legal matter or price"
        )

    def test_the_purposes_maximum_replies(self):
        frappe.db.set_value(PURPOSE, self.sales, "max_ai_replies", 1)
        self.sales_chat()
        ai = self.sales_chat(message_id=self.mid + 1)
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.row().handover_reason, "replied 1 times")

    def test_hand_over_once_the_details_are_collected(self):
        frappe.db.set_value(
            PURPOSE,
            self.sales,
            {
                "hand_over_when": "Details collected",
                "handover_message": "Bina will reply.",
            },
        )
        self.sales_chat(
            answer=reply(
                "Thank you, Anita.",
                details={
                    "Name": "Anita",
                    "company": "Gulf Traders",
                    "What they need": "ERPNext for 20 users",
                },
            )
        )
        self.assertTrue(
            self.public_posts()[-1].endswith("Thank you, Anita.\n\nBina will reply.")
        )
        row = self.row()
        self.assertEqual(
            (row.status, row.handover_reason), ("Open", "the details are collected")
        )
        self.assertEqual(
            json.loads(row.details),
            {
                "Name": "Anita",
                "Company": "Gulf Traders",
                "What they need": "ERPNext for 20 users",
            },
        )
        self.assertIn("Company: Gulf Traders", self.notes())

    def test_a_purpose_that_hands_over_at_once(self):
        frappe.db.set_value(PURPOSE, self.sales, "hand_over_when", "At once")
        ai = self.sales_chat()
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.row().status, "Open")
        self.assertIn("I'm bringing in a teammate", self.public_posts()[-1])

    def test_an_answer_naming_nothing_it_was_given_hands_over(self):
        self.sales_chat(answer=reply("We are the best in town.", sources=()))
        self.assertNotIn("We are the best in town.", " ".join(self.public_posts()))
        self.assertEqual(self.row().handover_reason, "no answer in the knowledge")

    def test_a_price_only_where_the_purpose_allows(self):
        self.sales_chat(answer=reply("We implement ERPNext. It is 5000 AED a year."))
        self.assertNotIn("5000", self.public_posts()[-1])
        frappe.db.set_value(PURPOSE, self.sales, "may_give_prices", 1)
        self.sales_chat(
            message_id=self.mid + 1,
            answer=reply("We implement ERPNext. It is 5000 AED a year."),
        )
        self.assertIn("5000 AED", self.public_posts()[-1])

    def test_out_of_hours_it_answers_and_says_when_people_are_back(self):
        back = datetime.combine(
            (now_datetime() + timedelta(days=1)).date(), datetime.min.time()
        ).replace(hour=9, minute=30)
        with patch(OFFICE_OPEN, return_value=False), patch(
            "helpdesk.ai_receptionist.back_at", return_value=back
        ):
            ai = self.sales_chat()
            self.sales_chat(message_id=self.mid + 1, answer=reply("A demo is free."))
        self.assertTrue(
            self.public_posts()[0].endswith(
                "We implement ERPNext for traders.\n\nOur team is away now and back tomorrow at 9:30."
            )
        )
        self.assertIn("Office: closed now", ai.prompt("inbox_reply"))
        # said once, not under every reply of the night
        self.assertEqual(self.public_posts()[-1], "A demo is free.")

    def job_reply(self, **openings):
        jobs = self.purpose(
            "Jobs", team=self.hr_team, ai_mode="Automatic", knowledge_purpose="Jobs"
        )
        with patch("helpdesk.api.careers.published_openings", **openings):
            return self.say(
                "Any vacancy for a developer?",
                read=reading(jobs, 95),
                answer=reply("Yes: Frappe Developer.", sources=("OPEN-ROLES",)),
            )

    def test_a_job_chat_is_answered_from_the_published_openings(self):
        opening = {
            "name": "frappe-developer",
            "title": "Frappe Developer",
            "location": "Kozhikode",
            "employment_type": "Full-time",
            "closes_on": None,
            "salary": "₹ 20,000 per month",
        }
        ai = self.job_reply(return_value=[opening])
        prompt = ai.prompt("inbox_reply")
        self.assertIn("Frappe Developer; Kozhikode; Full-time", prompt)
        self.assertNotIn("20,000", prompt)
        self.assertTrue(self.public_posts()[-1].endswith("Yes: Frappe Developer."))

    def test_without_readable_openings_the_job_chat_goes_on(self):
        from helpdesk.api.careers import CareersUnavailableError

        ai = self.job_reply(side_effect=CareersUnavailableError)
        self.assertNotIn("OPEN-ROLES", ai.prompt("inbox_reply"))
        self.assertEqual(self.row().handover_reason, "no answer in the knowledge")

    def test_a_sales_chat_isnt_given_the_openings(self):
        with patch("helpdesk.api.careers.published_openings") as openings:
            self.sales_chat()
        openings.assert_not_called()

    def handed_over(self, **settings):
        """A sales chat the AI handed over, which no person has answered."""
        self.settings(purposes_on=1, **settings)
        self.sales_chat()
        self.say("person", message_id=self.mid + 1)
        self.assertEqual(self.row().status, "Open")

    def again(self, text="Do you serve traders?", answer=None, n=2, **o):
        return self.say(
            text, message_id=self.mid + n, status="open", answer=answer, **o
        )

    def test_a_handed_over_chat_waits_for_us(self):
        self.handed_over()
        self.assertEqual(self.row().waiting_on, "Us")

    def test_after_the_hand_over_the_ai_is_silent_by_default(self):
        self.handed_over()
        posts = len(self.public_posts())
        ai = self.again(answer=reply("Yes, traders."))
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(len(self.public_posts()), posts)

    def test_it_helps_until_a_person_replies(self):
        self.handed_over(ai_until_person=1)
        ai = self.again(answer=reply("Yes, we serve traders."))
        self.assertIn("A colleague has this chat", ai.prompt("inbox_reply"))
        self.assertEqual(self.public_posts()[-1], "Yes, we serve traders.")
        row = self.row()
        # still the people's chat, still in To answer
        self.assertEqual((row.status, row.waiting_on), ("Open", "Us"))

    def test_what_the_knowledge_has_not_gets_the_waiting_line_once(self):
        self.handed_over(ai_until_person=1)
        self.again("Any update?", answer=reply("Soon!", step="handover"))
        self.assertEqual(self.public_posts()[-1], ai_receptionist.HOLDING)
        posts = len(self.public_posts())
        self.again("Hello??", answer=reply("Soon!", step="handover"), n=3)
        self.assertEqual(len(self.public_posts()), posts)
        self.assertEqual(self.row().waiting_on, "Us")

    def test_a_refund_while_waiting_never_reaches_the_ai(self):
        self.handed_over(ai_until_person=1)
        ai = self.again("I want a refund", answer=reply("never"))
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts()[-1], ai_receptionist.HOLDING)

    def test_silent_once_a_person_took_the_chat(self):
        self.handed_over(ai_until_person=1)
        posts = len(self.public_posts())
        with patch.object(inbox_purposes, "person_has_it", return_value=True):
            ai = self.again(answer=reply("Yes, traders."))
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(len(self.public_posts()), posts)

    def test_silent_once_a_person_replied(self):
        self.handed_over(ai_until_person=1)
        posts = len(self.public_posts())
        with patch.object(inbox_purposes, "staff_replied", return_value=True):
            ai = self.again(answer=reply("Yes, traders."))
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(len(self.public_posts()), posts)

    def test_a_failed_answer_while_waiting_gives_the_month_back(self):
        self.handed_over(ai_until_person=1)
        with patch.object(ai_receptionist, "release_month_answer") as back:
            self.again(answer=ValueError("down"))
        back.assert_called_once()
        self.assertEqual(self.public_posts()[-1], ai_receptionist.HOLDING)

    def test_the_patch_puts_unanswered_chats_back_in_to_answer(self):
        from helpdesk.patches.v16_0_3 import handed_over_chats_wait_for_us

        self.handed_over()
        name = self.row().name
        frappe.db.set_value("HD Chat Conversation", name, "waiting_on", "Customer")
        handed_over_chats_wait_for_us.execute()
        self.assertEqual(self.row().waiting_on, "Us")

    def test_off_mode_hands_over_without_a_word(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        ai = self.sales_chat()
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts(), [])
        self.assertEqual(self.row().status, "Open")

    def test_a_chat_given_back_to_the_ai_is_answered_on_its_ticket(self):
        # the owner, 18 Dec 2026: a chat that came in while its purpose's AI was off stays with a
        # person once the AI is on, until a person gives it back ("Back to the AI")
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        self.sales_chat()
        ticket = self.row().hd_ticket
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Automatic")
        # TBO Chat has the chat open since the hand-over
        ai = self.sales_chat(message_id=self.mid + 1, status="open")
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts(), [])
        with patch(AI_CONFIGURED, return_value=True):
            api.give_back_to_ai(self.row().name)
        # pending in TBO Chat again (toggle_status)
        self.sales_chat(message_id=self.mid + 2, answer=reply("A demo is free."))
        row = self.row()
        self.assertEqual(
            (row.hd_ticket, row.status, row.ai_reply_count), (ticket, "Pending", 1)
        )
        self.assertEqual(
            self.public_posts(), [ai_receptionist.DISCLOSURE + "\n\nA demo is free."]
        )

    def test_messenger_gets_a_holding_line_after_twenty_seconds(self):
        ai = self.sales_chat(channel="Channel::FacebookPage", seconds_ago=25)
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertTrue(self.public_posts()[0].endswith(ai_receptionist.HOLDING))
        self.assertEqual(self.row().status, "Open")

    def test_messenger_gets_a_holding_line_when_the_ai_took_too_long(self):
        # review of #458: asked in time, answered after Meta's 20 seconds: the holding line
        asked = []

        def budget(conversation, seconds):
            asked.append(seconds)
            # in time before the AI is asked, late after it answers; Meta's 30 s still open
            return (
                seconds != ai_receptionist.MESSENGER_BUDGET_SECONDS
                or asked.count(seconds) == 1
            )

        with patch.object(ai_receptionist, "within_budget", side_effect=budget):
            ai = self.sales_chat(channel="Channel::FacebookPage", seconds_ago=5)
        self.assertIn("inbox_reply", ai.jobs())
        self.assertTrue(self.public_posts()[0].endswith(ai_receptionist.HOLDING))
        self.assertEqual(self.row().status, "Open")

    def test_messenger_bounds_the_ais_call_by_the_twenty_seconds(self):
        # review of #458: the time left of the 20 seconds bounds the call; spent, the holding line
        from helpdesk import ai_engine

        budgets = []

        def slow_ai(
            system_prompt, user_message, ticket_name=None, job=None, images=None
        ):
            if job != "inbox_reply":
                return FakeAI(reading(self.sales, 92))(
                    system_prompt, user_message, job=job
                )
            budgets.append(ai_engine.BUDGET_END.get())
            raise ai_engine.TimeBudgetSpent("no time left")

        with patch(AI_CONFIGURED, return_value=True), patch(CALL_AI, slow_ai), patch(
            SUMMARY_AI, slow_ai
        ):
            send_chat_event(
                make_chatwoot_payload(
                    "message_created",
                    content="Hi, we need ERPNext for 20 users",
                    conversation_id=self.cid,
                    message_id=self.mid,
                    channel="Channel::FacebookPage",
                    phone=PHONE,
                ),
            )
        self.assertEqual(len(budgets), 1)
        self.assertIsNotNone(budgets[0])
        self.assertTrue(self.public_posts()[0].endswith(ai_receptionist.HOLDING))
        self.assertEqual(self.row().status, "Open")

    def test_messenger_gets_nothing_after_thirty_seconds(self):
        self.sales_chat(channel="Channel::FacebookPage", seconds_ago=40)
        self.assertEqual(self.public_posts(), [])
        self.assertEqual(self.row().status, "Open")

    def test_never_after_the_window(self):
        ai = self.sales_chat(seconds_ago=25 * 3600)
        self.assertNotIn("inbox_reply", ai.jobs())
        self.assertEqual(self.public_posts(), [])

    def test_the_whatsapp_month_is_told_once(self):
        with patch.object(
            ai_receptionist, "whatsapp_month_count", return_value=800
        ), patch.object(frappe, "log_error") as told:
            self.sales_chat()
            self.sales_chat(message_id=self.mid + 1)
        titles = [c.kwargs.get("title") for c in told.call_args_list]
        self.assertEqual(titles.count("WhatsApp replies this month reached 800"), 1)


class TestTheWhatsAppMonth(PurposesCase):
    def test_the_hourly_check_counts_peoples_replies_too(self):
        # review of #458: with the AI off, people's replies and templates still warn
        frappe.cache().delete_value(
            f"{ai_receptionist.WHATSAPP_TOLD_KEY}{nowdate()[:7]}"
        )
        with patch.object(
            ai_receptionist, "whatsapp_month_count", return_value=800
        ), patch.object(frappe, "log_error") as told:
            self.assertTrue(ai_receptionist.check_whatsapp_month())
            self.assertFalse(ai_receptionist.check_whatsapp_month())
        self.assertEqual(told.call_count, 1)
        frappe.cache().delete_value(
            f"{ai_receptionist.WHATSAPP_TOLD_KEY}{nowdate()[:7]}"
        )

    def test_not_while_messages_is_off(self):
        frappe.db.set_single_value("HD Chatwoot Settings", "messages_section", 0)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        with patch.object(ai_receptionist, "whatsapp_month_count", return_value=900):
            self.assertFalse(ai_receptionist.check_whatsapp_month())


class TestSuggestMode(PurposesCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Suggest")

    def test_the_reply_is_a_draft_never_sent(self):
        start = now_datetime()
        self.sales_chat()
        self.assertEqual(self.public_posts(), [])
        row = self.row()
        self.assertEqual(row.ai_draft, "We implement ERPNext for traders.")
        # the person has the chat
        self.assertEqual(row.status, "Open")
        self.assertTrue(
            frappe.db.exists(
                "HDS AI Quality Event",
                {"job": "inbox_reply", "kind": "Draft made", "creation": [">=", start]},
            )
        )

    def test_out_of_hours_only_says_when_people_are_back(self):
        back = now_datetime() + timedelta(hours=10)
        with patch(OFFICE_OPEN, return_value=False), patch(
            "helpdesk.ai_receptionist.back_at", return_value=back
        ):
            self.sales_chat()
        self.assertEqual(len(self.public_posts()), 1)
        self.assertIn("Our team is away now and back", self.public_posts()[0])
        self.assertNotIn("We implement ERPNext", self.public_posts()[0])
        self.assertEqual(self.row().ai_draft, "We implement ERPNext for traders.")

    def test_how_people_use_the_draft_is_counted(self):
        self.sales_chat()
        name = self.row().name
        api.send_message(name, text="We implement ERPNext for traders.")
        self.sales_chat(message_id=self.mid + 1, answer=reply("A demo is free, Anita."))
        api.send_message(name, text="A demo is free, Anita! Shall I book one?")
        self.sales_chat(message_id=self.mid + 2, answer=reply("Thanks."))
        api.send_message(name, text="Our office is in Dubai Silicon Oasis.")
        uses = frappe.get_all(
            chat_messages.MESSAGE,
            filters={"conversation": name, "sender_type": "Staff"},
            order_by="chatwoot_message_id asc",
            pluck="ai_draft_use",
        )
        self.assertEqual(uses, ["Accepted", "Edited", "Not used"])
        self.assertFalse(self.row().ai_draft)


class TestStaffTools(PurposesCase):
    def test_ai_draft_returns_a_draft_and_sends_nothing(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        self.sales_chat()
        before = list(self.api.calls)
        ai = FakeAI(answer=reply("A demo is free."))
        with patch(CALL_AI, ai), patch(
            "helpdesk.ai_suggestion.is_ai_configured", return_value=True
        ):
            self.assertEqual(
                api.ai_draft(self.row().name), {"draft": "A demo is free."}
            )
        self.assertEqual(self.api.calls, before)
        self.assertIn(f"Purpose of this chat: {self.sales}", ai.prompt("inbox_reply"))

    def test_an_empty_draft_is_no_draft(self):
        # review of #458: nothing left to draft is the API's recoverable error, not ""
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        self.sales_chat()
        ai = FakeAI(answer=reply(""))
        with patch(CALL_AI, ai), patch(
            "helpdesk.ai_suggestion.is_ai_configured", return_value=True
        ), patch.object(ai_receptionist, "release_month_answer") as gave_back:
            with self.assertRaises(frappe.ValidationError):
                api.ai_draft(self.row().name)
        gave_back.assert_called_once()

    def test_changing_the_purpose_routes_the_chat_again(self):
        jobs = self.purpose("Jobs", team=self.hr_team)
        self.sales_chat()
        result = api.set_purpose(self.row().name, jobs)
        self.assertEqual(result["purpose"], jobs)
        row = self.row()
        self.assertEqual((row.purpose, row.purpose_set_by), (jobs, "Administrator"))
        ticket = frappe.get_doc("HD Ticket", row.hd_ticket)
        # the AI's own reading stays for the accuracy count
        self.assertEqual(
            (ticket.agent_group, ticket.custom_purpose, ticket.custom_ai_purpose),
            (self.hr_team, jobs, self.sales),
        )
        self.assertEqual(self.assignees(), [self.hr])
        # a person's choice is never read again
        self.assertFalse(inbox_purposes.needs_reading(self.chat(), str(ticket.name)))

    def test_the_tools_need_the_tickets_write_permission(self):
        # review of #458: as Assign does, before the ticket's team, people or status change
        self.sales_chat()
        name = self.row().name
        real = frappe.has_permission

        def no_write(doctype=None, ptype="read", *args, **kwargs):
            if doctype == "HD Ticket" and ptype == "write":
                return False
            return real(doctype, ptype, *args, **kwargs)

        with patch.object(frappe, "has_permission", side_effect=no_write):
            for tool in (
                lambda: api.set_purpose(name, self.other),
                lambda: api.read_again(name),
                lambda: api.accept_suggestion(name),
                lambda: api.create_lead(name),
            ):
                with self.assertRaises(frappe.PermissionError):
                    tool()
        self.assertEqual(self.row().purpose, self.sales)

    def test_changing_to_spam_closes_it(self):
        spam = self.purpose("Spam", routing="Close as spam")
        self.sales_chat()
        api.set_purpose(self.row().name, spam)
        self.assertTrue(self.row().spam)

    def test_read_again(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        ai = FakeAI(read=reading(self.sales, 95))
        with patch(CALL_AI, ai):
            result = api.read_again(self.row().name)
        self.assertEqual(result["purpose"]["purpose"], self.sales)
        self.assertEqual(self.assignees(), [self.bde])

    def test_the_list_shows_the_purpose_and_ai_unsure(self):
        self.say("Hello", read=reading("", 0), answer=reply("Hi!"))
        row = next(
            r
            for r in api.get_conversations(view="all")["data"]
            if r["name"] == self.row().name
        )
        self.assertEqual((row["purpose"], row["purpose_unsure"]), ("", True))
        card = api.get_conversation(self.row().name)["purpose"]
        self.assertTrue(card["unsure"])
        self.assertIn(self.sales, [c["name"] for c in card["choices"]])

    def test_summarise(self):
        self.sales_chat()
        ai = FakeAI()
        with patch(SUMMARY_AI, ai), patch(AI_CONFIGURED, return_value=True):
            result = api.summarise(self.row().name)
        self.assertEqual(
            result,
            {"subject": "Wants ERPNext", "summary": "They want ERPNext for 20 users."},
        )
        self.assertEqual(ai.jobs(), ["summary"])

    def test_purpose_teams_work_messages(self):
        self.assertTrue(chat_messages.can_use(self.bde))
        self.settings(purposes_on=0)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        self.assertFalse(chat_messages.can_use(self.bde))


class TestEmail(PurposesCase):
    def setUp(self):
        super().setUp()
        self.account = make_email_account(
            f"info-{self.cid}@example.com",
            email_account_name=f"Info {self.cid}",
            enable_outgoing=0,
        ).name
        self.other_account = make_email_account(
            f"support-{self.cid}@example.com",
            email_account_name=f"Support {self.cid}",
            enable_outgoing=0,
        ).name
        self.settings(purposes_on=1, purpose_email_accounts=self.account)

    def email(self, account=None, read=None):
        ai = FakeAI(read=read or reading(self.sales, 90))
        ticket = frappe.get_doc(
            {
                "doctype": "HD Ticket",
                "subject": "A quote for ERPNext",
                "description": "<p>We need ERPNext for 20 users.</p>",
                "raised_by": f"anita-{self.cid}@example.com",
                "email_account": account or self.account,
            }
        )
        with patch(CALL_AI, ai):
            ticket.insert(ignore_permissions=True)
        return frappe.get_doc("HD Ticket", ticket.name), ai

    def test_a_general_address_email_is_routed_by_purpose(self):
        ticket, ai = self.email()
        self.assertEqual(ai.jobs(), ["inbox_purpose"])
        self.assertEqual(
            (ticket.custom_purpose, ticket.agent_group), (self.sales, self.sales_team)
        )
        self.assertIn(self.bde, json.loads(ticket._assign or "[]"))
        # it stays a Support-section ticket, as email always was
        self.assertEqual(ticket.custom_section, "Support")

    def test_an_emails_sender_isnt_called_known_or_not(self):
        # a mail's From proves nothing
        _ticket, ai = self.email()
        self.assertNotIn("The sender:", ai.prompt("inbox_purpose"))

    def test_other_accounts_are_left_alone(self):
        ticket, ai = self.email(account=self.other_account)
        self.assertEqual(ai.jobs(), [])
        self.assertIsNone(ticket.custom_purpose)

    def test_spam_email_is_closed_in_automatic(self):
        spam = self.purpose("Spam", routing="Close as spam", ai_mode="Automatic")
        ticket, _ai = self.email(read=reading(spam, 95))
        self.assertEqual(ticket.status, "Closed")

    def test_a_queued_email_is_not_read_once_switched_off(self):
        # review of #458: the job checks the switch and the address again before the AI
        self.settings(purposes_on=0, purpose_email_accounts=self.account)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        ticket, _ai = self.email()
        ai = FakeAI(read=reading(self.sales, 90))
        with patch(CALL_AI, ai):
            inbox_purposes.route_email(ticket.name)
        self.assertEqual(ai.jobs(), [])
        self.settings(purposes_on=1, purpose_email_accounts=self.other_account)
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")
        with patch(CALL_AI, ai):
            inbox_purposes.route_email(ticket.name)
        self.assertEqual(ai.jobs(), [])
        self.assertIsNone(
            frappe.db.get_value("HD Ticket", ticket.name, "custom_purpose")
        )

    def test_nothing_is_written_when_switched_off_while_the_ai_reads(self):
        # review of #458: rechecked after the AI, before anything is written or closed
        spam = self.purpose("Spam", routing="Close as spam", ai_mode="Automatic")
        ticket, _ai = self.email(account=self.other_account)
        self.settings(
            purposes_on=1,
            purpose_email_accounts=f"{self.account}\n{self.other_account}",
        )
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")

        def switched_off_meanwhile(*args, **kwargs):
            frappe.db.set_single_value("HD Chatwoot Settings", "purposes_on", 0)
            return FakeAI(read=reading(spam, 95))(*args, **kwargs)

        with patch(CALL_AI, switched_off_meanwhile):
            inbox_purposes.route_email(ticket.name)
        doc = frappe.get_doc("HD Ticket", ticket.name)
        self.assertNotEqual(doc.status, "Closed")
        self.assertIsNone(doc.custom_purpose)

    def test_a_ticket_resolved_while_the_ai_reads_stays_as_staff_left_it(self):
        # review of #458: the status is read again, the ticket's row locked
        spam = self.purpose("Spam", routing="Close as spam", ai_mode="Automatic")
        ticket, _ai = self.email(account=self.other_account)
        self.settings(
            purposes_on=1,
            purpose_email_accounts=f"{self.account}\n{self.other_account}",
        )
        frappe.clear_document_cache("HD Chatwoot Settings", "HD Chatwoot Settings")

        def resolved_meanwhile(*args, **kwargs):
            frappe.db.set_value(
                "HD Ticket",
                ticket.name,
                {"status": "Resolved", "status_category": "Resolved"},
            )
            return FakeAI(read=reading(spam, 95))(*args, **kwargs)

        with patch(CALL_AI, resolved_meanwhile):
            inbox_purposes.route_email(ticket.name)
        doc = frappe.get_doc("HD Ticket", ticket.name)
        self.assertEqual(doc.status, "Resolved")
        self.assertIsNone(doc.custom_purpose)

    def test_an_email_never_goes_to_the_sales_team_but_keeps_its_route(self):
        # review of #458: an email stays a Support ticket, which the Sales team can't take
        seller = make_sales_employee(f"seller-{self.cid}@example.com", "Sam Seller")
        frappe.db.delete("HD Team Member", {"parent": self.sales_team})
        make_team(self.sales_team, [seller])
        ticket, _ai = self.email()
        self.assertEqual(
            (ticket.custom_purpose, ticket.agent_group), (self.sales, self.sales_team)
        )
        self.assertNotIn(seller, json.loads(ticket._assign or "[]"))


class TestOfficeHours(PurposesCase):
    def setUp(self):
        super().setUp()
        self.office = frappe._dict(office_opens="09:30:00", office_closes="18:00:00")
        working = patch(
            "helpdesk.work_hours.is_working_day",
            side_effect=lambda day: day.weekday() != 6,
        )
        working.start()
        self.addCleanup(working.stop)

    def test_open_within_the_hours_of_a_working_day(self):
        self.assertTrue(OFFICE_OPEN_REALLY(self.office, datetime(2026, 11, 30, 10, 0)))
        self.assertFalse(OFFICE_OPEN_REALLY(self.office, datetime(2026, 11, 30, 18, 0)))
        self.assertFalse(OFFICE_OPEN_REALLY(self.office, datetime(2026, 11, 30, 9, 0)))
        # Sunday is off
        self.assertFalse(OFFICE_OPEN_REALLY(self.office, datetime(2026, 12, 6, 11, 0)))

    def test_back_at_the_next_opening(self):
        saturday_night = datetime(2026, 12, 5, 20, 0)
        back = ai_receptionist.back_at(self.office, saturday_night)
        # Sunday is off: Monday morning
        self.assertEqual(back, datetime(2026, 12, 7, 9, 30))
        self.assertEqual(
            ai_receptionist.back_text(back, saturday_night), "on Monday at 9:30"
        )
        early = datetime(2026, 12, 7, 7, 0)
        self.assertEqual(
            ai_receptionist.back_text(
                ai_receptionist.back_at(self.office, early), early
            ),
            "today at 9:30",
        )
        self.assertEqual(
            ai_receptionist.back_text(datetime(2026, 12, 8, 9, 30), early),
            "tomorrow at 9:30",
        )

    def test_the_office_must_open_before_it_closes(self):
        with self.assertRaises(frappe.ValidationError):
            enable_chatwoot_bridge(office_opens="18:00:00", office_closes="09:30:00")


class TestMeasuring(PurposesCase):
    def test_the_report_counts_per_purpose_and_channel(self):
        self.sales_chat()
        self.say(
            "person",
            conversation_id=self.cid + 1,
            message_id=self.mid + 10,
            contact_id=78,
            phone="+971509999999",
            read=reading(self.sales, 90),
        )
        report = api.get_report(nowdate(), nowdate())
        row = next(
            r
            for r in report["rows"]
            if r["purpose"] == self.sales and r["channel"] == "WhatsApp"
        )
        self.assertEqual(row["conversations"], 2)
        self.assertEqual(row["ai_alone"], 1)
        self.assertEqual(row["handed_over"], 1)
        self.assertEqual(row["reasons"], {"asked for a person": 1})
        self.assertIsNotNone(row["first_reply_minutes"])
        self.assertEqual((row["purpose_read"], row["purpose_changed"]), (2, 0))
        self.assertGreaterEqual(report["total"]["conversations"], 2)

    def test_only_managers_see_the_report(self):
        front = agent(f"front-{self.cid}@example.com", "Fran", "Desk")
        make_team(self.team, [front])
        frappe.set_user(front)
        with self.assertRaises(frappe.PermissionError):
            api.get_report()
        frappe.set_user("Administrator")

    def test_accuracy_on_a_labelled_set(self):
        answers = iter([reading(self.sales, 90), reading(self.other, 80)])

        def read(system, message, ticket_name=None, job=None, images=None):
            return {"response": next(answers), "model": "test-model"}

        with patch(CALL_AI, side_effect=read):
            result = inbox_purposes.score(
                [
                    {"text": "We need ERPNext", "purpose": self.sales},
                    {"text": "Any jobs?", "purpose": self.sales},
                ]
            )
        self.assertEqual(
            (result["total"], result["right"], result["accuracy"]), (2, 1, 50.0)
        )
        self.assertEqual(result["misses"][0]["got"], self.other)


class TestBeforeTheMigrate(PurposesCase):
    def test_tickets_stay_readable_without_the_purposes_table(self):
        error = frappe.db.ProgrammingError(1146, "Table doesn't exist")
        with patch.object(frappe, "get_all", side_effect=error), patch.object(
            frappe.db, "is_table_missing", return_value=True
        ):
            self.assertEqual(inbox_purposes.private_teams(), {})

    def test_an_old_ticket_reads_as_before(self):
        self.assertTrue(
            inbox_purposes.may_see_ticket(frappe._dict(name="1", custom_purpose=None))
        )
        self.assertIsNone(inbox_purposes.ticket_condition("Administrator", None))


class TestTheMonthsAnswers(PurposesCase):
    """On main the monthly cap counts at once (`reserve_month_answer`): each AI reply or draft
    takes one of the month's answers before the AI is asked, and a call that gave nothing gives
    it back (`release_month_answer`)."""

    def setUp(self):
        super().setUp()
        self.settings(purposes_on=1, ai_month_cap=3000)
        # the usage log reads 2,999: one answer is left this month
        last = patch.object(ai_receptionist, "month_answers", return_value=2999)
        last.start()
        self.addCleanup(last.stop)
        # the failed calls' and the cap's own Error Log lines
        quiet = patch.object(frappe, "log_error")
        quiet.start()
        self.addCleanup(quiet.stop)

    def one_left(self) -> bool:
        """Whether the month's last answer is still there (taken and given back)."""
        settings = frappe.get_single("HD Chatwoot Settings")
        if not ai_receptionist.reserve_month_answer(settings):
            return False
        ai_receptionist.release_month_answer()
        return True

    def test_an_answer_given_keeps_its_place(self):
        self.sales_chat()
        self.assertFalse(self.one_left())

    def test_an_answer_the_ai_never_gave_goes_back(self):
        ai = self.sales_chat(answer=RuntimeError("the model is down"))
        self.assertIn("inbox_reply", ai.jobs())
        self.assertTrue(self.one_left())

    def test_a_draft_the_ai_never_made_goes_back(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Suggest")
        self.sales_chat(answer=RuntimeError("the model is down"))
        self.assertFalse(self.row().ai_draft)
        self.assertTrue(self.one_left())

    def test_ai_draft_gives_a_failed_draft_back_and_stops_at_the_cap(self):
        frappe.db.set_value(PURPOSE, self.sales, "ai_mode", "Off")
        self.sales_chat()
        name = self.row().name
        configured = patch("helpdesk.ai_suggestion.is_ai_configured", return_value=True)
        with configured, patch(CALL_AI, FakeAI(answer=RuntimeError("down"))):
            with self.assertRaises(frappe.ValidationError):
                api.ai_draft(name)
        self.assertTrue(self.one_left())
        with configured, patch(CALL_AI, FakeAI(answer=reply("A demo is free."))):
            self.assertEqual(api.ai_draft(name), {"draft": "A demo is free."})
            # that was the month's last answer
            with self.assertRaises(frappe.ValidationError):
                api.ai_draft(name)
