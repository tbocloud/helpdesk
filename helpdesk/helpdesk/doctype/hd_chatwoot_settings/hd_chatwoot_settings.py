# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_time


class HDChatwootSettings(Document):
    def onload(self):
        self.show_mail_redirect_uri()

    def validate(self):
        self.check_whatsapp()
        self.check_purposes()
        self.show_mail_redirect_uri()
        self.mail_client_id = (self.mail_client_id or "").strip()
        self.mail_tenant_id = (self.mail_tenant_id or "").strip()

    def on_update(self):
        # a front desk set reaches the chats that went to nobody without one
        from helpdesk import inbox_purposes

        inbox_purposes.on_settings_update(self)

    def show_mail_redirect_uri(self):
        """Phase 44: the address to add to the Microsoft app that Connect Mailbox signs in with."""
        from helpdesk.channels import mail_signin

        self.mail_redirect_uri = mail_signin.redirect_uri()

    def check_purposes(self):
        """Phase 34: the general addresses are Email Accounts; the office opens before it closes."""
        accounts = [
            line.strip()
            for line in (self.purpose_email_accounts or "").splitlines()
            if line.strip()
        ]
        self.purpose_email_accounts = "\n".join(dict.fromkeys(accounts))
        if not cint(self.purposes_on):
            # switched off, a removed or renamed account doesn't stop the save (nor switching off)
            return self.check_office_hours()
        if self.needs_the_tickets():
            # without them a chat's purpose is never read, so no AI answers chats (mail is routed)
            frappe.msgprint(
                _(
                    "Chats are read by purpose only on their Messages tickets: tick A ticket for "
                    "every conversation too. Until then a person answers every new chat."
                ),
                title=_("Purposes need the Messages tickets"),
                indicator="orange",
            )
        unknown = [a for a in accounts if not frappe.db.exists("Email Account", a)]
        if unknown:
            frappe.throw(_("No Email Account named {0}.").format(", ".join(unknown)))
        self.check_office_hours()

    def needs_the_tickets(self) -> bool:
        """Purposes on with Messages, but no ticket for every conversation: said once, when one
        of them is changed, not at every save (Load inboxes, the WhatsApp templates)."""
        from helpdesk import chat_messages

        switches = (
            "enabled",
            "messages_section",
            "purposes_on",
            "ticket_every_conversation",
        )
        return (
            chat_messages.enabled(self)
            and not cint(self.ticket_every_conversation)
            and any(self.has_value_changed(f) for f in switches)
        )

    def check_office_hours(self):
        if (
            self.office_opens
            and self.office_closes
            and get_time(self.office_opens) >= get_time(self.office_closes)
        ):
            frappe.throw(_("The office must open before it closes."))
        if bool(self.office_opens) != bool(self.office_closes):
            frappe.throw(
                _("Set both office hours, or neither (the default SLA's hours).")
            )

    def check_whatsapp(self):
        """The country code is digits only ("+91" and "91" both mean 91)."""
        code = re.sub(r"\D", "", self.whatsapp_country_code or "")
        if self.whatsapp_country_code and not code:
            frappe.throw(_("The default country code must be digits, e.g. 91."))
        self.whatsapp_country_code = code or "91"
        if (self.whatsapp_inbox_id or 0) < 0:
            frappe.throw(_("The WhatsApp inbox ID can't be negative."))
