# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class HDMeetingMinutes(Document):
    """The minutes of one meeting (MOM): written by its organizer once it has started."""

    def validate(self):
        self.validate_meeting()
        self.drop_empty_rows()
        self.validate_attendees()

    def validate_meeting(self):
        status = frappe.db.get_value("HD Meeting", self.meeting, "status")
        if status not in ("In Progress", "Completed"):
            frappe.throw(_("Minutes are written once the meeting has started."))

    def drop_empty_rows(self):
        """Blank rows left in the form are not part of the minutes."""
        self.attendees = [r for r in self.attendees if (r.full_name or "").strip()]
        self.discussion_points = [
            r for r in self.discussion_points if (r.discussion or "").strip()
        ]
        self.action_items = [r for r in self.action_items if (r.action or "").strip()]

    def validate_attendees(self):
        if not self.attendees:
            frappe.throw(_("List at least one attendee."))
