"""The applicant's page for their job offer at /job-offer?token=... (docs/hr-dashboard.md, "The
applicant's page"): they read the offer that was sent to them, accept or decline it and, once
it is accepted, fill in their personal details.

The applicant has no login. The link's token lets them in: only its hash is kept on the HD Job
Offer Letter, it works for 30 days, and a newer link replaces it. The offer's status is read
from the ERP site every time. The ERP site takes the answer and the details on behalf of
whoever sent the link; the details go straight there, and neither the hub nor this page keeps
or shows them again."""

from datetime import date

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import (
    cint,
    cstr,
    escape_html,
    get_url,
    getdate,
    now_datetime,
    validate_phone_number,
)

from helpdesk.api.hr_dashboard import HR_API
from helpdesk.api.hr_hiring import date_text
from helpdesk.api.leads import send_file
from helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff import (
    HDProjectSignoff,
)
from helpdesk.integrations.crm.leads import LeadsError, call, download
from helpdesk.recruitment_emails import SETTINGS, sender

LETTER = "HD Job Offer Letter"
MAX_TEXT = 140
MAX_ADDRESS = 500


def find_letter(token: str, for_update: bool = False):
    """The HD Job Offer Letter this token opens, or None (unknown or replaced)."""
    token = cstr(token)
    if len(token) < 32:
        return None
    name = frappe.db.get_value(
        LETTER, {"link_token_hash": HDProjectSignoff.hash_token(token)}
    )
    return frappe.get_doc(LETTER, name, for_update=for_update) if name else None


def require_link(token: str, for_update: bool = False):
    kept = find_letter(token, for_update)
    if not kept or not kept.link_is_open():
        frappe.throw(
            _("This link doesn't work any more. Reply to our email to get a new one."),
            frappe.PermissionError,
        )
    return kept


def ask_erp(send, method: str, kept, **params):
    """TBO Smart's hub_hr `method` through `send` (call or download), as whoever sent the link.
    The applicant is told only to try again; the reason is for HR's error log."""
    try:
        return send(method, api=HR_API, acting_user=kept.link_sent_by, **params)
    except LeadsError as e:
        frappe.clear_last_message()
        frappe.log_error(
            f"Job offer page: {method} for {kept.name}", str(e), defer_insert=True
        )
        frappe.throw(
            _(
                "We couldn't do that just now. Try again in a few minutes, or reply to our email."
            )
        )


def read_offer(kept) -> dict:
    return ask_erp(call, "get_hr_doc", kept, doctype="Job Offer", name=kept.name)["doc"]


# ---------------------------------------------------------------- page --


def page_data(token: str) -> dict:
    """What /job-offer renders."""
    kept = find_letter(token)
    if not kept:
        return {"state": "invalid"}
    if not kept.link_is_open():
        return {"state": "expired"}
    try:
        return view(kept, read_offer(kept))
    except frappe.ValidationError:
        frappe.clear_last_message()
        return {"state": "unavailable"}


def view(kept, offer: dict) -> dict:
    state = state_of(kept, offer)
    if state == "closed":
        return {"state": state}
    answer = {
        "state": state,
        "applicant": offer.get("applicant_name") or "",
        "position": offer.get("designation") or "",
        "company": offer.get("company") or "",
        "joining": date_text(offer.get("date_of_joining")),
        "valid_till": date_text(offer.get("offer_valid_till")),
        "has_letter": bool(kept.emails),
    }
    if state == "details":
        answer["sections"] = details_form(kept, offer)
    return answer


def state_of(kept, offer: dict) -> str:
    """offer (to answer), lapsed, details (accepted, to fill in), done, declined or closed. HRMS
    gives a deleted offer's number again, so an old link could name someone else's."""
    if (
        cint(offer.get("docstatus")) != 1
        or cstr(offer.get("creation")) != kept.offer_created
    ):
        return "closed"
    status = offer.get("status")
    if status == "Accepted":
        return "done" if kept.details_received_on else "details"
    if status == "Rejected":
        # by HR, the applicant isn't told that they declined
        by_applicant = kept.answer == status and not kept.answered_by
        return "declined" if by_applicant else "closed"
    if status != "Awaiting Response":
        return "closed"
    valid_till = offer.get("offer_valid_till")
    return "lapsed" if valid_till and getdate(valid_till) < getdate() else "offer"


@frappe.whitelist(  # the applicant's page: a valid link token is checked inside - nosemgrep
    allow_guest=True, methods=["GET"]
)
@rate_limit(key="token", limit=60, seconds=60 * 60)
def offer_pdf(token: str) -> None:
    """The letter as it was last sent."""
    kept = require_link(token)
    if not kept.emails or state_of(kept, read_offer(kept)) == "closed":
        raise frappe.DoesNotExistError
    content, content_type = ask_erp(
        download, "get_hr_file", kept, file_url=kept.emails[-1].file_url
    )
    send_file(content, content_type, f"{kept.name}.pdf", "job-offer.pdf")


# -------------------------------------------------------------- answer --


