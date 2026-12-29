"""Sending a job offer (docs/hr-dashboard.md, "Sending the offer"): marked ready, so it can't
change, emailed to the applicant with its letter as a PDF and the link they answer it at
(helpdesk/api/job_offer_portal.py), the emails it went in, HR's own Mark accepted, and the link
to fill in their personal details. HRMS
knows no "ready" on a draft and a submit can't be taken back, so the hub keeps the mark and
the offer is submitted on the ERP site only as it is sent."""

import base64

import frappe
from frappe import _
from frappe.utils import (
    cint,
    escape_html,
    get_fullname,
    now_datetime,
    split_emails,
    validate_email_address,
)

from helpdesk.api.hr_actions import attach_hr_file, hr_call, read_hr_doc, save_hr_doc
from helpdesk.api.hr_hiring import kept_letter, letter_for, letter_sections, offer_file
from helpdesk.api.hr_report import require_access
from helpdesk.company_roles import require_action
from helpdesk.offer_letter_text import changed_texts, default_sections, needs_duties
from helpdesk.recruitment_emails import SETTINGS, check_can_send, sender

ANSWERED = {"Accepted", "Rejected", "Cancelled"}


@frappe.whitelist()
def get_offer_letter(name: str) -> dict:
    """{ready, letter, texts: {letter: its sections as HR changed them}, emails: [{sent_on, sent_by, sent_to, subject, message, file_url}] the
    latest first, employee made from it, answer: {status, on, by}, details: {sent_on, sent_to,
    received_on}, draft and details_draft: {to, subject, message}} for an offer the person may
    read on the ERP site."""
    require_access()
    doc = read_hr_doc("Job Offer", name)["doc"]
    kept = kept_letter(doc)
    # the status can be changed on the form or the ERP desk too, and the hub isn't told by whom
    known = kept.answer == doc.get("status")
    return {
        "ready": bool(kept.ready),
        "letter": kept.letter or None,
        "texts": kept.kept_texts(),
        "emails": sent_emails(kept.emails),
        "employee": employee_of(doc),
        "answer": {
            "status": doc.get("status"),
            "on": kept.answered_on if known else None,
            "by": get_fullname(kept.answered_by)
            if known and kept.answered_by
            else None,
        },
        "details": {
            "sent_on": kept.details_sent_on,
            "sent_to": kept.details_sent_to,
            "received_on": kept.details_received_on,
        },
        "draft": draft_email(doc),
        "details_draft": details_email(doc),
    }


def sent_emails(rows: list) -> list[dict]:
    """The emails a letter went in, the latest first."""
    return [
        {
            "sent_on": row.sent_on,
            "sent_by": get_fullname(row.sent_by),
            "sent_to": row.sent_to,
            "subject": row.subject,
            "message": row.message,
            "file_url": row.file_url,
        }
        for row in reversed(rows)
    ]


@frappe.whitelist(methods=["POST"])
def set_offer_ready(name: str, ready: bool, letter: str | None = None) -> None:
    """Mark a draft offer ready to send with the `letter` picked, or reopen it."""
    doc, kept = draft_letter(name)
    kept.ready = cint(ready)
    if letter:
        kept.letter = letter
    if kept.ready:
        check_duties(doc, kept)
    kept.keep_text(kept.letter)
    kept.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def save_offer_text(name: str, letter: str, texts: dict | str) -> None:
    """Keep HR's own text of a draft offer's letters, {letter: its sections}, and the `letter`
    picked."""
    _doc, kept = draft_letter(name)
    if kept.ready:
        frappe.throw(
            _("This job offer is marked ready to send. Reopen it to change it.")
        )
    texts = changed_texts(kept.kept_texts(), texts, default_sections)
    kept.update({"letter": letter, "texts": texts})
    kept.save(ignore_permissions=True)


