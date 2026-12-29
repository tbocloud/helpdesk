"""The Offer letters page (docs/hr-dashboard.md, "HR's own letters"): the letters a job offer
can go in, the hub's two built-in ones and those HR writes from them."""

import frappe
from frappe import _
from frappe.utils import cint, today

from helpdesk.api.hr_hiring import draw_letter, letter_values
from helpdesk.api.hr_report import require_access
from helpdesk.company_roles import allows, require_action
from helpdesk.offer_letter_text import (
    BUILT_IN,
    TEMPLATE,
    clean_sections,
    default_sections,
    layout_of,
)

FEATURE = "hr-steps"


@frappe.whitelist()
def get_letters() -> dict:
    """{letters: [{name, label, built_in, based_on, used_for, enabled, modified}] the built-in
    ones first, can: {create, edit, delete}}."""
    require_access(FEATURE)
    rows = frappe.qb.get_query(
        TEMPLATE,
        fields=[
            "name",
            "letter_name as label",
            "based_on",
            "used_for",
            "enabled",
            "modified",
        ],
        order_by="letter_name asc",
    ).run(as_dict=True)
    built_in = [
        {
            "name": name,
            "label": _(label),
            "built_in": True,
            "based_on": name,
            "used_for": "sales, business development" if name == "sales" else "",
            "enabled": 1,
            "modified": None,
        }
        for name, label in BUILT_IN.items()
    ]
    return {
        "letters": built_in + [{**row, "built_in": False} for row in rows],
        "can": {
            action: bool(allows((FEATURE,), action))
            for action in ("create", "edit", "delete")
        },
    }


@frappe.whitelist()
def get_letter(name: str) -> dict:
    """{name, letter_name, based_on, used_for, enabled, modified, sections}; a built-in one
    has only its design and sections, for a new letter to start from."""
    require_access(FEATURE)
    letter = {"based_on": layout_of(name), "sections": default_sections(name)}
    if name in BUILT_IN:
        return letter
    doc = frappe.get_doc(TEMPLATE, name)
    return {
        **letter,
        "name": doc.name,
        "letter_name": doc.letter_name,
        "used_for": doc.used_for,
        "enabled": doc.enabled,
        "modified": str(doc.modified),
    }


@frappe.whitelist(methods=["POST"])
def preview_letter(based_on: str, sections: list | str) -> dict:
    """{html, placeholders}: the text as a made-up offer's letter."""
    require_access(FEATURE)
    if based_on not in BUILT_IN:
        frappe.throw(_("Choose a design for the letter."))
    offer = sample_offer()
    return {
        "html": draw_letter(
            offer, based_on, clean_sections(frappe.parse_json(sections))
        ),
        "placeholders": list(letter_values(offer, based_on)),
    }


def sample_offer() -> dict:
    return {
        "applicant_name": _("Applicant's name"),
        "designation": _("Position"),
        "department": _("Department"),
        "offer_date": today(),
        "date_of_joining": today(),
        "offer_valid_till": today(),
        "ctc": 360000,
        "currency": "INR",
        "probation_period_days": 90,
        "notice_number_of_days": 30,
        "offer_terms": [{"offer_term": _("Offer term"), "value": _("Its value")}],
        "terms": _("The offer's own terms and conditions."),
    }


@frappe.whitelist(methods=["POST"])
def save_letter(data: dict | str) -> str:
    """Create or change a letter; its name. An offer already marked ready or sent keeps the
    text it had (HDJobOfferLetter.keep_text)."""
    require_access(FEATURE)
    data = frappe._dict(frappe.parse_json(data))
    require_action(FEATURE, "edit" if data.name else "create")
    if data.name:
        doc = frappe.get_doc(TEMPLATE, data.name)
        # refused when someone else saved it since the page read it
        doc.modified = data.modified
    else:
        doc = frappe.new_doc(TEMPLATE, based_on=data.based_on)
    doc.update(
        {
            "letter_name": data.letter_name,
            "used_for": data.used_for,
            "enabled": cint(data.enabled),
            "sections": frappe.as_json(data.sections or []),
        }
    )
    doc.save(ignore_permissions=True)
    return doc.name


@frappe.whitelist(methods=["POST"])
def delete_letter(name: str) -> None:
    require_access(FEATURE)
    require_action(FEATURE, "delete")
    frappe.delete_doc(TEMPLATE, name, ignore_permissions=True)