@frappe.whitelist(  # the applicant's page: a valid link token is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
@rate_limit(key="token", limit=20, seconds=60 * 60)
def answer_offer(token: str, accept: bool) -> dict:
    """Accept or decline the offer; the page's data after. An offer that can't be answered any
    more (answered meanwhile, lapsed, withdrawn) stays as it is and the page shows why."""
    kept = require_link(token, for_update=True)
    offer = read_offer(kept)
    if state_of(kept, offer) != "offer":
        return view(kept, offer)
    status = "Accepted" if accept else "Rejected"
    offer = ask_erp(
        call,
        "save_hr_doc",
        kept,
        post=True,
        doc={**offer, "status": status},
        action="Update",
    )["doc"]
    kept.keep_answer(status)
    # time to fill in the details
    kept.extend_link()
    kept.save(ignore_permissions=True)
    tell_hr(
        kept,
        _("{0} accepted the job offer") if accept else _("{0} declined the job offer"),
        offer,
    )
    return view(kept, offer)


# ------------------------------------------------------------- details --


def details_fields() -> list[dict]:
    """The form's sections, each field named as the Employee's own (TBO Smart's
    PERSONAL_FIELDS). `type`: text, tel, date, address or select."""

    def field(name, label, type="text", required=True, **more):
        return {
            "name": name,
            "label": label,
            "type": type,
            "required": required,
            **more,
        }

    return [
        {
            "title": _("About you"),
            "fields": [
                field("first_name", _("First name"), autocomplete="given-name"),
                field(
                    "middle_name",
                    _("Middle name"),
                    required=False,
                    autocomplete="additional-name",
                ),
                field(
                    "last_name",
                    _("Last name"),
                    required=False,
                    autocomplete="family-name",
                ),
                field("gender", _("Gender"), "select"),
                field("date_of_birth", _("Date of birth"), "date", autocomplete="bday"),
                field(
                    "marital_status",
                    _("Marital status"),
                    "select",
                    False,
                    options=["Single", "Married", "Divorced", "Widowed"],
                ),
                field(
                    "blood_group",
                    _("Blood group"),
                    "select",
                    False,
                    options=["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"],
                ),
            ],
        },
        {
            "title": _("Contact"),
            "fields": [
                field("cell_number", _("Mobile number"), "tel", autocomplete="tel"),
                field("current_address", _("Current address"), "address"),
                field("permanent_address", _("Permanent address"), "address"),
            ],
        },
        {
            "title": _("Emergency contact"),
            "fields": [
                field("person_to_be_contacted", _("Name")),
                field("relation", _("Relation to you")),
                field("emergency_phone_number", _("Phone number"), "tel"),
            ],
        },
        {
            "title": _("Bank and tax"),
            "note": _("For your salary. You can give these to HR later."),
            "fields": [
                field("bank_name", _("Bank name"), required=False),
                field("bank_ac_no", _("Account number"), required=False),
                field("ifsc_code", _("IFSC code"), required=False),
                field("pan_number", _("PAN"), required=False),
            ],
        },
    ]


def details_form(kept, offer: dict) -> list[dict]:
    sections = details_fields()
    first, _space, last = (offer.get("applicant_name") or "").strip().partition(" ")
    genders = ask_erp(call, "search_hr_link", kept, doctype="Gender")
    about = {field["name"]: field for field in sections[0]["fields"]}
    about["first_name"]["value"] = first
    about["last_name"]["value"] = last.strip()
    about["gender"]["options"] = sorted(row["value"] for row in genders)
    return sections


@frappe.whitelist(  # the applicant's page: a valid link token is checked inside - nosemgrep
    allow_guest=True, methods=["POST"]
)
@rate_limit(key="token", limit=20, seconds=60 * 60)
def save_details(token: str, details: dict) -> dict:
    """Send the personal details to the ERP site; the page's data after."""
    kept = require_link(token, for_update=True)
    offer = read_offer(kept)
    if state_of(kept, offer) != "details":
        return view(kept, offer)
    ask_erp(
        call,
        "save_joining_details",
        kept,
        post=True,
        job_offer=kept.name,
        details=checked_details(details),
    )
    kept.details_received_on = now_datetime()
    kept.save(ignore_permissions=True)
    tell_hr(kept, _("{0} filled in their personal details"), offer)
    return view(kept, offer)


def checked_details(details: dict) -> dict:
    """Only the form's own fields, as text of a sensible length; the first that is missing or
    wrong is refused by its label."""
    checked = {}
    for field in (f for section in details_fields() for f in section["fields"]):
        value = cstr(details.get(field["name"])).strip()
        limit = MAX_ADDRESS if field["type"] == "address" else MAX_TEXT
        if not value:
            if field["required"]:
                frappe.throw(_("Fill in: {0}.").format(field["label"]))
            continue
        if len(value) > limit:
            frappe.throw(
                _("{0} can be at most {1} characters.").format(field["label"], limit)
            )
        if field["type"] == "tel" and not validate_phone_number(value):
            frappe.throw(_("{0}: enter a valid phone number.").format(field["label"]))
        if field["type"] == "date" and not is_past_date(value):
            frappe.throw(_("{0}: enter a date in the past.").format(field["label"]))
        if field.get("options") and value not in field["options"]:
            frappe.throw(_("{0}: pick one from the list.").format(field["label"]))
        checked[field["name"]] = value
    return checked


def is_past_date(value: str) -> bool:
    try:
        return date.fromisoformat(value) < getdate()
    except ValueError:
        return False


def tell_hr(kept, what: str, offer: dict) -> None:
    """Email whoever sent the link; none of the details are in it."""
    settings = frappe.get_cached_doc(SETTINGS)
    applicant = offer.get("applicant_name") or kept.name
    link = get_url(f"/helpdesk/hr/job-offer/{kept.name}/letter")
    text = what.format(applicant)
    frappe.sendmail(
        sender=sender(settings),
        recipients=[frappe.db.get_value("User", kept.link_sent_by, "email")],
        subject=text,
        message=f'<p>{escape_html(text)}.</p><p><a href="{link}">{_("Open the job offer")}</a></p>',
    )