def draft_letter(name: str) -> tuple[dict, object]:
    """(the offer, what the hub keeps of its letter), for someone who may change the offer while it
    is a draft."""
    require_action("hr-steps", "edit")
    answer = read_hr_doc("Job Offer", name)
    if cint(answer["doc"].get("docstatus")) or not answer["permissions"]["save"]:
        frappe.throw(_("This job offer can't be changed any more."))
    return answer["doc"], kept_letter(answer["doc"])


def check_duties(offer: dict, kept):
    """The standard letter leaves the job's duties for HR to write."""
    letter = kept.letter or letter_for(offer)
    if needs_duties(letter, letter_sections(letter, kept.kept_texts())):
        frappe.throw(
            _(
                "Write this job's duties under Role & responsibilities in the letter's text first."
            )
        )


@frappe.whitelist(methods=["POST"])
def send_offer(name: str, to: str, subject: str, message: str) -> None:
    """Email the letter to the applicant. The offer is submitted first if it is a draft, and
    then awaits their answer. The email leaves only once all of it went through: whatever the
    ERP site refuses undoes the queued email with the request."""
    require_action("hr-steps", "edit")
    email = checked_email(to, subject, message)
    doc, kept = submitted_offer(name)

    letter = kept.letter or letter_for(doc)
    kept.ready = 1
    kept.keep_text(letter)
    filename, content = offer_file(doc, letter, kept.kept_texts())
    link = (kept.new_link(), _("View and answer the offer"))
    sent = email_letter(name, email, filename, content, link)
    kept.letter = letter
    kept.append("emails", sent)
    kept.save(ignore_permissions=True)
    if doc.get("status") != "Awaiting Response":
        # attaching changed nothing on the offer itself, so it is still as it was read
        save_hr_doc({**doc, "status": "Awaiting Response"}, action="Update")


@frappe.whitelist(methods=["POST"])
def mark_answer(name: str, accepted: bool) -> None:
    """HR's own word that the applicant accepted (by email, on a call or on a signed copy), or
    that the offer is rejected. One marked ready but never emailed is submitted first."""
    require_action("hr-steps", "edit")
    doc, kept = submitted_offer(name)
    status = "Accepted" if accepted else "Rejected"
    save_hr_doc({**doc, "status": status}, action="Update")
    kept.ready = 1
    kept.keep_answer(status, by=frappe.session.user)
    kept.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def send_details_link(name: str, to: str, subject: str, message: str) -> None:
    """Email the applicant who accepted the link to fill in their personal details, again if
    they already did: what they send then replaces it."""
    require_action("hr-steps", "edit")
    email = checked_email(to, subject, message)
    doc = read_hr_doc("Job Offer", name)["doc"]
    if doc.get("status") != "Accepted":
        frappe.throw(_("The job offer isn't accepted yet."))
    if employee := employee_of(doc):
        frappe.throw(
            _("Employee {0} is already made. Change the details there.").format(
                employee
            )
        )
    kept = kept_letter(doc)
    email_applicant(email, (kept.new_link(), _("Fill in your details")))
    kept.update(
        {
            "details_sent_on": now_datetime(),
            "details_sent_to": ", ".join(email["recipients"])[:140],
            "details_received_on": None,
        }
    )
    kept.save(ignore_permissions=True)


def submitted_offer(name: str) -> tuple[dict, object]:
    """(the offer, what the hub keeps of its letter), the offer submitted on the ERP site if it
    was still a draft marked ready; refused once it is answered or cancelled."""
    doc = read_hr_doc("Job Offer", name)["doc"]
    kept = kept_letter(doc)
    if cint(doc.get("docstatus")) == 2:
        frappe.throw(_("This job offer was cancelled."))
    if doc.get("status") in ANSWERED:
        frappe.throw(_("This job offer is closed: {0}.").format(_(doc.get("status"))))
    if not cint(doc.get("docstatus")):
        if not kept.ready:
            frappe.throw(_("Mark the job offer ready before sending it."))
        check_duties(doc, kept)
        doc = save_hr_doc(doc, action="Submit")["doc"]
    return doc, kept


