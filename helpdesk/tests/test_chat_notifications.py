from unittest.mock import MagicMock, patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, nowdate

from helpdesk import chat_notifications
from helpdesk.copilot import teams
from helpdesk.test_utils import (
    bot_cards,
    enable_chat_notifications,
    enable_teams_bot,
    give_teams_chat,
    hold_commits,
    make_assignment,
    make_copilot_settings,
    make_project,
    make_task,
    make_tasky_user,
    make_teams_channel,
    make_ticket,
    run_as_user,
    send_task_reminder,
)

PM = ("pm.chat@chat-notify.example", "Rekha Pillai")
DEV = ("dev.chat@chat-notify.example", "Arjun Menon")


def ok_response(payload=None, status=200):
    response = MagicMock(status_code=status)
    response.json.return_value = payload or {"ok": True}
    return response


class ChatCase(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.addCleanup(
            frappe.clear_document_cache, "HD Chat Settings", "HD Chat Settings"
        )

        make_tasky_user(*PM, roles=("Project Manager",))
        make_tasky_user(*DEV)
        self.project = make_project(
            "Chat Rollout", members=[(DEV[0], "Developer")], owner=PM[0]
        ).name

    def due_soon_task(self, subject: str = "Configure GST"):
        task = make_task(self.project, subject, add_days(nowdate(), 1))
        self.assign(task.name)
        return task.name

    def assign(self, task: str):
        # the assignment's own chat message (tasky.new_assignments) isn't what these tests look at
        with patch("helpdesk.chat_notifications.send_direct", return_value=True):
            make_assignment("Task", task, DEV[0])


class TestTeams(ChatCase):
    """On Teams every message comes from the TBO Copilot bot (Phase 38, release B: Workflows
    removed). Bot Framework is faked: nothing reaches Microsoft."""

    def setUp(self):
        super().setUp()
        enable_teams_bot(self)
        http = patch("helpdesk.chat_notifications.requests.post")
        self.http_post = http.start()
        self.addCleanup(http.stop)

    def test_reminder_goes_to_teams_by_the_bot_instead_of_email(self):
        enable_chat_notifications("Microsoft Teams")
        chat = give_teams_chat(DEV[0])
        task = self.due_soon_task()
        with patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)

        (card,) = [c for c in bot_cards(self, chat) if "Configure GST" in c["text"]]
        self.assertTrue(card["links"][0].endswith(f"/helpdesk/my-work?task={task}"))
        self.assertFalse(sendmail.called)
        self.http_post.assert_not_called()

    def test_escalations_are_posted_to_the_bots_channel_once(self):
        channel = make_teams_channel("Escalations")
        enable_chat_notifications("Microsoft Teams", teams_bot_channel=channel.name)
        task = make_task(self.project, "Go-live checklist", add_days(nowdate(), -5))
        self.assign(task.name)
        send_task_reminder(task.name, escalate=True)
        send_task_reminder(task.name, escalate=True)

        posts = [c["text"] for c in bot_cards(self, channel.channel_id)]
        self.assertEqual(posts, ["Due tomorrow: Go-live checklist"])
        self.http_post.assert_not_called()

    def test_a_person_the_bot_cant_reach_gets_an_email_and_no_teams_message(self):
        # no personal chat with the bot: no Teams message, no error, an email
        enable_chat_notifications("Microsoft Teams")
        task = self.due_soon_task()
        with patch("frappe.sendmail") as sendmail, patch.object(
            frappe, "log_error"
        ) as log_error:
            send_task_reminder(task)
        self.assertIn(DEV[0], [c.kwargs["recipients"] for c in sendmail.call_args_list])
        self.assertEqual(self.bot_calls, [])
        self.http_post.assert_not_called()
        titles = [c.kwargs.get("title") for c in log_error.call_args_list]
        self.assertNotIn("Chat notification not sent", titles)
        self.assertNotIn(chat_notifications.BOT_DIRECT_ERROR, titles)

        # with "Email people who can't be reached in chat" off: nothing at all
        enable_chat_notifications("Microsoft Teams", email_when_unreachable=0)
        task = self.due_soon_task("Bank reconciliation")
        with patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)
        self.assertFalse(sendmail.called)
        self.assertEqual(self.bot_calls, [])

    def test_with_the_bot_off_people_get_an_email(self):
        give_teams_chat(DEV[0])
        make_copilot_settings(teams_bot_enabled=0)
        enable_chat_notifications("Microsoft Teams")
        task = self.due_soon_task()
        with patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)
        self.assertIn(DEV[0], [c.kwargs["recipients"] for c in sendmail.call_args_list])
        self.assertEqual(self.bot_calls, [])

    def test_a_failed_bot_message_falls_back_to_email(self):
        enable_chat_notifications("Microsoft Teams")
        give_teams_chat(DEV[0])
        task = self.due_soon_task()
        with patch.object(
            teams, "send_card", side_effect=teams.TeamsError("Bot Framework POST: 500")
        ), patch("frappe.sendmail") as sendmail, patch.object(
            frappe, "log_error"
        ) as log_error:
            send_task_reminder(task)
        emailed = [c.kwargs["recipients"] for c in sendmail.call_args_list]
        self.assertIn(DEV[0], emailed)
        self.assertIn(
            chat_notifications.BOT_DIRECT_ERROR,
            [c.kwargs.get("title") for c in log_error.call_args_list],
        )

    def test_without_the_bots_escalation_channel_nothing_is_posted(self):
        enable_chat_notifications("Microsoft Teams")  # no channel picked
        self.assertIsNone(chat_notifications.channel_route("Escalated"))
        chat_notifications.deliver_escalation("Copilot needs a person", "/tickets/7")

        channel = make_teams_channel("Escalations")
        enable_chat_notifications("Microsoft Teams", teams_bot_channel=channel.name)
        channel.db_set("active", 0)  # the bot was removed from the team
        self.assertFalse(chat_notifications.post_to_channel("Escalated"))

        channel.db_set("active", 1)
        make_copilot_settings(teams_bot_enabled=0)  # the bot is off
        self.assertFalse(chat_notifications.post_to_channel("Escalated"))
        self.assertEqual(self.bot_calls, [])
        self.http_post.assert_not_called()

    def test_test_message_checks_only_the_channel_when_that_is_all(self):
        channel = make_teams_channel("Escalations")
        enable_chat_notifications("Microsoft Teams", teams_bot_channel=channel.name)
        with patch.object(frappe, "msgprint") as told:
            # Administrator has no personal chat with the bot
            result = chat_notifications.send_test_message()

        self.assertEqual(result, {"direct": False, "channel": True})
        self.assertEqual(
            [c["text"] for c in bot_cards(self, channel.channel_id)],
            [chat_notifications.setup_check_text()],
        )
        self.assertIn("can't reach you", told.call_args.args[0])

    def test_test_message_needs_the_bot(self):
        enable_chat_notifications("Microsoft Teams")
        with self.assertRaises(frappe.ValidationError) as caught:
            chat_notifications.send_test_message()
        self.assertIn("TBO Copilot bot", str(caught.exception))
        self.assertEqual(self.bot_calls, [])


