"""Deliver agent notifications to Slack or Microsoft Teams instead of email.

Configured in HD Chat Settings. Reminders and mentions (HD Notification) go to
the person directly; escalations are also posted once to a team channel.

- Slack: a Slack app bot token; people are matched by email
  (users.lookupByEmail), so the app needs chat:write, users:read and
  users:read.email.
- Microsoft Teams: the TBO Copilot bot (helpdesk.copilot.teams) first: it messages a
  person in their personal chat, and posts in the channels picked in the settings
  (escalation and infrastructure; Phase 38). Teams Workflows webhooks stay as the fallback
  until release B removes them: the direct-message workflow receives `recipient` (the
  person's email) plus an Adaptive Card and posts it to them as the Flow bot; the channel
  workflow is Teams' standard "Post to a channel when a webhook request is received"
  template.
- Infrastructure lines (alert opened or closed, repairs) go only to the infrastructure
  channel, never to the shared escalation channel (`post_to_infra_channel`).
"""

import hashlib

import frappe
import requests
from frappe import _

SLACK = "Slack"
TEAMS = "Microsoft Teams"
SLACK_API = "https://slack.com/api/"
TIMEOUT = 10
SLACK_USER_CACHE_SECONDS = 24 * 60 * 60
# how a message went (the settings' "Send a test of each kind" shows it)
BOT = "bot"
WORKFLOWS = "workflows"
SLACK_ROUTE = "slack"
EMAIL = "email"
# which channel a notify_users(…, escalate=True) copy goes to
ESCALATION_CHANNEL = "escalation"
INFRA_CHANNEL = "infra"
BOT_DIRECT_ERROR = "TBO Copilot bot could not carry a chat message"
BOT_CHANNEL_ERROR = "TBO Copilot bot could not post to a channel"


class ChatError(Exception):
    pass


def get_settings():
    return frappe.get_cached_doc("HD Chat Settings")


def is_enabled() -> bool:
    return bool(frappe.db.get_single_value("HD Chat Settings", "enabled"))


def helpdesk_url(path: str | None) -> str:
    """A page in TBO Support, or an outside link (a GitHub pull request) as it is."""
    if path and path.startswith("https://"):
        return path
    return frappe.utils.get_url("/helpdesk" + (path or "/my-work"))


# --- Slack ---


def slack_call(method: str, payload: dict) -> dict:
    token = get_settings().get_password("slack_bot_token", raise_exception=False)
    if not token:
        raise ChatError("no_token")
    response = requests.post(
        SLACK_API + method,
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=TIMEOUT,
    )
    if response.status_code == 429:
        raise ChatError("ratelimited")
    data = response.json()
    if not data.get("ok"):
        raise ChatError(data.get("error") or "unknown_error")
    return data


def slack_user_id(email: str) -> str | None:
    """The Slack member with this email, or None if they aren't in the workspace."""
    key = f"helpdesk:slack_user:{email}"
    cached = frappe.cache.get_value(key)
    if cached is not None:
        return cached or None
    try:
        user_id = slack_call("users.lookupByEmail", {"email": email})["user"]["id"]
    except ChatError as e:
        if str(e) != "users_not_found":
            raise
        user_id = ""
    frappe.cache.set_value(key, user_id, expires_in_sec=SLACK_USER_CACHE_SECONDS)
    return user_id or None


