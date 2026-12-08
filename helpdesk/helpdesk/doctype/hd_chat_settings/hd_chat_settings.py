# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

# the channels the TBO Copilot bot posts in (HDS Teams Channel, Phase 38)
BOT_CHANNEL_FIELDS = ("teams_bot_channel", "teams_infra_channel")


class HDChatSettings(Document):
    def validate(self):
        self.validate_slack_channel()
        self.validate_bot_channels()

    def validate_bot_channels(self):
        """A newly picked channel must be one the bot is still in, and infrastructure lines
        never go to the shared escalation channel (Phase 38)."""
        for fieldname in BOT_CHANNEL_FIELDS:
            channel = self.get(fieldname)
            if (
                channel
                and self.has_value_changed(fieldname)
                and not frappe.db.get_value("HDS Teams Channel", channel, "active")
            ):
                frappe.throw(
                    _("{0}: {1}").format(
                        _(self.meta.get_label(fieldname)),
                        _(
                            "the bot is no longer in that channel. Add the bot to its team again, or pick another channel."
                        ),
                    )
                )
        if self.teams_infra_channel and (
            self.teams_infra_channel == self.teams_bot_channel
        ):
            frappe.throw(
                _("{0}: {1}").format(
                    _(self.meta.get_label("teams_infra_channel")),
                    _(
                        "pick a channel only the infrastructure people are in, not the escalation channel."
                    ),
                )
            )

    def validate_slack_channel(self):
        channel = (self.slack_escalation_channel or "").strip()
        # chat.postMessage needs the ID; a "#name" silently fails for private channels
        if channel.startswith("#"):
            frappe.throw(
                _(
                    "Use the channel ID (e.g. C0123ABCD), not its name. It's under the channel's details in Slack."
                )
            )
        self.slack_escalation_channel = channel
