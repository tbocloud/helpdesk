from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase

from helpdesk.test_utils import (
    bot_cards,
    call_as_user,
    enable_chat_notifications,
    enable_teams_bot,
    get_chat_secret,
    give_teams_chat,
    hold_commits,
    make_error_log,
    make_tasky_user,
    make_teams_channel,
)

API = "helpdesk.api.chat_settings."
POST = "helpdesk.chat_notifications.requests.post"
MANAGER = ("manager.chat@chat-settings.example", "Divya Nair")
AGENT = ("agent.chat@chat-settings.example", "Rahul Das")
SLACK_TOKEN = "xoxb-test-token"


class ChatSettingsCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(
            frappe.clear_document_cache, "HD Chat Settings", "HD Chat Settings"
        )
        make_tasky_user(*MANAGER, roles=("Agent Manager",))
        make_tasky_user(*AGENT)
        enable_chat_notifications("Microsoft Teams")


class TestPermissions(ChatSettingsCase):
    def test_agents_can_neither_read_change_nor_test(self):
        calls = [
            ("get_settings", {}),
            ("save_settings", {"values": {"enabled": 0}}),
            ("send_test", {"target": "direct"}),
        ]
        with patch(POST) as post:
            for method, kwargs in calls:
                with self.assertRaises(frappe.PermissionError):
                    call_as_user(AGENT[0], API + method, **kwargs)
        self.assertFalse(post.called)
        self.assertTrue(frappe.db.get_single_value("HD Chat Settings", "enabled"))

    def test_agent_managers_can_change_the_settings(self):
        call_as_user(
            MANAGER[0], API + "save_settings", values={"email_when_unreachable": 0}
        )
        self.assertEqual(
            frappe.db.get_single_value("HD Chat Settings", "email_when_unreachable"),
            0,
        )


class TestMaskedRead(ChatSettingsCase):
    def test_the_slack_token_comes_back_masked_with_whether_it_is_set(self):
        result = call_as_user(MANAGER[0], API + "get_settings")

        # the Teams Workflow URLs are gone (Phase 38, release B): the token is the one secret
        self.assertEqual(
            result["secrets"], {"slack_bot_token": {"set": True, "masked": "xoxb-…"}}
        )
        self.assertEqual(result["settings"]["platform"], "Microsoft Teams")
        self.assertNotIn("teams_direct_webhook", result["settings"])
        body = frappe.as_json(result)
        for secret in (SLACK_TOKEN, "*****"):
            self.assertNotIn(secret, body)

    def test_an_empty_secret_is_not_set(self):
        enable_chat_notifications("Microsoft Teams", slack_bot_token="")
        result = call_as_user(MANAGER[0], API + "get_settings")
        self.assertEqual(
            result["secrets"]["slack_bot_token"], {"set": False, "masked": ""}
        )

    def test_the_last_delivery_problem_is_its_title_and_time_only(self):
        make_error_log("Chat escalation not posted", test_case=self)
        make_error_log("Some other error", test_case=self)

        problem = call_as_user(MANAGER[0], API + "get_settings")["last_problem"]

        self.assertEqual(problem["title"], "Chat escalation not posted")
        self.assertEqual(set(problem), {"title", "at"})