def slack_escape(text: str) -> str:
    """Slack treats &, < and > as control characters in message text."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_post(channel: str, text: str, url: str | None):
    blocks = [
        {"type": "section", "text": {"type": "mrkdwn", "text": slack_escape(text)}}
    ]
    if url:
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": _("Open in TBO Support"),
                        },
                        "url": url,
                    }
                ],
            }
        )
    slack_call(
        "chat.postMessage",
        {"channel": channel, "text": text, "blocks": blocks, "unfurl_links": False},
    )


# --- Microsoft Teams ---


def teams_message(text: str, url: str | None) -> dict:
    """A Teams message with one Adaptive Card, the shape Workflows webhooks accept."""
    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        # Teams only breaks lines on blank lines
        "body": [
            {"type": "TextBlock", "text": text.replace("\n", "\n\n"), "wrap": True}
        ],
    }
    if url:
        card["actions"] = [
            {"type": "Action.OpenUrl", "title": _("Open in TBO Support"), "url": url}
        ]
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": card,
            }
        ],
    }


def teams_post(webhook_field: str, payload: dict):
    teams_post_url(
        get_settings().get_password(webhook_field, raise_exception=False), payload
    )


def teams_post_url(url: str | None, payload: dict):
    """Post to a Teams Workflows URL: the settings' own, or another channel's (the
    stand-up's department channels)."""
    if not url:
        raise ChatError("no_webhook")
    response = requests.post(url, json=payload, timeout=TIMEOUT)
    if response.status_code >= 300:
        raise ChatError(f"http_{response.status_code}")


# --- delivery ---


def send_direct(email: str, text: str, url: str | None = None) -> bool:
    """Message one person; False when chat can't reach them, so they get an email.

    That is someone missing from Slack, or on Teams someone the bot can't reach
    without the direct-message workflow.
    """
    return bool(direct_route(email, text, url))


def direct_route(email: str, text: str, url: str | None = None) -> str | None:
    """`send_direct`, saying how it went: SLACK_ROUTE, BOT or WORKFLOWS; None when chat
    can't reach the person."""
    settings = get_settings()
    if settings.platform == SLACK:
        user_id = slack_user_id(email)
        if not user_id:
            return None
        slack_post(user_id, text, url)
        return SLACK_ROUTE
    if send_by_copilot_bot(email, text, url):
        return BOT
    if not settings.get_password("teams_direct_webhook", raise_exception=False):
        return None
    teams_post("teams_direct_webhook", {"recipient": email, **teams_message(text, url)})
    return WORKFLOWS


def send_by_copilot_bot(email: str, text: str, url: str | None) -> bool:
    """With the TBO Copilot bot set up and able to reach the person, it carries the message
    instead of the Workflows webhook (helpdesk.copilot.teams)."""
    from helpdesk.copilot import assistant, teams

    user = frappe.db.get_value("User", {"email": email, "enabled": 1})
    if not user or not teams.reachable(user):
        return False
    reply = assistant.card(
        "", [text], links=[(_("Open"), helpdesk_url(url))] if url else []
    )
    try:
        teams.send_card(user, reply)
    except teams.Unreachable:
        # Teams refused this person (the admin blocked the app for them, ...): no error, the
        # Workflow carries it
        return False
    except Exception:
        frappe.log_error(title=BOT_DIRECT_ERROR)
        return False
    return True


def post_by_copilot_bot(channel: str | None, text: str, url: str | None) -> bool:
    """A post by the TBO Copilot bot in one of the channels it knows (HDS Teams Channel);
    False when the bot is off, isn't in that channel any more, or the post failed."""
    from helpdesk.copilot import assistant, teams

    if not teams.can_post(channel):
        return False
    # Teams only breaks lines on blank lines, as in teams_message
    reply = assistant.card(
        "",
        [text.replace("\n", "\n\n")],
        links=[(_("Open in TBO Support"), url)] if url else [],
    )
    try:
        teams.post_to_channel(channel, reply)
    except Exception:
        frappe.log_error(title=BOT_CHANNEL_ERROR)
        return False
    return True


def post_to_channel(text: str, url: str | None = None) -> bool:
    """A post to the escalation channel; False when none is set up."""
    return bool(channel_route(text, url))


def channel_route(text: str, url: str | None = None) -> str | None:
    """`post_to_channel`, saying how it went. On Teams the bot posts in its escalation
    channel first; the Workflows URL is the fallback (until release B)."""
    settings = get_settings()
    if settings.platform == SLACK:
        return slack_channel_post(settings, text, url)
    if post_by_copilot_bot(settings.get("teams_bot_channel"), text, url):
        return BOT
    if not settings.get_password("teams_channel_webhook", raise_exception=False):
        return None
    teams_post("teams_channel_webhook", teams_message(text, url))
    return WORKFLOWS


def post_to_infra_channel(text: str, url: str | None = None) -> str | None:
    """An infrastructure line (an alert opened or closed, a repair): on Teams only to the
    infrastructure channel, by the bot, and nothing when none is picked; never the shared
    escalation channel (the owner, 30 Nov 2026: only the infrastructure people, Project
    Coordinators and Leaders see alerts). Slack as before: its escalation channel."""
    settings = get_settings()
    if settings.platform == SLACK:
        return slack_channel_post(settings, text, url)
    if post_by_copilot_bot(settings.get("teams_infra_channel"), text, url):
        return BOT
    return None


def slack_channel_post(settings, text: str, url: str | None) -> str | None:
    if not settings.slack_escalation_channel:
        return None
    slack_post(settings.slack_escalation_channel, text, url)
    return SLACK_ROUTE


def deliver_notification(notification: str):
    """Background job: send an HD Notification to chat, or email it if chat can't."""
    doc = frappe.get_doc("HD Notification", notification)
    try:
        if send_direct(doc.user_to, doc.chat_text(), helpdesk_url(doc.chat_path())):
            return
    except (ChatError, requests.RequestException):
        frappe.log_error(title="Chat notification not sent")
    if get_settings().email_when_unreachable:
        doc.send_email()


def post_escalation(text: str, path: str | None = None):
    """Queue a post to the escalation channel, once per message text (recorded in HD Chat
    Escalation)."""
    queue_channel_post(text, path, ESCALATION_CHANNEL)


def post_infra_notice(text: str, path: str | None = None):
    """Infrastructure news (a quiet monitor, an infrastructure action that keeps waiting): its
    channel copy goes only to the infrastructure channel, once per text, never the shared
    escalation channel (the owner, 30 Nov 2026); nothing while none is picked."""
    if has_infra_channel():
        queue_channel_post(text, path, INFRA_CHANNEL)


def has_infra_channel() -> bool:
    settings = get_settings()
    if settings.platform == SLACK:
        return bool(settings.slack_escalation_channel)
    return bool(settings.get("teams_infra_channel"))


def queue_channel_post(text: str, path: str | None, channel: str):
    if not is_enabled():
        return
    # the infrastructure channel keeps its own record of what it was told
    key = text if channel == ESCALATION_CHANNEL else f"{channel}:{text}"
    digest = hashlib.sha1(key.encode()).hexdigest()
    if frappe.db.exists("HD Chat Escalation", digest):
        return
    frappe.get_doc(
        {
            "doctype": "HD Chat Escalation",
            "message_hash": digest,
            "message": text,
            "link": path,
        }
    ).insert(ignore_permissions=True)
    frappe.enqueue(
        "helpdesk.chat_notifications.deliver_escalation",
        text=text,
        path=path,
        channel=channel,
        enqueue_after_commit=True,
        now=frappe.flags.in_test,
    )


def deliver_escalation(
    text: str, path: str | None = None, channel: str = ESCALATION_CHANNEL
):
    try:
        if channel == INFRA_CHANNEL:
            post_to_infra_channel(text, helpdesk_url(path))
        else:
            post_to_channel(text, helpdesk_url(path))
    except (ChatError, requests.RequestException):
        frappe.log_error(title="Chat escalation not posted")


@frappe.whitelist()
def send_test_message() -> dict:
    """System Managers check the setup: a message to themselves and to the channel."""
    # only_for is skipped in tests, so check the role directly
    if "System Manager" not in frappe.get_roles():
        frappe.throw(_("Only System Managers can send a test."), frappe.PermissionError)
    text = setup_check_text()
    try:
        direct = send_direct(frappe.session.user, text, helpdesk_url(None))
        channel = post_to_channel(text, helpdesk_url(None))
    except (ChatError, requests.RequestException) as e:
        frappe.throw(describe_error(e))
    if not direct and not channel:
        frappe.throw(
            _("Nothing was sent: add a Direct Message or Escalation Channel URL first.")
        )
    if not direct:
        frappe.msgprint(direct_not_sent_message())
    return {"direct": direct, "channel": channel}


def setup_check_text() -> str:
    return _("Test message from TBO Support. Chat notifications are working.")


def describe_error(e: Exception) -> str:
    """A failed send, in words the person setting up chat can act on.

    A requests error's text can carry the workflow URL with its &sig= secret,
    so only its kind is shown.
    """
    if isinstance(e, requests.RequestException):
        return _(
            "Couldn't reach the chat platform ({0}). Check the server's internet access and try again."
        ).format(type(e).__name__)
    hint = error_hint(str(e))
    return _("The chat platform refused the message: {0}").format(str(e)) + (
        f" {hint}" if hint else ""
    )


def error_hint(error: str) -> str:
    """What a Teams Workflows or Slack refusal usually means, for the person setting it up."""
    return {
        "no_token": _("Add the Slack bot token and save first."),
        "no_webhook": _("Add the workflow URL and save first."),
        "invalid_auth": _(
            "Slack doesn't accept the bot token: copy it again from your Slack app (OAuth & Permissions)."
        ),
        "token_revoked": _(
            "The bot token was revoked: reinstall the Slack app and paste its new token."
        ),
        "missing_scope": _(
            "The Slack app needs the chat:write, users:read and users:read.email scopes. Add them and reinstall the app."
        ),
        "channel_not_found": _(
            "Slack has no channel with that ID, or the app can't see it: check the ID and invite the app."
        ),
        "not_in_channel": _(
            "Invite the Slack app to the channel (/invite @your-app), then test again."
        ),
        "ratelimited": _("Slack is limiting requests: wait a minute and try again."),
        "http_401": _(
            "The workflow refused the caller: its URL has no &sig= part, or the trigger's 'Who can trigger the flow' isn't Anyone."
        ),
        "http_403": _(
            "The workflow refused the caller: check that the trigger's 'Who can trigger the flow' is Anyone."
        ),
        "http_404": _(
            "No workflow at that URL: the flow was deleted, or the URL was copied before the flow was saved."
        ),
        "http_405": _(
            "That URL isn't a workflow's HTTP URL (for example a link to a Teams message). Copy the HTTP URL from the flow's trigger."
        ),
    }.get(error, "")


def direct_not_sent_message() -> str:
    if get_settings().platform == SLACK:
        return _(
            "{0} wasn't found in Slack. Use the same email in Slack and here."
        ).format(frappe.session.user)
    return _(
        "Only the escalation channel was tested. Without a Direct Message Workflow URL, people get their reminders by email."
    )
