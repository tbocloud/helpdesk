# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import secrets

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, get_datetime, get_url, now_datetime

from helpdesk.helpdesk.doctype.hd_project_signoff.hd_project_signoff import (
    HDProjectSignoff,
)

PORTAL_PATH = "/job-offer"
LINK_DAYS = 30


class HDJobOfferLetter(Document):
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

    def keep_answer(self, answer: str, by: str | None = None):
        """`answer`: Accepted or Rejected; `by`: who marked it, none for the applicant."""
        self.answer = answer
        self.answered_on = now_datetime()
        self.answered_by = by

    def link_is_open(self) -> bool:
        return bool(
            self.link_expires_on and get_datetime(self.link_expires_on) > now_datetime()
        )
