"""Every company gets the ready-made Accountant role (docs/companies.md, "Ready-made roles"),
which gives Accounts Manager and Accounts User on the ERP site. A company with a role of that
name keeps its own."""

import frappe

from helpdesk.company_roles import make_presets
from helpdesk.divisions import DIVISION


def execute():
    for division in frappe.get_all(DIVISION, pluck="name"):
        make_presets(division)
