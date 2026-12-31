# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""One step of a task's expected time passed, and the reason given: see helpdesk.task_time and
docs/task-time.md."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

MAX_NOTE_LENGTH = 500
TOO_SHORT = "The expected time is too short"


class HDTaskTimeWarning(Document):
    def validate(self):
        self.note = (self.note or "").strip()
        if self.reason == "Other" and not self.note:
            frappe.throw(_("Write a line to explain."))
        if len(self.note) > MAX_NOTE_LENGTH:
            frappe.throw(_("Keep it under {0} characters.").format(MAX_NOTE_LENGTH))
        if self.reason != TOO_SHORT:
            self.proposed_hours = 0
        elif flt(self.proposed_hours) <= flt(self.expected_hours):
            frappe.throw(
                _("Say how long it should take: more than {0} h.").format(
                    f"{flt(self.expected_hours):g}"
                )
            )
