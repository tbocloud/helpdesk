# Copyright (c) 2027, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

CONNECTED = "Connected"
EXPIRED = "Expired"
ERROR = "Error"

# Postiz's provider identifier → the platform the hub shows
PLATFORMS = {
    "linkedin": "LinkedIn",
    "linkedin-page": "LinkedIn Page",
    "youtube": "YouTube",
    "threads": "Threads",
    "tiktok": "TikTok",
    "bluesky": "Bluesky",
}
# the account's page, from Postiz's `profile` (its username there; YouTube's keeps its @)
PROFILE_URLS = {
    "LinkedIn": "https://www.linkedin.com/in/{}",
    "LinkedIn Page": "https://www.linkedin.com/company/{}",
    "YouTube": "https://www.youtube.com/{}",
    "Threads": "https://www.threads.net/@{}",
    "TikTok": "https://www.tiktok.com/@{}",
    "Bluesky": "https://bsky.app/profile/{}",
}


class HDPostizChannel(Document):
    def before_save(self):
        self.set_customer_and_branch()
        self.set_profile_url()

    def set_customer_and_branch(self):
        """The project's HD Customer, and its branch when the project is a branch's own."""
        from helpdesk.helpdesk.doctype.hd_content_post.hd_content_post import (
            project_customer,
        )

        self.customer = project_customer(self.project) or self.customer
        self.branch = frappe.db.get_value(
            "HD Customer Branch", {"project": self.project}, "name"
        )

    def set_profile_url(self):
        """An empty username (a YouTube channel without a handle) leaves it empty."""
        profile = (self.profile or "").strip()
        if self.platform != "YouTube":
            profile = profile.lstrip("@")
        template = PROFILE_URLS.get(self.platform)
        self.profile_url = template.format(profile) if profile and template else None

    def mark(self, status: str, error: str | None = None):
        """Records a status (and why) without touching modified or running hooks."""
        self.db_set({"status": status, "last_error": error}, update_modified=False)

    def setting_defaults(self) -> dict:
        return frappe.parse_json(self.defaults or "{}") or {}
