import frappe

SETTINGS = "HDS Copilot Settings"
# what a hub that never chose its own window holds: nothing saved, or the old defaults
OLD = {
    "deploy_window_start": ("", "21:00"),
    "deploy_window_end": ("", "06:00"),
    "deploy_timezone": ("", "Asia/Riyadh"),
}
NIGHT = {
    "deploy_window_start": "23:00",
    "deploy_window_end": "06:00",
    "deploy_timezone": "Asia/Kolkata",
    "deploy_night_start": "23:30",
}


def execute():
    """Phase 40 (Arun, 7 Dec 2026): Copilot builds on Press only at night, 23:00 to 06:00 India
    time, and a deploy asked for in the day starts at 23:30. A hub still on the old window
    (21:00 to 06:00 Riyadh time, or nothing saved) moves to it; a window someone chose stays, and
    its night deploys start when it opens. Running it again changes nothing."""
    saved = {
        field: (frappe.db.get_single_value(SETTINGS, field) or "").strip()
        for field in (*OLD, "deploy_night_start")
    }
    if all(saved[field] in OLD[field] for field in OLD):
        for field, value in NIGHT.items():
            frappe.db.set_single_value(SETTINGS, field, value)
    elif not saved["deploy_night_start"]:
        frappe.db.set_single_value(
            SETTINGS, "deploy_night_start", saved["deploy_window_start"] or "23:30"
        )
    frappe.clear_document_cache(SETTINGS, SETTINGS)