class TestOutsideLinks(ChatCase):
    def test_outside_links_are_kept_and_pages_get_the_helpdesk_prefix(self):
        pr = "https://github.com/tbocloud/helpdesk/pull/26"
        self.assertEqual(chat_notifications.helpdesk_url(pr), pr)
        self.assertTrue(
            chat_notifications.helpdesk_url("/tickets/7").endswith(
                "/helpdesk/tickets/7"
            )
        )
        self.assertTrue(
            chat_notifications.helpdesk_url(None).endswith("/helpdesk/my-work")
        )


class TestSlack(ChatCase):
    def slack(self, found=True):
        def respond(url, json=None, **kwargs):
            if url.endswith("users.lookupByEmail"):
                if not found:
                    return ok_response({"ok": False, "error": "users_not_found"})
                return ok_response({"ok": True, "user": {"id": "U123"}})
            return ok_response()

        return patch("helpdesk.chat_notifications.requests.post", side_effect=respond)

    def test_reminder_is_a_slack_dm(self):
        enable_chat_notifications("Slack")
        task = self.due_soon_task()
        with self.slack() as post, patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)

        messages = [
            c for c in post.call_args_list if c.args[0].endswith("chat.postMessage")
        ]
        self.assertEqual(messages[0].kwargs["json"]["channel"], "U123")
        self.assertEqual(
            messages[0].kwargs["headers"]["Authorization"], "Bearer xoxb-test-token"
        )
        self.assertFalse(sendmail.called)

    def test_people_not_in_slack_get_an_email_unless_turned_off(self):
        enable_chat_notifications("Slack")
        task = self.due_soon_task()
        with self.slack(found=False), patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)
        self.assertTrue(sendmail.called)

        frappe.db.delete("HD Notification")
        enable_chat_notifications("Slack", email_when_unreachable=0)
        with self.slack(found=False), patch("frappe.sendmail") as sendmail:
            send_task_reminder(task)
        self.assertFalse(sendmail.called)

    def test_mentions_go_to_slack_too(self):
        enable_chat_notifications("Slack")
        ticket = make_ticket(subject="Invoice mismatch")
        with self.slack() as post, patch("frappe.sendmail") as sendmail:
            frappe.get_doc(
                {
                    "doctype": "HD Notification",
                    "notification_type": "Mention",
                    "user_from": PM[0],
                    "user_to": DEV[0],
                    "reference_ticket": ticket.name,
                    "message": "<p>Please check the <b>tax</b> row</p>",
                }
            ).insert(ignore_permissions=True)

        text = next(
            c.kwargs["json"]["text"]
            for c in post.call_args_list
            if c.args[0].endswith("chat.postMessage")
        )
        self.assertIn("mentioned you in ticket", text)
        self.assertIn("Please check the tax row", text)
        self.assertFalse(sendmail.called)

    def test_slack_control_characters_are_escaped(self):
        self.assertEqual(
            chat_notifications.slack_escape("<b> & <@U1>"),
            "&lt;b&gt; &amp; &lt;@U1&gt;",
        )

    def test_channel_name_instead_of_id_is_refused(self):
        with self.assertRaises(frappe.ValidationError):
            enable_chat_notifications("Slack", slack_escalation_channel="#general")


class TestSettings(ChatCase):
    def test_disabled_means_email_as_before(self):
        task = self.due_soon_task()
        with patch("helpdesk.chat_notifications.requests.post") as post, patch(
            "frappe.sendmail"
        ) as sendmail:
            send_task_reminder(task)
        self.assertFalse(post.called)
        self.assertTrue(sendmail.called)

    def test_only_system_managers_send_a_test(self):
        enable_chat_notifications("Microsoft Teams")
        with patch("helpdesk.chat_notifications.requests.post") as post:
            with self.assertRaises(frappe.PermissionError):
                run_as_user(DEV[0], chat_notifications.send_test_message)
        self.assertFalse(post.called)
