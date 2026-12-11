# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Connect mailbox (phase 44): an Email messaging account's mailbox signed in with Microsoft 365,
as Chatwoot's email inbox was, instead of an Email Account set up by hand (docs/messages.md).

The Microsoft app is registered once (HD Chatwoot Settings → Mail sign-in). Each mailbox gets its
own Connected App from it: Frappe keeps one token per Connected App and person, so one admin can
connect info@ and sales@ without the second sign-in replacing the first. All of them come back to
one address (`callback`), the only one the Microsoft app needs. The sign-in's token then lets the
mailbox's Email Account read by IMAP and send by SMTP, as Frappe's own OAuth sign-in does; Frappe
tests both when the account is saved."""

from urllib.parse import quote, urlencode

import frappe
import jwt
from frappe import _
from frappe.utils import (
    format_datetime,
    get_datetime,
    get_fullname,
    get_url,
    now_datetime,
    strip_html,
    validate_email_address,
)

from helpdesk import channels

ACCOUNT = channels.MESSAGING_ACCOUNT
SETTINGS = "HD Chatwoot Settings"
APP = "Connected App"
TOKEN = "Token Cache"
EMAIL_ACCOUNT = "Email Account"
TICKET = "HD Ticket"
CALLBACK = "/api/method/helpdesk.channels.mail_signin.callback"
# each mailbox's Connected App is named by this and its address
APP_PREFIX = "TBO Mail: "
AUTHORITY = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/{endpoint}"
# any work or school account, when the settings name no tenant
ANY_TENANT = "organizations"
SCOPES = (
    "https://outlook.office.com/IMAP.AccessAsUser.All",
    "https://outlook.office.com/SMTP.Send",
    "offline_access",
    "openid",
    "email",
)
# Microsoft 365's mail servers, for reading (IMAP) and sending (SMTP)
SERVERS = {
    "service": "Outlook.com",
    "email_server": "outlook.office365.com",
    "use_imap": 1,
    "use_ssl": 1,
    "incoming_port": "993",
    "smtp_server": "smtp.office365.com",
    "smtp_port": "587",
    "use_tls": 1,
}
MAX_STATUS = 1000
SAVEPOINT = "mail_signin"


def redirect_uri() -> str:
    """The one address to add to the Microsoft app's Web redirect URIs."""
    return get_url(CALLBACK)


def app_name_for(address: str) -> str:
    return f"{APP_PREFIX}{address}"


def keep_redirect_uri(doc, method=None):
    """Connected App validate: a mailbox's app keeps the address its sign-in comes back to (Frappe
    sets its own on every save)."""
    if (doc.provider_name or "").startswith(APP_PREFIX):
        doc.redirect_uri = redirect_uri()


# --- start ------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def connect(account: str) -> str:
    """The Microsoft sign-in link for this Email messaging account's mailbox. The sign-in asks for
    the mailbox's address, and comes back to `callback`."""
    doc = frappe.get_doc(ACCOUNT, str(account or ""))
    doc.check_permission("write")
    if doc.connection != channels.EMAIL:
        frappe.throw(_("Only an Email account connects a mailbox."))
    address = (doc.mailbox_address or "").strip().lower()
    if not address or not validate_email_address(address):
        frappe.throw(_("Add the mailbox address first, and save."))
    settings = frappe.get_single(SETTINGS)
    client_id = (settings.get("mail_client_id") or "").strip()
    secret = settings.get_password("mail_client_secret", raise_exception=False)
    if not client_id or not secret:
        frappe.throw(
            _(
                "Add the Microsoft app first: HD Chatwoot Settings → Mail sign-in (Microsoft 365)."
            )
        )
    app = mailbox_app(address, settings, client_id, secret)
    # Frappe keeps the sign-in's state on a Token Cache of this app and person, and commits it
    return app.initiate_web_application_flow(
        user=frappe.session.user, success_uri=form_path(doc.name)
    )


def mailbox_app(address: str, settings, client_id: str, secret: str):
    """The mailbox's Connected App, made or brought up to date from the settings."""
    name = frappe.db.get_value(APP, {"provider_name": app_name_for(address)})
    app = frappe.get_doc(APP, name) if name else frappe.new_doc(APP)
    tenant = (settings.get("mail_tenant_id") or "").strip() or ANY_TENANT
    app.update(
        {
            "provider_name": app_name_for(address),
            "client_id": client_id,
            "client_secret": secret,
            "authorization_uri": AUTHORITY.format(tenant=tenant, endpoint="authorize"),
            "token_uri": AUTHORITY.format(tenant=tenant, endpoint="token"),
        }
    )
    app.set("scopes", [{"scope": scope} for scope in SCOPES])
    # Microsoft's sign-in opens on the mailbox's address, and always lets the person choose
    app.set(
        "query_parameters",
        [
            {"key": "login_hint", "value": address},
            {"key": "prompt", "value": "select_account"},
        ],
    )
    app.save(ignore_permissions=True)
    return app


def form_path(account: str) -> str:
    return f"/app/hd-messaging-account/{quote(str(account))}"


