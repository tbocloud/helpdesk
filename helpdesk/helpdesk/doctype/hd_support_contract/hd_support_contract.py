# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""Support hours a customer bought per period: an AMC, a support block or a retainer.

A customer may hold several contracts, but the Active ones may not overlap in
dates, so on any day at most one contract counts the hours logged for it (a
renewal can be entered ahead of time). Usage and alerts live in
helpdesk/support_contracts.py; an AMC contract's project, expiry reminders and
agreement in helpdesk/amc.py. See docs/support-contracts.md.
"""

import frappe
from dateutil.relativedelta import relativedelta
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, fmt_money, formatdate, getdate, nowdate

from helpdesk.amc import agreement_text, fill_placeholders, refresh_project_amc_status
from helpdesk.divisions import project_company_name
from helpdesk.support_contracts import ACTIVE, ONE_OFF_BLOCK
from helpdesk.utils import document_file, report_brand

# changing any of these changes what has been used against what, so a usage
# alert already sent for the current period may no longer be true
ALERT_FIELDS = (
    "start_date",
    "end_date",
    "billing_period",
    "hours_per_period",
    "rollover_unused",
    "alert_threshold",
)
# the letterhead around the agreement text; the AMC Agreement print format includes it
AGREEMENT_LAYOUT = "helpdesk/templates/amc/amc_agreement.html"


class HDSupportContract(Document):
    def validate(self):
        self.validate_dates()
        self.validate_hours()
        self.validate_alert_threshold()
        self.clear_rollover_for_block()
        self.validate_no_overlap()
        self.validate_project()
        self.validate_tax_rate()
        self.reset_alert_on_change()
        self.reset_expiry_reminders_on_change()

    def on_update(self):
        self.sync_project_amc_status()

    def after_delete(self):
        self.sync_project_amc_status()

    def validate_dates(self):
        if getdate(self.end_date) < getdate(self.start_date):
            frappe.throw(_("The end date can't be before the start date."))

    def validate_hours(self):
        if flt(self.hours_per_period) <= 0:
            frappe.throw(_("Enter how many hours the customer gets each period."))

    def validate_alert_threshold(self):
        if not 1 <= int(self.alert_threshold or 0) <= 100:
            frappe.throw(_("Set the alert between 1% and 100% of the hours used."))

    def clear_rollover_for_block(self):
        # a block is a single period, so there is nothing to roll into
        if self.billing_period == ONE_OFF_BLOCK:
            self.rollover_unused = 0

    def validate_no_overlap(self):
        if self.status != ACTIVE:
            return
        Contract = frappe.qb.DocType("HD Support Contract")
        clash = (
            frappe.qb.from_(Contract)
            .select(Contract.name, Contract.contract_name)
            .where(Contract.customer == self.customer)
            .where(Contract.status == ACTIVE)
            .where(Contract.name != (self.name or ""))
            .where(Contract.start_date <= self.end_date)
            .where(Contract.end_date >= self.start_date)
            .limit(1)
            .run(as_dict=True)
        )
        if clash:
            frappe.throw(
                _(
                    "{0} already has an active contract for these dates: {1}. End or cancel it first, or start this one after it."
                ).format(self.customer, clash[0].contract_name or clash[0].name)
            )

    def reset_alert_on_change(self):
        if self.is_new() or not any(self.has_value_changed(f) for f in ALERT_FIELDS):
            return
        self.alerted_period_start = None
        self.alerted_stage = None

    def validate_project(self):
        if not self.project:
            return
        customer = frappe.db.get_value("Project", self.project, "customer")
        if customer != self.customer:
            frappe.throw(
                _("Project {0} is for {1}, not {2}.").format(
                    self.project, customer or _("no customer"), self.customer
                )
            )

    def validate_tax_rate(self):
        if not 0 <= flt(self.tax_rate) <= 100:
            frappe.throw(_("Set the tax between 0% and 100%."))

    def reset_expiry_reminders_on_change(self):
        # a renewed or moved end date earns its reminders again
        before = self.get_doc_before_save()
        if before and getdate(before.end_date) != getdate(self.end_date):
            self.expiry_reminders_sent = None

    def sync_project_amc_status(self):
        # a contract moved to another project brings both in step
        before = self.get_doc_before_save()
        refresh_project_amc_status([self.project, before.project if before else None])

    # --- the AMC agreement (docs/support-contracts.md, AMC agreement) ---

    def make_agreement(self):
        """The AMC agreement as a private File: on the project (its Files tab), else on
        the contract."""
        context = self.agreement_context()
        file_name, content = document_file(
            self.render_agreement(context), context["title"]
        )
        return frappe.get_doc(
            {
                "doctype": "File",
                "file_name": file_name,
                "attached_to_doctype": "Project" if self.project else self.doctype,
                "attached_to_name": self.project or self.name,
                "is_private": 1,
                "content": content,
            }
        ).insert(ignore_permissions=True)

    def render_agreement(self, context: dict) -> str:
        # the app's own layout; the text in it was filled, not run (agreement_context)
        return frappe.render_template(  # nosemgrep
            '{% include "' + AGREEMENT_LAYOUT + '" %}', {"doc": self, "ctx": context}
        )

    @staticmethod
    def contract_months(start, end) -> int:
        """Whole months the contract runs, its end day included: 28 Dec to 27 Dec is 12,
        not the 13 calendar months it touches. A part month of 15 days or more counts."""
        span = relativedelta(add_days(getdate(end), 1), getdate(start))
        return span.years * 12 + span.months + (1 if span.days >= 15 else 0)

    def agreement_context(self) -> dict:
        """The letterhead's details and the agreement text (the contract's template, else
        the default) with its placeholders filled and escaped. A print format opened from
        Frappe's print view computes it itself."""
        values = self.agreement_values()
        return {
            "brand": report_brand(values["company_name"]),
            "title": _("AMC Agreement - {0}").format(self.contract_name or self.name),
            "date": values["date"],
            "body": fill_placeholders(
                agreement_text(self.agreement_template), values, html=True
            ),
        }

    def agreement_values(self) -> dict:
        """What an agreement text's placeholders say (amc.AGREEMENT_PLACEHOLDERS)."""

        def day(value):
            return formatdate(value, "dd MMMM yyyy") if value else ""

        def money(value):
            return fmt_money(value, currency=self.currency)

        value = flt(self.contract_value)
        tax = flt(value * flt(self.tax_rate) / 100, 2)
        project_name = (
            frappe.db.get_value("Project", self.project, "project_name")
            if self.project
            else ""
        )
        return {
            "company_name": project_company_name(self.project),
            "customer_name": self.customer,
            "project_name": project_name or "",
            "contract_name": self.contract_name or "",
            "start_date": day(self.start_date),
            "end_date": day(self.end_date),
            "months": self.contract_months(self.start_date, self.end_date),
            # without a value the charges are the quotation's
            "contract_value": money(value)
            if value
            else _("As per the agreed quotation"),
            "tax_rate": f"{flt(self.tax_rate):g}",
            "tax": money(tax) if value else "-",
            "total": money(value + tax) if value else "-",
            "date": day(nowdate()),
        }
