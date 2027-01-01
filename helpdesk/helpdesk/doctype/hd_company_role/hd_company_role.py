# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.company_roles import NEVER_ERP_ROLES


class HDCompanyRole(Document):
    """A company's role: what its people may open and do in the hub, feature by feature
    (docs/companies.md, "Roles & permissions"). The Company Super Admin role is built in."""

    def validate(self):
        self.validate_name()
        self.keep_super_admin()
        self.validate_team()
        self.validate_erp_roles()

    def on_trash(self):
        self.keep_super_admin_on_trash()

    def validate_name(self):
        self.role_name = (self.role_name or "").strip()
        if frappe.db.exists(
            self.doctype,
            {
                "division": self.division,
                "role_name": self.role_name,
                "name": ("!=", self.name),
            },
        ):
            frappe.throw(
                _("The company has a role called {0} already.").format(self.role_name)
            )

    def validate_team(self):
        if self.is_super_admin:
            self.team = ""

    def validate_erp_roles(self):
        """Each ERP site role named once; none that runs the site. The Company Super Admin
        gives none: it is the hub's, not the ERP site's."""
        if self.is_super_admin:
            self.set("erp_roles", [])
            return
        seen = set()
        for row in list(self.erp_roles):
            row.erp_role = (row.erp_role or "").strip()
            if row.erp_role in NEVER_ERP_ROLES:
                frappe.throw(
                    _(
                        "A company role can't give {0} on the ERP site: it runs the site. Give it there by hand."
                    ).format(row.erp_role)
                )
            if not row.erp_role or row.erp_role in seen:
                self.remove(row)
            seen.add(row.erp_role)

    def keep_super_admin(self):
        before = self.get_doc_before_save()
        if before and before.is_super_admin and not self.flags.from_presets:
            frappe.throw(_("The Company Super Admin role can't be changed."))

    def keep_super_admin_on_trash(self):
        # its company deletes it with the company (force)
        if self.is_super_admin and not self.flags.with_company:
            frappe.throw(_("The Company Super Admin role can't be deleted."))
