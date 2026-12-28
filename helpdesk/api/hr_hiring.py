"""From an application to a job offer (docs/hr-dashboard.md, "Hiring from an applicant"): an
applicant's interviews and job offer, a new Job Offer filled from the applicant, and the
offer letter as the page previews it and as its PDF. The records are the ERP site's, read
as the signed-in person; the hub keeps nothing."""

import mimetypes

import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money, formatdate, get_fullname, in_words, today
from frappe.utils.html_utils import sanitize_html

from helpdesk.api.hr_actions import (
    SALES_NOTICE_DAYS,
    hr_call,
    is_sales_role,
    read_hr_doc,
)
from helpdesk.api.hr_dashboard import hhmm
from helpdesk.api.hr_report import require_access
from helpdesk.api.leads import send_file
from helpdesk.recruitment_emails import is_cancelled, round_of
from helpdesk.utils import document_file, report_brand

STANDARD_LETTER = "helpdesk/templates/hr/job_offer_letter.html"
SALES_LETTER = "helpdesk/templates/hr/job_offer_letter_sales.html"
# a value the sales letter's sentences can't do without, still to fill in
BLANK = "________"
# an offer the applicant turned down, or HR withdrew: another can be made
CLOSED_OFFERS = {"Rejected", "Cancelled"}


@frappe.whitelist()
def get_applicant_hiring(job_applicant: str) -> dict:
    """{interviews, offer}: the applicant's interviews that aren't cancelled, earliest first,
    [{name, round, status, scheduled_on, from_time}], and the name of their open job offer."""
    interviews = applicant_rows(
        "Interview",
        job_applicant,
        # HRMS 16 calls the round interview_type, older ones interview_round
        ["status", "scheduled_on", "from_time", "interview_type", "interview_round"],
    )
    offers = applicant_rows("Job Offer", job_applicant, ["status"])
    return {
        "interviews": sorted(
            (
                {
                    "name": row["name"],
                    "round": round_of(row),
                    "status": row.get("status"),
                    "scheduled_on": str(row.get("scheduled_on") or ""),
                    "from_time": hhmm(row.get("from_time")),
                }
                for row in interviews
                if not is_cancelled(row)
            ),
            key=lambda i: (i["scheduled_on"], i["from_time"] or ""),
        ),
        "offer": next(
            (
                row["name"]
                for row in offers
                if cint(row.get("docstatus")) != 2
                and row.get("status") not in CLOSED_OFFERS
            ),
            None,
        ),
    }


def applicant_rows(doctype: str, job_applicant: str, fields: list[str]) -> list[dict]:
    answer = hr_call(
        "get_hr_rows",
        doctype=doctype,
        fields=frappe.as_json(["name", "docstatus", "job_applicant", *fields]),
        filters=frappe.as_json([["job_applicant", "=", job_applicant]]),
    )
    # TBO Smart leaves out a filter it can't use, so the rows are checked again
    return [
        row
        for row in answer.get("rows") or []
        if row.get("job_applicant") == job_applicant
    ]


@frappe.whitelist(methods=["POST"])
def preview_job_offer(doc: dict | str, letter: str | None = None) -> dict:
    """{letter, html}: the offer letter for the values on the page, saved or not. `letter`
    is "sales" or "standard"; without it, the one for the offer's role."""
    require_access()
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    letter = letter or letter_for(doc)
    return {"letter": letter, "html": offer_letter(doc, letter)}


@frappe.whitelist()
def job_offer_pdf(name: str, letter: str | None = None) -> None:
    """The saved offer's letter as a PDF."""
    doc = read_hr_doc("Job Offer", name)["doc"]
    filename, content = offer_file(doc, letter or letter_for(doc))
    kind = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    send_file(content, kind, filename, filename)


def offer_file(doc: dict, letter: str) -> tuple[str, bytes]:
    """(file name, content) of the offer's letter."""
    title = _("Job offer {0} {1}").format(doc.get("applicant_name") or "", doc["name"])
    return document_file(offer_letter(doc, letter), title)


def letter_for(doc: dict) -> str:
    return "sales" if is_sales_role(doc) else "standard"


def offer_letter(doc: dict, letter: str) -> str:
    return sales_letter(doc) if letter == "sales" else standard_letter(doc)


def sales_letter(doc: dict) -> str:
    """HR's offer letter for sales people: fixed clauses, with the offer's own values."""
    brand = report_brand()
    return frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
        SALES_LETTER,
        {
            "brand": brand,
            "title": _("Job offer"),
            "company": doc.get("company") or brand["name"],
            "applicant": doc.get("applicant_name") or BLANK,
            "position": doc.get("designation") or BLANK,
            "offer_date": date_text(doc.get("offer_date") or today()),
            "joining": date_text(doc.get("date_of_joining")) or BLANK,
            "valid_till": date_text(doc.get("offer_valid_till")),
            "salary": monthly_salary(doc) or BLANK,
            "probation": months(doc.get("probation_period_days") or 90),
            "notice": cint(doc.get("notice_number_of_days")) or SALES_NOTICE_DAYS,
            "working_days": working_days(doc.get("weekly_off_days")),
            "signatory": get_fullname(),
            "components": components(doc),
            "offer_terms": offer_terms(doc),
            "terms": clean_terms(doc),
        },
    )


