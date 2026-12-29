# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cstr, now_datetime

APPOINTMENT = "Appointment Letter"
EXPERIENCE = "Experience Certificate"
CODES = {APPOINTMENT: "AL", EXPERIENCE: "EL"}
RECORD_TYPES = {APPOINTMENT: "Job Offer", EXPERIENCE: "Employee"}


class HDLetterNumber(Document):
    def autoname(self):
        self.name = make_autoname(f"TBO/{CODES[self.letter]}/.YY./.####")


def number_of(letter: str, record: dict) -> str | None:
    """The serial number a Job Offer's or Employee's letter was given, if it was issued."""
    return frappe.db.exists("HD Letter Number", key_of(letter, record))


def printed_number(letter: str, record: dict) -> str:
    """The number, or how it will read while the letter isn't issued."""
    return number_of(letter, record) or f"TBO/{CODES[letter]}/{now_datetime():%y}/____"


def issue_number(letter: str, record: dict, person: str | None) -> str:
    """The letter's number, given now if it has none."""
    if number := number_of(letter, record):
        return number
    # a download is a GET, which isn't committed otherwise
    frappe.local.flags.commit = True
    values = {**key_of(letter, record), "person": person}
    return (
        frappe.get_doc({"doctype": "HD Letter Number", **values})
        .insert(ignore_permissions=True)
        .name
    )


def key_of(letter: str, record: dict) -> dict:
    return {
        "letter": letter,
        "record_type": RECORD_TYPES[letter],
        "record": record.get("name"),
        "record_created": cstr(record.get("creation")),
    }
