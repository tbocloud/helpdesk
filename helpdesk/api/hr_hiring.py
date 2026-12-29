"""From an application to a job offer (docs/hr-dashboard.md, "Hiring from an applicant"): an
applicant's interviews and job offer, a new Job Offer filled from the applicant, and the
offer letter as the page previews it and as its PDF. The records are the ERP site's, read
as the signed-in person; the hub keeps only what HD Job Offer Letter does."""

import mimetypes

import frappe
from frappe import _
from frappe.utils import (
    cint,
    cstr,
    flt,
    fmt_money,
    formatdate,
    get_fullname,
    in_words,
    today,
)
from frappe.utils.html_utils import sanitize_html
from markupsafe import Markup

from helpdesk.api.hr_actions import (
    SALES_NOTICE_DAYS,
    hr_call,
    is_sales_role,
    read_hr_doc,
)
from helpdesk.api.hr_dashboard import hhmm
from helpdesk.api.hr_report import require_access
from helpdesk.api.leads import send_file
from helpdesk.offer_letter_text import (
    clean_sections,
    default_sections,
    facts_table,
    field_value,
    filled_sections,
    layout_of,
    template_for,
)
from helpdesk.recruitment_emails import is_cancelled, round_of
from helpdesk.utils import document_file, report_brand

STANDARD_LETTER = "helpdesk/templates/hr/job_offer_letter.html"
LETTER_TABLE = "helpdesk/templates/hr/job_offer_letter_table.html"
SALES_LETTER = "helpdesk/templates/hr/job_offer_letter_sales.html"
LETTER = "HD Job Offer Letter"
# a value the sales letter's sentences can't do without, still to fill in
BLANK = "________"
# what the standard letter's {working terms} show
WORKING_TERMS_FIELDS = (
    "probation_period_days notice_period_during_probation notice_number_of_days "
    "working_hours weekly_off_days total_public_holidays leave_policy leave_allocations"
)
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
def preview_job_offer(
    doc: dict | str, letter: str | None = None, texts: dict | str | None = None
) -> dict:
    """{letter, html, sections, placeholders}: the offer letter for the values on the page,
    saved or not. `letter` is "sales", "standard" or one of HR's own; without it, the one for
    the offer's role.
    `texts` is HR's own text, {letter: its sections}; `sections` the hub's, and `placeholders`
    what a text can name in braces."""
    require_access()
    doc = frappe.parse_json(doc) if isinstance(doc, str) else doc
    texts = frappe.parse_json(texts) if isinstance(texts, str) else texts
    letter = letter or letter_for(doc)
    return {
        "letter": letter,
        "html": offer_letter(doc, letter, texts),
        "sections": default_sections(letter),
        "placeholders": list(letter_values(doc, layout_of(letter))),
    }


@frappe.whitelist()
def job_offer_pdf(name: str, letter: str | None = None) -> None:
    """The saved offer's letter as a PDF."""
    doc = read_hr_doc("Job Offer", name)["doc"]
    texts = kept_letter(doc).kept_texts()
    filename, content = offer_file(doc, letter or letter_for(doc), texts)
    kind = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    send_file(content, kind, filename, filename)


def kept_letter(offer: dict):
    """What the hub keeps of an offer's letter, blank when nothing is kept yet, or only of a
    deleted offer: HRMS gives the last offer's number again once it is deleted."""
    created = cstr(offer.get("creation"))
    if not frappe.db.exists(LETTER, offer["name"]):
        return frappe.get_doc(
            {"doctype": LETTER, "job_offer": offer["name"], "offer_created": created}
        )
    kept = frappe.get_doc(LETTER, offer["name"])
    if kept.offer_created != created:
        # what the last one leaves: its link, answer and emails were about someone else
        kept.delete(ignore_permissions=True)
        return kept_letter(offer)
    return kept


def offer_file(doc: dict, letter: str, texts: dict | None = None) -> tuple[str, bytes]:
    """(file name, content) of the offer's letter."""
    title = _("Job offer {0} {1}").format(doc.get("applicant_name") or "", doc["name"])
    return document_file(offer_letter(doc, letter, texts), title)


def letter_for(doc: dict) -> str:
    """HR's own letter for the offer's role, else the built-in one."""
    return template_for(doc) or ("sales" if is_sales_role(doc) else "standard")


def offer_letter(doc: dict, letter: str, texts: dict | None = None) -> str:
    """The letter's HTML, with HR's own text for it in `texts` or else the hub's."""
    own = (texts or {}).get(letter)
    return draw_letter(
        doc,
        layout_of(letter),
        default_sections(letter) if own is None else clean_sections(own),
        for_sales=letter == "sales",
    )


def draw_letter(
    doc: dict, layout: str, sections: list[dict], for_sales: bool = False
) -> str:
    """The sections in the "sales" or "standard" design. `for_sales`: the sales design's
    acknowledgement names the sales targets and incentives too."""
    sections = filled_sections(sections, letter_values(doc, layout))
    if layout == "sales":
        return sales_letter(doc, sections, for_sales)
    return standard_letter(doc, sections)