def monthly_salary(doc: dict) -> str:
    """ "INR 15,000/- (Rupees Fifteen Thousand Only)": the gross pay HRMS worked out from the
    salary structure, else a twelfth of the yearly CTC."""
    amount = round(flt(doc.get("gross")) or flt(doc.get("ctc")) / 12)
    if not amount:
        return ""
    currency = doc.get("currency") or "INR"
    rupees = currency == "INR"
    figure = fmt_money(
        amount, precision=0, format="#,##,###.##" if rupees else "#,###.##"
    )
    words = in_words(amount, in_million=not rupees).replace(",", "").title()
    return f"{currency} {figure}/- ({'Rupees' if rupees else currency} {words} Only)"


def months(days_count) -> str:
    """Days as the letter says them: "3 months" for 90, "45 days" for what isn't whole months."""
    count, rest = divmod(cint(days_count), 30)
    if rest or not count:
        return days(days_count)
    return "1 month" if count == 1 else f"{count} months"


def working_days(weekly_off: str | None) -> str:
    if not weekly_off or weekly_off.strip().lower() == "sunday":
        return "Monday to Saturday"
    return f"All days except {weekly_off.strip()}"


def standard_letter(doc: dict) -> str:
    brand = report_brand()
    company = doc.get("company") or brand["name"]
    applicant = doc.get("applicant_name") or _("the applicant")
    position = doc.get("designation")
    joining = date_text(doc.get("date_of_joining"))
    valid_till = date_text(doc.get("offer_valid_till"))
    ctc = money(doc.get("ctc"), doc.get("currency"))
    pleased = _(
        "Thank you for your interest in joining us. We are pleased to offer you the "
        "position of {0} at {1}."
    ).format(position or "…", company)
    opening = [_("Dear {0},").format(applicant), pleased]
    if joining:
        opening.append(_("We would like you to join us on {0}.").format(joining))
    closing = _(
        "To accept this offer, use the link in our email, or sign below and return a copy to us."
    )
    if valid_till:
        closing += " " + _("The offer is valid till {0}.").format(valid_till)
    return frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
        STANDARD_LETTER,
        {
            "brand": brand,
            "company": company,
            "applicant": applicant,
            "heading": _("Offer of employment: {0}").format(position)
            if position
            else _("Offer of employment"),
            "opening": opening,
            "closing": closing,
            "title": _("Job offer"),
            "doc": doc,
            "offer_date": date_text(doc.get("offer_date") or today()),
            "facts": role_facts(doc),
            "policies": policy_facts(doc),
            "ctc": ctc
            and _("Your total cost to company (CTC) is {0} a year.").format(ctc),
            "components": components(doc),
            "leaves": [
                (row.get("leave_type"), days(row.get("annual_allocation")))
                for row in doc.get("leave_allocations") or []
                if row.get("leave_type")
            ],
            "offer_terms": offer_terms(doc),
            "terms": clean_terms(doc),
        },
    )


def offer_terms(doc: dict) -> list[tuple[str, str]]:
    return [
        (row["offer_term"], row.get("value") or "")
        for row in doc.get("offer_terms") or []
        if row.get("offer_term")
    ]


def clean_terms(doc: dict) -> str:
    return sanitize_html(doc.get("terms") or "", always_sanitize=True)


def role_facts(doc: dict) -> list[tuple[str, str]]:
    """What the offer says of the role; a value not filled in is left out of the letter."""
    return filled(
        (_("Position"), doc.get("designation")),
        (_("Department"), doc.get("department")),
        (_("Grade"), doc.get("grade")),
        (_("Employment type"), doc.get("employment_type")),
        (_("Location"), doc.get("branch")),
        (_("Date of joining"), date_text(doc.get("date_of_joining"))),
    )


def policy_facts(doc: dict) -> list[tuple[str, str]]:
    return filled(
        (_("Probation period"), days(doc.get("probation_period_days"))),
        (_("Notice during probation"), days(doc.get("notice_period_during_probation"))),
        (_("Notice period"), days(doc.get("notice_number_of_days"))),
        (_("Working hours"), number(doc.get("working_hours"))),
        (_("Weekly off"), doc.get("weekly_off_days")),
        (_("Public holidays in the year"), number(doc.get("total_public_holidays"))),
    )


def components(doc: dict) -> list[dict]:
    """The CTC break-up's rows, totals marked."""
    currency = doc.get("currency")
    return [
        {
            "name": row["fixed_components"],
            "per_cycle": money(row.get("per_cycle"), currency),
            "yearly": money(row.get("yearly"), currency),
            "total": cint(row.get("is_summary")),
        }
        for row in doc.get("ctc_breakup") or []
        if row.get("fixed_components")
    ]


def filled(*facts: tuple[str, str | None]) -> list[tuple[str, str]]:
    return [(label, value) for label, value in facts if value]


def date_text(value) -> str:
    return formatdate(value, "d MMMM yyyy") if value else ""


def number(value) -> str:
    return f"{flt(value):g}" if flt(value) else ""


def days(value) -> str:
    return _("{0} days").format(number(value)) if flt(value) else ""


def money(value, currency: str | None) -> str:
    return fmt_money(flt(value), currency=currency) if flt(value) else ""
