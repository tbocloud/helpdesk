# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

from frappe.model.document import Document

GENERAL = "General"


class HDSTeamsChannel(Document):
    """A Teams channel the TBO Copilot bot can post in (helpdesk.copilot.teams, Phase 38).

    Written only by the bot's code: when it is added to a team, and when a channel is created,
    renamed or deleted, the team renamed, or the bot removed."""

    def validate(self):
        channel = (self.channel_name or GENERAL)[:60]
        self.title = f"{(self.team_name or self.team_id or '')[:76]} › {channel}"
