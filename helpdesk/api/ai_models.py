# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""The one AI connection: the TBO AI gateway's address and key (docs/ai-models.md). Models,
provider keys and spending are managed on the gateway, not here."""

import frappe
from frappe import _

from helpdesk import ai_models


@frappe.whitelist(methods=["POST"])
def save_gateway(values: dict | str) -> dict:
    """The gateway's address (`url`) and TBO Support's key for it (`call_key`); System Managers
    only. Never returns the key."""
    values = frappe.parse_json(values) or {}
    if not isinstance(values, dict):
        frappe.throw(_("values must be an object"))
    return ai_models.save_gateway(values)