# --- back from Microsoft ----------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["GET"])
def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
):
    """Microsoft's answer: the sign-in's token kept, the mailbox's Email Account made (or switched
    to the sign-in) and tested, and the messaging account linked to it. The person who started
    the sign-in lands back on the account, whose Mailbox Sign-in says how it went."""
    if frappe.session.user == "Guest":
        return redirect(
            "/login?" + urlencode({"redirect-to": frappe.request.full_path})
        )
    cache = (
        frappe.db.get_value(
            TOKEN,
            {"state": str(state), "user": frappe.session.user},
            ["name", "connected_app"],
            as_dict=True,
        )
        if state
        else None
    )
    app_name = cache and frappe.db.get_value(APP, cache.connected_app, "provider_name")
    if not app_name or not app_name.startswith(APP_PREFIX):
        frappe.throw(
            _(
                "This sign-in wasn't started here, or was used already. Press Connect Mailbox again."
            ),
            frappe.PermissionError,
        )
    address = app_name[len(APP_PREFIX) :]
    account = frappe.db.get_value(
        ACCOUNT, {"connection": channels.EMAIL, "mailbox_address": address}
    )
    if not account or not frappe.has_permission(ACCOUNT, "write", doc=account):
        frappe.throw(
            _("No Email account of yours has the mailbox {0}.").format(address),
            frappe.PermissionError,
        )
    # a GET request: Frappe commits only when told to
    frappe.local.flags.commit = True
    if error or not code:
        frappe.db.set_value(TOKEN, cache.name, "state", None)
        note(
            account,
            _("Not connected: Microsoft said {0}").format(
                error_description or error or _("nothing")
            ),
        )
        return redirect(form_path(account))
    try:
        # Frappe commits the token as it keeps it, so the rollback point comes after
        signed_in = keep_token(cache.name, cache.connected_app, code)
        frappe.db.savepoint(SAVEPOINT)
        try:
            email_account, made = mailbox_account(address, cache.connected_app)
            doc = frappe.get_doc(ACCOUNT, account)
            doc.email_account = email_account
            if made and not doc.mailbox_connected_at:
                # a new Email Account's first sync would fetch the inbox's unread mail
                doc.mailbox_connected_at = now_datetime()
            doc.save(ignore_permissions=True)
        except Exception:
            frappe.db.rollback(save_point=SAVEPOINT)
            raise
    except Exception as e:  # noqa: BLE001 - said on the account, in words
        frappe.clear_last_message()
        frappe.log_error(title=_("Mailbox {0} not connected").format(address))
        frappe.db.set_value(TOKEN, cache.name, "state", None)
        note(account, _("Not connected: {0}").format(reason(e)))
        return redirect(form_path(account))
    note(
        account,
        _("Connected {0} by {1}, signed in as {2}.").format(
            format_datetime(now_datetime(), "d MMM yyyy, HH:mm"),
            get_fullname(frappe.session.user),
            signed_in or address,
        ),
    )
    return redirect(form_path(account))


def keep_token(cache: str, app_name: str, code: str) -> str:
    """The sign-in's code traded for its token, kept on the Token Cache (Frappe refreshes it from
    there). Returns the Microsoft account that signed in, from its ID token, or ""."""
    app = frappe.get_doc(APP, app_name)
    session = app.get_oauth2_session(init=True)
    token = session.fetch_token(
        app.token_uri,
        code=code,
        client_secret=app.get_password("client_secret"),
        include_client_id=True,
    )
    frappe.get_doc(TOKEN, cache).update_data(token)
    return signed_in_as(token)


def signed_in_as(token: dict) -> str:
    """The signed-in account's address from the ID token, only to show it: the token itself came
    straight from Microsoft over TLS, so its signature isn't checked here."""
    try:
        claims = jwt.decode(
            str(token.get("id_token") or ""), options={"verify_signature": False}
        )
    except jwt.PyJWTError:
        return ""
    return str(claims.get("preferred_username") or claims.get("email") or "")[:140]


def mailbox_account(address: str, app_name: str) -> tuple[str, bool]:
    """The mailbox's Email Account, made or switched to the sign-in: it reads INBOX into tickets
    and sends, on Microsoft 365's servers. Saving it makes Frappe test both connections. Returns
    its name, and whether it was made now."""
    name = frappe.db.get_value(EMAIL_ACCOUNT, {"email_id": address})
    doc = frappe.get_doc(EMAIL_ACCOUNT, name) if name else frappe.new_doc(EMAIL_ACCOUNT)
    if not name:
        doc.email_account_name = address
        doc.email_id = address
        doc.append_to = TICKET
        doc.initial_sync_count = "100"
    doc.update(
        {
            **SERVERS,
            "auth_method": "OAuth",
            "connected_app": app_name,
            "connected_user": frappe.session.user,
            "backend_app_flow": 0,
            "awaiting_password": 0,
            "login_id_is_different": 0,
            "enable_incoming": 1,
            "enable_outgoing": 1,
        }
    )
    if not doc.get("imap_folder"):
        doc.append("imap_folder", {"folder_name": "INBOX", "append_to": TICKET})
    doc.save(ignore_permissions=True)
    return doc.name, not name


def older_than_connection(email_account: str | None, date) -> bool:
    """Whether a new mail (not a reply) was sent before Connect Mailbox first connected its
    mailbox. Frappe takes a new account's unread mail for new mail, so without this every unread
    mail in the inbox would open a conversation; it stays in the mailbox instead."""
    if not email_account or not date:
        return False
    connected = frappe.db.get_value(
        ACCOUNT,
        {"connection": channels.EMAIL, "email_account": str(email_account)},
        "mailbox_connected_at",
    )
    return bool(connected) and get_datetime(date) < get_datetime(connected)


def reason(error: Exception) -> str:
    return str(error).strip() or type(error).__name__


def note(account: str, text: str):
    """Mailbox Sign-in on the form, as plain text: Frappe's messages may carry HTML, and
    Microsoft's error comes back in the sign-in's address."""
    frappe.db.set_value(
        ACCOUNT,
        account,
        "mailbox_status",
        strip_html(text).strip()[:MAX_STATUS],
        update_modified=False,
    )


def redirect(location: str):
    frappe.local.response["type"] = "redirect"
    frappe.local.response["location"] = location