class TestReplace(ChatSettingsCase):
    def test_saving_without_a_secret_keeps_it(self):
        result = call_as_user(
            MANAGER[0],
            API + "save_settings",
            values={"email_when_unreachable": 0, "slack_bot_token": None},
        )
        self.assertEqual(get_chat_secret("slack_bot_token"), SLACK_TOKEN)
        self.assertNotIn(SLACK_TOKEN, frappe.as_json(result))

    def test_a_new_value_replaces_it(self):
        call_as_user(
            MANAGER[0],
            API + "save_settings",
            values={"slack_bot_token": "  xoxb-new-token "},
        )
        self.assertEqual(get_chat_secret("slack_bot_token"), "xoxb-new-token")

    def test_an_empty_value_removes_it(self):
        result = call_as_user(
            MANAGER[0], API + "save_settings", values={"slack_bot_token": ""}
        )
        self.assertIsNone(get_chat_secret("slack_bot_token"))
        self.assertFalse(result["secrets"]["slack_bot_token"]["set"])

    def test_a_workflow_url_sent_by_an_old_page_is_not_kept(self):
        url = "https://prod-01.westeurope.logic.azure.com/workflows/x/triggers/manual/paths/invoke?sig=old"
        call_as_user(
            MANAGER[0],
            API + "save_settings",
            values={"teams_direct_webhook": url, "teams_channel_webhook": url},
        )
        Auth = frappe.qb.Table("__Auth")
        stored = (
            frappe.qb.from_(Auth)
            .select(Auth.fieldname)
            .where(Auth.doctype == "HD Chat Settings")
            .run(pluck=True)
        )
        self.assertNotIn("teams_direct_webhook", stored)
        self.assertNotIn("teams_channel_webhook", stored)
        meta = frappe.get_meta("HD Chat Settings")
        for field in ("teams_direct_webhook", "teams_channel_webhook"):
            self.assertFalse(meta.has_field(field))


class TestSendTest(ChatSettingsCase):
    def test_a_direct_test_reaches_the_caller_by_the_bot(self):
        enable_teams_bot(self)
        chat = give_teams_chat(MANAGER[0])
        with patch(POST) as post:
            result = call_as_user(MANAGER[0], API + "send_test", target="direct")

        self.assertTrue(result["ok"])
        self.assertFalse(post.called)
        (card,) = bot_cards(self, chat)
        self.assertIn("Chat notifications are working", card["text"])

    def test_a_channel_test_posts_to_the_bots_channel_only(self):
        enable_teams_bot(self)
        channel = make_teams_channel("Escalations")
        give_teams_chat(MANAGER[0])
        enable_chat_notifications("Microsoft Teams", teams_bot_channel=channel.name)
        result = call_as_user(MANAGER[0], API + "send_test", target="channel")

        self.assertTrue(result["ok"])
        self.assertEqual(
            {path for _m, _u, path, _b in self.bot_calls},
            {f"/v3/conversations/{channel.channel_id}/activities"},
        )

    def test_a_direct_test_the_bot_cant_carry_says_why(self):
        enable_teams_bot(self)  # but the manager has no personal chat with it
        result = call_as_user(MANAGER[0], API + "send_test", target="direct")

        self.assertFalse(result["ok"])
        self.assertIn("can't reach you", result["message"])
        self.assertEqual(self.bot_calls, [])

    def test_a_missing_channel_says_to_pick_the_bots_channel(self):
        with patch(POST) as post:
            result = call_as_user(MANAGER[0], API + "send_test", target="channel")

        self.assertFalse(post.called)
        self.assertFalse(result["ok"])
        self.assertIn("pick the TBO Copilot bot's channel", result["message"])
        self.assertNotIn("Workflow", result["message"])

    def test_a_slack_refusal_gives_the_error_and_what_to_do(self):
        enable_chat_notifications("Slack")
        refused = MagicMock(status_code=200)
        refused.json.return_value = {"ok": False, "error": "invalid_auth"}
        with patch(POST, return_value=refused):
            result = call_as_user(MANAGER[0], API + "send_test", target="direct")

        self.assertFalse(result["ok"])
        self.assertIn("invalid_auth", result["message"])
        self.assertIn("copy it again", result["message"])

    def test_a_network_error_never_shows_the_url(self):
        enable_chat_notifications("Slack")
        error = requests.ConnectionError(
            "Max retries exceeded with url: https://slack.com/api/users.lookupByEmail?secret=x"
        )
        with patch(POST, side_effect=error):
            result = call_as_user(MANAGER[0], API + "send_test", target="direct")

        self.assertFalse(result["ok"])
        self.assertIn("ConnectionError", result["message"])
        self.assertNotIn("secret=", result["message"])

    def test_an_unknown_target_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            call_as_user(MANAGER[0], API + "send_test", target="everyone")
