# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from helpdesk.teams_meetings import TOKEN_CACHE_KEY


class HDMeetingSettings(Document):
    def validate(self):
        endpoint = (self.azure_speech_endpoint or "").strip().rstrip("/")
        if endpoint and not endpoint.startswith("https://"):
            frappe.throw(
                _("The Azure Speech endpoint starts with https://, e.g. {0}.").format(
                    "https://centralindia.api.cognitive.microsoft.com"
                )
            )
        self.azure_speech_endpoint = endpoint

    def on_update(self):
        self.forget_token()

    def forget_token(self):
        """A changed app gets a fresh Graph token instead of the old app's."""
        previous = self.get_doc_before_save()
        if previous and previous.connected_app:
            frappe.cache.delete_value(TOKEN_CACHE_KEY.format(previous.connected_app))
