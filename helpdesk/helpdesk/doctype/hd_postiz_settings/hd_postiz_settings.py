# Copyright (c) 2027, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url

DEFAULT_BASE_URL = "https://social.teambackoffice.com/api/public/v1"
WEBHOOK_PATH = "/api/method/helpdesk.api.postiz.webhook"


class HDPostizSettings(Document):
    def validate(self):
        self.normalize_base_url()
        self.ensure_webhook_secret()
        self.require_key()

    def normalize_base_url(self):
        """Every API call starts with this URL, so only an http(s) one is kept."""
        self.base_url = (self.base_url or "").strip().rstrip("/") or DEFAULT_BASE_URL
        if not self.base_url.startswith(("https://", "http://")):
            frappe.throw(_("Public API URL: start it with https://."))

    def ensure_webhook_secret(self):
        """The webhook isn't signed by Postiz, so its URL carries a secret the hub made."""
        if not self.get_password("webhook_secret", raise_exception=False):
            self.webhook_secret = frappe.generate_hash(length=32)

    def require_key(self):
        """mandatory_depends_on isn't checked on the server."""
        if self.enabled and not self.get_password("api_key", raise_exception=False):
            frappe.throw(_("API Key: paste the key from Postiz before turning it on."))

    def webhook_url(self) -> str:
        """The URL to paste into Postiz → Settings → Webhooks."""
        secret = self.get_password("webhook_secret", raise_exception=False)
        return get_url(f"{WEBHOOK_PATH}?token={secret}")
