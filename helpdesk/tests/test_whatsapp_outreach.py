"""WhatsApp outreach (docs/whatsapp-outreach.md) from a WhatsApp account TBO Support connects to
directly (phase 36.3; Chatwoot is switched off, 36.6b). Meta is never called: the fake Graph API
of test_whatsapp_direct stands in for it, and a fake ERP site for TBO Smart."""

import json
from unittest.mock import patch

import frappe

from helpdesk import whatsapp_outreach as wa
from helpdesk.api import leads as leads_api
from helpdesk.api import outreach as outreach_api
from helpdesk.api import whatsapp as api
from helpdesk.integrations.crm.client import CRMError
from helpdesk.test_utils import (
    FakeCRM,
    ai_chat_answer,
    call_whatsapp_webhook,
    connect_whatsapp,
    create_agent,
    enable_chatwoot_bridge,
    enable_leads,
    enable_whatsapp_outreach,
    meta_refusal,
    outbox,
    outreach_message,
    wa_delivery,
    wa_message,
    wa_status,
    whatsapp_queue_row,
    whatsapp_template_row,
)
from helpdesk.tests.test_chat_messages import MessagesCase
from helpdesk.tests.test_whatsapp_direct import CONVERSATION, EVENT, WhatsAppFakes

BDE = "wa.bde@leads.example"
FROM_SETTINGS = "helpdesk.integrations.crm.client.CRMClient.from_settings"
STATE = {
    "conversation_id": None,
    "contact_id": None,
    "window_open": False,
    "blocked": None,
    "can_write": True,
}


class WhatsAppCase(WhatsAppFakes, MessagesCase):
    def setUp(self):
        super().setUp()
        create_agent(BDE, "Bina", "BDE")
        enable_leads(teams=())
        self.use_whatsapp()
        self.outreach_on()
        # the lead: the number the ERP hands out and the one replies come from
        self.lead = f"+{self.number}"
        self.crm = FakeCRM()
        patcher = patch(FROM_SETTINGS, return_value=self.crm)
        patcher.start()
        self.addCleanup(patcher.stop)

    def outreach_on(self, templates=None, **values):
        """Outreach from this test's WhatsApp account (enable_whatsapp_outreach)."""
        return enable_whatsapp_outreach(
            values.pop("whatsapp_inbox_id", self.account.inbox_id), templates, **values
        )

    def erp_calls(self, method):
        return [
            (post, params)
            for name, post, params in self.crm.lead_calls
            if name == method
        ]

    def queue(self, *rows):
        self.crm.lead_answers["get_whatsapp_queue"] = list(rows)
        self.crm.lead_answers["report_whatsapp"] = {"status": "Sent"}

    def report(self):
        return self.erp_calls("report_whatsapp")[0][1]

    def to_lead(self, name: str = "OUT-00001", **fields):
        """A queued message to this test's lead."""
        fields.setdefault("to", self.lead)
        return whatsapp_queue_row(name, **fields)


