"""The Welcome onboard email, the first sign-in celebration and the HR Managers' work
anniversary reminder a week ahead start as they are on a new site (docs/recruitment-
emails.md): saved Recruitment emails settings don't get a new field's default, so it is
written where the setting was never saved."""

import frappe

SETTINGS = "HD Recruitment Email Settings"
DEFAULTS = {
    "welcome_new_employees": 1,
    "celebrate_first_sign_in": 1,
    # as before the setting, when it was fixed at a week
    "remind_hr_days": 7,
}


def execute():
    singles = frappe.qb.DocType("Singles")
    saved = set(
        frappe.qb.from_(singles)
        .select(singles.field)
        .where((singles.doctype == SETTINGS) & singles.field.isin(list(DEFAULTS)))
        .run(pluck=True)
    )
    missing = {field: value for field, value in DEFAULTS.items() if field not in saved}
    if missing:
        frappe.db.set_single_value(SETTINGS, missing)
