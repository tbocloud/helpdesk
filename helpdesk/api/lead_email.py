"""Send mail to the leads picked on the Leads page (docs/leads.md, "Send mail"). The mail
goes out from one of the hub's outgoing Email Accounts, one email per lead so no lead sees
another's address, and lands on each lead's timeline on the ERP site afterwards."""

import re

import frappe
from frappe import _
from frappe.core.utils import html2text
from frappe.utils import escape_html, validate_email_address

from helpdesk.api.leads import refuse_team
from helpdesk.divisions import active_division
from helpdesk.integrations.crm.leads import LeadsError, call, require_leads

# as many as Select all can pick (lead_export.MAX_ROWS)
MAX_RECIPIENTS = 5000
# what a subject or message may say to be filled in per lead; a template written for the
# desk says {{ doc.lead_name }}, which reads the same. Nothing else is evaluated: the
# text is the person's, so it is never run as a Jinja template.
PLACEHOLDER = re.compile(
    r"\{\{\s*(?:doc\.)?(lead_name|first_name|company_name|email_id)\s*\}\}"
)


@frappe.whitelist()
def get_lead_email_options() -> dict:
    """The From choices (the hub's outgoing Email Accounts, the person's own first) and
    the Email Templates to start from."""
    require_leads()
    refuse_team()
    return {"senders": outgoing_accounts(), "templates": email_templates()}


@frappe.whitelist(methods=["POST"])
def send_lead_email(
    recipients: list | str,
    sender: str,
    subject: str,
    message: str,
    cc: str | None = None,
) -> dict:
    """`recipients`: [{lead, email, lead_name, company_name}], one email each; `sender`:
    an outgoing Email Account's name; `cc`: comma-separated, copied on every email.
    Returns {queued, skipped}: the leads without a usable address are skipped."""
    require_leads()
    refuse_team()
    account = sender_account(sender)
    subject, message = (subject or "").strip(), (message or "").strip()
    if not subject:
        frappe.throw(_("Write a subject."))
    if not html2text(message).strip():
        frappe.throw(_("Write the message."))
    copies = cc_addresses(cc)
    to_send, skipped = split_recipients(recipients)
    if not to_send:
        frappe.throw(_("None of the leads picked has an email address."))
    if len(to_send) > MAX_RECIPIENTS:
        frappe.throw(_("Send to {0} leads or fewer at a time.").format(MAX_RECIPIENTS))
    # thousands of emails would hold the page: the job sends them and fills the
    # timelines; it names the site and the person, since a job has no request
    frappe.enqueue(
        send_and_log,
        queue="long",
        timeout=3600,
        to_send=to_send,
        sender=account.email_id,
        cc=copies,
        subject=subject,
        message=message,
        division=active_division(),
        user=frappe.session.user,
        enqueue_after_commit=True,
    )
    return {"queued": len(to_send), "skipped": skipped}


def outgoing_accounts() -> list[dict]:
    accounts = frappe.get_all(
        "Email Account",
        filters={"enable_outgoing": 1},
        fields=["name", "email_id", "default_outgoing"],
        order_by="default_outgoing desc, name asc",
    )
    own = set(
        frappe.get_all(
            "User Email",
            filters={"parent": frappe.session.user},
            pluck="email_account",
        )
    )
    for account in accounts:
        account["own"] = account.name in own
    return sorted(accounts, key=lambda a: not a["own"])


def email_templates() -> list[dict]:
    templates = frappe.get_all(
        "Email Template",
        fields=["name", "subject", "use_html", "response", "response_html"],
        order_by="name asc",
    )
    return [
        {
            "name": t.name,
            "subject": t.subject or "",
            # a plain-HTML template is edited as rich text like the rest
            "message": (t.response_html if t.use_html else t.response) or "",
        }
        for t in templates
    ]


def sender_account(name: str):
    account = (
        frappe.db.get_value(
            "Email Account",
            {"name": name or "", "enable_outgoing": 1},
            ["name", "email_id"],
            as_dict=True,
        )
        if name
        else None
    )
    if not account:
        frappe.throw(_("Pick an email account to send from."))
    return account


def cc_addresses(cc: str | None) -> list[str]:
    addresses = [a.strip() for a in (cc or "").replace(";", ",").split(",")]
    addresses = [a for a in addresses if a]
    wrong = [a for a in addresses if not validate_email_address(a)]
    if wrong:
        frappe.throw(_("Check the Cc address: {0}").format(", ".join(wrong)))
    return addresses


def split_recipients(recipients: list | str) -> tuple[list[dict], list[dict]]:
    """The leads to mail, each address once, and the leads left out with why."""
    if isinstance(recipients, str):
        recipients = frappe.parse_json(recipients or "[]")
    to_send, skipped, seen = [], [], set()
    for row in recipients if isinstance(recipients, list) else []:
        if not isinstance(row, dict) or not row.get("lead"):
            continue
        email = (row.get("email") or "").strip()
        label = row.get("lead_name") or row["lead"]
        if not email or not validate_email_address(email):
            skipped.append({"lead": row["lead"], "lead_name": label})
            continue
        if email.lower() in seen:
            continue
        seen.add(email.lower())
        to_send.append(
            {
                "lead": row["lead"],
                "email": email,
                "lead_name": row.get("lead_name") or "",
                "company_name": row.get("company_name") or "",
            }
        )
    return to_send, skipped


def fill(text: str, lead: dict, html: bool = False) -> str:
    """The placeholders in `text` with this lead's values (escaped in a message)."""
    values = {
        "lead_name": lead["lead_name"],
        "first_name": (lead["lead_name"] or "").split(" ")[0],
        "company_name": lead["company_name"],
        "email_id": lead["email"],
    }

    def value(match):
        found = values[match.group(1)]
        return escape_html(found) if html else found

    return PLACEHOLDER.sub(value, text)


def send_and_log(
    to_send: list[dict],
    sender: str,
    cc: list[str],
    subject: str,
    message: str,
    division: str | None,
    user: str,
) -> None:
    """One email per lead into the Email Queue, then each on its lead's timeline as the
    sender's; a lead the ERP site refuses is left without the entry, the email has gone."""
    for lead in to_send:
        filled_subject = fill(subject, lead)
        body = fill(message, lead, html=True)
        frappe.sendmail(
            recipients=[lead["email"]],
            cc=cc,
            sender=sender,
            subject=filled_subject,
            message=body,
        )
        log_on_timeline(
            lead["lead"],
            f"{filled_subject}\n\n{html2text(body).strip()}",
            division,
            user,
        )


def log_on_timeline(lead: str, text: str, division: str | None, user: str) -> None:
    """The email on the lead's timeline on the ERP site. A refusal doesn't stop the rest of
    the send, but goes to the Error Log: the mail has gone and nobody is watching the job,
    so a silent failure left the lead without the entry or its Email Sent stage, unseen."""
    try:
        call(
            "log_message_sent",
            post=True,
            name=lead,
            channel="email",
            text=text,
            site_division=division,
            acting_user=user,
        )
    except LeadsError:
        frappe.clear_last_message()
        frappe.log_error(
            title=_("Lead email not recorded on the ERP site"),
            message=f"{lead}\n\n{frappe.get_traceback()}",
        )
