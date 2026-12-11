# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A channel TBO Support connects to directly (phase 36, docs/meta-direct-design.md): one row per
WhatsApp number, Facebook Page, Instagram account, website or email address (phase 44). 36.3 to
36.5 add each connection's settings (its secrets in Password fields, which never go back to the
browser).

Each account has its row in HD Chatwoot Settings → Channels (`inbox_id`), so the switches In
Messages and AI replies work for it as for a TBO Chat inbox."""

import re
import secrets

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address

from helpdesk import channels

SETTINGS = "HD Chatwoot Settings"
# what a WhatsApp account needs before it is switched on (docs/messages.md, 36.3)
WHATSAPP_NEEDS = ("waba_id", "access_token", "app_secret", "verify_token")
# and a Facebook Page's or Instagram account's (36.4)
PAGE_NEEDS = ("access_token", "app_secret", "verify_token")


class HDMessagingAccount(Document):
    def validate(self):
        self.channel_account = (self.channel_account or "").strip()
        if self.connection == channels.WHATSAPP:
            self.check_whatsapp()
        if self.connection in (channels.MESSENGER, channels.INSTAGRAM):
            self.check_page()
        if self.connection == channels.WEBSITE:
            self.check_website()
        if self.connection == channels.EMAIL:
            self.check_email()
        if not self.channel_account:
            # every channel but mail needs it (mail's is its mailbox or Email Account); the form
            # asks for it, the server too
            frappe.throw(
                _("{0} is required.").format(_(self.meta.get_label("channel_account")))
            )
        other = frappe.db.get_value(
            "HD Messaging Account",
            {
                "connection": self.connection,
                "channel_account": self.channel_account,
                "name": ("!=", self.name),
            },
        )
        if other:
            frappe.throw(
                _("{0} is already connected as {1}.").format(
                    self.channel_account, other
                )
            )

    def check_whatsapp(self):
        """Meta's ids are digits; an account is switched on only with everything it needs."""
        from helpdesk.channels import whatsapp

        self.waba_id = (self.waba_id or "").strip()
        self.webhook_url = whatsapp.webhook_url()
        if not self.enabled:
            return
        for field in ("channel_account", "waba_id"):
            if self.get(field) and not re.fullmatch(r"\d+", self.get(field)):
                frappe.throw(
                    _("{0} is digits only.").format(_(self.meta.get_label(field)))
                )
        for field in WHATSAPP_NEEDS:
            # a saved password reads as asterisks, a removed one as ""
            if not self.get(field):
                frappe.throw(
                    _("{0}: add it before switching the account on.").format(
                        _(self.meta.get_label(field))
                    )
                )

    def check_page(self):
        """A Facebook Page or Instagram account (phase 36.4): its id is digits, and it is
        switched on only with the Page token, the app secret and the verify token."""
        from helpdesk.channels import messenger_platform

        self.webhook_url = messenger_platform.webhook_url(self.connection)
        if not self.enabled:
            return
        if not re.fullmatch(r"\d+", self.channel_account or ""):
            frappe.throw(
                _("{0} is digits only.").format(
                    _(self.meta.get_label("channel_account"))
                )
            )
        for field in PAGE_NEEDS:
            if not self.get(field):
                frappe.throw(
                    _("{0}: add it before switching the account on.").format(
                        _(self.meta.get_label(field))
                    )
                )

    def check_website(self):
        """A website's account: its public key (the account id, made once), its addresses (the
        bubble works only there) and the script line to paste on the site (phase 36.5)."""
        from helpdesk.channels import website

        if not self.channel_account:
            self.channel_account = secrets.token_urlsafe(18)
        self.website_addresses = "\n".join(
            website.normalized_addresses(self.website_addresses)
        )
        if self.enabled and not self.website_addresses:
            frappe.throw(
                _("Add the website's address before switching the account on.")
            )
        self.website_script = website.script_line(self.channel_account)

    def check_email(self):
        """An email address (phase 44): its Email Account is the account on the channel, and it is
        switched on only while that account receives mail. Until Connect Mailbox makes that
        account, the mailbox's address stands in for it, and an account switched on waits for its
        mailbox (switched on first, its mail goes to Messages from the moment it connects)."""
        self.email_account = (self.email_account or "").strip()
        self.mailbox_address = (self.mailbox_address or "").strip().lower()
        if self.mailbox_address and not validate_email_address(self.mailbox_address):
            frappe.throw(_("{0} isn't an email address.").format(self.mailbox_address))
        if not self.email_account:
            if not self.mailbox_address:
                frappe.throw(
                    _(
                        "Add the mailbox address and connect it, or choose an Email Account."
                    )
                )
            self.channel_account = self.mailbox_address
            self.check_one_account_per_mailbox()
            return
        account = frappe.db.get_value(
            "Email Account",
            self.email_account,
            ["name", "email_id", "enable_incoming"],
            as_dict=True,
        )
        if not account:
            frappe.throw(_("No Email Account named {0}.").format(self.email_account))
        address = (account.email_id or "").strip().lower()
        if self.mailbox_address and address != self.mailbox_address:
            frappe.throw(
                _(
                    "The Email Account {0} is for {1}, not {2}. Clear the Email Account to "
                    "connect another mailbox."
                ).format(account.name, address, self.mailbox_address)
            )
        self.mailbox_address = address
        self.channel_account = account.name
        self.check_one_account_per_mailbox()
        if self.enabled and not account.enable_incoming:
            frappe.throw(
                _(
                    "{0} doesn't receive mail. Tick Enable Incoming on the Email Account first."
                ).format(account.name)
            )

    def check_one_account_per_mailbox(self):
        """Connect Mailbox finds the account by its mailbox."""
        if not self.mailbox_address:
            return
        other = frappe.db.get_value(
            "HD Messaging Account",
            {
                "connection": channels.EMAIL,
                "mailbox_address": self.mailbox_address,
                "name": ("!=", self.name),
            },
        )
        if other:
            frappe.throw(
                _("{0} is already connected as {1}.").format(
                    self.mailbox_address, other
                )
            )

    def before_insert(self):
        self.inbox_id = channels.next_number()

    def on_update(self):
        """Its Channels row: added off (In Messages and AI replies), or renamed; the switches
        stay as an admin set them."""
        settings = frappe.get_single(SETTINGS)
        row = next(
            (r for r in settings.inboxes if r.messaging_account == self.name), None
        )
        if not row:
            row = settings.append(
                "inboxes",
                {
                    "inbox_id": self.inbox_id,
                    "messaging_account": self.name,
                    "in_messages": 0,
                    "ai_replies": 0,
                },
            )
        row.inbox_name = self.account_name
        row.channel_type = channels.CHANNEL_TYPES[self.connection]
        settings.save(ignore_permissions=True)

    def on_trash(self):
        settings = frappe.get_single(SETTINGS)
        rows = [r for r in settings.inboxes if r.messaging_account != self.name]
        if len(rows) != len(settings.inboxes):
            settings.set("inboxes", rows)
            settings.save(ignore_permissions=True)