def letter_values(doc: dict, layout: str) -> dict[str, str]:
    """What a letter's text can name in braces, for this offer."""
    return sales_values(doc) if layout == "sales" else standard_values(doc)


def sales_letter(doc: dict, sections: list[dict], for_sales: bool) -> str:
    """The numbered design of HR's offer letter for sales people."""
    brand = report_brand(doc.get("company"))
    headed = [s for s in sections if s["heading"]]
    for number, section in enumerate(headed, 1):
        section["number"] = number
    start = sections.index(headed[0]) if headed else len(sections)
    return frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
        SALES_LETTER,
        {
            "brand": brand,
            "title": _("Job offer"),
            "company": brand["name"],
            "applicant": doc.get("applicant_name") or BLANK,
            "position": doc.get("designation") or BLANK,
            "offer_date": date_text(doc.get("offer_date") or today()),
            "joining": date_text(doc.get("date_of_joining")) or BLANK,
            "signatory": get_fullname(),
            "components": components(doc),
            "for_sales": for_sales,
            "opening": sections[:start],
            "sections": sections[start:],
        },
    )


def sales_values(doc: dict) -> dict[str, str]:
    """A value the letter can't do without prints as a blank line while it is empty."""
    terms = Markup("").join(
        Markup('<p style="white-space: pre-line"><strong>{}:</strong> {}</p>').format(
            *row
        )
        for row in offer_terms(doc)
    )
    return {
        "applicant": doc.get("applicant_name") or BLANK,
        "position": doc.get("designation") or BLANK,
        "company": field_value(report_brand(doc.get("company"))["name"], "company"),
        "joining date": date_text(doc.get("date_of_joining")) or BLANK,
        "monthly salary": field_value(
            monthly_salary(doc) or BLANK, "ctc salary_structure currency base variable"
        ),
        "salary note": "Your salary details are provided at the end of this letter."
        if components(doc)
        else "",
        "probation period": field_value(
            months(doc.get("probation_period_days") or 90), "probation_period_days"
        ),
        "working days": field_value(
            working_days(doc.get("weekly_off_days")), "weekly_off_days"
        ),
        "notice days": field_value(
            str(cint(doc.get("notice_number_of_days")) or SALES_NOTICE_DAYS),
            "notice_number_of_days",
        ),
        **shared_values(doc),
        "offer terms": in_field(terms, "offer_terms job_offer_term_template"),
    }


def shared_values(doc: dict) -> dict[str, str]:
    return {
        "terms and conditions": in_field(
            Markup(clean_terms(doc)), "terms select_terms"
        ),
        "valid till": field_value(
            date_text(doc.get("offer_valid_till")), "offer_valid_till"
        ),
    }


def in_field(html: Markup, fields: str) -> Markup:
    if not html:
        return Markup("")
    return Markup('<div data-field="{}">{}</div>').format(fields, html)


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


def standard_letter(doc: dict, sections: list[dict]) -> str:
    brand = report_brand(doc.get("company"))
    position = doc.get("designation")
    return frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
        STANDARD_LETTER,
        {
            "brand": brand,
            "company": brand["name"],
            "applicant": doc.get("applicant_name") or _("the applicant"),
            "heading": _("Offer of employment: {0}").format(position)
            if position
            else _("Offer of employment"),
            "title": _("Job offer"),
            "doc": doc,
            "offer_date": date_text(doc.get("offer_date") or today()),
            "sections": sections,
        },
    )


def standard_values(doc: dict) -> dict[str, str]:
    leaves = [
        (row.get("leave_type"), days(row.get("annual_allocation")))
        for row in doc.get("leave_allocations") or []
        if row.get("leave_type")
    ]
    return {
        "applicant": doc.get("applicant_name") or _("the applicant"),
        "position": doc.get("designation") or "…",
        "company": field_value(report_brand(doc.get("company"))["name"], "company"),
        "joining date": field_value(
            date_text(doc.get("date_of_joining")), "date_of_joining"
        ),
        "role details": facts_table(
            role_facts(doc), "department grade employment_type branch"
        ),
        "yearly ctc": field_value(
            money(doc.get("ctc"), doc.get("currency")),
            "ctc salary_structure currency base variable",
        ),
        "salary table": table("salary", components(doc)),
        "working terms": facts_table(
            policy_facts(doc) + leaves,
            WORKING_TERMS_FIELDS,
        ),
        **shared_values(doc),
        "offer terms": table("terms", offer_terms(doc)),
    }


def table(kind: str, rows: list) -> Markup:
    """The standard letter's "salary" or "terms" table, empty without rows."""
    if not rows:
        return Markup("")
    return Markup(
        frappe.render_template(  # the app's own fixed template, not user input - nosemgrep
            LETTER_TABLE, {"kind": kind, "rows": rows}
        )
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
