"""The signed-in person's own Employee record on the ERP site: the job title and the
picture shown with their name at the top of the menu (docs/hr-dashboard.md)."""

import frappe

from helpdesk.integrations.crm.client import CRMClient, CRMError
from helpdesk.utils import agent_only

KEPT_SECONDS = 12 * 3600
RETRY_SECONDS = 15 * 60  # the ERP site didn't answer: ask again soon, not on every page
NOTHING = {"title": "", "image": ""}


@frappe.whitelist()
@agent_only
def get_my_employee() -> dict:
    """{title, image} of the session user only; empty when there is no record or no answer."""
    user = frappe.session.user
    key = f"my_employee:{user}"
    kept = frappe.cache.get_value(key, expires=True)
    if kept is not None:
        return kept
    seconds = KEPT_SECONDS
    try:
        found = read_employee(user)
    except CRMError:
        found, seconds = NOTHING, RETRY_SECONDS
    frappe.cache.set_value(key, found, expires_in_sec=seconds)
    return found


def read_employee(user: str) -> dict:
    if not frappe.db.get_single_value("HD CRM Settings", "enabled"):
        return NOTHING
    client = CRMClient.from_settings()
    for field in ("user_id", "company_email"):
        rows = client.get_list(
            "Employee",
            ["designation", "image"],
            [[field, "=", user], ["status", "=", "Active"]],
        )
        if rows:
            return {
                "title": rows[0].get("designation") or "",
                "image": public_image(client.base, rows[0].get("image")),
            }
    return NOTHING


def public_image(site: str, path: str | None) -> str:
    """The picture's address, when a browser not signed in to the ERP site can open it."""
    path = path or ""
    if path.startswith("/files/"):
        return f"{site}{path}"
    return path if path.startswith("https://") else ""
