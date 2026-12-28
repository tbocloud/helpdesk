# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""Settings → Recruitment emails (docs/recruitment-emails.md)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from helpdesk import recruitment_emails
from helpdesk.amc import cc_addresses
from helpdesk.integrations.crm.client import CRMError


class HDRecruitmentEmailSettings(Document):
    def validate(self):
        self.validate_recipients()
        self.validate_interviews()
        self.validate_anniversaries()
        self.validate_sender()
        self.validate_wording()

    def before_save(self):
        self.start_from_now()

    def validate_recipients(self):
        if cint(self.email_hr) and not cc_addresses(self.hr_recipients):
            frappe.throw(_("Enter who in HR gets the email about a new application."))

    def validate_anniversaries(self):
        if not 0 <= cint(self.remind_hr_days) <= recruitment_emails.MOST_DAYS_AHEAD:
            frappe.throw(
                _("HR can be reminded of an anniversary up to {0} days before.").format(
                    recruitment_emails.MOST_DAYS_AHEAD
                )
            )

    def validate_interviews(self):
        if cint(self.reminder_hours) < 0:
            frappe.throw(_("The reminder can't be after the interview."))
        if not recruitment_emails.about_interviews(self):
            return
        if not (
            cint(self.on_scheduled) or cint(self.on_changed) or self.reminder_hours
        ):
            frappe.throw(_("Choose at least one email about interviews."))
        if (
            self.which_interviews == recruitment_emails.CHOSEN
            and not recruitment_emails.chosen_rounds(self)
        ):
            frappe.throw(_("Choose at least one interview round."))

    def validate_sender(self):
        if (
            self.send_from
            and self.has_value_changed("send_from")
            and not recruitment_emails.sender(self)
        ):
            frappe.throw(_("{0} can't send emails.").format(self.send_from))

    def validate_wording(self):
        texts = [
            (kind, self.get(f"{kind}_subject"), self.get(f"{kind}_body"))
            for kind in recruitment_emails.EMAILS
        ] + [(row.kind, row.subject, row.body) for row in self.round_wording]
        for kind, subject, body in texts:
            email = recruitment_emails.EMAILS.get(kind)
            if not email:
                frappe.throw(_("There is no email called {0}.").format(kind))
            text = f"{subject or ''} {body or ''}"
            unknown = recruitment_emails.unknown_placeholders(kind, text)
            if unknown:
                frappe.throw(
                    _("{0}: there is nothing to fill in for {1}.").format(
                        _(email["label"]),
                        ", ".join("{{ " + name + " }}" for name in unknown),
                    )
                )

    def start_from_now(self):
        """Switched on: what the ERP site already has is noted, not emailed. Reading it
        also shows whether the emails can work at all."""
        turned_on = [
            field
            for field in ("email_hr", "email_applicants", "email_interviewers")
            if cint(self.get(field)) and self.has_value_changed(field)
        ]
        if not turned_on:
            return
        recruitment_emails.check_can_send(self)
        try:
            if "email_hr" in turned_on:
                self.applicants_seen = recruitment_emails.latest_application()
            about_interviews = {"email_applicants", "email_interviewers"}
            if about_interviews & set(turned_on):
                before = self.get_doc_before_save()
                recruitment_emails.note_upcoming_interviews(
                    self,
                    already_on=bool(before)
                    and recruitment_emails.about_interviews(before),
                )
        except CRMError as e:
            frappe.throw(
                _(
                    "These emails can't be switched on, as the ERP site said: {0}"
                ).format(e)
            )
