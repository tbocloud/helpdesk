"""Publishing through Postiz from the content calendar (docs/postiz-publishing.md).

Settings are for System Managers. Channels and publishing follow `can_handle_credentials`
(a project's managers and lead, the Digital Marketing Head, System Managers; never a
Sales Employee). No function here returns the API key."""

import functools
import hmac

import frappe
from frappe import _
from frappe.utils import cstr

from helpdesk.integrations.postiz import channels as social
from helpdesk.integrations.postiz import publisher
from helpdesk.integrations.postiz.client import SETTINGS, PostizClient, PostizError
from helpdesk.tasky.permissions import can_handle_credentials

ADMIN_ROLE = "System Manager"
PLAIN_FIELDS = ("enabled", "base_url")


def postiz_errors(fn):
    """Postiz's refusals reach people as a plain message, not a server error."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except PostizError as e:
            frappe.throw(e.user_message)

    return wrapper


def check_admin():
    if frappe.session.user != "Administrator" and ADMIN_ROLE not in frappe.get_roles():
        frappe.throw(
            _("Only System Managers can change the Postiz settings."),
            frappe.PermissionError,
        )


def require_project_access(project: str):
    if not project or not frappe.db.exists("Project", project):
        frappe.throw(_("Project not found: {0}").format(project))
    if not can_handle_credentials(project):
        frappe.throw(
            _("You can't manage this project's social channels."),
            frappe.PermissionError,
        )


def channel_project(channel: str) -> str:
    project = frappe.db.get_value(publisher.CHANNEL, channel, "project")
    if not project:
        frappe.throw(_("Channel not found: {0}").format(channel))
    require_project_access(project)
    return project


# ------------------------------------------------------------------ settings --


def settings_payload(doc) -> dict:
    return {
        "settings": {f: doc.get(f) for f in PLAIN_FIELDS},
        "secrets": {
            "api_key": {
                "set": bool(doc.get_password("api_key", raise_exception=False)),
                "masked": "…",
            }
        },
        "webhook_url": doc.webhook_url()
        if doc.get_password("webhook_secret", raise_exception=False)
        else None,
    }


@frappe.whitelist()
def get_settings() -> dict:
    check_admin()
    return settings_payload(frappe.get_doc(SETTINGS))


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
    """Plain fields as sent; the key only when it is sent (a value replaces it, an
    empty string removes it)."""
    check_admin()
    values = frappe.parse_json(values) or {}
    doc = frappe.get_doc(SETTINGS)
    doc.update({k: v for k, v in values.items() if k in PLAIN_FIELDS})
    if values.get("api_key") is not None:
        doc.api_key = cstr(values["api_key"]).strip()
    doc.save(ignore_permissions=True)
    return settings_payload(frappe.get_doc(SETTINGS))


@frappe.whitelist(methods=["POST"])
@postiz_errors
def test_connection() -> dict:
    """Ask Postiz whether the saved key works from this site."""
    check_admin()
    doc = frappe.get_doc(SETTINGS)
    key = doc.get_password("api_key", raise_exception=False)
    if not key:
        frappe.throw(_("Paste the API key first."))
    PostizClient(doc.base_url, key).is_connected()
    return {"ok": True, "message": _("Postiz answered: the key works from this site.")}


# ------------------------------------------------------------------ channels --


@frappe.whitelist()
def get_channels(project: str) -> dict:
    require_project_access(project)
    return {
        "enabled": bool(frappe.db.get_single_value(SETTINGS, "enabled")),
        "channels": social.project_channels(project),
        "link_platforms": list(social.LINK_PLATFORMS),
    }


@frappe.whitelist(methods=["POST"])
@postiz_errors
def connect_link(project: str, platform: str) -> dict:
    require_project_access(project)
    return {"url": social.connect_link(project, platform)}


@frappe.whitelist(methods=["POST"])
@postiz_errors
def refresh_channels(project: str) -> dict:
    require_project_access(project)
    free = social.refresh(project)
    return {"channels": social.project_channels(project), "free": free}


@frappe.whitelist(methods=["POST"])
@postiz_errors
def add_channels(project: str, integration_ids: list | str) -> list[dict]:
    require_project_access(project)
    ids = (
        frappe.parse_json(integration_ids)
        if isinstance(integration_ids, str)
        else integration_ids
    )
    return social.add(project, ids)


@frappe.whitelist(methods=["POST"])
def remove_channel(channel: str) -> list[dict]:
    project = channel_project(channel)
    social.remove(channel)
    return social.project_channels(project)


@frappe.whitelist(methods=["POST"])
def set_channel_defaults(channel: str, defaults: dict | str) -> dict:
    channel_project(channel)
    return social.set_defaults(channel, frappe.parse_json(defaults) or {})


# ---------------------------------------------------------------- publishing --


@frappe.whitelist()
def get_publish_state(post: str) -> dict:
    return publisher.publish_state(post)


@frappe.whitelist(methods=["POST"])
@postiz_errors
def publish(
    post: str,
    channels: list | str,
    publish_at: str | None = None,
    settings: dict | str | None = None,
) -> dict:
    """Publish an approved post now, or at `publish_at`, to these Postiz channels."""
    picked = frappe.parse_json(channels) if isinstance(channels, str) else channels
    publisher.queue(post, picked, publish_at, frappe.parse_json(settings) or {})
    return publisher.publish_state(post)


@frappe.whitelist(methods=["POST"])
@postiz_errors
def unschedule(post: str, channel: str | None = None) -> dict:
    """Take queued (or not yet live) Postiz targets off."""
    publisher.cancel_queued(post, channel)
    return publisher.publish_state(post)


@frappe.whitelist(  # Postiz can't log in or sign: the secret in the URL is checked, and the body is never read - nosemgrep
    allow_guest=True, methods=["POST"]
)
def webhook(token: str | None = None):
    """Postiz says a post went out: look at Postiz sooner. Nothing in the body is trusted."""
    secret = frappe.get_doc(SETTINGS).get_password(
        "webhook_secret", raise_exception=False
    )
    if not secret or not hmac.compare_digest(cstr(token), secret):
        frappe.throw(_("Not allowed."), frappe.PermissionError)
    frappe.enqueue(
        "helpdesk.integrations.postiz.poll.poll_sent",
        queue="short",
        job_id="postiz-poll-sent",
        deduplicate=True,
        enqueue_after_commit=True,
    )
    return {"ok": True}
