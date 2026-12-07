from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from helpdesk import error_alerts
from helpdesk.api import chat_settings
from helpdesk.helpdesk.doctype.hds_support_connection.hds_support_connection import (
    OUTAGE_TITLE,
)
from helpdesk.test_utils import (
    enable_chat_notifications,
    hold_commits,
    make_error_log,
    make_tasky_user,
    make_teams_channel,
)


class TestErrorAlerts(FrappeTestCase):
    # Error Log is a MyISAM table: a rollback never removes its rows, so the tests never delete
    # the site's errors; the checkpoint starts now (only this test's errors are new) and each
    # error a test makes is deleted when it ends
    def setUp(self):
        hold_commits(self)
        self.addCleanup(
            frappe.clear_document_cache, "HD Chat Settings", "HD Chat Settings"
        )
        self.now = now_datetime()
        # the TBO Copilot bot's escalation channel; the posts themselves are faked
        self.channel = make_teams_channel("Error alerts").name
        enable_chat_notifications(
            teams_bot_channel=self.channel,
            post_error_alerts=1,
            ignored_error_titles="",
            errors_checked_until=self.now,
        )

    def error(self, title: str, at=None):
        return make_error_log(title, at=at, test_case=self)

    def run_digest(self):
        with patch("helpdesk.error_alerts.post_to_channel") as post:
            error_alerts.post_error_digest()
        return post

    def test_new_errors_are_posted_once_grouped_by_title(self):
        for _i in range(3):
            self.error("Ticket pull failed")
        self.error("Triage failed")

        post = self.run_digest()

        post.assert_called_once()
        text, url = post.call_args.args
        self.assertIn("4 new error(s)", text)
        self.assertLess(
            text.index("3 × Ticket pull failed"), text.index("1 × Triage failed")
        )
        self.assertTrue(url.endswith("/app/error-log"))

        # the checkpoint moved on: the same errors aren't posted again
        self.assertFalse(self.run_digest().called)

    def test_errors_before_the_checkpoint_are_not_posted(self):
        self.error("Old failure", at=add_to_date(self.now, hours=-2))
        self.assertFalse(self.run_digest().called)

    def test_ignored_and_chat_errors_are_left_out(self):
        enable_chat_notifications(
            teams_bot_channel=self.channel,
            post_error_alerts=1,
            ignored_error_titles="Noisy Import\n",
            errors_checked_until=self.now,
        )
        self.error("noisy import of contacts")
        self.error("Chat escalation not posted")
        self.assertFalse(self.run_digest().called)

        self.error("Invoice sync failed")
        text = self.run_digest().call_args.args[0]
        self.assertIn("1 × Invoice sync failed", text)
        self.assertNotIn("Chat escalation", text)

    def test_long_lists_are_cut_short(self):
        for i in range(error_alerts.MAX_TITLES + 2):
            self.error(f"Failure {chr(ord('A') + i)}")
        text = self.run_digest().call_args.args[0]
        self.assertIn("…and 2 more kind(s).", text)

    def test_nothing_is_posted_when_alerts_or_chat_are_off(self):
        self.error("Ticket pull failed")
        frappe.db.set_single_value("HD Chat Settings", "post_error_alerts", 0)
        self.assertFalse(self.run_digest().called)

        frappe.db.set_single_value("HD Chat Settings", "post_error_alerts", 1)
        frappe.db.set_single_value("HD Chat Settings", "enabled", 0)
        self.assertFalse(self.run_digest().called)

    def test_titles_that_differ_only_by_a_number_are_one_line(self):
        for ticket in (101, 102, 103):
            self.error(f"Status push failed for {ticket}")
        self.error("Triage failed")

        text = self.run_digest().call_args.args[0]
        self.assertIn("3 × Status push failed for", text)
        self.assertIn("(and 2 similar)", text)
        self.assertIn("1 × Triage failed", text)
        self.assertNotIn("1 × Status push", text)


class TestMarkOldSyncErrorsSeen(FrappeTestCase):
    # Error Log is a MyISAM table (no rollback): the site's own errors are never deleted or
    # marked; the sync titles are narrowed to this test's own, and its errors are deleted after
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        self.assertIn("Ticket pull failed for ", error_alerts.SYNC_ERROR_TITLES)
        self.assertIn(OUTAGE_TITLE, error_alerts.SYNC_ERROR_TITLES)
        titles = patch.object(
            error_alerts,
            "SYNC_ERROR_TITLES",
            ("Ticket pull failed for TBO-TEST-", f"{OUTAGE_TITLE} Test site"),
        )
        titles.start()
        self.addCleanup(titles.stop)
        two_days_ago = add_to_date(now_datetime(), days=-2)
        self.old_sync = make_error_log(
            "Ticket pull failed for TBO-TEST-00002", at=two_days_ago, test_case=self
        ).name
        self.old_outage = make_error_log(
            f"{OUTAGE_TITLE} Test site", at=two_days_ago, test_case=self
        ).name
        self.new_sync = make_error_log(
            "Ticket pull failed for TBO-TEST-00001", test_case=self
        ).name
        self.old_other = make_error_log(
            "Triage failed", at=two_days_ago, test_case=self
        ).name

    def seen(self, name) -> int:
        return frappe.db.get_value("Error Log", name, "seen")

    def test_a_system_manager_marks_only_old_sync_errors(self):
        result = chat_settings.mark_old_sync_errors_seen()

        self.assertEqual(result["ok"], True)
        self.assertIn("2", result["message"])
        self.assertEqual((self.seen(self.old_sync), self.seen(self.old_outage)), (1, 1))
        self.assertEqual((self.seen(self.new_sync), self.seen(self.old_other)), (0, 0))

    def test_others_cant(self):
        user = make_tasky_user(
            "manager.errors@error-alerts.example", "Divya Rao", roles=("Agent Manager",)
        )
        frappe.set_user(user)
        with self.assertRaises(frappe.PermissionError):
            chat_settings.mark_old_sync_errors_seen()
        frappe.set_user("Administrator")
        self.assertEqual(self.seen(self.old_sync), 0)