class TestWhatsAppPlan(WhatsAppCase):
    def facts(self, **fields):
        return {
            "first_name": "Palm",
            "company_name": "Palm Resort",
            "why_call": "You take bookings by phone only",
            "body": "Hello",
            "window_open": False,
            **fields,
        }

    def test_a_first_message_outside_24_hours_must_be_a_template_with_its_blanks_filled(
        self,
    ):
        plan = wa.plan(self.facts())
        self.assertEqual(plan["mode"], "template")
        self.assertEqual(plan["template"], "tbo_intro")
        self.assertEqual(
            plan["preview"],
            "Hi Palm, this is TBO. You take bookings by phone only. Can we talk?",
        )
        self.assertIn("approved message templates", plan["note"])

    def test_a_template_can_name_the_leads_product_and_its_intro(self):
        self.outreach_on(
            templates=[
                whatsapp_template_row(
                    body="Hi {{1}}, this is {{2}}. {{3}}",
                    variables="name,product,product_intro",
                )
            ]
        )
        plan = wa.plan(
            self.facts(
                product="PhoebiX", product_intro="PhoebiX - solar ERP for installers"
            )
        )
        self.assertEqual(
            plan["preview"],
            "Hi Palm, this is PhoebiX. PhoebiX - solar ERP for installers",
        )
        # a lead with no product is from TBO as before
        plain = wa.plan(self.facts())
        self.assertTrue(plain["preview"].startswith("Hi Palm, this is TBO."))

    def test_the_lead_page_facts_carry_the_product(self):
        facts = wa.lead_facts(
            {
                "lead_name": "Palm Resort",
                "product": "PhoebiX",
                "product_intro": "Solar ERP",
            }
        )
        self.assertEqual(
            (facts["product"], facts["product_intro"]), ("PhoebiX", "Solar ERP")
        )

    def test_free_text_is_allowed_only_inside_24_hours(self):
        plan = wa.plan(self.facts(window_open=True))
        self.assertEqual((plan["mode"], plan["preview"]), ("text", "Hello"))

    def test_a_blank_with_nothing_to_fill_it_gets_a_neutral_word(self):
        plan = wa.plan(self.facts(first_name="", why_call=None))
        self.assertEqual(
            plan["preview"], "Hi there, this is TBO. your business. Can we talk?"
        )

    def test_without_a_template_it_falls_back_to_manual_and_says_why(self):
        self.outreach_on(templates=[])
        plan = wa.plan(self.facts())
        self.assertEqual(plan["mode"], "manual")
        self.assertIn("Settings → TBO Chat", plan["note"])

    def test_without_an_inbox_it_is_manual_as_before(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        self.assertEqual(wa.plan(self.facts())["mode"], "manual")
        self.assertFalse(wa.auto_send())

    def test_the_template_ticked_for_first_messages_wins(self):
        self.outreach_on(
            templates=[
                whatsapp_template_row(
                    template_name="other",
                    is_default=0,
                    body="Hi {{1}}",
                    variables="name",
                ),
                whatsapp_template_row(template_name="chosen", body="Hello {{1}}"),
            ]
        )
        self.assertEqual(wa.plan(self.facts())["template"], "chosen")


class TestSendingTheQueue(WhatsAppCase):
    def test_a_first_message_goes_as_the_template_with_its_blanks_filled(self):
        self.queue(self.to_lead())
        self.assertEqual(wa.send_pending(), 1)
        self.assertEqual(
            self.erp_calls("get_whatsapp_queue")[0][1], {"country_code": "91"}
        )
        sent = self.graph.sent()
        self.assertEqual(len(sent), 1)
        self.assertEqual(
            (sent[0]["to"], sent[0]["template"]["name"]), (self.number, "tbo_intro")
        )
        self.assertEqual(
            sent[0]["template"]["components"][0]["parameters"],
            [
                {"type": "text", "text": "Palm"},
                {"type": "text", "text": "You take bookings by phone only"},
            ],
        )
        report = self.report()
        self.assertEqual((report["state"], report["template"]), ("sent", "tbo_intro"))
        self.assertEqual(
            (report["conversation_id"], report["contact_id"]),
            (str(self.row().conversation_id), ""),
        )
        self.assertTrue(report["message_id"])
        self.assertEqual(
            report["text"],
            "Hi Palm, this is TBO. You take bookings by phone only. Can we talk?",
        )

    def test_inside_24_hours_the_text_goes_as_written_and_the_number_finds_the_chat(
        self,
    ):
        # the ids the ERP remembers are Chatwoot's: the number finds the chat
        self.queue(self.to_lead(window_open=True, contact_id="5", conversation_id="88"))
        wa.send_pending()
        sent = self.graph.sent()[0]
        self.assertEqual(
            (sent["type"], sent["text"]["body"]),
            ("text", "Hi, we help resorts take bookings online."),
        )
        report = self.report()
        self.assertIsNone(report["template"])
        self.assertEqual(report["conversation_id"], str(self.row().conversation_id))

    def test_the_leads_chat_is_found_again_by_the_number(self):
        self.queue(self.to_lead("OUT-1"), self.to_lead("OUT-2", window_open=True))
        wa.send_pending()
        reports = [params for _p, params in self.erp_calls("report_whatsapp")]
        self.assertEqual([r["state"] for r in reports], ["sent", "sent"])
        self.assertEqual(reports[0]["conversation_id"], reports[1]["conversation_id"])
        self.assertEqual(
            frappe.db.count(CONVERSATION, {"messaging_account": self.account.name}), 1
        )

    def test_no_template_means_manual_not_failed(self):
        self.outreach_on(templates=[])
        self.queue(self.to_lead())
        wa.send_pending()
        self.assertEqual(self.graph.sent(), [])
        self.assertEqual(self.report()["state"], "manual")

    def test_metas_refusal_is_reported_in_words(self):
        self.graph.routes["POST /messages"] = meta_refusal(131026)
        self.queue(self.to_lead())
        wa.send_pending()
        report = self.report()
        self.assertEqual(report["state"], "failed")
        self.assertIn("can't receive WhatsApp messages", report["error"])

    def test_one_failing_message_does_not_stop_the_rest(self):
        self.queue(
            self.to_lead("OUT-1", to="+919000000001"),
            self.to_lead("OUT-2", window_open=True),
        )
        account = wa.sender()
        with patch.object(wa, "sender", side_effect=[RuntimeError("boom"), account]):
            wa.send_pending()
        states = [params["state"] for _p, params in self.erp_calls("report_whatsapp")]
        self.assertEqual(states, ["failed", "sent"])

    def test_nothing_is_asked_without_an_inbox_or_with_automatic_sending_off(self):
        for values in ({"whatsapp_auto_send": 0}, {"whatsapp_inbox_id": 0}):
            self.outreach_on(**values)
            self.assertEqual(wa.send_pending(), 0)
        self.assertEqual(self.erp_calls("get_whatsapp_queue"), [])

    def test_an_inbox_that_is_no_whatsapp_account_sends_nothing(self):
        self.outreach_on(whatsapp_inbox_id=self.account.inbox_id + 100000)
        self.assertFalse(wa.inbox_ready())
        self.assertEqual(wa.send_pending(), 0)

    def test_the_default_country_code_is_passed_to_the_erp(self):
        self.outreach_on(whatsapp_country_code="+971")
        self.queue()
        wa.send_pending()
        self.assertEqual(
            self.erp_calls("get_whatsapp_queue")[0][1]["country_code"], "971"
        )

    def test_an_unreachable_erp_site_is_survived(self):
        self.crm.lead_answers["get_whatsapp_queue"] = CRMError("down")
        self.assertEqual(wa.send_pending(), 0)


class TestApproving(WhatsAppCase):
    def setUp(self):
        super().setUp()
        frappe.set_user(BDE)
        self.crm.lead_answers["approve_outreach"] = [{"name": "OUT-00001"}]
        self.crm.lead_answers["get_whatsapp_queue"] = []

    def test_with_an_inbox_approving_queues_it_for_chat_and_sends_soon(self):
        with patch.object(wa, "send_pending") as send:
            outreach_api.approve_outreach(["OUT-00001"])
        self.assertEqual(self.erp_calls("approve_outreach")[0][1]["send_whatsapp"], 1)
        send.assert_called_once()

    def test_without_an_inbox_it_stays_manual(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        with patch.object(wa, "send_pending") as send:
            outreach_api.approve_outreach(["OUT-00001"])
        self.assertEqual(self.erp_calls("approve_outreach")[0][1]["send_whatsapp"], 0)
        send.assert_not_called()

    def test_the_outbox_says_how_each_whatsapp_row_will_go(self):
        row = outreach_message(
            channel="WhatsApp",
            subject=None,
            whatsapp={
                "first_name": "Palm",
                "company_name": "Palm Resort",
                "why_call": "You take bookings by phone only",
                "window_open": False,
                "via_chat": False,
                "chat_status": None,
                "template": None,
            },
        )
        self.crm.lead_answers["get_outbox"] = outbox([row, outreach_message("OUT-2")])
        result = outreach_api.get_outbox()
        plan = result["rows"][0]["whatsapp"]["plan"]
        self.assertEqual(plan["mode"], "template")
        self.assertIn("Hi Palm", plan["preview"])
        self.assertTrue(result["whatsapp"]["sends_by_itself"])
        self.assertNotIn("plan", result["rows"][1].get("whatsapp") or {})

    def test_without_an_inbox_the_outbox_keeps_open_whatsapp(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        row = outreach_message(
            channel="WhatsApp",
            url="https://wa.me/919847012345?text=Hi",
            whatsapp={"window_open": False},
        )
        self.crm.lead_answers["get_outbox"] = outbox([row])
        result = outreach_api.get_outbox()
        self.assertEqual(result["rows"][0]["whatsapp"]["plan"]["mode"], "manual")
        self.assertFalse(result["whatsapp"]["connected"])
        self.assertTrue(result["rows"][0]["url"])


class TestIncoming(WhatsAppCase):
    def lead_says(self, text="Yes, tell me more", **fields):
        """The lead writes, with the AI ready to answer if the message ever reaches it."""
        return self.says(
            text={"body": text},
            answer=ai_chat_answer("Hello, how can I help?"),
            **fields,
        )

    def test_a_leads_reply_goes_to_the_erp_and_not_to_the_support_ai(self):
        self.crm.lead_answers["receive_whatsapp"] = {
            "matched": True,
            "lead": "CRM-LEAD-1",
        }
        message = self.lead_says()
        post, params = self.erp_calls("receive_whatsapp")[0]
        self.assertTrue(post)
        self.assertEqual(
            (params["phone"], params["text"], params["conversation_id"]),
            (self.lead, "Yes, tell me more", str(self.row().conversation_id)),
        )
        self.assertEqual(
            params["message_id"], str(self.kept(message["id"])[0].chatwoot_message_id)
        )
        self.last_ai.assert_not_called()
        self.assertEqual(self.graph.sent(), [], "the support AI never answers a lead")
        self.assertFalse(self.row().hd_ticket)
        # the BD has it: it isn't handed to the people who answer Messages
        self.assertNotEqual(self.row().status, "Open")

    def test_a_leads_open_chat_stays_open(self):
        self.crm.lead_answers["receive_whatsapp"] = {
            "matched": True,
            "lead": "CRM-LEAD-1",
        }
        self.lead_says()
        frappe.db.set_value(CONVERSATION, self.row().name, "status", "Open")
        # the next message would start with the AI, were it not a lead's
        with patch("helpdesk.channels.direct.starts_again_with_ai", return_value=True):
            self.lead_says("When can we talk?")
        self.assertEqual(self.row().status, "Open")
        self.last_ai.assert_not_called()
        self.assertEqual(self.graph.sent(), [])

    def test_a_chat_from_someone_else_goes_to_a_person(self):
        self.crm.lead_answers["receive_whatsapp"] = {"matched": False}
        self.lead_says("Hi, I need help with my invoice")
        self.assertEqual(len(self.erp_calls("receive_whatsapp")), 1)
        # purposes off: never the ERP support chat (the owner, 17 Dec 2026)
        self.assertEqual(self.row().status, "Open")
        self.last_ai.assert_not_called()
        self.assertEqual(self.graph.sent(), [])

    def test_another_accounts_chats_are_not_asked_about(self):
        other = connect_whatsapp(f"WA other {self.cid}")
        call_whatsapp_webhook(
            wa_delivery(
                other.channel_account, [wa_message(self.number, text={"body": "Hi"})]
            )
        )
        self.assertEqual(self.erp_calls("receive_whatsapp"), [])

    def test_an_erp_failure_shows_as_a_failed_event_and_the_ai_stays_out(self):
        self.crm.lead_answers["receive_whatsapp"] = CRMError("down")
        message = self.lead_says()
        self.last_ai.assert_not_called()
        self.assertEqual(
            frappe.db.get_value(EVENT, f"wa:{message['id']}", "status"), "Failed"
        )

    def test_an_unsigned_delivery_is_refused_before_anything_is_read(self):
        body = wa_delivery(
            self.number_id, [wa_message(self.number, text={"body": "Hi"})]
        )
        with self.assertRaises(frappe.AuthenticationError):
            call_whatsapp_webhook(body, signature=None)
        self.assertEqual(self.erp_calls("receive_whatsapp"), [])

    def test_a_replayed_delivery_is_handled_once(self):
        self.crm.lead_answers["receive_whatsapp"] = {"matched": True}
        message = wa_message(self.number, text={"body": "Yes"})
        self.assertTrue(self.deliver([message]).get("queued"))
        self.assertTrue(self.deliver([message]).get("duplicate"))
        self.assertEqual(len(self.erp_calls("receive_whatsapp")), 1)


class TestReceipts(WhatsAppCase):
    def setUp(self):
        super().setUp()
        self.sent = wa.deliver(
            wa.get_settings(), self.lead, "Palm Resort", {"first_name": "Palm"}
        )
        self.wamid = self.kept(direction="Out")[0].channel_message_id
        self.crm.lead_answers["whatsapp_status"] = {"matched": True}

    def tick(self, status, **fields):
        return self.deliver(
            statuses=[wa_status(self.wamid, status, self.number, **fields)]
        )

    def test_read_and_delivered_receipts_are_forwarded(self):
        for status in ("delivered", "read"):
            self.assertTrue(self.tick(status).get("queued"))
        calls = [params for _p, params in self.erp_calls("whatsapp_status")]
        self.assertEqual([c["status"] for c in calls], ["delivered", "read"])
        self.assertEqual(calls[0]["message_id"], self.sent["message_id"])

    def test_a_failure_carries_the_reason(self):
        self.tick(
            "failed",
            errors=[
                {
                    "code": 131026,
                    "title": "Message undeliverable",
                    "message": "Message undeliverable",
                }
            ],
        )
        error = self.erp_calls("whatsapp_status")[0][1]["error"]
        self.assertIn("can't receive WhatsApp messages", error)

    def test_ticks_outside_the_outreach_inbox_are_not_forwarded(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        self.tick("read")
        self.assertEqual(self.erp_calls("whatsapp_status"), [])


class TestTemplatesAndSettings(WhatsAppCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")

    def meta_has(self, *templates):
        self.graph.routes["GET /message_templates"] = {
            "data": list(templates),
            "paging": {"cursors": {"before": "A", "after": "A"}},
        }

    def test_approved_templates_are_read_from_meta(self):
        self.meta_has(
            {
                "name": "tbo_intro",
                "language": "en",
                "status": "APPROVED",
                "components": [{"type": "BODY", "text": "Hi {{1}}, new text {{2}}"}],
            },
            {
                "name": "tbo_offer",
                "language": "en",
                "status": "APPROVED",
                "components": [{"type": "BODY", "text": "Offer for {{1}}"}],
            },
            {"name": "tbo_draft", "language": "en", "status": "PENDING"},
        )
        result = api.sync_templates()
        self.assertTrue(result["ok"])
        names = {t["template_name"]: t for t in result["templates"]}
        self.assertEqual(set(names), {"tbo_intro", "tbo_offer"})
        self.assertTrue(names["tbo_intro"]["is_default"], "what the owner set is kept")
        self.assertEqual(names["tbo_intro"]["body"], "Hi {{1}}, new text {{2}}")
        self.assertIn("1 new", result["message"])

    def test_a_template_no_longer_approved_is_put_out_of_use(self):
        self.meta_has()
        result = api.sync_templates()
        self.assertFalse(result["templates"][0]["enabled"])

    def test_the_sync_says_in_words_when_meta_refuses(self):
        self.graph.routes["GET /message_templates"] = meta_refusal(
            200, "Permissions error"
        )
        result = api.sync_templates()
        self.assertFalse(result["ok"])
        self.assertIn("whatsapp_business_management", result["message"])

    def test_without_a_whatsapp_account_the_sync_says_what_to_connect(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        result = api.sync_templates()
        self.assertFalse(result["ok"])
        self.assertEqual(result["message"], wa.not_connected_text())

    def test_settings_are_saved_and_the_country_code_is_cleaned(self):
        saved = api.save_settings(
            {
                "whatsapp_inbox_id": self.account.inbox_id,
                "whatsapp_country_code": "+971",
                "whatsapp_auto_send": 0,
            },
            templates=json.dumps([whatsapp_template_row(template_name="mine")]),
        )
        self.assertEqual(saved["settings"]["whatsapp_country_code"], "971")
        self.assertEqual(saved["settings"]["whatsapp_inbox_id"], self.account.inbox_id)
        self.assertEqual([t["template_name"] for t in saved["templates"]], ["mine"])
        self.assertTrue(saved["connected"])

    def test_the_country_code_must_be_digits(self):
        with self.assertRaises(frappe.ValidationError):
            api.save_settings({"whatsapp_country_code": "IN"})

    def test_only_a_system_manager_may_change_them(self):
        frappe.set_user(BDE)
        with self.assertRaises(frappe.PermissionError):
            api.save_settings({"whatsapp_inbox_id": 1})
        with self.assertRaises(frappe.PermissionError):
            api.sync_templates()


class TestLeadReplyBox(WhatsAppCase):
    LEAD = {
        "lead_name": "Palm Resort",
        "company_name": "Palm Resort",
        "prospect": {"why_call": "You take bookings by phone only"},
    }

    def setUp(self):
        super().setUp()
        frappe.set_user(BDE)
        self.set_state()
        self.crm.lead_answers["get_lead"] = {"lead": dict(self.LEAD)}
        self.crm.lead_answers["log_lead_whatsapp"] = {"communication": "COMM-1"}

    def set_state(self, **fields):
        self.crm.lead_answers["get_lead_whatsapp"] = {
            **STATE,
            "to": self.lead,
            **fields,
        }

    def test_inside_24_hours_the_persons_own_words_go_and_are_logged(self):
        self.set_state(window_open=True, conversation_id="55", contact_id="6")
        result = api.reply("CRM-LEAD-1", text="Thanks, call you at 4?")
        sent = self.graph.sent()[0]
        self.assertEqual(
            (sent["type"], sent["text"]["body"]), ("text", "Thanks, call you at 4?")
        )
        row = self.row()
        post, params = self.erp_calls("log_lead_whatsapp")[0]
        self.assertTrue(post)
        self.assertEqual(
            (params["lead"], params["text"], params["conversation_id"]),
            ("CRM-LEAD-1", "Thanks, call you at 4?", str(row.conversation_id)),
        )
        self.assertTrue(result["chat_url"].endswith(f"/helpdesk/messages?c={row.name}"))
        # kept in Messages as the person's own reply
        self.assertEqual(self.kept(direction="Out")[0].author, BDE)

    def test_outside_24_hours_a_template_is_sent_instead_of_free_text(self):
        result = api.reply("CRM-LEAD-1", text="ignored free text")
        self.assertEqual(self.graph.sent()[0]["template"]["name"], "tbo_intro")
        self.assertIn("Hi Palm", self.erp_calls("log_lead_whatsapp")[0][1]["text"])
        self.assertEqual(result["template"], "tbo_intro")

    def test_an_unsubscribed_lead_cannot_be_written_to(self):
        self.set_state(blocked="The lead unsubscribed.")
        with self.assertRaises(frappe.ValidationError):
            api.reply("CRM-LEAD-1", text="Hi")
        self.assertEqual(self.graph.sent(), [])

    def test_someone_who_cannot_write_to_the_lead_cannot_send(self):
        self.set_state(can_write=False)
        with self.assertRaises(frappe.PermissionError):
            api.reply("CRM-LEAD-1", text="Hi")

    def test_without_an_inbox_it_says_to_use_open_whatsapp(self):
        enable_chatwoot_bridge(whatsapp_inbox_id=0)
        with self.assertRaises(frappe.ValidationError) as caught:
            api.reply("CRM-LEAD-1", text="Hi")
        self.assertIn("Open WhatsApp", str(caught.exception))

    def test_nothing_is_logged_when_meta_refuses(self):
        self.set_state(window_open=True)
        self.graph.routes["POST /messages"] = meta_refusal(131026)
        with self.assertRaises(frappe.ValidationError):
            api.reply("CRM-LEAD-1", text="Hi")
        self.assertEqual(self.erp_calls("log_lead_whatsapp"), [])

    def test_the_lead_page_carries_the_card_with_a_link_and_filled_templates(self):
        frappe.set_user("Administrator")
        wa.deliver(wa.get_settings(), self.lead, "Palm Resort", {"first_name": "Palm"})
        frappe.set_user(BDE)
        row = self.row()
        lead = {
            **self.LEAD,
            "whatsapp": {**STATE, "conversation_id": str(row.conversation_id)},
        }
        self.crm.lead_answers["get_lead"] = {"lead": lead}
        box = leads_api.get_lead("CRM-LEAD-1")["lead"]["whatsapp_box"]
        self.assertTrue(box["chat_ready"])
        self.assertTrue(box["chat_url"].endswith(f"/helpdesk/messages?c={row.name}"))
        self.assertIn("Hi Palm", box["templates"][0]["preview"])

    def test_an_id_messages_doesnt_know_gives_no_link(self):
        self.assertIsNone(wa.conversation_url(wa.get_settings(), str(2_140_000_000)))
