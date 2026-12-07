"""Settings → Chat & Teams: HD Chat Settings for System Managers and Agent Managers.

The Slack bot token is a secret, so once saved it never goes back to the browser:
the page gets a masked value and whether it is set, and sends it only to replace or
remove it. On Teams every message comes from the TBO Copilot bot: its channels are
picked from the channels it knows (HDS Teams Channel); the page lists who the bot
can't reach yet, and sends a test of each kind of message (Phase 38).
docs/settings-ui.md describes the page.
"""

from urllib.parse import urlparse

import frappe
import requests
from frappe import _

from helpdesk import chat_notifications, error_alerts
from helpdesk.error_alerts import CHAT_ERROR_TITLES
from helpdesk.tasky.permissions import is_tasky_admin

SETTINGS = "HD Chat Settings"
PLAIN_FIELDS = (
    "enabled",
    "platform",
    "email_when_unreachable",
    "slack_escalation_channel",
    "post_error_alerts",
    "ignored_error_titles",
    "teams_bot_channel",
    "teams_infra_channel",
)
SECRET_FIELDS = ("slack_bot_token",)
TARGETS = ("direct", "channel")


def check_admin():
    # only_for is skipped in tests, so check the roles directly
    if not is_tasky_admin():
        frappe.throw(
            _("Only System Managers and Agent Managers can change chat settings."),
            frappe.PermissionError,
        )


def mask(value: str) -> str:
    """Enough to recognise a secret, not to use it: a URL's host, a token's prefix."""
    parsed = urlparse(value)
    if parsed.scheme and parsed.hostname:
        return f"{parsed.scheme}://{parsed.hostname}/…"
    prefix, dash, _rest = value.partition("-")
    return f"{prefix}-…" if dash and len(prefix) <= 4 else "…"


def settings_payload(doc) -> dict:
    secrets = {}
    for field in SECRET_FIELDS:
        value = doc.get_password(field, raise_exception=False)
        secrets[field] = {"set": bool(value), "masked": mask(value) if value else ""}
    from helpdesk.copilot import teams

    return {
        "settings": {f: doc.get(f) for f in PLAIN_FIELDS},
        "secrets": secrets,
        "last_problem": last_problem(),
        "teams_channels": channel_options(
            [doc.get("teams_bot_channel"), doc.get("teams_infra_channel")]
        ),
        "bot": {"enabled": teams.enabled(), "unreachable": unreachable_people()},
    }


def channel_options(selected=()) -> list[dict]:
    """The channels the TBO Copilot bot can post in, for the pickers, plus any picked one it
    has left (marked inactive, so a saved choice still shows)."""
    picked = [name for name in selected if name]
    rows = frappe.get_all(
        "HDS Teams Channel",
        filters={"active": 1},
        fields=["name", "title", "active"],
        order_by="title asc",
        limit_page_length=0,
    )
    known = {row.name for row in rows}
    missing = [name for name in dict.fromkeys(picked) if name not in known]
    if missing:
        rows += frappe.get_all(
            "HDS Teams Channel",
            filters={"name": ["in", missing]},
            fields=["name", "title", "active"],
        )
    return [
        {"value": row.name, "label": row.title or row.name, "active": bool(row.active)}
        for row in rows
    ]


def unreachable_people() -> list[dict]:
    """Active agents the TBO Copilot bot can't message yet: no HDS Teams User row with their
    personal chat (teams.reachable), or Teams refused the bot's last message to them within a
    day (`why`). The Teams admin installs the app for them."""
    from helpdesk.copilot import teams

    Agent = frappe.qb.DocType("HD Agent")
    User = frappe.qb.DocType("User")
    agents = (
        frappe.qb.from_(Agent)
        .join(User)
        .on(User.name == Agent.user)
        .select(Agent.user, Agent.agent_name, User.full_name)
        .where(
            (Agent.is_active == 1)
            & (User.enabled == 1)
            & User.name.notin(["Administrator", "Guest"])
        )
        .orderby(Agent.agent_name)
        .run(as_dict=True)
    )
    chats = frappe.get_all(
        "HDS Teams User",
        filters={
            "disabled": 0,
            "user": ["is", "set"],
            "conversation_id": ["is", "set"],
            "service_url": ["is", "set"],
        },
        fields=["user", "refused_since", "refused_reason"],
    )
    # Teams refused the bot's last message to them (teams.send_card): unreachable, with why
    refused = {
        row.user: row.refused_reason or _("Teams refused the bot's last message.")
        for row in chats
        if teams.recently_refused(row)
    }
    reached = {row.user for row in chats} - set(refused)
    return [
        {
            "user": row.user,
            "name": row.agent_name or row.full_name or row.user,
            "why": refused.get(row.user),
        }
        for row in agents
        if row.user not in reached
    ]


