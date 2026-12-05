"""Password sign-in for the TBO Smart app (docs/tbo-smart-api.md, "Password sign-in").

Beside Microsoft: the person's email and this site's password give the same OAuth Bearer
Token the Microsoft exchange gives (helpdesk.api.mobile_auth), so every endpoint, revoke
and the access rules work unchanged. The password is checked by Frappe's own login
(LoginManager.authenticate): the consecutive-failure lockout, the IP lockout and the
Authentication Log all apply, and System Settings → "Disable Username/Password Login"
turns this off too. An account with two-factor login, or whose password has expired, is
told to use Microsoft or the website instead: the app has no OTP step.

There is no Microsoft account behind such a session, so it gets a refresh token.
refresh_password_session trades it for new tokens and checks the person again each time
(enabled, an active agent, an allowed role, password sign-in still on); it rotates the
refresh token (the old pair is revoked) and refuses one unused for REFRESH_IDLE_DAYS.
Disabling the User or deactivating the agent ends the session at the next renewal, within
the hour. The app never stores the password.
"""

import frappe
from frappe import _
from frappe.auth import LoginManager
from frappe.rate_limiter import rate_limit
from frappe.twofactor import should_run_2fa
from frappe.utils import add_days, now_datetime

from helpdesk.api.mobile import API_VERSION, RATE_WINDOW_SECONDS
from helpdesk.api.mobile_auth import (
    check_app_user,
    issue_tokens,
    missing_scopes,
    refuse,
)

# per IP address (an office shares one), per minute; Frappe's own lockout counts per user
PASSWORD_RATE_LIMIT = 10
REFRESH_RATE_LIMIT = 60
# a session nobody used for this long must sign in again
REFRESH_IDLE_DAYS = 30
BLOCKED_USERS = ("Administrator", "Guest")


# guest by design: the caller has no session yet; the password is the credential
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
@rate_limit(limit=PASSWORD_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def login_with_password(email: str, password: str) -> dict:
    """Email and password in, this site's access and refresh tokens out."""
    client = mobile_client()
    user = check_password(email, password)
    check_app_user(user, client)
    return {"v": API_VERSION, "data": issue_tokens(user, client, refresh=True)}


@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep
@rate_limit(limit=REFRESH_RATE_LIMIT, seconds=RATE_WINDOW_SECONDS)
def refresh_password_session(refresh_token: str) -> dict:
    """A password session's refresh token in, new access and refresh tokens out."""
    client = mobile_client()
    ended = _("Your session ended. Sign in again.")
    row = frappe.db.get_value(
        "OAuth Bearer Token",
        {
            "refresh_token": refresh_token or "",
            "status": "Active",
            "client": client.name,
        },
        ["name", "user", "creation"],
        as_dict=True,
    )
    if not refresh_token or not row:
        refuse("unknown_refresh", ended)
    # one use: whatever happens next, this pair is spent
    revoke(row.name)
    if row.creation < add_days(now_datetime(), -REFRESH_IDLE_DAYS):
        refuse("idle_session", ended)
    if password_login_off():
        refuse("password_login_off", ended)
    if not frappe.db.get_value("User", row.user, "enabled"):
        refuse(
            "disabled_user",
            _("Your TBO account isn't set up for TBO Support."),
            frappe.PermissionError,
        )
    check_app_user(row.user, client)
    return {"v": API_VERSION, "data": issue_tokens(row.user, client, refresh=True)}


def mobile_client():
    """The app's OAuth Client (HD Settings → Mobile OAuth Client)."""
    name = frappe.db.get_single_value("HD Settings", "mobile_oauth_client")
    if not name:
        refuse(
            "no_client",
            _("Sign-in to TBO Smart isn't set up on this site."),
            frappe.PermissionError,
        )
    client = frappe.get_cached_doc("OAuth Client", name)
    if missing_scopes(client.scopes):
        refuse(
            "client_scopes",
            _("Sign-in to TBO Smart isn't set up correctly on this site."),
            frappe.PermissionError,
        )
    return client


def password_login_off() -> bool:
    return bool(frappe.get_system_settings("disable_user_pass_login"))


def check_password(email: str, password: str) -> str:
    """The user, once Frappe's own login accepts the password. A wrong one raises
    AuthenticationError (401) and counts towards the lockout."""
    if password_login_off():
        refuse(
            "password_login_off",
            _("Password sign-in is turned off on this site. Sign in with Microsoft."),
            frappe.PermissionError,
        )
    email = (email or "").strip()
    # LoginManager() would start a web session; only its password check is wanted
    manager = LoginManager.__new__(LoginManager)
    manager.authenticate(user=email, pwd=password or "")
    user = manager.user
    if user in BLOCKED_USERS:
        refuse(
            "blocked_user",
            _("This account can't sign in to TBO Smart."),
            frappe.PermissionError,
        )
    if should_run_2fa(user):
        refuse(
            "two_factor",
            _("Your account uses two-factor sign-in. Sign in with Microsoft instead."),
            frappe.PermissionError,
        )
    if manager.force_user_to_reset_password():
        refuse(
            "password_expired",
            _(
                "Your password has expired. Set a new one on the TBO website, then sign in."
            ),
            frappe.PermissionError,
        )
    return user


def revoke(token: str) -> None:
    frappe.db.set_value("OAuth Bearer Token", token, "status", "Revoked")
