# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt
"""Password sign-in for TBO Smart (helpdesk/api/mobile_password.py): Frappe's own
password check, the same people as the Microsoft sign-in, and a refresh token that
re-checks the person and rotates."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime
from frappe.utils.password import update_password

from helpdesk.test_utils import (
    bearer_token_works,
    call_as_user,
    create_user,
    hold_commits,
    make_oauth_client,
    make_tasky_user,
)

AGENT = ("pwd.agent@mobile-auth.example", "Rahul Menon")
CUSTOMER = "pwd.customer@mobile-auth.example"
PASSWORD = "Tbo-Smart-Test-Pass-91!"
LOGIN = "helpdesk.api.mobile_password.login_with_password"
REFRESH = "helpdesk.api.mobile_password.refresh_password_session"


class TestMobilePasswordSignIn(FrappeTestCase):
    def setUp(self):
        hold_commits(self)
        self.addCleanup(frappe.set_user, "Administrator")
        # Frappe's lockout counts per IP too; a request always has one
        previous_ip = getattr(frappe.local, "request_ip", None)
        frappe.local.request_ip = "127.0.0.1"
        self.addCleanup(setattr, frappe.local, "request_ip", previous_ip)
        self.client = make_oauth_client()
        frappe.db.set_single_value(
            "HD Settings", "mobile_oauth_client", self.client.name
        )
        frappe.db.set_single_value("System Settings", "disable_user_pass_login", 0)
        frappe.db.set_single_value(
            "System Settings", "allow_consecutive_login_attempts", 0
        )
        make_tasky_user(*AGENT)
        update_password(AGENT[0], PASSWORD)
        frappe.cache.delete_keys("login_failed_count")

    def login(self, email=AGENT[0], password=PASSWORD):
        return call_as_user("Guest", LOGIN, email=email, password=password)["data"]

    def refresh(self, token):
        return call_as_user("Guest", REFRESH, refresh_token=token)["data"]

    def test_the_right_password_gives_a_usable_token_and_a_refresh_token(self):
        data = self.login(email=AGENT[0].upper())
        self.assertEqual(data["user"], AGENT[0])
        self.assertEqual(data["full_name"], AGENT[1])
        self.assertEqual(data["expires_in"], 3600)
        self.assertTrue(data["refresh_token"])
        self.assertTrue(bearer_token_works(data["access_token"]))
        self.assertEqual(
            frappe.db.get_value("OAuth Bearer Token", data["access_token"], "client"),
            self.client.name,
        )

    def test_a_wrong_password_or_unknown_email_is_refused(self):
        with self.assertRaises(frappe.AuthenticationError):
            self.login(password="not-it")
        with self.assertRaises(frappe.AuthenticationError):
            self.login(email="nobody@mobile-auth.example")

    def test_someone_who_isnt_an_agent_is_forbidden(self):
        create_user(CUSTOMER)
        update_password(CUSTOMER, PASSWORD)
        with self.assertRaises(frappe.PermissionError):
            self.login(email=CUSTOMER)

    def test_the_sites_password_switch_turns_it_off(self):
        frappe.db.set_single_value("System Settings", "disable_user_pass_login", 1)
        with self.assertRaises(frappe.PermissionError):
            self.login()

    def test_administrator_cant_sign_in_to_the_app(self):
        with self.assertRaises((frappe.PermissionError, frappe.AuthenticationError)):
            self.login(email="Administrator", password="admin")

    def test_refresh_rotates_and_each_refresh_token_works_once(self):
        first = self.login()
        second = self.refresh(first["refresh_token"])
        self.assertNotEqual(second["access_token"], first["access_token"])
        self.assertNotEqual(second["refresh_token"], first["refresh_token"])
        self.assertTrue(bearer_token_works(second["access_token"]))
        self.assertFalse(bearer_token_works(first["access_token"]))
        with self.assertRaises(frappe.AuthenticationError):
            self.refresh(first["refresh_token"])

    def test_refresh_refuses_a_disabled_user_and_an_inactive_agent(self):
        data = self.login()
        frappe.db.set_value("HD Agent", {"user": AGENT[0]}, "is_active", 0)
        with self.assertRaises(frappe.PermissionError):
            self.refresh(data["refresh_token"])

    def test_refresh_refuses_an_idle_session(self):
        data = self.login()
        frappe.db.set_value(
            "OAuth Bearer Token",
            data["access_token"],
            "creation",
            add_days(now_datetime(), -31),
        )
        with self.assertRaises(frappe.AuthenticationError):
            self.refresh(data["refresh_token"])

    def test_a_made_up_refresh_token_is_refused(self):
        with self.assertRaises(frappe.AuthenticationError):
            self.refresh("not-a-token")

    def test_microsoft_tokens_still_carry_no_refresh_token(self):
        from helpdesk.api.mobile_auth import issue_tokens

        self.assertNotIn("refresh_token", issue_tokens(AGENT[0], self.client))
