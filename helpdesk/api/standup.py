"""The stand-up page (/helpdesk/standup) and Settings → Stand-up.

The rules live in helpdesk.standup; docs/standup.md describes both.
"""

import frappe
from frappe import _

from helpdesk import standup
from helpdesk.api.chat_settings import channel_options, mask
from helpdesk.api.follow_ups import check_admin
from helpdesk.utils import agent_only

PLAIN_FIELDS = (
    "enabled",
    "open_at",
    "remind_at",
    "post_at",
    "include_hours",
    "team_view_heads",
    "team_view_leads",
    "team_view_project_managers",
)


@frappe.whitelist()
@agent_only
def get_my_standup(date: str | None = None) -> dict:
    """The caller's stand-up for `date` (today), with what the page needs around it."""
    return standup.my_standup(frappe.session.user, date)


@frappe.whitelist(methods=["POST"])
@agent_only
def save_standup(values: dict | str) -> dict:
    """Today's stand-up as edited, still a draft (or still submitted)."""
    return standup.save(frappe.session.user, frappe.parse_json(values) or {})


@frappe.whitelist(methods=["POST"])
@agent_only
def submit_standup(values: dict | str | None = None) -> dict:
    """Save today's stand-up and submit it."""
    return standup.save(frappe.session.user, frappe.parse_json(values) or {}, True)


@frappe.whitelist()
@agent_only
def get_team_standup(team: str | None = None, date: str | None = None) -> dict:
    """A department's stand-ups: the team view for its heads, leads and managers, the
    channel's summary for its members."""
    return standup.team_standup(frappe.session.user, team, date)


@frappe.whitelist()
@agent_only
def get_standup_history(user: str | None = None, limit: int | str = 30) -> dict:
    return standup.history(frappe.session.user, user, int(limit or 30))


@frappe.whitelist(methods=["POST"])
@agent_only
def nudge(name: str) -> dict:
    return standup.nudge(frappe.session.user, name)


@frappe.whitelist(methods=["POST"])
@agent_only
def assign_help(name: str, row: str, helper: str) -> dict:
    return standup.assign_help(frappe.session.user, name, row, helper)


@frappe.whitelist(methods=["POST"])
@agent_only
def create_task_from_blocker(
    name: str,
    row: str,
    project: str,
    subject: str,
    assigned_to: str | None = None,
    due_date: str | None = None,
    estimated_hours: float | str | None = None,
) -> dict:
    return standup.create_task_from_blocker(
        frappe.session.user,
        name,
        row,
        project,
        subject,
        assigned_to,
        due_date,
        estimated_hours,
    )


# --- Settings → Stand-up ---------------------------------------------------------


@frappe.whitelist()
def get_settings() -> dict:
    check_admin()
    return settings_payload(frappe.get_doc(standup.SETTINGS))


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
    """Plain fields as sent. Departments in the order sent; a row's channel URL only
    changes when `channel_webhook` is sent (a value replaces it, "" removes it), since
    a Teams workflow URL is a secret and never goes back to the browser; its TBO Copilot
    bot channel only when `bot_channel` is sent ("" or null clears it).
    `content_off`: the departments whose stand-up leaves out the content calendar."""
    check_admin()
    values = frappe.parse_json(values) or {}
    doc = frappe.get_doc(standup.SETTINGS)
    doc.update({k: v for k, v in values.items() if k in PLAIN_FIELDS})
    if "departments" in values:
        stored = {row.department: row for row in doc.departments}
        rows = []
        for raw in values.get("departments") or []:
            department = (raw or {}).get("department")
            if not department:
                continue
            old = stored.get(department)
            webhook = raw.get("channel_webhook")
            if webhook is None:
                webhook = (
                    old.get_password("channel_webhook", raise_exception=False)
                    if old
                    else ""
                )
            if "bot_channel" in raw:
                bot_channel = raw.get("bot_channel") or None
                if bot_channel and bot_channel != (old and old.get("bot_channel")):
                    check_bot_channel(bot_channel, department)
            else:
                bot_channel = old.get("bot_channel") if old else None
            rows.append(
                {
                    "department": department,
                    "channel_webhook": webhook or "",
                    "bot_channel": bot_channel,
                }
            )
        doc.set("departments", rows)
    if "content_off" in values:
        doc.set(
            "content_off",
            [
                {"department": d}
                for d in dict.fromkeys(values["content_off"] or [])
                if d
            ],
        )
    doc.save(ignore_permissions=True)
    return settings_payload(frappe.get_doc(standup.SETTINGS))


def check_bot_channel(channel: str, department: str):
    """A newly picked bot channel must be one the TBO Copilot bot is still in."""
    if not frappe.db.get_value("HDS Teams Channel", channel, "active"):
        frappe.throw(
            _(
                "{0}: the bot is no longer in that channel. Add the bot to its team again, or pick another channel."
            ).format(department)
        )


def settings_payload(doc) -> dict:
    from helpdesk.chat_notifications import get_settings as chat_settings

    chat = chat_settings()
    teams = chat.platform == "Microsoft Teams"
    return {
        "settings": {
            f: (doc.get(f) if doc.get(f) is not None else default(f))
            for f in PLAIN_FIELDS
        },
        "departments": [
            {
                "department": row.department,
                "bot_channel": row.get("bot_channel") or "",
                "channel": channel_status(
                    row.get_password("channel_webhook", raise_exception=False)
                ),
            }
            for row in doc.departments
        ],
        "content": content_switches(doc),
        "teams_channels": channel_options(
            [row.get("bot_channel") for row in doc.departments]
        )
        if teams
        else [],
        "chat": {
            "enabled": bool(chat.enabled),
            "platform": chat.platform,
            "fallback_channel": bool(
                (
                    chat.get("teams_bot_channel")
                    or chat.get_password("teams_channel_webhook", raise_exception=False)
                )
                if teams
                else chat.slack_escalation_channel
            ),
        },
    }


def content_switches(doc) -> list[dict]:
    """Settings → Stand-up's "Include content calendar" per department: every active
    department with content work (on unless switched off), and any switched off."""
    from helpdesk import team_dashboard as td
    from helpdesk.standup_content import content_departments

    off = [row.department for row in doc.get("content_off") or []]
    with_content = content_departments() | set(off)
    order = td.active_departments()
    departments = [d for d in order if d in with_content]
    departments += [d for d in off if d not in departments]
    return [{"department": d, "include": d not in off} for d in departments]


def channel_status(value: str | None) -> dict:
    return {"set": bool(value), "masked": mask(value) if value else ""}


def default(field: str):
    if field in standup.DEFAULT_TIMES:
        return standup.DEFAULT_TIMES[field]
    return 0 if field == "enabled" else 1
