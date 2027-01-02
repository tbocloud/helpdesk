# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from frappe.model.document import Document

PENDING = "Pending"
CONNECTED = "Connected"
EXPIRED = "Expired"
ERROR = "Error"


class HDMetaConnection(Document):
    def before_save(self):
        self.set_customer()

    def set_customer(self):
        """The project's HD Customer, when it names one."""
        from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
            project_customer,
        )

        self.customer = project_customer(self.project) or self.customer

    def page_token(self) -> str | None:
        return self.get_password("page_access_token", raise_exception=False)

    def user_token(self) -> str | None:
        return self.get_password("user_access_token", raise_exception=False)

    def mark(self, status: str, error: str | None = None):
        """Records a status (and why) without touching modified or running hooks."""
        self.db_set({"status": status, "last_error": error}, update_modified=False)
