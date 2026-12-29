# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import secrets

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, get_datetime, get_url, now_datetime

from helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff import (
    HDProjectSignoff,
)
from helpdesk.offer_letter_text import BUILT_IN, TEMPLATE, default_sections

PORTAL_PATH = "/job-offer"
LINK_DAYS = 30


class HDJobOfferLetter(Document):
    def validate(self):
        self.check_letter()

    def check_letter(self):
        # a Data field, as it holds a built-in letter's key or a template's name
        if self.letter and self.letter not in BUILT_IN:
            frappe.get_cached_doc(TEMPLATE, self.letter)

    def new_link(self) -> str:
        """The applicant's link, in place of any sent before. Only its token's hash is kept."""
        token = secrets.token_urlsafe(32)
        self.link_token_hash = HDProjectSignoff.hash_token(token)
        self.link_sent_by = frappe.session.user
        self.extend_link()
        return get_url(f"{PORTAL_PATH}?token={token}")

    def extend_link(self):
        self.link_expires_on = add_days(now_datetime(), LINK_DAYS)

    def kept_texts(self, fieldname: str = "texts") -> dict[str, list[dict]]:
        """HR's own text, {letter: its sections}; none for a letter in the hub's own words. The
        appointment letter's is in `appointment_texts`."""
        return frappe.parse_json(self.get(fieldname) or "{}")

    def keep_text(self, letter: str | None):
        """While the offer is ready or sent, hold the text of one of HR's own letters, so
        editing that letter later doesn't change this one. Reopened, it follows it again."""
        if not letter or letter in BUILT_IN:
            return
        own = self.kept_texts()
        text = default_sections(letter)
        if self.ready:
            own.setdefault(letter, text)
        elif own.get(letter) == text:
            del own[letter]
        self.texts = frappe.as_json(own) if own else None

    def keep_answer(self, answer: str, by: str | None = None):
        """`answer`: Accepted or Rejected; `by`: who marked it, none for the applicant."""
        self.answer = answer
        self.answered_on = now_datetime()
        self.answered_by = by

    def link_is_open(self) -> bool:
        return bool(
            self.link_expires_on and get_datetime(self.link_expires_on) > now_datetime()
        )
