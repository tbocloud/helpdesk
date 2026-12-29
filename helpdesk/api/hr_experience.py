"""The experience certificate of an employee who left (docs/hr-dashboard.md, "The experience
certificate"): as the page previews it, its PDF, and saved on the Employee or emailed. The
Employee is the ERP site's, read as the signed-in person; the hub keeps only its serial number."""

import base64
import mimetypes

import frappe
from frappe import _
from frappe.utils import cstr, formatdate, getdate, today

from helpdesk.api.hr_actions import attach_hr_file, read_hr_doc
from helpdesk.api.hr_offer_email import checked_email, email_letter
from helpdesk.api.hr_report import require_access
from helpdesk.api.leads import send_file
from helpdesk.company_roles import require_action
from helpdesk.helpdesk.doctype.hd_letter_number.hd_letter_number import (
    EXPERIENCE,
    issue_number,
    printed_number,
)
from helpdesk.utils import document_file, report_brand

TEMPLATE = "helpdesk/templates/hr/experience_certificate.html"
# HR's wording names it, whichever of the group's companies the employee is under
COMPANY = "Team Back Office International"
TITLES = ("Mr.", "Ms.", "Mrs.")
GENDER_TITLES = {"Male": "Mr.", "Female": "Ms."}
# what the certificate can't do without
NEEDED = {
    "employee_name": "Full Name",
    "designation": "Designation",
    "date_of_joining": "Date of Joining",
    "relieving_date": "Relieving Date",
}


@frappe.whitelist()
def get_certificate(name: str) -> dict:
    """{employee_name, designation, date_of_joining, relieving_date, title, issued_on, can_save,
    draft: {to, subject, message}} of an employee who left, as the page starts."""
    require_access()
    answer = read_hr_doc("Employee", name)
    doc = check_left(answer["doc"])
    return {
        **{field: cstr(doc[field]) for field in NEEDED},
        "title": title_of(doc),
        "issued_on": today(),
        "can_save": bool(answer["permissions"].get("save")),
        "draft": draft_email(doc),
    }


@frappe.whitelist()
def preview_certificate(name: str, issued_on: str, title: str | None = None) -> str:
    """The certificate's HTML."""
    require_access()
    return certificate_html(left_employee(name), issued_on, title)


@frappe.whitelist()
def certificate_pdf(name: str, issued_on: str, title: str | None = None) -> None:
    """The certificate as a PDF; only its serial number is kept."""
    require_access()
    filename, content = certificate_file(left_employee(name), issued_on, title)
    kind = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    send_file(content, kind, filename, filename)


@frappe.whitelist(methods=["POST"])
def save_certificate(name: str, issued_on: str, title: str | None = None) -> None:
    """Attach the certificate to the Employee on the ERP site."""
    require_action("hr-steps", "edit")
    filename, content = certificate_file(left_employee(name), issued_on, title)
    attach_hr_file("Employee", filename, base64.b64encode(content).decode(), name=name)


@frappe.whitelist(methods=["POST"])
def send_certificate(
    name: str,
    issued_on: str,
    to: str,
    subject: str,
    message: str,
    title: str | None = None,
) -> None:
    """Attach the certificate to the Employee on the ERP site and email it."""
    require_action("hr-steps", "edit")
    email = checked_email(to, subject, message)
    filename, content = certificate_file(left_employee(name), issued_on, title)
    email_letter(name, email, filename, content, doctype="Employee")


def left_employee(name: str) -> dict:
    return check_left(read_hr_doc("Employee", name)["doc"])


def check_left(doc: dict) -> dict:
    """The Employee, once a certificate can be made for them."""
    if doc.get("status") != "Left":
        frappe.throw(
            _("An experience certificate is only for an employee whose status is Left.")
        )
    missing = [_(label) for field, label in NEEDED.items() if not doc.get(field)]
    if missing:
        frappe.throw(
            _("Fill in on the employee's record first: {0}.").format(", ".join(missing))
        )
    return doc


def title_of(doc: dict) -> str:
    """ "Mr.", "Ms." or "Mrs." as the record has it, or none."""
    title = f"{cstr(doc.get('salutation')).strip().rstrip('.')}."
    return title if title in TITLES else GENDER_TITLES.get(doc.get("gender"), "")


def certificate_html(doc: dict, issued_on: str, title: str | None) -> str:
    if title and title not in TITLES:
        frappe.throw(_("Choose a title from the list."))
    designation = doc["designation"]
    return frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
        TEMPLATE,
        {
            "brand": report_brand(COMPANY),
            "title": _("Experience certificate"),
            "company": COMPANY,
            "serial_number": printed_number(EXPERIENCE, doc),
            "person": f"{title or ''} {doc['employee_name']}".strip(),
            "article": "an" if designation[0].lower() in "aeiou" else "a",
            "designation": designation,
            "joined": day(doc["date_of_joining"]),
            "left": day(doc["relieving_date"]),
            "issued_on": day(issued_on),
        },
    )


def certificate_file(doc: dict, issued_on: str, title: str | None) -> tuple[str, bytes]:
    """(file name, content) of the certificate as it is issued, with its serial number."""
    # refuses a wrong title or date before a number is given
    certificate_html(doc, issued_on, title)
    issue_number(EXPERIENCE, doc, doc["employee_name"])
    name = _("Experience certificate {0} {1}").format(doc["employee_name"], doc["name"])
    return document_file(certificate_html(doc, issued_on, title), name)


def day(value) -> str:
    return formatdate(getdate(value), "dd/MM/yyyy")


def draft_email(doc: dict) -> dict:
    """The email as the page opens it, to change before it goes. Their company mailbox closes as
    they leave, so it isn't offered."""
    lines = [
        _("Dear {0},").format(doc["employee_name"]),
        _("Please find your experience certificate attached."),
        _("We wish you all the very best."),
        _("Regards,") + f"\n{_('HR Department')}\n{COMPANY}",
    ]
    return {
        "to": doc.get("personal_email") or "",
        "subject": _("Experience certificate: {0}").format(doc["employee_name"]),
        "message": "\n\n".join(lines),
    }
