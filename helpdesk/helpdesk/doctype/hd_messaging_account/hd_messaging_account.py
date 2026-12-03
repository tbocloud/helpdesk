# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""A channel TBO Support connects to directly (phase 36, docs/meta-direct-design.md): one row per
WhatsApp number, Facebook Page, Instagram account or website. 36.3 to 36.5 add each connection's
settings (its secrets in Password fields).

Each account has its row in HD Chatwoot Settings → Channels (`inbox_id`), so the switches In
Messages and AI replies work for it as for a TBO Chat inbox."""

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk import channels

SETTINGS = "HD Chatwoot Settings"


class HDMessagingAccount(Document):
    def validate(self):
        self.channel_account = (self.channel_account or "").strip()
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
