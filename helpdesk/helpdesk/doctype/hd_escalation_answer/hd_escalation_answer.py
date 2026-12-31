# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""Why an escalated task or ticket isn't done yet: see helpdesk.escalations and
docs/follow-ups.md (Answering an escalation). Every answer is kept, so a promise that was
missed can be seen; the newest one counts."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, getdate, nowdate

MAX_DAYS = 14
MAX_NOTE_LENGTH = 500
# these say nothing on their own
NOTE_REQUIRED = ("Other", "Not my work")


class HDEscalationAnswer(Document):
    def validate(self):
        self.note = (self.note or "").strip()
        if self.reason in NOTE_REQUIRED and not self.note:
            frappe.throw(_("Write a line to explain."))
        if len(self.note) > MAX_NOTE_LENGTH:
            frappe.throw(_("Keep it under {0} characters.").format(MAX_NOTE_LENGTH))
        today = getdate(nowdate())
        if not today <= getdate(self.until) <= getdate(add_days(today, MAX_DAYS)):
            frappe.throw(
                _("Choose a day from today to {0} days ahead.").format(MAX_DAYS)
            )
