"""Settings → Follow-ups, the test digest and the views of what the engine found.

The engine is helpdesk.follow_ups; docs/follow-ups.md describes both.
"""

import frappe
from frappe import _
from frappe.model import no_value_fields
from frappe.utils import cint, get_fullname

from helpdesk import escalations, follow_ups
from helpdesk.recurrence import time_label
from helpdesk.tasky.permissions import is_tasky_admin
from helpdesk.utils import agent_only

# what the page may change; digest_sent_through is the engine's own bookkeeping
READ_ONLY_FIELDS = ("digest_sent_through",)


def check_admin():
    # only_for is skipped in tests, so check the roles directly
    if not is_tasky_admin():
        frappe.throw(
            _("Only System Managers and Agent Managers can change follow-ups."),
            frappe.PermissionError,
        )


def editable_fields() -> list[str]:
    meta = frappe.get_meta(follow_ups.SETTINGS)
    return [
        df.fieldname
        for df in meta.fields
        if df.fieldtype not in no_value_fields and df.fieldname not in READ_ONLY_FIELDS
    ]


@frappe.whitelist()
def get_settings() -> dict:
    """The settings, with where working hours, auto-close and chat come from."""
    check_admin()
    doc = follow_ups.get_settings()
    hd = frappe.get_cached_doc("HD Settings")
    chat = frappe.get_cached_doc("HD Chat Settings")
    return {
        "settings": settings_values(doc),
        "working_hours": working_hours(),
        "auto_close": {
            "enabled": bool(hd.auto_close_tickets),
            "days": hd.auto_close_after_days,
            "status": hd.auto_close_status,
        },
        "chat": {
            "enabled": bool(chat.enabled),
            "platform": chat.platform,
            "direct_messages": direct_messages(chat),
        },
    }


def direct_messages(chat) -> bool:
    """Chat can carry a message to a person: on Teams the TBO Copilot bot is set up (it
    reaches everyone with a personal chat with it), on Slack a bot token is saved."""
    if chat.platform == "Microsoft Teams":
        from helpdesk.copilot import teams

        return teams.enabled()
    return bool(chat.slack_bot_token)


def working_hours() -> dict:
    """The default SLA's working days and hours, which the follow-ups keep to."""
    name = frappe.db.get_value(
        "HD Service Level Agreement", {"default_sla": 1, "enabled": 1}
    )
    if not name:
        return {"sla": None, "days": []}
    sla = frappe.get_cached_doc("HD Service Level Agreement", name)
    return {
        "sla": name,
        "holiday_list": sla.holiday_list,
        "days": [
            {
                "day": row.workday,
                "start": time_label(row.start_time),
                "end": time_label(row.end_time),
            }
            for row in sla.support_and_resolution
        ],
    }


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
    check_admin()
    values = frappe.parse_json(values) or {}
    # the delegates are a table, which editable_fields (value fields only) leaves out
    allowed = {*editable_fields(), "delegates"}
    doc = frappe.get_doc(follow_ups.SETTINGS)
    if "delegates" in values:
        values["delegates"] = clean_delegates(values["delegates"])
    doc.update({k: v for k, v in values.items() if k in allowed})
    doc.save(ignore_permissions=True)
    follow_ups.clear_cache()
    return settings_values(doc)


def settings_values(doc) -> dict:
    """The editable settings; the delegates as plain rows with names to show."""
    values = {f: doc.get(f) for f in editable_fields() if f != "delegates"}
    values["delegates"] = [
        {
            "user": row.user,
            "delegate": row.delegate,
            "user_name": get_fullname(row.user),
            "delegate_name": get_fullname(row.delegate),
        }
        for row in doc.get("delegates") or []
    ]
    return values


def clean_delegates(rows) -> list[dict]:
    """The delegate rows to save, without empty ones (the settings check the rest)."""
    rows = [
        {"user": (row or {}).get("user"), "delegate": (row or {}).get("delegate")}
        for row in frappe.parse_json(rows) or []
    ]
    return [row for row in rows if row["user"] or row["delegate"]]


@frappe.whitelist(methods=["POST"])
def send_test_digest() -> dict:
    """Today's digest for the person asking, sent to them only, now."""
    check_admin()
    user = frappe.session.user
    items = follow_ups.items_by_user(follow_ups.current()).get(user, [])
    steps = follow_ups.plan_steps(user)
    subject, sections = follow_ups.compose_digest(user, items, steps)
    via = follow_ups.deliver_digest(user, subject, sections)
    if not via:
        frappe.throw(
            _(
                "The digest couldn't be sent: set up chat in Settings → Chat & Teams or an outgoing email account, and keep email notifications on."
            )
        )
    return {"via": via, "items": len(items)}


@frappe.whitelist()
def get_preview() -> list[dict]:
    """What each person would get in their digest now."""
    check_admin()
    return follow_ups.preview()


@frappe.whitelist()
@agent_only
def get_my_follow_ups(limit: int | None = None) -> dict:
    """What "Needs your attention" counts for the person asking, the most pressing first:
    {total, rows, delegate}. `limit` rows at most (all of them without it); `delegate`
    is who gets their follow-ups first, if anyone."""
    user = frappe.session.user
    result = follow_ups.attention_for(user, cint(limit) or None)
    # who handles their follow-ups first, so the list can say why it is short
    settings = follow_ups.get_settings()
    delegate = follow_ups.delegates(settings).get(user)
    result["delegate"] = (
        {
            "user": delegate,
            "full_name": get_fullname(delegate),
            "days": follow_ups.grace_days(settings),
        }
        if delegate
        else None
    )
    return result


@frappe.whitelist()
@agent_only
def get_follow_up_overview() -> dict:
    """The Overview's Follow-ups section, for managers."""
    check_admin()
    return follow_ups.overview()


@frappe.whitelist()
@agent_only
def get_escalation_questions() -> dict:
    """The person's own escalated work they haven't said anything about yet, for the dialog
    that asks why: {questions, outcomes}."""
    return {
        "questions": escalations.questions_for(frappe.session.user),
        "outcomes": list(escalations.OUTCOMES),
    }


@frappe.whitelist(methods=["POST"])
@agent_only
def answer_escalation(
    doctype: str, name: str, reason: str, until: str, note: str = ""
) -> dict:
    """Why it isn't done yet, and the day it will be."""
    return escalations.answer(frappe.session.user, doctype, name, reason, until, note)


@frappe.whitelist(methods=["POST"])
@agent_only
def close_escalated_tickets(tickets: list | str, outcome: str, note: str = "") -> dict:
    """Tickets that need nothing more, closed with why: {closed, failed}."""
    return escalations.close_tickets(
        frappe.session.user, frappe.parse_json(tickets), outcome, note
    )