def last_problem() -> dict | None:
    """The latest logged chat delivery failure: its title and time, not the
    traceback, which can hold a URL or a secret."""
    ErrorLog = frappe.qb.DocType("Error Log")
    rows = (
        frappe.qb.from_(ErrorLog)
        .select(ErrorLog.method, ErrorLog.creation)
        .where(ErrorLog.method.isin(CHAT_ERROR_TITLES))
        .orderby(ErrorLog.creation, order=frappe.qb.desc)
        .limit(1)
        .run(as_dict=True)
    )
    if not rows:
        return None
    return {"title": rows[0].method, "at": rows[0].creation}


@frappe.whitelist()
def get_settings() -> dict:
    check_admin()
    return settings_payload(frappe.get_doc(SETTINGS))


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
    """Plain fields as sent. A secret only when its key is sent: a value replaces
    it, an empty string removes it."""
    check_admin()
    values = frappe.parse_json(values) or {}
    doc = frappe.get_doc(SETTINGS)
    doc.update({k: v for k, v in values.items() if k in PLAIN_FIELDS})
    for field in SECRET_FIELDS:
        if values.get(field) is not None:
            doc.set(field, str(values[field]).strip())
    doc.save(ignore_permissions=True)
    return settings_payload(frappe.get_doc(SETTINGS))


@frappe.whitelist(methods=["POST"])
def send_test(target: str) -> dict:
    """A test to the caller ("direct") or to the escalation channel, with the saved
    settings: whether it was sent, and what to do when it wasn't."""
    check_admin()
    if target not in TARGETS:
        frappe.throw(_("Choose what to test: direct or channel."))
    text = chat_notifications.setup_check_text()
    url = chat_notifications.helpdesk_url(None)
    try:
        if target == "direct":
            sent = chat_notifications.send_direct(frappe.session.user, text, url)
        else:
            sent = chat_notifications.post_to_channel(text, url)
    except (chat_notifications.ChatError, requests.RequestException) as e:
        return {"ok": False, "message": chat_notifications.describe_error(e)}
    if sent:
        return {"ok": True, "message": sent_message(target)}
    return {"ok": False, "message": not_sent_message(target)}


@frappe.whitelist(methods=["POST"])
def mark_old_sync_errors_seen() -> dict:
    """System Managers clear the backlog of customer-site sync errors (older than a
    day) from the Error Log's unseen list. Never run on a schedule."""
    # only_for is skipped in tests, so check the roles directly
    if "System Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only System Managers can mark errors as seen."), frappe.PermissionError
        )
    count = error_alerts.mark_old_sync_errors_seen()
    return {
        "ok": True,
        "message": _("Marked {0} sync error(s) older than a day as seen.").format(
            count
        ),
    }


def sent_message(target: str) -> str:
    if target == "direct":
        return _("Sent to you ({0}). Check your chat.").format(frappe.session.user)
    return _("Posted to the escalation channel.")


def not_sent_message(target: str) -> str:
    slack = chat_notifications.get_settings().platform == chat_notifications.SLACK
    if target == "channel":
        if slack:
            return _("No escalation channel ID yet: add it, save, then test again.")
        if chat_notifications.get_settings().get("teams_bot_channel"):
            return _(
                "The TBO Copilot bot couldn't post in the escalation channel: it is off (HDS Copilot Settings → Teams bot), no longer in that channel's team, or the post failed (see the Error Log)."
            )
        return _(
            "No escalation channel yet: pick the TBO Copilot bot's channel, save, then test again."
        )
    if slack:
        return chat_notifications.direct_not_sent_message()
    return _(
        "The TBO Copilot bot can't reach you: it is off (HDS Copilot Settings → Teams bot), or you have no personal chat with it yet. Open TBO Copilot in Teams and say hello, then test again."
    )


