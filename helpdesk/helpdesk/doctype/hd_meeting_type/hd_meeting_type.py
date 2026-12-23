# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.helpdesk.doctype.hd_meeting.hd_meeting import MAX_DURATION, MIN_DURATION


class HDMeetingType(Document):
    def validate(self):
        self.validate_duration()
        self.validate_branches()
        self.validate_approvers()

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

    def validate_branches(self):
        """Each branch named once (trimmed), so a meeting's branch picks one row."""
        seen = set()
        for row in self.branches:
            row.branch = (row.branch or "").strip()
            if not row.branch:
                frappe.throw(_("Name each branch of {0}.").format(self.name))
            key = row.branch.casefold()
            if key in seen:
                frappe.throw(_("The branch {0} is listed twice.").format(row.branch))
            seen.add(key)

    def validate_approvers(self):
        """An approver has an active account, to be asked and to answer."""
        for user in {self.approver, *(row.approver for row in self.branches)} - {
            None,
            "",
        }:
            if not frappe.db.get_value("User", user, "enabled"):
                frappe.throw(
                    _("{0} has no active account, so can't approve meetings.").format(
                        user
                    )
                )

    def approval_route(self, branch: str | None) -> tuple[str | None, str | None]:
        """(branch, approver) of a meeting of this type: with branches, one of them is
        picked and its approver approves; without, the type's approver, if any."""
        branch = (branch or "").strip()
        if not self.branches:
            return None, self.approver or None
        if not branch:
            frappe.throw(_("Pick the branch of the {0} meeting.").format(self.name))
        row = next(
            (b for b in self.branches if b.branch.casefold() == branch.casefold()),
            None,
        )
        if not row:
            frappe.throw(_("{0} is not a branch of {1}.").format(branch, self.name))
        return row.branch, row.approver
