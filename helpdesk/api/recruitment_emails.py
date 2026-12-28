"""Settings → Recruitment emails (docs/recruitment-emails.md)."""

import frappe
from frappe import _
from frappe.utils import cint

from helpdesk import recruitment_emails as emails
from helpdesk.integrations.crm.client import CRMError
from helpdesk.tasky.permissions import can_onboard

CHECKS = (
    "email_hr",
    "email_applicants",
    "email_interviewers",
    "on_scheduled",
    "on_changed",
    "welcome_new_employees",
    "celebrate_first_sign_in",
    "wish_employees",
)
FIELDS = (
    *CHECKS,
    "hr_recipients",
    "which_interviews",
    "reminder_hours",
    "remind_hr_days",
    "reply_to",
    "send_from",
)


def check_access():
    """Admins, Agent Managers and HR Managers."""
    if not can_onboard(frappe.session.user):
        frappe.throw(
            _("Only admins, Agent Managers and HR Managers change these emails."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_settings() -> dict:
    """{settings, senders: [{name, email_id, default_outgoing}], wording: [{kind, to, label, when, placeholders, subject, body, rounds, standard}]}:
    `to` hr, applicant, interviewer or employee (a new one); `rounds` {round: {subject, body}} with their own
    text; `standard` the standard subject and body."""
    check_access()
    doc = frappe.get_doc(emails.SETTINGS)
    wording = []
    for kind, email in emails.EMAILS.items():
        subject, body = emails.wording(doc, kind)
        wording.append(
            {
                "kind": kind,
                "to": email["to"],
                "label": _(email["label"]),
                "when": _(email["when"]),
                "placeholders": email["placeholders"],
                "subject": subject,
                "body": body,
                "rounds": emails.round_wording(doc, kind),
                "standard": {"subject": email["subject"], "body": email["body"]},
            }
        )
    return {
        "settings": {
            **{
                f: cint(doc.get(f))
                for f in (*CHECKS, "reminder_hours", "remind_hr_days")
            },
            "hr_recipients": doc.hr_recipients or "",
            "which_interviews": doc.which_interviews or emails.EVERY,
            "rounds": emails.chosen_rounds(doc),
            "reply_to": doc.reply_to or "",
            "send_from": doc.send_from or "",
        },
        "senders": sending_accounts(),
        "wording": wording,
    }


def sending_accounts() -> list[dict]:
    """The hub's email accounts that send: an HR Manager can't read them otherwise."""
    return frappe.get_all(
        "Email Account",
        filters={"enable_outgoing": 1},
        fields=["name", "email_id", "default_outgoing"],
        order_by="default_outgoing desc, email_id asc",
    )


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
    """The fields sent; the others stay. The wording has save_wording."""
    check_access()
    values = frappe.parse_json(values) or {}
    doc = frappe.get_doc(emails.SETTINGS)
    doc.update({k: v for k, v in values.items() if k in FIELDS})
    if "rounds" in values:
        doc.rounds = "\n".join(values["rounds"] or [])
    doc.save(ignore_permissions=True)
    return get_settings()


@frappe.whitelist(methods=["POST"])
def save_wording(
    kind: str,
    subject: str | None = None,
    body: str | None = None,
    interview_round: str | None = None,
) -> dict:
    """An email's text, for every round or `interview_round`'s own; without a text the round
    uses the one for every round again. The standard wording is stored as empty, so it
    follows later improvements."""
    check_access()
    check_kind(kind)
    subject, body = (subject or "").strip(), (body or "").strip()
    doc = frappe.get_doc(emails.SETTINGS)
    if interview_round:
        if emails.EMAILS[kind]["to"] not in emails.PER_ROUND:
            frappe.throw(_("Only emails about interviews have a text per round."))
        doc.round_wording = [
            row
            for row in doc.round_wording
            if (row.kind, row.round) != (kind, interview_round)
        ]
        if subject or body:
            doc.append(
                "round_wording",
                {
                    "kind": kind,
                    "round": interview_round,
                    "subject": subject,
                    "body": body,
                },
            )
    else:
        for part, text in (("subject", subject), ("body", body)):
            standard = text == emails.EMAILS[kind][part]
            doc.set(f"{kind}_{part}", "" if standard else text)
    doc.save(ignore_permissions=True)
    return get_settings()


def check_kind(kind: str):
    if kind not in emails.EMAILS:
        frappe.throw(_("There is no such email."))


@frappe.whitelist()
def get_rounds() -> list[str]:
    """The ERP site's interview rounds, to choose from."""
    check_access()
    try:
        return emails.interview_rounds()
    except CRMError as e:
        frappe.throw(_("Couldn't read the interview rounds: {0}").format(e))


@frappe.whitelist(methods=["POST"])
def send_test(kind: str, interview_round: str | None = None) -> dict:
    """The saved wording, filled in with made-up details, to the person asking."""
    check_access()
    check_kind(kind)
    address = frappe.db.get_value("User", frappe.session.user, "email")
    settings = frappe.get_doc(emails.SETTINGS)
    emails.check_can_send(settings)
    emails.send(
        settings,
        kind,
        [address],
        emails.sample_values(kind, interview_round),
        interview_round=interview_round,
    )
    return {"ok": True, "message": _("A test is on its way to {0}.").format(address)}
