"""The appointment letter of an accepted job offer (docs/hr-dashboard.md, "The appointment
letter"): as the page previews it, HR's own text of it, its PDF and the email it goes in. It is
filled from the Job Offer on the ERP site, read as the signed-in person; the hub keeps the rest
on the offer's HD Job Offer Letter."""

import mimetypes

import frappe
from frappe import _
from frappe.utils import cint, cstr, get_fullname, getdate

from helpdesk.api.hr_actions import read_hr_doc
from helpdesk.api.hr_hiring import (
    kept_letter,
    letter_sections,
    letter_values,
    render_letter,
)
from helpdesk.api.hr_offer_email import checked_email, email_letter, sent_emails
from helpdesk.api.hr_report import require_access
from helpdesk.api.leads import send_file
from helpdesk.company_roles import require_action
from helpdesk.helpdesk.doctype.hd_letter_number.hd_letter_number import (
    APPOINTMENT,
    issue_number,
    printed_number,
)
from helpdesk.offer_letter_text import (
    appointment_role,
    appointment_sections,
    changed_texts,
    needs_duties,
)
from helpdesk.utils import document_file

TEXTS = "appointment_texts"


@frappe.whitelist()
def get_appointment_letter(name: str) -> dict:
    """{letter, joining_date, texts, emails, draft} of a job offer the person may read on the ERP
    site, as get_offer_letter has them. `joining_date` is the one HR gave the letter, else the
    offer's."""
    require_access()
    doc = read_hr_doc("Job Offer", name)["doc"]
    kept = kept_letter(doc)
    return {
        "letter": kept.appointment_letter or None,
        "joining_date": cstr(with_joining(doc, kept).get("date_of_joining")),
        "texts": kept.kept_texts(TEXTS),
        "emails": sent_emails(kept.appointment_emails),
        "draft": draft_email(doc),
    }


@frappe.whitelist(methods=["POST"])
def preview_appointment_letter(
    doc: dict | str, letter: str | None = None, texts: dict | str | None = None
) -> dict:
    """preview_job_offer's answer for the appointment letter. `letter` is one of
    APPOINTMENT_ROLES or "standard"; without it, the one for the offer's role."""
    require_access()
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    texts = frappe.parse_json(texts) if isinstance(texts, str) else texts
    letter = letter or appointment_role(doc)
    sections = letter_sections(letter, texts, appointment_sections)
    return {
        "letter": letter,
        "html": letter_html(doc, sections),
        "sections": appointment_sections(letter),
        "placeholders": list(letter_values(doc)),
        "needs_duties": needs_duties(letter, sections),
    }


@frappe.whitelist()
def appointment_letter_pdf(name: str) -> None:
    """The letter as it is saved, as a PDF. An accepted offer's gets its serial number."""
    require_access()
    doc = read_hr_doc("Job Offer", name)["doc"]
    kept = kept_letter(doc)
    if is_accepted(doc):
        issue_number(APPOINTMENT, doc, doc.get("applicant_name"))
    filename, content = letter_file(doc, kept, saved_sections(doc, kept))
    kind = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    send_file(content, kind, filename, filename)


@frappe.whitelist(methods=["POST"])
def save_appointment_letter(
    name: str, letter: str, texts: dict | str, joining_date: str | None = None
) -> None:
    """Keep the `letter` picked, HR's own text of the letters, {letter: its sections}, and the
    date of joining when it isn't the offer's."""
    doc, kept = accepted_offer(name)
    joining = getdate(joining_date) if joining_date else None
    offered = doc.get("date_of_joining")
    if offered and joining == getdate(offered):
        joining = None
    kept.update(
        {
            "appointment_letter": letter,
            "appointment_joining_date": joining,
            TEXTS: changed_texts(kept.kept_texts(TEXTS), texts, appointment_sections),
        }
    )
    kept.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def send_appointment_letter(name: str, to: str, subject: str, message: str) -> None:
    """Email the saved letter to the applicant, as often as HR wants: a corrected one goes the
    same way."""
    doc, kept = accepted_offer(name)
    email = checked_email(to, subject, message)
    if not with_joining(doc, kept).get("date_of_joining"):
        frappe.throw(_("Add the date of joining first."))
    letter = kept.appointment_letter or appointment_role(doc)
    sections = saved_sections(doc, kept)
    if needs_duties(letter, sections):
        frappe.throw(
            _(
                "Write this job's duties under Role & responsibilities in the letter's text first."
            )
        )
    issue_number(APPOINTMENT, doc, doc.get("applicant_name"))
    filename, content = letter_file(doc, kept, sections)
    kept.append("appointment_emails", email_letter(name, email, filename, content))
    # the letter that went, whatever the offer's designation becomes
    kept.appointment_letter = letter
    kept.save(ignore_permissions=True)


def accepted_offer(name: str) -> tuple[dict, object]:
    """(the offer, what the hub keeps of its letters), for someone who may change the offer, once
    the applicant accepted it."""
    require_action("hr-steps", "edit")
    answer = read_hr_doc("Job Offer", name)
    doc = answer["doc"]
    if not is_accepted(doc):
        frappe.throw(_("The job offer isn't accepted yet."))
    if not answer["permissions"].get("update"):
        frappe.throw(
            _("You may not change this job offer on the ERP site."),
            frappe.PermissionError,
        )
    return doc, kept_letter(doc)


def is_accepted(doc: dict) -> bool:
    return cint(doc.get("docstatus")) == 1 and doc.get("status") == "Accepted"


def with_joining(doc: dict, kept) -> dict:
    """The offer with the date of joining HR gave the letter."""
    joining = kept.appointment_joining_date
    return {**doc, "date_of_joining": joining} if joining else doc


def saved_sections(doc: dict, kept) -> list[dict]:
    letter = kept.appointment_letter or appointment_role(doc)
    return letter_sections(letter, kept.kept_texts(TEXTS), appointment_sections)


def letter_html(doc: dict, sections: list[dict]) -> str:
    return render_letter(
        doc, sections, _("Appointment letter"), printed_number(APPOINTMENT, doc)
    )


def letter_file(doc: dict, kept, sections: list[dict]) -> tuple[str, bytes]:
    title = _("Appointment letter {0} {1}").format(
        doc.get("applicant_name") or "", doc["name"]
    )
    return document_file(letter_html(with_joining(doc, kept), sections), title)


def draft_email(offer: dict) -> dict:
    """The email as the page opens it, to change before it goes."""
    position = offer.get("designation") or _("the position")
    company = offer.get("company") or ""
    lines = [
        _("Dear {0},").format(offer.get("applicant_name") or ""),
        _(
            "Your appointment letter for the position of {0} at {1} is attached. Please sign it and send a copy back by replying to this email."
        ).format(position, company),
        _("Regards,") + f"\n{get_fullname()}\n{company}",
    ]
    return {
        "to": offer.get("applicant_email") or "",
        "subject": _("Appointment letter: {0} at {1}").format(position, company),
        "message": "\n\n".join(lines),
    }
