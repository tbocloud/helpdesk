# Copyright (c) 2026, Quark Cyber Systems FZC and contributors
# For license information, please see license.txt

"""Settings → TBO Chat: copy Chatwoot's history into Messages (phase 36.6a,
helpdesk.chatwoot_history). System Managers only, like the page's other settings."""

import frappe
from frappe import _

from helpdesk import chatwoot_history


def _system_manager_only():
    # checked by hand: frappe.only_for skips its check in tests on Frappe 15, where CI runs
    if "System Manager" not in frappe.get_roles():
        frappe.throw(
            _("Only a System Manager may copy Chatwoot's history."),
            frappe.PermissionError,
        )


@frappe.whitelist()
def get_state() -> dict:
    _system_manager_only()
    return chatwoot_history.state()


@frappe.whitelist(methods=["POST"])
def start() -> dict:
    _system_manager_only()
    return chatwoot_history.start()