# --- Send a test of each kind (Phase 38) ------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def send_test_of_each_kind() -> dict:
    """One sample of each kind of message, marked "Test:", through the senders the real ones
    use: the direct kinds to the caller, the channel kinds to their channels. Says for each
    how it went: by the bot, by Slack, by email, or not sent and why."""
    check_admin()
    results = direct_tests(frappe.session.user) + channel_tests()
    sent = sum(1 for row in results if row["route"])
    message = _("{0} of {1} sent. Check your chat and the channels.").format(
        sent, len(results)
    )
    if not chat_notifications.is_enabled():
        message += " " + _(
            "Chat is off, so real notifications still go by email until it is on."
        )
    return {
        "ok": sent == len(results),
        "message": message,
        "results": results,
        "details": [{"label": row["kind"], "value": row["outcome"]} for row in results],
    }


def outcome(kind: str, route: str | None, why: str | None = None) -> dict:
    words = {
        chat_notifications.BOT: _("Sent by the TBO Copilot bot"),
        chat_notifications.SLACK_ROUTE: _("Sent by Slack"),
        chat_notifications.EMAIL: _("Sent by email"),
    }
    text = words[route] if route else _("Not sent: {0}").format(why)
    if route and why:
        text += f" ({why})"
    return {"kind": kind, "route": route or "", "outcome": text}


def direct_tests(user: str) -> list[dict]:
    from helpdesk import follow_ups

    who = frappe.utils.get_fullname(user)
    kinds = (
        (
            _("Mention"),
            "Mention",
            _(
                "Test: {0} mentioned you in a ticket: this is how a mention looks."
            ).format(who),
        ),
        (
            _("Reminder"),
            "Reminder",
            _("Test: Due tomorrow: an example task (a reminder)."),
        ),
        (
            _("New ticket"),
            "New Ticket",
            _("Test: A new ticket for you: an example customer's question."),
        ),
        (
            _("Task assignment"),
            "Assignment",
            _("Test: {0} assigned you a new task: an example task.").format(who),
        ),
        (
            _("Stand-up draft"),
            "Reminder",
            _("Test: Your stand-up is ready, check it and submit (1 min)"),
        ),
    )
    results = []
    for label, notification_type, text in kinds:
        doc = frappe.get_doc(
            {
                "doctype": "HD Notification",
                "notification_type": notification_type,
                "user_to": user,
                "user_from": user,
                "message": text,
                "link": "/my-work",
            }
        )
        results.append(direct_test(label, user, text, "/my-work", doc.send_email))
    subject = _("Test: {0}, 1 item(s) need you").format(who)
    sections = [(_("Overdue (1)"), [(_("An example task, due yesterday"), "/my-work")])]
    results.append(
        direct_test(
            _("Follow-up digest"),
            user,
            follow_ups.chat_text(subject, sections),
            "/my-work",
            lambda: follow_ups.email_digest(user, subject, sections),
        )
    )
    return results


def direct_test(label: str, user: str, text: str, path: str, send_email) -> dict:
    """As the real senders do (chat_notifications.deliver_notification, follow-ups'
    deliver_digest): chat first, then email when chat can't reach the person and the
    settings allow it."""
    from helpdesk.copilot import teams

    settings = chat_notifications.get_settings()
    slack = settings.platform == chat_notifications.SLACK
    why = None
    try:
        email = frappe.db.get_value("User", user, "email") or user
        route = chat_notifications.direct_route(
            email, text, chat_notifications.helpdesk_url(path)
        )
    except (chat_notifications.ChatError, requests.RequestException) as e:
        route, why = None, chat_notifications.describe_error(e)
    if route:
        return outcome(label, route)
    if not why:
        if slack:
            why = _("you weren't found in Slack")
        elif not teams.enabled():
            why = _("the TBO Copilot bot is off (HDS Copilot Settings → Teams bot)")
        elif teams.reachable(user):
            why = _("the bot couldn't: see the Error Log")
        else:
            why = _(
                "the bot has no personal chat with you, or Teams refused it (see Who the bot can't reach)"
            )
    if not settings.email_when_unreachable:
        return outcome(label, None, why)
    before = queued_emails(user)
    send_email()
    if queued_emails(user) > before:
        return outcome(label, chat_notifications.EMAIL, why)
    return outcome(
        label,
        None,
        why
        + "; "
        + _(
            "no email either (your email notifications are off, or this kind has none)"
        ),
    )


def queued_emails(user: str) -> int:
    email = frappe.db.get_value("User", user, "email") or user
    return frappe.db.count("Email Queue Recipient", {"recipient": email})


