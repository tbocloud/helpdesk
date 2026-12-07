import frappe

CHAT_SETTINGS = "HD Chat Settings"
CHAT_FIELDS = ("teams_direct_webhook", "teams_channel_webhook")
STANDUP_DEPARTMENT = "HD Standup Department"
STANDUP_FIELD = "channel_webhook"


def execute():
    """Phase 38, release B: Teams messages come only from the TBO Copilot bot, and the Workflow
    (Power Automate) URL fields are gone. The links saved in them are secrets: they are cleared
    from the password store (__Auth), from the settings' stored values (tabSingles) and from the
    stand-up departments' old column, which Frappe keeps after a field is removed. Running it
    again changes nothing."""
    frappe.db.delete(
        "__Auth",
        {"doctype": CHAT_SETTINGS, "fieldname": ("in", list(CHAT_FIELDS))},
    )
    frappe.db.delete(
        "__Auth", {"doctype": STANDUP_DEPARTMENT, "fieldname": STANDUP_FIELD}
    )
    frappe.db.delete(
        "Singles", {"doctype": CHAT_SETTINGS, "field": ("in", list(CHAT_FIELDS))}
    )
    if frappe.db.has_column(STANDUP_DEPARTMENT, STANDUP_FIELD):
        table = frappe.qb.DocType(STANDUP_DEPARTMENT)
        frappe.qb.update(table).set(table[STANDUP_FIELD], None).where(
            table[STANDUP_FIELD].isnotnull()
        ).run()
    frappe.clear_document_cache(CHAT_SETTINGS, CHAT_SETTINGS)
