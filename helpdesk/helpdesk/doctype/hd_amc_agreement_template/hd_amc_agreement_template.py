# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

"""The wording of an AMC agreement, edited in Settings → AMC agreements. A contract uses
the template it names, else the default one; its placeholders are filled from the
contract (HDSupportContract.agreement_context). See docs/support-contracts.md."""

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.amc import AGREEMENT_TEMPLATE, unknown_placeholders


class HDAMCAgreementTemplate(Document):
    def validate(self):
        self.validate_placeholders()
        self.make_first_default()

    def on_update(self):
        self.clear_other_defaults()

    def on_trash(self):
        self.prevent_deleting_default()
        self.release_contracts()

    def validate_placeholders(self):
        unknown = unknown_placeholders(self.body)
        if unknown:
            frappe.throw(
                _("The agreement text has placeholders it can't fill: {0}").format(
                    ", ".join("{{ " + name + " }}" for name in unknown)
                )
            )

    def make_first_default(self):
        # contracts without a template need one to fall back on
        if not frappe.db.exists(
            AGREEMENT_TEMPLATE, {"is_default": 1, "name": ("!=", self.name or "")}
        ):
            self.is_default = 1

    def clear_other_defaults(self):
        if not self.is_default:
            return
        Template = frappe.qb.DocType(AGREEMENT_TEMPLATE)
        (
            frappe.qb.update(Template)
            .set(Template.is_default, 0)
            .where(Template.name != self.name)
            .where(Template.is_default == 1)
            .run()
        )

    def prevent_deleting_default(self):
        if self.is_default:
            frappe.throw(
                _("Make another template the default before deleting this one.")
            )

    def release_contracts(self):
        # they go back to the default text; runs before Frappe's linked-document check
        Contract = frappe.qb.DocType("HD Support Contract")
        (
            frappe.qb.update(Contract)
            .set(Contract.agreement_template, None)
            .where(Contract.agreement_template == self.name)
            .run()
        )
