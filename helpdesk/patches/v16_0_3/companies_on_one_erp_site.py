from urllib.parse import urlparse

import frappe

# Every company is on one ERP site now (docs/companies.md): the per-site connections and
# the users and roles read from each site went. One lead reporting setup stays and reads the
# CRM connection; every other one goes with its copied leads, and so does a copy taken
# from another site.
REMOVED = ("HD CRM Source User", "HD CRM Source Role")
SOURCE = "HD CRM Source"
REPORT_LEAD = "HD CRM Report Lead"


def execute():
    for doctype in REMOVED:
        frappe.delete_doc("DocType", doctype, ignore_missing=True, force=True)
        frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `tab{doctype}`")
    keep, same_site = kept_source()
    for name in frappe.get_all(
        SOURCE, filters={"name": ("!=", keep or "")}, pluck="name"
    ):
        frappe.db.delete(REPORT_LEAD, {"source": name})
        frappe.db.delete("HD CRM Status Map", {"parent": name, "parenttype": SOURCE})
        frappe.db.delete(SOURCE, name)
    if not keep:
        return
    if not same_site:
        # its copy is another site's leads: the next sync reads the CRM connection's
        frappe.db.delete(REPORT_LEAD, {"source": keep})
    values = {"sync_cursor": ""}  # read every lead again: money is per company now
    if not frappe.db.get_value(SOURCE, keep, "company_field"):
        values["company_field"] = "company"
    frappe.db.set_value(SOURCE, keep, values, update_modified=False)


def kept_source() -> tuple[str | None, bool]:
    """(the source to keep, whether it already read the ERP site every company is on now:
    the CRM connection). Its mapping and statuses are worth keeping even when it read
    another site, so one is kept whenever there is one: the one on the CRM connection
    (`use_crm_connection`, or its own URL is the connection's), else the enabled one with
    the most copied leads. The old columns stay in the table after the fields went."""
    names = frappe.get_all(SOURCE, pluck="name")
    if not names:
        return None, False
    old = {
        c for c in ("use_crm_connection", "site_url") if frappe.db.has_column(SOURCE, c)
    }
    if not old:
        return names[0], True
    rows = frappe.db.sql(
        f"""select name, enabled, {", ".join(sorted(old))} from `tab{SOURCE}`""",
        as_dict=True,
    )
    connection = host(frappe.db.get_single_value("HD CRM Settings", "site_url"))
    for row in rows:
        if row.get("use_crm_connection") or (
            connection and host(row.get("site_url")) == connection
        ):
            return row.name, True
    copied = dict(
        frappe.db.sql(
            f"select source, count(*) from `tab{REPORT_LEAD}` group by source"
        )
    )
    best = max(rows, key=lambda r: (r.enabled or 0, copied.get(r.name, 0), r.name))
    return best.name, False


def host(url: str | None) -> str:
    return (urlparse((url or "").strip()).hostname or "").lower()
