# Copyright (c) 2027, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""One person's week, as helpdesk.performance_review worked it out (docs/performance-review.md)."""

import frappe
from frappe import _
from frappe.model.document import Document


class HDPerformanceReview(Document):
    def validate(self):
        from helpdesk.performance_review import MAX_TEXT

        self.answer = (self.answer or "").strip()
        self.decision_note = (self.decision_note or "").strip()
        if self.answer_kind and not self.answer:
            frappe.throw(_("Write a line to explain."))
        if max(len(self.answer), len(self.decision_note)) > MAX_TEXT:
            frappe.throw(_("Keep it under {0} characters.").format(MAX_TEXT))


def on_doctype_update():
    frappe.db.add_unique("HD Performance Review", ["user", "week_start"])
