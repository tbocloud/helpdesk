"""The Leads list's export: the leads under the list's tab, filters and search as an Excel
workbook, one lead a row (docs/leads.md, Export). The rows come from the same `list_leads`
the page reads, page by page, so the export shows exactly what the person may see: a BD
their own leads, anyone else what the ERP site lets them read."""

import io

import frappe
from frappe import _
from frappe.utils import format_datetime, formatdate, now_datetime

# list_leads gives at most this many a page (the ERP site's MAX_PAGE_LENGTH)
PAGE = 100
# 50 requests to the ERP site: a bigger list is narrowed first, so the request ends in time
MAX_ROWS = 5000

BRAND = "17657F"
HEAD_FILL = "F1F5F9"
# (heading, width, the row's value)
COLUMNS = [
    ("Lead", 14, lambda r: r.get("name")),
    ("Name", 28, lambda r: r.get("lead_name")),
    ("Company", 30, lambda r: r.get("company_name")),
    ("Mobile", 16, lambda r: r.get("mobile_no")),
    ("Email", 30, lambda r: r.get("email_id")),
    ("Stage", 22, lambda r: r.get("tbo_stage")),
    ("Score", 8, lambda r: r.get("score")),
    ("Owner", 22, lambda r: r.get("owner_name") or r.get("lead_owner")),
    ("Department", 20, lambda r: r.get("tbo_department")),
    ("Product", 18, lambda r: r.get("product")),
    ("Source", 18, lambda r: r.get("source")),
    ("Segment", 14, lambda r: r.get("segment")),
    ("Industry", 20, lambda r: r.get("industry")),
    ("State", 16, lambda r: r.get("state")),
    ("District", 16, lambda r: r.get("district")),
    ("Organisation size", 16, lambda r: r.get("org_size")),
    ("Calls", 8, lambda r: r.get("call_count")),
    ("Last call", 18, lambda r: when(r.get("last_call_on"))),
    ("Last call result", 18, lambda r: r.get("last_call_result")),
    ("Next follow-up", 16, lambda r: day(r.get("next_follow_up"))),
    ("Updated", 18, lambda r: when(r.get("modified"))),
]


class TooManyLeadsError(frappe.ValidationError):
    pass


def collect(read_page) -> list[dict]:
    """Every row of the list: `read_page(start, page_length)` is list_leads with the
    page's filters. Refused before reading on when the list holds more than MAX_ROWS."""
    first = read_page(0, PAGE)
    total = first.get("total") or 0
    if total > MAX_ROWS:
        frappe.throw(
            _(
                "{0} leads are too many to export at once. Narrow the list to {1} or fewer with a filter, then export."
            ).format(f"{total:,}", f"{MAX_ROWS:,}"),
            TooManyLeadsError,
        )
    rows = list(first.get("rows") or [])
    while len(rows) < total:
        page = read_page(len(rows), PAGE).get("rows") or []
        if not page:
            break
        rows.extend(page)
    return rows


def send_xlsx(rows: list[dict]) -> None:
    """Answers the request with the workbook: a Leads sheet, headings frozen and filterable."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = _("Leads")
    sheet.append([_(heading) for heading, _width, _value in COLUMNS])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color=BRAND)
        cell.fill = PatternFill("solid", fgColor=HEAD_FILL)
    for row in rows:
        sheet.append([value(row) for _heading, _width, value in COLUMNS])
    for index, (_heading, width, _value) in enumerate(COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    out = io.BytesIO()
    book.save(out)
    frappe.response.filename = f"leads-{now_datetime():%Y-%m-%d-%H%M}.xlsx"
    frappe.response.filecontent = out.getvalue()
    frappe.response.type = "binary"


def day(value) -> str | None:
    return formatdate(value) if value else None


def when(value) -> str | None:
    return format_datetime(value) if value else None