def channel_tests() -> list[dict]:
    from helpdesk import error_alerts, standup

    settings = chat_notifications.get_settings()
    slack = settings.platform == chat_notifications.SLACK
    no_escalation = (
        _("no escalation channel ID")
        if slack
        else _("no escalation channel: pick the bot's channel")
    )
    results = [
        channel_test(
            _("Escalation"),
            lambda: chat_notifications.channel_route(
                _(
                    "Test: an escalation. Copilot needing a person, failed deploys, AI and budget alerts are posted here."
                ),
                chat_notifications.helpdesk_url(None),
            ),
            None if slack else settings.get("teams_bot_channel"),
            no_escalation,
        ),
        channel_test(
            _("Error digest"),
            lambda: chat_notifications.channel_route(
                _("Test:")
                + " "
                + error_alerts.digest_text(
                    [(_("An example error"), 2)], frappe.utils.now_datetime()
                ),
                frappe.utils.get_url("/app/error-log"),
            ),
            None if slack else settings.get("teams_bot_channel"),
            no_escalation,
        ),
    ]
    day = frappe.utils.getdate()
    # where a department's summary goes when its own channel can't take it: the escalation
    # channel, and nowhere when none is picked (CodeRabbit, PR #423)
    fallback = (
        _("its summaries go to the escalation channel until then")
        if settings.get("teams_bot_channel")
        else _(
            "its summaries are not posted until then: there is no escalation channel either"
        )
    )
    with_channel = [
        (row.department, row.get("bot_channel"))
        for row in frappe.get_doc(standup.SETTINGS).get("departments") or []
        if not slack and row.get("bot_channel")
    ]
    for department, bot_channel in with_channel:
        results.append(
            channel_test(
                _("Stand-up summary: {0}").format(department),
                # its own channel only: a real summary that can't be posted there goes to
                # the escalation channel (tested above), which would hide a dead channel
                lambda d=department, b=bot_channel: (
                    chat_notifications.BOT
                    if chat_notifications.post_by_copilot_bot(
                        b,
                        _("Test: the stand-up summary of {0} is posted here.").format(
                            d
                        ),
                        chat_notifications.helpdesk_url(standup.team_path(d, day)),
                    )
                    else None
                ),
                bot_channel,
                _("no channel"),
                fallback,
            )
        )
    if not slack and not with_channel:
        # on Slack every summary goes to the escalation channel, tested above
        results.append(
            outcome(
                _("Stand-up summary"),
                None,
                _(
                    "no department has its own channel (Settings → Stand-up); their summaries go to the escalation channel"
                )
                if settings.get("teams_bot_channel")
                else _(
                    "no department has its own channel (Settings → Stand-up), and there is no escalation channel: summaries are not posted"
                ),
            )
        )
    infra = None if slack else settings.get("teams_infra_channel")
    no_infra = (
        _("no escalation channel ID")
        if slack
        else _("no infrastructure channel picked")
    )
    results += [
        channel_test(
            _("Alert notice"),
            lambda: chat_notifications.post_to_infra_channel(
                _(
                    "Test: Alert opened: an example alert. Alert notices are posted only here."
                ),
                chat_notifications.helpdesk_url(None),
            ),
            infra,
            no_infra,
        ),
        channel_test(
            _("Repair line"),
            lambda: chat_notifications.post_to_infra_channel(
                _("Test: 🔧 Fixed by Copilot: an example repair."), None
            ),
            infra,
            no_infra,
        ),
    ]
    return results


def channel_test(
    label: str,
    send,
    bot_channel: str | None,
    nothing: str,
    meanwhile: str | None = None,
) -> dict:
    """One channel kind; when the bot didn't post, why (it is off, it left the channel, or the
    post failed), and `meanwhile` (where real messages go instead) when nothing was sent."""
    from helpdesk.copilot import teams

    try:
        route = send()
    except (chat_notifications.ChatError, requests.RequestException) as e:
        return outcome(label, None, chat_notifications.describe_error(e))
    if route == chat_notifications.BOT or not bot_channel:
        return outcome(label, route, None if route else nothing)
    if not teams.enabled():
        why = _("the TBO Copilot bot is off (HDS Copilot Settings → Teams bot)")
    elif not teams.can_post(bot_channel):
        why = _("the bot is no longer in its channel")
    else:
        why = _("the bot couldn't post: see the Error Log")
    if meanwhile and not route:
        why = f"{why}; {meanwhile}"
    return outcome(label, route, why)
