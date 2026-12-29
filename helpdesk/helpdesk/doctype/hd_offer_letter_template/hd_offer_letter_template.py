# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from helpdesk.api.hr_hiring import letter_values
from helpdesk.offer_letter_text import (
    BUILT_IN,
    TEMPLATE,
    clean_sections,
    role_words,
)


class HDOfferLetterTemplate(Document):
    def validate(self):
        self.clean_name()
        self.clean_text()
        self.check_placeholders()
        self.clean_used_for()

    def on_trash(self):
        self.check_not_used()

    def clean_name(self):
        self.letter_name = " ".join((self.letter_name or "").split())
        if self.letter_name.lower() in BUILT_IN:
            frappe.throw(
                _("{0} is a built-in letter. Choose another name.").format(
                    self.letter_name
                )
            )

    def clean_text(self):
        sections = clean_sections(frappe.parse_json(self.sections) or [])
        if not any(cint(s["enabled"]) and s["body"] for s in sections):
            frappe.throw(_("Write at least one section of the letter."))
        for section in sections:
            # an offer's page finds the section to reset by its key
            section["key"] = section["key"] or frappe.generate_hash(length=8)
        self.sections = frappe.as_json(sections)

    def check_placeholders(self):
        known = letter_values({}, self.based_on)
        text = "\n".join(
            f"{s['heading']}\n{s['body']}" for s in frappe.parse_json(self.sections)
        )
        # any braces, so one typed as {Position} is caught too
        named = re.findall(r"\{([^{}\n]*)\}", text)
        unknown = [name for name in named if name not in known]
        if unknown:
            frappe.throw(
                _("The letter names something the offer can't fill in: {0}").format(
                    ", ".join(f"{{{name}}}" for name in dict.fromkeys(unknown))
                )
            )

    def clean_used_for(self):
        words = role_words(self.used_for)
        self.used_for = ", ".join(words)
        if not self.enabled:
            return
        others = frappe.qb.get_query(
            TEMPLATE,
            fields=["letter_name", "used_for"],
            filters={"enabled": 1, "name": ["!=", self.name or ""]},
        ).run(as_dict=True)
        for other in others:
            taken = {w.lower() for w in role_words(other.used_for)}
            for word in words:
                if word.lower() in taken:
                    frappe.throw(
                        _("{0} is already used for {1}.").format(
                            other.letter_name, word
                        )
                    )

    def check_not_used(self):
        if frappe.db.exists("HD Job Offer Letter", {"letter": self.name}):
            frappe.throw(
                _(
                    "Job offers use this letter, so it can't be deleted. Turn it off instead."
                )
            )