def checked_email(to: str, subject: str, message: str) -> dict:
    """{recipients, subject, message} as HR wrote them, once they can be sent."""
    subject = " ".join((subject or "").split())
    message = (message or "").strip()
    recipients = valid_recipients(to)
    if not subject or not message:
        frappe.throw(_("Write a subject and a message."))
    check_can_send(frappe.get_cached_doc(SETTINGS))
    return {"recipients": recipients, "subject": subject, "message": message}


def email_letter(
    name: str,
    email: dict,
    filename: str,
    content: bytes,
    link: tuple[str, str] | None = None,
    doctype: str = "Job Offer",
) -> dict:
    """Attach a letter to its record on the ERP site and email it. The answer is the row the hub
    keeps of a job offer's email."""
    attached = attach_hr_file(
        doctype, filename, base64.b64encode(content).decode(), name=name
    )
    email_applicant(email, link, attachments=[{"fname": filename, "fcontent": content}])
    return {
        "sent_on": now_datetime(),
        "sent_by": frappe.session.user,
        "sent_to": ", ".join(email["recipients"]),
        "subject": email["subject"][:140],
        "message": email["message"],
        "file_url": attached["file_url"],
    }


def email_applicant(
    email: dict, link: tuple[str, str] | None = None, attachments=None
) -> None:
    """The email with the applicant's `link`, (address, label), under what HR wrote."""
    settings = frappe.get_cached_doc(SETTINGS)
    text = escape_html(email["message"]).replace("\n", "<br>")
    message = f"<p>{text}</p>"
    if link:
        message += '<p><a href="{}">{}</a></p>'.format(*link)
    frappe.sendmail(
        sender=sender(settings),
        recipients=email["recipients"],
        reply_to=settings.reply_to or frappe.session.user,
        subject=email["subject"],
        message=message,
        attachments=attachments,
    )


def valid_recipients(to: str) -> list[str]:
    recipients = split_emails(to or "")
    if not recipients:
        frappe.throw(_("Add an email address."))
    for address in recipients:
        validate_email_address(address, throw=True)
    return recipients


def employee_of(offer: dict) -> str | None:
    """The Employee made from an accepted offer: HRMS 16 links them, an older one links the
    employee only to the applicant."""
    if offer.get("status") != "Accepted":
        return None
    answer = hr_call(
        "get_hr_rows",
        doctype="Employee",
        fields=frappe.as_json(["name", "job_offer", "job_applicant"]),
        filters=frappe.as_json([["job_offer", "=", offer["name"]]]),
    )

    def made_from_it(row: dict) -> bool:
        if "job_offer" in row:
            return row["job_offer"] == offer["name"]
        return bool(row.get("job_applicant")) and (
            row["job_applicant"] == offer.get("job_applicant")
        )

    # TBO Smart leaves out a filter it can't use, so the rows are checked again
    rows = answer.get("rows") or []
    return next((row["name"] for row in rows if made_from_it(row)), None)


def draft_email(offer: dict) -> dict:
    """The email as the page opens it, to change before it goes."""
    position = offer.get("designation") or _("the position")
    company = offer.get("company") or ""
    lines = [
        _("Dear {0},").format(offer.get("applicant_name") or ""),
        _("We are pleased to offer you the position of {0} at {1}.").format(
            position, company
        ),
        _(
            "Your offer letter is attached. Use the link below to read it and to accept or decline."
        ),
        _("Regards,") + f"\n{get_fullname()}\n{company}",
    ]
    return {
        "to": offer.get("applicant_email") or "",
        "subject": _("Job offer: {0} at {1}").format(position, company),
        "message": "\n\n".join(lines),
    }


def details_email(offer: dict) -> dict:
    company = offer.get("company") or ""
    lines = [
        _("Dear {0},").format(offer.get("applicant_name") or ""),
        _(
            "Welcome to {0}. Please fill in your personal details at the link below, so we can set up your employee record before you join."
        ).format(company),
        _("Regards,") + f"\n{get_fullname()}\n{company}",
    ]
    return {
        "to": offer.get("applicant_email") or "",
        "subject": _("Your personal details for joining {0}").format(company),
        "message": "\n\n".join(lines),
    }
