"""Settings → Ticket intake: HD Intake Settings plus HD Settings' built-in mail filter,
for System Managers and Agent Managers (docs/ticket-intake.md)."""

import frappe
from frappe import _
from frappe.query_builder.functions import Count

from helpdesk import mail_sorting
from helpdesk.consts import TRIAGE_CATEGORIES
from helpdesk.intake import LOG, SETTINGS, apply_cleanup, plan_cleanup
from helpdesk.tasky.permissions import is_tasky_admin

FIELDS = (
    "post_alerts_to_channel",
    "apply_triage",
    "default_team",
    "match_customer_by_domain",
    "public_email_domains",
    "feedback_on_close",
)
FILTER_FIELDS = ("ignore_automated_emails", "ignored_email_senders")
RULE_FIELDS = ("enabled", "label", "sender_pattern", "subject_pattern", "action")
ROUTE_FIELDS = ("category", "team", "ticket_type")
MAILBOX_FIELDS = ("email_account", "mode")
RECENT_LOGS = 20
# of an ignored mail's text, on the page
TEXT_CHARS = 1500


def check_admin():
    # only_for is skipped in tests, so check the roles directly
    if not is_tasky_admin():
        frappe.throw(
            _("Only System Managers and Agent Managers can change ticket intake."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_settings() -> dict:
    check_admin()
    return payload()


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict) -> dict:
    check_admin()
    doc = frappe.get_single(SETTINGS)
    doc.update({f: values[f] for f in FIELDS if f in values})
    if "rules" in values:
        doc.set("rules", [pick(r, RULE_FIELDS) for r in values["rules"] or []])
    if "routes" in values:
        doc.set("routes", [pick(r, ROUTE_FIELDS) for r in values["routes"] or []])
    if mail_sorting.MAILBOXES in values:
        doc.set(
            mail_sorting.MAILBOXES,
            [pick(r, MAILBOX_FIELDS) for r in values[mail_sorting.MAILBOXES] or []],
        )
    doc.save(ignore_permissions=True)
    filter_values = {f: values[f] for f in FILTER_FIELDS if f in values}
    if filter_values:
        frappe.db.set_single_value("HD Settings", filter_values)
        frappe.clear_document_cache("HD Settings", "HD Settings")
    return payload()


@frappe.whitelist()
def preview_cleanup() -> dict:
    """What Apply rules to open tickets would do; nothing changes."""
    check_admin()
    return {"plan": plan_cleanup()}


@frappe.whitelist(methods=["POST"])
def apply_rules_to_open_tickets() -> dict:
    """Run the cleanup the preview showed. Never runs on its own."""
    check_admin()
    return apply_cleanup()


@frappe.whitelist(methods=["POST"])
def make_ticket(name: str) -> dict:
    """*Make a ticket* of a mail the AI ignored (Recently kept out)."""
    check_admin()
    ticket = mail_sorting.make_ticket(name, frappe.session.user)
    return {"ticket": ticket, "recent": recent_logs()}


@frappe.whitelist(methods=["POST"])
def always_ignore_sender(name: str) -> dict:
    """*Always ignore this sender* of such a mail: the AI isn't asked about it again."""
    check_admin()
    return {"sender": mail_sorting.always_ignore(name), **payload()}


def pick(row: dict, fields: tuple) -> dict:
    return {f: row.get(f) for f in fields}


def payload() -> dict:
    doc = frappe.get_single(SETTINGS)
    hd_settings = frappe.get_cached_doc("HD Settings")
    return {
        "settings": {
            **{f: doc.get(f) for f in FIELDS},
            **{f: hd_settings.get(f) for f in FILTER_FIELDS},
            "rules": [pick(r.as_dict(), RULE_FIELDS) for r in doc.rules],
            "routes": [pick(r.as_dict(), ROUTE_FIELDS) for r in doc.routes],
            mail_sorting.MAILBOXES: [
                pick(r.as_dict(), MAILBOX_FIELDS)
                for r in doc.get(mail_sorting.MAILBOXES)
            ],
        },
        "mailboxes": mail_sorting.mailboxes(),
        "sorting_warnings": mail_sorting.warnings(),
        "categories": list(TRIAGE_CATEGORIES),
        "teams": teams(),
        "ticket_types": frappe.get_all(
            "HD Ticket Type", filters={"disabled": 0}, pluck="name", order_by="name"
        ),
        "recent": recent_logs(),
    }


def recent_logs() -> list[dict]:
    """The newest lines of the intake log. `can_open`: an ignored mail kept whole, which can still
    be made a ticket."""
    rows = frappe.get_all(
        LOG,
        fields=[
            "name",
            "action",
            "rule",
            "sender",
            "subject",
            "ticket",
            "creation",
            "email_account",
            "reason",
            "mail_text",
        ],
        order_by="creation desc",
        limit_page_length=RECENT_LOGS,
    )
    kept = set(
        frappe.get_all(
            LOG,
            filters={
                "name": ["in", [r.name for r in rows]],
                "raw_mail": ["is", "set"],
            },
            pluck="name",
        )
        if rows
        else []
    )
    for row in rows:
        row.mail_text = (row.mail_text or "")[:TEXT_CHARS]
        row.can_open = row.name in kept and not row.ticket
    return rows


def teams() -> list[dict]:
    """Each team with its member count and whether its round robin runs, so the page
    can warn about a team that would leave routed tickets unassigned."""
    team = frappe.qb.DocType("HD Team")
    member = frappe.qb.DocType("HD Team Member")
    rule = frappe.qb.DocType("Assignment Rule")
    rows = (
        frappe.qb.from_(team)
        .left_join(member)
        .on(member.parent == team.name)
        .left_join(rule)
        .on(rule.name == team.assignment_rule)
        .select(
            team.name,
            team.disabled,
            rule.disabled.as_("rule_disabled"),
            team.assignment_rule,
            Count(member.user).as_("members"),
        )
        .groupby(team.name, team.disabled, rule.disabled, team.assignment_rule)
        .orderby(team.name)
        .run(as_dict=True)
    )
    return [
        {
            "name": r.name,
            "members": r.members,
            "disabled": bool(r.disabled),
            "rotation": bool(r.assignment_rule) and not r.rule_disabled,
        }
        for r in rows
    ]
