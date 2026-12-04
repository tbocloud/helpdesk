# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import MAX_DURATION, MIN_DURATION


class HDMeetingType(Document):
    def validate(self):
        self.validate_duration()

    def on_trash(self):
        """Only a type no meeting uses is deleted: a meeting keeps its type, so one in
        use is turned off instead (it then can't be picked for new meetings)."""
        used = frappe.db.count("HD Meeting", {"meeting_type": self.name})
        if used:
            frappe.throw(
                _(
                    "{0} meetings use the type {1}, so it can't be deleted. Turn it off instead: it then can't be picked for new meetings."
                ).format(used, self.name)
                if used > 1
                else _(
                    "A meeting uses the type {0}, so it can't be deleted. Turn it off instead: it then can't be picked for new meetings."
                ).format(self.name),
                frappe.LinkExistsError,
                title=_("Meeting type in use"),
            )

    def validate_duration(self):
        if not MIN_DURATION <= (self.default_duration or 0) <= MAX_DURATION:
            frappe.throw(
                _("A meeting is {0} to {1} minutes long.").format(
                    MIN_DURATION, MAX_DURATION
                )
            )
